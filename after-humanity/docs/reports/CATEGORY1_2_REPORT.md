# AFTER HUMANITY — Category 1.2 report: final cinematic character polish

Directive 03. Engine unchanged (Panda3D 1.10.16 + simplepbr 0.13 + panda3d-gltf). The character
architecture is unchanged: the same CC0 MakeHuman bodies, skeleton, 35-bone face rig and pose units,
body clips, lip-sync tracks and game code paths. No Category 2 work was started. NIGHT SHIFT is untouched.
Story, dialogue, objectives, level layout, AI decisions and balance are unchanged.

**Summary.**

What changed:
- **Skin, hair, eyes and lighting response.** Each head has a new 4096² albedo and normal map and a 2048²
  ORM map. They were baked from a dedicated **8K head-and-shoulders scan** of the same identity (3D AI
  Studio) onto the existing head UVs, with procedural pores and age-scaled wrinkles added.
- **Patched PBR shader.** The game's shader gains a wrapped-diffuse SSS approximation, Kajiya-Kay hair
  shading, alpha-tested cards with a soft edge pass, specular occlusion, hemispheric ambient and PCF
  shadow filtering. Level geometry renders exactly as before.
- **Hair.** About 1 100–1 200 alpha cards per character are grown inside the scan's hair volume, with a
  near/far LOD.
- **Brows, lashes and eyes.** 180–260 individual brow cards, lid-margin lashes and a tear line. The
  procedural eyes gain iris fibres, crypts, furrows, sclera veins and a lid shadow.

What was added:
- A runtime **head/neck tracker** on two new unweighted joints. The eyes lead, the head follows, within
  anatomical limits. Okafor looks at the player without turning her body.
- **Emotional secondary motion** on the face: lip/chin tremble, jaw tension, sob hitches, brow and mouth
  asymmetry, partial irregular blinks, arousal-driven breathing, a hesitating gaze and speech head motion.

What was measured:
- 63 tests pass: the 34 original tests unchanged, plus 29 new ones.
- Chapter 1 completes with the bot, BEFORE and AFTER, with the same encounter states, death, checkpoint
  reload and stealth retry (section 12).
- Performance was measured with the Category 1.1 method (section 13). Full Chapter 1 playthrough, low preset,
  1280×720: 16.5 → 16.3 FPS average, p95 94.6 → 99.1 ms, peak memory 1 693 → 2 181 MB. A close-up character
  costs about 19 ms more per frame at low and 34 ms more at medium; PCF shadow filtering adds 47–135 ms to
  every frame at medium/high on this software renderer. The host was 1.9× slower today than on 2 December
  (the Category 1.1 commit, re-measured today, also drops from 31.6 to 16.8 FPS), so only same-day
  pairs are compared. **No GPU was available; 60 FPS at 1080p is not claimed.**

The characters are clearly less plastic than in Category 1.1, but they are **not** at the level of the
reference games. Section 14 lists what is still wrong and why.

**Directive 04 (section 15).** Four targeted fixes, each with its remaining limitations:
- doors no longer swing through or trap the player (8 new regression tests);
- Okafor's pink inner eyelid in side gaze;
- the jaw/neck weight step;
- teeth colour and roughness.

Combined verification video: `media/footage/d04_verification_combined.mp4`.

---

## 1. Preservation (done first)
| Item | Result |
|---|---|
| Git backup | branch **`backup/ah-category1-1-approved`** (= commit `293097f`, the approved Category 1.1 state) |
| Checksums | `docs/reports/d03_baseline_checksums.json`: SHA-256 of 41 files (characters, face data, 28 viseme tracks, dialogue, game code). Today: **28 identical** (all viseme tracks, dialogue and level data). **13 changed on purpose:** the two characters' `.glb`, `.blend`, face data and rig report, plus `infected.py`, `face.py` and `showcase.py` (sections 6–8). |
| Category 1.1 assets for BEFORE | `backups/d02_characters/` (local copy of the approved `.glb` and face data). `AH_LOOK=d02` switches every new shading term, ambient and shadow filter back to the Category 1.1 values and turns off the new face motion and head tracking. BEFORE and AFTER therefore run through the same game build. |
| Face rig data | Same 35 face joints and the same 59 pose-unit names. The units were re-extracted from the refitted head (the head moved 2.2–2.5 mm on average, section 2). All face and lip-sync tests pass unchanged. |
| Tests | The 34 original tests (`test_logic.py`, `test_integration.py`, `test_characters.py`) are **unmodified** (`git diff 293097f -- tests` touches only the new `test_head_tracking.py`) |
| Story / gameplay | No change to the screenplay, dialogue text, objectives, level, AI states, timings or damage. The head tracker never moves the actor root (asserted by a test). |

## 2. Higher-quality character source: 3D AI Studio investigation
The user asked for higher-quality character generation through 3D AI Studio and compatible pipelines.

| Option | Finding | Used? |
|---|---|---|
| 3D AI Studio **image-to-3D (Hunyuan 3.6)** from a new **Nano Banana 2.1** head-and-shoulders portrait of each character (made from the original concept image) | Gives 8K PBR textures and ~1.2–1.3 M vertices for the head alone. In Category 1.1 the face covered a few hundred pixels of a 2K full-body texture. The mesh is still one fused surface: no eye openings, no mouth interior, hair fused to the scalp. So it can be a **texture and shape source**, but it cannot be a rigged character. | **Yes**, as the identity, texture and normal source for the heads |
| Using the AI head mesh directly | It would lose the eyelids, mouth, teeth, rig, 59 face units and lip-sync, so it was rejected. Those are the systems the user asked to keep. | No |
| MetaHuman | The authoring and export tools need Unreal Engine and an Epic account on a GPU workstation. None of these are available in this container (no GPU, no Unreal Editor). The user's references are for visual quality only. | No |
| Paid character creators (Character Creator, Daz, marketplace heads) | Would need a purchase. The directive forbids purchases without authorization. | No |
| CC0 MakeHuman (already the base) | Anatomy, topology, rig and weights, unchanged | Yes (unchanged) |

Pipeline (`tools/blender/human/headscan.py`):
1. Front orthographic renders of the fitted head and of the scan.
2. 478 MediaPipe face landmarks on both renders, unprojected to 3D by ray casts. The eye-opening and
   inner-lip points are excluded.
