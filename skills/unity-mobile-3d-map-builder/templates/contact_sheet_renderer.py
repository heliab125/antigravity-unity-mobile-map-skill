"""
Renderizador Headless de Pranchas de Contato para Gate Visual (Blender 4.x + Pillow).

Gera pranchas baratas em tokens (1 imagem com múltiplas vistas etiquetadas por alvo),
incluindo automaticamente proxies temporários de escala real:
  - Proxy Humano: 0,77 x 0,41 x 1,80 m (cor azul ciano)
  - Proxy Veículo Compacto: 1,85 x 4,40 x 1,50 m (cor laranja)

Os proxies e câmeras são criados em memória e destruídos ao final (nunca salvos no .blend).

Uso no Blender headless:
    blender -b blend/city_map.blend --python templates/contact_sheet_renderer.py -- \
        --zones docs/block_a1_zones.json --out renders/gate/block_a1_contact.png

Se o Python interno do Blender não tiver Pillow, o script renderiza os quadros individuais
em `renders/gate/frames/` e você pode montar a prancha com o Python do sistema:
    python templates/contact_sheet_renderer.py --compose-only \
        --frames-dir renders/gate/frames --manifest renders/gate/frames/manifest.json \
        --out renders/gate/block_a1_contact.png
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


VIEW_ORDER = ("front", "three_quarter", "aerial")
VIEW_TITLES = {
    "front": "FRENTE (NIVEL PEDESTRE)",
    "three_quarter": "3/4 BAIXO (VOLUMETRIA)",
    "aerial": "AEREA (CONTEXTO & LIMITES)",
}


def _parse_args(argv: List[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Prancha de contato headless com proxies de escala.")
    p.add_argument("--zones", type=str, default="", help="Contrato JSON da zona (docs/<area>_zones.json).")
    p.add_argument("--target", type=str, default="", help="Nome único de objeto para inspecionar (alternativa a --zones).")
    p.add_argument("--out", type=str, default="renders/gate/contact_sheet.png", help="PNG final da prancha.")
    p.add_argument("--frames-dir", type=str, default="", help="Pasta para quadros individuais.")
    p.add_argument("--view-w", type=int, default=640, help="Largura de cada vista (px).")
    p.add_argument("--view-h", type=int, default=420, help="Altura de cada vista (px).")
    p.add_argument("--no-proxies", action="store_true", help="Desativa proxies de escala 1,80 m e carro.")
    p.add_argument("--compose-only", action="store_true", help="Monta apenas a prancha via Pillow.")
    p.add_argument("--manifest", type=str, default="", help="Manifesto JSON dos quadros (modo --compose-only).")
    return p.parse_args(argv)


def _create_proxy_box(
    name: str,
    dims: Tuple[float, float, float],
    location: Tuple[float, float, float],
    rot_z: float,
    rgba: Tuple[float, float, float, float],
    collection: Any,
) -> Tuple[Any, Any]:
    """Cria uma caixa proxy temporária ancorada pela base (z_min = location[2])."""
    import bpy
    import bmesh
    from mathutils import Matrix

    w, d, h = dims
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0.0, 0.0, h * 0.5), verts=bm.verts)
    bm.to_mesh(me)
    bm.free()

    mat = bpy.data.materials.new(name=f"_Mat_{name}")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.6
    me.materials.append(mat)

    obj = bpy.data.objects.new(name, me)
    obj.matrix_world = Matrix.Translation(location) @ Matrix.Rotation(rot_z, 4, "Z")
    collection.objects.link(obj)
    return obj, mat


def _look_at(cam_obj: Any, eye: Tuple[float, float, float], target: Tuple[float, float, float]) -> None:
    from mathutils import Vector

    cam_obj.location = Vector(eye)
    direction = Vector(target) - Vector(eye)
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _bounds_for_targets(target_names: Sequence[str], fallback_poly: Optional[Sequence[Sequence[float]]]) -> Tuple[List[float], List[float]]:
    import bpy

    xs, ys, zs = [], [], []
    for name in target_names:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != "MESH" or obj.name.endswith(("_LOD1", "_LOD2", "_COL")):
            continue
        mw = obj.matrix_world
        for v in obj.data.vertices:
            p = mw @ v.co
            xs.append(p.x)
            ys.append(p.y)
            zs.append(p.z)
    if xs:
        return [min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)]
    if fallback_poly:
        px = [float(p[0]) for p in fallback_poly]
        py = [float(p[1]) for p in fallback_poly]
        return [min(px), min(py), 0.0], [max(px), max(py), 8.0]
    raise RuntimeError("Não foi possível determinar a bounding box do alvo para o Gate Visual.")


def compose_contact_sheet(manifest: Dict[str, Any], out_path: Path) -> Path:
    """Combina os quadros renderizados em uma prancha de contato etiquetada com Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    def load_font(size: int, bold: bool = True) -> Any:
        names = (
            ("DejaVuSans-Bold.ttf", "arialbd.ttf", "LiberationSans-Bold.ttf")
            if bold
            else ("DejaVuSans.ttf", "arial.ttf", "LiberationSans-Regular.ttf")
        )
        for n in names:
            try:
                return ImageFont.truetype(n, size)
            except OSError:
                continue
        return ImageFont.load_default()

    vw, vh = int(manifest["view_size"][0]), int(manifest["view_size"][1])
    rows = manifest["entries"]
    top_bar = 54
    row_head = 46
    cols = len(VIEW_ORDER)

    sheet = Image.new("RGB", (vw * cols, top_bar + len(rows) * (vh + row_head)), (20, 23, 28))
    draw = ImageDraw.Draw(sheet)

    header = f"GATE VISUAL — {manifest['title']}  |  " + "  •  ".join(VIEW_TITLES[v] for v in VIEW_ORDER)
    draw.rectangle([0, 0, vw * cols, top_bar - 1], fill=(30, 35, 44))
    draw.text((14, 14), header, font=load_font(22, True), fill=(248, 250, 252))

    for r_idx, entry in enumerate(rows):
        y0 = top_bar + r_idx * (vh + row_head)
        draw.rectangle([0, y0, vw * cols, y0 + row_head - 1], fill=(40, 46, 56))
        label = f"{entry['id']}   |   dims: {entry['dims_str']}   |   proxies: {entry['proxies_label']}"
        draw.text((14, y0 + 11), label, font=load_font(18, True), fill=(255, 214, 96))

        for c_idx, view_key in enumerate(VIEW_ORDER):
            frame_path = Path(entry["frames"][view_key])
            if frame_path.exists():
                im = Image.open(frame_path).convert("RGB")
                if im.size != (vw, vh):
                    im = im.resize((vw, vh), Image.Resampling.LANCZOS)
                sheet.paste(im, (c_idx * vw, y0 + row_head))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


