---
name: panda3d-engine-expert
description: Panda3D 1.10 engine work for AFTER HUMANITY - loading glTF through panda3d-gltf, Actor/skinning, simplepbr and the project's shader patches, Bullet collision, LOD, instancing, render-state and scene-graph debugging on the llvmpipe software renderer. Use when touching anything under game/ that talks to Panda3D, when an exported asset loads wrong in the engine, or before claiming an asset or render change works in-game.
---

# Panda3D engine expert (AFTER HUMANITY)

## Activation
Use this skill when:
- a model, animation or texture from Blender looks or behaves differently in the game than in Blender;
- you change `game/render/*`, `game/world/*`, `game/characters/*`, `game/player/controller.py` or any Panda3D call;
- you add an asset to `content/` and need to prove it loads (joints, clips, tangents, bounds, grounding);
- a frame-time or memory question needs an engine-side answer (scene graph size, geoms, states).
Do not use it for gameplay design questions (see `survival-combat`, `aaa-horror-design`).

## Project facts (verified in this repo, commit 9949c10 baseline)
| Item | Value |
|---|---|
| Engine | Panda3D 1.10.16, Python 3.13, panda3d-gltf 1.3.0, panda3d-simplepbr 0.13.1, Bullet (panda3d.bullet) |
| Renderer in CI/sandbox | llvmpipe (Mesa 25.2.8, LLVM 20) - CPU GL 4.5, 4 vCPU, **no GPU** |
| Entry | `game/main.py` -> `game/core/app.py` (`Game`, EventBus in `game/core/events.py`) |
| Render | `game/render/pipeline.py` (simplepbr HDR + custom `post.frag`), `game/render/shader_patches.py` (spot penumbra, IBL removed, `u_sss`, `u_hair`, `u_alpha_cutoff`, `u_spec_occl`) |
| Presets | `game/settings.py` QUALITY_PRESETS: low 3 lights / no shadows / render_scale 0.55; medium 5 / 512 / 0.75; high 8 / 1024 / 1.0 |
| Model cache | game prc sets `model-cache-dir` empty - keep it that way in every tool |
| Characters | `content/characters/<name>/<name>_game.glb`: 90 joints (55 body + 35 face), no morph targets, GPU skinning |
| City | `game/world/city.py` CityLevel, 50 m cells, DRAW distances per preset, LODNode per prop |

## Technical guidance
1. **Loading.** Both the assimp and gltf loaders register `.glb`; the game relies on panda3d-gltf's entry point. Load
   through `base.loader.load_model(path)` with `model-cache-dir` empty. A stale cache entry once made a *fixed*
   asset load broken (clip fps `inf`, clip named after the mesh) - if a fix "does not take", suspect the cache first.
2. **Skinned assets** go through `direct.actor.Actor`. For multi-LOD actors use `Actor(mergeLODBundles=False)`
   (the merged-bundle path left the street infected's near LOD in rest pose under GPU skinning - see
   `game/ai/street.py` `make_actor`). Animate only the LOD drawn (`set_lod_animation`).
3. **Bounds**: measure through a holder node (`model.reparent_to(NodePath("holder"))`, `holder.get_tight_bounds()`)
   so the glTF root's Y-up -> Z-up transform is included. Props are placed at ground z by CityLevel: their min z
   must be 0.
4. **Tangents**: any normal map needs `export_tangents=True` in Blender; simplepbr reads the `tangent` column.
5. **LOD**: `LODNode.add_switch(far, near)`; there is no runtime query for the active child. Verify by rendering
   and comparing against `force_switch(i)` with a distinct colour scale per level (done in
   `game-performance-audit/scripts/scene_bench.py lod`).
6. **Camera near plane** defaults to 1.0: anything closer than 1 m is clipped. Offline renders of small objects
   need `base.camLens.set_near(...)`.
7. **Bullet**: static level geometry = `BulletRigidBodyNode` mass 0 with box shapes (CityLevel builds them from
   layout colliders); the player is a kinematic capsule swept by `game/player/controller.py` (radius 0.3,
   height 1.78, STEP_HEIGHT 0.36). Triangle meshes are only for what cannot be boxed.
