# Toolchain sandbox

Isolated test area for the advanced toolchain (docs/tech/ADVANCED_TOOLCHAIN_REPORT.md). Nothing here is loaded by
the game, and nothing here writes to `content/`, `game/`, `tests/` or any production `.blend`. Production assets are
only **read**: inspected, audited and rendered.

| Path | What it holds |
|---|---|
| `run_all.py` | Runs every integration test step: Blender automation, procedural urban geometry, PBR, game-ready export, Panda3D import, rig, animation, facial morphs, LOD, instancing, collision, profiling, audits and the vendored third-party scripts |
| `results.json` / `results.md` | Output of the last full run (committed) |
| `fixtures/canon_bad.json` | Planted canon violations: the canon lint must catch them and exit 1 |
| `out/` | Generated assets (textures, glb, blend, renders, per-step JSON). Git-ignored; recreated by the runner |

To run the full suite, or only some steps:

```bash
python3 sandbox/toolchain/run_all.py
```

```bash
python3 sandbox/toolchain/run_all.py --only lod_switch,bullet_physics
```

```bash
python3 sandbox/toolchain/run_all.py --skip-network
```

`--skip-network` skips the Poly Haven downloads. The steps that use those textures then need an earlier `out/tex`.

Requirements (all present in this environment):
- the bpy 5.1.2 Python module, run with `python3 -I`;
- the Panda3D 1.10.16 stack (panda3d-gltf 1.3.0, simplepbr 0.13.1, Bullet);
- ffmpeg and ffprobe;
- xvfb-run.
