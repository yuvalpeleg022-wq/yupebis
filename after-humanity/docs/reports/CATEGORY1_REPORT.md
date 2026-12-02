# AFTER HUMANITY — Category 1 Completion Report (Development Stage 1)

Date: 2026-12-01 · Build: `0.1.0 — Chapter 1 vertical slice` · Branch: `claude/cool-albattani-rxo88u`

This report states what exists, what was verified and how, and what is incomplete. Every number in it
comes from a measurement stored in `profiling/` or a test log; nothing is estimated unless labelled.

## 1. Deliverables

| # | Deliverable | Where | Status |
|---|---|---|---|
| 1 | Separate project directory | `after-humanity/` (nothing outside it was modified; no NIGHT SHIFT files exist in this environment) | ✅ |
| 2 | Working Blender + game project | Blender 5.1 content pipeline (`tools/blender/`) + Panda3D runtime (`game/`) — **not UPBGE**, see §2 | ✅ (engine deviation) |
| 3 | Executable launch method | `run_game.sh`, `run_game.bat`, `python3 -m game.main` | ✅ |
| 4 | Canonical narrative document | `docs/narrative/CANON.md` | ✅ |
| 5 | First playable medical facility | `content/levels/awakening/` (8 areas) | ✅ |
| 6 | First-person controller | `game/player/` | ✅ |
| 7 | First infected encounter | `game/ai/infected.py`, `game/narrative/director.py` | ✅ |
| 8 | Character + facial animation pipeline | `tools/blender/rig_character.py`, `anim_library.py`, `tools/lipsync/` | ✅ functional, quality limits in §6 |
| 9 | In-game screenshots | `media/screenshots/` | see §5 |
| 10 | Gameplay footage | `media/footage/` | see §5 |
| 11 | Performance measurements | `docs/reports/PERFORMANCE.md`, `profiling/*.json` | see §7 |
| 12 | Implemented / incomplete list | §3, §4 | ✅ |
| 13 | This report | `docs/reports/CATEGORY1_REPORT.md` | ✅ |

## 2. Engine deviation (UPBGE → Panda3D) — blocker reported

