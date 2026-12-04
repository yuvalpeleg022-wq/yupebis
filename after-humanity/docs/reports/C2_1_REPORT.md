# AFTER HUMANITY — Chapter 2 "City of the Dead", milestone C2-1

Directive 05, Category 2, first milestone. Category 1 is closed at commit `9949c10` and was not reopened.
Engine and pipeline are unchanged: Panda3D 1.10.16 + simplepbr + Bullet, with the Blender 5.1 bpy pipeline.
NIGHT SHIFT and every other project outside `after-humanity/` are untouched.

**C2-1 is complete, and this milestone stops here.** Expanding the district (C2-2) waits for owner approval
(section 11).

## 1. What was delivered

| Deliverable | Where | Status |
|---|---|---|
| Playable continuation from Chapter 1 | `game/core/app.py` (`chapter1_to_chapter2`), `game/narrative/chapter2.py` | Done. The Chapter 1 ending hands straight into the Chapter 2 cinematic in the same process; a bot played Chapter 1 → Chapter 2 end to end (section 6) |
| Surface exit cinematic | `SurfaceExitCinematic` in `game/narrative/chapter2.py` | Done, 48 s, in engine (section 2) |
| First detailed outdoor street | Institute Terrace + Kessler Avenue down to QZ Gate 3 | Done, playable (section 3) |
| City master plan | `docs/design/CITY_MASTER_PLAN.md`, `tools/city/northgate_plan.py` → `content/levels/northgate/plan.json`, map `docs/design/northgate_master_plan.png` | Done |
| Initial district architecture | `tools/blender/city/build_city.py` → `city.glb`, `city_alpha.glb`, `layout.json` | Done: all 182 buildings of the 400 × 400 m district built at their planned detail tier |
| Functional outdoor collision | building, prop, vehicle and blocker colliders, ground model, nav grid | Done, tested (section 5) |
| Initial infected presence | `game/ai/street.py`: 22 active agents + 15 far LOD figures | Done (section 4) |
| Real in-game screenshots | `media/screenshots/c2/` (9 gameplay + 9 cinematic, 1920×1080 high), `media/screenshots/c2_faces/` | Done |
| 60–90 s gameplay recording | `media/footage/` (section 8) | Done |
| Initial performance measurements | section 7 | Done. **Software rendering only**: no GPU was available |
| Regression test results | section 5, `docs/reports/c2_1_test_run.txt` | All pass |
| Updated Git commit | branch `claude/cool-albattani-rxo88u` | Pushed |

## 2. The surface exit cinematic (continuous from Chapter 1)

Chapter 1 ends with Daniel forcing the surface hatch of the quarantine wing, and the screen washing out to
white. Chapter 2 starts from that white frame, in the same process, with nothing loaded in between that the
player sees:

| Time | Beat |
|---|---|
| 0–2.2 s | White fades into the dark stairwell (Service Stair B-4). Bare footsteps on concrete. |
| 0–7.6 s | Daniel climbs the last flight towards the green exit sign and the steel emergency door (inside push bar, kick plate, closer). |
| 8.0 s | He hits the push bar. The door swings outward and daylight floods in; exposure blooms and settles. |
| 8.8 s | **Silence and wind.** That is the only sound: no music. |
| 10–21 s | He walks out onto the Institute Terrace to the edge. The reveal: broken towers, smoke columns over the burning districts, abandoned and crashed vehicles, an overrun triage station, the QZ Northgate checkpoint, empty pavements. |
| 22.6 s | Whisper: *"What happened here?"* |
| 26.0 s | Distant broadcast: *"If anyone can hear this... do not enter the city centre. There is no evacuation. I repeat... there is no evacuation."* |
| 30 s → | The camera finds figures moving between the vehicles; the mourning crowd behind the checkpoint fence becomes audible. |
| 40.2 s | Title: **CHAPTER TWO — CITY OF THE DEAD**. |
| 41.5 s | The exit door swings shut behind him. |
| ~48 s | Control passes to the player from the exact camera pose (no cut). Objective: *Look for survivors.* |

Daniel does not learn, and the game does not hint, that he caused the outbreak. A test scans the Chapter 2
dialogue for any such reveal (section 5).

Stills: `media/screenshots/c2/cinematic_*.png`.

## 3. The city and the first street

