---
name: dynamic-destruction
description: Destruction and debris for AFTER HUMANITY - pre-fractured meshes from headless Blender (Voronoi cells via bmesh bisection), convex-hull debris in Panda3D Bullet, collision proxies, impulses, sleeping and budgets on a CPU-only machine. Use when designing breakable walls, doors, barricades, vehicle wrecks or rubble, or when evaluating Cell Fracture-style tools for the pipeline.
---

# Dynamic destruction (AFTER HUMANITY)

## Activation
Use this skill when you:
- design a breakable object (barricade, wall panel, glass, door, crate, car window) or a collapse set-piece;
- need debris that falls, settles and stops costing CPU;
- evaluate fracture tooling (Blender Cell Fracture, custom Voronoi) or Bullet settings;
- build or check collision proxies for any exported geometry.

## Project context
- Physics: Panda3D's Bullet (`panda3d.bullet`). Level collision = static box bodies (CityLevel from layout
  colliders; Chapter 1 level likewise); player = kinematic capsule (radius 0.3, height 1.78, STEP_HEIGHT 0.36) swept
  in `game/player/controller.py`. There are **no dynamic rigid bodies in the shipped game yet**.
- The C2-1 street already uses visual destruction as static art (burnt bus, wreckage, rubble) - real-time
  destruction is a future-category feature.
- Cell Fracture: bundled with older Blender versions; **not present in bpy 5.1.2's add-on set** here (bundled
  add-ons: rigify, io_scene_gltf2, io_scene_fbx, node_wrangler, pose_library, ...). It is replaced by our own
  Voronoi script below.

## Technical guidance
1. **Pre-fracture offline, swap at runtime.** Keep the intact mesh drawn until the break event; then hide it and
   spawn the pieces with an impulse from the impact point. Never fracture at runtime in Python.
2. **Voronoi by plane bisection** (no Boolean modifier): for each seed, bisect a copy of the source by the
   perpendicular bisector plane against every other seed, keep the inner side, fill the cut (`bmesh.ops.bisect_plane`
   + `holes_fill`). Bias seeds toward the impact point for smaller pieces there. Set each piece's origin to its
   centre of mass.
3. **Collision shapes**: `BulletConvexHullShape` per piece from its vertices (pieces are convex by construction);
   boxes for static architecture; triangle meshes only for static, non-boxable shapes.
4. **Mass** from volume x density (concrete ~2400 kg/m3, wood ~600, glass ~2500). Wrong masses make debris float.
5. **Sleep**: enable deactivation; after N seconds at rest, convert pieces to static decoration or remove small ones.
6. **Step**: `do_physics(dt, 4, 1/240)`; keep debris count bounded (tens, not hundreds) on this CPU.
7. **Audio/visual**: break sound + dust burst sprite; debris must not block the only path (nav grid stays static -
   if debris can block, mark the area unwalkable via a door-style mask in NavGrid).

## Official documentation
- Panda3D Bullet: https://docs.panda3d.org/1.10/python/programming/physics/bullet/index
- Bullet collision shapes: https://docs.panda3d.org/1.10/python/programming/physics/bullet/collision-shapes
- bmesh.ops.bisect_plane: https://docs.blender.org/api/5.1/bmesh.ops.html#bmesh.ops.bisect_plane
- Bullet physics user manual (upstream): https://github.com/bulletphysics/bullet3/blob/master/docs/Bullet_User_Manual.pdf

## Reusable scripts
- `scripts/voronoi_fracture.py --out DIR [--size 3,0.25,2.6] [--cells 14] [--seed 3] [--impact 0,0,1.3] [--bias 0.6]`
  (bpy 5.1.2, `python3 -I`) - fractures a wall slab into Voronoi cells with impact bias, centre-of-mass origins, and
  exports `fracture.glb` (intact + `frag_*` pieces) and a report. Verified: 14 pieces, volume error 0.0 %,
  240 piece triangles, 0.12 s.
- `scripts/bullet_physics_test.py --col block_col.glb [--debris fracture.glb] [--seconds 4] [--json out]` -
  collision proxies -> static Bullet boxes, 24x24 down-rays, capsule sweeps at walking height (lifted by
  STEP_HEIGHT); debris -> convex hulls with concrete mass, outward impulse, 60 Hz simulation. Verified on the
  sandbox block and fracture: 4 boxes, 85 % ray hits (ground 0 m, roofs 10 m and 16 m), sweep into the block stops at
  the building face (y = 0.0) not at the 0.15 m kerb; debris 14 pieces / 3,745 kg, 240 steps at 0.084 ms mean
  (0.54 ms max), 0 fell through the ground, 13 of 14 at rest after 4 s, spread 17.8 m.

```bash
python3 -I .claude/skills/dynamic-destruction/scripts/voronoi_fracture.py --out sandbox/toolchain/out/fracture
python3 .claude/skills/dynamic-destruction/scripts/bullet_physics_test.py --col sandbox/toolchain/out/urban/block_col.glb --debris sandbox/toolchain/out/fracture/fracture.glb
```

## Performance requirements
- Debris physics <= 1 ms per frame at peak (measured 0.08 ms mean for 14 hulls); cap simultaneous dynamic pieces
  (start with 40) and put pieces to sleep or freeze them after settling.
- Piece triangles: tens per piece; textures shared with the intact mesh (one material + interior material).

## Validation procedure
1. `voronoi_fracture.py` report: volume error < 1 %, piece count as requested.
2. `inspect_model.py` on the fracture glb; `bullet_physics_test.py` - 0 pieces through the ground, most at rest.
3. In-engine test scene in `sandbox/` (never in a production level) with the profiler running.

## Common failure modes
- Pieces fall through the floor: thin static shapes or huge time steps -> substeps, thicker ground box.
- Debris jitters forever: deactivation disabled or masses tiny -> correct masses, enable sleeping.
- Collision glb carrying textures -> `export_materials="NONE"`.
- Duplicate collision bodies from glTF: Panda creates a PandaNode and a GeomNode with the same name - take GeomNodes only.
- Debris blocks the critical path -> nav mask or despawn.

## Project constraints
- No gameplay changes during toolchain work; destruction features need a design approved by the owner.
- Free tools only; no paid fracture plugins.

## Acceptance criteria
- Fracture and physics reports pass, the per-frame cost is measured, and a sandbox render/footage shows the break.
