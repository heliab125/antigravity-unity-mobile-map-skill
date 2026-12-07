**Language:** [English](02_malha_deterministica_e_blender_armadilhas.md) | [Português (BR)](02_malha_deterministica_e_blender_armadilhas.pt-BR.md)

# 02 — Deterministic Mesh and Blender 4.x Pitfalls

Procedural scripts that rely on fragile Blender operators (CDT, mass booleans, fixed material indices or stale `CustomData` layer references) work on small scenes and break silently or with a native crash on real maps.

This guide collects the practical lessons for building 100% deterministic and stable meshes in Blender 4.x.

---

## 1. Why to ban `delaunay_2d_cdt` and Booleans on Terrain/Roads

### The CDT problem (`mathutils.geometry.delaunay_2d_cdt`)
- Nearly collinear points along sidewalks and curbs generate **razor-thin triangles (slivers)**, unexpected holes, flipped normals or total triangulation failures.
- Small floating-point variations between runs change the entire topology, breaking seams between terrain and road.

### The problem with `BOOLEAN` modifiers on maps
- Booleans on non-manifold meshes (common in open streets, sidewalks or terrain) leave duplicated faces, degenerate *n-gons*, lost UVs and *z-fighting* that stays invisible until the build on the phone.

### What to use instead (deterministic architecture)
1. **Terrain and slopes**:
   - Use a **regular grid** (e.g. `4–6 m` cells) clipped to the polygon, or a **balanced 2:1 adaptive quadtree** (`32 / 16 / 8 / 4 m`), closing hanging nodes in a fan around the leaf center.
   - Stitch the grid edge to the exact sidewalk outline with a **zipper parameterized by arc length**, checking positive orientation (signed area `> 0`) and applying a minimum `nudge` on collinear vertices.
   - Validate mathematically: `sum(area_tris) == area(domain) - area(hole)` and `0` inverted triangles.
2. **Streets, hillsides and sidewalks**:
   - Build **quad strips** following the center polyline with an explicit cross-section profile and a **buried skirt** (`-0.60 m` on slope edges) so no hole ever opens under the road.
3. **Landings and retaining walls**:
   - Model them as closed prisms whose base descends to `z_terrain - 1.0 m`.
   - Cut contiguous walls against the neighbor's edge to eliminate coplanar overlap (*z-fighting*).
4. **Integration cuts during assembly (`build_map.py`)**:
   - When a new module needs to open a gap in a shared street/terrain (e.g. lowering a garage-entry curb or fitting a lot terrain), use **`bmesh.ops.bisect_plane`** in memory over the exact vertical planes of the cut polygon and remove the faces whose centroid falls inside the cut.
   - Never edit the shared street `.blend` on disk: that way every module stays reversible and isolated.

---

## 2. The Critical `CustomData` Bug in Blender 4.x (Native Crash in `tbbmalloc`)

In Blender 4.x, adding a new loop layer to a mesh (`me.uv_layers.new(...)` or `me.color_attributes.new(...)`) **internally reallocates the `CustomData` buffer** in C++.

### What causes a silent crash or heap corruption
```python
# WRONG — can cause a random native crash (tbbmalloc) in Blender 4.x!
uv_layer = me.uv_layers.new(name="UVMap")       # holds a reference to the current buffer
col_layer = me.color_attributes.new(            # REALLOCATES the loop CustomData!
    name="Col", type="BYTE_COLOR", domain="CORNER"
)
uv_layer.data.foreach_set("uv", uv_flat)        # INVALID (dangling) POINTER!
```

### The 100% safe way (implemented in `templates/mesh_builder_base.py`)
1. Create **ALL** loop layers first, without holding references;
2. Only then look up each layer by name and write the flattened arrays with `foreach_set`:

```python
# CORRECT — create all layers before accessing .data
me.uv_layers.new(name="UVMap")
me.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")

me.uv_layers["UVMap"].data.foreach_set("uv", uv_flat)
ca = me.color_attributes["Col"]
ca.data.foreach_set("color", col_flat)
me.color_attributes.active_color = ca
me.update()
```

---

## 3. Materials Always by Name (Never by Fixed Index)

Another classic mistake in multi-script pipelines is writing `poly.material_index = 2` assuming the slot list order. As soon as a second script does a `join` or adds a material, index `2` starts pointing at another material and walls become asphalt.

### Mandatory rules
1. Always use an `ensure_mat_slot_by_name(obj, mat_name)` function that looks up the material by exact name in `obj.data.materials` and only calls `append` if it does not exist yet.
2. Before joining objects into chunks (`join`), **standardize the slot table** or remap each face's `material_index` by the name of its source material.
3. Deduplicate duplicated materials after `append` (`Mat_Atlas.001` → `Mat_Atlas`) always **before** final cuts and validations.

---

## 4. Determinism and Regression Hashes

When several lots or blocks share the same Python generator:
- Use seeds derived from the lot ID (e.g. `hash_deterministico(lot_id)`), never unseeded `random.random()` or Python's native `hash()` (which changes per process because of `PYTHONHASHSEED`).
- Avoid floating-point ties in edge comparisons (`<=` vs `<` without an explicit epsilon).
- When changing a shared generator, compute a **hash of the vertices, UVs and `Col`** of the already approved areas to prove they came out **bit-identical** before and after the change.

---

## 5. Geometry Nodes and Modifiers: Always Convert to a Static Mesh

If you use Geometry Nodes, Array, Mirror or Decimate during generation:
- **Always realize instances and apply modifiers** (`bpy.ops.object.convert(target='MESH')` or `obj.to_mesh()` with an evaluated depsgraph) before saving the final module or exporting FBX;
- Immediately after conversion, check whether the `UVMap` and `Col` layers were preserved and whether zero-area faces or loose vertices appeared;
- Remove permanently buried faces pointing down (`normal.z < -0.9` below floor level) to save triangles without affecting the visuals — but demand real contact (tolerance `≤ 3–4 mm`) when removing "covered" faces between adjacent volumes, because loose tolerances (`3 cm`) open visible gaps on the facade.

---

## 6. Vertex Color `"Col"` for Free Wear and AO

In Blender:
- Create `"Col"` as `type="BYTE_COLOR"`, `domain="CORNER"`.
- Paint subtle gradients:
  - Baseboard / base touching the sidewalk: `0.68–0.75` (damp/dirt);
  - Middle of the wall: `0.95–1.00` (never darken the whole wall, or the building looks grey on the phone);
  - Under eaves, awnings and inside corners: `0.80–0.86` (fake ambient occlusion).
- In the Blender preview, multiply `Base Color` by `ShaderNodeVertexColor("Col")` to inspect the real effect in the Visual Gate; in Unity, use the lightweight shader `Mobile/Diffuse × lerp(1, Col, _ColStrength)` (detailed in `04_auditoria_gate_visual_e_unity_mobile.md`).
