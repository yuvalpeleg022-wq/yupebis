# AFTER HUMANITY — Category 1.1 report: cinematic character quality & animation upgrade

Directive 02. Engine unchanged (Panda3D 1.10.16 + simplepbr + panda3d-gltf). No Category 2 work.
NIGHT SHIFT untouched. Story, dialogue, objectives, level layout and AI balance unchanged.

**Summary.** Both characters were rebuilt with real anatomy:
- separate eyeballs, functional eyelids, separated lips, mouth interior, 32 teeth, gums and a tongue
- five fingers per hand with three joints each
- a 35-joint, bone-driven face (GPU skinning kept)

They keep the identity, clothing and colours of the Category 1 AI scans. The game now has 10
expression presets and a 13-shape viseme lip-sync driven by the existing voice audio, with
blinks, gaze and breathing. It works in gameplay (Okafor) and in an in-engine showcase recorded from the running game.

New performance clips for Okafor (kneel, look up, plead, rise, transform, tremble) and Daniel (run,
irregular breathing, finger-by-finger hand study) are in place. The opening cinematic has irregular
breathing and disorientation. All 25 Category 1 tests still pass, plus 9 new ones. Chapter 1 is playable
start to end. During play the average frame rate is within ~2 % of Category 1 (31.6 vs 32.3 FPS), with the
95th-percentile frame +3.4 ms during the encounter. The limitations at the end are real and are not hidden.

---

## 1. Preservation (done first)
| Item | Result |
|---|---|
| Git backup | branch **`backup/ah-category1-baseline`** on origin (= commit `c66f427`, end of Category 1). Annotated tag `ah-category1-baseline` exists locally; pushing the tag failed ("remote end hung up", tag pushes appear to be refused by the remote) — the branch is the remote backup. |
| Archive | `after-humanity/backups/category1_baseline_20261202.tar.gz` (125 MB, local only, git-ignored) |
| BEFORE evidence | `media/screenshots/d02_before/` (8 in-engine stills), `media/footage/d02_before_characters.mp4` (29.6 s, same shot list/cameras/lights as AFTER, Category 1 models loaded from git history) |
| Tests | 25/25 Category 1 tests unchanged and passing; 9 tests added (34 total) |
| Story / gameplay | no screenplay, dialogue text, objective, level or balance change; Okafor's awakening keeps its timings (lines at 0.2 s and 3.7 s, chase at 5.0 s) |

## 2. Character reconstruction

**Why not repair the AI meshes?** The Category 1 meshes were single fused surfaces with painted eyes, a
sealed mouth, mitten hands and torn hair. That isn't repairable topology. Following the directive
("reconstruct or regenerate"), each character was rebuilt on the **CC0 MakeHuman** base mesh:
- MakeHuman `LICENSE.md` section C covers the base mesh, targets, rig, weights and face pose units.
- The data was fetched by `tools/assets/fetch_makehuman.py`; no MakeHuman code is run.
- The AI scan is kept as the **identity source**: face shape, silhouette, clothes and colours.

Pipeline: `docs/pipeline/CHARACTER_PIPELINE.md`.

| Requirement | Result | Evidence |
|---|---|---|
| Separate eyeballs with materials | 2 eyeball meshes per character, cornea bulge, procedural iris/pupil/limbal ring/sclera veins (Okafor bloodshot), glossy material, seated against the lids by ray casting | `d02_after/*_face_sheet.jpg` |
| Functional upper + lower eyelids, natural blinking | MakeHuman lid topology + `orbicularis03/04` bones; blinks (incl. double blinks, faster when afraid), lids follow vertical gaze | face sheets, showcase |
| Functional jaw; teeth, gums, tongue, mouth interior | MakeHuman jaw + mouth bag; 16 + 16 individual crowns on a dental arch, gums, 5-segment tongue rig | `vis_A`, `expr_snarl` tiles; showcase 20–22 s |
| Separated, deformable lips | MakeHuman lip ring (`oris01/03/05/07`, `risorius03`, `levator05/06`) | viseme tiles |
| Five anatomically correct fingers, independent articulation | MakeHuman hands; 15 finger joints per hand; rolls from each finger's flexion plane; independent curls in `plead`, `kneel_look`, `fp_examine_hands` | `d02_blender_validation.jpg` row 2, showcase 14–18 s and 42–48 s |
| Realistic facial proportions / identity | 13 face landmarks per character, head affine + compact RBF, surface fit, AI albedo baked (2048² head texture) | `d02_build/*_ai_front.png` vs `*_bake_face.png`, `d02_before_after_closeups.jpg` |
| Clean topology, correct weights | MakeHuman quad topology (13 380-vertex body), CC0 weights, ≤ 4 influences; folded faces after the fit relaxed (Okafor 256 → 6, Daniel 484 → 11 remaining, under the hair / in the toes) | build log, `rig_report.json` |
| No fused fingers / missing eyes / sealed mouths | verified by `tests/test_characters.py` (parts, joints, mouth shapes) and the renders | tests, sheets |

