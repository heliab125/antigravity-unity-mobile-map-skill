**Language:** [English](03_atlas_texturas_html_e_uv_stretch.md) | [Português (BR)](03_atlas_texturas_html_e_uv_stretch.pt-BR.md)

# 03 — Texture Atlases (CC0 + HTML5→PNG), `OUTSIDE_DIFF = 0` and UV Stretch Control

In Unity mobile games, most GPU bottlenecks come from **too many materials** (breaking batching and multiplying draw calls) and **distorted UVs** (making facades look blurry or stretched).

This guide explains how to build professional opaque atlases 100% for free, combining CC0 textures + tiles generated in HTML5/CSS/SVG + procedural noise, while keeping `MAX_UV_STRETCH <= 1.40`.

---

## 1. Anatomy of an Ideal Mobile Atlas

- **Resolution**: `2048 × 2048` px (or `1024 × 1024` for small blocks), always **Power of Two (POT)** for ASTC/ETC2 compression on Android.
- **Opacity**: `alpha = 255` on 100% of pixels (except if there is a single explicit *alpha-clip/cutout* atlas for horizontal signage). Zero alpha blending!
- **Bleed**: **`bleed_px = 4`** around each tile (replicating the tile edges outward) + `gap >= 6 px` between cells, avoiding colored lines in distant mipmaps.
- **UV inset**: pull the UV coordinates `2 px` inward from the `rect` (`UV_INSET_PX = 2.0`), guaranteeing bilinear filtering never leaks into the neighboring tile.
- **Companion JSON manifest** (`atlas_<area>.json`):

```json
{
  "atlas_size": [2048, 2048],
  "bleed_px": 4,
  "alpha_opaque": true,
  "rects": {
    "wall_plaster_warm": [6, 6, 500, 500],
    "brick_facade_red": [518, 6, 500, 500],
    "shop_sign_bakery": [6, 518, 500, 244]
  },
  "tile_m": {
    "wall_plaster_warm": [3.0, 3.0],
    "brick_facade_red": [3.0, 3.0],
    "shop_sign_bakery": [4.0, 2.0]
  },
  "subrects": {
    "gate_pedestrian_leaf": [1030, 518, 120, 244]
  },
  "free_regions": [
    [1536, 1536, 512, 512]
  ]
}
```

> **Classic trap:** never save the contact sheet (`*_contact.png`) inside the `textures/` folder. Contact sheets are usually not POT and end up copied into Unity or failing the texture audit. Always save them in `renders/<area>/`.

---

## 2. Free Base Pack: CC0 + HTML5/CSS/SVG → PNG + Procedural

Instead of relying on paid generators or drawing everything manually in Photoshop, combine three complementary sources in the same atlas:

### A) Free CC0 textures (natural and architectural surfaces)
Download free albedo maps, free for commercial use, at:
- **AmbientCG** (`ambientcg.com`) — asphalt, concrete, plaster, brick, packed dirt, grass, granite;
- **Poly Haven** (`polyhaven.com/textures`) — wood, ceramic roof tiles, stone sidewalk, oxidized metal.

Technical tip: you can also extract just the **high frequency** (*high-pass grain*) from a CC0 photo with `a - GaussianBlur(a)` and blend it into procedural surfaces via NumPy to add realistic microtexture without obvious repetition marks.

### B) Graphic tiles in HTML5 / CSS / SVG / Canvas → PNG
For elements with **crisp typography, frames, shop windows, gates, windows, menus, signs and store stickers**, HTML5 + CSS + SVG beats any procedural drawing in Pillow:
- Use the template [atlas_html_starter.html](../templates/atlas_html_starter.html);
- Each tile is a `<div class="tile" data-name="slot_name" style="width:512px;height:256px;">`;
- Render each element to an exact-size PNG via Playwright/Chromium headless or `html2canvas` on a simple local server;
- **Important**: use only 100% fictional brands, store names and texts to avoid trademark problems in the game.

### C) Procedural surfaces (NumPy + Pillow)
Ideal for quick color variations, tile grout lines, damp stains at the base, baseboard dirt, irregular transition bands (e.g. packed dirt → sparse grass) and deterministic packing (*skyline packer* on a `16 px` grid).

---

