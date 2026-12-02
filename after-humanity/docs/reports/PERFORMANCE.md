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
FINAL_TABLE

## Long session (automated playthrough)
SESSION_TABLE

## Assessment
- **60 FPS at 1080p is not achieved on this machine.** On a CPU rasteriser the frame time is dominated
  by per-pixel PBR shading, texture sampling and a fixed per-frame overhead; even the *low* preset is
  well below 60 FPS here.
- The game is playable at the *low* preset on this machine (≈ 18–20 FPS) — enough for testing and the
  recorded footage, not a target experience.
- The workload (≈ 300k triangles in the whole level, ≈ 100–130 draw calls visible, ≤ 8 lights, one
  512–1024 shadow map, one post pass) is modest by GPU standards; verifying 60 FPS @ 1080p and the
  120 FPS / 4K stretch goals requires running `tools/bench/perf_report.py` on GPU hardware.
- Memory: ≈ 1.1–1.3 GB RSS during play (Python + Panda3D + decoded textures + llvmpipe buffers).