Budget per character: **39 196 triangles** (Category 1: 24–26k). The rig has 112 bones in Blender and
**88 deforming joints exported** (simplepbr's GPU skinning limit is 100).

Textures: 2 × 2048² skin, 2 × 512² eyes and 1 × 1024² hair. glb size: Okafor 2.7 MB, Daniel 2.4 MB.

## 3. Body rigging and animation

| Requirement | Result |
|---|---|
| Spine, neck/head, clavicle, arms, legs, finger joints | `pelvis, spine_01-03, neck_01, head, clavicle, upperarm, lowerarm, hand, 15 finger bones, thigh, calf, foot, ball` per side (Category 1 names kept so game code and the animation library are unchanged) |
| IK/FK controls | Source rigs `content/characters/*/source/*_rig.blend` carry `ik_arm_*`, `ik_leg_*` targets and `pole_*` bones with IK constraints at influence 0 (FK = what is exported; set influence 1 for IK). Clips are authored with analytic 2-bone IK and baked to FK. |
| Foot planting, alternating locomotion, weight transfer, hip rotation, arm counter-swing | `anim_library.gait`: stance feet slide back at exactly the travel speed (the game moves the root at that speed), pelvis bob/sway/yaw, opposite arm swing (walk, run for both characters) |
| Breathing / idle | `idle` (both), `breath_heavy` (Daniel: irregular, gasping) |
| Trembling | `tremble()` layer in `kneel_weep`, `kneel_look`, `kneel_rise`, `plead`, `transform`, `breath_heavy`, `fp_examine_hands` |
| Validated in Blender | `media/screenshots/d02_blender_validation.jpg` (walk, finger sequence, look-up) |
| Validated in Panda3D | showcase, gameplay footage, `tests/test_characters.py` |

**Okafor's performance in the game** (`game/ai/infected.py`):

| Moment | What she does |
|---|---|
| Dormant | kneels crying with a trembling crying face |
| Approached | plays `kneel_look`: hands come down, she looks up, eyes on the player, fear + crying, lip-synced plea |
| 1.6–3.6 s | rises (`kneel_rise`) while turning to the player |
| 3.7 s, "...Run." | `transform` clip (spasm, head snaps up); pain changes to snarl |
| Chase / attack | snarl, eyes locked on the player |
| Stagger | pain |
| Lucid moments | crying face, lip-synced "I'm sorry" |
| Search / return | tension, then sadness and exhaustion |

Timings and AI decisions are as before.

**Daniel (opening cinematic, first person)** keeps the screenplay and timings:
- gradual eye opening with partial blinks (existing)
- **irregular breathing**: ragged rhythm plus gasps at the failed sit-up, at seeing his hands, at "Who are you?" and at the impact
- **disorientation**: decaying head sway and blur pulses
- natural head micro-motion, faded out before the hand-off to gameplay
- **trembling hands with finger-by-finger flexion** (`fp_examine_hands`)

## 4. Facial animation system (in the game)
`game/characters/face.py` (details in `docs/pipeline/FACIAL_ANIMATION.md`):
- **Expressions:** neutral, fear, sadness, anger, pain, confusion, shock, crying, exhaustion, subtle
  tension (+ snarl), blended over time.
- **Facial controls:** eye movement with saccades, blinking, brows, cheeks, lip compression (`lowerLipUp`,
  `UpperLipBackward`) and jaw.
- **Evidence:** `media/screenshots/d02_after/okafor_face_sheet.jpg` and `daniel_face_sheet.jpg`, rendered by
  the Panda3D game renderer, with every expression and viseme on both characters.

## 5. Lip sync (in the game, not jaw-only)
- `tools/lipsync/lipsync.py` writes a **fine viseme set** for all 28 lines from the existing voice audio:
  rest, A, E, I, O, U, MBP, FV, L, SZ, TH, WQ and ETC.
- Diphthongs are split, lip rounding and closures are anticipated (coarticulation), and attack/release is
  asymmetric, so lips close and round rather than only the jaw moving.
- The pauses come from the voice activity, and the emotional face stays on the upper face during speech.
- Example: "Who are you?" → ETC → U → A → WQ → I → U.
- The test asserts that A drops the jaw > 8° and MBP < 3°, and that O and I move the lip ring differently.

## 6. Cinematic quality demonstration (recorded from the running game)
**`media/footage/d02_showcase_ingame_58s.mp4`** — 58 s, 1280×720, `python3 -m game.main --showcase
--capture out.mp4 --quality high`.

It is the game itself: the Quarantine Chamber of the real level, the game's render pipeline and the
runtime face rig. Only the lights are temporary showcase lights. Frames are stepped at a fixed 30 fps for
an even recording; without `--capture` the same sequence plays in real time.

| Time | Content |
|---|---|
| 0–5 s | Okafor crying and trembling, hands on her face |
| 5–11 s | Okafor looks up; "Please... don't let me hurt anyone." lip-synced, fear |
| 11–14 s | Okafor slowly stands |
| 14–18 s | pleading hands with independent fingers; "Please... please..." |
| 18–22 s | "...Run.", spasm, transformation into the snarl |
| 22–25.6 s | Okafor runs |
| 25.6–28.6 s | Okafor attacks |
| 28.6–36 s | Daniel with irregular breathing; "Who are you?", "Breathe. Breathe. You're okay." with saccades and blinks |
| 36–42.6 s | expression transitions: neutral → sadness → anger → shock → crying → tension |
| 42.6–48 s | fingers flexing one by one |
| 48–53 s | Daniel walks |
| 53–54.8 s | Daniel runs |
| 54.8–58 s | Daniel's face goes from shock to fear |

Also:
- `media/footage/d02_gameplay_encounter_okafor.mp4` — **actual gameplay**, real-time x11grab, bot "witness" route.
- `media/footage/d02_ch1_full_playthrough_new_characters.mp4` — full Chapter 1 by the bot, real time.

## 7. BEFORE / AFTER
- `media/screenshots/d02_before_after_closeups.jpg` — the same 8 shots, the same cameras and lights, in the Panda3D renderer.
- `media/footage/d02_before_characters.mp4` and `media/footage/d02_after_characters.mp4` (29.6 s each, same shot list).
- The Category 1 gameplay footage (`after_humanity_ch1_*.mp4`) is the BEFORE gameplay reference.

## 8. Regression
| Check | Result |
|---|---|
| `xvfb-run -a python3 -m pytest -q tests` | **34 passed** (25 Category 1 + 9 new in `tests/test_characters.py`) |
| Fresh clone of the branch | tests pass and the game starts. This exposed and fixed a Category 1 bug: `.gitignore` `save/` also ignored the `game/save` package, so a fresh clone could not start. |
| Intermittent `test_walk_and_collide_with_wall` | It failed once on a cold first run. Textures and shaders were uploaded on the first frames, which slowed the walk. Fixed in the game, not in the test: the scene is prepared at load (`prepare_scene`). It passes on a cold fresh clone. |
| Chapter 1 start → end | Bot full route: **CHAPTER COMPLETE** in three separate runs (recorded; unrecorded A/B; unrecorded after the bounds fix). The encounter went through all states: awakening → chase → lucid → search → attack → death → checkpoint reload → stealth retry. |

## 9. Performance (software rendering only: Mesa llvmpipe, 4 vCPU, no GPU)
All numbers were measured on this machine. They are CPU software-rendering numbers and say nothing
definite about GPU performance.

**A. Full Chapter 1 playthrough (bot, low preset, 1280×720, unrecorded, same machine, back to back)**

| Build | Frames | Avg FPS | p50 ms | p95 ms | p99 ms | 1 % low FPS | Peak RSS MB |
|---|---|---|---|---|---|---|---|
| Category 1 baseline (`backup/ah-category1-baseline`) | 10 730 | **32.3** | 28.79 | 48.20 | 61.21 | 16.3 | 1 422 |
| Category 1.1, first version (infinite character bounds) | 7 680 | 28.2 | 33.43 | 52.06 | 60.60 | 16.5 | 1 401 |
| **Category 1.1, final** (finite bounds, distance-throttled face) | 8 684 | **31.6** | 29.27 | 51.64 | 62.88 | 15.9 | 1 402 |

Profiles: `profiling/ab_baseline_*.json`, `ab_d02_*.json`, `ab_d02b_*.json`.

- Median frame time: +0.5 ms. Encounter-heavy p95: +3.4 ms. Memory: −20 MB.
- The first version's −4 ms was my own regression, found by this A/B: infinite bounds meant Okafor was
  drawn from every room. It was fixed before the final runs.
- The recorded run (x11grab encoder running alongside, first version) measured 26.5 FPS:
  `profiling/d02_full_playthrough_*.json`.

**B. Character close-up cost** (`tools/bench/character_bench.py`). Okafor fills much of the screen at
2 m; she is playing `walk`, with power and the flashlight on. Average frame time in ms:

| Preset / resolution | Rebuilt + face rig | Rebuilt, static face | Category 1 model | Room only (rebuilt run / Cat. 1 run) | Face rig update (Python) |
|---|---|---|---|---|---|
| low 1280×720 | 42.07 | 38.27 | 36.08 | 29.22 / 27.72 | 0.58 |
| medium 1280×720 | 76.42 | 76.50 | 76.82 | 59.09 / 59.57 | 0.49 |
| high 1280×720 | 137.17 | 137.06 | 136.84 | 116.29 / 114.71 | 0.50 |
| low 1920×1080 | 63.11 | 62.26 | 63.11 | 53.75 / 54.21 | 0.50 |
| medium 1920×1080 | 133.07 | 131.69 | 132.42 | 108.41 / 112.22 | 0.56 |
| high 1920×1080 | 253.76 | 250.21 | 248.09 | 218.47 / 220.92 | 0.52 |

Raw data: `profiling/d02_character_bench_720p_low_medium.txt`, `profiling/d02_character_bench_1080p_720p_high.txt`.

- **Rendering + skinning** a close-up character costs about the same as Category 1 (−1.4 to +4.5 ms,
  within run-to-run noise, apart from high 1080p where the 39k-triangle character with 2048² textures
  is ≈ +4.5 ms).
- **Animation blending** is C++ and part of these numbers.
- **The facial animation** itself is the face rig's Python update: **0.5–0.6 ms per character per frame**.
  In the showcase two rigs together averaged 0.80 ms (p95 1.17 ms) over 1 740 frames. Okafor's face
  updates at ~7.5 Hz when she is more than 9 m from the camera.

**C. Verdict.**
- **60 FPS at 1080p is not achieved on this machine and is not claimed.** No GPU was available.
- On this CPU rasteriser the character work costs ≈ 0–4.5 ms per frame on top of a 29–220 ms
  scene-dependent frame.
- A GPU measurement is still required: `tools/bench/perf_report.py` and `tools/bench/character_bench.py`
  run unchanged on GPU hardware.


## 10. Lighting investigation (baked lighting)
Investigated, **not implemented** in this directive:
- simplepbr 0.13 reads occlusion from the ORM texture's red channel on **UV0**. The level's UV0 is the
  tiled material UV, so a lightmap needs a unique second UV set plus a shader change (lightmap sampler on
  `p3d_MultiTexCoord1`), or per-vertex baked AO.
- The architecture is low-poly boxes, which are too coarse for vertex AO without subdivision.
- The viable path is a Cycles bake of indirect light/AO into a second-UV atlas per room, multiplied in a
  patched simplepbr fragment shader (the project already patches simplepbr sources in
  `game/render/shader_patches.py`).
- On llvmpipe this would *add* a texture fetch per pixel, so there's no speed gain here. Its value is
  visual (contact shadows), and it should be measured on a GPU.
- Existing scalable settings are unchanged. The character rebuild added per-frame scene preparation at
  load and finite character bounds.

## 11. Limitations (honest)
1. **Identity fidelity:** the faces follow the AI scans through 13 landmarks plus a surface fit and the
   baked albedo, but fine sculpted detail is smoothed. Close-ups read as the same people, slightly softer
   and more "game-like" than the scans.
2. **Hair** is a smoothed volume (voxel-remeshed AI hair cards with the baked hair albedo). There are no
   strands or alpha cards, so it has a sculpted-helmet look.
3. **Eyebrows** come from the texture only. **Eyelashes were removed:** the CC0 helper strips read as
   black bars in close-up.
4. **Skin** is baked albedo with one roughness value. There's no normal/roughness map, no subsurface
   scattering, and no nail detail (hands are repainted from forearm skin).
5. **Teeth** are procedural, subdivided boxes. They read correctly in speech, but are simple in an extreme
   close-up. The mouth interior reads grey-blue under a cool fill light.
6. **Face rig:** it's MakeHuman's (bones, no corrective shapes). Expressions are strong but not
   film-grade; lip roll and stickiness aren't modelled.
7. **Lip-sync timing** comes from espeak phonemes laid onto voiced spans (no forced aligner; Rhubarb's
   binaries are still unreachable). Good at conversational distance; an exact phone-level alignment
   would improve plosives.
8. **Animation is procedural** (no motion capture):
   - Foot planting is exact for the authored in-place clips on flat floors.
   - There's no runtime IK for uneven ground (the level has none).
   - "Looking at the player" uses the eyes plus body turning, not a runtime neck/head IK layer.
9. **Daniel's face** isn't seen in gameplay (the game is first person). His facial performance is shown
   in the showcase.
10. **Clothing** is part of the body surface (baked), with no cloth simulation. The scrubs read slightly
    form-fitting.
11. **Performance:** no GPU was available, so **60 FPS at 1080p is not claimed**. The numbers above are
    llvmpipe software rendering.
12. The **remote tag** `ah-category1-baseline` couldn't be pushed. The backup branch exists on origin.