3. A similarity transform plus a compact RBF warp aligns the scan to the head.
4. Constrained **refit of the MakeHuman head** to the scan: 292–300 landmark pairs, mean landmark offset
   3.1 mm (Daniel) and 3.5 mm (Okafor), mean head-vertex move 2.2–2.5 mm, 0 flipped faces.
5. Cycles selected-to-active bakes at 4096 (tight + wide cage): diffuse colour, tangent-space normal,
   roughness. Coverage is 98.2 %; misses are inpainted.

Evidence: `media/screenshots/d03_build/*_refit_{old,new,scan}_{front,side}.png`,
`*_lm_*.png` (landmarks) and `*_{scan,refit,detail}_report.json`. The raw scans (35–92 MB each) are
cached locally in `content/_cache/3dai/d03/` and git-ignored, like every raw download.

## 3. Skin
`tools/blender/human/detail.py` (head 4096, body 2048):

| Requirement | Result |
|---|---|
| Normal map | Head: the scan's baked normals on the face only (landmark-distance weight, gain 0.75), plus procedural pores (UDN blend). On the nasal sidewalls the scan normals are blurred harder (7 px), weighted down and tilt-clamped, and pores are reduced there: the raw scan detail produced a streaky pale smear down the side of the nose under the key light. Body: knuckle creases, nail plates and fine pores on skin; weave, folds and hems on cloth. |
| Roughness map | Head ORM green channel: base 0.63, T-zone −0.10 (less on the nasal sidewalls), lips −0.16, stubble +0.08. Body skin 0.62, cloth 0.85, nails 0.3. |
| Pores | Two-scale procedural pores, stronger on the nose (0.45) and cheeks (0.5), weaker elsewhere |
| Wrinkles | Forehead lines, crow's feet and perioral lines, scaled by `skin_age` per character |
| Colour variation | Comes from the 8K scan albedo (redness around the nose and eyes, undertone, stubble shadow on Daniel). The nose tone is pulled toward the face mean on Okafor (`nose_desat`). Body skin is re-toned to the new face across the neck seam. |
| Scars | Daniel's healing surgical scar near the left temple (part of his character design) is in the 8K head scan and is **kept**. It survives the forehead clean-up and is visible in the final 4K albedo and the close-ups. Okafor's marks (blood, tear stains, veins) are only what her scan textures contain. **No procedural scars or scar normals were added.** |
| SSS approximation | `u_sss`: per-channel wrapped N·L (wrap 0.30 / 0.15 / 0.09 for R / G / B, so red scatters furthest past the terminator) plus a normal blended toward the smooth vertex normal for diffuse only, so pores read in the specular. It is masked per texel by the ORM red channel (skin 1, scalp 0.3, cloth 0). The wrap was first 0.55 / 0.26 / 0.16; in the showcase stills that left a saturated red band along Okafor's shadow edge, so it was reduced. This is an approximation, not a diffusion profile. |
| Fingernails | Nail plates on the dorsal distal phalanges: albedo tint, raised normal, roughness 0.3 (1 743 / 1 796 texels) |
| Identity | Daniel stays exhausted and vulnerable (stubble, dark circles, temple scar, pale). Okafor stays a real, sick human: grey-pale skin, red-rimmed bloodshot eyes, blood on the scrubs. Neither is a monster before the turn. |

## 4. Hair, eyebrows, eyelashes
`tools/blender/human/d03.py`, `strands.py`:

| Requirement | Result |
|---|---|
| Cards with alpha | 2048² strand atlas (24 tone groups, per-strand jitter). Cards are grown from scalp roots along the scan's hair volume (ray casts), in layers. **Daniel:** dense 475, mid 340, wisp 226, fly 91 (19 586 tris). **Okafor:** dense 546, mid 394, wisp 265 (16 522 tris, a dense bob without flyaways). |
| Layered strands | Dense under-layer, mid layer and wisps. Roots rise gradually from the scalp (no floating plates). Wisps stop at the hairline in front of the face. |
| Scalp transition | A scalp cap under the cards uses the head and body skin textures per face (it copies the body UVs and materials), so partings and the nape show skin and scalp tone, not a flat colour. Root AO (vertex colour) darkens the cards near the scalp and also dims their highlights. |
| Shading | Kajiya-Kay with two shifted lobes (white primary, tinted secondary), per-strand jitter, plus a 35 % GGX share. Two passes: an opaque core (alpha ≥ 0.38, depth write) and a soft edge pass (alpha 0.05–0.38, blended, no depth write), so silhouettes are soft rather than hard cut-out blades. |
| LOD | `hair_cards_lod`, about 30 % of the cards (3 510 / 3 784 tris), swapped in beyond 6 m (`set_hair_lod`) |
| Eyebrows | Individual cards following the scan brow landmarks: Daniel 260, Okafor 180. Their strand highlight is much weaker than the scalp hair's (`CARD_SPEC`), because at grazing close-up angles the full highlight turned them into grey sticks. |
| Eyelashes | Four ribbons per character (upper and lower per eye) on the lid-margin vertices, skinned to the lid bones, so they blink with the lids. The Category 1.1 lashes had been removed as black bars; these are tapered alpha strands (drawn segment by segment, thick at the root, thin at the tip). Roots sit 1.0 mm out and 0.4 mm forward of the lid margin and the upper rows curl up steeply, so they no longer hang in front of the iris. Matte (specular 0.12). Lower lashes are 45 % of the upper length. |

## 5. Eyes
| Requirement | Result |
|---|---|
| Iris detail | 1024² albedo + normal: warm collarette, six scales of radial fibres, 26 crypts, contraction furrows, limbal ring |
| Corneal reflection | Cornea bulge from Category 1.1, roughness 0.05, specular 0.9. The key light shows as a catch-light. |
| Moisture / tear line | A tear-line strip along the lower lid margin (glossy, no specular occlusion). Wet eyes at roughness 0.05. |
| Sclera variation | Warm canthi, limbal flush, 40 fine and coarse veins (Okafor: more, bloodshot), micro-bumps, warm (not grey) edge darkening. Sclera tints are darker than in Category 1.1 (Daniel 0.77/0.72/0.67, Okafor 0.74/0.66/0.62), so the eyes no longer glow white. |
| Eye roughness | Per-texel ORM map: cornea and iris 0.035, sclera up to 0.16 (plus vein variation), so the sclera is no longer as glossy as glass |
| Eye occlusion | Upper-lid shadow baked over the top of the sclera (−38 %) and iris (−30 %). The lid linings (the pink inner lid skin) keep at least 72 % of their light in the vertex AO, so they do not turn into black wedges. |

