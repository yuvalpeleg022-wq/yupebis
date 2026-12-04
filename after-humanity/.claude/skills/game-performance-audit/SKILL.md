---
name: game-performance-audit
description: Performance measurement for AFTER HUMANITY on Panda3D and llvmpipe - FrameProfiler sessions, per-mode frame time, hitches, memory growth, before/after comparison, LOD verification and instancing benchmarks. Use before and after any change that could cost frame time, when a report needs FPS or memory numbers, or when the game feels slow or hitchy.
---

# Game performance audit (AFTER HUMANITY)

## Activation
Use this skill when you:
- report frame rate, frame time, load time or memory (never quote numbers without a session file);
- compare before/after a render, AI, asset or level change;
- investigate hitches or a slow scene; choose between batching strategies (instancing, flattening, LOD).

## Measurement setup (facts)
- Profiler: `game/debug/profiler.py` FrameProfiler -> `profiling/<label>_<stamp>.json` with `summary` (avg/p50/p95/p99,
  1 % low, RSS), `per_second` samples tagged by mode (play / cinematic / document / dead / ending / breaker),
  `context` (renderer, GL version, quality, resolution, load seconds, level stats), `events` (last 400 names),
  `wall_seconds`, `final_state`.
- Renderer here: **llvmpipe (LLVM 20.1.2, 256 bits), Mesa 25.2.8**, CPU only, 4 vCPU. Numbers only compare with the
  same renderer, preset and resolution - and must be labelled as software-rendered.
- Bench tools already in the repo: `tools/bench/perf_report.py`, `c2_perf_report.py`, `character_bench.py`,
  `render_bench.py`, `validate_level.py`; bot routes in `game/bot/autoplay.py` give repeatable sessions.
- Reference sessions: Chapter 1 full run low 960x540: 31.9 fps average, p95 68.9 ms; Chapter 2 street medium 960x540:
  13.9 fps average, p95 92.2 ms.

## Technical guidance
1. Same route, same preset, same resolution, same machine; discard warm-up (the profiler drops 30 frames; the first
   second of a tag can read ~0 fps).
2. Look at p95/p99 and hitch seconds, not only the mean.
3. On llvmpipe, fill rate dominates: `render_scale`, light count, shadow size first; geometry and draw calls second.
4. Batching: measured on 400 copies of a 10-geom prop at 1280x720 - copies 40.5 ms, `instance_to` 45.9 ms (shares
   memory, not draw cost), `flatten_strong` 36.4 ms (458 geoms), hardware instancing 40.0 ms with only 10 geoms
   (a custom unlit shader; simplepbr has no instancing path). Use flattening for static clutter, hardware instancing
   only for far crowds/debris with its own shader.
5. LOD: verify switching by render comparison (`force_switch`), not by reading code. Tint each level differently
   while comparing (scene_bench does this): untextured decimated levels can be pixel-identical at range.
6. Memory: watch RSS growth after the first 20 s; level changes call the pools' `garbage_collect`.

## Official documentation
- Panda3D performance tuning: https://docs.panda3d.org/1.10/python/optimization/index
- PStats profiler: https://docs.panda3d.org/1.10/python/optimization/using-pstats
- Instancing: https://docs.panda3d.org/1.10/python/programming/models-and-actors/instancing

## Reusable scripts
- `scripts/summarize_session.py SESSION.json [BASELINE.json] [--budget-ms 33.3] [--json out]` - per-tag seconds,
  mean / worst-second fps, median frame, worst max_ms, hitch seconds (max_ms > 4x the tag median) with timestamps,
  RSS growth, share of play seconds over budget; with a baseline: per-tag deltas and a REGRESSION verdict (play fps
  -10 % or hitches doubled). Refuses to compare sessions with different renderer / quality / resolution.
  Verified: the Chapter 2 medium session shows 7 play hitch seconds at t = 81.7, 111.7, 141.8, 171.9, 201.9, 231.8 ... -
  **a periodic ~30 s stall** (cause not yet identified; a lead for the C2 performance pass) and 4 in the cinematic;
  comparing it with the low-preset Chapter 1 session is correctly refused.
- `scripts/scene_bench.py instancing MODEL.glb [--count 400]` and `scene_bench.py lod L0 L1 L2 --switch 0,40,90,200`
  (under `xvfb-run -a`) - batching comparison and render-verified LOD switching. Verified: LOD 6/6 samples drew the
  expected level; instancing numbers above.

```bash
python3 .claude/skills/game-performance-audit/scripts/summarize_session.py profiling/session_20261204_015759.json
xvfb-run -a python3 .claude/skills/game-performance-audit/scripts/scene_bench.py lod sandbox/toolchain/out/urban/block.glb sandbox/toolchain/out/urban/block_l1.glb sandbox/toolchain/out/urban/block_l2.glb --switch 0,40,90,200
```

## Performance requirements (project)
- No FPS / 4K / 60 FPS claims without a measured session; always state renderer and preset.
- A change is a regression if play mean fps drops > 10 % or hitch seconds double on the same route and settings.
- AI <= 4 ms/frame at C2-1 counts; debris physics <= 1 ms; level load <= 15 s medium.

## Validation procedure
1. Baseline session (bot route) before the change -> keep the JSON path.
2. Same route after -> `summarize_session.py AFTER BEFORE` -> verdict OK.
3. For assets: `inspect_model.py`, `scene_bench.py lod`; for AI: `zombie-horde-ai/scripts/crowd_bench.py`.
4. Put numbers in the report with the session file names.

## Common failure modes
- **Ambiguous LOD match / silent pass.** Without per-level tints, LOD0 and LOD1 of an untextured block rendered
  identically at 30 m, the sample recorded `ok: false`, and the script still exited 0. Fixed 2026-12-04: tints per
  level, and `scene_bench.py lod` exits 1 when any sample fails.
- Comparing different presets/resolutions or a GPU run with llvmpipe; quoting a single second; including the loading
  stall in averages; measuring with debug overlays on; trusting `instance_to` to reduce draw cost.

## Project constraints
- Measurement only during toolchain work; optimisation changes to gameplay/render code need approval.

## Acceptance criteria
- Every performance statement backed by a session JSON + script output; regressions explained or fixed; 78/78 tests.
