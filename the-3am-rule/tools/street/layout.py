#!/usr/bin/env python3
"""Hand-authored street plan -> content/game/street/layout.json (plain Python, no bpy).

    python3 -I tools/street/layout.py

Elm Hollow Lane: one 182 m residential block running along +X. Cross-section (y, metres from the road axis):
  road 0..4.0 (crowned), curb 4.0..4.15 (15 cm high), planting strip 4.15..5.9, sidewalk 5.9..7.4,
  property line 7.4. North lots (y > 0) face -Y, south lots face +Y.
Every lot is individually specified: frontage, setback, house, driveway side, garden style, fence, trees,
porch light, lit windows, parked car, bins, signs of life. Nothing is placed by a repeating rule; the small
random offsets (seeded) only break alignment the way real occupants do.
"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
rnd = random.Random(31337)

ROAD, CURB, STRIP, WALK = 4.0, 4.15, 5.9, 7.4
LENGTH = 182.0

# side, frontage, setback (property line -> facade), house, house number, driveway side (+1 = toward +X),
# garden, extras. Numbers: odd on the north side, even on the south, rising with X (US convention).
LOTS = [
    # north side
    ("N", 27.0, 9.5, "house_02_colonial", 1101, +1, "formal", {"fence": "picket", "trees": 1, "car": "sedan_drive", "lit": ["upstairs"], "bins": 2, "porch_light": True}),
    ("N", 31.0, 11.0, "house_04_split_level", 1103, -1, "overgrown", {"trees": 2, "car": "suv_drive", "lit": [], "bins": 1, "toys": True}),
    ("N", 24.0, 8.0, "house_10_victorian_cottage", 1105, +1, "cottage", {"fence": "picket", "trees": 1, "lit": ["downstairs"], "porch_light": True, "watcher": True}),
    ("N", 33.0, 12.0, "house_08_mid_century", 1107, -1, "gravel", {"trees": 1, "car": "sedan_street", "lit": [], "bins": 2}),
    ("N", 28.0, 9.0, "house_01_craftsman", 1109, +1, "lawn", {"trees": 2, "car": "suv_street", "lit": ["downstairs"], "porch_light": True}),
    ("N", 29.0, 10.0, "house_07_dutch_colonial", 1111, -1, "formal", {"trees": 1, "lit": [], "bins": 1, "for_sale": True}),
    # south side
    ("S", 30.0, 10.5, "house_09_foursquare", 1100, -1, "lawn", {"trees": 2, "car": "sedan_drive", "lit": ["upstairs"], "porch_light": True, "bins": 2}),
    ("S", 25.0, 8.5, "house_05_cape_cod", 1102, +1, "cottage", {"fence": "picket", "trees": 1, "lit": [], "bins": 1}),
    ("S", 28.0, 9.0, "house_12_protagonist", 1104, -1, "neglected", {"trees": 1, "lit": [], "protagonist": True, "door_ajar": True, "porch_light": True}),
    ("S", 32.0, 11.5, "house_03_brick_ranch", 1106, +1, "lawn", {"trees": 2, "car": "suv_drive", "lit": ["downstairs"], "porch_light": True, "bins": 2}),
    ("S", 26.0, 9.5, "house_06_tudor", 1108, -1, "formal", {"fence": "hedge", "trees": 1, "lit": ["upstairs"], "car": "sedan_street"}),
    ("S", 29.0, 10.0, "house_11_saltbox", 1110, +1, "overgrown", {"trees": 2, "lit": [], "bins": 1, "toys": False}),
]


def house_dims(name):
    p = ROOT / f"content/game/{name}/{name}_refine.json"
    if p.exists():
        d = json.loads(p.read_text())["post_inspection"]["dims"]
        return float(d[0]), float(d[1]), float(d[2])
    return 10.0, 9.0, 8.0                      # not refined yet: nominal footprint


FACADES = json.loads((ROOT / "content/game/street/facades.json").read_text())


def main():
    lots = []
    for side in ("N", "S"):
        x = 0.0
        for s, frontage, setback, house, num, drive, garden, extra in LOTS:
            if s != side:
                continue
            sg = 1 if s == "N" else -1
            w, d, h = house_dims(house)
            cx = x + frontage / 2 + rnd.uniform(-0.8, 0.8)
            # house sits off-centre away from the driveway, leaving it ~3.4 m + margin; a house with an attached
            # garage stays centred and the driveway runs to the garage door instead (asset frame -> world: S is mirrored)
            fac = FACADES[house]
            mirror = 1 if s == "N" else -1
            shift = drive * min(3.0, max(0.0, (frontage - w) / 2 - 1.2)) * 0.8
            cx_house = cx - (0.0 if fac["garage"] else shift)
            front_y = sg * (WALK + setback)
            hy = front_y + sg * d / 2
            yaw = 0.0 if s == "N" else 180.0          # asset front is -Y
            yaw += rnd.uniform(-1.2, 1.2)             # real houses are never perfectly square to the street
            drive_x = cx_house + drive * (w / 2 + 2.0)
            if fac["garage"]:
                drive_x = cx_house + mirror * fac["garage"]["x"]
            lots.append({
                "side": s, "x0": round(x, 2), "x1": round(x + frontage, 2), "number": num, "house": house,
                "house_pos": [round(cx_house, 2), round(hy, 2), round(rnd.uniform(0.18, 0.42), 3)],
                "house_yaw": round(yaw, 2), "house_dims": [round(w, 2), round(d, 2), round(h, 2)],
                "front_y": round(front_y, 2), "driveway_x": round(drive_x, 2), "driveway_w": round(rnd.uniform(3.0, 3.6), 2),
                "door_x": round(cx_house + mirror * fac["door_x"], 2), "door_modelled": fac["door"] is not None,
                "drive_to_garage": bool(fac["garage"]), "garden": garden, **extra,
            })
            x += frontage
    poles = []        # utility poles on the south planting strip, irregular spans (real spans 30-45 m)
    x = 3.0
    while x < LENGTH:
        poles.append([round(x, 2), round(-(CURB + 0.6) + rnd.uniform(-0.1, 0.1), 2), round(rnd.uniform(-3, 3), 1)])
        x += rnd.uniform(33, 42)
    lights = []       # cobra-head streetlights: on some poles + standalone, staggered across the street
    for i, p in enumerate(poles):
        if i % 2 == 0:
            lights.append({"pos": [p[0], p[1], 0], "side": "S", "on_pole": True})
    for x in (21.0, 62.5, 101.0, 143.5, 176.0):
        lights.append({"pos": [x + rnd.uniform(-2, 2), CURB + 0.55, 0], "side": "N", "on_pole": False})
    drains = [[round(x, 1), sg * (ROAD - 0.25)] for x, sg in ((14, 1), (47, -1), (79, 1), (112, -1), (139, 1), (168, -1))]
    out = {"name": "Elm Hollow Lane", "length": LENGTH, "section": {"road": ROAD, "curb": CURB, "strip": STRIP, "walk": WALK},
           "lots": lots, "poles": poles, "lights": lights, "drains": drains, "seed": 31337}
    dst = ROOT / "content/game/street/layout.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, indent=1))
    print("@@JSON@@" + json.dumps({"ok": True, "lots": len(lots), "poles": len(poles), "lights": len(lights)}))


if __name__ == "__main__":
    main()
