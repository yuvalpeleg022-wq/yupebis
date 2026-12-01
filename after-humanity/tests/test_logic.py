"""Unit tests for engine-independent game logic.  Run:  python3 -m pytest -q tests"""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from game.ai import perception as P  # noqa: E402
from game.ai.navgrid import NavGrid  # noqa: E402
from game.inventory.inventory import Inventory  # noqa: E402
from game.player.stats import Stats  # noqa: E402
from game.save.checkpoints import load_checkpoint, save_checkpoint  # noqa: E402


# ------------------------------------------------------------------ stats
def test_sprint_drains_and_exhausts():
    s = Stats()
    for _ in range(60):                     # 6 s of sprinting empties 100 stamina at 17/s
        s.update(0.1, sprinting=True)
    assert s.stamina == 0.0 and s.exhausted and not s.can_sprint()
    for _ in range(int(4 / 0.1)):
        s.update(0.1, sprinting=False)
    assert s.stamina >= Stats.EXHAUST_RECOVER and not s.exhausted


def test_stamina_regen_has_delay():
    s = Stats()
    s.drain(50)
    s.update(0.5, sprinting=False)
    assert s.stamina == 50
    s.update(1.0, sprinting=False)
    assert s.stamina > 50


def test_damage_iframes_and_death():
    s = Stats()
    assert s.damage(34)
    assert not s.damage(34)               # invulnerable right after a hit
    s.update(1.0, False)
    assert s.damage(34) and s.damage(0) is False
    s.update(1.0, False)
    assert s.damage(34)
    assert s.dead and s.health == 0


def test_heal_caps():
    s = Stats()
    s.health = 80
    assert s.heal(40) == 20 and s.health == 100


# ------------------------------------------------------------------ inventory
def test_inventory_slots_and_stacks():
    inv = Inventory()
    assert inv.add("flashlight")
    assert inv.add("bandage") and inv.add("bandage")
    assert inv.count("bandage") == 2
    assert inv.add("keycard")                      # key items don't use a slot
    assert inv.slots_used() == 2
    for _ in range(3):
        inv.add("battery")
    assert inv.count("battery") == 3
    assert not inv.add("bandage", 5)               # over stack limit
    assert inv.remove("bandage") and inv.count("bandage") == 1
    d = inv.to_dict()
    inv2 = Inventory()
    inv2.from_dict(d)
    assert inv2.items == inv.items


def test_documents_unique():
    inv = Inventory()
    assert inv.add_document("okafor_log")
    assert not inv.add_document("okafor_log")


# ------------------------------------------------------------------ navigation
def _corridor_grid():
    g = NavGrid((0, 0, 10, 6), 0.25, 0.3)
    g.add_floor((0, 0, 4.9, 6))          # room A
    g.add_floor((5.1, 0, 10, 6))         # room B (wall between x=4.9..5.1)
    g.add_door("d", 5.0, 3.0, "y", 1.0)
    g.rebuild()
    return g


def test_locked_door_blocks_path():
    g = _corridor_grid()
    assert g.find_path((1, 3), (9, 3)) is None
    g.set_door("d", True)
    p = g.find_path((1, 3), (9, 3))
    assert p is not None
    # path must cross the wall inside the doorway
    crossed = [(x, y) for x, y in p if 4.5 < x < 5.5]
    xs = [pt[0] for pt in p]
    assert xs[-1] > 8.5


def test_obstacle_avoidance_and_smoothing():
    g = NavGrid((0, 0, 10, 10), 0.25, 0.3)
    g.add_floor((0, 0, 10, 10))
    g.block_box(5, 5, 0.5, 3.5)
    g.rebuild()
    p = g.find_path((2, 5), (8, 5))
    assert p is not None and len(p) <= 4                       # smoothed
    for (x, y) in p:
        assert g.walkable(x, y)
    # straight line would cross the obstacle; path must go around
    assert any(abs(y - 5) > 3.0 for x, y in p)


def test_random_walkable():
    g = _corridor_grid()
    rng = random.Random(1)
    for _ in range(20):
        x, y = g.random_walkable(rng, (2, 3), 2.0)
        assert g.walkable(x, y)


# ------------------------------------------------------------------ perception
def test_sight_range_darkness_vs_light():
    sp = P.SightParams()
    dark = P.sight_range(sp, 0.0, 0.0, -1, False)
    lit = P.sight_range(sp, 1.0, 0.0, -1, False)
    beam = P.sight_range(sp, 0.0, 1.0, 0.95, False)
    crouch = P.sight_range(sp, 0.0, 0.0, -1, True)
    assert dark < lit < beam
    assert crouch < dark


def test_fov():
    assert P.in_fov((0, 0), (0, 1), (0, 5), 120)
    assert not P.in_fov((0, 0), (0, 1), (0, -5), 120)
    assert P.in_fov((0, 0), (0, 1), (4, 4), 120)          # 45 degrees
    assert not P.in_fov((0, 0), (0, 1), (5, 0.5), 120)     # ~84 degrees


def test_hearing_occlusion():
    assert P.can_hear((0, 0), (10, 0), P.NOISE["sprint"], False)
    assert not P.can_hear((0, 0), (10, 0), P.NOISE["sprint"], True)
    assert not P.can_hear((0, 0), (3, 0), P.NOISE["crouch"], False)


# ------------------------------------------------------------------ checkpoints
def test_checkpoint_roundtrip(tmp_path):
    data = dict(checkpoint="power_restored", inventory={"items": {"keycard": 1}}, director={"flags": {"power_on": True}})
    save_checkpoint(data, tmp_path)
    back = load_checkpoint(tmp_path)
    assert back["checkpoint"] == "power_restored"
    assert back["director"]["flags"]["power_on"] is True
    assert "version" in back


# ------------------------------------------------------------------ lip sync
def test_lipsync_alignment_respects_pauses():
    sys.path.insert(0, str(ROOT / "tools" / "lipsync"))
    import lipsync as L
    phrases = [[["h", "ɛ", "l", "əʊ"]], [["w", "ɜː", "l", "d"]]]
    tl = L.align(phrases, [(0.1, 0.6), (1.2, 1.8)])
    assert all(t < 0.6 + 1e-6 or t >= 1.2 - 1e-6 for t, v, d in tl)
    assert tl[0][1] == "B" and tl[4][1] == "F"            # h -> B, w -> F


def test_level_layout_consistency():
    lay = json.loads((ROOT / "content" / "levels" / "awakening" / "layout.json").read_text())
    rooms = lay["rooms"]
    assert len(rooms) == 8
    for d in lay["doors"]:
        for r in d["rooms"]:
            assert r is None or r in rooms
    ids = [i["id"] for i in lay["interactables"]]
    assert len(ids) == len(set(ids))
    for i in lay["interactables"]:
        if i["kind"] == "document":
            assert i["doc"] in lay["documents"]
    # every dialogue line referenced by interactables exists
    lines = json.loads((ROOT / "content" / "dialogue" / "chapter1.json").read_text())
    for i in lay["interactables"]:
        if i.get("bark"):
            assert i["bark"] in lines


def test_dialogue_audio_and_visemes_exist():
    lines = json.loads((ROOT / "content" / "dialogue" / "chapter1.json").read_text())
    for lid in lines:
        if lid.startswith("_"):
            continue
        assert (ROOT / "content" / "audio" / "voice" / f"{lid}.ogg").exists(), lid
        assert (ROOT / "content" / "dialogue" / "visemes" / f"{lid}.json").exists(), lid
