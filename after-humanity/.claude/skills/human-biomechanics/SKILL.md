---
name: human-biomechanics
description: Human rigs and body animation for AFTER HUMANITY - the 90-joint MakeHuman-based game rig, Rigify in Blender 5.1, skin weights, locomotion clips, foot contact, loop seams, glTF export flags that Panda3D accepts, and rig/clip audits in the engine. Use when rigging or re-exporting a character, adding or retargeting animation clips, or when a character slides, pops, freezes in rest pose or deforms badly.
---

# Human biomechanics: rigs and body animation (AFTER HUMANITY)

## Activation
Use this skill when you:
- rig a new human character or re-export Daniel, Okafor (infected nurse) or the street infected;
- add, retarget or fix clips (walk, run, idle, attack, stagger, kneel_weep, kneel_rise, search ...);
- see sliding feet, rest-pose freezes, loop pops, joint flips or broken deformation in the game;
- need process images of a rig (skeleton, weights, face joints, walk) for review.

## Project rig standard
- Base: CC0 MakeHuman mesh and skeleton (`tools/assets/fetch_makehuman.py`), rigged by `tools/blender/rig_character.py`;
  shared clips from `tools/blender/anim_library.py` bind **by joint name**.
- Game rig: **90 joints = 55 body + 35 face** (jaw, eyes, lids, brows, cheeks, lip ring, corners, tongue) plus
  `neck_look` / `head_look` (no weights, driven by `game/characters/head.py`). Budget 100 joints for GPU skinning.
- Clips at 30 fps, exported as NLA tracks named after the clip. Street infected: hi (6.5k tris) and lo (1.4k) LODs
  share clips; actors use `mergeLODBundles=False`.
- Movement coupling: player walk 2.3 / sprint 4.4 / crouch 1.15 m/s; infected clip speeds `walk 0.95`, `run 3.6`
  m/s - clip playback rate must follow ground speed.

## Technical guidance
1. **Rigify in bpy 5.1.2 works headless**: `addon_enable("rigify")`, `armature_basic_human_metarig_add`,
   `pose.rigify_generate` -> 222 bones of which 35 are DEF. Export only DEF bones (`export_def_bones=True`) with
   `export_force_sampling=True` so constraints are baked.
2. **glTF flags Panda3D needs (Blender 5.1 -> panda3d-gltf 1.3.0)**:
   `export_animation_mode="NLA_TRACKS"`, `export_optimize_animation_size=False` (otherwise "mismatched number of
   frames"), push each action to an NLA track named after the clip.
3. **Facing**: Rigify metarigs face -Y; the production rigs face +Y - cameras/renders must account for it.
4. **Weights**: <= 4 influences per vertex, normalised; heat weights first, then smooth around shoulders, hips and
   neck; check the face joints do not pull the scalp.
5. **Foot contact**: in-place loops; feet must not go below z = -3 cm; root motion is not used (the game moves the
   node).
6. **Loops**: first and last pose identical (seam < 1-2 cm per joint for walk/run/idle).
7. **Joint names are the API**: the face system, head tracking and the shared clip library all bind by name.

## Official documentation
- Rigify manual: https://docs.blender.org/manual/en/latest/addons/rigging/rigify/index.html
- Blender glTF exporter (animation options): https://docs.blender.org/manual/en/latest/addons/import_export/scene_gltf2.html
- Panda3D Actor: https://docs.panda3d.org/1.10/python/programming/models-and-actors/actor-animations
- MakeHuman licensing (CC0 assets): https://static.makehumancommunity.org/makehuman/license.html

## Reusable scripts
- `scripts/rigify_game_rig.py --out DIR [--metarig basic|human] [--frames 32]` - Rigify meta-rig -> generated rig ->
  rigid-weighted cone mannequin -> keyed walk (foot IK + torso) pushed to NLA "walk" -> glTF with the flags above.
  Verified: 222 rig bones, 35 deform joints (within 100); loads in Panda3D with 1 clip.
- `scripts/rig_audit.py MODEL [--clips walk,run] [--samples 12] [--ref other.glb] [--json out]` - poses each clip
  in Panda3D, records joint positions, reports moving joints, largest spans, `rest_pose_suspect`, min foot z, loop
  seam and joint-name compatibility with a reference rig; exit 1 on a rest-pose clip. Verified: production
  `infected_nurse_game.glb` walk / idle / attack OK; sandbox Rigify walk moves 35 joints, max span 58.1 cm, loop seam
  14.7 cm (the sandbox keys are not closed - a real seam the audit caught).
- `scripts/rig_process_renders.py rigify OUT | production RIG.blend OUT [--walk walk]` - Workbench renders of the rig
  process (meta-rig, generated rig, deform skeleton, skinning, walk cycle; production skeleton, skin weights, face
  joints, walk) with captions. Never saves the .blend. Output used in `media/screenshots/process/rigging/`.
- Vendored, verified on bpy 5.1.2: `blender-character-rigging` (`rigify_build.py` basic_human generate + game skeleton
  -> GAME_rig 36 bones; `rig_check.py` pass with the warning "35 deform bones have constraints - bake animation before
  export"; `human` metarig with face generates 706 bones / 160 deform - **over the 100 budget**, do not use for game rigs).

```bash
python3 .claude/skills/human-biomechanics/scripts/rig_audit.py content/characters/infected_nurse/infected_nurse_game.glb --clips walk,idle
```

## Performance requirements
- <= 100 joints per skinned mesh (hero 88-90); <= 4 weights per vertex; clip files only with the joints that move.
- Distance LOD of animation (`set_lod_animation`) for crowds; never animate hidden LODs.

## Validation procedure
1. `inspect_model.py` (joints, clips at 30 fps, finite fps).
2. `rig_audit.py` - no rest-pose clips, feet above -3 cm, loop seams < 2 cm for looping clips, `--ref` shows full
   name overlap with the clip library rig.
3. Render the process sheet or a pose sheet (`tools/blender/render_pose_sheet.py`) and look at it.
4. Bot run to see the clip in context; regression suite 78/78.

## Common failure modes
| Symptom | Cause | Fix |
|---|---|---|
| Character in A-pose in game | merged LOD bundles, or clip names not matching NLA tracks | `mergeLODBundles=False`; NLA track per clip |
| "mismatched number of frames" | animation size optimisation | `export_optimize_animation_size=False` |
| Foot sliding | clip rate not scaled by speed | use `CLIP_SPEED` ratio |
| Pop at loop | first != last pose | close the loop, check seam with `rig_audit.py` |
| Rendered from behind | rig faces +Y, camera assumes -Y | `front=1` in `rig_process_renders.py` |
| Constraints lost in export | not baked | `export_force_sampling=True` or bake |

## Project constraints
- Do not modify existing characters, rigs or clips during toolchain work (checksums of the rig .blend files were
  verified unchanged after rendering process images).
- Cascadeur (paid tiers) and other commercial animation tools are not used without owner approval.

## Acceptance criteria
- Audit JSON with no rest-pose suspects, seams and foot heights in range, joint count within budget, a visual sheet,
  and 78/78 regression tests.
