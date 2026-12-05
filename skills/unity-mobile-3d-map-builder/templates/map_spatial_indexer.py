"""
Indexador Espacial e Gerador de Grade Aérea X/Y (Regra #0 — Nunca Chute Coordenadas).

Roda em Blender 4.x headless sobre qualquer cena .blend e gera:
  1. <out-dir>/map_registry.json  — inventário completo de objetos MESH, collections,
     bbox_min/bbox_max em espaço de mundo, centróide, dimensões, triângulos e papel
     espacial (asphalt, sidewalk, terrain, building, prop).
  2. <render-out> (ex.: renders/debug_grid_map.png) — planta baixa ortográfica aérea
     com grade métrica X/Y e rótulos legíveis sobre cada quarteirão/edificação.

Uso no Blender headless:
    blender -b blend/city_map.blend --python templates/map_spatial_indexer.py -- \
        --out-dir docs/ --render-out renders/debug_grid_map.png --grid-step 20

Caso o Python interno do Blender não tenha Pillow instalado, o script salva a imagem
ortográfica crua + metadados e você pode desenhar a grade pelo Python do sistema:
    python templates/map_spatial_indexer.py --draw-grid-only \
        --registry docs/map_registry.json \
        --raw-image renders/debug_grid_map_raw.png \
        --render-out renders/debug_grid_map.png --grid-step 20
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


# Palavras-chave genéricas para classificar o papel espacial de cada objeto.
ROLE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "asphalt": ("asphalt", "road", "street", "avenue", "crosswalk", "lane", "pista", "asfalto", "rua", "via"),
    "sidewalk": ("sidewalk", "curb", "calcada", "meiofio", "meio_fio", "canteiro", "median"),
    "terrain": ("terrain", "terreno", "ground", "hill", "morro", "slope", "lot_", "lote_", "patio", "park", "praca"),
    "prop": (
        "prop", "pole", "poste", "lamp", "tree", "arvore", "palm", "palmeira", "bush", "arbusto",
        "bench", "banco", "bin", "lixeira", "wire", "fio", "sign", "placa", "hydrant", "hidrante",
        "bollard", "balizador", "shelter", "abrigo", "rock", "rocha",
    ),
    "building": (
        "building", "bld_", "house", "casa", "block", "tower", "torre", "wall", "muro", "shop",
        "loja", "mall", "school", "escola", "hospital", "warehouse", "galpao", "facade", "fachada",
    ),
}

ROLE_COLORS_RGB: Dict[str, Tuple[int, int, int]] = {
    "asphalt": (70, 75, 85),
    "sidewalk": (165, 165, 155),
    "terrain": (95, 145, 90),
    "building": (225, 145, 70),
    "prop": (90, 195, 235),
    "other": (180, 180, 180),
}


def classify_role(obj_name: str, collections: Sequence[str], materials: Sequence[str]) -> str:
    """Classifica o papel espacial do objeto com base em nome, collection e materiais."""
    haystack = " ".join([obj_name, *collections, *materials]).lower()
    for role in ("asphalt", "sidewalk", "prop", "terrain", "building"):
        if any(kw in haystack for kw in ROLE_KEYWORDS[role]):
            return role
    return "other"


def _parse_cli_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Indexador espacial e grade ortográfica X/Y.")
    parser.add_argument("--out-dir", type=str, default="docs", help="Diretório de saída do map_registry.json.")
    parser.add_argument("--render-out", type=str, default="renders/debug_grid_map.png", help="PNG final com grade X/Y.")
    parser.add_argument("--grid-step", type=float, default=20.0, help="Espaçamento da grade métrica (10 a 20 m).")
    parser.add_argument("--res", type=int, default=2048, help="Resolução quadrada da imagem ortográfica (px).")
    parser.add_argument("--margin", type=float, default=12.0, help="Margem extra ao redor do mapa (m).")
    parser.add_argument("--include-lods", action="store_true", help="Inclui objetos _LOD1/_LOD2 no registro.")
    parser.add_argument("--label-min-size", type=float, default=6.0, help="Tamanho mínimo (m) para exibir rótulo.")
    # Modo standalone (Python do sistema com Pillow)
    parser.add_argument("--draw-grid-only", action="store_true", help="Desenha grade/rótulos sem abrir o Blender.")
    parser.add_argument("--registry", type=str, default="docs/map_registry.json", help="Caminho do registry JSON.")
    parser.add_argument("--raw-image", type=str, default="", help="Render ortográfico cru (opcional).")
    return parser.parse_args(argv)


def draw_grid_overlay(
    registry: Dict[str, Any],
    render_out: Path,
    raw_image_path: Optional[Path] = None,
    grid_step: float = 20.0,
    res: int = 2048,
    label_min_size: float = 6.0,
) -> Path:
    """Desenha grade X/Y, contornos por papel e rótulos sobre a imagem ortográfica (ou canvas limpo)."""
    from PIL import Image, ImageDraw, ImageFont

    cam = registry["ortho_camera"]
    cx, cy = float(cam["center_xy"][0]), float(cam["center_xy"][1])
    ortho_scale = float(cam["ortho_scale_m"])
    half = ortho_scale * 0.5
    xmin, xmax = cx - half, cx + half
    ymin, ymax = cy - half, cy + half

    if raw_image_path is not None and raw_image_path.exists():
        img = Image.open(raw_image_path).convert("RGBA")
        if img.size != (res, res):
            img = img.resize((res, res), Image.Resampling.LANCZOS)
    else:
        img = Image.new("RGBA", (res, res), (28, 32, 38, 255))

    overlay = Image.new("RGBA", (res, res), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    def world_to_px(wx: float, wy: float) -> Tuple[float, float]:
        u = (wx - xmin) / ortho_scale
        v = (ymax - wy) / ortho_scale  # +Y do Blender aponta para cima na planta baixa
        return (u * res, v * res)

    def load_font(size: int) -> Any:
        for candidate in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "arial.ttf", "LiberationSans-Bold.ttf"):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
        return ImageFont.load_default()

    font_grid = load_font(max(14, res // 110))
    font_label = load_font(max(13, res // 125))
    font_title = load_font(max(18, res // 80))

    # 1. Contornos semitransparentes das caixas por papel espacial
    for item in registry["objects"]:
        role = item["role"]
        if role == "prop":
            continue
        bmin = item["bbox_min"]
        bmax = item["bbox_max"]
        p0 = world_to_px(bmin[0], bmax[1])
        p1 = world_to_px(bmax[0], bmin[1])
        r, g, b = ROLE_COLORS_RGB.get(role, ROLE_COLORS_RGB["other"])
        fill_alpha = 55 if raw_image_path and raw_image_path.exists() else 120
        draw.rectangle([p0[0], p0[1], p1[0], p1[1]], fill=(r, g, b, fill_alpha), outline=(r, g, b, 210), width=2)

    # 2. Grade métrica X/Y
    step = max(1.0, float(grid_step))
    x0 = math.floor(xmin / step) * step
    x = x0
    while x <= xmax + 1e-6:
        px, _ = world_to_px(x, ymin)
        is_axis = abs(x) < 1e-6
        color = (255, 80, 80, 210) if is_axis else (255, 255, 255, 95)
        draw.line([(px, 0), (px, res)], fill=color, width=2 if is_axis else 1)
        draw.rectangle([px + 2, 4, px + 62, 24], fill=(15, 18, 22, 195))
        draw.text((px + 5, 6), f"X={x:g}", fill=(255, 230, 120, 255), font=font_grid)
        x += step

    y0 = math.floor(ymin / step) * step
    y = y0
    while y <= ymax + 1e-6:
        _, py = world_to_px(xmin, y)
        is_axis = abs(y) < 1e-6
        color = (80, 255, 120, 210) if is_axis else (255, 255, 255, 95)
        draw.line([(0, py), (res, py)], fill=color, width=2 if is_axis else 1)
        draw.rectangle([4, py + 2, 68, py + 22], fill=(15, 18, 22, 195))
        draw.text((7, py + 4), f"Y={y:g}", fill=(140, 245, 190, 255), font=font_grid)
        y += step

    # 3. Rótulos legíveis de prédios e terrenos principais
    placed_boxes: List[Tuple[float, float, float, float]] = []
    label_candidates = [
        item for item in registry["objects"]
        if item["role"] in ("building", "terrain")
        and max(item["dimensions"][0], item["dimensions"][1]) >= label_min_size
    ]
    label_candidates.sort(key=lambda o: -(o["dimensions"][0] * o["dimensions"][1]))

    for item in label_candidates:
        cx_obj, cy_obj = item["centroid"][0], item["centroid"][1]
        px, py = world_to_px(cx_obj, cy_obj)
        text = item["name"]
        tw = draw.textlength(text, font=font_label)
        th = max(14, res // 115)
        box = (px - tw * 0.5 - 4, py - th * 0.5 - 2, px + tw * 0.5 + 4, py + th * 0.5 + 2)
        if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in placed_boxes):
            continue
        placed_boxes.append(box)
        draw.rectangle(box, fill=(15, 18, 24, 215), outline=(255, 210, 90, 220), width=1)
        draw.text((box[0] + 4, box[1] + 1), text, fill=(255, 248, 220, 255), font=font_label)

    # 4. Barra de legenda no rodapé
    bar_h = 34
    draw.rectangle([0, res - bar_h, res, res], fill=(15, 18, 24, 230))
    legend = (
        f"GRADE X/Y ({step:g} m) | Centro=({cx:.1f}, {cy:.1f}) | "
        f"Escala={ortho_scale:.1f} m | Objetos={len(registry['objects'])} | +Y=Norte  +X=Leste"
    )
    draw.text((12, res - bar_h + 7), legend, fill=(240, 244, 248, 255), font=font_title)

    out_img = Image.alpha_composite(img, overlay).convert("RGB")
    render_out.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(render_out, optimize=True)
    return render_out


def _run_blender_index(args: argparse.Namespace) -> None:
    import bpy
    from mathutils import Vector

    scene = bpy.context.scene
    obj_collections: Dict[str, List[str]] = {}
    for col in bpy.data.collections:
        for obj in col.objects:
            obj_collections.setdefault(obj.name, []).append(col.name)

    entries: List[Dict[str, Any]] = []
    global_min = [math.inf, math.inf, math.inf]
    global_max = [-math.inf, -math.inf, -math.inf]

    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        if obj.type != "MESH":
            continue
        if not args.include_lods and obj.name.endswith(("_LOD1", "_LOD2", "_COL")):
            continue
        if len(obj.data.vertices) == 0:
            continue

        mw = obj.matrix_world
        pts = [mw @ v.co for v in obj.data.vertices]
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        zs = [p.z for p in pts]
        bmin = [round(min(xs), 3), round(min(ys), 3), round(min(zs), 3)]
        bmax = [round(max(xs), 3), round(max(ys), 3), round(max(zs), 3)]
        centroid = [round(0.5 * (bmin[i] + bmax[i]), 3) for i in range(3)]
        dims = [round(bmax[i] - bmin[i], 3) for i in range(3)]
        tris = sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons)
        mats = [m.name for m in obj.data.materials if m is not None]
        cols = sorted(obj_collections.get(obj.name, ["Scene Collection"]))
        role = classify_role(obj.name, cols, mats)

        for i in range(3):
            global_min[i] = min(global_min[i], bmin[i])
            global_max[i] = max(global_max[i], bmax[i])

        entries.append({
            "name": obj.name,
            "collections": cols,
            "role": role,
            "tris": tris,
            "bbox_min": bmin,
            "bbox_max": bmax,
            "centroid": centroid,
            "dimensions": dims,
            "materials": mats,
        })

    if not entries:
        raise RuntimeError("Nenhum objeto MESH encontrado na cena para indexar.")

    cx = 0.5 * (global_min[0] + global_max[0])
    cy = 0.5 * (global_min[1] + global_max[1])
    span_x = global_max[0] - global_min[0]
    span_y = global_max[1] - global_min[1]
    ortho_scale = max(span_x, span_y, 20.0) + 2.0 * float(args.margin)
    cam_z = global_max[2] + max(120.0, ortho_scale * 0.5)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    registry_path = out_dir / "map_registry.json"
    render_out = Path(args.render_out)
    raw_out = render_out.with_name(render_out.stem + "_raw.png")

    role_counts: Dict[str, int] = {}
    for e in entries:
        role_counts[e["role"]] = role_counts.get(e["role"], 0) + 1

    registry: Dict[str, Any] = {
        "source_blend": Path(bpy.data.filepath).name if bpy.data.filepath else "unsaved_scene",
        "unit_system": "1 BU = 1 m (+Z up)",
        "scene_bounds": {
            "min": [round(v, 3) for v in global_min],
            "max": [round(v, 3) for v in global_max],
        },
        "ortho_camera": {
            "center_xy": [round(cx, 3), round(cy, 3)],
            "ortho_scale_m": round(ortho_scale, 3),
            "resolution_px": int(args.res),
        },
        "summary": {
            "object_count": len(entries),
            "total_tris": sum(e["tris"] for e in entries),
            "by_role": role_counts,
        },
        "objects": entries,
    }
    registry_path.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[INDEXER] Gravado {registry_path} ({len(entries)} objetos, {registry['summary']['total_tris']} tris)")

    # Render ortográfico temporário (sem salvar alterações no .blend)
    cam_data = bpy.data.cameras.new("_SpatialIndexer_Cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = ortho_scale
    cam_data.clip_start = 0.5
    cam_data.clip_end = cam_z + 500.0
    cam_obj = bpy.data.objects.new("_SpatialIndexer_Cam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = Vector((cx, cy, cam_z))
    cam_obj.rotation_euler = (0.0, 0.0, 0.0)

    sun_data = bpy.data.lights.new("_SpatialIndexer_Sun", type="SUN")
    sun_data.energy = 3.0
    sun_obj = bpy.data.objects.new("_SpatialIndexer_Sun", sun_data)
    scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(25.0), math.radians(15.0), math.radians(35.0))

    prev_cam = scene.camera
    scene.camera = cam_obj
    # Compatível com Blender 4.2+ (BLENDER_EEVEE_NEXT) e 4.0/4.1 (BLENDER_EEVEE)
    available_engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in available_engines else "BLENDER_EEVEE"
    scene.render.resolution_x = int(args.res)
    scene.render.resolution_y = int(args.res)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    raw_out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(raw_out.resolve())

    bpy.ops.render.render(write_still=True)

    # Limpa objetos temporários
    scene.camera = prev_cam
    bpy.data.objects.remove(cam_obj, do_unlink=True)
    bpy.data.cameras.remove(cam_data, do_unlink=True)
    bpy.data.objects.remove(sun_obj, do_unlink=True)
    bpy.data.lights.remove(sun_data, do_unlink=True)

    try:
        draw_grid_overlay(
            registry=registry,
            render_out=render_out,
            raw_image_path=raw_out,
            grid_step=args.grid_step,
            res=args.res,
            label_min_size=args.label_min_size,
        )
        print(f"[INDEXER] Grade aérea gerada em {render_out}")
    except ImportError:
        print(
            "[INDEXER] Aviso: Pillow não está disponível no Python interno do Blender.\n"
            f"Execute com o Python do sistema:\n"
            f"  python templates/map_spatial_indexer.py --draw-grid-only "
            f"--registry {registry_path} --raw-image {raw_out} "
            f"--render-out {render_out} --grid-step {args.grid_step}"
        )


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = _parse_cli_args(argv)
    if args.draw_grid_only:
        registry = json.loads(Path(args.registry).read_text(encoding="utf-8"))
        raw_path = Path(args.raw_image) if args.raw_image else None
        out = draw_grid_overlay(
            registry=registry,
            render_out=Path(args.render_out),
            raw_image_path=raw_path,
            grid_step=args.grid_step,
            res=args.res,
            label_min_size=args.label_min_size,
        )
        print(f"[INDEXER] Grade aérea gerada em {out}")
        return
    _run_blender_index(args)


if __name__ == "__main__":
    main()
