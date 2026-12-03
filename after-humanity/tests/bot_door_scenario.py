"""Scenario for tests/test_bot.py (run in its own process: it owns a ShowBase).

The security-office door (D6) is pushed open into the office, and the player stands behind the open panel,
where the bot's route grid (which does not know door panels) sends it straight into the panel.  This is the
spot where the bot got stuck in two Category 1.2 playthroughs.  The bot has to reach the corridor.
From the default start (17.3, 5.0) the bot without the door recovery ("nofix") did not get out in 2 of 2
runs (23-24 back-offs, 1.5 m short); with it, it got out in 2 of 2.

usage: python3 tests/bot_door_scenario.py [fix|nofix] [x y]   -> prints "RESULT arrived=<0|1> dist=<m> ..."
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
if len(sys.argv) > 1 and sys.argv[1] == "nofix":
    bot._leaf_on_our_side = lambda: None
GOAL = (18.0, 6.3)
START = (float(sys.argv[2]), float(sys.argv[3])) if len(sys.argv) > 3 else (17.3, 5.0)
door = g.doors.doors["D6_maint_security"]


def scenario():
    door.open(fast=True, from_pos=Point3(18.0, 6.3, 0))      # opened from the corridor: swings into the office
    yield from bot.wait(1.5)
    g.player.controller.teleport(Point3(START[0], START[1], 0))
    yield from bot.wait(0.3)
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
      f"door_angle={door.angle:.0f}", flush=True)
