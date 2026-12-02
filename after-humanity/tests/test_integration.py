"""Engine integration tests (real Panda3D game instance, rendered offscreen-capable window).

Run:  xvfb-run -a python3 -m pytest -q tests/test_integration.py
Skipped automatically when no display is available.
"""
import math
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs an X display (use xvfb-run)")


@pytest.fixture(scope="module")
def game():
    from panda3d.core import load_prc_file_data
    load_prc_file_data("", "win-size 480 270\naudio-library-name null\nnotify-level-device fatal")
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase()
    base.disable_mouse()
    from game.core.app import Game
    from game.core.input import VirtualInput
    from game.main import parse_args
    from game.settings import Settings
    s = Settings()
    s.quality = "low"
    g = Game(base, s, parse_args(["--skip-menu", "--skip-intro", "--no-audio", "--bot"]))
    g.v = VirtualInput()
    g.input.virtual = g.v
    yield g
    base.destroy()


def steps(g, n):
    for _ in range(n):
        g.base.taskMgr.step()


def run_for(g, seconds):
    """Advance the game by `seconds` of game time (independent of frame rate)."""
    t0 = g.clock.get_frame_time()
    while g.clock.get_frame_time() - t0 < seconds:
        g.base.taskMgr.step()


def face(g, x, y, z=None):
    from panda3d.core import Point3
    e = g.player.camera.eye_pos() if z is not None else None
    p = g.player.controller.pos
    yaw = math.degrees(math.atan2(-(x - p.x), y - p.y))
    pitch = math.degrees(math.atan2(z - e.z, math.hypot(x - e.x, y - e.y))) if z is not None else 0.0
    g.player.camera.set_view(yaw, pitch)


def test_level_loaded(game):
    assert len(game.level.rooms) == 8
    assert game.level.stats["prop_instances"] > 100
    assert len(game.doors.doors) == 9


def test_walk_and_collide_with_wall(game):
    from panda3d.core import Point3
    g = game
    g.player.controller.teleport(Point3(3.0, 0.6, 0))
    g.player.camera.set_view(90, 0)          # face west, toward the wall at x=0
    g.v.move = (0.0, 1.0)
    run_for(g, 2.5)
    g.v.move = (0.0, 0.0)
    x = g.player.controller.pos.x
    assert 0.25 <= x < 0.45, x               # stopped by the wall (radius 0.3), not through it


def test_door_opens_and_is_passable(game):
    from panda3d.core import Point3
    g = game
    g.player.controller.teleport(Point3(5.0, 3.7, 0))
    d = g.doors.get("D2_b07_exam")
    face(g, d.center.x, d.center.y, d.center.z)
    steps(g, 3)
    g.v.press("interact")
    run_for(g, 1.2)
    assert d.is_open
    g.player.camera.set_view(-90, 0)          # east, through the doorway
    g.v.move = (0.0, 1.0)
    run_for(g, 1.5)
    g.v.move = (0.0, 0.0)
    assert g.player.controller.pos.x > 6.2


def test_stairs_climb_to_landing(game):
    from panda3d.core import Point3
    g = game
    g.player.controller.teleport(Point3(31.7, 13.0, 0))
    g.player.camera.set_view(180, 0)
    g.v.move = (0.0, 1.0)
    run_for(g, 3.0)
    g.v.move = (0.0, 0.0)
    assert g.player.controller.pos.z == pytest.approx(1.8, abs=0.08)


def test_power_puzzle(game):
    g = game
    d = g.director
    assert not d.flags.get("power_on")
    d.toggle_breaker(0)        # MAIN off
    d.toggle_breaker(1)        # A on
    d.toggle_breaker(3)        # C on
    d.start_generator()
    assert d.flags.get("generator_running")
    d.toggle_breaker(0)        # MAIN on
    assert d.flags.get("power_on")
    assert g.doors.get("D5_reception_quarantine").unlocked


def test_okafor_ignores_generator_through_walls(game):
    from panda3d.core import Point3
    g = game
    ok = g.enemies[0]
    assert ok.state == "dormant"
    g.player.controller.teleport(Point3(25.6, 2.0, 0))      # generator room, far side of the walls
    g.emit_noise(Point3(27.6, 1.6, 0), 25.0, "generator")
    g.emit_noise(Point3(23.1, 2.6, 1.0), 9.0, "breaker")
    run_for(g, 1.0)
    assert ok.state == "dormant" and not ok.awakened


def test_okafor_wakes_when_approached(game):
    from panda3d.core import Point3
    g = game
    ok = g.enemies[0]
    assert ok.state == "dormant"
    g.player.controller.teleport(Point3(19.1, 11.4, 0))
    g.player.camera.set_view(-90, -5)
    run_for(g, 2.5)
    assert ok.state in ("awakening", "chase")


def test_okafor_chases_and_hits(game):
    g = game
    ok = g.enemies[0]
    hp = g.player.stats.health
    run_for(g, 12.0)            # standing still in front of her
    assert ok.state in ("chase", "attack", "stagger", "lucid")
    assert g.player.stats.health < hp


def test_checkpoint_roundtrip(game):
    g = game
    g.inventory.add("keycard")
    g.save_checkpoint("power_restored", silent=True)
    from game.save.checkpoints import load_checkpoint
    data = load_checkpoint()
    assert data["checkpoint"] == "power_restored"
    assert data["director"]["flags"]["power_on"] is True
    g.apply_checkpoint(data)
    assert g.enemies[0].state == "dormant"
    assert g.player.stats.health >= 60
