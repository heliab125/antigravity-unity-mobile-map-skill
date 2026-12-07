**Language:** [English](SKILL.md) | [Português (BR)](SKILL.pt-BR.md)

---
name: unity-mobile-3d-map-builder
description: >-
  Use this skill whenever the user asks to create, edit, expand,
  optimize or audit urban or natural 3D maps in Blender Python (bpy)
  for Unity Mobile (entry-level Android). Enforces mandatory spatial
  precision (scene indexing, aerial X/Y grid, polygon/front contract,
  vertical Z raycast, dot-product orientation dot >= 0.92, Target Lock and
  collision guard) plus deterministic mobile architecture (opaque
  2048x2048 atlases, 3 LODs, MAX_UV_STRETCH <= 1.40, Vertex Color Col and Visual Gate).
  Requires the user to provide ready-made textures before building — never
  invent generic textures.
---

# Unity Mobile 3D Map Builder (Blender Python `bpy` → Unity)

This skill eliminates **spatial blindness** in AI-driven 3D pipelines and guarantees deterministic, auditable maps that run at **45–60 FPS on entry-level Android devices**.

## Required input — Bring your own textures

> **STOP if there are no textures.** Never start building with generic textures.

Antigravity cannot photograph your street, your shop fronts or your roofs. If you do not provide ready-made textures, it will fill the atlas with generic placeholders — flat colors, procedural noise, wrong-looking facades — and the map will look fake. Fixing that later means rebuilding the atlas and re-doing the UVs, so get the textures right **before** Step 1.

**Before starting, the user must provide:**
- Facade photos/textures for the buildings (shops, houses, church, police station, etc.);
- Ground textures: asphalt, sidewalk, dirt, grass, cobblestone;
- Roof, wall, door, window and signage textures;
- Any reference photos of the real place the map is based on.

Preferred format: PNG or JPG, square power-of-two (`1024×1024` or `2048×2048`), seamless/tileable when possible, sRGB. A CC0 pack (e.g. AmbientCG, Poly Haven) counts as "ready textures" — but only if the user picked the specific tiles.

**Hard rule:** if a surface has no provided texture, **ask the user for it and wait** — do not substitute a generic color, a procedural pattern or a placeholder. The Visual Gate must be rejected if any visible surface uses a generic texture.

---

## Rule #0 — Never Guess Coordinates

> **FORBIDDEN** to invent `(x, y, z)` coordinates, edit an object based on a guessed name, or place props without a real raycast on the map mesh.

All creation or editing work must follow the closed 5-step flow:

```text
1. INDEX  →  2. CONFIRM TARGET  →  3. BUILD  →  4. AUDIT  →  5. VISUAL GATE
```

### Step 1 — Index the scene before touching any mesh
Run [map_spatial_indexer.py](./templates/map_spatial_indexer.py) in headless Blender over the current `.blend`:

```bash
blender -b blend/city_map.blend --python templates/map_spatial_indexer.py -- --out-dir docs/ --render-out renders/debug_grid_map.png --grid-step 20
```

Mandatory outputs:
- `docs/map_registry.json`: complete inventory of `MESH` objects, collections, `bbox_min`, `bbox_max`, centroid, triangle count and spatial role (`asphalt`, `sidewalk`, `terrain`, `building`, `prop`).
- `renders/debug_grid_map.png`: aerial orthographic top-down plan with a metric `X/Y` grid every 10–20 m and readable labels for blocks/objects.

### Step 2 — Confirm Target and lock scope (Zone Contract + Target Lock)
1. **Visually inspect** `renders/debug_grid_map.png` together with `docs/map_registry.json`.
2. Record a closed contract in `docs/<area>_zones.json` containing:
   - `polygon_xy`: exact polygon (CCW) of the lot/terrain in meters;
   - `front_edge`: pair of vertices of the frontage facing the main street;
   - `front_dir`: 2D unit vector pointing from the lot toward the road;
   - `target_objects`: explicit list of objects this cycle is allowed to create/modify (**Target Lock**);
   - `untouchable_objects`: explicit list of finished/untouchable areas.
