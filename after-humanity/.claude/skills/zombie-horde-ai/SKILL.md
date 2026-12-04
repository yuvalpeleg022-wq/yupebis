---
name: zombie-horde-ai
description: Infected (Mourner) AI for AFTER HUMANITY - perception, state machines, nav-grid A* pathing, distance tiers, path budgets, crowd separation and scaling to hordes on a CPU-only machine. Use when changing game/ai/*, planning the Category 3 horde, adding infected to a level, or when a performance question involves many agents.
---

# Infected / horde AI (AFTER HUMANITY)

## Activation
Use this skill when you:
- modify `game/ai/infected.py` (Chapter 1 infected), `game/ai/street.py` (StreetInfected + StreetCrowd),
  `game/ai/perception.py` or `game/ai/navgrid.py`;
- add spawns to a level's `layout.json` `infected` block (groups vista / street / pen / beyond / far);
- plan horde behaviour (Category 3) or need numbers for "how many infected can we run";
- debug an agent that is stuck, frozen, sliding or never notices the player.

## Architecture (as shipped)
- **Perception** (pure, unit-tested): `sight_range(params, light_level, beam, beam_toward, crouching)`, `in_fov`,
  `can_hear(agent, noise, loudness, occluded)` (occlusion x0.55) and `NOISE` radii.
- **Chapter 1** `infected.py`: DORMANT -> AWAKENING -> CHASE <-> ATTACK / STAGGER / LUCID / SEARCH / RETURN;
  chase 3.45 m/s, DAMAGE 34, attack cycle 1.25 s + 0.6 s cooldown, hit at 0.52 s within 1.75 m and a 0.35 forward dot.
- **Chapter 2** `street.py`: IDLE / WANDER / DORMANT / FENCE / RISE / INVESTIGATE / CHASE / ATTACK / STAGGER / SEARCH /
  RETURN; walker chase 2.75, one in four a runner at 3.5 (`RUNNER_CHASE`), DAMAGE 20, SIGHT fov 115.
  StreetCrowd: tiers NEAR 40 m every frame, MID 95 m at 5 Hz, far 1 Hz, hidden beyond HIDE 170 m; Actor LOD switch at
  22 m (6.5k / 1.4k triangles); **path budget 1 A* request per frame**; open-street pursuit steers directly when the
  grid line is clear; at most 3 positional groan loops (`LOOP_VOICES`); `far` figures are posed static Actors.
- **Nav**: `NavGrid(bounds, cell, agent_radius)`, floors from rects, obstacles via `block_box` (inflated by the
  radius), doors as toggled masks, 8-neighbour A* without corner cutting + string-pulling. The city grid is built by
  `game/world/city_runtime.build_city_nav` (cell 0.5 m, agent radius 0.35, colliders 0.3-1.8 m above ground).

## Technical guidance
1. **Perception is cheap, paths are not.** Measured on the real Northgate grid (below): perception for 400 agents
   is ~0.12 ms per tick; one A* request averages 2-4 ms and peaks ~20 ms in pure Python. Keep the budget.
2. **Hordes need shared paths.** With the budget, an alert that makes 278 agents (400 spawned) re-path takes
   278 frames to serve. For Category 3 use one flow field / Dijkstra map toward the player per nav region
   (recomputed at a few Hz), sample it per agent, and keep A* only for the near tier.
3. **Separation**: steer apart within ~0.8 m (StreetCrowd does this); never resolve agent overlap with physics.
4. **LOD everything**: animation rate by distance (`set_lod_animation(60, 18, 0.15)`), AI rate by tier, voices by
   nearest-N. Far figures do not think.
5. **Barriers**: pen / beyond agents are clamped to regions (`region_for`, `clamp_region`) and never path into
   the playable area - preserve this when adding groups.
6. **Determinism for tests**: agents use seeded `random.Random`; keep seeds so bot runs are comparable.
7. **Animation coupling**: clip playback speed follows ground speed (`CLIP_SPEED walk 0.95, run 3.6`); a speed
   change without a matching clip rate causes foot sliding.

## Official / reference documentation
- Panda3D Actor LOD & animation: https://docs.panda3d.org/1.10/python/programming/models-and-actors/actor-animations
- Flow fields / Dijkstra maps (Red Blob Games): https://www.redblobgames.com/pathfinding/tower-defense/
- A* heuristics: https://theory.stanford.edu/~amitp/GameProgramming/Heuristics.html
- Steering behaviours (Reynolds): https://www.red3d.com/cwr/steer/

## Reusable scripts
- `scripts/crowd_bench.py [--counts 22,50,100,200,400] [--ticks 120] [--json out]` - builds the Northgate nav grid
  from `layout.json` with the shipped `NavGrid` and measures perception cost per tick (tier rules applied) and A*
  cost (budgeted vs. alert burst) for N agents. Verified result (this container, CPU, Python 3.13):

  | agents | tiers near/mid/far | perception ms/tick | A* mean / max ms | burst ms (all near+mid in one frame) |
  |---|---|---|---|---|
  | 22 | 11/4/7 | 0.009 | 3.30 / 20.5 | 49.5 |
  | 100 | 47/24/29 | 0.032 | 3.79 / 17.8 | 269 |
  | 400 | 165/113/122 | 0.121 | 2.73 / 16.3 | 758 |

  Grid 160 x 392 cells at 0.5 m, 33 % walkable, 95 obstacle boxes. Limitation: solid props/vehicles get colliders at
  runtime from model bounds and are not in layout.json, so this grid is slightly more open than the game's.

```bash
python3 .claude/skills/zombie-horde-ai/scripts/crowd_bench.py --counts 22,100,400
```

## Performance requirements
- Total AI cost (perception + steering + budgeted paths) <= 4 ms per frame at the C2-1 count (22 agents) on the
  medium preset; any horde design must show its per-frame cost with this bench before implementation.
- No unbounded per-frame loops over all agents for far tiers; no A* for agents beyond NEAR without a budget.

## Validation procedure
1. `python3 -m pytest tests/test_logic.py tests/test_chapter2.py -q` (perception, navgrid and street rules).
2. `crowd_bench.py` before/after any AI change; attach the JSON to the report.
3. Bot run `c2_street` (Chapter 2) or `encounter` (Chapter 1), then `game-performance-audit/scripts/summarize_session.py`
   for hitch seconds and `aaa-horror-design/scripts/pacing_audit.py` for threat density.
4. Full suite under `xvfb-run -a`: 78 passed.

## Common failure modes
- Agent frozen in rest pose: merged LOD bundles (`Actor(mergeLODBundles=False)` fixes it).
- Agents never path: start or goal inside an inflated obstacle - `nearest_walkable` searches 8 cells only.
- Diagonal squeezing through wall corners: corner cutting must stay disabled.
- Path storms after a loud noise: every agent requests A* the same frame - keep the budget, add flow fields.
- Runners catching a sprinting player: chase speed must stay below 4.4 m/s (`combat_tables.py --check`).

## Project constraints
- No gameplay changes during toolchain work; Category 2/3 implementation needs owner approval.
- Keep AI pure-logic modules engine-free so they stay unit-testable.
- Mourners are people in grief (CANON): behaviour must allow weeping/dormant states, not only aggression.

## Acceptance criteria
- Measured AI cost table for the target agent count, within the budget above.
- Existing tests 78/78; bot run completes the route; no new hitch seconds attributable to AI.
