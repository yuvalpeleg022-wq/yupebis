# Technical decisions — AFTER HUMANITY (Category 1)

## 1. Environment inspection (2026-12-01)

| Item | Found |
|---|---|
| Machine | Cloud container, Ubuntu 24.04.5, 4 vCPU (x86-64), 15 GB RAM, **no GPU** |
| OpenGL | Mesa 25.2.8 **llvmpipe** (software rasteriser, OpenGL 4.5 compatibility) under Xvfb |
| Blender | Not installed as an application. **Blender 5.1.2 available as the `bpy` Python module** (pip) |
| UPBGE | **Not installed.** UPBGE has no pip/apt package. Release binaries live on GitHub release assets and `download.blender.org`, both **blocked by this environment's network policy** (HTTP 403 from the egress proxy). Source is clonable, but building it needs Blender's precompiled library repositories (Git LFS, not served) and several hours on 4 cores. |
| Audio device | None (no ALSA device). OpenAL falls back to a null device unless routed to its WAV writer for recording. |
| Asset integrations | **3D AI Studio** (connected, credits available) — characters, voice, SFX. Poly Haven + ambientCG reachable (CC0). |
| Other tools | ffmpeg, Xvfb, espeak-ng (installed via apt), Pillow, NumPy |

## 2. Why the runtime is Panda3D, not UPBGE 0.50

The directive asks for Blender and UPBGE 0.50 *"after verifying compatibility with the installed versions"*. Verification failed on two independent grounds:

1. **Availability.** UPBGE 0.50 could not be obtained in this environment (see table).
2. **Performance on the available hardware.** UPBGE renders with EEVEE. Measured with Blender 5.1 EEVEE on this machine (trivial room, 1 sample, 1280×720):
   - first frame **17.8 s** (shader compilation), then **2.55 s per frame** (≈ 0.4 FPS).
   Interactive gameplay, AI testing and footage capture would be impossible here.

Measured alternative — **Panda3D 1.10.16** (C++ engine, Python scripting, Bullet physics, OpenAL, GLSL), same machine:
   - benchmark scene with 5 lights and a shadow-casting spotlight: **84 FPS at 1280×720, 51 FPS at 1920×1080**.

Decision: **Blender 5.1 (bpy) for all content authoring** (level geometry, materials, rigging, animation, facial test renders) + **Panda3D as the runtime**. This keeps Blender as the content pipeline the directive asked for and produces a game that can actually be played and verified here.

### Keeping a UPBGE port viable
- All gameplay rules that do not need the engine are plain Python with no Panda3D imports and are unit-tested: `game/player/stats.py`, `game/inventory/inventory.py`, `game/ai/navgrid.py`, `game/ai/perception.py`, `game/save/checkpoints.py`, `tools/lipsync/lipsync.py`.
- Content is engine-neutral: glTF 2.0 models/animations, JSON level layout (`content/levels/awakening/layout.json`), OGG audio, JSON dialogue and viseme tracks. UPBGE imports glTF natively.
- Engine-specific code is confined to rendering, input, audio playback, Bullet queries and the scene graph.

## 3. Architecture

```
game/
  core/        app.py (state machine + main loop), events.py (event bus), input.py (actions + bot channel)
  player/      controller.py (Bullet kinematic capsule), camera.py, stats.py, flashlight.py, player.py
  world/       level.py (loading, instancing, colliders, room visibility), doors.py, lights.py, interaction.py
  ai/          navgrid.py (A* + smoothing), perception.py (sight/hearing), infected.py (Mourner FSM)
  narrative/   director.py (Chapter 1 script), dialogue.py, cinematic.py, hallucination.py, effects.py
  audio/       audio.py (2D/3D, layers, fades, ducking)
  ui/          hud.py, menus.py (title/pause/settings/inventory/files/reader/breaker/death)
  render/      pipeline.py (simplepbr + render scale), shaders/post.*, shader_patches.py
  save/        checkpoints.py
  debug/       profiler.py
  bot/         autoplay.py (automated playthrough through the real input path)
tools/
  blender/     build_level.py, levels/awakening.py, rig_character.py, anim_library.py, render_pose_sheet.py
  assets/      fetch_polyhaven.py, optimize_props.py
  audio/       build_audio.py, audio_sources.tsv
  lipsync/     lipsync.py, render_dialogue_test.py
  bench/       render_bench.py
```

## 4. Rendering on a software rasteriser — measured optimisations

| Change | Effect (measured, same views) |
|---|---|
| Anisotropic filtering 4× → off | 136 → 89 ms/frame (−35 %) |
| Okafor game variant without morph targets (GPU-skinnable) | morphs forced CPU vertex animation, ~8–11 ms/frame |
| Render scale (scene buffer resolution, upscaled in post) | low 0.55 / medium 0.75 / high 1.0 |
| Remove unused IBL texture fetches; soft spotlight cone | patch to simplepbr shader source (`render/shader_patches.py`) |
| Relevance-based light selection (N most relevant per 0.2 s) | bounded per-pixel light loop |
| Room-based visibility (room + its visible neighbours only) | hidden rooms are never submitted |
| Mesh instancing of props | 119 placements from 84 unique models, geometry shared |

Full numbers: `docs/reports/PERFORMANCE.md`.
