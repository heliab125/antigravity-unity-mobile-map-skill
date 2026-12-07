**Language:** [English](README.md) | [Português (BR)](README.pt-BR.md)

# Antigravity Skill: Unity Mobile 3D Map Builder (Blender Python `bpy` → Unity)

Open-source skill for **Google Antigravity** for the deterministic creation and editing of lightweight urban and natural **3D maps** in headless **Blender 4.x**, with export ready for **Unity Mobile (entry-level Android, stable 45–60 FPS)**.

## Showcase — a real map built with this skill

**Mapa RJ Mobile** — a Rio de Janeiro–style city map for the game **Street Car Rj** (GameSoft BR), built with this skill in headless Blender and exported to Unity Mobile.

- **349,381 triangles** (hard cap: 350,000), 24 materials, 101 Unity assets, 2,145 BoxColliders
- **59.7 FPS average on a Samsung Galaxy A10s** (entry-level, PowerVR GE8320, OpenGL ES 3) across 100 tested views — 0 views below 55 FPS, max 113.3 MB Unity memory
- Areas built with the skill: police station (*Delegacia*), gas station complex, city hall construction site, Paróquia São José church, dirt soccer field, squares with a fountain, hillside favela, Shopping Guanabara

![Main avenue with gas station complex and police station, mountains behind](docs/showcase/rio-avenue.jpg)
*Main avenue: gas station complex and police station (Delegacia), with the mountains behind.*

![Hillside favela with colorful houses](docs/showcase/favela-hillside.jpg)
*Hillside favela with colorful houses and worn textures.*

![Before and after of the fake glass storefront in the mall](docs/showcase/shopping-glass-before-after.jpg)
*Before/after: fake glass storefront in the mall — opaque, zero Alpha Blending.*

![Gameplay running at 59.6 FPS on a Galaxy A10s](docs/showcase/galaxy-a10s-performance.jpg)
*Running smooth on a Galaxy A10s: 59.6 FPS average.*

![Shopping Guanabara mall exterior](docs/showcase/shopping-guanabara.jpg)
*Shopping Guanabara mall exterior.*

---

---

## The problem this Skill solves

### 1. Ending AI agents' "spatial blindness" in 3D scenes
Anyone who tries to create or edit 3D maps with AI almost always runs into the same mistakes:
- Objects spawning in the middle of the asphalt or blocking sidewalks and garages;
- Buildings, lampposts and benches floating on the Z axis or buried in the terrain;
- Lampposts lighting up a house wall and facades facing away from the street;
- The agent editing the wrong block or building because it guessed `X/Y` coordinates.