## 6. Mouth
| Requirement | Result |
|---|---|
| Unlit mouth (bug fixed) | Found in the final AFTER stills: whenever a mouth opened, the inside read as a flat grey-blue plate (also in Category 1.1). Diagnosis in the game renderer: the plate was the **teeth** (tinting each part identified it). Switching the key, rim or fill off one at a time did not change it at all, so the parts received no direct light. **Root cause:** the teeth, gums, tongue and tear line had no UVs, so the glTF exporter wrote no tangents. simplepbr normalises the tangent attribute in its vertex shader, and normalize(0) is NaN, which poisons the shading normal; only a flat ambient term survived. **Fix:** every mesh without UVs gets a box projection before export (`d03.ensure_box_uvs`), so every part now carries tangents. A new test checks every part of both characters. A second, smaller bug was also fixed: the arch mapping mirrored the crown boxes on one side, so 6 of the 16 crowns per row were inside out (`parts.teeth_row` now recalculates normals outward). |
| Tooth anatomy | 16 + 16 individual crowns on a dental arch (Category 1.1), SSS 0.25. Enamel albedo lowered from near-white (0.92) to ivory (Daniel 0.74 / 0.69 / 0.58, Okafor 0.64 / 0.58 / 0.46), with a slightly cool incisal third, a warmer cervical third toward the gums and ±5 % brightness per crown (vertex colour). |
| Gums, tongue | SSS 0.6 (pink, translucent look) |
| Mouth lighting | Depth-based cavity AO (`mouth_ao`, now a steeper falloff over 40 mm, floor 0.14) in vertex colours, which also occludes **specular** (`u_spec_occl`). The sky / ground ambient on the teeth, gums and tongue is scaled to 45 % (`MOUTH_AMBIENT`), standing in for the cavity's occlusion of the ambient light. |

## 7. Runtime head / neck tracking
`game/characters/head.py`:
- **Joints.** Two new joints without skin weights or animation keys: `neck_look` (between spine_03 and
  neck_01) and `head_look` (between neck_01 and head). They carry an offset *added to* whatever the body
  clip does, so walking, kneeling and attacks are unchanged.
- **Frame.** The target is measured in the **torso frame**: spine_03's current pose, with rest rotations
  taken from the joint defaults.
- **Limits.** The clip's own head direction is measured every frame and only the difference is added,
  within anatomical limits: **yaw ±70°, pitch −35° (down) to +25° (up)**, split 40 % neck and 60 % head.
- **Smoothing.** A critically damped spring settles in about 0.6 s. The eyes (FaceRig, ~0.05 s) get
  there first, so the eyes lead.
- **Speech.** Speaking adds a small nod/tilt pattern.
- **In the game.** Okafor's eyes and head follow the player during awakening, chase, attack and lucid
  moments, and scan toward the last-seen point while searching. Her **body is not rotated by the
  tracker**: the actor root, pelvis and spine are untouched (tested), so navigation, perception, attack
  timing and balance are unchanged.

