# Facial animation & lip-sync pipeline

## Category 1.1 (current) — bone-driven face rig in the running game

| Part | Where | Status |
|---|---|---|
| Face anatomy | separate eyeballs (cornea bulge, procedural iris/sclera), upper + lower eyelids, separated lips, mouth bag, 32 teeth, gums, tongue (`tools/blender/human/`) | working |
| Face rig | 35 deforming MakeHuman face joints (jaw, eye.L/R, orbicularis03/04 lids, oculi brows, levator cheeks/nose, oris lip ring, risorius corners, tongue chain) with CC0 weights | working |
| Pose units | 59 MakeHuman face pose units (CC0), baked per character into `content/characters/<c>/<c>_face.json` by `tools/showcase/extract_face_units.py` (read back from the exported glTF in Panda3D, so the data matches what the game sees) | working |
| Runtime | `game/characters/face.py` `FaceRig`: per frame, weights over units from expression blend + visemes + blinks + gaze + breathing; joint = rest ∘ exp(Σ w·r) — additive in rotation-vector space, GPU skinning unchanged | working, 0.4–0.6 ms/character (Python, measured) |
| Expressions | neutral, fear, sadness, anger, pain, confusion, shock, crying, exhaustion, tension (+ `snarl` for the infected) with timed cross-blends (`set_expression`, `mix_expressions`) | working |
| Visemes | rest, A, E, I, O, U, MBP, FV, L, SZ, TH, WQ, ETC — each a combination of jaw, lip-ring, corner, lip-press/roll and tongue units | working |
| Lip-sync tracks | `tools/lipsync/lipsync.py` now also writes `viseme_targets` and per-frame `vis` weights for the fine set: diphthongs split (aɪ → A+I…), rounding/closures anticipated 1–2 frames (coarticulation), asymmetric attack/release, loudness-scaled openness, `rest` in pauses | regenerated for all 28 lines |
| Emotion while speaking | expression weights on mouth units are reduced by up to 60 % while visemes are active; upper face (brows, lids, cheeks) keeps the emotion | working |
| Blinks | 2.4–5.5 s (1.4–3.2 s when afraid), 15 % double blinks, lids close fully over the eye-opening bias | working |
| Eyes | gaze toward a world point (player camera / camera) + saccades (faster when afraid); upper lids follow vertical gaze | working |
| In-game use | Okafor (`game/ai/infected.py`): expression per AI state, plea / "...Run." lines lip-synced, eyes on the player during awakening, chase, attack, lucid moments | working |
| Showcase | `python3 -m game.main --showcase [--capture out.mp4]` | working |

Evidence: `media/screenshots/d02_after/okafor_face_sheet.jpg`, `daniel_face_sheet.jpg` (all expressions and
visemes rendered by the Panda3D game renderer), `media/footage/d02_showcase_ingame_58s.mp4`,
`media/footage/d02_gameplay_encounter_okafor.mp4`.

The Category 1 description below is kept for history (jaw-only speech, morph keys on fused AI meshes).

---

## Category 1 (superseded)

## Components

| Part | Where | Status |
|---|---|---|
| Phoneme extraction | `tools/lipsync/lipsync.py` via **espeak-ng** (IPA) | working |
| Audio analysis | RMS envelope (100 Hz) + voice-activity spans with hysteresis | working |
| Alignment | phrase-aware (punctuation ↔ voiced spans), phoneme class durations | working |
| Phoneme → viseme | Preston Blair / Rhubarb-compatible set **A–H, X** | working |
| Viseme → mouth curves | jaw, mouth_open, mouth_wide, mouth_round, lips_press, lip_lower_tuck; loudness-scaled; asymmetric attack/release coarticulation | working |
| Tracks | `content/dialogue/visemes/<line>.json` for all 28 Chapter 1 lines | generated |
| Shape keys | 12 procedural keys per character (rig_character.py) | working, surface-only |
| Jaw | `jaw` bone (pivot near the ear), negative X rotation opens | working |
| Blinks | `blink_l/r` keys; random 2.4–4.8 s intervals | working (test render) |
| Eyebrows / emotion | `brow_inner_up_*`, `brow_down_*`, `mouth_frown` | working (test render) |
| Breathing, head micro-motion | spine/neck/head bone noise | working (test render) |
| Eye tracking | eye bones exist, **no eyeball geometry** on generated meshes | **not possible yet** |
| In-game speech | `game/ai/infected.py → MouthDriver` drives the jaw from the same tracks | working (jaw only: game variant has no morphs for GPU skinning) |

### Rhubarb Lip Sync
Investigated first, as requested. Rhubarb ships as prebuilt binaries on GitHub releases, which this
environment's network policy blocks. `lipsync.py` writes the same kind of data (time → viseme A–H/X), so
Rhubarb can be dropped in later: run it on a WAV and convert its `mouthCues` with the `SHAPE` table.

## Dialogue test (actual render)

`tools/lipsync/render_dialogue_test.py` renders a close-up driven only by the generated track:

```
python3 -I tools/lipsync/render_dialogue_test.py content/_cache/daniel_kane_rig.blend d_xray \
        media/footage/facial_test_daniel_d_xray.mp4 --emotion distress
```
Output: `media/footage/facial_test_daniel_d_xray.mp4` (5.4 s, 640×640, H.264 + AAC; Daniel: *"That's not
damage. That's surgical. Someone did that on purpose."*), EEVEE, 85 mm, three-point lighting, audio muxed.
Frame with the widest jaw opening: `media/screenshots/facial_test_jaw_open_frame18.png`.

Iteration log: the first render showed thin cracks around the eye and forehead when the head moved
(UV-seam duplicate vertices with different skin weights). Fixed in `rig_character.py` by welding seam
duplicates before skinning; jaw range raised from 15° to 20°; the test was re-rendered.

## Assessment / approval status
The pipeline is functional end-to-end (text + audio → visemes → animated face → video). Mouth shapes on
the AI-generated faces are limited by the meshes themselves (no inner mouth, lips not separated), so the
result reads as speech at conversational distance but **is not production-quality close-up lip-sync**.
Recommended next step before approving for cinematics: wrap a facial template with proper lip, lid and
inner-mouth topology onto the generated heads, then reuse this exact track format.