This Skill enforces a **Mandatory Spatial Precision Protocol (Rule #0)**: the agent **never guesses coordinates**. Before creating or changing any mesh, it runs a headless indexer in Blender that generates:
1. `docs/map_registry.json` — a complete inventory of objects, collections, `bbox_min`/`bbox_max`, centroid and spatial role (`asphalt`, `sidewalk`, `terrain`, `building`, `prop`).
2. `renders/debug_grid_map.png` — an aerial orthographic top-down plan with a metric X/Y grid (every 10–20 m) and readable labels over the real scene.

From there, every placement starts from a **closed polygon-and-front contract** (`docs/<area>_zones.json`), is grounded via **vertical raycast (Z)** onto the real floor mesh, aligned mathematically to the road by **dot product (`dot >= 0.92`)** and validated by code before rendering the Visual Gate.

### 2. Real performance on entry-level Android (Unity Mobile)
Beyond spatial precision, the Skill consolidates production rules validated on entry-level mobile devices (2–3 GB of RAM, GLES3 mobile GPU):
- **Hard cap on materials/draw calls** with opaque `2048×2048` atlases (`bleed_px = 4`, `alpha = 255`);
- **Zero Alpha Blending** (opaque multi-lobe vegetation, shop windows without costly transparency);
- **3 mandatory LOD levels** (`_LOD0`, `_LOD1` ~45%, `_LOD2` ~15%) + spatial batching by chunks;
- **Mathematical UV lock (`MAX_UV_STRETCH <= 1.40`)** via isometric projection and modular panels;
- **Free occlusion and wear** via Vertex Color `"Col"` (`BYTE_COLOR` / `CORNER`);
- **Optimized colliders in Unity** (no automatic AABB blocking parking lots or creating phantom floors).

---

## Repository structure

```text
.
├── README.md
├── README.pt-BR.md
├── docs/
│   └── showcase/                                    # Real map built with this skill (Mapa RJ Mobile)
│       ├── rio-avenue.jpg
│       ├── favela-hillside.jpg
│       ├── shopping-glass-before-after.jpg
│       ├── galaxy-a10s-performance.jpg
│       └── shopping-guanabara.jpg
├── LICENSE
├── .gitignore
└── skills/
    └── unity-mobile-3d-map-builder/
        ├── SKILL.md                                         # Main rules and agent flow
        ├── SKILL.pt-BR.md
        ├── references/
        │   ├── 01_precisao_espacial_e_coordenadas.md        # Spatial protocol, Target Lock and Blender ↔ Unity axes
        │   ├── 02_malha_deterministica_e_blender_armadilhas.md # Deterministic mesh and the Blender 4.x CustomData bug
        │   ├── 03_atlas_texturas_html_e_uv_stretch.md       # CC0 + HTML5→PNG, OUTSIDE_DIFF=0 and UV stretch <= 1.40
        │   ├── 04_auditoria_gate_visual_e_unity_mobile.md   # Visual Gate, LODGroup, colliders and ADB benchmark
        │   └── 05_quando_usar_ia_3d_mcp.md                  # 3D AI vs pure Python + complementary open-source tools
        └── templates/
            ├── map_spatial_indexer.py                       # Generates map_registry.json + debug_grid_map.png
            ├── grounding_and_collision_guard.py             # Z raycast, road invasion, BVH overlap, dot >= 0.92, Target Lock
            ├── mesh_builder_base.py                         # Safe MeshBuilder for Blender 4.x (UV + Col + material by name)
            ├── uv_and_geo_audit.py                          # MAX_UV_STRETCH, tris, materials and gap audit
            ├── contact_sheet_renderer.py                    # Headless contact sheets with IDs and 1.80 m / car proxies
            ├── atlas_html_starter.html                      # HTML5/CSS/SVG graphic tile starter → PNG
            └── unity_lod_importer_template.cs               # Unity C# importer (3-level LODGroup, Static, JSON colliders)
```

---

## Prerequisites (100% free)

- **Blender 4.x LTS** (e.g. 4.2 LTS or 4.5 LTS) accessible from the command line (`blender -b ...`);
- **Python 3.10+** with `Pillow` and `numpy` (`pip install pillow numpy`) for atlas generation, aerial grid and contact sheets;
- **Unity** (2022 LTS or Unity 6, Built-In 3D or URP Mobile pipeline);
- **Recommended free CC0 texture sources** (no commercial license risk):
  - [AmbientCG](https://ambientcg.com/) — asphalt, concrete, brick, dirt, grass, stone;
  - [Poly Haven](https://polyhaven.com/textures) — floors, facades, wood, roofs and preview HDRIs.

### Complementary open-source tools (optional)
As your map project grows, it is worth combining this Skill with:
- **[Graphify](https://pypi.org/project/graphifyy/)** (*highly recommended* for projects with 20+ Python/C# scripts): builds a local graph of the code (100% offline, no token cost) so the agent finds functions and classes quickly. *Note:* dynamic calls via `sys.path.insert` with aliases do not enter the graph — confirm the impact of changes with `grep`.
- **[Geometry Script](https://github.com/carson-katri/geometry-script)** (*optional, requires Blender 5.2+*): a typed Python API for building Geometry Node and Shader trees in code. Not needed in Blender 4.x LTS pipelines with deterministic `bmesh`, but useful in Blender 5.2+ projects (remember to always convert/apply modifiers to a static mesh before FBX).

More details in [`references/05_quando_usar_ia_3d_mcp.md`](skills/unity-mobile-3d-map-builder/references/05_quando_usar_ia_3d_mcp.md).

---

## How to install in Google Antigravity

Google Antigravity discovers skills automatically both in the **project scope** and in the **global scope** of your machine.

### Option 1 — Project scope (recommended for teams and Git)
Copy the `skills/unity-mobile-3d-map-builder/` folder into `.agents/skills/` at the root of your project:

```bash
mkdir -p .agents/skills
cp -r path/to/this-repo/skills/unity-mobile-3d-map-builder .agents/skills/
```

On Windows (PowerShell):
```powershell
New-Item -ItemType Directory -Force -Path ".agents\skills" | Out-Null
Copy-Item -Recurse "path\to\this-repo\skills\unity-mobile-3d-map-builder" ".agents\skills"
```

Expected structure in your project:
```text
your-map-project/
└── .agents/
    └── skills/
        └── unity-mobile-3d-map-builder/
            ├── SKILL.md
            ├── references/
            └── templates/
```

### Option 2 — Global scope (available in all projects)
Copy the `skills/unity-mobile-3d-map-builder/` folder to `~/.gemini/config/skills/`:

- **Linux / macOS:** `~/.gemini/config/skills/unity-mobile-3d-map-builder/`
- **Windows:** `%USERPROFILE%\.gemini\config\skills\unity-mobile-3d-map-builder\`

> Antigravity applies progressive disclosure: it reads the Skill header automatically and loads the templates and `references/` files on demand as you ask for them.

---

## Quick flow (5 steps)

```text
1. INDEX       → map_spatial_indexer.py generates docs/map_registry.json + renders/debug_grid_map.png
2. CONFIRM     → Inspect the plan with the X/Y grid and record docs/<area>_zones.json (Target Lock)
3. BUILD       → Generate deterministic mesh (mesh_builder_base.py) relative to the polygon + Z raycast
4. AUDIT       → grounding_and_collision_guard.py + uv_and_geo_audit.py (0 invasions, stretch <= 1.40)
5. VISUAL GATE → contact_sheet_renderer.py (sheet with IDs + 1.80 m human and compact car proxies) → export to Unity
```

---

## 3 ready-to-use prompts for Antigravity

### Prompt 1 — Index an existing map before editing (without getting coordinates wrong)
> Use the `unity-mobile-3d-map-builder` skill. Run `map_spatial_indexer.py` on the `blend/city_map.blend` file to generate `docs/map_registry.json` and `renders/debug_grid_map.png`. Open the aerial grid image, list all existing blocks and buildings with their approximate coordinates, and wait for me to confirm which block we will edit before modifying any mesh.

### Prompt 2 — Create a new block/lot from scratch in the exact location
> Use the `unity-mobile-3d-map-builder` skill. Based on `docs/map_registry.json` and `renders/debug_grid_map.png`, create the closed contract `docs/block_a1_zones.json` for the empty lot in block `Block_A1` (with the exact polygon, `front_edge` and `front_dir` pointing at the main avenue, and a list of untouchable objects). Then build a small modular shopping center (LOD0/LOD1/LOD2, opaque 2048² atlas, `MAX_UV_STRETCH <= 1.40`, Vertex Color `Col`), run `grounding_and_collision_guard.py` and `uv_and_geo_audit.py`, and generate the contact sheet with a 1.80 m human proxy and a compact car for my approval.

### Prompt 3 — Redistribute lampposts and street furniture without any facing a house or standing on the asphalt
> Use the `unity-mobile-3d-map-builder` skill. Audit the `blend/city_map.blend` map and redistribute lampposts, trash bins, benches and trees along the sidewalks of the main avenue. Enforce mathematically via `grounding_and_collision_guard.py`: `PROPS_ON_ASPHALT == 0`, `OVERLAPS_WITH_BUILDINGS == 0`, `GROUNDING_FLOAT <= 0.02 m`, clear crosswalks/garage entrances, and orientation with `dot(world_front_or_arm, v_to_road) >= 0.92`. Generate the 3 LOD levels in chunks and the BoxCollider JSON for the Unity importer.

---

## License

Distributed under the [MIT](LICENSE) license. Free to use, adapt and contribute.