Tests (`tests/test_head_tracking.py`):
- yaw tracking at −45°, 30° and 55° (±5°)
- limits (yaw stops at 60–72°, pitch ≤ 27° and ≥ −37°)
- no snapping (< 6° per frame)
- root, pelvis and spine unchanged
- tracking on top of the kneeling clip (in the torso frame)
- eyes lead the head (after 0.15 s the eyes are > 1.5 × the head's fraction)
- speech head motion amplitude 0.5–8°

## 8. Emotional performance
`game/characters/face.py`, `_secondary()`. All terms are small and irregular, never cartoon-sized:

| Requirement | Implementation | Test |
|---|---|---|
| Lip tremble | Incommensurate 6–11 Hz sines on the lower lip, mouth corners and chin. Scales with fear, crying and sadness; reduced while talking. | crying: ≥ 3 × the frame-to-frame motion of neutral, but each step < 0.12 |
| Brow asymmetry | Per-character ±8–16 % left/right gain on the brow and mouth-corner units | ratio 1.05–1.5 |
| Jaw tension | Platysma, lip press and upper-lip retraction under tension, anger or fear when not talking | — |
| Irregular blinks | 18 % partial blinks (55–80 % closed), duration ×0.85–1.2, slower when tired or sad, 15 % double blinks, faster when afraid | intervals σ > 0.4 s, some < 85 % deep |
| Emotional breathing | Breathing rate ×(1 + 1.4·arousal), deeper jaw motion when afraid or in pain, sob hitches every 1.8–4 s while crying | — |
| Hesitation gaze | While speaking (22 %) or sad (18 %), the gaze breaks down and to the side for 0.45–1.1 s, then returns | — |
| Speech head motion | `HeadTracker.speaking_for()` | amplitude test |

## 9. Clothing
- The body albedo gains weave shading and fold occlusion, with grime in the folds.
- The normal map has a fabric weave, low-frequency folds and hem seams.
- Roughness is 0.85 on cloth.
- Okafor's blood stains on the scrubs are kept from the scan albedo.

The clothing is still part of the body surface (no separate garment mesh, no cloth simulation).

## 10. Lighting
- **Physically plausible terms.** Wrapped skin diffuse, GGX specular (unchanged) and Kajiya-Kay hair.
  The new specular occlusion stops highlights inside the mouth and nostrils.
- **Hemispheric ambient.** Ground 0.75, sky 1.1 replaces the flat ambient term.
- **Soft shadows.** PCF over 8 rotated Poisson taps plus the centre: radius 0 (low), 1.0 (medium) and
  1.5 texels (high).
- **Colour management.** Unchanged: linear-space lighting, sRGB textures, a linear-space grade, fitted
  ACES tone map and a 2.2 output curve.
- **AO.** Ray-cast per-vertex AO on the body, mouth AO and hair root AO. There is no screen-space AO;
  on llvmpipe it would cost more than the whole character.
- **Scalable presets.** `pcf`, `hemi` and `char_detail` in `game/settings.py`. `char_detail` 0 is
  albedo only; 1 adds the normal and roughness maps, SSS and the soft hair pass.
- **Not hidden by darkness.** Shots 1–9 of the showcase use a neutral key/rim/fill rig, so the faces are
  fully readable. Shot 10 uses the game's own horror lighting (level lights + flashlight).

## 11. Showcase and BEFORE / AFTER
**In-game showcase, 90 s:** `python3 -m game.main --showcase --capture out.mp4 --res 1920x1080 --quality high`.
It is the running game: the Quarantine Chamber, the game's renderer, FaceRig and HeadTracker. It is not
a Blender render. BEFORE and AFTER use **identical cameras, lights and timing**. Only the character assets
and `AH_LOOK` differ.

| Time | Shot |
|---|---|
| 0–7 s | 1 Daniel, face, neutral light |
| 7–17 s | 2 Daniel speaking ("Who are you?", "Breathe…"), irregular breathing |
| 17–23 s | 3 Daniel's eyes, extreme close-up |
| 23–30 s | 4 Daniel's hands |
| 30–37 s | 5 Okafor before aggression |
| 37–50 s | 6 crying and pleading (3 angles) |
| 50–58 s | 7 tracking: the camera orbits, her eyes and head follow, her body stays |
| 58–66 s | 8 transition into infected aggression |
| 66–76 s | 9 locomotion (Okafor, Daniel walk and run) |
| 76–90 s | 10 the game's horror lighting (level lights + flashlight) |

Deliverables (all in-game captures, nothing rendered in Blender):

| File | Content |
|---|---|
| `media/footage/d03_before_showcase_90s.mp4` | BEFORE: Category 1.1 assets + `AH_LOOK=d02`, 1920×1080, 30 fps, 90 s |
| `media/footage/d03_after_showcase_90s.mp4` | AFTER: final Category 1.2 assets, same shots, 1920×1080, 30 fps, 90 s |
| `media/footage/d03_before_after_side_by_side_90s.mp4` | Both recordings side by side (2 × 960×540), frame-locked |
| `media/screenshots/d03_before/`, `media/screenshots/d03_after/` | 13 full-resolution (1920×1080) stills each, from the same frames of the two recordings (4.0, 11.6, 20.0, 27.0, 33.5, 39.5, 44.6, 54.0, 63.5, 68.0, 71.5, 79.5, 88.0 s) |
| `media/screenshots/d03_before_after_{faces,okafor,closeup_eyes,body_light}.jpg` | BEFORE / AFTER sheets built from those stills (identical cameras and lights); `closeup_eyes` is a crop of the 4.0, 33.5 and 44.6 s face shots |
| `media/screenshots/d03_mouth_fix.jpg` | The unlit-mouth bug (section 6): the same frame before and after the fix |
| `profiling/d03_showcase_{before,after}_*.json` | Frame-time profile of each showcase recording (offline capture, not a frame-rate measurement) |
| `media/footage/d03_ch1_full_playthrough.mp4` | Gameplay, not the showcase: the whole of Chapter 1 with the final characters, played by the test bot, recorded live (x11grab + game audio), 1280×720, 20 fps, 7 min 4 s. Includes the Okafor encounter, the death, the checkpoint reload and the stealth retry. Profile: `profiling/footage_d03_full_20261203_145817.json` (encoder running alongside, so not a performance measurement) |

The showcase is captured offline (every frame is rendered, then encoded), so the videos play at 30 fps even
though this machine renders the high preset at about 1.5 frames per second (section 13).

## 12. Regression
| Check | Result |
|---|---|
| `xvfb-run -a python3 -m pytest -v tests` | **63 passed** on the final code (log: `docs/reports/d03_test_run.txt`). The first full run of the final suite had 62 passed and 1 failed (the earlier bot door test, which started the bot inside a wall; see "Test bot" below); that test was replaced and the whole suite re-run. The **34 original tests are unchanged**: `git diff 293097f HEAD -- tests` only adds files. New: 28 in `tests/test_head_tracking.py` (head/neck tracker limits and rest pose, emotional secondary motion, material wiring, hair LOD, lighting presets, and `test_every_part_has_tangents` for both characters) and 1 in `tests/test_bot.py`. |
| Chapter 1 start → end, BEFORE (Category 1.1 assets, `AH_LOOK=d02`) | Bot, full route, low preset, 1280×720: **CHAPTER COMPLETE** in 395 s wall time. Okafor went through every encounter state: dormant → awakening → chase → lucid → search → investigate → chase → attack (×5) → player death → checkpoint reload → awakening → chase → search → return → dormant (stealth retry). 25 lines spoken. |
| Chapter 1 start → end, AFTER (final Category 1.2 assets) | Same bot, same settings: **CHAPTER COMPLETE** in 387 s. The same state sequence (4 attacks before the death; the attack count depends on timing), the same death → checkpoint reload → stealth retry, the same 25 lines, objective "Get to the surface.", every story flag set. |
| Story, dialogue, objectives, level, AI, balance | Unchanged. Since Category 1.1 (`293097f`), `game/` changes are limited to the character, render and showcase code, `settings.py` (new preset keys) and the test bot (next row). `game/ai/infected.py` only gains presentation calls (materials, head tracker, hair LOD, the head target); its state machine, perception, navigation and attack code are unchanged. |
| Test bot (fixed) | In two earlier Category 1.2 runs (the first gameplay recording and an AFTER performance run) the bot got stuck at the security-office door (D6) and the chapter did not finish ("POWER NOT RESTORED"). Cause, from the log: the door had swung open into the office; the bot climbed the cot and ended up in the corner pocket between the office wall and the open panel, on the cot's north end. The bot's route grid does not know door panels, so its next waypoint (through the doorway) lay straight through the panel, and it kept backing off, nudging and walking back into the corner (128 back-offs). This was a bot problem, not a game problem: a player closes the door. Fix in `game/bot/autoplay.py` (`_swing_leaf_away`): after two stalls next to an open door whose panel is on the bot's side, the bot closes the door and opens it again from where it stands, so it swings away. **Evidence:** in the final runs the recovery fired at that door in the BEFORE playthrough (215.6 s) and in the gameplay recording (230.1 s), and all three final runs completed the chapter. `tests/test_bot.py` is a deterministic check of the recovery: from that pocket (5 cm clear of the wall and the panel), the bot must recognise the panel, swing it away and walk through (3 of 3 runs passed). The real trap depends on timing (2 of about 6 full playthroughs); from a fixed start, the bot without the fix usually escapes by nudging, so the test checks the recovery, not how often the trap happens. **Correction:** an earlier version of this test started the bot inside the wall and the panel (17 cm overlap), a state no player can reach. It failed once in the first full test run of the final code and was replaced; the "without the fix: 2 of 2 failures" result it gave was an artifact of that invalid start and has been withdrawn. The recovery code was moved into its own method after the final playthroughs, with no change in behaviour. |
| Tangent check | The unlit-mouth bug (section 6) is now guarded by `test_every_part_has_tangents`: every geom of both characters must carry a tangent column. |

## 13. Performance (software rendering only: Mesa llvmpipe, 4 vCPU, no GPU)
Every number below was measured on this machine, with the Category 1.1 method (section 9 of that report):
the same bot playthrough command and the same character benchmark. BEFORE and AFTER always run back to back
on the same code, and differ only in the character assets and `AH_LOOK` (BEFORE: `AH_LOOK=d02
AH_CHARACTERS_DIR=backups/d02_characters`). These are CPU software-rendering numbers and say nothing
definite about GPU performance.

**A. Full Chapter 1 playthrough** (bot, low preset, 1280×720, unrecorded, back to back):

`python3 -m game.main --skip-menu --bot --quit-on-complete --quality low --res 1280x720 --no-audio --max-seconds 900`

| Build | Frames | Avg FPS | p50 ms | p95 ms | p99 ms | 1 % low FPS | Peak RSS MB |
|---|---|---|---|---|---|---|---|
| BEFORE: Category 1.1 characters | 6 270 | **16.5** | 56.53 | 94.63 | 110.77 | 9.0 | 1 693 |
| **AFTER: Category 1.2 characters** | 6 044 | **16.3** | 55.79 | 99.10 | 118.09 | 8.5 | 2 181 |

Profiles: `profiling/ab_d03_before_20261203_144444.json`, `profiling/ab_d03_after_20261203_145111.json`.

- Average: −0.2 FPS (+0.65 ms). Median: −0.7 ms (noise). p95: +4.5 ms and p99: +7.3 ms; these are the
  frames with Okafor in view.
- Memory: **+488 MB** peak RSS, from the 4096² albedo/normal and 2048² ORM maps of both characters
  (uncompressed; see limitation 9).
- Run-to-run noise: an earlier pair of runs with the pre-fix assets measured 17.6 (BEFORE) and 17.9 (AFTER)
  FPS. Differences under about 1 FPS are not meaningful here.
- Most of the playthrough is first person in rooms without Okafor, which is why the average barely
  moves. The character cost shows in B.

**Control: why every number here is about half of Category 1.1's.** On 2 December the Category 1.1
build measured 31.6 FPS in this playthrough and 29.2 ms room-only in the bench. Today BEFORE measures
16.5 FPS and 59.9 ms. To separate machine speed from code, the **Category 1.1 commit itself (`293097f`)**
was run today with the same commands, in a separate worktree:

| Run (low preset, 1280×720) | Playthrough avg FPS | p50 ms | p95 ms | p99 ms | 1 % low | Peak RSS MB | Bench room only ms | Bench character + face ms |
|---|---|---|---|---|---|---|---|---|
| Category 1.1 commit, 2 December | 31.6 | 29.27 | 51.64 | 62.88 | 15.9 | 1 402 | 29.22 | 42.07 |
| Category 1.1 commit, **today** | 16.8 | 54.71 | 94.48 | 114.78 | 8.7 | 1 461 | 57.01 | 72.26 |
| Category 1.2 code, BEFORE look, today | 16.5 | 56.53 | 94.63 | 110.77 | 9.0 | 1 693 | 59.85 | 76.78 |
| Category 1.2 code, AFTER, today | 16.3 | 55.79 | 99.10 | 118.09 | 8.5 | 2 181 | 58.02 | 94.74 |

Profiles: `profiling/ab_d02_control_today_20261203_152150.json`, `profiling/d03_control_d02_code_bench.txt`.

- The same Category 1.1 code is **1.9× slower today** than on 2 December. The cause is outside the code: a
  more loaded or different host (the container has 4 vCPUs both days; the CPU model was not recorded on
  2 December). Comparisons are only valid within one session, which is why every BEFORE/AFTER pair above
  was run back to back.
- On today's machine, the Category 1.2 code with the BEFORE look is within noise of the Category 1.1 code
  (16.5 vs 16.8 FPS, 59.9 vs 57.0 ms room-only). The new code paths cost nothing when the old look is
  used. BEFORE uses 232 MB more memory than the Category 1.1 commit; the cause
  was not measured.
- The control run also shows the bot trap from section 12 with the **old** bot: it was caught in the same
  corner pocket for 43 s (13 back-offs) before it got out by chance, and then completed the chapter.

**B. Character close-up cost** (`tools/bench/character_bench.py`, unchanged camera: Okafor fills much of the
screen at 2 m, playing `walk`, power and flashlight on; 150 frames per condition, BEFORE and AFTER
interleaved per configuration). Average frame time in ms:

| Preset / resolution | BEFORE: character + face | AFTER: character + face + head tracker | AFTER, static face | Room only BEFORE / AFTER | Character cost BEFORE → AFTER (with face − room only) |
|---|---|---|---|---|---|
| low 1280×720 | 76.8 | 94.7 | 99.1 | 59.9 / 58.0 | 16.9 → 36.7 (+19.8) |
| medium 1280×720 | 183.2 | 264.9 | 256.8 | 144.9 / 192.3 | 38.3 → 72.6 (+34.3) |
| high 1280×720 | 366.6 | 485.8 | 490.1 | 309.9 / 395.0 | 56.8 → 90.7 (+34.0) |
| low 1920×1080 | 135.8 | 153.9 | 154.7 | 112.1 / 111.6 | 23.7 → 42.3 (+18.5) |
| medium 1920×1080 | 338.1 | 470.8 | 463.5 | 284.4 / 382.8 | 53.7 → 88.0 (+34.3) |
| high 1920×1080 | 682.3 | 909.7 | 888.4 | 639.6 / 775.1 | 42.6 → 134.6 (+91.9) |

Raw data: `profiling/d03_character_bench.txt` (one JSON line per run, with p50/p95).

- **The character itself** (close-up, filling much of the screen) costs **+18 to +20 ms at low** and
  **+34 ms at medium and high 720p**. High 1080p is +92 ms. The cost is per pixel: the second, alpha-blended
  hair pass, the 1 100–1 200 hair cards, the brow and lash cards, and the longer skin shader (SSS wrap,
  normal and ORM maps). At low, the room-only frame is unchanged (−1.8 / −0.5 ms).
- **PCF shadow filtering** (9 shadow-map taps instead of 1) is on at medium and high. It applies to every
  shadow-receiving surface, so the **room-only frame** also gets slower: +47 ms (medium 720p) up to
  +135 ms (high 1080p). On a GPU this filter is cheap; on llvmpipe it is the largest single cost of this
  directive. Setting `pcf` to 0 in `game/settings.py` restores single-tap shadows.
- **Face rig + head tracker** (Python, per character per frame): face update **0.69–0.76 ms**, head
  tracker **0.42–0.45 ms**. "Static face" versus "with face" is within the run-to-run noise.

**C. Verdict.**
- **60 FPS at 1080p is not achieved on this machine and is not claimed.** No GPU was available. The
  showcase videos play at 30 fps only because they are captured offline (section 11).
- In gameplay at the low preset the change is within noise on average, with +4.5 ms p95 and +488 MB
  memory. Close-ups cost about +19 ms (low) to +34 ms (medium) per frame on this CPU rasteriser, plus the
  PCF cost on every frame at medium/high.
- A GPU measurement is still required: `tools/bench/perf_report.py` and `tools/bench/character_bench.py`
  run unchanged on GPU hardware.

## 14. Limitations (honest)
1. **Not at the reference level.** The characters are not comparable to RE2 Remake, RE Village, TLOU2
   or MetaHuman, and that is not claimed. The main gaps:
   - **No GPU**, so no MSAA or TAA. Alpha-tested hair shimmers and has stair-stepped edges in motion;
     the soft edge pass reduces this but does not replace temporal anti-aliasing.
   - No screen-space SSS, no SSAO/GTAO, and shadow maps of at most 1024² (high preset).
   - Head geometry is MakeHuman's (~13k vertices for the body); reference hero heads are much denser.
   - The face rig is bones only, with no corrective blend shapes and no dynamic wrinkle maps. The
     forehead and crow's-feet lines are static.
2. **Okafor's nose** reads long and bulbous in some angles. That shape comes from the AI scan, which the
   refit follows; only its tone was evened out.
3. **Okafor's hair** is denser and no longer has a bare back of the head or forehead strands, but in
   close-up it still looks somewhat clumpy and painterly. The cards follow the scan's hair volume, which
   is itself coarse, and the strand atlas is procedural.
4. **Rim light on Daniel's hair** produces some whitish streaks (the Kajiya-Kay primary lobe under back
   light).