**Master plan.** Port Calder is a fictional coastal city. Northgate is the first district: 400 × 400 m in
64 cells of 50 m, 182 buildings on a real street grid. Streets: Kessler Avenue (the spine), Fenwick, Corran,
Marlow, Halden, Institute Road and Bellmore. Alleys: Tanner's Lane, Cooper's Row and two service passages.
Every required place is planned and placed: supermarket, pharmacy, police station, school, underground
car park, Northgate Station (Line 1, the objective), the QZ Northgate military checkpoint, two rooftop access
routes and four hidden areas. Each building has a footprint, floors, facade style, ground-floor use, the side
it faces, features, damage and an `access` field (sealed buildings state why). The district expands by phase
(C2-2, C2-3) and by new district files joined at named edge streets. Full detail:
`docs/design/CITY_MASTER_PLAN.md`.

**Built district.**
- All 182 buildings are built from the plan at three detail tiers (13 hero, 63 mid, 106 far).
- The geometry is merged per 50 m cell and material: 1 111 geoms and 126 778 triangles at runtime, with an
  alpha-tested set for fences, signs and foliage.
- 727 static colliders in the layout (182 of them building volumes), plus prop and vehicle colliders: 811 at
  runtime.
- 127 placed props and vehicles, a far skyline and smoke columns.

**C2-1 playable slice.** The Institute Terrace (+4.5 m podium, 80 × 22 m) with the exit kiosk, the steps down,
and about 160 m of Kessler Avenue to QZ Gate 3. Every edge is a physical obstacle that makes sense where it
stands, with no invisible walls in open road:
- Marlow Street west: a burnt-out bus jammed across the road;
- Marlow Street east: a military barrier line;
- Tanner's Lane: a locked gate;
- Cooper's Row: a skip and a collapsed fire escape;
- Gate 3: chained.

Along the avenue: an abandoned vehicle jam with crashed emergency vehicles, the Marlow Street triage station
(tents, stretchers), the checkpoint (booth, sandbags, barriers, flood lights, quarantine notices), shopfronts
with shutters, scaffolding, bins and debris, overcast light, fog and smoke.

**Narrative on the street.**
- A crackling radio on a crate carries Sarah Morgan's fragmented transmission. Survivors are moving through
  the subway, Northgate station is still open, and "there is a light on the water". She does not say she
  knows him.
- The objective becomes *Reach the subway entrance.* The route past Gate 3 to the station opens in C2-2.
- Daniel's lines: "Northgate station. Underground." and, at the checkpoint, "They sealed off the whole avenue…".
- The checkpoint PA repeats the evacuation notice.
- Ambient horror events (a distant collapse, a wail, radio bursts) run on a 40–75 s cooldown and never fire
  during a chase.
- Three street triggers fire once each, and there is a checkpoint save at the checkpoint.

**Assets.**
- Surfaces, props and HDRIs: Poly Haven CC0.
- Vehicles: 3D AI Studio Prism 3.1.
- Street infected faces: 3D AI Studio (Nano Banana 2.1 → Hunyuan 3.6).
- Voice and SFX: 3D AI Studio.
- Atlases, decals and smoke: generated by the project.

Licences: `docs/tech/ASSET_LICENSES.md`. Every name, brand and place is fictional.

## 4. Initial infected presence

`game/ai/street.py`. This is deliberately not the full horde AI, as directive 05 asks.

| Group | Count | Behaviour |
|---|---|---|
| vista | 4 | On the avenue, seen from the terrace during the reveal: idle, wander |
| street | 8 | On the avenue: idle, wander, dormant (kneeling, weeping) → investigate noise, chase on sight, attack, stagger when shoved, search, return |
| pen | 7 | Penned behind the Gate 3 fence; turn towards and press against it when they notice the player |
| beyond | 3 | Behind the Marlow Street blockers; claw at the barrier |
| far | 15 | Static posed LOD figures far down the avenue |

- **Perception.** Uses the Chapter 1 model with daylight rules: crouching shortens sight to 60 %, and
  vehicles and buildings block line of sight. Hearing uses the same noise radii as Chapter 1 (sprint 12 m,
  walk 4.5 m). One in four street agents is a runner.
- **Scalability.**
  - Distance tiers: every frame within 40 m, 5 Hz within 95 m, 1 Hz beyond, hidden beyond 170 m.
  - Two LODs (6.5k and 1.4k triangles), with animation throttled by distance.
  - A* requests are budgeted to one per frame.
- **Player.** Health, stamina, the sprint/crouch speeds and the shove are the Chapter 1 behaviour, unchanged.
  No compatibility fix was needed.
- **Characters.** Four street variants are derived from the project's own CC0-MakeHuman characters (blended
  body and rig, re-dressed clothing, grime and blood).
  - **After the owner's prompt to use 3D AI Studio**, each variant got its own face: a fictional portrait, a
    head scan, and a bake onto the shared head UVs (`tools/blender/human/street_heads.py`).
  - Before/after: `media/screenshots/c2_faces/street_faces_before_after.jpg`.
