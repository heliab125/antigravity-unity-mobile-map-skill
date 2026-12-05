"""
Guarda de Aterramento, Orientação, Colisão e Target Lock (Blender 4.x).

Expõe funções reutilizáveis para impedir bugs espaciais antes do Gate Visual:
  - build_world_bvh(objs)                  -> BVHTree em espaço de mundo
  - raycast_ground_z(walk_bvh, x, y, ...)  -> altura real Z do piso/terreno (com apoio em rampa)
  - align_rotation_to_road(local_dir, v_to_road) -> rot_z exato + validação dot >= 0.92
  - check_orientation_dot(local_dir, rot_z, v_to_road, min_dot=0.92)
  - check_asphalt_intrusion(asphalt_bvh, x, y)   -> PROPS_ON_ASPHALT == 0
  - check_bvh_overlaps(obstacles_bvh, x, y, z)   -> OVERLAPS_WITH_BUILDINGS == 0
  - check_driveway_clearance(x, y, driveways)    -> desobstrução de garagens/entradas
  - snapshot_scene_scope() / verify_target_lock() -> OUT_OF_TARGET_SCOPE == 0

Uso em modo CLI headless:
    blender -b blend/city_map.blend --python templates/grounding_and_collision_guard.py -- \
        --zones docs/block_a1_zones.json --props-json docs/props_layout.json \
        --out docs/spatial_guard_report.json
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


def _vec2_normalize(vx: float, vy: float) -> Tuple[float, float]:
    length = math.hypot(vx, vy)
    if length < 1e-9:
        raise ValueError("Vetor 2D nulo não pode ser normalizado.")
    return (vx / length, vy / length)


def build_world_bvh(objs: Sequence[Any]) -> Any:
    """Constrói uma BVHTree combinada em espaço de mundo a partir de objetos MESH do Blender."""
    import bmesh
    from mathutils.bvhtree import BVHTree

    bm = bmesh.new()
    for obj in objs:
        if obj is None or obj.type != "MESH" or len(obj.data.polygons) == 0:
            continue
        me = obj.to_mesh()
        tmp = bmesh.new()
        tmp.from_mesh(me)
        mw = obj.matrix_world
        for v in tmp.verts:
            v.co = mw @ v.co
        vmap = {v.index: bm.verts.new(v.co) for v in tmp.verts}
        for f in tmp.faces:
            try:
                bm.faces.new([vmap[v.index] for v in f.verts])
            except ValueError:
                pass
        tmp.free()
        obj.to_mesh_clear()
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree


def raycast_ground_z(
    walk_bvh: Any,
    x: float,
    y: float,
    z_top: float = 120.0,
    max_dist: float = 250.0,
    foot_radius: float = 0.14,
    max_step_delta: float = 0.12,
    use_min_corner: bool = True,
) -> Optional[float]:
    """
    Consulta a altura real Z do piso/terreno via raycast vertical.
    Em pisos inclinados, também testa 4 pontos a `foot_radius` ao redor do centro
    e retorna o menor Z estável para que nenhuma quina do objeto flutue.
    """
    hit_c = walk_bvh.ray_cast((x, y, z_top), (0.0, 0.0, -1.0), max_dist)
    if hit_c[0] is None:
        return None
    zc = float(hit_c[0].z)
    if not use_min_corner or foot_radius <= 0.0:
        return zc

    samples = [zc]
    for ox, oy in ((foot_radius, 0.0), (-foot_radius, 0.0), (0.0, foot_radius), (0.0, -foot_radius)):
        h = walk_bvh.ray_cast((x + ox, y + oy, z_top), (0.0, 0.0, -1.0), max_dist)
        if h[0] is not None and abs(float(h[0].z) - zc) <= max_step_delta:
            samples.append(float(h[0].z))
    return min(samples)


def align_rotation_to_road(
    local_front_or_arm: Tuple[float, float],
    v_to_road: Tuple[float, float],
    min_dot: float = 0.92,
) -> Tuple[float, float]:
    """
    Calcula o ângulo `rot_z` (radianos) que alinha o vetor local da frente/braço do
    asset ao vetor `v_to_road` apontando para o eixo da pista, e valida `dot >= min_dot`.
    Retorna `(rot_z, dot_verificado)`.
    """
    lx, ly = _vec2_normalize(local_front_or_arm[0], local_front_or_arm[1])
    vx, vy = _vec2_normalize(v_to_road[0], v_to_road[1])
    rot_z = math.atan2(vy, vx) - math.atan2(ly, lx)
    rot_z = (rot_z + math.pi) % (2.0 * math.pi) - math.pi
    dot = check_orientation_dot((lx, ly), rot_z, (vx, vy), min_dot=min_dot)
    return rot_z, dot


def check_orientation_dot(
    local_front_or_arm: Tuple[float, float],
    rot_z: float,
    v_to_road: Tuple[float, float],
    min_dot: float = 0.92,
    raise_on_fail: bool = False,
) -> float:
    """
    Rotaciona o vetor local 2D pelo ângulo `rot_z` e retorna `dot(world_dir, v_to_road)`.
    Com `min_dot = 0.92`, o desvio angular máximo permitido é ~23°.
    """
    lx, ly = _vec2_normalize(local_front_or_arm[0], local_front_or_arm[1])
    vx, vy = _vec2_normalize(v_to_road[0], v_to_road[1])
    wx = math.cos(rot_z) * lx - math.sin(rot_z) * ly
    wy = math.sin(rot_z) * lx + math.cos(rot_z) * ly
    dot = wx * vx + wy * vy
    if raise_on_fail and dot < min_dot:
        raise AssertionError(f"Orientação inválida: dot={dot:.4f} < {min_dot:.2f}")
    return dot


def check_asphalt_intrusion(
    asphalt_bvh: Any,
    x: float,
    y: float,
    clearance_radius: float = 0.0,
    z_top: float = 120.0,
    max_dist: float = 250.0,
) -> bool:
    """Retorna True se o ponto (ou sua margem `clearance_radius`) invade a malha de asfalto."""
    offsets = [(0.0, 0.0)]
    if clearance_radius > 0.0:
        r = float(clearance_radius)
        offsets.extend([(r, 0.0), (-r, 0.0), (0.0, r), (0.0, -r)])
    for ox, oy in offsets:
        hit = asphalt_bvh.ray_cast((x + ox, y + oy, z_top), (0.0, 0.0, -1.0), max_dist)
        if hit[0] is not None:
            return True
    return False


def check_bvh_overlaps(
    obstacles_bvh: Any,
    x: float,
    y: float,
    z: float,
    radius_xy: float = 0.25,
    z_probe_offset: float = 0.45,
    z_tol: float = 0.35,
) -> bool:
    """Retorna True se o volume próximo ao ponto colide com paredes, prédios ou obstáculos."""
    probe = (x, y, z + z_probe_offset)
    search_r = max(radius_xy, z_tol) + 0.05
    hits = obstacles_bvh.find_nearest_range(probe, search_r)
    for loc, _nrm, _idx, _dist in hits:
        if math.hypot(loc.x - x, loc.y - y) < radius_xy and abs(loc.z - (z + z_probe_offset)) < z_tol:
            return True
    return False


def check_driveway_clearance(
    x: float,
    y: float,
    driveways: Sequence[Dict[str, Any]],
    extra_margin: float = 0.50,
) -> Optional[str]:
    """
    Verifica se `(x, y)` bloqueia alguma boca de garagem ou entrada de estacionamento.
    Cada entrada em `driveways` deve conter `name`, `center_xy`, `width_m` e `depth_m`
    (ou `bbox_xy: [x0, x1, y0, y1]`). Retorna o nome da entrada invadida ou None.
    """
    for dw in driveways:
        if "bbox_xy" in dw:
            x0, x1, y0, y1 = [float(v) for v in dw["bbox_xy"]]
            if (x0 - extra_margin) <= x <= (x1 + extra_margin) and (y0 - extra_margin) <= y <= (y1 + extra_margin):
                return str(dw.get("name", "driveway"))
        elif "center_xy" in dw:
            cx, cy = float(dw["center_xy"][0]), float(dw["center_xy"][1])
            hw = 0.5 * float(dw.get("width_m", 5.0)) + extra_margin
            hd = 0.5 * float(dw.get("depth_m", 4.0)) + extra_margin
            if abs(x - cx) <= hw and abs(y - cy) <= hd:
                return str(dw.get("name", "driveway"))
    return None


def snapshot_scene_scope() -> Dict[str, Dict[str, Any]]:
    """
    Captura assinatura leve de todos os objetos MESH atuais para o Target Lock.
    Salve antes da construção e passe depois para `verify_target_lock()`.
    """
    import bpy

    snap: Dict[str, Dict[str, Any]] = {}
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        mw = obj.matrix_world
        pts = [mw @ v.co for v in obj.data.vertices]
        if pts:
            bmin = [round(min(p[i] for p in pts), 4) for i in range(3)]
            bmax = [round(max(p[i] for p in pts), 4) for i in range(3)]
        else:
            bmin = [0.0, 0.0, 0.0]
            bmax = [0.0, 0.0, 0.0]
        snap[obj.name] = {
            "verts": len(obj.data.vertices),
            "polys": len(obj.data.polygons),
            "bbox_min": bmin,
            "bbox_max": bmax,
        }
    return snap


def _matches_any_pattern(name: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in patterns)


def verify_target_lock(
    before_snapshot: Dict[str, Dict[str, Any]],
    target_patterns: Sequence[str],
    after_snapshot: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Garante que NENHUM objeto fora de `target_patterns` foi criado, apagado ou modificado.
    Exige `OUT_OF_TARGET_SCOPE == 0`.
    """
    after = after_snapshot if after_snapshot is not None else snapshot_scene_scope()
    violations: List[Dict[str, Any]] = []

    all_names = sorted(set(before_snapshot.keys()) | set(after.keys()))
    for name in all_names:
        if _matches_any_pattern(name, target_patterns):
            continue
        in_before = name in before_snapshot
        in_after = name in after
        if in_before and not in_after:
            violations.append({"object": name, "reason": "deleted_outside_scope"})
        elif in_after and not in_before:
            violations.append({"object": name, "reason": "created_outside_scope"})
        elif before_snapshot[name] != after[name]:
            violations.append({
                "object": name,
                "reason": "modified_outside_scope",
                "before": before_snapshot[name],
                "after": after[name],
            })

    return {
        "OUT_OF_TARGET_SCOPE": len(violations),
        "passed": len(violations) == 0,
        "violations": violations,
    }