5. **Hair sorting.** The soft pass is sorted per object, not per card, so a few overlapping strand edges
   can draw in the wrong order.
6. **SSS is an approximation**: wrapped diffuse plus normal softening. There is no light transmission
   through ears or nostrils against a back light.
7. **Scars**: none were added procedurally. Daniel's temple scar comes from the scan.
8. **Clothing** is still part of the body surface. There is no garment mesh or cloth simulation.
9. **Memory and size.** Each character carries two 4096² maps plus 2048² maps, uncompressed: about
   300 MB of texture memory per character at RGBA8 with mipmaps (an estimate from the texture sizes, not
   a measurement). A GPU build should use block compression (BC7/BC5). The `.glb` files went from
   2.4–2.7 MB to 12.4–12.9 MB. Triangles went from 39 196 to 56 564 (Okafor) and 60 304 (Daniel), mostly
   hair cards.
10. **Performance**: no GPU was available, so **60 FPS at 1080p is not claimed** (section 13).
11. **Daniel's face** is not seen during gameplay (first person). It is shown in the showcase.
12. **Lip sync** is unchanged from Category 1.1 (espeak phonemes on the voiced spans, no forced aligner).
13. **Eye corners and lids.** A thin dark gap or crescent can show between the lid and the eyeball at the
    outer corner, and when Okafor's eyes look far sideways the pink inner lid lining shows as a large
    flap above her left eye (clearest at 44.6 s; also at 33.5 s). This is MakeHuman lid geometry driven by
    eye-follow bones; there is no corrective shape that keeps the lid on the eyeball.
    *Directive 04:* the pink lining is fixed (section 15.2). The lid now reads as skin, and the eye turns
    about its centre. The lid still drapes over the top of the iris in extreme side gaze. During a blink in
    side gaze, the outer corner of the eyeball stays outside the closed lid; the D03 footage shows the same.