def _run_blender_render(args: argparse.Namespace) -> None:
    import bpy

    scene = bpy.context.scene
    if args.zones:
        zones = json.loads(Path(args.zones).read_text(encoding="utf-8"))
        area_id = str(zones.get("area_id", "area_target"))
        target_names = zones.get("target_objects", [])
        poly = zones.get("polygon_xy")
        fdir = zones.get("front_dir", [0.0, -1.0])
        base_z = float(zones.get("base_z_reference", 0.15))
    elif args.target:
        area_id = args.target
        target_names = [args.target]
        poly = None
        fdir = [0.0, -1.0]
        base_z = 0.0
    else:
        raise SystemExit("Informe --zones <arquivo.json> ou --target <NomeObjeto>.")

    f_len = math.hypot(float(fdir[0]), float(fdir[1])) or 1.0
    fx, fy = float(fdir[0]) / f_len, float(fdir[1]) / f_len
    rx, ry = -fy, fx  # vetor lateral direito

    bmin, bmax = _bounds_for_targets(target_names, poly)
    cx = 0.5 * (bmin[0] + bmax[0])
    cy = 0.5 * (bmin[1] + bmax[1])
    cz = 0.5 * (bmin[2] + bmax[2])
    dx = max(bmax[0] - bmin[0], 4.0)
    dy = max(bmax[1] - bmin[1], 4.0)
    dz = max(bmax[2] - bmin[2], 3.0)
    radius = max(dx, dy) * 0.55

    # Oculta _LOD1/_LOD2/_COL durante a prévia para ver apenas LOD0 + terreno
    hidden_prev: List[Tuple[Any, bool]] = []
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.name.endswith(("_LOD1", "_LOD2", "_COL")):
            hidden_prev.append((obj, obj.hide_render))
            obj.hide_render = True

    temp_objs: List[Any] = []
    temp_mats: List[Any] = []
    proxies_label = "desativados"
    if not args.no_proxies:
        front_edge_dist = 0.5 * abs(dx * fx + dy * fy)
        px_base = cx + fx * (front_edge_dist + 1.4)
        py_base = cy + fy * (front_edge_dist + 1.4)
        yaw = math.atan2(fy, fx) + math.pi * 0.5

        p_obj, p_mat = _create_proxy_box(
            "_GateProxy_Human_1m80",
            dims=(0.77, 0.41, 1.80),
            location=(px_base - rx * 1.5, py_base - ry * 1.5, base_z),
            rot_z=yaw,
            rgba=(0.10, 0.72, 0.95, 1.0),
            collection=scene.collection,
        )
        c_obj, c_mat = _create_proxy_box(
            "_GateProxy_Car_Compact",
            dims=(1.85, 4.40, 1.50),
            location=(px_base + fx * 3.0 + rx * 2.0, py_base + fy * 3.0 + ry * 2.0, max(0.0, base_z - 0.15)),
            rot_z=yaw + math.pi * 0.5,
            rgba=(0.95, 0.42, 0.12, 1.0),
            collection=scene.collection,
        )
        temp_objs.extend([p_obj, c_obj])
        temp_mats.extend([p_mat, c_mat])
        proxies_label = "Humano 1,80 m (azul) + Carro 4,40 m (laranja)"

    cam_data = bpy.data.cameras.new("_GateCam")
    cam_data.lens = 35.0
    cam_data.clip_end = 1500.0
    cam_obj = bpy.data.objects.new("_GateCam", cam_data)
    scene.collection.objects.link(cam_obj)

    sun_data = bpy.data.lights.new("_GateSun", type="SUN")
    sun_data.energy = 3.2
    sun_obj = bpy.data.objects.new("_GateSun", sun_data)
    sun_obj.rotation_euler = (math.radians(42.0), math.radians(18.0), math.radians(48.0))
    scene.collection.objects.link(sun_obj)

    prev_cam = scene.camera
    scene.camera = cam_obj
    available_engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in available_engines else "BLENDER_EEVEE"
    scene.render.resolution_x = int(args.view_w)
    scene.render.resolution_y = int(args.view_h)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    out_path = Path(args.out)
    frames_dir = Path(args.frames_dir) if args.frames_dir else out_path.parent / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    target_pt = (cx, cy, min(cz, base_z + dz * 0.45))
    cam_positions = {
        "front": (
            cx + fx * (radius * 1.9 + 6.0),
            cy + fy * (radius * 1.9 + 6.0),
            base_z + max(2.2, dz * 0.35),
        ),
        "three_quarter": (
            cx + (fx * 1.4 + rx * 1.2) * (radius + 5.0),
            cy + (fy * 1.4 + ry * 1.2) * (radius + 5.0),
            base_z + max(5.5, dz * 0.75),
        ),
        "aerial": (
            cx + (fx * 0.75 - rx * 0.55) * (radius * 1.8 + 8.0),
            cy + (fy * 0.75 - ry * 0.55) * (radius * 1.8 + 8.0),
            base_z + max(18.0, radius * 1.7),
        ),
    }

    rendered_frames: Dict[str, str] = {}
    for vkey in VIEW_ORDER:
        _look_at(cam_obj, cam_positions[vkey], target_pt)
        fpath = frames_dir / f"{area_id}_{vkey}.png"
        scene.render.filepath = str(fpath.resolve())
        bpy.ops.render.render(write_still=True)
        rendered_frames[vkey] = str(fpath)

    # Restaura cena original intacta
    scene.camera = prev_cam
    for obj, was_hidden in hidden_prev:
        obj.hide_render = was_hidden
    for obj in temp_objs + [cam_obj, sun_obj]:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            if isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
            elif isinstance(data, bpy.types.Camera):
                bpy.data.cameras.remove(data)
            elif isinstance(data, bpy.types.Light):
                bpy.data.lights.remove(data)
    for m in temp_mats:
        if m.users == 0:
            bpy.data.materials.remove(m)

    manifest = {
        "title": area_id,
        "view_size": [int(args.view_w), int(args.view_h)],
        "entries": [
            {
                "id": area_id,
                "dims_str": f"{dx:.1f} x {dy:.1f} x {dz:.1f} m",
                "proxies_label": proxies_label,
                "frames": rendered_frames,
            }
        ],
    }
    manifest_path = frames_dir / f"{area_id}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    try:
        compose_contact_sheet(manifest, out_path)
        print(f"[GATE] Prancha de contato gerada em {out_path}")
    except ImportError:
        print(
            "[GATE] Aviso: Pillow indisponível no Python interno do Blender.\n"
            f"Execute com o Python do sistema:\n"
            f"  python templates/contact_sheet_renderer.py --compose-only "
            f"--manifest {manifest_path} --out {out_path}"
        )


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = _parse_args(argv)
    if args.compose_only:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        out = compose_contact_sheet(manifest, Path(args.out))
        print(f"[GATE] Prancha composta em {out}")
        return
    _run_blender_render(args)


if __name__ == "__main__":
    main()