## 3. Updating Slots Without Corrupting the Rest of the Atlas (`OUTSIDE_DIFF = 0`)

When a map already has approved areas using `atlas_district_2048.png` and you need to add 2 or 3 new tiles in the free spaces (`free_regions`) or repaint a specific slot:

1. **Make an immutable backup** of the original PNG and JSON before changing anything (e.g. `docs/_backup/<area>_pre/`);
2. The patch script must be **idempotent**: it always reads from the original backup, paints **strictly** inside the target rectangles (`CELLS`) with its own 4 px bleed, and writes the new PNG;
3. **Mandatory mathematical check (`OUTSIDE_DIFF == 0`)**:

```python
import numpy as np

# mask = True only inside the allowed cells (including bleed)
diff_outside = np.any(new_rgba[~mask] != orig_rgba[~mask], axis=-1)
outside_diff_px = int(np.count_nonzero(diff_outside))
assert outside_diff_px == 0, f"Atlas corrupted outside the allowed cells: {outside_diff_px} px"
```

4. If the atlas has cutouts with transparency (e.g. a signage/trim atlas), **preserve the alpha channel** when reloading/saving — flattening to RGB would paint asphalt arrows with a black background.

---

## 4. How to Guarantee `MAX_UV_STRETCH <= 1.40` on 100% of Faces

### The stretch formula (anisotropy)
For each visible face, compute the affine Jacobian between the face's 3D plane (in meters) and the UV coordinates (in atlas pixels) and compare the aspect ratio or the singular values (`s1 / s2`):

```text
stretch = max((world_w / world_h) / (uv_w / uv_h), (uv_w / uv_h) / (world_w / world_h))
```

Mandatory target: **`stretch <= 1.40`** (in isometric construction with `mesh_builder_base.py`, the normal range is `1.00` to `1.15`).

### Two correct strategies by texture type

| Texture type | How to map without stretching | What NEVER to do |
|---|---|---|
| **Smooth surfaces / plaster / paint / metal** | **Proportional crop ("cover")**: keep a uniform `px/m` scale and use only the needed sub-rectangle of the tile | Stretch the whole `[u0..u1, v0..v1]` rectangle over a `12 m × 3 m` wall (produces stretch `4.0`!) |
| **Repeating-pattern textures (brick, stone, roof tile, cobogó, railing)** | **Modular panels**: subdivide the wall into segments of width `≤ tile_m[0]` (e.g. modules of `1.8 m` to `3.0 m`), mapping each panel with isometric `1:1` scale | Throw a single `3 × 3 m` tile over an `18 m` wall — the bricks become stretched stripes |

### Collapsed UV ("vanished facade")
Another frequent bug is a face whose UV width or height is near zero (`uw ≈ 0` or `uh ≈ 0`), sampling only 1 pixel of solid color from the atlas. The auditor [uv_and_geo_audit.py](../templates/uv_and_geo_audit.py) automatically flags any face with `uv_collapsed` (`stretch = 999.0`), letting you fix it with proportional planar projection inside the tile itself.

---

## 5. Shop Windows and Interiors without Alpha Blending (Fake Opaque Glass)

Translucent glass planes (`Alpha Blend`) over interiors destroy FPS on mobile GPUs because of *overdraw* and transparency sorting.

The proven technique for stores and commercial buildings:
1. **No transparent glass plane**: leave the opening physically open in `_LOD0` to reveal a shallow 3D interior (`3–6 m` deep) with shelves, counter and signs on an opaque atlas (with slight self-illumination in Unity).
2. **Fake opaque glass** (`glazing_run`): add aluminum framing, thin mullions, metal handles, opaque stickers (hours/payment) and 2 very thin diagonal strips of light reflection on the shop window plane. The brain reads "clean glass" instantly with **zero transparency cost**.
3. **LOD1 and LOD2**: replace the 3D interior with a single opaque shop-window quad/decal (`+0.06 m` in LOD1 and `+0.15 m` in LOD2) in front of the closed facade, keeping silhouette and visual readability at minimal triangle cost.
4. **Shop window collision**: place a thin `BoxCollider` on the exact shop window plane via JSON (`glazing_colliders.json`) — so the player/vehicle reaches the door without entering the decorative interior.
