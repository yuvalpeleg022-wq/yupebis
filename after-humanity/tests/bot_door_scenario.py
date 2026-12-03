"""Scenario for tests/test_bot.py (run in its own process: it owns a ShowBase).

The security-office door (D6) is pushed open into the office, and the player stands in the corner pocket
between the office wall and the open panel, on the north end of the cot.  That is where the bot got stuck
in two Category 1.2 playthroughs: the route grid does not know door panels, so the next waypoint (through
the doorway) lies straight through the panel.  The start is checked against the wall colliders and the panel
(``start_clear`` > 0: a place a player can actually stand).

modes
  recovery  deterministic check of the recovery itself: the bot must see the panel on its side, close the door
            and reopen it so that it swings away, and then walk through the doorway (used by the test)
  fix       end to end: goto() through the doorway with the recovery enabled
  nofix     the same with the recovery disabled
The real trap depends on timing (it happened in 2 of about 6 full playthroughs); from a static start the
nofix bot usually gets out by nudging, so "nofix" does not reproduce it reliably and is not a test.

usage: python3 tests/bot_door_scenario.py [recovery|fix|nofix] [x y [z]]
       -> prints "RESULT arrived=<0|1> dist=<m> door_recoveries=<n> ... start_clear=<m>"
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from panda3d.core import Point3, load_prc_file_data  # noqa: E402

load_prc_file_data("", "win-size 480 270\naudio-library-name null\nnotify-level-device fatal")
from direct.showbase.ShowBase import ShowBase  # noqa: E402

base = ShowBase()
base.disable_mouse()
from game.bot.autoplay import AutoPlayer  # noqa: E402
from game.core.app import Game  # noqa: E402
from game.main import parse_args  # noqa: E402
from game.settings import Settings  # noqa: E402

s = Settings()
s.quality = "low"
g = Game(base, s, parse_args(["--skip-menu", "--skip-intro", "--no-audio"]))
bot = AutoPlayer(g, route="walk")
MODE = sys.argv[1] if len(sys.argv) > 1 else "recovery"
if MODE == "nofix":
    bot._leaf_on_our_side = lambda: None
GOAL = (18.0, 6.3)
START = tuple(float(v) for v in sys.argv[2:5]) if len(sys.argv) > 3 else (17.05, 4.85, 0.43)
if len(START) == 2:
    START = (START[0], START[1], 0.0)
door = g.doors.doors["D6_maint_security"]


START_CLEAR = [None]
CHECKS = {"seen_before": None, "swung_away": None}


def _box_dist(px, py, cx, cy, ux, uy, hx, hy):
    """2D distance from a point to a rectangle (centre, unit axis u, half extents along u and its normal)."""
    dx, dy = px - cx, py - cy
    a, b = dx * ux + dy * uy, -dx * uy + dy * ux
    ea, eb = max(abs(a) - hx, 0.0), max(abs(b) - hy, 0.0)
    return math.hypot(ea, eb)


def clearance(x, y, z) -> float:
    """Gap (m) between the player capsule at (x, y, z) and the nearest wall collider or door panel (negative =
    overlap).  The start must be a place a player can actually stand, not inside the wall or the panel."""
    r = g.player.controller.radius
    gaps = []
    for c in g.level.data["colliders"]:
        if c.get("tag") != "wall" or "min" not in c or c["max"][2] < z + 0.1 or c["min"][2] > z + 1.6:
            continue
        (x0, y0, _), (x1, y1, _) = c["min"], c["max"]
        gaps.append(_box_dist(x, y, (x0 + x1) / 2, (y0 + y1) / 2, 1.0, 0.0, (x1 - x0) / 2, (y1 - y0) / 2) - r)
    hx, hy = door.root.get_x(), door.root.get_y()
    h = math.radians(door.base_h + door.angle)
    ux, uy = math.cos(h), math.sin(h)
    gaps.append(_box_dist(x, y, hx + ux * door.width / 2, hy + uy * door.width / 2, ux, uy, door.width / 2, 0.04) - r)
    return min(gaps)


def scenario():
    door.open(fast=True, from_pos=Point3(18.0, 6.3, 0))      # opened from the corridor: swings into the office
    yield from bot.wait(1.5)
    START_CLEAR[0] = clearance(*START)
    g.player.controller.teleport(Point3(*START))
    yield from bot.wait(0.3)
    if MODE == "recovery":
        CHECKS["seen_before"] = bot._leaf_on_our_side() is door
        yield from bot._swing_leaf_away(door)
        yield from bot.wait(0.5)
        CHECKS["swung_away"] = bot._leaf_on_our_side() is None and abs(door.angle) >= 99.0
    yield from bot.goto(*GOAL, timeout=30.0)


bot.script = scenario()
t0 = g.clock.get_frame_time()
while not bot.done and g.clock.get_frame_time() - t0 < 50.0:
    base.taskMgr.step()
p = g.player.controller.pos
dist = math.hypot(p.x - GOAL[0], p.y - GOAL[1])
notes = sum(1 for line in bot.log if "swung toward us" in line)
stuck = sum(1 for line in bot.log if "stuck near" in line)
print(f"RESULT arrived={int(dist < 0.6)} dist={dist:.2f} door_recoveries={notes} stuck_notes={stuck} "
      f"door_angle={door.angle:.0f} seen_before={int(bool(CHECKS['seen_before']))} "
      f"swung_away={int(bool(CHECKS['swung_away']))} start_clear={START_CLEAR[0] if START_CLEAR[0] is not None else -9:.3f}", flush=True)