14. **Extreme eye close-up (shot 3).** At that magnification the upper lashes of the downcast eye read as
    a dense dark fringe, and the lid lining can show as a flap. At normal close-up distance both read
    correctly.
15. **Nose.** A mild specular sheen remains on the nasal sidewall (it is also there in Category 1.1).
16. **Okafor's hairline.** A stray strand crosses her forehead in some angles.
17. **Teeth** are box crowns with one smoothing subdivision. In wide-open mouth shots (aggression, 63.5 s)
    they are lit and read as teeth now, instead of the grey plate of Category 1.1, but they still look too
    pale, even and large, like a denture: no translucent incisal edges, no individual wear, and the
    crowns are too regular.
    *Directive 04:* the colour, translucency and roughness now vary (section 15.4). The box crown shape and
    the pink gum between the crowns remain.
18. **Repository size.** The two character `.blend` files are about 70 MB each, under GitHub's 100 MB limit
    but above its 50 MB warning. Git LFS was not set up, because that changes the repository setup and
    was not authorized.
19. **Neck under strong head turns.** When the head tracker and the performance clip turn and tilt
    Okafor's head together (44.6 s), the skin between jaw and neck stretches into a hard line. Linear
    skinning with no corrective shapes.
    *Directive 04:* the weight step under the jaw is diffused over the neck (section 15.3). The steepest
    weight changes are 30–40 % lower, but the visible change in the showcase is small.
