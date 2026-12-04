---
name: facial-performance
description: Facial animation for AFTER HUMANITY - the joint-based face system (35 face joints, 59 MakeHuman pose units, expressions, extended visemes, blinks, gaze), lip-sync tracks, head/neck look-at, and morph-target (shape key) export to Panda3D with render-based verification. Use when changing faces, expressions, lip-sync, eye/lid behaviour, adding blendshapes, or diagnosing a face that does not move or deforms wrongly.
---

# Facial performance (AFTER HUMANITY)

## Activation
Use this skill when you:
- edit `game/characters/face.py` (FaceRig, EXPRESSIONS, VISEMES), `game/characters/head.py` (look joints) or the
  lip-sync tool `tools/lipsync/lipsync.py`;
- regenerate `content/characters/<name>/<name>_face.json` (units from `tools/showcase/extract_face_units.py`);
- consider adding morph targets / ARKit blendshapes / correctives;
- see a dead face unit, a lid crescent, teeth through lips, or a mouth that does not match speech.

## How faces work in this project
- **Bones, not morphs.** The shipped game meshes have no morph targets. 35 face joints are driven by joint "units":
  each of the 59 CC0 MakeHuman face pose units stores per-joint rotation vectors and translation deltas.
- Per frame FaceRig builds unit weights from expression presets + visemes + blinks + gaze + breathing and composes
  `q = rest * exp(sum w_k r_k)`, `p = rest_p + sum w_k dp_k` (rotation-vector blending -> smooth overlaps).
- EXPRESSIONS include fear, sadness, anger, pain, snarl ...; VISEMES = A, E, I, O, U, MBP, FV, L, SZ, TH, WQ, ETC.
  Audit on Daniel: 59 units defined, 37 used by face.py, 0 missing.
- Lip-sync: `tools/lipsync/lipsync.py` (30 fps, phonemes via espeak-style phonemizer, envelope-aligned spans,
  anticipation for WQ/U/O/MBP/FV) writes tracks in `content/dialogue/visemes`.
- Head: `neck_look` / `head_look` joints add a damped look-at within yaw +-70 deg, pitch -35..+25 deg; eyes lead
  (~0.05 s), head follows (~0.6 s).
- Character pipeline context: `docs/pipeline/CHARACTER_PIPELINE.md`, `docs/pipeline/FACIAL_ANIMATION.md`.

## Technical guidance
1. Extend expressions by **weighting existing units**; a new unit needs a new extraction and an audit.
2. A missing unit name is ignored silently at runtime - always run the face-json audit after edits.
3. Morph targets (if ever needed for correctives): Blender 5.1 sparse accessors crash panda3d-gltf
   (`KeyError: 'bufferView'`) -> export with `export_try_sparse_sk=False, export_try_omit_sparse_sk=False`.
   Panda3D animates morphs on the CPU (`hardware-animated-vertices` path not used) - measured 1.18 ms/frame for
   3,840 vertices and 8 sliders; a 15k-vertex head with 50+ keys would cost many ms on this machine. That is why the
   game meshes ship without morphs.
4. **Verify morphs by rendering.** `Actor.control_joint(None, "modelRoot", slider)` drives a slider via the node's X;
   offline `Geom.animate_vertices()` did not reflect slider values set outside a render traversal, so the audit
   renders the head lit by a camera headlight from three views and diffs against rest.
5. Eyes: keep lids following gaze pitch (upper lid ~ 0.6 of eye pitch) to avoid the sclera crescent fixed in D03/D04.
6. Speech while afraid = add viseme weights on top of the fear preset (rotation-vector blending handles it).

## Official documentation
- Panda3D CharacterSlider / morphs: https://docs.panda3d.org/1.10/python/programming/models-and-actors/actor-animations
- Blender shape keys: https://docs.blender.org/manual/en/latest/animation/shape_keys/index.html
- Blender glTF exporter (shape key options): https://docs.blender.org/manual/en/latest/addons/import_export/scene_gltf2.html
- MediaPipe Face Landmarker (478 landmarks, used for head refits): https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker

## Reusable scripts
- `scripts/morph_audit.py --face-json content/characters/<name>/<name>_face.json` - checks every unit used by
  face.py exists and drives a joint; lists unused units. Verified on Daniel: 59 defined / 37 used / 0 missing.
- `scripts/morph_audit.py --morph MODEL.glb [--expect report.json] [--frames 120]` (under `xvfb-run -a`) - per slider
  pixel-diff from three lit views, missing expected keys, CPU morph cost per frame. Verified on the sandbox head:
  8/8 sliders move, 0 missing, 1.179 ms/frame CPU morph cost (3,840 vertices).
- `scripts/morph_head.py --out DIR [--names ...] [--subdiv 4]` - test head with 8 shape keys named after project units
  (JawDrop, LipsKiss, MouthLeft/RightPullSide, Left/RightUpperLidClosed, Left/RightInnerBrowUp) exported with the
  non-sparse flags, plus a report of expected displacements.
- Vendored, verified on bpy 5.1.2: `blender-facial-shapekeys` `shapekeys.py` (creates 15 visemes and the 52 ARKit
  keys on a mesh, reports unsculpted keys). Its key names are ARKit-style, not this project's unit names.

```bash
python3 .claude/skills/facial-performance/scripts/morph_audit.py --face-json content/characters/daniel_kane/daniel_kane_face.json
xvfb-run -a python3 .claude/skills/facial-performance/scripts/morph_audit.py --morph sandbox/toolchain/out/morph/morph_head.glb --expect sandbox/toolchain/out/morph/morph_head_report.json
```

## Performance requirements
- Face update stays in the joint path (no CPU morphs on game meshes). FaceRig cost must stay negligible next to
  rendering; measure with the character bench (`tools/bench/character_bench.py`) on the same preset.
- Any proposal to add morphs must include `morph_audit.py` cost numbers for the real vertex count.

## Validation procedure
1. Face-json audit: 0 missing units.
2. Close-up stills with `tools/showcase/capture_closeups.py` / `face_grid.py`, compared to the previous still with
   `automated-game-qa/scripts/image_diff.py`.
3. Dialogue test render (`tools/lipsync/render_dialogue_test.py`) for lip-sync changes; watch with audio.
4. Regression suite: `tests/test_characters.py`, `tests/test_head_tracking.py` and the full 78.

## Common failure modes
- Unit renamed in Blender -> silently ignored at runtime (audit catches it).
- Sparse morph export crash; morph sliders that never change pixels (renamed or zero keys).
- Lid crescent / sclera showing when looking down; teeth through lips on wide visemes (A, O).
- Head tracking fighting the clip: offsets must be added relative to the clip's head direction (head.py does this).

## Project constraints
- Do not modify existing characters or face data during toolchain work. Faceit (paid Blender add-on) is not
  purchased without owner approval; HumGen3D could not be verified from this environment.
- Character likenesses are original (AI-generated identities refit to CC0 MakeHuman bases); no real people.

## Acceptance criteria
- Audits clean, close-up stills reviewed, lip-sync watched with sound, 78/78 tests.
