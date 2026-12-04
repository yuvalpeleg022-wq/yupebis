# Chapter 2 backlog: known limitations after C2-1

These are open items found while building and testing C2-1. None of them blocks the playable slice. Each one
names the milestone it belongs to.

## Street infected (`tools/blender/human/street_infected.py`)

- There are four variants, all derived from the two lead characters' CC0 MakeHuman bodies: geometry and rig
  are blended, and clothing and skin are re-painted.
  - **Fixed after C2-1 review:** each variant now has its own face (a 3D AI Studio head scan per variant,
    baked onto the shared head UVs by `tools/blender/human/street_heads.py`), so the four no longer read as
    relatives. Evidence: `media/screenshots/c2_faces/street_faces_before_after.jpg`.
  - The head *shape* is still the blended lead head; only the maps (albedo, normal, ORM) are per variant.
    Up close, the jaw and skull outline is the same family of shapes.
  - Hair is the scan's hair baked flat onto the scalp and smoothed (no hair cards). It reads as hair at
    street distances, but is clearly a painted cap in a close-up.
  - Eyes are the shared procedural eyes. The irises are too bright in daylight close-ups.
  - Shoes are painted onto the foot geometry.
  - **Plan (C2-4):** more base bodies, head shape fitted to each scan, hair cards on the near LOD, infected
    eyes (bloodshot, dull iris), real footwear meshes.
- **Fixed after C2-1 review:** the near (full-detail) LOD of every street infected stood in its rest pose.
  Panda3D's merged LOD bundles drove only the far copy's joints under GPU skinning. Each LOD now has its own
  bundle (`Actor(mergeLODBundles=False)`). `test_chapter2_street_slice` asserts that a chasing infected's hand
  moves (51 cm over 1 s; 0.0 cm with the old setting).
- Clothing is the body texture re-coloured. There is no separate garment geometry: no jackets, no torn
  hems. **(C2-3/C2-4)**
- The animation set is the Chapter 1 infected clips (walk/run/attack/stagger/search/idle, kneel). Street
  infected have no climbing, vaulting or "feeding" poses. **(C2-4)**

## AI (`game/ai/street.py`)

- The "beyond" group (behind the Marlow blockers) only claws at the fence. It never re-routes around the
  blockers, because the routes do not exist until C2-2.
- No horde behaviour: no flocking, no shared memory beyond the 9 m group alert, no climbing. This is by
  design: "Do not implement the complete advanced horde AI yet" (directive 05). **(C2-4)**
- Without a weapon, one chaser cannot be outwalked (2.75 m/s against 2.3 m/s). The player has to sprint,
  which is loud and draws others in, or shove (stamina). This is the intended pressure, but balance is
  not final. **(C2-4)**

## Environment

- The stairwell interior (Service Stair B-4) uses flat painted materials, with no blockwork texture.
  It is lit only by the failing fitting and the exit sign, which is intentionally dark. **(C2-3)**
- The Poly Haven payphone model (`korean_public_payphone_01`, CC0) has a small operator mark on its
  instruction label. It is not readable at in-game distances, but it should be painted out to keep the
  city brand-free. **(C2-3)**
- Every building in the slice is sealed (each has a reason recorded in the plan). Interiors are C2-2.
- Far blocks (C2-3 phase) use atlas windows on simple massing.

## Engine / memory

- **Chapter 1 → Chapter 2 hand-off memory (measured):**
  - the facility is released before the city loads: Python objects and the scene graph are freed, and
    Panda3D's model and texture pools are garbage-collected;
  - the process's resident memory still does not shrink. Peak RSS during the hand-off is 3.4 GB, against
    1.9 GB when Chapter 2 is started directly; after the hand-off it is 2.4 GB;
  - **Plan (C2-5):** load the city in a fresh process behind the white frame, or find what still holds
    the facility's buffers.
- All measurements so far are software rendering (llvmpipe). No GPU measurement exists yet.

## Test bot

- The street route (`--bot-route c2_street`) crouches along the east pavement and sprints only when
  something is chasing it.
- Its waypoint steering can still clip obstacle corners (stretchers, poles), which triggers a back-off and a
  re-plan. These are bot-only problems, not player problems.