def _select_role_objects(
    all_objs: Sequence[Any],
    explicit_names: Sequence[str],
    keywords: Sequence[str],
) -> List[Any]:
    out = []
    explicit_set = set(explicit_names)
    for o in all_objs:
        low = o.name.lower()
        if o.name in explicit_set or any(kw in low for kw in keywords):
            out.append(o)
    return out


def run_cli_audit(argv: List[str]) -> int:
    import bpy

    parser = argparse.ArgumentParser(description="Auditoria espacial de aterramento, colisão e orientação.")
    parser.add_argument("--zones", type=str, required=True, help="Contrato JSON da zona (docs/<area>_zones.json).")
    parser.add_argument("--props-json", type=str, required=True, help="JSON com lista de props posicionados.")
    parser.add_argument("--before-snapshot", type=str, default="", help="Snapshot JSON pré-edição p/ Target Lock.")
    parser.add_argument("--out", type=str, default="docs/spatial_guard_report.json", help="Relatório JSON de saída.")
    parser.add_argument("--max-float", type=float, default=0.02, help="Tolerância máxima de flutuação Z (m).")
    parser.add_argument("--min-dot", type=float, default=0.92, help="Produto escalar mínimo de orientação.")
    args = parser.parse_args(argv)

    zones = json.loads(Path(args.zones).read_text(encoding="utf-8"))
    props_doc = json.loads(Path(args.props_json).read_text(encoding="utf-8"))
    items = props_doc.get("items", props_doc.get("props", [])) + props_doc.get("poles", [])

    all_meshes = [
        o for o in bpy.data.objects
        if o.type == "MESH" and not o.name.endswith(("_LOD1", "_LOD2", "_COL"))
    ]
    asphalt_objs = _select_role_objects(
        all_meshes,
        zones.get("asphalt_objects", []),
        ("asphalt", "road", "street", "avenue", "crosswalk", "asfalto", "pista"),
    )
    walk_objs = _select_role_objects(
        all_meshes,
        zones.get("walkable_objects", []),
        ("sidewalk", "calcada", "terrain", "terreno", "ground", "hill", "patio", "block_interior"),
    )
    non_obs = {o.name for o in asphalt_objs} | {o.name for o in walk_objs}
    prop_prefixes = ("prop_", "poste_", "pole_", "wire_", "tree_", "bush_", "palm_")
    obs_objs = [
        o for o in all_meshes
        if o.name not in non_obs and not o.name.lower().startswith(prop_prefixes)
    ]

    asphalt_bvh = build_world_bvh(asphalt_objs)
    walk_bvh = build_world_bvh(walk_objs)
    obstacles_bvh = build_world_bvh(obs_objs)
    driveways = zones.get("driveway_openings", [])

    on_asphalt: List[str] = []
    overlaps: List[str] = []
    wrong_way: List[Dict[str, Any]] = []
    floating: List[Dict[str, Any]] = []
    driveway_hits: List[Dict[str, Any]] = []

    for it in items:
        pid = str(it.get("id", "unnamed"))
        x, y, z = float(it["x"]), float(it["y"]), float(it["z"])
        if check_asphalt_intrusion(asphalt_bvh, x, y, clearance_radius=float(it.get("clearance_r", 0.0))):
            on_asphalt.append(pid)
        if check_bvh_overlaps(obstacles_bvh, x, y, z, radius_xy=float(it.get("radius_xy", 0.22))):
            overlaps.append(pid)
        dw_hit = check_driveway_clearance(x, y, driveways)
        if dw_hit is not None:
            driveway_hits.append({"id": pid, "driveway": dw_hit})

        gz = raycast_ground_z(walk_bvh, x, y)
        if gz is None:
            floating.append({"id": pid, "reason": "no_walkable_surface", "z": z})
        elif abs(z - gz) > args.max_float:
            floating.append({"id": pid, "z": round(z, 4), "ground_z": round(gz, 4), "diff": round(abs(z - gz), 4)})

        if "v_to_road" in it and "local_front_dir" in it and "rot_z" in it:
            dot = check_orientation_dot(tuple(it["local_front_dir"]), float(it["rot_z"]), tuple(it["v_to_road"]), args.min_dot)
            if dot < args.min_dot:
                wrong_way.append({"id": pid, "dot": round(dot, 4), "min_dot": args.min_dot})

    target_lock_res = {"OUT_OF_TARGET_SCOPE": 0, "passed": True, "violations": []}
    if args.before_snapshot:
        before = json.loads(Path(args.before_snapshot).read_text(encoding="utf-8"))
        target_lock_res = verify_target_lock(before, zones.get("target_objects", []))

    passed = (
        len(on_asphalt) == 0
        and len(overlaps) == 0
        and len(wrong_way) == 0
        and len(floating) == 0
        and len(driveway_hits) == 0
        and target_lock_res["passed"]
    )
    report = {
        "passed": passed,
        "checked_items": len(items),
        "PROPS_ON_ASPHALT": len(on_asphalt),
        "OVERLAPS_WITH_BUILDINGS": len(overlaps),
        "WRONG_WAY_ORIENTATIONS": len(wrong_way),
        "GROUNDING_FLOAT_VIOLATIONS": len(floating),
        "DRIVEWAY_INTRUSIONS": len(driveway_hits),
        "OUT_OF_TARGET_SCOPE": target_lock_res["OUT_OF_TARGET_SCOPE"],
        "details": {
            "on_asphalt": on_asphalt[:25],
            "overlaps": overlaps[:25],
            "wrong_way": wrong_way[:25],
            "floating": floating[:25],
            "driveway_hits": driveway_hits[:25],
            "target_lock_violations": target_lock_res["violations"][:25],
        },
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[GUARD] passed={passed} -> {out_path}")
    return 0 if passed else 1


if __name__ == "__main__":
    cli_argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    raise SystemExit(run_cli_audit(cli_argv))