20. **Found, not fixed (Category 1 player controller).** While investigating the bot test I found that the
    player's depenetration step (`CharacterController._depenetrate` in `game/player/controller.py`) never sees any contact: it runs a filtered
    contact test, and the player ghost's collide mask (player bit) shares no bit with the walls or the door
    panels (world and door bits). Measured: 0 filtered contacts even with the capsule 17 cm inside an open
    door panel. Normal movement is unaffected (the sweeps use the right mask), but if a door panel ever swings
    into the player (Okafor can push doors), nothing pushes the player out. The fix is small (the contact test has to
    include walls and door panels), but it changes gameplay physics, which this directive does not cover, so it is
    reported here and left for an approved change.
    *Directive 04:* fixed and covered by regression tests (section 15.1, commit `0840c65`).

## 15. Directive 04: final targeted fixes
Scope: four targeted corrections only. The characters were rebuilt from the existing pipeline with the
same sources (no regeneration, no new scans). Story, dialogue, enemy AI, balance, the environment and NIGHT
SHIFT are unchanged, and no Category 2 work was started. Visual baseline: the existing AFTER footage
`media/footage/d03_after_showcase_90s.mp4`. The D04 footage uses the same showcase shots, cameras and lights.

### 15.1 Door collision (`game/world/doors.py`, `game/player/controller.py`, commit `0840c65`)
**Before:**
- A swinging door ignored the player. A closing door, the scripted D8 slam and a door that Okafor pushes
  open from the other side passed straight through the player's capsule: 30 cm panel overlap, the full
  capsule radius.
- The controller's depenetration never ran. Its filtered contact test used the player ghost's mask, which
  shares no bit with walls or door panels (section 14, item 20). So nothing pushed the player back out.

**Fix:**
- Before each step, a moving door tests its panel against the player's capsule. If the step would hit the
  capsule, the door stops just short of it (the step is bisected) and holds until the player moves.
- The push-out from a door panel is a slide against the walls only, so it can never carry the player
  through a wall.
- The player physics system is otherwise unchanged.

**Tests** (`tests/test_doors.py` → `tests/door_scenarios.py`; one game instance in a separate process):
- 8 checks:
  - normal open/close;
  - closing into the player;
  - D8 slam into the player;
  - AI fast open into the player;
  - push-out of a player embedded in a panel;
  - squeezed between panel and wall without passing through the wall;
  - a locked door;
  - checkpoint restore with doors saved wide open (player in no panel and no wall).
- Panel overlaps are measured from the hinge and the door angle, independently of the collision code.
- Before the fix, 4 of the 8 checks failed.

**In-game recordings** (`tools/showcase/record_door_demo.py`; scripted door commands in the running game; the
panel/capsule overlap is shown on screen, measured the same way):

