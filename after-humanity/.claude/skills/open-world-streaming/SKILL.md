---
name: open-world-streaming
description: City-scale world structure for AFTER HUMANITY - 50 m cells, per-preset draw distances, prop and vehicle LOD ranges, residency budgets, and when (and how) to add real cell streaming to the Northgate / Port Calder city in Panda3D. Use when the playable city grows beyond the C2-1 street, when load time or memory rises, or when deciding draw distances per quality preset.
---

# Open-world streaming (AFTER HUMANITY)

## Activation
Use this skill when you:
- extend `content/levels/northgate` or plan new districts (`docs/design/CITY_MASTER_PLAN.md`);
- change `game/world/city.py` (DRAW table, `update_visibility`, prop LOD ranges) or the city builder's cell layout;
- see load time, RSS or hitches grow with the city;
- need to justify draw distances for low / medium / high.

## How the city is structured today (C2-1)
- Layout: `content/levels/northgate/layout.json` - bounds [-200,-200,200,200], `cell` 50 m (cells named `i_j`),
  727 colliders, 127 props (94 props + 33 vehicles), 126,862 triangles; architecture merged per cell (`arch_i_j`,
  18 cells with architecture, worst `arch_3_3` 3,516 faces).
- Everything is **loaded at level start** (load 10-11 s on the medium preset in profiled sessions, RSS ~1.9-2.0 GB).
- Distance culling per cell: decals / cut-outs / furniture hidden when (cell centre distance - 35 m) exceeds
  DRAW[preset]: low (55, 110, 120, 150), medium (80, 160, 170, 220), high (110, 220, 240, 320) for decals,
  cut-outs, furniture, vehicles. Re-evaluated only when the player crosses a 4 m grid key.
- Prop LODs: vehicles full < 16 m, l1 < 60 m, l2 < vehicle distance; other props l1 < 30 m, l2 < 90 m.
- Frustum culling is automatic; `flatten_strong` on props at load.

## Technical guidance
1. **Measure before streaming.** At C2-1 scale every architecture cell is inside the furniture radius + one ring from
   every playable point (see script result) - streaming would unload nothing. Streaming becomes worth it when the
   playable area spans more than ~2 x (furniture distance + cell size).
2. **Streaming design (when needed)**: one glb per cell (architecture + furniture + decals), loaded with
   `loader.load_model(path, callback=...)` (asynchronous) for the ring around the player, unloaded beyond the ring
   plus hysteresis (one cell) to avoid thrashing at borders. Colliders and nav per cell, joined at runtime.
3. **Keep collision resident** a ring wider than visuals so agents and the player never walk off loaded physics.
4. **Async loading must not hitch**: textures and shaders compile on first draw - pre-warm with a hidden render or
   accept the cost behind a gate (subway entrance, door).
5. **Infected tiers follow the same radii** (NEAR 40, MID 95, HIDE 170): no agent outside loaded cells.
6. **Budget per preset**: max resident triangles and texture memory, not only distances.

## Official documentation
- Panda3D asynchronous loading: https://docs.panda3d.org/1.10/python/programming/models-and-actors/asynchronous-loading
- Panda3D LOD: https://docs.panda3d.org/1.10/python/programming/models-and-actors/level-of-detail
- Panda3D model and texture pools (garbage collection): https://docs.panda3d.org/1.10/python/programming/models-and-actors/loading-models

## Reusable scripts
- `scripts/layout_budget.py [--level northgate] [--step 4] [--json out]` - walks the playable rects on a grid and
  reports, per preset (DRAW values read from `game/world/city.py` with `ast`): furniture cells shown, props and
  vehicles in range, architecture faces resident under a "furniture radius + one ring" streaming rule, the worst
  position and the share that could be unloaded. Verified on Northgate (448 sample points): mean furniture cells
  14.8 (low) / 17.1 (medium) / 18.0 (high); up to 90 props and all 33 vehicles in range; **unloadable share 0.0 at
  every preset** - the C2-1 district is too compact for streaming to help.

```bash
python3 .claude/skills/open-world-streaming/scripts/layout_budget.py --level northgate
```

## Performance requirements
- Level load <= 15 s on the medium preset on this machine (currently 10-11 s); no hitch > 100 ms during play from
  loading. Resident memory growth per added district must be measured (profiler RSS).

## Validation procedure
1. `layout_budget.py` for every layout change; streaming only when the unloadable share is meaningful (> 30 %).
2. Profiler session through the new area: `game-performance-audit/scripts/summarize_session.py` - hitch seconds,
   RSS growth, load seconds from context.
3. `tools/bench/validate_level.py` for layout integrity; regression suite 78/78.

## Common failure modes
- Pop-in at cell borders (no hysteresis), physics holes (collision unloaded with visuals), first-draw stalls
  (shader/texture compile), agents simulated in unloaded cells, model pool never released (call the pools'
  `garbage_collect` after unloading - `game/core/app.py` does this on level change).

## Project constraints
- Do not expand the district or begin Category 2 beyond C2-1 without owner approval.
- No real-map data (BlenderGIS / OSM imports conflict with canon: no real places).

## Acceptance criteria
- Budget numbers per preset from the script, measured load time and hitch-free session through the area, 78/78 tests.