8. **Instancing**: `instance_to` shares geometry but not culling/draw cost; `flatten_strong` merges batches;
   hardware instancing needs a custom shader (simplepbr's shader has no instancing path).
9. **Software GL reality**: per-pixel cost dominates. `render_scale` is the strongest lever, then light count,
   then shadow size. Never quote a frame rate without the renderer string and preset.

## Official documentation
- Panda3D 1.10 manual: https://docs.panda3d.org/1.10/python/index
- Actor and animation: https://docs.panda3d.org/1.10/python/programming/models-and-actors/actor-animations
- Level of detail: https://docs.panda3d.org/1.10/python/programming/models-and-actors/level-of-detail
- Bullet in Panda3D: https://docs.panda3d.org/1.10/python/programming/physics/bullet/index
- Config variables (prc): https://docs.panda3d.org/1.10/python/programming/configuration/list-of-build-options
- panda3d-gltf: https://github.com/Moguri/panda3d-gltf - simplepbr: https://github.com/Moguri/panda3d-simplepbr
- glTF 2.0 specification: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html

## Reusable scripts
- `scripts/inspect_model.py MODEL [...] [--json out]` - loads exactly like the game (no window, cache off) and
  reports geoms, triangles, vertices, vertex columns, textures (size/format/stage mode), materials, Z-up bounds
  and, for skinned files, the Actor view (joints, sliders, clips with frames and fps). Warns on: normal map
  without tangents, > 100 joints, prop not grounded, non-finite clip fps, texture > 4096.
  Verified: `content/characters/infected_nurse/infected_nurse_game.glb` -> 90 joints, clips at 30 fps;
  sandbox `block.glb` / `rigify_mannequin.glb` / `morph_head.glb`; a city vehicle prop.
- Related: `game-performance-audit/scripts/scene_bench.py` (LOD + instancing),
  `human-biomechanics/scripts/rig_audit.py` (clips), `facial-performance/scripts/morph_audit.py` (sliders),
  `dynamic-destruction/scripts/bullet_physics_test.py` (collision proxies, debris).

```bash
python3 .claude/skills/panda3d-engine-expert/scripts/inspect_model.py content/characters/infected_nurse/infected_nurse_game.glb
```

## Performance requirements
- Character: <= 100 skinned joints (hero rigs ship 88-90), one material set per LOD, textures <= 4096 (2048 for
  street infected), tangents present when a normal map is bound.
- City props: LOD chain (full / l1 / l2 or l1 / l2), grounded at z = 0, `flatten_strong` applied at load.
- New per-frame Python work must be measured with the profiler (`game/debug/profiler.py`) on the same preset and
  resolution before and after (see `game-performance-audit`).

## Validation procedure
1. `inspect_model.py` on every new or re-exported file - zero warnings, or each warning explained.
2. Skinned files: `rig_audit.py` - no `rest_pose_suspect`, clip fps finite.
3. Render check under `xvfb-run -a` with the game's own capture tool (`tools/showcase/*`) and compare with
   `automated-game-qa/scripts/image_diff.py` against the previous still.
4. Run the regression suite: `xvfb-run -a python3 -m pytest tests -q` -> 78 passed, 0 skipped.

## Common failure modes
| Symptom | Cause | Fix |
|---|---|---|
| Clip fps `inf`, clip named after the mesh | stale model cache / assimp loader | `model-cache-dir` empty, load via gltf |
| `KeyError: 'bufferView'` on load | sparse morph accessors from Blender 5.1 | export with `export_try_sparse_sk=False, export_try_omit_sparse_sk=False` |
| "mismatched number of frames" assert | Blender optimised away constant channels | `export_optimize_animation_size=False`, NLA_TRACKS mode |
| Near-LOD character frozen in A-pose | merged LOD bundles + GPU skinning | `Actor(mergeLODBundles=False)` |
| Black offline render of a small object | lens near = 1.0 | `set_near(r * 0.05)` |
| Flashlight a hard disc | simplepbr 0.001 smoothstep | keep shader patch 1 in `shader_patches.py` |
| Normal map looks flat/inverted | no tangent column | `export_tangents=True` |
| 18 tests skipped | no DISPLAY | run under `xvfb-run -a` |

## Project constraints
- Do not upgrade Panda3D, panda3d-gltf or simplepbr, and do not migrate engines, without owner approval.
- Do not modify gameplay, characters, narrative or level files during toolchain work; experiment in `sandbox/`.
- Never edit `tests/` to make them pass. Never touch NIGHT SHIFT.
- No frame-rate or 4K claims without a measured profiler session on the stated renderer.

## Acceptance criteria
- The asset/engine change is shown working by a script output or a rendered still, not by assertion.
- `inspect_model.py` clean (or warnings justified), regression suite 78/78 passed with 0 skipped.
- Any performance statement names renderer, preset, resolution and the session file it came from.
