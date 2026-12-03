"""Test-bot robustness (the bot drives the Chapter 1 regression playthrough and the performance runs).

Run:  xvfb-run -a python3 -m pytest -q tests/test_bot.py
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs an X display (use xvfb-run)")


def test_bot_gets_out_from_behind_an_open_door_panel():
    """Pinned behind a door panel that swung toward it, the bot closes the door, pushes it open away from
    itself and walks through (it used to back off and nudge until the route timed out)."""
    out = subprocess.run([sys.executable, str(ROOT / "tests" / "bot_door_scenario.py"), "fix"], cwd=ROOT,
                         capture_output=True, text=True, timeout=300)
    m = re.search(r"RESULT arrived=(\d) dist=([\d.]+) door_recoveries=(\d+)", out.stdout)
    assert m, out.stdout[-2000:] + out.stderr[-2000:]
    assert m.group(1) == "1", out.stdout[-1500:]
    assert int(m.group(3)) >= 1, out.stdout[-1500:]      # it got out through the door recovery
