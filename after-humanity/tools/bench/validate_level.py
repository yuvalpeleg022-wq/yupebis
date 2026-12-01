"""Level validator: doorway clearance, interactable reachability, nav connectivity.

xvfb-run -a python3 tools/bench/validate_level.py
"""
import math
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from panda3d.core import load_prc_file_data, Point3
load_prc_file_data("", "window-type offscreen\nwin-size 320 180\naudio-library-name null\nnotify-level-device fatal")
from direct.showbase.ShowBase import ShowBase
base = ShowBase()
from game.settings import Settings
from game.main import parse_args
from game.core.app import Game
g = Game(base, Settings(), parse_args(["--skip-menu", "--skip-intro", "--no-audio", "--bot"]))
problems = 0
# 1. doorway approach zones must be free of solid props
for d in [d for d in g.level.data["doors"] if d["lock"] != "jammed"]:   # jammed door is blocked by design
    x, y = d["pos"]
    hw = d["width"] / 2
    zone = (x - hw, y - 1.0, x + hw, y + 1.0) if d["wall"] == "x" else (x - 1.0, y - hw, x + 1.0, y + hw)
    for c in g.level.colliders:
        if c["tag"] != "prop":
            continue
        a = math.radians(c["h"])
        ex = abs(c["half"].x * math.cos(a)) + abs(c["half"].y * math.sin(a))
        ey = abs(c["half"].x * math.sin(a)) + abs(c["half"].y * math.cos(a))
        cx, cy = c["center"].x, c["center"].y
        if cx + ex > zone[0] and cx - ex < zone[2] and cy + ey > zone[1] and cy - ey < zone[3] and c["center"].z - c["half"].z < 1.6:
            print(f"DOORWAY BLOCKED {d['id']}: prop collider at ({cx:.2f},{cy:.2f}) ext ({ex:.2f},{ey:.2f})")
            problems += 1
# 2. nav connectivity between key points with all unlockable doors open
for did in g.nav.doors:
    g.nav.door_open[did] = g.doors.get(did).lock != "jammed"
g.nav.rebuild()
pts = {"start": (1.95, 3.15), "exam": (9.0, 2.6), "reception": (7.0, 7.5), "maint": (24, 6.4),
       "security": (19.5, 3.0), "generator": (26, 3.0), "quarantine": (21, 13), "stair_base": (30.5, 13.5)}
for k, p in pts.items():
    path = g.nav.find_path(pts["start"], p)
    ok = path is not None
    if not ok:
        problems += 1
    print(f"nav start -> {k:11s}: {'ok, %d waypoints' % len(path) if ok else 'NO PATH'}")
# 3. every interactable reachable: a walkable cell within its radius
for it in g.level.data["interactables"]:
    x, y, z = it["pos"]
    best = g.nav.nearest_walkable(x, y, 10)
    cx, cy = g.nav.center(*best)
    d3 = math.sqrt((cx - x) ** 2 + (cy - y) ** 2 + (1.64 - z) ** 2)
    flag = "" if d3 <= it.get("radius", 2.1) + 0.3 else "  <-- far"
    if flag:
        problems += 1
    print(f"{it['id']:18s} nearest stand point {d3:.2f} m (radius {it.get('radius')}){flag}")
print("PROBLEMS:", problems)
