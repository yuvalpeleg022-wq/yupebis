#!/usr/bin/env python3
"""AFTER HUMANITY — Port Calder master plan, district 1: NORTHGATE (Chapter 2, "CITY OF THE DEAD").

    python3 tools/city/northgate_plan.py            # writes content/levels/northgate/plan.json + map

One source of truth for the district: streets, blocks, buildings (with style, height, ground-floor use,
access and the milestone that builds them), landmarks, the C2-1 playable area and the far skyline.
The Blender city builder (tools/blender/city/build_city.py) builds geometry from this file, and the
runtime reads the same file for the district map, objectives and the playable boundary.

Coordinates: metres, X east, Y north, Z up (Panda3D). The district is 400 x 400 m centred on the
Kessler Avenue / Marlow Street crossing area: x -200..200, y -200..200. Street level is z = 0.
All names are fictional (CANON.md section 13).
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "content" / "levels" / "northgate" / "plan.json"
MAP = ROOT / "docs" / "design" / "northgate_master_plan.png"

BOUNDS = (-200.0, -200.0, 200.0, 200.0)

# ----------------------------------------------------------------------------- streets
# corridor = road + both sidewalks.  axis "ns": runs along y at x = c;  "ew": runs along x at y = c
STREETS = [
    dict(id="kessler", name="Kessler Avenue", kind="avenue", axis="ns", c=0.0, road=14.0, walk=5.0,
         span=(-200.0, 112.0), phase="C2-1",
         note="Main north-south avenue from the Institute Steps down to Halden Street and Old Downtown."),
    dict(id="fenwick", name="Fenwick Street", kind="street", axis="ns", c=-110.0, road=9.0, walk=3.5,
         span=(-200.0, 130.0), phase="C2-2"),
    dict(id="corran", name="Corran Street", kind="street", axis="ns", c=105.0, road=9.0, walk=3.5,
         span=(-200.0, 200.0), phase="C2-2", note="Leads north-east toward the Halden quarantine zone."),
    dict(id="marlow", name="Marlow Street", kind="street", axis="ew", c=40.0, road=9.0, walk=3.5,
         span=(-200.0, 200.0), phase="C2-2"),
    dict(id="halden", name="Halden Street", kind="avenue", axis="ew", c=-52.0, road=12.0, walk=4.0,
         span=(-200.0, 200.0), phase="C2-2", note="Military cordon line of QZ Northgate."),
    dict(id="institute_w", name="Institute Road", kind="street", axis="ew", c=121.0, road=9.0, walk=4.5,
         span=(-200.0, -40.0), phase="C2-2", note="Campus perimeter road; meets the terrace."),
    dict(id="institute_e", name="Institute Road", kind="street", axis="ew", c=121.0, road=9.0, walk=4.5,
         span=(40.0, 200.0), phase="C2-2"),
    dict(id="bellmore", name="Bellmore Street", kind="street", axis="ew", c=-140.0, road=9.0, walk=3.5,
         span=(-200.0, 200.0), phase="C2-2"),
    # alleys (no sidewalks)
    dict(id="tanners", name="Tanner's Lane", kind="alley", axis="ew", c=74.0, road=4.0, walk=0.0,
         span=(12.0, 97.0), phase="C2-2", note="Behind the Hotel Arden; leads to the hidden courtyard."),
    dict(id="coopers", name="Cooper's Row", kind="alley", axis="ew", c=8.0, road=4.0, walk=0.0,
         span=(-102.0, -12.0), phase="C2-2"),
    dict(id="service_w", name="Grange Passage", kind="alley", axis="ns", c=-58.0, road=4.0, walk=0.0,
         span=(-42.0, 32.0), phase="C2-2"),
    dict(id="service_e", name="Wick Passage", kind="alley", axis="ns", c=58.0, road=4.0, walk=0.0,
         span=(-42.0, 32.0), phase="C2-2"),
]


def corridor(s):
    h = s["road"] / 2 + s["walk"]
    return (s["c"] - h, s["c"] + h)


# ----------------------------------------------------------------------------- buildings
# style keys map to facade materials in the builder (tools/blender/city/build_city.py, STYLES)
# detail: hero = full facade modelling (street the player walks), mid = modelled windows, no props,
#         far = massing with inset windows only
B = []


def bld(id, name, rect, floors, style, *, ground="residential", sign=None, floor_h=3.2, ground_h=4.2,
        detail="hero", phase="C2-1", access="sealed", reason="", landmark=None, roof="flat",
        features=(), damage=(), front="E", **extra):
    B.append(dict(id=id, name=name, rect=list(rect), floors=floors, style=style, ground=ground, sign=sign,
                  floor_h=floor_h, ground_h=ground_h, detail=detail, phase=phase, access=access,
                  reason=reason, landmark=landmark, roof=roof, features=list(features), damage=list(damage),
                  front=front, **extra))


# --- Kessler Avenue, west side (fronts face east, x = -12) -------------------------------------
bld("W1", "Calloway Building", (-34, 96, -12, 112), 5, "brick_red", ground="cafe", sign="LAMPLIGHT CAFE",
    reason="Shutters down and chained; the café door is barricaded from inside with tables.",
    features=["cornice", "string_course", "fire_escape_s"], damage=["broken_windows:0.25"])
bld("W2", "Linden Court Apartments", (-36, 78, -12, 96), 6, "plaster_grey", ground="residential_lobby",
    sign="LINDEN COURT", reason="Lobby door blocked by a collapsed ceiling inside (visible through the glass).",
    features=["balconies", "cornice"], damage=["broken_windows:0.35", "soot:4"])
bld("W3", "Corlett House", (-32, 64, -12, 78), 4, "brick_dark", ground="shop", sign="BRIGHTWASH LAUNDRY",
    access="C2-2", reason="Laundromat interior and basement are a C2-2 interior.",
    features=["cornice", "ac_units"], damage=["broken_windows:0.2"])
bld("W4", "Northgate Pharmacy", (-34, 48, -12, 64), 3, "plaster_beige", ground="pharmacy",
    sign="NORTHGATE PHARMACY", access="C2-2", landmark="pharmacy",
    reason="Front grille torn half open; interior is a C2-2 space.",
    features=["cornice", "corner_entrance", "green_cross"], damage=["broken_windows:0.4", "looted"])
bld("W5", "Vesey Trust Building", (-38, 10, -12, 32), 7, "concrete_tile", ground="bank", sign="VESEY TRUST",
    floor_h=3.5, reason="Bank vestibule sealed by a security shutter that dropped when the power failed.",
    features=["pilasters", "cornice"], damage=["broken_windows:0.15"])
bld("W6", "Ashcombe Mansions", (-36, -20, -12, 6), 5, "brick_red", ground="shop", sign="HOLLIS & SONS HARDWARE",
    access="C2-2", reason="Fire escape to the roof is a C2-2 route; the shop is boarded.",
    features=["fire_escape_e", "cornice", "string_course"], damage=["broken_windows:0.3", "soot:3"])
bld("W7", "Pell Building", (-34, -42, -12, -20), 4, "factory_brick", ground="shop", sign="PELL OPTICIANS",
    reason="Collapsed scaffolding blocks the entrance.",
    features=["cornice", "scaffold"], damage=["broken_windows:0.3"])
# --- Kessler Avenue, east side (fronts face west, x = 12) --------------------------------------
bld("E1", "Hotel Arden", (12, 92, 40, 112), 7, "stone_base_brick", ground="hotel", sign="HOTEL ARDEN",
    front="W", reason="Revolving door jammed by an overturned luggage trolley; the lobby is dark.",
    features=["cornice", "string_course", "canopy"], damage=["broken_windows:0.2"])
bld("E2", "Marrow Building", (12, 78, 36, 92), 4, "plaster_grey", ground="shop", sign="PAGE & QUILL BOOKS",
    front="W", access="C2-2", reason="Interior staircase to the roof is a C2-2 route.",
    features=["cornice", "roof_stair"], damage=["broken_windows:0.3", "soot:2"])
bld("E3", "Calder Fresh Market", (12, 48, 50, 72), 2, "cladding", ground="supermarket",
    sign="CALDER FRESH MARKET", front="W", access="C2-2", landmark="supermarket", floor_h=4.0, ground_h=5.0,
    reason="Shutters jammed half-way; the store is a C2-2 interior.",
    features=["parapet_sign", "trolley_bay"], damage=["broken_windows:0.5", "looted"])
bld("E4", "Northgate Precinct", (12, 10, 44, 32), 3, "stone_block", ground="police", sign="NORTHGATE PRECINCT",
    front="W", access="C2-2", landmark="police_station", floor_h=3.6, ground_h=4.4,
    reason="Steel doors locked down; the precinct is a C2-2 interior.",
    features=["cornice", "entrance_steps", "blue_lamp"], damage=["broken_windows:0.2", "bullet_marks"])
bld("E5", "Tessaly Apartments", (12, -18, 40, 6), 6, "brick_red", ground="residential_lobby",
    sign="TESSALY", front="W", reason="Lobby gate locked; the rooftop camp is a C2-2 hidden area.",
    features=["balconies", "cornice"], damage=["broken_windows:0.35"])
bld("E6", "Ormond Clinic", (12, -42, 38, -18), 5, "precast", ground="clinic", sign="ORMOND WALK-IN CLINIC",
    front="W", reason="Upper floors burnt out; the stairwell collapsed. Smoke still drifts from the fourth floor.",
    features=["cornice"], damage=["broken_windows:0.55", "soot:3", "soot:4", "burning:4"])

# --- Marlow / Halden frontage and inner blocks (mid detail, C2-2 playable) -----------------------
rng = random.Random(41)
_mid_styles = ["brick_red", "brick_dark", "plaster_grey", "plaster_beige", "factory_brick", "concrete_tile",
               "precast", "painted_brick"]


def fill_block(prefix, x0, y0, x1, y1, front, detail, phase, depth=(14, 22), width=(14, 26), floors=(3, 7)):
    """Row of buildings along one block edge, facing `front` (N/S/E/W)."""
    out = []
    horizontal = front in ("N", "S")
    a0, a1 = (x0, x1) if horizontal else (y0, y1)
    a = a0
    i = 0

    def blocked(r):
        for s in STREETS:
            lo, hi = corridor(s)
            s0, s1 = s["span"]
            sr = (lo, s0, hi, s1) if s["axis"] == "ns" else (s0, lo, s1, hi)
            if r[0] < sr[2] - 0.05 and sr[0] < r[2] - 0.05 and r[1] < sr[3] - 0.05 and sr[1] < r[3] - 0.05:
                return True
        for b in B:
            q = b["rect"]
            if r[0] < q[2] - 0.05 and q[0] < r[2] - 0.05 and r[1] < q[3] - 0.05 and q[1] < r[3] - 0.05:
                return True
        return False

    while a1 - a > 8:
        w = min(rng.uniform(*width), a1 - a)
        if a1 - a - w < 8:
            w = a1 - a
        d = rng.uniform(*depth)
        if horizontal:
            r = (a, y1 - d, a + w, y1) if front == "N" else (a, y0, a + w, y0 + d)
        else:
            r = (x1 - d, a, x1, a + w) if front == "E" else (x0, a, x0 + d, a + w)
        # shrink until clear of streets / alleys / existing buildings, else step past the obstacle
        while w >= 8 and blocked(r):
            w -= 1.0
            if horizontal:
                r = (a, r[1], a + w, r[3])
            else:
                r = (r[0], a, r[2], a + w)
        if w < 8:
            a += 1.0
            continue
        i += 1
        bid = f"{prefix}{i}"
        bld(bid, f"Block {prefix} {i}", tuple(round(v, 1) for v in r), rng.randint(*floors),
            rng.choice(_mid_styles), ground=rng.choice(["shop", "residential_lobby", "shop", "office"]),
            detail=detail, phase=phase, front=front, reason="",
            damage=[f"broken_windows:{rng.uniform(0.15, 0.5):.2f}"])
        out.append(bid)
        a += w
    return out


bld("CP", "Marlow Street Car Park", (-100, 14, -64, 32), 2, "precast", ground="car_park",
    sign="CAR PARK", detail="mid", phase="C2-2", access="C2-2", landmark="underground_parking", front="N",
    floor_h=3.0, ground_h=3.0, reason="Ramp down to two underground levels; C2-2.")
# behind the hero frontage (west: x -102..-40 ; east: 44..97), one row facing the service passages
# south of Halden Street
bld("SCH", "Northgate Primary School", (-100, -128, -40, -70), 3, "brick_dark", ground="school",
    sign="NORTHGATE PRIMARY SCHOOL", detail="mid", phase="C2-2", access="C2-2", landmark="school", front="N",
    floor_h=3.8, ground_h=3.8, reason="Abandoned school (evacuation centre that failed); C2-2 interior.")
bld("STN", "Northgate Station (Line 1)", (58, -84, 84, -66), 1, "station", ground="subway",
    sign="NORTHGATE STATION", detail="mid", phase="C2-2", access="objective", landmark="subway_entrance",
    front="N", floor_h=4.5, ground_h=4.5, reason="Subway entrance: the Chapter 2 objective (sealed in 2040-08).")
# Perimeter blocks: every block edge that faces a street or passage gets a row of buildings facing it,
# leaving rear courtyards inside the block (the shrink logic in fill_block keeps rows off streets,
# passages and the buildings already placed, including the hero frontage and the landmarks).
BLOCKS = [
    # id, rect (x0, y0, x1, y1), sides facing streets, detail, phase, floors
    ("NW", (-102, 48, -12, 112), "NWS", "mid", "C2-2", (4, 7)),
    ("NE1", (12, 76, 97, 112), "NES", "mid", "C2-2", (4, 7)),
    ("NE2", (12, 48, 97, 72), "NES", "mid", "C2-2", (3, 6)),
    ("WM1", (-102, 10, -60, 32), "NWES", "mid", "C2-2", (3, 6)),
    ("WM2", (-56, 10, -12, 32), "NWS", "mid", "C2-2", (3, 6)),
    ("WM3", (-102, -42, -60, 6), "NWES", "mid", "C2-2", (3, 6)),
    ("WM4", (-56, -42, -12, 6), "NWS", "mid", "C2-2", (3, 6)),
    ("EM1", (12, -42, 56, 32), "NES", "mid", "C2-2", (3, 7)),
    ("EM2", (60, -42, 97, 32), "NWES", "mid", "C2-2", (3, 7)),
    ("SW", (-102, -132, -12, -62), "NWES", "mid", "C2-2", (3, 6)),
    ("SE", (12, -132, 97, -62), "NWES", "mid", "C2-2", (3, 6)),
    ("SSW", (-102, -200, -12, -148), "NWE", "far", "C2-3", (4, 9)),
    ("SSE", (12, -200, 97, -148), "NWE", "far", "C2-3", (4, 9)),
    ("FW1", (-200, 48, -118, 112), "NES", "far", "C2-3", (4, 9)),
    ("FW2", (-200, -42, -118, 32), "NES", "far", "C2-3", (4, 9)),
    ("FW3", (-200, -132, -118, -62), "NES", "far", "C2-3", (4, 9)),
    ("FW4", (-200, -200, -118, -148), "NE", "far", "C2-3", (4, 9)),
    ("FW5", (-200, 130, -118, 200), "ES", "far", "C2-3", (4, 9)),
    ("FE1", (113, 130, 200, 200), "WS", "far", "C2-3", (4, 9)),
    ("FE2", (113, 48, 200, 112), "NWS", "far", "C2-3", (4, 9)),
    ("FE3", (113, -42, 200, 32), "NWS", "far", "C2-3", (4, 9)),
    ("FE4", (113, -132, 200, -62), "NWS", "far", "C2-3", (4, 9)),
    ("FE5", (113, -200, 200, -148), "NW", "far", "C2-3", (4, 9)),
    ("NEE", (70, 130, 97, 200), "ES", "far", "C2-3", (4, 7)),
]
for bid, (bx0, by0, bx1, by1), sides, det, ph, fl in BLOCKS:
    dep = (12, 20) if det == "mid" else (16, 26)
    for side in sides:
        fill_block(f"{bid}{side}", bx0, by0, bx1, by1, side, det, ph, depth=dep, floors=fl)

# --- Calder Institute, Northgate campus (north of the terrace) ---------------------------------
bld("CI1", "Calder Institute - Lister Hall", (-60, 140, -10, 178), 9, "institute", ground="institute",
    detail="mid", phase="C2-1", access="sealed", front="S", floor_h=3.8, ground_h=5.0,
    reason="Institute campus sealed by the military (QZ Northgate); doors welded.")
bld("CI2", "Calder Institute - Genesis Wing", (6, 146, 64, 186), 12, "institute", ground="institute",
    detail="mid", phase="C2-1", access="sealed", front="S", floor_h=3.8, ground_h=5.0,
    reason="Sealed. The Genesis core is a Chapter 6 location.")
bld("CI3", "Calder Institute - Annex", (-110, 136, -66, 170), 6, "institute", ground="institute",
    detail="far", phase="C2-1", access="sealed", front="S", floor_h=3.8, ground_h=4.5, reason="Sealed.")

# ----------------------------------------------------------------------------- special areas
TERRACE = dict(id="terrace", name="Institute Terrace", rect=[-40.0, 112.0, 40.0, 134.0], z=4.5,
               steps=dict(rect=[-12.0, 104.0, 12.0, 112.0], rise=4.5),
               podium=[-40.0, 112.0, 40.0, 146.0],   # visual podium incl. the fenced campus forecourt
               exit_kiosk=dict(name="Service Stair B-4 (Site B emergency exit)", pos=[-6.0, 128.5, 4.5],
                               door_heading=180.0, size=[5.0, 5.5, 3.4]),
               phase="C2-1", note="Elevated podium in front of the campus; the Site B emergency stair "
                                  "surfaces here. Overlooks Kessler Avenue to the south.")

CHECKPOINT = dict(id="qz_gate3", name="QZ Northgate - Gate 3", rect=[-12.0, -62.0, 12.0, -44.0], phase="C2-1",
                  note="Military quarantine checkpoint across Kessler Avenue at Halden Street: concrete "
                       "barriers, chain-link fence, sandbags, floodlights, a cargo truck and a "
                       "decontamination tent. Overrun; the gate is chained. The way past it is C2-2.")

LANDMARKS = [
    dict(id="exit", name="Service Stair B-4", kind="exit", pos=TERRACE["exit_kiosk"]["pos"], phase="C2-1"),
    dict(id="pharmacy", name="Northgate Pharmacy", kind="pharmacy", building="W4", phase="C2-2"),
    dict(id="supermarket", name="Calder Fresh Market", kind="supermarket", building="E3", phase="C2-2"),
    dict(id="police", name="Northgate Precinct", kind="police_station", building="E4", phase="C2-2"),
    dict(id="school", name="Northgate Primary School", kind="school", building="SCH", phase="C2-2"),
    dict(id="parking", name="Marlow Street Car Park (2 underground levels)", kind="underground_parking",
         building="CP", phase="C2-2"),
    dict(id="subway", name="Northgate Station (Line 1)", kind="subway_entrance", building="STN", pos=[71, -66, 0],
         phase="C2-2", note="Chapter 2 objective."),
    dict(id="checkpoint", name=CHECKPOINT["name"], kind="military_checkpoint", rect=CHECKPOINT["rect"], phase="C2-1"),
    dict(id="triage", name="Marlow Street triage station", kind="medical_station", pos=[6, 36, 0], phase="C2-1"),
    dict(id="roof_w6", name="Ashcombe Mansions roof (fire escape)", kind="rooftop_access", building="W6", phase="C2-2"),
    dict(id="roof_e2", name="Marrow Building roof (internal stair)", kind="rooftop_access", building="E2", phase="C2-2"),
    dict(id="roof_e5", name="Tessaly rooftop camp", kind="hidden_area", building="E5", phase="C2-2"),
    dict(id="courtyard", name="Arden courtyard (via Tanner's Lane)", kind="hidden_area", pos=[48, 84, 0], phase="C2-2"),
    dict(id="laundry_basement", name="Brightwash basement", kind="hidden_area", building="W3", phase="C2-2"),
    dict(id="carpark_b2", name="Car park level -2 maintenance room", kind="hidden_area", building="CP", phase="C2-2"),
]

# The C2-1 playable area: the terrace, the steps and Kessler Avenue from the steps to the checkpoint,
# between the building fronts.  Side streets are closed off with believable blockers (listed below).
PLAYABLE_C2_1 = dict(rects=[[-40.0, 112.0, 40.0, 134.0],      # terrace
                            [-12.0, 104.0, 12.0, 112.0],      # steps (between the Calloway and Arden fronts)
                            [-12.0, -44.0, 12.0, 104.0],      # avenue between the fronts
                            [-12.0, 32.0, 12.0, 48.0]],       # Marlow crossing (to the blockers)
                     blockers=[
                         dict(id="marlow_w", rect=[-20.0, 32.0, -12.0, 48.0],
                              why="Marlow Street west: a burnt-out bus jammed across the road, wreckage "
                                  "piled behind it."),
                         dict(id="marlow_e", rect=[12.0, 32.0, 20.0, 48.0],
                              why="Marlow Street east: military barrier line with chain-link fence."),
                         dict(id="tanners", rect=[12.0, 72.0, 15.0, 76.0],
                              why="Tanner's Lane: a locked chain-link gate."),
                         dict(id="coopers", rect=[-15.0, 6.0, -12.0, 10.0],
                              why="Cooper's Row: a skip and a collapsed fire escape."),
                         dict(id="gate3", rect=CHECKPOINT["rect"],
                              why="QZ Gate 3: chained gate, fence and barriers (the way past is C2-2)."),
                     ])

# ----------------------------------------------------------------------------- skyline (Old Downtown)
sky = random.Random(9)
SKYLINE = []
for i in range(46):
    ang = sky.uniform(-70, 70)                     # degrees from due south
    dist = sky.uniform(420, 1500)
    x = math.sin(math.radians(ang)) * dist
    y = -math.cos(math.radians(ang)) * dist - 120
    w = sky.uniform(22, 48)
    d = sky.uniform(22, 48)
    h = sky.uniform(40, 120) * (1.0 + max(0.0, 1.0 - abs(ang) / 40.0) * 1.2)  # taller toward the centre
    broken = sky.random() < 0.38
    SKYLINE.append(dict(id=f"T{i}", pos=[round(x, 1), round(y, 1)], size=[round(w, 1), round(d, 1)],
                        h=round(h, 1), broken=broken, lean=round(sky.uniform(-4, 4), 1) if broken else 0.0,
                        smoke=broken and sky.random() < 0.55))
# a few low ridges to the north / sides (residential suburbs) so the horizon is never empty
for i in range(26):
    ang = sky.uniform(0, 360)
    if -75 < ((ang + 180) % 360 - 180) < 75 and ang > 90:   # skip the downtown sector
        pass
    dist = sky.uniform(330, 700)
    x = math.sin(math.radians(ang)) * dist
    y = math.cos(math.radians(ang)) * dist
    if y < -150 and abs(x) < 600:
        continue
    SKYLINE.append(dict(id=f"S{i}", pos=[round(x, 1), round(y, 1)], size=[round(sky.uniform(30, 70), 1),
                        round(sky.uniform(30, 70), 1)], h=round(sky.uniform(14, 40), 1), broken=False,
                        lean=0.0, smoke=False))

SMOKE = [dict(pos=[t["pos"][0], t["pos"][1], t["h"] * 0.8], scale=round(30 + t["h"] * 0.25, 1))
         for t in SKYLINE if t["smoke"]]
SMOKE += [dict(pos=[24.0, -30.0, 15.5], scale=6.0, local=True),          # Ormond Clinic 4th floor
          dict(pos=[-150.0, 60.0, 4.0], scale=18.0), dict(pos=[150.0, -95.0, 6.0], scale=22.0),
          dict(pos=[-70.0, -175.0, 8.0], scale=20.0)]

# ----------------------------------------------------------------------------- the wider city
CITY = dict(
    name="Port Calder", population_2040=4100000,
    districts=[
        dict(id="northgate", name="Northgate", status="Chapter 2 (this plan)",
             summary="Institute quarter on the northern heights; QZ Northgate cordon."),
        dict(id="old_downtown", name="Old Downtown", status="later chapters",
             summary="Dense towers south of Northgate; the skyline seen from the terrace; Line 1 and 3 hub."),
        dict(id="halden", name="Halden", status="Chapter 3 (QZ Halden)",
             summary="East of Corran Street; first confirmed cases; military quarantine zone."),
        dict(id="harbourside", name="Harbourside / Ferry Terminal", status="Chapter 5 (Lantern)",
             summary="South-east bay shore; Sarah Morgan's Lantern settlement in the Ferry Terminal."),
        dict(id="riverside", name="Riverside", status="later",
             summary="Residential terraces west of Fenwick Street, down to the river."),
        dict(id="st_agnes", name="St. Agnes / Calder Hill", status="Chapter 4",
             summary="Hospital district on the hill between Downtown and Riverside."),
        dict(id="docks", name="North Docks & Calder Bridge", status="later",
             summary="Industrial docks and the steel bridges across the bay."),
    ],
    subway=dict(lines=[dict(id="L1", name="Line 1", stations=["Northgate", "Halden Cross", "Downtown Central",
                                                             "Ferry Terminal"]),
                       dict(id="L3", name="Line 3", stations=["Riverside", "Downtown Central", "Calder Hill"])],
                note="Sealed in August 2040. The Choir lives below Halden Cross (Chapter 3)."),
    expansion="Districts are separate plan files and separate cell sets; they load by district and stream by "
              "50 m cells. Northgate's edge streets (Fenwick, Corran, Bellmore, Halden) are the seams.",
)

MILESTONES = {
    "C2-1": "Master plan, surface exit cinematic, first playable street (terrace + Kessler Avenue to Gate 3).",
    "C2-2": "District architecture, side streets and alleys, 6+ interiors (pharmacy, supermarket, police, "
            "school, car park, laundromat), subway entrance.",
    "C2-3": "Environment assets, lighting, atmosphere, destruction across the district; far blocks detailed.",
    "C2-4": "Infected population, exploration and resources, Chapter 2 narrative and horror events.",
    "C2-5": "Integration, optimisation, regression, showcase.",
}


def build_plan():
    return dict(
        district="northgate", city=CITY, bounds=list(BOUNDS), cell=50.0, ground_z=0.0,
        streets=[dict(s, corridor=list(corridor(s))) for s in STREETS],
        buildings=B, terrace=TERRACE, checkpoint=CHECKPOINT, landmarks=LANDMARKS,
        playable={"C2-1": PLAYABLE_C2_1}, skyline=SKYLINE, smoke=SMOKE, milestones=MILESTONES,
        objective=dict(id="reach_subway", text="Reach the subway entrance.", target="subway"),
    )


# ----------------------------------------------------------------------------- validation
def validate(plan) -> list[str]:
    """Coherence checks: buildings inside the district, never on a street corridor, never overlapping."""
    errs = []
    x0, y0, x1, y1 = plan["bounds"]
    bl = plan["buildings"]

    def overlap(a, b, m=0.05):
        return a[0] < b[2] - m and b[0] < a[2] - m and a[1] < b[3] - m and b[1] < a[3] - m

    for b in bl:
        r = b["rect"]
        if b["id"].startswith("CI"):
            continue
        if r[0] < x0 - 0.01 or r[2] > x1 + 0.01 or r[1] < y0 - 0.01 or r[3] > y1 + 0.01:
            errs.append(f"{b['id']} outside district")
        if r[2] - r[0] < 5 or r[3] - r[1] < 5:
            errs.append(f"{b['id']} too small {r}")
        for s in plan["streets"]:
            lo, hi = s["corridor"]
            a0, a1 = s["span"]
            sr = [lo, a0, hi, a1] if s["axis"] == "ns" else [a0, lo, a1, hi]
            if overlap(r, sr):
                errs.append(f"{b['id']} on street {s['id']}")
    for i, a in enumerate(bl):
        for b in bl[i + 1:]:
            if overlap(a["rect"], b["rect"]):
                errs.append(f"{a['id']} overlaps {b['id']}")
    kinds = {lm["kind"] for lm in plan["landmarks"]}
    for need in ("pharmacy", "supermarket", "police_station", "school", "underground_parking",
                 "subway_entrance", "military_checkpoint", "rooftop_access", "hidden_area"):
        if need not in kinds:
            errs.append(f"missing landmark {need}")
    return errs


# ----------------------------------------------------------------------------- map
def render_map(plan, path: Path):
    from PIL import Image, ImageDraw, ImageFont
    S = 3                                   # px per metre
    pad = 70
    W = int(400 * S + pad * 2)
    H = int(400 * S + pad * 2 + 150)
    img = Image.new("RGB", (W, H), (22, 24, 27))
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", 13)
        fs = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", 10)
        fb = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf", 22)
    except OSError:
        f = fs = fb = ImageFont.load_default()

    def P(x, y):
        return (pad + (x + 200) * S, pad + (200 - y) * S)

    def rect(r, **kw):
        a = P(r[0], r[3])
        b = P(r[2], r[1])
        d.rectangle([a, b], **kw)

    rect(plan["bounds"], fill=(48, 50, 52))
    for s in plan["streets"]:
        lo, hi = s["corridor"]
        a0, a1 = s["span"]
        r = [lo, a0, hi, a1] if s["axis"] == "ns" else [a0, lo, a1, hi]
        r = [max(-200, r[0]), max(-200, r[1]), min(200, r[2]), min(200, r[3])]
        rect(r, fill=(92, 94, 96))
        if s["road"] and s["walk"]:
            rr = [s["c"] - s["road"] / 2, a0, s["c"] + s["road"] / 2, a1] if s["axis"] == "ns" else \
                 [a0, s["c"] - s["road"] / 2, a1, s["c"] + s["road"] / 2]
            rr = [max(-200, rr[0]), max(-200, rr[1]), min(200, rr[2]), min(200, rr[3])]
            rect(rr, fill=(62, 64, 67))
    rect(plan["terrace"]["rect"], fill=(120, 118, 112))
    rect(plan["terrace"]["steps"]["rect"], fill=(140, 138, 130))
    colors = {"C2-1": (196, 160, 98), "C2-2": (128, 140, 160), "C2-3": (98, 102, 110)}
    for b in plan["buildings"]:
        c = colors.get(b["phase"], (100, 100, 100))
        if b.get("landmark"):
            c = (190, 96, 82)
        rect(b["rect"], fill=c, outline=(20, 20, 20))
        if b["detail"] in ("hero",) or b.get("landmark"):
            cx = (b["rect"][0] + b["rect"][2]) / 2
            cy = (b["rect"][1] + b["rect"][3]) / 2
            d.text(P(cx, cy), b["id"], fill=(20, 20, 20), font=fs, anchor="mm")
    rect(plan["checkpoint"]["rect"], outline=(230, 70, 60), width=3)
    for r in plan["playable"]["C2-1"]["rects"]:
        rect(r, outline=(250, 220, 120), width=2)
    for bk in plan["playable"]["C2-1"]["blockers"]:
        rect(bk["rect"], fill=(230, 70, 60))
    k = plan["terrace"]["exit_kiosk"]["pos"]
    d.ellipse([P(k[0] - 3, k[1] + 3), P(k[0] + 3, k[1] - 3)], fill=(255, 255, 255))
    d.text(P(k[0] + 5, k[1] + 2), "EXIT B-4", fill=(255, 255, 255), font=fs)
    sp = [lm for lm in plan["landmarks"] if lm["id"] == "subway"][0]["pos"]
    d.ellipse([P(sp[0] - 3, sp[1] + 3), P(sp[0] + 3, sp[1] - 3)], fill=(110, 200, 255))
    for s in plan["streets"]:
        a0, a1 = s["span"]
        if s["axis"] == "ns":
            ly = -100.0 if a0 < -100 < a1 else (a0 + a1) / 2
            d.text(P(s["c"], ly), s["name"], fill=(235, 235, 235), font=fs, anchor="mm")
        else:
            d.text(P((max(a0, -200) + min(a1, 200)) / 2 + 40, s["c"]), s["name"], fill=(235, 235, 235), font=fs,
                   anchor="mm")
    for sm in plan["smoke"]:
        x, y = sm["pos"][:2]
        if -200 <= x <= 200 and -200 <= y <= 200:
            d.ellipse([P(x - 5, y + 5), P(x + 5, y - 5)], outline=(170, 170, 170), width=2)
    # scale bar + north
    d.line([P(-190, -194), P(-140, -194)], fill=(255, 255, 255), width=3)
    d.text(P(-165, -189), "50 m", fill=(255, 255, 255), font=fs, anchor="mm")
    d.text((pad, 16), "PORT CALDER — NORTHGATE DISTRICT (400 x 400 m)   master plan, Chapter 2", fill=(240, 240, 240),
           font=fb)
    d.text((W - pad - 40, 22), "N ↑", fill=(255, 255, 255), font=fb)
    ly = pad + 400 * S + 20
    items = [((196, 160, 98), "C2-1 built: hero frontage of Kessler Avenue + Institute campus massing"),
             ((128, 140, 160), "C2-2: district architecture, interiors, side streets"),
             ((98, 102, 110), "C2-3: outer blocks"),
             ((190, 96, 82), "Landmarks (pharmacy, supermarket, police, school, car park, subway)"),
             ((250, 220, 120), "C2-1 playable area (outline)"), ((230, 70, 60), "Blockers / QZ Gate 3"),
             ((110, 200, 255), "Northgate Station (objective)")]
    for i, (c, t) in enumerate(items):
        x = pad + (i % 2) * 640
        y = ly + (i // 2) * 24
        d.rectangle([x, y, x + 16, y + 16], fill=c)
        d.text((x + 24, y), t, fill=(230, 230, 230), font=f)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def main():
    plan = build_plan()
    errs = validate(plan)
    for e in errs:
        print("PLAN ERROR:", e)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(plan, indent=1))
    render_map(plan, MAP)
    n = {}
    for b in plan["buildings"]:
        n[b["detail"]] = n.get(b["detail"], 0) + 1
    print(f"[plan] {len(plan['buildings'])} buildings {n}, {len(plan['streets'])} streets, "
          f"{len(plan['skyline'])} skyline towers, {len(errs)} errors -> {OUT}")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
