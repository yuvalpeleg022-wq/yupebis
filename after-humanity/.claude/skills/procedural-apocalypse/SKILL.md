---
name: procedural-apocalypse
description: Procedural ruined-city and environment generation for AFTER HUMANITY with headless Blender (bpy 5.1.2) - building blocks, broken and boarded windows, shopfronts, rubble, sidewalks, PBR materials from Poly Haven (CC0), LOD and collision exports for Panda3D. Use when generating or prototyping city geometry, texturing environment assets, or extending the Northgate district builder.
---

# Procedural apocalypse environments (AFTER HUMANITY)

## Activation
Use this skill when you:
- prototype new city blocks, streets or ruins before they go into `tools/blender/city/*` / `tools/city/northgate_plan.py`;
- need PBR materials for environment assets (Poly Haven CC0 only);
- export environment geometry for the game (visual LODs + collision proxies);
- review `content/levels/northgate/*` generation or the city master plan (`docs/design/CITY_MASTER_PLAN.md`).

## Project context
- City pipeline: `tools/city/northgate_plan.py` -> `content/levels/northgate/plan.json`; Blender builder
  `tools/blender/city/*` -> `city.glb`, `city_alpha.glb`, `layout.json` (colliders, props, nav, spawns, triggers).
- Runtime: `game/world/city.py` CityLevel - 50 m cells, merged architecture per cell (`arch_i_j`), decal / cut-out /
  furniture nodes hidden per cell by preset distance, prop LOD chains from `content/props/lod/<key>_l1/_l2.glb`.
- Existing fetcher: `tools/assets/fetch_polyhaven.py` (manifests `polyhaven_manifest.json`,
  `polyhaven_city_manifest.json`) into `content/_cache/polyhaven`. Licences recorded in `docs/tech/ASSET_LICENSES.md`.
- Canon: Port Calder / Northgate are fictional; **no real brands, signage, people or places** (CANON §13.6).
- Blender in this environment is the **bpy 5.1.2 Python module** (`python3 -I script.py`), no GUI, no `blender` binary.

## Technical guidance
1. Always `import bpy` before `bmesh` (importing bmesh first fails with ModuleNotFoundError).
2. Build in metres, Z up, ground at z = 0; sidewalks at WALK_H 0.15 like the city.
3. Windows as recessed bays (inset + extrude inward) so silhouettes read at distance; vary per bay: intact,
   broken (dark interior, jagged glass card), boarded (plank material). Ground floor = shopfront band.
4. Parapets from an inset roof dropped 0.8 m - cheap and reads well against the sky.
5. World-space UVs (box projection scaled by metres) keep texel density constant across buildings; use one
   material per surface type to keep draw calls low.
6. Materials: Principled BSDF with diffuse, normal (Non-Color, Normal Map node), roughness and AO from Poly Haven;
   export with `export_tangents=True`.
7. Export three visual LODs (decimate collapse for l1/l2) plus a collision file of `col_*` boxes with
   `export_materials="NONE"` (otherwise textures are embedded in the collision glb).
8. Never write into `content/` from a prototype: output to `sandbox/` and promote through the city builder.

## Official documentation
- Blender 5.1 Python API: https://docs.blender.org/api/5.1/
- bmesh operators: https://docs.blender.org/api/5.1/bmesh.ops.html
- glTF exporter: https://docs.blender.org/manual/en/latest/addons/import_export/scene_gltf2.html
- Poly Haven public API: https://github.com/Poly-Haven/Public-API (endpoints `https://api.polyhaven.com/files/<id>`),
  licence CC0: https://polyhaven.com/license

## Reusable scripts
- `scripts/polyhaven_pbr.py ASSET OUT_DIR [--res 1k]` - downloads diffuse / normal (GL) / roughness / AO maps for a
  Poly Haven texture through the public API, verifies each file's MD5 against the API, writes
  `<asset>_polyhaven.json` (source URLs, licence CC0, hashes). Verified: `red_brick_03`, `asphalt_02` at 1k.
- `scripts/procedural_block.py --out DIR [--seed 7] [--tex DIR] [--wall red_brick_03] [--buildings 3] [--lods 0.5,0.2] [--blend]` -
  builds a row of N buildings (recessed window bays with intact/broken/boarded variants, shopfront, parapet,
  sidewalk, rubble), applies the Poly Haven materials and exports `block.glb` (tangents), `block_l1.glb`,
  `block_l2.glb`, `block_col.glb` and `block_report.json`.
  Verified: 3 buildings, l0/l1/l2 = 665 / 439 / 305 triangles, 4 collision boxes, 0.98 s; loads in Panda3D
  (`inspect_model.py`), LOD switching verified by render (`scene_bench.py lod`, 6/6 samples), collision proxies
  verified with Bullet (`dynamic-destruction/scripts/bullet_physics_test.py`: 85 % of down-rays hit, capsule sweep
  stops at the building face y = 0).

```bash
python3 -I .claude/skills/procedural-apocalypse/scripts/polyhaven_pbr.py red_brick_03 sandbox/toolchain/out/tex
python3 -I .claude/skills/procedural-apocalypse/scripts/procedural_block.py --out sandbox/toolchain/out/urban --tex sandbox/toolchain/out/tex
```

## Performance requirements
- Per 50 m cell: architecture faces in the low thousands (current Northgate worst cell `arch_3_3` = 3,516 faces);
  whole C2-1 district 126,862 triangles.
- One material per surface type; textures 1k-2k for buildings (4k only for hero surfaces, never > 4096).
- Every prop/building block has a collision proxy of boxes; triangle-mesh collision only when boxes cannot work.

## Validation procedure
1. `inspect_model.py` on each exported glb (tangents present, grounded, texture sizes).
2. `scene_bench.py lod L0 L1 L2 --switch ...` - every sample draws the expected level.
3. `bullet_physics_test.py --col block_col.glb` - rays hit, sweep stops at walls, not at the kerb.
4. Render a still and inspect it (no z-fighting, no stretched UVs). Optionally run the vendored
   `blender-asset-qa` `qa_check.py` on the .blend (verified on bpy 5.1.2: it found the missing relative texture
   paths and back-to-back hidden faces in the sandbox block).
5. `open-world-streaming/scripts/layout_budget.py` when the layout grows.

## Common failure modes
- Textures embedded in collision glb -> `export_materials="NONE"`.
- Relative texture paths break when the .blend moves (qa_check reports "missing texture file") - pack or use absolute
  sandbox paths for prototypes.
- Normal maps imported as sRGB -> set Non-Color.
- Decimate destroys window bays at l1 -> keep bays as separate objects or use planar decimation.
- Real-world signage or brand-like names in generated text -> run `narrative-continuity/scripts/canon_lint.py`.

## Project constraints
- Free tools and CC0/own assets only; BlenderGIS / city3d-skill style real-map imports conflict with canon (real
  places) and need blocked hosts - not used.
- Do not modify existing level files during toolchain work; do not start Category 2 expansion without approval.

## Acceptance criteria
- Exported files load in Panda3D with no warnings, LODs switch correctly, collision verified with Bullet.
- Licence and source of every texture recorded (the `_polyhaven.json` sidecar + `docs/tech/ASSET_LICENSES.md` on promotion).
