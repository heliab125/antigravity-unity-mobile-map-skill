**Language:** [English](01_precisao_espacial_e_coordenadas.md) | [Português (BR)](01_precisao_espacial_e_coordenadas.pt-BR.md)

# 01 — Spatial Precision, Coordinate Anchoring and Blender ↔ Unity Axes

The main cause of failures in AI-driven 3D map projects is **spatial blindness**: without a verified numeric and visual anchor, the agent estimates `X/Y` coordinates, ignores height differences in `Z`, turns props away from the road, or modifies the wrong block.

This document details the complete protocol to eliminate 100% of these bugs before export.

---

## 1. Spatial Index (`docs/map_registry.json`)

Before creating or editing anything, run `templates/map_spatial_indexer.py` in headless Blender. It walks every `MESH` object in the scene, computes the bounding box in **world space** (`matrix_world @ v.co`) and classifies each object by spatial role:

- `asphalt`: roads, intersections, driving lanes, roundabouts;
- `sidewalk`: sidewalks, curbs, central medians;
- `terrain`: block interiors, slopes, parks, parking lots;
- `building`: buildings, houses, warehouses, structural walls;
- `prop`: lampposts, trees, bushes, benches, trash bins, shelters, signs.

Example entry in `docs/map_registry.json`:

```json
{
  "name": "Block_A1_Commercial_LOD0",
  "collections": ["District_North", "02_Buildings"],
  "role": "building",
  "tris": 1840,
  "bbox_min": [24.0, -68.0, 0.15],
  "bbox_max": [58.0, -32.0, 9.45],
  "centroid": [41.0, -50.0, 4.80],
  "dimensions": [34.0, 36.0, 9.30],
  "materials": ["Mat_District_Atlas"]
}
```

> **Rule of thumb:** never use `obj.location` as the object's center. In maps assembled or merged by chunk, the origin `(0, 0, 0)` may be far from the geometry. Always use the vertices transformed by `obj.matrix_world`.

---

## 2. Orthographic Top-Down Plan with X/Y Grid (`renders/debug_grid_map.png`)

The same script positions an orthographic camera (`ORTHO`) pointing straight down (`-Z`), renders the whole map (or a sub-region) and draws via Pillow:
- **Metric X/Y grid** every `10 m` or `20 m` with readable coordinates on the edges;
- **Colored outlines by role** (asphalt, sidewalk, buildings, terrain);
- **Readable labels** with the name of each main block/building at its centroid.

Why this changes everything: the agent's vision model stops "imagining" the map and starts **seeing exactly** where the asphalt ends, where the sidewalk begins, and which block corresponds to each name in `map_registry.json`.

---

## 3. Closed Zone Contract (`docs/<area>_zones.json`) and Target Lock

After cross-checking `map_registry.json` + `debug_grid_map.png`, record a contract file before writing geometry code:

```json
{
  "area_id": "block_a1_commercial",
  "polygon_xy": [
    [24.0, -68.0],
    [58.0, -68.0],
    [58.0, -32.0],
    [24.0, -32.0]
  ],
  "front_edge": [[24.0, -68.0], [58.0, -68.0]],
  "front_dir": [0.0, -1.0],
  "base_z_reference": 0.15,
  "driveway_openings": [
    {"name": "Main_Parking_Entry", "center_xy": [41.0, -68.0], "width_m": 6.0, "depth_m": 4.0}
  ],
  "target_objects": [
    "Block_A1_Terrain",
    "Block_A1_Building_LOD0",
    "Block_A1_Building_LOD1",
    "Block_A1_Building_LOD2",
    "Block_A1_Props_LOD0",
    "Block_A1_Props_LOD1",
    "Block_A1_Props_LOD2"
  ],
  "untouchable_objects": [
    "Road_Asphalt_Main",
    "Sidewalk_City_Main",
    "Block_A2_Residential_LOD0",
    "District_South_*"
  ]
}
```

### Target Lock (anti-accidental-edit lock)
- Capture a snapshot (name + vertex/face count + `bbox`) of the objects outside `target_objects` before running the build/assembly.
- Validate at the end via `verify_target_lock()` (`OUT_OF_TARGET_SCOPE == 0`).
- If a one-off cut is needed in a shared object (e.g. lowering a garage-entry curb), apply that cut **only in memory in the assembly script (`build_map.py`)**, never overwriting the shared street `.blend` on disk.

---

## 4. Real Grounding (Vertical Raycast on the Z Axis)

Assuming `z = 0.0` or `z = 0.15` off the top of your head fails as soon as there are ramps, speed bumps, slopes or stepped lots.

### Mandatory procedure
1. Build a combined `BVHTree` of the walkable meshes (`sidewalk`, `terrain`, `ground`) in world space.
2. For each point `(x, y)`, fire a ray from `(x, y, z_top)` in the direction `(0, 0, -1)`.
3. On sloped floors, also sample 4 points around the base (`±0.14 m`) and use the lowest stable `z` so no base corner floats.
4. Tolerances:
   - **Props and street furniture**: `abs(z_base - z_surface) <= 0.02 m` (`GROUNDING_FLOAT <= 0.02`).
   - **Walls, retaining walls and fences on sidewalks**: drop a **buried skirt of `-0.03 m` to `-0.10 m`** below sidewalk level to eliminate millimeter gaps (`WALL_BASE_GAP == 0`).
   - **Hillsides, staircases and landings on slopes**: use a buried skirt of **`-0.60 m` to `-1.00 m`** below the terrain surface.
   - **Painted ground markings** (crosswalks, parking spots, lines): raise **`+0.01 m`** above the floor to avoid *z-fighting* on mobile GPUs.

