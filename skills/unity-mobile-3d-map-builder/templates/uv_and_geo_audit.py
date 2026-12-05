"""
Auditoria Automática de UV Stretch, Geometria, LODs, Materiais e Frestas (Blender 4.x).

Valida matematicamente os requisitos mobile antes do Gate Visual:
  1. MAX_UV_STRETCH <= 1.40 (Jacobiano afim + razão de valores singulares s1/s2) e 0 UVs colapsados;
  2. Teto de triângulos LOD0 e proporções saudáveis de LOD1 (~45%) e LOD2 (~15%);
  3. Teto de materiais ativos e ZERO Alpha Blending (`blend_method == 'BLEND'`);
  4. Texturas externas 100% Potência de 2 (POT), lendo cabeçalhos PNG/JPG sem Pillow;
  5. Zero faces de área zero, zero vértices soltos e sonda opcional de frestas na base de muros.

Uso headless:
    blender -b blend/city_map.blend --python templates/uv_and_geo_audit.py -- \
        --out docs/uv_geo_audit.json --max-tris 350000 --max-materials 25 --max-stretch 1.40
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _is_pot(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


def read_image_size(path: Path) -> Optional[Tuple[int, int]]:
    """Lê dimensões de PNG ou JPEG diretamente pelo cabeçalho binário (sem Pillow)."""
    if not path.exists():
        return None
    suffix = path.suffix.lower()
    try:
        data = path.read_bytes()[:65536]
        if suffix == ".png" and data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
        if suffix in (".jpg", ".jpeg") and data[:2] == b"\xff\xd8":
            i, n = 2, len(data)
            while i < n:
                if data[i] != 0xFF:
                    i += 1
                    continue
                while i < n and data[i] == 0xFF:
                    i += 1
                if i >= n:
                    break
                marker = data[i]
                i += 1
                if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                    continue
                if i + 2 > n:
                    break
                seg_len = struct.unpack(">H", data[i:i + 2])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if i + 7 <= n:
                        h, w = struct.unpack(">HH", data[i + 3:i + 7])
                        return int(w), int(h)
                i += seg_len
    except OSError:
        return None
    return None


def audit_uv_stretch_object(
    obj: Any,
    max_allowed: float = 1.40,
    min_face_area: float = 0.02,
    atlas_px: float = 2048.0,
) -> Dict[str, Any]:
    """
    Mede a anisotropia (razão de valores singulares s1/s2) do mapeamento mundo -> UV
    em cada face >= `min_face_area` m², além de detectar faces com UV colapsado.
    """
    from mathutils import Vector

    me = obj.data
    uv_layer = me.uv_layers.get("UVMap") or me.uv_layers.active
    if uv_layer is None:
        return {
            "object": obj.name,
            "has_uv": False,
            "checked_faces": 0,
            "max_stretch": 999.0,
            "collapsed_faces": len(me.polygons),
            "offenders": len(me.polygons),
            "top_offenders": [],
        }

    mw = obj.matrix_world
    worst = 1.0
    checked = 0
    collapsed = 0
    offenders: List[Dict[str, Any]] = []

    for poly in me.polygons:
        pts = [mw @ me.vertices[me.loops[li].vertex_index].co for li in poly.loop_indices]
        uvs = [Vector((uv_layer.data[li].uv.x * atlas_px, uv_layer.data[li].uv.y * atlas_px)) for li in poly.loop_indices]
        if len(pts) < 3:
            continue

        face_area = sum((pts[i] - pts[0]).cross(pts[i + 1] - pts[0]).length * 0.5 for i in range(1, len(pts) - 1))
        if face_area < min_face_area:
            continue

        checked += 1
        face_worst = 1.0
        is_collapsed = False
        for i in range(1, len(pts) - 1):
            e1 = pts[i] - pts[0]
            e2 = pts[i + 1] - pts[0]
            tri_area = e1.cross(e2).length * 0.5
            if tri_area < 1e-4:
                continue
            du1, dv1 = uvs[i].x - uvs[0].x, uvs[i].y - uvs[0].y
            du2, dv2 = uvs[i + 1].x - uvs[0].x, uvs[i + 1].y - uvs[0].y
            det = du1 * dv2 - du2 * dv1
            if abs(det) < 1e-6:
                is_collapsed = True
                face_worst = 999.0
                break
            a = (e1 * dv2 - e2 * dv1) / det
            b = (e2 * du1 - e1 * du2) / det
            p, q, r = a.dot(a), b.dot(b), a.dot(b)
            root = math.sqrt(max((p - q) ** 2 * 0.25 + r * r, 0.0))
            s1 = (p + q) * 0.5 + root
            s2 = max((p + q) * 0.5 - root, 1e-18)
            ratio = math.sqrt(s1 / s2)
            face_worst = max(face_worst, ratio)

        if is_collapsed:
            collapsed += 1
        worst = max(worst, face_worst)
        if face_worst > max_allowed + 1e-4:
            c = mw @ poly.center
            offenders.append({
                "face_index": poly.index,
                "stretch": round(min(face_worst, 999.0), 3),
                "area_m2": round(face_area, 3),
                "center": [round(c.x, 2), round(c.y, 2), round(c.z, 2)],
            })

    offenders.sort(key=lambda d: -d["stretch"])
    return {
        "object": obj.name,
        "has_uv": True,
        "checked_faces": checked,
        "max_stretch": round(min(worst, 999.0), 4),
        "collapsed_faces": collapsed,
        "offenders": len(offenders),
        "top_offenders": offenders[:5],
    }


def audit_geometry_object(obj: Any) -> Dict[str, Any]:
    """Verifica faces degeneradas, vértices soltos, presença de UV/Col e contagem de triângulos."""
    import bmesh

    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    zero_area = sum(1 for f in bm.faces if f.calc_area() < 1e-6)
    loose_verts = sum(1 for v in bm.verts if not v.link_faces)
    bm.free()

    tris = sum(max(0, len(p.vertices) - 2) for p in me.polygons)
    return {
        "object": obj.name,
        "tris": tris,
        "zero_area_faces": zero_area,
        "loose_verts": loose_verts,
        "has_uv": (me.uv_layers.get("UVMap") or me.uv_layers.active) is not None,
        "has_col": me.color_attributes.get("Col") is not None,
        "materials": [m.name for m in me.materials if m is not None],
    }


def audit_lod_ratios(objs: Sequence[Any]) -> List[Dict[str, Any]]:
    """Agrupa objetos `Base_LOD0/1/2` e verifica reduções esperadas (LOD1 ~45%, LOD2 ~15%)."""
    groups: Dict[str, Dict[str, int]] = {}
    for o in objs:
        for suffix in ("_LOD0", "_LOD1", "_LOD2"):
            if o.name.endswith(suffix):
                base = o.name[:-5]
                tris = sum(max(0, len(p.vertices) - 2) for p in o.data.polygons)
                groups.setdefault(base, {})[suffix[1:]] = tris
                break

    summary: List[Dict[str, Any]] = []
    for base, counts in sorted(groups.items()):
        t0 = counts.get("LOD0", 0)
        t1 = counts.get("LOD1", 0)
        t2 = counts.get("LOD2", 0)
        r1 = round(t1 / t0, 3) if t0 > 0 and "LOD1" in counts else None
        r2 = round(t2 / t0, 3) if t0 > 0 and "LOD2" in counts else None
        warnings: List[str] = []
        if t0 == 0:
            warnings.append("missing_LOD0")
        if r1 is not None and r1 > 0.65:
            warnings.append(f"LOD1_heavy({r1:.2f})")
        if r2 is not None and r2 > 0.30:
            warnings.append(f"LOD2_heavy({r2:.2f})")
        summary.append({
            "group": base,
            "LOD0": t0,
            "LOD1": t1,
            "LOD2": t2,
            "lod1_ratio": r1,
            "lod2_ratio": r2,
            "warnings": warnings,
        })
    return summary


def probe_wall_base_gaps(
    wall_objs: Sequence[Any],
    ground_objs: Sequence[Any],
    max_gap_m: float = 0.01,
) -> List[Dict[str, Any]]:
    """Sonda frestas entre a base de muros/paredes e a malha real de piso/calçada."""
    import bmesh
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    if not wall_objs or not ground_objs:
        return []

    bm = bmesh.new()
    for g in ground_objs:
        tmp = bmesh.new()
        tmp.from_mesh(g.data)
        tmp.transform(g.matrix_world)
        vmap = {v.index: bm.verts.new(v.co) for v in tmp.verts}
        for f in tmp.faces:
            try:
                bm.faces.new([vmap[v.index] for v in f.verts])
            except ValueError:
                pass
        tmp.free()
    ground_bvh = BVHTree.FromBMesh(bm)
    bm.free()

    gaps: List[Dict[str, Any]] = []
    for obj in wall_objs:
        mw = obj.matrix_world
        me = obj.data
        for poly in me.polygons:
            n_world = (mw.to_3x3() @ poly.normal).normalized()
            if abs(n_world.z) > 0.25:
                continue
            pts = [mw @ me.vertices[vi].co for vi in poly.vertices]
            z_lo = min(p.z for p in pts)
            z_hi = max(p.z for p in pts)
            if z_lo > 0.50 or (z_hi - z_lo) < 0.40:
                continue
            cx = sum(p.x for p in pts) / len(pts)
            cy = sum(p.y for p in pts) / len(pts)
            probe = Vector((cx, cy, z_lo + 1.0)) + n_world * 0.03
            hit = ground_bvh.ray_cast(probe, Vector((0.0, 0.0, -1.0)), 4.0)
            if hit[0] is not None:
                gap = z_lo - float(hit[0].z)
                if gap > max_gap_m:
                    gaps.append({
                        "object": obj.name,
                        "face_index": poly.index,
                        "gap_mm": round(gap * 1000.0, 1),
                        "xy": [round(cx, 2), round(cy, 2)],
                    })
    return gaps


def main() -> int:
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Auditoria completa de UV stretch, geometria e materiais.")
    parser.add_argument("--out", type=str, default="docs/uv_geo_audit.json", help="Arquivo JSON de saída.")
    parser.add_argument("--max-stretch", type=float, default=1.40, help="Limite máximo de UV stretch.")
    parser.add_argument("--max-tris", type=int, default=350000, help="Teto total de triângulos LOD0.")
    parser.add_argument("--max-materials", type=int, default=25, help="Teto de materiais ativos.")
    parser.add_argument("--only-prefix", type=str, default="", help="Auditar apenas objetos com este prefixo.")
    args = parser.parse_args(argv)

    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    if args.only_prefix:
        meshes = [o for o in meshes if o.name.startswith(args.only_prefix)]

    lod0_meshes = [o for o in meshes if not o.name.endswith(("_LOD1", "_LOD2", "_COL"))]
    uv_reports = [audit_uv_stretch_object(o, max_allowed=args.max_stretch) for o in lod0_meshes]
    geo_reports = [audit_geometry_object(o) for o in meshes]
    lod_reports = audit_lod_ratios(meshes)

    total_lod0_tris = sum(g["tris"] for g in geo_reports if not g["object"].endswith(("_LOD1", "_LOD2", "_COL")))
    active_mats = sorted({m for g in geo_reports for m in g["materials"]})
    alpha_blend_mats = [
        m.name for m in bpy.data.materials
        if m.name in active_mats and getattr(m, "blend_method", "OPAQUE") == "BLEND"
    ]

    non_pot_textures: List[Dict[str, Any]] = []
    for img in bpy.data.images:
        if img.users == 0 or not img.filepath:
            continue
        p = Path(bpy.path.abspath(img.filepath))
        dims = read_image_size(p)
        if dims is not None and not (_is_pot(dims[0]) and _is_pot(dims[1])):
            non_pot_textures.append({"image": p.name, "size": list(dims)})

    wall_objs = [o for o in lod0_meshes if any(k in o.name.lower() for k in ("wall", "muro"))]
    ground_objs = [o for o in lod0_meshes if any(k in o.name.lower() for k in ("sidewalk", "calcada", "terrain", "terreno", "ground"))]
    wall_gaps = probe_wall_base_gaps(wall_objs, ground_objs)

    max_stretch = max((r["max_stretch"] for r in uv_reports), default=1.0)
    total_collapsed = sum(r["collapsed_faces"] for r in uv_reports)
    total_zero_area = sum(g["zero_area_faces"] for g in geo_reports)
    total_loose = sum(g["loose_verts"] for g in geo_reports)

    passed = (
        max_stretch <= args.max_stretch + 1e-4
        and total_collapsed == 0
        and total_lod0_tris <= args.max_tris
        and len(active_mats) <= args.max_materials
        and len(alpha_blend_mats) == 0
        and len(non_pot_textures) == 0
        and total_zero_area == 0
        and total_loose == 0
        and len(wall_gaps) == 0
    )

    report = {
        "passed": passed,
        "metrics": {
            "MAX_UV_STRETCH": round(max_stretch, 4),
            "COLLAPSED_UV_FACES": total_collapsed,
            "TOTAL_LOD0_TRIS": total_lod0_tris,
            "MAX_TRIS_BUDGET": args.max_tris,
            "ACTIVE_MATERIALS": len(active_mats),
            "MAX_MATERIALS_BUDGET": args.max_materials,
            "ALPHA_BLENDING_MATERIALS": len(alpha_blend_mats),
            "NON_POT_TEXTURES": len(non_pot_textures),
            "ZERO_AREA_FACES": total_zero_area,
            "LOOSE_VERTS": total_loose,
            "WALL_BASE_GAPS": len(wall_gaps),
        },
        "alpha_blend_materials": alpha_blend_mats,
        "non_pot_textures": non_pot_textures,
        "wall_base_gaps": wall_gaps[:20],
        "lod_groups": lod_reports,
        "uv_offenders": [r for r in uv_reports if r["offenders"] > 0],
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[AUDIT] passed={passed} stretch={max_stretch:.3f} tris={total_lod0_tris} mats={len(active_mats)} -> {out_path}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
