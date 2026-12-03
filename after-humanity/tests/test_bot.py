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


def test_bot_swings_a_door_panel_away_and_walks_through():
    """Standing in the pocket between the wall and a door panel that swung toward it (where the bot got stuck
    in two playthroughs), the bot recognises the panel, closes the door, reopens it so it swings away, and
    walks through the doorway."""
    out = subprocess.run([sys.executable, str(ROOT / "tests" / "bot_door_scenario.py"), "recovery"], cwd=ROOT,
                         capture_output=True, text=True, timeout=300)
    m = re.search(r"RESULT arrived=(\d) dist=([\d.]+) door_recoveries=(\d+) .*seen_before=(\d) swung_away=(\d) "
                  r"start_clear=(-?[\d.]+)", out.stdout)
    assert m, out.stdout[-2000:] + out.stderr[-2000:]
    assert float(m.group(6)) > 0.0, "the start overlaps a wall or the panel"      # a place a player can stand
    assert m.group(4) == "1", out.stdout[-1500:]          # the panel on the bot's side is recognised
    assert m.group(5) == "1", out.stdout[-1500:]          # after the recovery it has swung away
    assert m.group(1) == "1", out.stdout[-1500:]          # and the bot walks through the doorway