UPBGE 0.50 is not installed and could not be installed: its binaries are only distributed through GitHub
release assets / download.blender.org, which this environment's network policy blocks (HTTP 403), and
building from source needs Blender's precompiled library repositories (Git LFS, not served). Independently,
EEVEE (UPBGE's renderer) measured **≈0.4 FPS** on this GPU-less machine. Blender 5.1 is used for all
content creation; the runtime is Panda3D, measured at 84 FPS on the same machine for a comparable test
scene. Details: `docs/tech/TECH_DECISIONS.md`. A UPBGE port remains possible: content is glTF/JSON/OGG
and the rules modules are engine-independent.


## 3. Implemented features

**Player / core (Category 1 checklist)**
- Walking, sprinting, crouching, jumping; mouse look; smooth acceleration/deceleration (13 / 11 m/s²); gravity;
  Bullet capsule collide-and-slide; stair traversal via step-up/step-down (0.36 m) with camera step smoothing;
  crouch headroom check; depenetration from moving doors. (`game/player/controller.py`)
- Camera: configurable head bob, landing dip spring, strafe lean, sprint FOV, trauma shake, idle breathing.
- Stamina (sprint drain, regen delay, exhaustion lockout) and health (i-frames, injured slowdown, diegetic
  low-health desaturation + heartbeat) — unit-tested.
- Interaction: view-cone + line-of-sight targeting, prompts, hold-to-interact with progress bar (interrupted by hits).
- Flashlight: shadow-casting spotlight with hand lag, soft penumbra, battery drain, low-battery flicker, batteries.
- Doors: hinged, kinematic collision, push open away from the user, locks: jammed / maglock (power) / keycard /
  emergency exit (power + card + 2.5 s hold) / surface hatch.
- Item pickup, inventory (6 slots, stacks, key items), Files (documents re-readable), consumables (bandage, batteries).
- Pause menu, settings (mouse sensitivity, invert Y, FOV, head bob, brightness, volumes, subtitles, FPS overlay,
  graphics preset low/medium/high, resolution), title screen, death screen, document reader.
- Checkpoints: JSON save/restore of inventory, health, battery, flags, puzzle state, doors, objective (start,
  power restored).

**World — THE AWAKENING (Sublevel B)**
- 8 areas built in Blender from one data definition: Recovery B-07, Examination, Reception, Maintenance corridor,
  Security office, Generator room, Quarantine chamber, Emergency stairwell (2 flights, landings) + surface hatch.
- CC0 PBR materials (17), 41 optimised CC0 props, 51 procedural props (beds, desk, lockers, CCTV bank, breaker
  panel, generator, gurneys, decon shower, strip curtains, signage, decals: handprints, blood trail, puddles).
- 22 placed lights with power groups (battery/mains) and flicker patterns (pulse, buzz, dying, heartbeat);
  emissive fixture cards; ambient fill; fog.
- Room-based visibility, mesh instancing, relevance-based light selection.

**Narrative / horror**
- Opening cinematic per screenplay (darkness → heartbeat → eyelids → failed sit-up → hands → recorder →
  "Who are you?" → silence → impact → stand-up hand-off with no cut); skippable (hold Space/Esc).
- 28 voiced lines with subtitles; 7 documents; 1 audio log; contextual barks.
- Objectives chain, environmental storytelling, memory anchor (moth drawing), peripheral hallucination,
  steam-burst scare, footsteps above, ambient horror director, tension layer while hunted.
- Power puzzle (breaker panel UI + generator lever, wrong bus trips the panel with sparks).
- Ending: surface hatch → daylight, rain → title card.

**Infected (Okafor)**
- AI-generated character, auto-rigged (53 bones incl. fingers/jaw/eyes), 10 IK-authored clips, crossfades,
  speed-synced locomotion, footsteps.
- Perception: sight (FOV 120°, darkness 3.2 m, lit 11 m, flashlight beam 17 m, crouch ×0.65, LOS ray) and
  hearing (walk 4.5 m, sprint 12 m, crouch 1.4 m, doors 7–14 m, occlusion ×0.55).
- States: dormant (weeping) → awakening (rise, turn, "Please..." / "...Run.") → chase ↔ attack (34 dmg, hit
  frame) / stagger (shove) / lucid flicker → search → return home → dormant; investigates noises; pushes doors open.
- Nav grid A* with line-of-sight smoothing and door gating.

**Tools / pipeline**
- Level builder, prop fetcher/optimiser, character rigger, animation library, pose-sheet QA, audio builder,
  lip-sync generator, facial test renderer, render benchmark, level validator, footage recorder, autoplay bot,
  unit tests (16).

## 4. Incomplete / known limitations (honest list)

| Area | Limitation |
|---|---|
| Engine | Not UPBGE (blocked, §2). |
| Performance | 60 FPS at 1080p is **not achieved on this machine** (software rendering, no GPU) — see §7. Not measured on a real GPU. |
| Characters | Development quality. Generated hands are fused (finger bones exist but fingers bend as a group); no eyeballs, eyelid loops, teeth or tongue; lips do not part convincingly. Needs an artist retopology/facial-template pass. |
| Facial animation | Pipeline works end-to-end; in-game Okafor uses jaw-only speech (game mesh has no morphs for GPU skinning). Eye tracking not possible with current meshes. |
| Runtime IK | Foot planting is authored into clips (IK at authoring time); no runtime foot IK on uneven ground (all floors in this slice are flat; Okafor never climbs stairs). |
| Root motion | Clips are in-place by design; velocity is AI-driven with play-rate sync. |
| Combat | Only shove (no weapons, intentionally per directive). |
| Audio | 3D attenuation via OpenAL; no reverb zones / occlusion filtering. |
| Daniel full-body model | Used for the first-person hands and the facial test only (first-person game). |
| Lighting | No baked GI/lightmaps; real-time lights only. |
| Accessibility | No key rebinding UI (keymap in `game/core/input.py`), no gamepad. |

## 5. Verification (directive §14)

Everything was run in a real game window (Xvfb display, OpenGL via Mesa llvmpipe) on this machine.
Evidence: `profiling/*.json` (per-frame timings, event history, final state), `media/screenshots/`,
`media/footage/`, test output below.

| Check | Result | Evidence |
|---|---|---|
| Game launches | ✅ load ≈ 8 s at low preset | `profiling/session_*.json → context.load_seconds` |
| Player moves naturally | ✅ walk/sprint/crouch/jump; accel/decel; head bob | integration tests; footage |
| Collision works | ✅ stops at walls (radius-correct), props, doors; stairs climbed via ramp colliders | `test_walk_and_collide_with_wall`, `test_stairs_climb_to_landing` |
| Doors function | ✅ open/close, jammed, maglock (power), keycard, push-bar hold, surface hatch | `test_door_opens_and_is_passable`; bot logs |
| Flashlight functions | ✅ toggle, battery, soft cone, shadows (medium/high) | screenshots |
| Items can be collected | ✅ flashlight, bandage, batteries, keycard, recorder | bot logs (`interacted: i_keycard ...`) |
| Inventory functions | ✅ slots/stacks/key items/documents; use from inventory | unit tests; UI |
| Opening sequence plays | ✅ per screenplay, ends on gameplay pose without a cut | `media/screenshots/cinematic_*` |
| Dialogue triggers correctly | ✅ e.g. run 3 spoke: d_pipes, ok_please, ok_please_slow, ok_run, ok_sorry, d_breathe, …, d_sorry | run summary `spoken` |
| Infected detects and pursues | ✅ run 3 state history: dormant→awakening→chase→lucid→search→investigate→chase→attack×5→(death, reset)→dormant→awakening→chase→search→return→dormant | `okafor.events` in run summary |
| First objective completable | ✅ power puzzle solved by the bot (breakers + generator) | bot log "power restored"; `test_power_puzzle` |
| Emergency exit functions | ✅ forced (2.5 s hold), seals behind the player | bot log "through the exit"; event `exit_opened` |
| Chapter can be completed | ✅ stairs → hatch → ending → `chapter_complete` | run 3 events; full recording |
| Death & checkpoint | ✅ killed after 3 hits → death screen → reload "power restored" → retry | run 3 events `player_died`, `death_screen` |
| No critical errors | ✅ no exceptions in the final runs | logs |

### Automated tests
```
$ xvfb-run -a python3 -m pytest -q tests
........................                                                 [100%]
24 passed
```
16 logic tests (stats, inventory, nav grid, perception, checkpoints, lip-sync alignment, content integrity)
+ 8 engine integration tests (level load, wall collision, door, stairs, power puzzle, Okafor wakes,
Okafor chases and hits, checkpoint round-trip). Level validator (`tools/bench/validate_level.py`):
doorway clearance, nav connectivity to every area, reachability of all 19 interactables — **0 problems**.

### Bugs found and fixed during verification (real, not hypothetical)
1. Ajar door swung into the player and trapped them → doors now open away from whoever opens them.
2. Exam-room desk and a wheelchair blocked doorways → moved; validator added to catch this class of bug.
3. Clues on/inside furniture colliders were unreachable (LOS too strict) → last-0.6 m tolerance.
4. Player hung on stair edges (diagonal contact normals) → ramp colliders + edge-grounding rule.
5. Okafor's dormant awareness used an either/or rule → additive cues (light + proximity).
6. Seam cracks in facial deformation → seam welding before skinning.
7. Fingertip tearing in first-person hands → fingers move together.
8. Asset errors in CC0 models (10× scale shelving, gas mask pivot 1 m off) → normalised in the optimiser.

## 6. Screenshots and footage (all captured from the running game unless noted)

| File | What it shows |
|---|---|
| `media/footage/after_humanity_ch1_full_playthrough.mp4` | **Complete Chapter 1, uninterrupted, real time with game audio** (337 s): opening cinematic → B-07 → exam room (flashlight) → reception → maintenance corridor → security office (keycard) → generator room (power puzzle) → quarantine: Okafor wakes, chases, lucid flicker, kills the player → death screen → checkpoint → stealth retry → exit → stairs → surface → fade. Automated bot, low preset, 1280×720 captured at 20 fps (encoded 960×540). |
| `media/footage/after_humanity_ch1_highlights.mp4` | 153 s cut of the same run (cinematic, flashlight, corridor, power, encounter + death, escape + ending) |
| `media/footage/after_humanity_ch1_encounter_and_ending.mp4` | Second independent recording from the "power restored" checkpoint, including the end title card (recorded after the title-card fix) |
| `media/footage/facial_test_daniel_d_xray.mp4` | Facial animation / lip-sync test (Blender EEVEE render, not in-game) |
| `media/screenshots/cinematic_*` | Opening cinematic beats (eyelids, sitting up, hands, recorder LED) |
| `media/screenshots/encounter_*` | Okafor behind the strip curtains ("...Run."), lucid "I'm sorry" at the exit, low-health push-bar, stealth approach |
| `media/screenshots/view_*_medium_720p.png` | Benchmark views (medium preset) |
| `media/screenshots/rig_qa_*`, `okafor_generated_model.png` | Character pipeline QA (Blender renders) |

Recording method: `tools/record_footage.sh` — private Xvfb display, real-time `x11grab`, game audio via
OpenAL Soft's WAV writer, aligned by start timestamps. The footage shows the frame rate the game actually
achieved on this machine (no offline/fixed-timestep rendering).

## 7. Performance (measured on the test machine — CPU software rendering)

See `docs/reports/PERFORMANCE.md` for methodology and the full tables.

| Measure (this machine: 4 vCPU, no GPU, llvmpipe) | Result |
|---|---|
| Real play, low preset, 1280×720 (full recorded run) | **31.2 FPS avg**, p95 50.25 ms, 1 % low 16.2 FPS |
| Fixed heavy views, low / medium / high @ 1280×720 | 26.4 / 15.1 / 9.3 FPS |
| Fixed heavy views, low / medium / high @ 1920×1080 | 16.4 / 9.6 / 5.8 FPS |
| Memory (peak RSS during play) | ≈ 1447 MB |
| Level load | ≈ 8 s |
| **60 FPS @ 1080p target** | **Not achieved on this hardware (software rendering).** Not yet measured on a GPU. |
| 120 FPS / 4K | Not measured (no suitable hardware). |

## 8. Character & facial pipeline status
- **Working end-to-end and used for both characters:** generation (3D AI Studio) → normalise/decimate →
  landmark-fitted 53-bone skeleton → proxy bone-heat skinning with automatic retry → 12 facial shape keys →
  IK-authored clips → glTF (+ GPU-skinning game variant) → in-game Actor with crossfades and speed-synced
  locomotion; lip-sync tracks for all 28 lines; facial test render.
- **Not production-final** (see §4): fused hands, no eyeballs/eyelid loops/inner mouth, development-quality
  deformation at extremes. Generation prompts and import specs for further characters:
  `docs/pipeline/CHARACTER_PIPELINE.md`.

## 9. Recommended next steps (Category 1 → before Category 2)
1. Run `tools/bench/perf_report.py` and a manual play session on a machine with a GPU (and, if wanted,
   attempt the UPBGE port there — UPBGE 0.50 binaries are downloadable outside this sandbox).
2. Artist pass on Okafor/Daniel: hand retopology, facial template (eyes, lids, teeth, tongue), re-run the
   rig tool; then re-approve the facial pipeline with a new test render.
3. Human playtest of the encounter difficulty (shove cost, chase speed 3.45 vs sprint 4.4 m/s, 3 hits).
4. Baked lighting / reflection probes for the facility when targeting real GPUs.

Category 2 has **not** been started, per directive §15.
