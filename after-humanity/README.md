# AFTER HUMANITY

First-person psychological survival horror. Port Calder, 2041. You wake in an abandoned underground
clinic with your name and nothing else.

**This build:** Chapter 1 — *THE AWAKENING* — a playable vertical slice (the automated bot finishes it in ≈ 4.5 minutes; a first-time
player will take longer — not yet measured with human testers): the opening cinematic, eight connected areas of the Calder Institute's Sublevel B, environmental
storytelling, a power-restoration puzzle, and the first infected encounter (Miriam Okafor) with full AI.

> Spoiler warning: `docs/narrative/CANON.md` contains the whole story including the final revelation.

## Run it

Requirements: Python 3.10+ and a GPU with OpenGL 3.3+ (it also runs on software GL, slowly — see
`docs/reports/PERFORMANCE.md`).

```bash
./run_game.sh                      # installs panda3d/simplepbr/panda3d-gltf if missing, opens the title screen
./run_game.sh --skip-menu          # straight into the opening cinematic
./run_game.sh --quality high --res 1920x1080
./run_game.sh --checkpoint         # continue from the last checkpoint
```
Windows: `run_game.bat`. Or directly: `python3 -m game.main`.

| Control | Action |
|---|---|
| W A S D / mouse | move / look |
| Shift | sprint (stamina) |
| Ctrl or C | crouch (quieter, harder to see) |
| Space | jump |
| E / left mouse | interact (hold for some doors) |
| F | flashlight (it lets you see — and lets *them* see you) |
| Right mouse or Q | shove (costs stamina, staggers an attacker) |
| H | use bandage |
| Tab / I | inventory & files |
| J | show objective |
| Esc | pause / settings |
| F3 | FPS overlay · F12 screenshot |

Settings (pause menu): mouse sensitivity, invert Y, FOV, head bob, brightness, volumes, subtitles,
graphics preset (low / medium / high), resolution. Saved to `save/settings.json`.

## Category 1.1 — character upgrade
Both characters were rebuilt with separate eyes, eyelids, mouth interior, teeth, tongue and
five-finger hands, plus a bone-driven face. The face runs in the game with expressions, blinks, gaze and
13-shape viseme lip sync. See `docs/reports/CATEGORY1_1_REPORT.md`.
```bash
python3 -m game.main --showcase                    # 58 s in-engine character showcase (real time)
python3 -m game.main --showcase --capture out.mp4  # same, rendered at a fixed 30 fps and encoded
```

## Project layout
```
game/        runtime (Panda3D): core, player, world, ai, narrative, audio, ui, render, save, debug, bot
content/     levels/, characters/, props/, audio/, dialogue/ (lines + viseme tracks), fonts/, textures/
tools/       blender/ (level + rig + animation builders), assets/, audio/, lipsync/, bench/, record_footage.sh
docs/        narrative/ (canon, Chapter 1 screenplay), pipeline/, tech/, reports/
tests/       unit tests (pytest)
media/       screenshots/, footage/
profiling/   frame-time / memory reports (JSON)
```

## Rebuilding content (optional)
```bash
pip install bpy==5.1.2 pillow numpy            # Blender as a Python module
python3 tools/assets/fetch_polyhaven.py        # CC0 textures + models -> content/_cache
python3 -I tools/assets/optimize_props.py      # -> content/props
python3 -I tools/blender/build_level.py        # -> content/levels/awakening
python3 tools/assets/fetch_makehuman.py        # CC0 MakeHuman asset data -> content/_cache/makehuman
python3 -I tools/blender/human/build_human.py --char okafor --stage all   # rebuild a character (Category 1.1)
python3 -I tools/blender/human/build_human.py --char daniel --stage all
python3 tools/showcase/extract_face_units.py   # face pose units as the game sees them
python3 tools/audio/build_audio.py             # 3D AI Studio audio -> content/audio
python3 tools/lipsync/lipsync.py --all         # viseme tracks (needs espeak-ng)
```

## Testing
```bash
xvfb-run -a python3 -m pytest -q tests                               # 34 tests (logic, engine integration, characters)
xvfb-run -a python3 tools/bench/validate_level.py                    # doorways, nav connectivity, reachability
xvfb-run -a python3 -m game.main --skip-menu --bot --quit-on-complete  # automated full playthrough
tools/record_footage.sh media/footage/run --skip-menu --bot --quit-on-complete
```

## Status
See `docs/reports/CATEGORY1_REPORT.md` (Chapter 1) and `docs/reports/CATEGORY1_1_REPORT.md` (character
upgrade) for what is implemented, what is incomplete, and measured performance.
Engine choice (Panda3D instead of UPBGE in this environment) is explained in `docs/tech/TECH_DECISIONS.md`.