| Scene | Before the fix (`7fcd065`) | After |
|---|---|---|
| D3 closes on the player standing in its swing | swings through the player, overlap 30.0 cm | holds at 79°, overlap 0.0 cm |
| D8 scripted slam with the player in the doorway | — | holds at 79°, overlap 0.0 cm |
| D6 pushed open fast from the corridor side (Okafor's move) | — | holds at −21°, overlap 0.0 cm |
| D7 locked, player pressed against it | — | stays at 0°, capsule 5.2 cm from the door plane |

**Gameplay note for the owner (not changed):** a player standing in a door's swing on Okafor's side now
holds that door short of open (about −21°). Her AI is unchanged: it waits while the door is not open and
retries the fast open every 0.55 s. So she waits until the player steps away; before the fix, the door
swung through the player. If she should force the door or attack through the gap, that is an AI and balance
change that needs approval.

### 15.2 Okafor's eyelid in sideways gaze
**Problem:** In shot 6 (44.6–45.5 s) the pink inner surface of the left upper lid showed as a flap above the
eye, with a peach band on the eyeball beside the iris. There were four causes, each with a fix:
1. **Lid skin colour.** The scan bake left the eyelid skin pink, and in side gaze the lid fold turns that skin
   toward the camera. Fix (`calm_lid_skin`, Okafor only, `"calm_lids": true`): the main face UV island's
   lid-weighted skin (44 278 px of the 4096² albedo) is repainted with her skin tone. The original coarse
   shading (−15/+5 %) and fine detail are kept, damped where the painted iris would otherwise show through,
   and the edge is feathered.
2. **Eye pivot.** The eye and lid joints sat 0.6–1.5 mm off the seated eyeball centre, so turning the eye slid
   it under the lid. Fix: both characters' eye and lid joints now sit at the eyeball centre. The remaining
   offset is 0 mm (`eye_pivot_moved_mm` in `rig_report.json`).
3. **Lid follow tilted the lids off the eyeball.** The source eye-turn pose units turned the lid bones by
   about half the eye's angle, but about other axes (the lower lid also twisted about 8°). Fix
   (`game/characters/face.py`, `LID_FOLLOW = 0.25`): in the four eye-turn units the lids now turn by a
   quarter of the eye's angle about the same axis. The eye bones, blinks, lid open/close and expressions
   are untouched.
4. **Peach band.** The sclera's warm-brown edge tint turned toward the light at full side gaze. Fix: the edge
   tint is reduced (×0.88/0.85/0.81 instead of ×0.74/0.67/0.60), and the veins fade out before the
   silhouette, where the planar projection stretched them.

**Result:** at 44.6 and 45.5 s the lid reads as skin instead of pink lining. The band beside the iris is
lighter and has no stretched veins, but it still reads warm and cream-coloured in the strongest side gaze.
**Remaining:** the lid geometry still drapes over the top of the iris in extreme side gaze. It is
MakeHuman lid geometry on bones, without corrective shapes.

### 15.3 Jaw and neck
The MakeHuman neck weights meet the jaw and head weights within about 1 cm under the chin. A sharp head turn
therefore folded the skin along one line.

**Fix** (`smooth_neck_weights`):
- The split between spine_03, neck_01 and the head group (head + jaw) is diffused over a few centimetres
  (Laplacian smoothing weighted by edge length).
- It only acts on the vertices with neck weight and one ring around them: 831 vertices for each character
  (same topology).
- The face, the jaw opening, the shoulders and each vertex's other weights are unchanged.
- Skin with a large jaw share (chin, lips) keeps its head-group weight, so it stays with the rigid teeth and
  gums.

The rig is not rebuilt.

Measured on the glb (head-group weight change per metre across neck edges):

| | p95 D03 → D04 | p99 D03 → D04 | max D03 → D04 |
|---|---|---|---|
| Okafor | 20.7 → 16.6 | 31.4 → 22.0 | 68 → 39.4 |
| Daniel | 19.5 → 15.8 | 41.7 → 27.1 | 120 → 73.1 |

**Honest result:** in the showcase frames the visible difference is small. The hardest step is softer, but
linear skinning under a strong turn still compresses the skin under the jaw. Corrective shapes would be the
next step; they were not added (that is a rig change).

### 15.4 Teeth
**Before:** one enamel colour with a cool edge / warm neck tint and ±5 % brightness per crown, and one
roughness value (0.3). It read as a uniform white denture.

**Now** (vertex colour + new 256² tileable enamel albedo and roughness maps):
- translucent grey-blue incisal edges;
- an ivory body;
- darker ochre necks at the gums;
- darker contact areas between crowns;
- per-crown brightness and warmth, with warmer canines and darker back teeth;
- enamel mottling, growth bands and flecks;
- roughness 0.20–0.45 instead of one value.

Measured on the glb (front 40 % of vertices):

| | luminance CV, D03 → D04 | chroma std., D03 → D04 |
|---|---|---|
| Okafor | 0.139 → 0.216 | 0.044 → 0.10 |
| Daniel | 0.150 → 0.232 | 0.045 → 0.10 |

**Remaining:** the crowns are still box crowns with one subdivision. In the wide-open snarl they are more
regular than real teeth, and pink gum shows between them.

### 15.5 A showcase side effect, found and fixed
The first D04 capture showed a dark grey patch beside Okafor's chin at 45.5 s. It was not in the baseline.

**Bisection** (stills from the same frame):
- D04 assets with the D03 skin weights: patch.
- D04 assets with the D03 teeth: patch.
- D03 assets with the D04 code: no patch.
- D04 assets with the D03 eye joints: no patch.

**Cause:** the showcase frames and lights its face shots from the two eye joints. Moving the eye pivots
(15.2, item 2) turned that eye-to-eye axis by up to 1.8°, and the key light with it. At the new light angle,
a hard self-shadow from the key light's shadow map fell on her chin. The patch was a lighting side effect of
the showcase camera rig, not an asset defect.

**Fix** (`game/narrative/showcase.py`, `FACE_ANCHORS`): face shots are anchored on the earlier pivot
positions, fixed in the eye joints' parent space. Cameras and lights are now identical to the baseline
footage with either asset version. Gameplay does not use these anchors.

**Limitation:** the shadow itself shows how sensitive the shadow maps are at grazing light. The same kind of
self-shadow can appear on a face whenever a light reaches it at that angle.

### 15.6 Verification
| Check | Result |
|---|---|
| `xvfb-run -a python3 -m pytest -v tests`, run once after all corrections | **78 passed** in 167 s (log: `docs/reports/d04_test_run.txt`). The **63 existing tests are unchanged**: `git diff 7fcd065 -- tests` only adds tests. New: 8 door checks (`tests/test_doors.py`) and 7 character checks in `tests/test_characters.py` (eye and lid pivots at the eyeball centre ×2, lids follow gaze about the eye axis, enamel colour and roughness variation ×2, neck weight gradient at least 20 % below D03 ×2). |
| Chapter 1 start → end | Three bot runs today, same host, same command (low preset, 1280×720), all **CHAPTER COMPLETE**. Filtered logs: `docs/reports/d04_ch1_bot_runs.txt`. **D04 run 1:** the bot escaped on its first attempt (through the exit at full health, no death), complete at 276 s. **D04 run 2:** Okafor caught the bot on its first attempt → death → checkpoint reload → stealth retry, complete at 332 s. **Control** (commit `7fcd065`, before Directive 04, same host): the same as run 2, complete at 348 s. Okafor's state sequence was **identical** in D04 run 2 and the control (21 transitions, 5 attacks). Objective "Get to the surface.", health 100 at the end, 26 and 27 lines spoken (her search barks are random). Run 1 is run-to-run timing variance: the bot flees on its own frame clock, and the same code and assets produced both outcomes. Two runs cannot measure whether the first-attempt escape rate changed. |
| Story, dialogue, enemy AI, balance | Unchanged. Directive 04 changes in `game/`: `world/doors.py` and `player/controller.py` (door collision, 15.1), `characters/face.py` (lid follow), `narrative/showcase.py` (face anchors), and `core/app.py` (door collision wiring, 15.1). `game/ai/` and `game/bot/` are not changed. |
| Combined video | `media/footage/d04_verification_combined.mp4`, 36 s, 1920×1080, 30 fps, 21.6 MB, game renders only. It contains: a title card; the eyelid at 0.5× speed (shot 6, 43.6–47.0 s), the neck (shot 7, 50–58 s) and the teeth (shot 8, 60–66 s), each as existing D03 footage beside the D04 capture of the same frames, full frame on top and the same crop enlarged below; the door BEFORE (`7fcd065`) beside AFTER for the closing door; then a 2×2 grid of the other door scenes after the fix. Only shots 6–8 (42–66 s) were re-rendered; the existing 90 s footage is the baseline, as directed. |
| Stills | `media/screenshots/d04_vs_d03_shot6_44.6_45.5_48.0.jpg` and `d04_vs_d03_shot7_8_55.5_61.0_62.5.jpg`: D03 footage frames (left) and D04 frames (right), with the same camera and light. |
| Performance | Not re-measured for Directive 04 (see 15.7). |

### 15.7 Limitations after Directive 04
- Section 14, items 13, 17, 19 and 20 are updated as described in 15.1–15.4.
- The lid recolour (15.2, item 1) is applied to Okafor only, as the directive names her. Daniel's lid
  albedo is unchanged; the pivot and lid-follow fixes apply to both characters.
- Performance was not re-measured for Directive 04. The changes add no geometry; two 256² teeth maps per
  character and one more lid rotation per eye-turn unit are not expected to change frame time measurably,
  but this was not measured.
- The door-holding behaviour in 15.1 is a balance question for the owner.
