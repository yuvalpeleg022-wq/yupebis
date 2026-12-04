#!/usr/bin/env python3
"""Facade openings per house (asset frame: front = -Y, x across, z up), measured on the 1 m front-grid elevations
(docs/evidence/houses_front_grid_{a,b}.jpg, produced by tools/qa/front_grid.py).

Boxes are the glass / door leaf in sheet pixels (x0, y0, x1, y1); each sheet tile is 640 px and maps to asset
metres with the same transform front_grid.py used (ortho scale = 1.08 * max(width, height), centred on the bounds).
Writes content/game/street/facades.json. `door: null` marks a house whose model has no visible front door (defect).
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
R = 640
B = {  # bounds -> (size, cx, cz) from the glb (same numbers front_grid.py computed)
    "house_01_craftsman": (9.67, 0, 4.25), "house_02_colonial": (12.2, 0, 4.5), "house_03_brick_ranch": (12.96, 0, 2.8),
    "house_04_split_level": (12.25, 0, 3.5), "house_05_cape_cod": (10.06, 0, 3.8), "house_06_tudor": (9.94, 0, 4.6),
    "house_07_dutch_colonial": (12.45, 0, 4.3), "house_08_mid_century": (8.51, 0, 3.2), "house_09_foursquare": (10.8, 0, 5.0),
    "house_10_victorian_cottage": (8.86, 0, 4.1), "house_11_saltbox": (12.33, 0, 4.3), "house_12_protagonist": (10.23, 0, 4.2)}
TILE = {"house_01_craftsman": (0, 0), "house_02_colonial": (640, 0), "house_03_brick_ranch": (1280, 0),
        "house_04_split_level": (0, 640), "house_05_cape_cod": (640, 640), "house_06_tudor": (1280, 640),
        "house_07_dutch_colonial": (0, 0), "house_08_mid_century": (640, 0), "house_09_foursquare": (1280, 0),
        "house_10_victorian_cottage": (0, 640), "house_11_saltbox": (640, 640), "house_12_protagonist": (1280, 640)}
M = {
    "house_01_craftsman": dict(door=None, porch_x=(255, 330),
        win=[(183, 195, 240, 298), (328, 195, 378, 298), (130, 418, 218, 528), (388, 418, 492, 528)]),
    "house_02_colonial": dict(door=(935, 418, 985, 528),
        win=[(745, 280, 778, 345), (815, 280, 852, 345), (942, 280, 978, 345), (1068, 280, 1102, 345), (1140, 280, 1176, 345),
             (745, 415, 778, 490), (815, 415, 852, 490), (1068, 415, 1102, 490), (1140, 415, 1176, 490)]),
    "house_03_brick_ranch": dict(door=(1575, 312, 1640, 440), win=[(1375, 315, 1500, 380)], garage=(1688, 318, 1842, 450)),
    "house_04_split_level": dict(door=None, porch_x=(395, 425), garage=(75, 1030, 218, 1140),
        win=[(275, 885, 375, 925), (455, 885, 550, 925), (272, 1018, 350, 1075), (462, 1018, 550, 1075)]),
    "house_05_cape_cod": dict(door=(1050, 1030, 1095, 1185),
        win=[(810, 855, 865, 935), (1035, 855, 1090, 935), (760, 1030, 835, 1120), (865, 1030, 920, 1120), (1135, 1035, 1180, 1095)]),
    "house_06_tudor": dict(door=(1570, 1110, 1630, 1235),
        win=[(1410, 945, 1475, 1015), (1580, 935, 1620, 1000), (1695, 940, 1775, 1015), (1400, 1110, 1485, 1185), (1700, 1110, 1785, 1185)]),
    "house_07_dutch_colonial": dict(door=(255, 400, 292, 500), win=[(218, 258, 268, 318), (400, 258, 445, 318), (395, 400, 485, 470)]),
    "house_08_mid_century": dict(door=(772, 355, 830, 475), win=[(918, 205, 1005, 260), (940, 355, 1140, 445)]),
    "house_09_foursquare": dict(door=(1582, 460, 1618, 580),
        win=[(1550, 170, 1650, 215), (1450, 290, 1500, 360), (1705, 290, 1750, 360), (1420, 462, 1505, 535), (1700, 462, 1785, 535)]),
    "house_10_victorian_cottage": dict(door=(193, 1085, 248, 1215), win=[(298, 880, 342, 985), (398, 1060, 445, 1180)]),
    "house_11_saltbox": dict(door=(935, 1060, 990, 1170),
        win=[(757, 1062, 790, 1118), (835, 1062, 868, 1118), (1055, 1062, 1090, 1118), (1132, 1062, 1165, 1118)]),
    "house_12_protagonist": dict(door=(1420, 1065, 1470, 1180),
        win=[(1420, 890, 1455, 960), (1578, 890, 1612, 960), (1757, 890, 1795, 960), (1555, 1060, 1625, 1150)],
        garage=(1710, 1090, 1845, 1205)),
}


def box(nm, b):
    size, cx, cz = B[nm]
    ox, oy = TILE[nm]
    x0, x1 = ((b[0] - ox) / R - 0.5) * size + cx, ((b[2] - ox) / R - 0.5) * size + cx
    z1, z0 = cz + (0.5 - (b[1] - oy) / R) * size, cz + (0.5 - (b[3] - oy) / R) * size
    return {"x": round((x0 + x1) / 2, 2), "z": round((z0 + z1) / 2, 2), "w": round(x1 - x0, 2), "h": round(z1 - z0, 2)}


out = {}
for nm, m in M.items():
    d = box(nm, m["door"]) if m["door"] else None
    if d is None:
        px = m["porch_x"]
        x = box(nm, (px[0], 0, px[1], 10))["x"]
    else:
        x = d["x"]
    wins = [box(nm, w) for w in m["win"]]
    ground = min(w["z"] for w in wins)
    for w in wins:
        w["floor"] = "upstairs" if w["z"] > ground + 1.6 else "downstairs"
    out[nm] = {"door": d, "door_x": x, "windows": wins, "garage": box(nm, m["garage"]) if m.get("garage") else None}
p = ROOT / "content/game/street/facades.json"
p.write_text(json.dumps(out, indent=1))
print("@@JSON@@" + json.dumps({"ok": True, "houses": len(out), "no_door": [k for k, v in out.items() if not v["door"]]}))