3. If there is any ambiguity about which block or building to edit, **ask the user, showing the aerial grid IDs, before generating code**.

### Step 3 — Build modularly and relative to the contract
- **Relative coordinates**: derive all building, wall, entrance and prop positions from `polygon_xy`, `front_edge` and `front_dir` — never loose numbers "off the top of your head".
- **Real grounding (Z axis)**: query the height of the real floor/terrain mesh via `raycast_ground_z()` from [grounding_and_collision_guard.py](./templates/grounding_and_collision_guard.py).
  - Loose objects (props, lampposts, benches): `GROUNDING_FLOAT <= 0.02 m`.
  - Walls, retaining walls, landings and foundations on slopes: **buried skirt from `-0.03 m` to `-0.60 m`** (or `-1.0 m` on hillside landings) below the terrain for zero gap.
- **Mathematical orientation of facades and props**: use `align_rotation_to_road()` checking `dot(world_front_or_arm, v_to_road) >= 0.92`. This guarantees zero lampposts lighting a house and zero facades facing away from the street.
- **Only the provided textures**: build every surface from the user-provided textures (see Required input above). Never invent a generic texture for a missing surface — ask the user instead.
- **Deterministic, Blender 4.x-safe mesh**: use [mesh_builder_base.py](./templates/mesh_builder_base.py) (isometric UV, Vertex Color `"Col"`, creating all loop layers before `foreach_set`, and assigning materials always by **name**).
- **Modularity per file**: create 1 `.blend` per area/block (`blend/<area>_module.blend`) + a central assembly script (`build_map.py`) that appends modules and cuts old geometry in memory without corrupting shared `.blend` files.

### Step 4 — Audit mathematically before rendering
Run the code guards (blockers — any failure stops progress):
1. [grounding_and_collision_guard.py](./templates/grounding_and_collision_guard.py):
   - `PROPS_ON_ASPHALT == 0`
   - `OVERLAPS_WITH_BUILDINGS == 0`
   - `OUT_OF_TARGET_SCOPE == 0` (no object outside the Target Lock was touched)
   - `WRONG_WAY_ORIENTATIONS == 0` (`dot >= 0.92`)
   - `GROUNDING_FLOAT <= 0.02 m`
   - Clear crosswalks and garage entrances (`driveway_clearance`).
2. [uv_and_geo_audit.py](./templates/uv_and_geo_audit.py):
   - `MAX_UV_STRETCH <= 1.40` on all visible faces;
   - Triangle budget per LOD and for the whole scene within the cap;
   - Materials within the global cap and zero Alpha Blending;
   - Zero degenerate faces (area ≈ 0), zero loose vertices, and base-gap check.

### Step 5 — Mandatory Visual Gate before exporting to Unity
Generate token-cheap contact sheets using [contact_sheet_renderer.py](./templates/contact_sheet_renderer.py):
- Multiple angles (street front, low 3/4, aerial) combined into 1 image labeled with the block/lot ID and audit status;
- Include **scale proxies** in the preview (human `1.80 m` and compact vehicle `4.40 × 1.85 × 1.50 m`) to validate ceiling height, doors, sidewalks and parking spots by eye;
- Only export FBX and import into Unity after the user approves the Visual Gate.

---

## Mobile Architecture Rules (Unity Android)

