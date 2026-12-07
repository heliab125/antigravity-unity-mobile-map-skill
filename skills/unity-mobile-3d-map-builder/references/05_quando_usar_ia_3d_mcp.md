**Language:** [English](05_quando_usar_ia_3d_mcp.md) | [Português (BR)](05_quando_usar_ia_3d_mcp.pt-BR.md)

# 05 — When to Use 3D AI (MCP) vs Pure Python + Open-Source Tools

Generative 3D tools (like Tripo3D, Meshy or 3D-generation MCP servers) can speed up certain assets a lot — but used in the wrong place they blow up the mobile budget, break the LODs and create double work.

This guide presents a practical decision matrix based on real tests on mobile maps, plus complementary open-source tools that raise productivity in Google Antigravity.

---

## 1. Decision Matrix: 3D AI (MCP) vs Blender Python (`bpy`)

| Asset type | Best approach | Why |
|---|---|---|
| **Massive sculptural pieces** (fountain, statue, monument, hero rock, twisted trunk) | **3D AI (MCP) + Python post-processing** | Complex organic silhouette hard to encode in `bmesh`; compact shape holds up well to *Decimate* for LOD1/LOD2 |
| **Architecture and buildings** (houses, buildings, warehouses, hospitals, schools, stores) | **Pure Blender Python (`bpy`)** | Requires exact measurements in meters, doors/parking spots aligned to `scale_spec`, modular UVs without stretch (`<= 1.40`) and precise colliders |
| **Kiosks, stalls, thin or hollow structures** | **Pure Blender Python (`bpy`)** | AI-generated models often lose functional details (counter, sign, freezer) and **tear/punch holes in LOD2** (thin roofs become holes and broken tips) |
| **Street furniture and repeated props** (lampposts, benches, trash bins, shelters, bollards) | **Pure Blender Python (`bpy`)** | Single catalog with a standardized pivot, known local `local_front_dir` vector, coherent LOD0/1/2 and sharing 1 atlas |
| **Mobile vegetation** (trees, palm trees, bushes) | **Pure Blender Python (`bpy`)** | Opaque multi-lobe canopies with volumetric normals, zero alpha blending and strict triangle control (40–250 tris) |
| **Terrain, streets, sidewalks and slopes** | **Pure Blender Python (`bpy`)** | Requires gap-free seams, deterministic elevation and a clean mesh for `MeshCollider` |

---

## 2. Mandatory Pipeline for Integrating an AI-Generated Asset (GLB → Unity Mobile)

Never throw an AI-generated `.glb` straight into Unity. Always run this checklist via a Python script in Blender:

1. **Clean decompression and import**: if the `.glb` comes with Meshopt/Draco, decompress it first if the headless importer complains.
2. **Scale and pivot normalization**:
   - Scale uniformly to the real height/width in meters (e.g. fountain `4.30 m`);
   - Center the pivot in `XY` and align the base exactly at `Z_min = 0.0` (`GROUNDING_FLOAT == 0.0`);
   - Remove faces hidden under the base (`normal.z < -0.9` at `z ≈ 0`).
3. **Generate 3 LODs**:
   - `_LOD0`: clean mesh (e.g. `1,200–2,000` tris for a hero piece);
   - `_LOD1`: `Decimate` ~`45%` (checking silhouette preservation and `Z_min`);
   - `_LOD2`: `Decimate` ~`15%` (inspect in the Visual Gate: if a hole or distorted tip appears, simplify manually or swap for a Python piece).
4. **Repack into a shared opaque atlas**:
   - **Watch the material cap!** Each AI asset comes with its own 2K texture (= +1 material = +draw calls).
   - *Bake* the piece's albedo (or a set of 2–4 pieces from the same square) into **a single opaque atlas** (`1024²` or `2048²`, `bleed_px = 4`, `alpha = 255`, no unnecessary PBR maps in `Mobile/Diffuse` shaders) or fit it into free space in a compatible existing atlas.
5. **Lightweight collider**: create simple `BoxCollider`(s) in the module's collider JSON instead of putting a `MeshCollider` on the sculpted mesh.

---

## 3. Licensing Warning (Free 3D AI Plans)

Before publishing a commercial game with AI-generated assets:
- Check the terms of use of the plan you used: **free plans** of 3D AI platforms often license the models under **CC-BY 4.0** (requiring public attribution and making the model public in the gallery) or **prohibit commercial use**;
- Only paid plans usually grant a private commercial license. When in doubt or on a zero budget, prefer Python meshes + **CC0** textures (AmbientCG / Poly Haven) + your own HTML5 tiles.

---

## 4. Complementary Open-Source Tools for Large Projects

If your map repository grows from a few scripts into a complete city with dozens of Python and C# modules, two open-source tools deserve attention (and a third category requires caution):

### A) `Graphify` (`graphifyy`) — Highly Recommended for Medium/Large Projects
- **What it does**: generates a **local code knowledge graph** (`scripts/` + `Assets/Editor` + `Assets/Scripts`) 100% offline, without sending code to an external AI and without spending tokens.
- **Why it helps in Antigravity**: when the project passes ~20 files, instead of the agent reading 10 whole scripts to discover where a function or class lives, it queries the graph (`graphify query` / `graphify explain`) with a reduced token budget and goes straight to the point.
- **How to keep it updated**: create a short local update script (`GRAPHIFY_BACKEND=none` + `graphify update .`) and configure `.graphifyignore` to ignore `.blend`, `textures/`, `renders/`, `Library/` and `export/` (index source code only).
- **Important real limitation**: dynamic calls across folders via `sys.path.insert` with module aliases may **not appear as edges in the graph**. So use the graph to *locate* things fast, but **always confirm the impact of refactors ("who calls X?") with `grep` / `ripgrep`**.

### B) `Geometry Script` (`carson-katri/geometry-script`) — Optional (Blender 5.2+ Only)
- **What it does**: offers a clean, typed Python API for writing **Geometry Nodes, Shaders and Compositor** trees as versionable code in Git, generating editable native nodes.
- **When to use it**: excellent if you are on **Blender 5.2 or newer** and want procedural scatter systems, parametric fences or terrain that artists can adjust visually in the nodes later.
- **When NOT to use it**: if your project runs on **Blender 4.x LTS** (the add-on requires Blender 5.2+) or if you prioritize 100% deterministic meshes via `bmesh` in headless mode. And remember: even when using Geometry Script on Blender 5.2+, **always realize and convert the result into a clean static mesh** before exporting the FBX to Unity Mobile.

### C) Generalist Blender Skill Packs (Blender MCP)
- There are open-source collections of dozens of generalist Blender skills (lookdev, lighting, artistic modeling, sculpting, art direction via interactive Blender MCP).
- They are useful as an **artistic complement** for isolated pieces or style direction, but they **do not replace** the headless spatial protocol, the strict draw call/LOD budgets, and the collision/grounding locks of this Skill for Unity mobile maps.
