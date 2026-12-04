# Performance — measured

## Test machine (the only hardware available)
- Cloud container: 4 vCPU x86-64, 15 GB RAM, **no GPU**
- OpenGL: **Mesa 25.2.8 llvmpipe** (software rasteriser, LLVM 20, 256-bit SIMD) under Xvfb
- Python 3.13, Panda3D 1.10.16, simplepbr 0.13.1

All numbers below are real measurements on this machine. **They are CPU software-rendering numbers and
say nothing definite about GPU performance**; a GPU run is the next required measurement.

## How to reproduce
```bash
python3 tools/bench/perf_report.py --frames 30      # 3 presets x 720p/1080p, 4 fixed views each
xvfb-run -a python3 tools/bench/render_bench.py --quality medium --res 1280x720 --power --flashlight
python3 -m game.main --show-fps ...                  # F3 in game; profiling/*.json written on quit
```
`render_bench.py` places the camera at four fixed views (Recovery room, Reception, Maintenance corridor,
Quarantine), power restored, flashlight on, and averages N frames after an 8-frame warm-up.
Session profiles (`profiling/session_*.json`) record every frame time, per-second FPS/RSS and percentiles.

## Optimisation history (same 4 views, 1280×720, flashlight on, power on)

| Step | low (ms) | medium (ms) | high (ms) |
|---|---|---|---|
| First working build (anisotropic 4×, Okafor CPU morph skinning) | 84.2 | 118.7 | — |
| Anisotropic off, render scale (0.55 / 0.75 / 1.0), morph-free game mesh | 49.7 | 85.6 | 136.3 |
| Soft-spot shader patch, IBL fetches removed, ambient fill | — | 74.4 | — |

(Values are averages of the four views; see the per-view tables below for the final build.)

## Final build — per view
Fixed views, power on, flashlight on (`profiling/bench_20261202_100446.*`):

| Preset | Resolution | Recovery | Reception | Maintenance | Quarantine | Avg ms | Avg FPS |
|---|---|---|---|---|---|---|---|
| low | 1280x720 | 32.9 | 35.4 | 47.3 | 36.0 | 37.9 | 26.4 |
| medium | 1280x720 | 58.8 | 54.7 | 79.8 | 71.8 | 66.3 | 15.1 |
| high | 1280x720 | 92.7 | 87.4 | 134.8 | 115.7 | 107.7 | 9.3 |
| low | 1920x1080 | 54.4 | 53.8 | 72.6 | 63.0 | 60.9 | 16.4 |
| medium | 1920x1080 | 90.0 | 88.3 | 134.4 | 104.7 | 104.3 | 9.6 |
| high | 1920x1080 | 148.2 | 147.5 | 204.8 | 193.0 | 173.4 | 5.8 |

## Long session (automated playthrough)
| Session (low preset, 1280×720) | Frames | Avg FPS | p50 ms | p95 ms | p99 ms | 1 % low FPS | Max ms | Peak RSS MB | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Full playthrough, run 3 (recorded) | 10277 | 31.2 | 30.22 | 50.25 | 61.58 | 16.2 | 704.41 | 1446.9 | x11grab + x264 encoder running concurrently; includes a death + checkpoint reload |
| Full playthrough, run 2 (recorded) | 8779 | 32.4 | 29.08 | 49.25 | 59.2 | 16.9 | 731.08 | 1428.4 | same, no death |
| Encounter → ending from checkpoint (recorded) | 3979 | 33.2 | 27.72 | 53.51 | 64.24 | 15.6 | 326.81 | 1269.6 | death + reload + stealth retry |

Max frame times of 0.3–0.7 s are one-off hitches (checkpoint reload, first appearance of a model/shader). Nothing is excluded: the percentiles include them.

## Assessment
- **60 FPS at 1080p is not achieved on this machine.** On a CPU rasteriser the frame time is dominated
  by per-pixel PBR shading, texture sampling and a fixed per-frame overhead; even the *low* preset is
  well below 60 FPS here.
- At the *low* preset the game averages **≈ 31–32 FPS during real play at 1280×720** (26 FPS in the
  heaviest fixed views) on this machine — playable for testing and footage, not the target experience.
  Earlier sessions measured ≈ 18 FPS only because a Blender render was sharing the CPU.
- The workload (≈ 306k triangles in the whole level, ≈ 100–130 geoms in the visible room set, ≤ 8 lights, one
  512–1024 shadow map, one post pass) is modest by GPU standards; verifying 60 FPS @ 1080p and the
  120 FPS / 4K stretch goals requires running `tools/bench/perf_report.py` on GPU hardware.
- Memory: 1.27–1.45 GB peak RSS during play (Python + Panda3D + decoded textures + llvmpipe buffers).

## Category 1.1 (character upgrade) — measured
See `docs/reports/CATEGORY1_1_REPORT.md` section 9 for the full tables. In short, on the same machine:
- Full playthrough at low, 1280×720, unrecorded: Category 1 **32.3 FPS** (p50 28.8 ms) vs Category 1.1
  **31.6 FPS** (p50 29.3 ms, p95 +3.4 ms during the encounter). Peak RSS 1 402 MB (−20 MB).
- Close-up character cost at every preset and resolution is within −1.4 to +4.5 ms of the Category 1
  model. The face rig update is 0.5–0.6 ms per character (Python).
- Still CPU-only (llvmpipe); 60 FPS at 1080p is not achieved here and not claimed.

## Chapter 2 (C2-1, Northgate street) — measured
Same machine (4 vCPU, no GPU, **llvmpipe software rendering**). Full tables, method and memory notes:
`docs/reports/C2_1_REPORT.md` section 7. Reproduce with `python3 tools/bench/c2_perf_report.py --frames 40`
(nine street spots, the running game: AI, crowd, FX, post and render), and with the Chapter 2 bot route
(`python3 -m game.main --chapter 2 --skip-menu --bot --bot-route c2_street --quit-on-complete`).
**60 FPS at 1080p is not achieved on this machine and is not claimed; no GPU measurement exists yet.**