- **Bug found and fixed while capturing the faces.** Every near (full-detail) street infected was stuck in its
  rest pose: Panda3D's merged LOD bundles under GPU skinning drove only the far copy. Each LOD now has its own
  bundle. A regression check measures a chasing infected's hand moving 51 cm in about 1 s; with the old
  setting it is 0.0 cm.

## 5. Tests

`xvfb-run -a python3 -m pytest -v tests`: **{{TESTS}}**. Log: `docs/reports/c2_1_test_run.txt`.

- **Original tests.** The 78 tests are unmodified. They include all Chapter 1 logic, integration, character,
  face, head-tracking and door-collision tests ("keep the current safe door collision behaviour").
- **New `tests/test_chapter2.py` (13 tests).**
  - District is 400 m and cell-partitioned.
  - Buildings are inside the bounds, do not overlap, and stay out of carriageways.
  - Every required landmark is planned; the objective points at the subway.
  - Every building has a full-height collider.
  - The slice is closed by named blockers.
  - Infected budget and far crowd.
  - Asset size budgets.
  - The directive's lines are present verbatim.
  - Canon guard: no Chapter 2 line reveals Daniel's part; Sarah's message is at most 120 words.
  - Two scenario tests, each in its own process:
    - **street slice:** start on the terrace; the facade and the bus blocker stop the player; walking down
      the steps lands on street ground; a path exists to Gate 3; radio → transmission → subway objective;
      a street infected reacts within 6 s and its near model animates; a Chapter 2 checkpoint saves and
      reloads (the real save file is backed up and restored);
    - **Chapter 1 → Chapter 2 hand-off:** the facility is released, the city loads, the cinematic runs, and
      control returns with objective *Look for survivors.*

## 6. Full playthrough (bot): Chapter 1 into Chapter 2

One process, `--bot --continue-chapter2`, 960×540 low, run alone (`profiling/session_20261204_021654.json`):

| Time | Event |
|---|---|
| 0–346 s | Chapter 1, complete: power restored, the Okafor encounter (died once, checkpoint reload, stealth retry), the surface hatch |
| 346.0 s | CHAPTER COMPLETE → white |
| 356.6 s | Chapter 2 surface exit cinematic |
| 404.8 s | Control handed to the player |
| 410.4 s | Radio picked up → transmission → *Reach the subway entrance.* |
| 418–576 s | Down the steps, crouched along the east pavement of Kessler Avenue, shoving one chaser |
| 576.2 s | Gate 3: "Chained gate" |
| 580.5 s | Killed by the crowd at the checkpoint → checkpoint reload on the terrace |
| 607.4 s | Route end, health 80 |

This run predates the LOD-animation fix in section 4. The fix does not change gameplay logic.

## 7. Performance and memory (software rendering)

**Machine:** 4-vCPU cloud container, no GPU, **Mesa llvmpipe** (CPU software rasteriser), Xvfb. Every number
below is software rendering. **It says nothing definite about GPU performance. 60 FPS at 1080p and 4K are
not claimed. No GPU measurement exists yet.**

{{PERF}}

## 8. Gameplay recording

{{VIDEO}}

## 9. Visual quality: honest assessment

**What works:**
- a coherent street with recognisable architecture and real depth: the skyline, smoke and fog sell scale;
- the vehicle jam and checkpoint read clearly;
- overcast light;
- the infected read as people at street distance.

**What is not at the reference level:**
- far blocks are simple massing with atlas windows;
- many shop interiors are dark planes;
- textures repeat on long facades;
- the stairwell is flat-shaded;
- the street infected share two body bases and have no hair cards or garment geometry;
- software rendering forces the low/medium presets for playable frame rates.

**AAA visual quality is not claimed.** The open items are in `docs/backlog/CITY_BACKLOG.md`, each with the
milestone it belongs to.

## 10. Known limitations

See `docs/backlog/CITY_BACKLOG.md`. The main ones:
- **Hand-off memory.** Chapter 1 → Chapter 2 in one process peaks at 3.4 GB RSS, against 1.9 GB when
  Chapter 2 is started directly. The facility's Python and scene-graph objects are released, but the
  process does not return the memory.
- **Contained infected.** The "beyond" group cannot re-route; the routes open in C2-2.
- **Balance.** One chaser cannot be outwalked without sprinting. This is intended pressure, but not final.
- **Test bot.** Its steering can clip obstacle corners. This is a bot-only problem.

## 11. Next step: owner approval requested

Per directive 05, work stops after C2-1. **Approval is requested before expanding the district (C2-2):** side
streets and alleys, 6+ enterable interiors (pharmacy, supermarket, police station, school, car park, station
concourse), the route past Gate 3 to Northgate Station, and the first 15+ clues.
