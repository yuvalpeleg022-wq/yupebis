"""Door collision regression tests (Category 1 closure): doors must never swing into, trap or clip the player.

The checks run in one game instance in a separate process (tests/door_scenarios.py), because a test process can
own only one ShowBase.  Panel overlaps are measured there from the door's hinge and angle, independently of
the collision code under test.  Before the fix, a closing door, the D8 slam and a door pushed open from the
other side passed straight through the player (overlap up to the full capsule radius, 0.30 m), and a player
inside a panel stayed there.

Run:  xvfb-run -a python3 -m pytest -q tests/test_doors.py
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs an X display (use xvfb-run)")

CHECKS = ["normal_open_close", "close_into_player", "slam_into_player", "ai_open_into_player",
          "embedded_pushout", "squeezed_not_through_wall", "locked_door", "checkpoint_restore"]


@pytest.fixture(scope="module")
def results():
    out = subprocess.run([sys.executable, str(ROOT / "tests" / "door_scenarios.py")], cwd=ROOT,
                         capture_output=True, text=True, timeout=600)
    found = {m.group(1): (m.group(2) == "1", m.group(3))
             for m in re.finditer(r"^CHECK (\w+) ok=(\d) ?(.*)$", out.stdout, re.M)}
    assert "DONE" in out.stdout, out.stdout[-2000:] + out.stderr[-2000:]
    return found


@pytest.mark.parametrize("name", CHECKS)
def test_door_collision(results, name):
    assert name in results, f"check {name} did not run"
    ok, detail = results[name]
    assert ok, f"{name}: {detail}"