---

## 5. Mathematical Orientation of Facades and Props (`dot >= 0.92`)

Never rotate a lamppost or facade "by eye" (`rot_z = 1.57`). Different catalog assets may have the lamp arm or the bench front pointing at `+X`, `-Y` or `+Y` in local space.

### Exact formula
1. For each catalog asset, record its local 2D unit vector `local_front_dir` (or `local_arm_dir` for lampposts).
2. Compute the 2D unit vector `v_to_road` leaving the prop point perpendicularly toward the nearest road axis.
3. Solve the angle `rot_z`:
   ```python
   rot_z = math.atan2(v_to_road[1], v_to_road[0]) - math.atan2(local_front[1], local_front[0])
   ```
4. In the independent audit, rotate `local_front` by `rot_z` and require:
   ```python
   world_dir = (cos(rz)*lx - sin(rz)*ly, sin(rz)*lx + cos(rz)*ly)
   assert world_dir[0]*vx + world_dir[1]*vy >= 0.92  # maximum deviation ~23°
   ```

Guaranteed result: `POLES_FACING_WRONG_WAY == 0` and `DIRECTIONAL_PROPS_WRONG_WAY == 0`.

---

## 6. Exclusion Zones (Asphalt, Crosswalks, Garages and Neighbors)

Before accepting any prop or construction position, the guard checks four barriers:
1. **Asphalt**: raycast on the `asphalt` `BVHTree` must return `None` (`PROPS_ON_ASPHALT == 0`).
2. **Buildings/obstacles**: `obstacles_bvh.find_nearest_range((x, y, z + 0.45), radius)` must not collide with walls/facades (`OVERLAPS_WITH_BUILDINGS == 0`).
3. **Crosswalks and corners**: keep a minimum clearance of `2.0 m` from crosswalks and `4.0 m` from corners so vehicle turns are not obstructed.
4. **Garage mouths / parking entrances (`driveway_clearance`)**: no lamppost, trash bin, shelter or bollard may invade the free corridor of the vehicle entrance (lowered-curb width + `0.5 m` of side clearance).

---

## 7. Urban Scale Standards (1 BU = 1 m)

Keeping consistent real-world measurements avoids cities that look "toy-like" or "gigantic" on the player camera:

| Element | Recommended standard measurement |
|---|---|
| Unit system | `1 BU = 1 meter`, `+Z` up, `-Y` forward |
| Driving lane | `3.30 m` (local 2-lane street: `6.60–7.00 m`; 2×2 avenue + median: `14.0 m`) |
| Sidewalk | `2.50–3.00 m` wide; curb `0.15 m` high |
| Residential ceiling height | `2.80–3.00 m` per floor |
| Pedestrian door | `0.80 × 2.10 m` |
| Garage gate | `2.60 × 2.20 m` |
| Parking spot | `2.50 × 5.00 m` |
| Urban lamppost | `9.0–11.0 m` high; spacing `30–35 m` |
| Human proxy (Visual Gate) | `1.80 m` high (`0.77 × 0.41 m` shoulders) |
| Compact car / pickup proxy | Compact `4.40 × 1.85 × 1.50 m`; Pickup `5.33 × 2.15 × 1.85 m` |

---

## 8. Exact Axis Conversion: Blender (Z-up) ↔ Unity (Y-up)

When exporting FBX from Blender with the recommended default settings for Unity:

```python
bpy.ops.export_scene.fbx(
    filepath="export/unity/city_map_chunks.fbx",
    use_selection=True,
    object_types={"MESH"},
    global_scale=1.0,
    apply_unit_scale=True,
    apply_scale_options="FBX_SCALE_ALL",
    axis_forward="-Z",
    axis_up="Y",
    bake_space_transform=True,
    use_mesh_modifiers=True,
    mesh_smooth_type="FACE",
    embed_textures=False,
    path_mode="COPY",
)
```

The exact conversion table between world coordinates in Blender and in Unity is:

| Quantity | Blender (Right-Handed, Z-up) | Unity (Left-Handed, Y-up) |
|---|---|---|
| **Position / Point** | `(bx, by, bz)` | `(-bx, bz, -by)` |
| **BoxCollider size** | `(sx, sy, sz)` | `(abs(sx), abs(sz), abs(sy))` |
| **AABB center `[bx0..bx1, by0..by1, bz0..bz1]`** | `(cx, cy, cz)` | `(-0.5*(bx0+bx1), 0.5*(bz0+bz1), -0.5*(by0+by1))` |
| **Front horizontal vector / local Y axis** | `(fx, fy, 0)` | `(-fx, 0, -fy)` → `Quaternion.LookRotation(fwd, Vector3.up)` |
| **Vertical axis (height)** | `+Z` | `+Y` |

### Anchor Calibration (anti-drift)
When importing `BoxCollider`s from a JSON generated in Blender, always include a reference object (`anchor`) with its `blender_bounds_min` and `blender_bounds_max`. In Unity, compute:

```csharp
Vector3 expected = new Vector3(-0.5f * (bmin[0] + bmax[0]), 0.5f * (bmin[2] + bmax[2]), -0.5f * (bmin[1] + bmax[1]));
Vector3 anchorOffset = anchorRenderer.bounds.center - expected;
```

Adding `anchorOffset` to every collider guarantees millimeter precision even if the `MapRoot` is moved in the Unity scene.