| Rule | Target / Limit | Why |
|---|---|---|
| **Scale and axes** | `1 BU = 1 m`, `+Z` up, `-Y` forward | Exact alignment with `scale_spec` and FBX export to Unity (`(-bx, bz, -by)`) |
| **Material cap** | ≤ 20–25 materials in the whole map | Each extra material multiplies draw calls on mobile |
| **Texture atlas** | PNG `2048×2048` (POT), `bleed_px = 4`, `alpha = 255` | Clean mipmaps without bleeding; zero contact sheet inside `textures/` |
| **Zero Alpha Blending** | `0` translucent/transparent materials | Alpha blending overdraw kills tile-based mobile GPUs; use opaque multi-lobe canopies and opaque shop windows |
| **3 LOD levels** | `_LOD0` (100%), `_LOD1` (~45%), `_LOD2` (~15%) | Terrains (`*_Terrain`) have no LOD; shallow 3D interiors only in `_LOD0` (decals in LOD1/2) |
| **UV Stretch** | `MAX_UV_STRETCH <= 1.40` | Proportional crop (*cover*) on smooth walls; modular panels on brick/stone/roof tiles |
| **Vertex Color `"Col"`** | `BYTE_COLOR`, `CORNER` domain | Fake AO, damp at the baseboard and shade under eaves at almost zero GPU cost |
| **Clean static mesh** | Apply Geometry Nodes/modifiers | Avoids FBX divergence and vertex explosion in Unity |
| **Unity colliders** | `MeshCollider` on ground/terrain + `BoxCollider` via JSON | **Never** use automatic AABB `BoxCollider` on terrain or buildings with setbacks/awnings |

---

## Orchestration with Subagents in Antigravity

On large maps, avoid polluting a single agent's context window. Split the work across focused roles using subagents:

1. **Spatial Audit Subagent**: runs `map_spatial_indexer.py`, reads `map_registry.json` + `debug_grid_map.png` and proposes the `docs/<area>_zones.json` contract.
2. **Builder Subagent**: generates atlas/tiles and builds the modular geometry (`mesh_builder_base.py`) strictly inside the polygon and Target Lock.
3. **Visual Gate and Independent Audit Subagent**: runs `grounding_and_collision_guard.py`, `uv_and_geo_audit.py` and `contact_sheet_renderer.py` in read-only mode, comparing against the contract.
4. **Unity Integration Subagent**: updates the `build_map.py` assembly script, exports FBX + textures + collider JSON and syncs the C# importer ([unity_lod_importer_template.cs](./templates/unity_lod_importer_template.cs)).

---

## Technical References (load on demand)

Load only the guide needed for the current step:

1. [01_precisao_espacial_e_coordenadas.md](./references/01_precisao_espacial_e_coordenadas.md) — Spatial indexing, orthographic grid, polygon/front contract, Z raycast, Target Lock and Blender ↔ Unity axis conversion.
2. [02_malha_deterministica_e_blender_armadilhas.md](./references/02_malha_deterministica_e_blender_armadilhas.md) — Why to ban `delaunay_2d_cdt` and fragile booleans, the real `CustomData` reallocation bug in Blender 4.x, and safe material-slot management.
3. [03_atlas_texturas_html_e_uv_stretch.md](./references/03_atlas_texturas_html_e_uv_stretch.md) — CC0 base pack + HTML5/CSS/SVG tiles → PNG, slot updates with `OUTSIDE_DIFF = 0` and `MAX_UV_STRETCH` control. Textures must come from the user — never generic placeholders.
4. [04_auditoria_gate_visual_e_unity_mobile.md](./references/04_auditoria_gate_visual_e_unity_mobile.md) — Numeric metrics, contact sheets with proxies, Unity setup (`LODGroup`, `Static`, colliders, Vertex Color shader) and generic ADB benchmark.
5. [05_quando_usar_ia_3d_mcp.md](./references/05_quando_usar_ia_3d_mcp.md) — When to combine 3D AI (MCP) vs pure Python, free-plan licensing and complementary open-source tools (`Graphify`, `Geometry Script`).

## Ready Templates

- [map_spatial_indexer.py](./templates/map_spatial_indexer.py)
- [grounding_and_collision_guard.py](./templates/grounding_and_collision_guard.py)
- [mesh_builder_base.py](./templates/mesh_builder_base.py)
- [uv_and_geo_audit.py](./templates/uv_and_geo_audit.py)
- [contact_sheet_renderer.py](./templates/contact_sheet_renderer.py)
- [atlas_html_starter.html](./templates/atlas_html_starter.html)
- [unity_lod_importer_template.cs](./templates/unity_lod_importer_template.cs)
