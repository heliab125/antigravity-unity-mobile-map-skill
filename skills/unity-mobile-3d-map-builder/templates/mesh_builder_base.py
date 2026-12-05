"""
MeshBuilder Determinístico e Seguro para Blender 4.x (Unity Mobile).

Destaques de engenharia:
  1. Evita o crash nativo (tbbmalloc / realocação de CustomData no Blender 4.x):
     cria TODAS as camadas de loop (`UVMap` + `Col`) antes de obter referências e
     gravar em lote com `foreach_set`.
  2. Mapeamento UV isométrico automático em atlas 2048x2048 (`bleed_px = 4`,
     `UV_INSET_PX = 2.0`), garantindo `MAX_UV_STRETCH <= 1.40` por construção.
  3. Suporte nativo a Vertex Color `"Col"` (`BYTE_COLOR`, `CORNER`) para AO falso,
     umidade no rodapé e sombra sob beirais sem custo de luz dinâmica.
  4. Atribuição de materiais estritamente pelo NOME (`ensure_mat_slot_by_name`),
     nunca por índice fixo.
  5. Utilitários de parede em painéis modulares (`add_wall_panels`) e recorte limpo
     por planos (`bisect_cut_polygon`) sem CDT nem modificadores booleanos.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


UV_INSET_PX = 2.0  # recuo seguro dentro do rect quando bleed_px == 4


class AtlasManifest:
    """Carrega o JSON de atlas (`rects`, `tile_m`, `atlas_size`) e calcula coordenadas UV."""

    def __init__(self, json_path: Path):
        data = json.loads(Path(json_path).read_text(encoding="utf-8"))
        self.atlas_w = float(data["atlas_size"][0])
        self.atlas_h = float(data["atlas_size"][1])
        self.rects: Dict[str, Tuple[float, float, float, float]] = {
            k: tuple(float(v) for v in rect) for k, rect in data["rects"].items()
        }
        self.subrects: Dict[str, Tuple[float, float, float, float]] = {
            k: tuple(float(v) for v in rect) for k, rect in data.get("subrects", {}).items()
        }
        self.tile_m: Dict[str, Tuple[float, float]] = {
            k: (float(v[0]), float(v[1])) for k, v in data.get("tile_m", {}).items()
        }

    def get_rect_px(self, name: str) -> Tuple[float, float, float, float]:
        if name in self.rects:
            return self.rects[name]
        if name in self.subrects:
            return self.subrects[name]
        raise KeyError(f"Slot de atlas não encontrado: {name!r}")

    def get_tile_m(self, name: str) -> Tuple[float, float]:
        return self.tile_m.get(name, (3.0, 3.0))

    def rect_uv(self, name: str, inset_px: float = UV_INSET_PX) -> Tuple[float, float, float, float]:
        """Retorna `(u0, u1, v0, v1)` em espaço UV do Blender (origem no canto inferior esquerdo)."""
        x, y, w, h = self.get_rect_px(name)
        i = min(float(inset_px), w * 0.25, h * 0.25)
        u0 = (x + i) / self.atlas_w
        u1 = (x + w - i) / self.atlas_w
        v0 = 1.0 - (y + h - i) / self.atlas_h
        v1 = 1.0 - (y + i) / self.atlas_h
        return (u0, u1, v0, v1)


def ensure_mat_slot_by_name(obj: Any, mat_name: str) -> int:
    """Atribui o slot de material estritamente pelo nome canônico (nunca por índice fixo)."""
    import bpy

    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        raise KeyError(f"Material {mat_name!r} não encontrado em bpy.data.materials.")
    for idx, m in enumerate(obj.data.materials):
        if m is not None and m.name == mat_name:
            return idx
    obj.data.materials.append(mat)
    return len(obj.data.materials) - 1


def make_opaque_atlas_material(
    mat_name: str,
    image_path: Path,
    roughness: float = 0.90,
    preview_multiply_col: bool = True,
    col_strength: float = 0.65,
) -> Any:
    """Cria ou recupera um material opaco (Zero Alpha Blending) pronto para prévia e FBX."""
    import bpy

    mat = bpy.data.materials.get(mat_name)
    if mat is not None:
        return mat

    mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = True
    mat.blend_method = "OPAQUE"
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (320, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (40, 0)
    bsdf.inputs["Roughness"].default_value = float(roughness)
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.15

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.location = (-520, 80)
    tex.extension = "EXTEND"
    tex.interpolation = "Linear"
    if Path(image_path).exists():
        img = bpy.data.images.load(str(Path(image_path).resolve()), check_existing=True)
        img.alpha_mode = "NONE"
        tex.image = img

    if preview_multiply_col:
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        vcol.location = (-520, -220)

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = max(0.0, min(1.0, float(col_strength)))
        mix.location = (-210, 0)

        nt.links.new(tex.outputs["Color"], mix.inputs[6])
        nt.links.new(vcol.outputs["Color"], mix.inputs[7])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


class MeshBuilder:
    """
    Acumula faces em espaço de mundo, solda vértices coincidentes com precisão
    determinística (0,5 mm) e grava `UVMap` + `Col` com segurança no Blender 4.x.
    """

    def __init__(self, name: str, atlas: AtlasManifest, weld_precision: int = 2000):
        self.name = name
        self.atlas = atlas
        self.weld_precision = int(weld_precision)
        self.verts: List[Tuple[float, float, float]] = []
        self.vindex: Dict[Tuple[int, int, int], int] = {}
        self.faces: List[List[int]] = []
        self.uvs: List[List[Tuple[float, float]]] = []
        self.cols: List[List[float]] = []
        self.tags: List[str] = []

    def v(self, p: Sequence[float]) -> int:
        s = self.weld_precision
        key = (round(p[0] * s), round(p[1] * s), round(p[2] * s))
        idx = self.vindex.get(key)
        if idx is None:
            idx = len(self.verts)
            self.verts.append((float(p[0]), float(p[1]), float(p[2])))
            self.vindex[key] = idx
        return idx

    def add_face(
        self,
        pts: Sequence[Sequence[float]],
        slot: str,
        frame: Tuple[Sequence[float], Sequence[float]],
        origin: Optional[Tuple[float, float]] = None,
        cols: Optional[Sequence[float]] = None,
        v_anchor: str = "bottom",
        mode: str = "isometric",
        tag: str = "",
    ) -> bool:
        """
        Adiciona um polígono `pts` em espaço de mundo.
        - `frame = (U_dir, V_dir)`: vetores unitários ortogonais definindo os eixos da textura.
        - `mode = "isometric"`: escala uniforme (stretch = 1.0 garantido). Se a face exceder
          `tile_m`, reduz a escala uniformemente para caber dentro do tile sem distorcer.
        - `mode = "cover"`: recorte proporcional centralizado em superfícies lisas.
        - `mode = "fit"`: encaixa o tile inteiro (use apenas quando a proporção da face já
          corresponde à proporção do tile, ex.: porta, janela ou placa).
        """
        from mathutils import Vector

        if len(pts) < 3:
            return False
        raw_idx = [self.v(p) for p in pts]
        clean: List[int] = []
        for i in raw_idx:
            if not clean or clean[-1] != i:
                clean.append(i)
        if len(clean) > 1 and clean[0] == clean[-1]:
            clean.pop()
        if len(clean) < 3 or len(set(clean)) < len(clean):
            return False

        verts_vec = [Vector(self.verts[i]) for i in clean]
        normal = Vector((0.0, 0.0, 0.0))
        for a, b in zip(verts_vec, verts_vec[1:] + verts_vec[:1]):
            normal += a.cross(b)
        if normal.length * 0.5 < 1e-5:
            return False

        u_axis = Vector(frame[0]).normalized()
        v_axis = Vector(frame[1]).normalized()
        loc = [(p.dot(u_axis), p.dot(v_axis)) for p in verts_vec]
        umin = min(c[0] for c in loc)
        umax = max(c[0] for c in loc)
        vmin = min(c[1] for c in loc)
        vmax = max(c[1] for c in loc)
        w = max(umax - umin, 1e-6)
        h = max(vmax - vmin, 1e-6)

        u0, u1, v0, v1 = self.atlas.rect_uv(slot)
        _, _, rpx_w, rpx_h = self.atlas.get_rect_px(slot)
        tw, th = self.atlas.get_tile_m(slot)

        face_uv: List[Tuple[float, float]] = []
        if mode == "fit":
            for lu, lv in loc:
                tu = min(max((lu - umin) / w, 0.0), 1.0)
                tv = min(max((lv - vmin) / h, 0.0), 1.0)
                face_uv.append((u0 + tu * (u1 - u0), v0 + tv * (v1 - v0)))
        elif mode == "cover":
            # Recorte proporcional mantendo exatamente a razão de pixels do slot (stretch = 1.0)
            tile_aspect = rpx_w / max(rpx_h, 1.0)
            face_aspect = w / h
            if face_aspect >= tile_aspect:
                su, sv = 1.0, tile_aspect / face_aspect
            else:
                su, sv = face_aspect / tile_aspect, 1.0
            cu = 0.5 * (1.0 - su)
            cv = 0.0 if v_anchor == "bottom" else (1.0 - sv if v_anchor == "top" else 0.5 * (1.0 - sv))
            for lu, lv in loc:
                tu = cu + ((lu - umin) / w) * su
                tv = cv + ((lv - vmin) / h) * sv
                face_uv.append((u0 + tu * (u1 - u0), v0 + tv * (v1 - v0)))
        else:
            # Modo isométrico padrão: escala uniforme em metros/tile
            scale = 1.0
            if w > tw * 1.0001 or h > th * 1.0001:
                scale = 1.0 / max(w / tw, h / th)
            if (
                origin is not None
                and scale == 1.0
                and origin[0] - 1e-6 <= umin
                and umax <= origin[0] + tw + 1e-6
                and origin[1] - 1e-6 <= vmin
                and vmax <= origin[1] + th + 1e-6
            ):
                ou, ov = origin
            else:
                ou = umin
                ov = (vmax - th) if (v_anchor == "top" and scale == 1.0) else vmin
            for lu, lv in loc:
                tu = min(max((lu - ou) * scale / tw, 0.0), 1.0)
                tv = min(max((lv - ov) * scale / th, 0.0), 1.0)
                face_uv.append((u0 + tu * (u1 - u0), v0 + tv * (v1 - v0)))

        self.faces.append(clean)
        self.uvs.append(face_uv)
        if cols is None:
            col_vals = [1.0] * len(clean)
        elif len(cols) != len(clean):
            avg = float(sum(cols) / max(len(cols), 1))
            col_vals = [avg] * len(clean)
        else:
            col_vals = [float(c) for c in cols]
        self.cols.append(col_vals)
        self.tags.append(tag)
        return True

    def add_wall_panels(
        self,
        p0_xy: Tuple[float, float],
        p1_xy: Tuple[float, float],
        z0: float,
        z1: float,
        slot: str,
        col_bottom: float = 0.74,
        col_top: float = 0.96,
        max_panel_w: Optional[float] = None,
        tag: str = "wall",
    ) -> int:
        """
        Subdivide automaticamente uma parede/muro em painéis modulares <= `tile_m[0]`
        para texturas com padrão (tijolo, pedra, revestimento), garantindo stretch = 1.0.
        """
        dx = p1_xy[0] - p0_xy[0]
        dy = p1_xy[1] - p0_xy[1]
        total_len = math.hypot(dx, dy)
        if total_len < 1e-4 or z1 <= z0 + 1e-4:
            return 0
        ux, uy = dx / total_len, dy / total_len
        tw, _ = self.atlas.get_tile_m(slot)
        step = min(tw, float(max_panel_w)) if max_panel_w else tw
        n_panels = max(1, math.ceil(total_len / max(step, 0.25)))
        added = 0
        for i in range(n_panels):
            t0 = i / n_panels
            t1 = (i + 1) / n_panels
            ax, ay = p0_xy[0] + dx * t0, p0_xy[1] + dy * t0
            bx, by = p0_xy[0] + dx * t1, p0_xy[1] + dy * t1
            pts = [(ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1)]
            if self.add_face(
                pts=pts,
                slot=slot,
                frame=((ux, uy, 0.0), (0.0, 0.0, 1.0)),
                cols=(col_bottom, col_bottom, col_top, col_top),
                mode="isometric",
                tag=tag,
            ):
                added += 1
        return added

    def tri_count(self) -> int:
        return sum(len(f) - 2 for f in self.faces)

    def to_object(self, collection: Any, mat_name: str) -> Any:
        """
        Constrói o objeto Blender de forma 100% segura contra realocação de CustomData
        no Blender 4.x e vincula o material estritamente pelo nome.
        """
        import bpy

        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.verts, [], self.faces)
        me.update()

        # CRÍTICO (Blender 4.x): criar TODAS as camadas de loop ANTES de acessar .data
        me.uv_layers.new(name="UVMap")
        me.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")

        uv_flat: List[float] = []
        col_flat: List[float] = []
        for fuv, fcol in zip(self.uvs, self.cols):
            for (u, v), c in zip(fuv, fcol):
                uv_flat.extend((u, v))
                cv = max(0.0, min(1.0, float(c)))
                col_flat.extend((cv, cv, cv * 0.99, 1.0))

        if len(uv_flat) != 2 * len(me.loops):
            raise RuntimeError(f"{self.name}: divergência no tamanho de UV ({len(uv_flat)} != {2 * len(me.loops)})")

        me.uv_layers["UVMap"].data.foreach_set("uv", uv_flat)
        col_attr = me.color_attributes["Col"]
        col_attr.data.foreach_set("color", col_flat)
        me.color_attributes.active_color = col_attr
        me.update()

        obj = bpy.data.objects.new(self.name, me)
        collection.objects.link(obj)
        slot_idx = ensure_mat_slot_by_name(obj, mat_name)
        if len(me.polygons) > 0:
            me.polygons.foreach_set("material_index", [slot_idx] * len(me.polygons))
        return obj


# ---------------------------------------------------------------------------
# Utilitários 2D determinísticos e recorte limpo por planos (sem CDT/Boolean)
# ---------------------------------------------------------------------------

def poly_area_2d(poly: Sequence[Tuple[float, float]]) -> float:
    area = 0.0
    for (x1, y1), (x2, y2) in zip(poly, list(poly[1:]) + [poly[0]]):
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def ensure_ccw(poly: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    pts = [(float(p[0]), float(p[1])) for p in poly]
    return pts if poly_area_2d(pts) > 0.0 else list(reversed(pts))


def point_in_poly_2d(x: float, y: float, poly: Sequence[Tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xc = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < xc:
                inside = not inside
        j = i
    return inside


def bisect_cut_polygon(obj: Any, poly_xy: Sequence[Tuple[float, float]]) -> int:
    """
    Recorta um objeto de terreno/rua em memória usando `bmesh.ops.bisect_plane` ao longo
    das arestas de `poly_xy` (CCW) e remove as faces internas ao polígono, sem CDT nem
    modificadores booleanos. Retorna a quantidade de faces removidas.
    """
    import bmesh
    from mathutils import Vector

    poly = ensure_ccw(poly_xy)
    me = obj.data
    mw = obj.matrix_world
    imw = mw.inverted()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.transform(mw)

    n = len(poly)
    for i in range(n):
        a = Vector((poly[i][0], poly[i][1], 0.0))
        b = Vector((poly[(i + 1) % n][0], poly[(i + 1) % n][1], 0.0))
        edge_vec = b - a
        edge_len = edge_vec.length
        if edge_len < 1e-6:
            continue
        edge_dir = edge_vec / edge_len
        normal = Vector((-edge_dir.y, edge_dir.x, 0.0))
        straddling = []
        for f in bm.faces:
            sides = [normal.dot(v.co - a) for v in f.verts]
            if min(sides) < -1e-5 and max(sides) > 1e-5:
                along = [edge_dir.dot(v.co - a) for v in f.verts]
                if max(along) > -0.5 and min(along) < edge_len + 0.5:
                    straddling.append(f)
        if straddling:
            geom = (
                list({e for f in straddling for e in f.edges})
                + straddling
                + list({v for f in straddling for v in f.verts})
            )
            bmesh.ops.bisect_plane(
                bm, geom=geom, dist=1e-5, plane_co=a, plane_no=normal, clear_inner=False, clear_outer=False
            )

    bm.faces.ensure_lookup_table()
    dead = [f for f in bm.faces if point_in_poly_2d(f.calc_center_median().x, f.calc_center_median().y, poly)]
    if dead:
        bmesh.ops.delete(bm, geom=dead, context="FACES")
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")

    bm.transform(imw)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return len(dead)
