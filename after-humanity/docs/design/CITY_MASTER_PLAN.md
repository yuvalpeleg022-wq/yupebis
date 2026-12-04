# Port Calder: city master plan (Chapter 2, "City of the Dead")

Source of truth: `tools/city/northgate_plan.py` writes `content/levels/northgate/plan.json`. The builder
(`tools/blender/city/build_city.py`) and the runtime (`game/world/city.py`) only read that file.
Map: `docs/design/northgate_master_plan.png` (north is up, +Y).

## 1. The city

Port Calder is a fictional coastal city of about 4.1 million people (2040). It is planned as separate
districts. Each district has its own plan file and its own set of 50 m cells, loads on its own, and joins
its neighbours along named edge streets.

| District | Role | Chapter |
|---|---|---|
| **Northgate** | Institute quarter on the northern heights; QZ Northgate cordon | **2 (this plan)** |
| Old Downtown | Dense towers to the south; the skyline seen from the terrace; Line 1 / Line 3 hub | later |
| Halden | East of Corran Street; first confirmed cases; military quarantine zone | 3 |
| St. Agnes / Calder Hill | Hospital district | 4 |
| Harbourside / Ferry Terminal | The Lantern settlement (Sarah Morgan) | 5 |
| Riverside, North Docks & Calder Bridge | Residential terraces; industrial docks and bridges | later |

Subway: Line 1 runs Northgate, Halden Cross, Downtown Central and Ferry Terminal. Line 3 runs Riverside,
Downtown Central and Calder Hill. Both lines were sealed in August 2040.

## 2. Northgate district: 400 × 400 m

The district has a bounds of (-200, -200) to (200, 200) m and is divided into 64 cells of 50 m. It contains
182 buildings: 16 in C2-1, 61 in C2-2 and 105 in C2-3. They stand on a street grid; there are no free-standing
random blocks.

- **Kessler Avenue** (north–south, 14 m carriageway and 5 m pavements) is the spine of the district. It runs
  from the Institute Steps down to Halden Street and on into Old Downtown.
- **Streets:**
  - north–south: Fenwick (x −110), Corran (x 105, towards Halden);
  - east–west: Institute Road (y 121, the campus perimeter), Marlow (y 40), Halden Street (y −52, a 12 m
    avenue and the cordon line), Bellmore (y −140).
- **Alleys and service passages:** Tanner's Lane (to a hidden courtyard), Cooper's Row, Grange Passage
  and Wick Passage.
- **Institute Terrace:** a podium at +4.5 m in front of the campus. The Site B emergency stair (Service
  Stair B-4) comes out here. Steps lead down to the avenue.
- **Building data:** every building has a footprint, a number of floors (1–12), a facade style, a ground-floor use, the
  side it faces, its features (cornices, string courses, fire escapes), a damage level, and whether it
  can be entered (`access` plus a stated reason when it is sealed).
- **Facade styles:**
  - mixes: 13 styles in total, from brick, painted brick, plaster and precast to concrete tile and factory brick;
  - ground floors: 94 shops, 40 residential lobbies and 35 offices, plus unique uses (café, bank, hotel, clinic).
- **Detail tiers:** 13 hero buildings (real recessed windows, shopfronts, signs, fire escapes), 63 mid
  buildings and 106 far buildings (texture-atlas windows). The skyline uses distant towers, some broken or
  smoking.

### Landmarks

| Landmark | Kind | Where | Phase |
|---|---|---|---|
| Service Stair B-4 | Exit from Chapter 1 | Terrace, (−6, 128.5) | **C2-1** |
| QZ Northgate, Gate 3 | Military checkpoint (overrun, gate chained) | Kessler × Halden | **C2-1** |
| Marlow Street triage station | Medical station | (6, 36) | **C2-1** |
| Northgate Pharmacy | Pharmacy | W4 | C2-2 |
| Calder Fresh Market | Supermarket | E3 | C2-2 |
| Northgate Precinct | Police station | E4 | C2-2 |
| Northgate Primary School | School | SCH | C2-2 |
| Marlow Street Car Park | Underground parking (2 levels) | CP | C2-2 |
| **Northgate Station (Line 1)** | **Subway entrance, the Chapter 2 objective** | STN, (71, −66) | C2-2 |
| Ashcombe Mansions roof, Marrow Building roof | Rooftop access (fire escape, internal stair) | W6, E2 | C2-2 |
| Tessaly rooftop camp, Arden courtyard, Brightwash basement, car park level −2 | Hidden areas | E5, Tanner's Lane, W3, CP | C2-2 |

## 3. The C2-1 playable slice

The slice covers the terrace, the steps, and Kessler Avenue from the terrace down to Gate 3: about 24 × 160 m,
plus the 80 × 22 m terrace. Every edge of the slice is a physical obstacle that makes sense where it stands:

| Edge | What closes it |
|---|---|
| Marlow Street west | A burnt-out bus jammed across the road, with wreckage behind it |
| Marlow Street east | A military barrier line with a chain-link fence |
| Tanner's Lane | A locked chain-link gate |
| Cooper's Row | A skip and a collapsed fire escape |
| South | QZ Gate 3: a chained gate, fence and barriers (the way past it is C2-2) |

The objective is to reach the subway entrance. From the slice, the way is south past Gate 3 and then east
along Halden Street to Northgate Station. That route opens in C2-2.

## 4. Build and expansion

- **Builder:** `build_city.py` builds every building from the plan. It produces:
  - geometry merged per 50 m cell, one object per cell and material group, so the runtime can cull and
    stream by cell;
  - a separate alpha-tested set (fences, foliage, signs);
  - colliders (one per building and per street obstacle);
  - the playable rectangles;
  - markers for the cinematic, the triggers and the infected spawns.
- **Runtime:** loads `city.glb` and `city_alpha.glb`. It culls by cell and distance, instances props with LOD
  copies (`content/props/lod`), and builds the route grid from the playable rectangles minus every collider
  footprint at body height.
- **Expansion:**
  - a new district is a new plan file and cell set;
  - Northgate's edge streets (Fenwick, Corran, Bellmore and Halden) are the seams;
  - the later milestones (C2-2 to C2-5) only change phases inside this plan: they open blocked edges, add
    interiors and raise detail tiers.

| Milestone | Scope |
|---|---|
| C2-1 | Master plan, surface exit cinematic, first playable street (terrace + Kessler Avenue to Gate 3) |
| C2-2 | District architecture, side streets and alleys, 6+ interiors, subway entrance |
| C2-3 | Environment assets, lighting, atmosphere, destruction; far blocks detailed |
| C2-4 | Infected population, exploration and resources, narrative and horror events |
| C2-5 | Integration, optimisation, regression, showcase |
