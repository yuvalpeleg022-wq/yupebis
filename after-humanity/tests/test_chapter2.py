"""Chapter 2 (C2-1): city master plan coherence, the first street's data, dialogue and the playable slice.

Run:  xvfb-run -a python3 -m pytest -q tests/test_chapter2.py
The data tests need no display; the two scenario tests run tests/c2_scenario.py in its own process.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LV = ROOT / "content" / "levels" / "northgate"
PLAN = json.loads((LV / "plan.json").read_text())
LAYOUT = json.loads((LV / "layout.json").read_text())
needs_display = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs an X display (use xvfb-run)")


def _overlap(a, b, eps=1e-6):
    return a[0] < b[2] - eps and b[0] < a[2] - eps and a[1] < b[3] - eps and b[1] < a[3] - eps


# ------------------------------------------------------------------ master plan
def test_district_is_400m_square_and_cell_partitioned():
    x0, y0, x1, y1 = PLAN["bounds"]
    assert (x1 - x0, y1 - y0) == (400.0, 400.0)
    assert (x1 - x0) % PLAN["cell"] == 0 and (y1 - y0) % PLAN["cell"] == 0


def test_buildings_are_inside_the_district_and_do_not_overlap():
    x0, y0, x1, y1 = PLAN["bounds"]
    rects = [(b["id"], b["rect"]) for b in PLAN["buildings"]]
    assert len(rects) >= 150
    assert len({i for i, _ in rects}) == len(rects), "duplicate building ids"
    for i, r in rects:
        assert x0 <= r[0] < r[2] <= x1 and y0 <= r[1] < r[3] <= y1, i
    for k, (i, a) in enumerate(rects):
        for j, b in rects[k + 1:]:
            assert not _overlap(a, b), f"{i} overlaps {j}"


def test_buildings_do_not_stand_in_streets():
    roads = [s for s in PLAN["streets"] if s.get("kind") in ("avenue", "street")]
    assert len(roads) >= 6
    for s in roads:                                     # the carriageway of every street and avenue is clear
        c, w, (a0, a1) = s["c"], s["road"] / 2.0, s["span"]
        r = (c - w, a0, c + w, a1) if s["axis"] == "ns" else (a0, c - w, a1, c + w)
        for b in PLAN["buildings"]:
            assert not _overlap(r, b["rect"]), f'{b["id"]} stands in {s["id"]}'


def test_every_required_place_is_planned():
    kinds = {lm["kind"] for lm in PLAN["landmarks"]}
    for k in ("supermarket", "pharmacy", "police_station", "school", "underground_parking", "subway_entrance",
              "military_checkpoint", "rooftop_access", "hidden_area"):
        assert k in kinds, k
    ids = {b["id"] for b in PLAN["buildings"]}
    for lm in PLAN["landmarks"]:
        if lm.get("building"):
            assert lm["building"] in ids, lm["id"]
    alleys = [s for s in PLAN["streets"] if s.get("kind") == "alley"]
    assert len(alleys) >= 3


def test_objective_points_at_the_subway_entrance():
    sub = [lm for lm in PLAN["landmarks"] if lm["kind"] == "subway_entrance"]
    assert len(sub) == 1 and PLAN["objective"]["target"] == sub[0]["id"]


# ------------------------------------------------------------------ first street (built layout)
def test_every_planned_building_has_a_collider():
    bld = [c for c in LAYOUT["colliders"] if c["tag"] == "building"]
    assert len(bld) == len(PLAN["buildings"])
    for c in bld:
        assert c["max"][2] - c["min"][2] > 6.0           # full-height volume, not a facade card


def test_playable_area_is_closed_by_blockers():
    """The C2-1 slice ends at real obstacles (bus, barrier, Gate 3), not at invisible walls in open road."""
    tags = {c["tag"] for c in LAYOUT["colliders"]}
    for t in ("blocker", "gate3", "marlow_fence", "kiosk"):
        assert t in tags, t
    blockers = PLAN["playable"]["C2-1"]["blockers"]
    assert blockers and all(b.get("why") for b in blockers)


def test_infected_budget_and_far_crowd():
    inf = LAYOUT["infected"]
    active = sum(len(inf[g]) for g in ("vista", "street", "pen", "beyond"))
    assert 15 <= active <= 50, active                 # C2-1 start; the scalable target is 30-50 active
    assert len(inf["far"]) >= 10                        # static LOD crowd down the avenue
    modes = {s["mode"] for g in ("vista", "street", "pen", "beyond") for s in inf[g]}
    assert {"wander", "idle", "dormant", "fence"} <= modes


def test_street_infected_assets_and_lods():
    d = ROOT / "content" / "characters" / "street_infected"
    rep = json.loads((d / "street_report.json").read_text())
    for v in ("s1", "s2", "s3", "s4"):
        assert (d / f"street_{v}.glb").stat().st_size < 4_000_000
        assert (d / f"street_{v}_lo.glb").stat().st_size < 2_000_000
    assert rep, "report is empty"


# ------------------------------------------------------------------ dialogue / canon
def test_chapter2_lines_are_merged_and_verbatim():
    from game.narrative.dialogue import DialogueManager
    lines = DialogueManager(None).lines
    assert lines["c2_d_what_happened"]["text"] == "What happened here?"
    assert lines["c2_bc_no_evacuation"]["text"] == ("If anyone can hear this... do not enter the city centre. "
                                                    "There is no evacuation. I repeat... there is no evacuation.")
    assert "d_breathe" in lines                         # Chapter 1 lines still present
    for k in lines:
        if k.startswith("c2_"):
            assert (ROOT / "content" / "audio" / "voice" / f"{k}.ogg").exists(), k


def test_chapter2_does_not_reveal_daniels_part():
    data = json.loads((ROOT / "content" / "dialogue" / "chapter2.json").read_text())
    text = " ".join(v["text"] for k, v in data.items() if not k.startswith("_")).lower()
    for bad in ("genesis", "your fault", "my fault", "you did this", "i did this", "caused", "daniel", "kade"):
        assert bad not in text, bad
    assert len(re.findall(r"\w+", data["c2_sarah_radio_01"]["text"])) <= 120


# ------------------------------------------------------------------ playable slice (own process each)
def _scenario(mode, timeout=600):
    out = subprocess.run([sys.executable, str(ROOT / "tests" / "c2_scenario.py"), mode], cwd=ROOT,
                         capture_output=True, text=True, timeout=timeout)
    res = {}
    for line in out.stdout.splitlines():
        if line.startswith("RESULT "):
            for kv in line[7:].split(" "):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    res[k] = v
    assert res, out.stdout[-2000:] + out.stderr[-3000:]
    return res, out


@needs_display
def test_chapter2_street_slice():
    r, out = _scenario("street")
    log = out.stdout[-2500:] + out.stderr[-2500:]
    assert r["state"] == "play" and r["chapter"] == "2", log
    assert int(r["agents"]) >= 15 and int(r["far"]) >= 10, log
    assert abs(float(r["start_z"]) - float(r["terrace_z"])) < 0.1, log          # standing on the terrace
    assert float(r["facade_x"]) >= -12.0 + 0.25, log                             # stopped by the facade
    assert float(r["blocker_x"]) >= -12.4 + 0.25, log                            # and by the Marlow bus blocker
    assert float(r["steps_y"]) < 105.0 and abs(float(r["steps_z"]) - float(r["steps_ground"])) < 0.12, log
    assert r["path_ok"] == "1" and int(r["path_nodes"]) >= 2, log                 # string-pulled waypoints
    assert "c2_radio" in r["interactables"] and "c2_gate3" in r["interactables"], log
    assert r["radio_in_inventory"] == "1", log
    assert r["objective"] == "subway", log
    assert "c2_sarah_radio_01" in r["spoken"], log
    assert r["agent_state"] in ("chase", "attack") and 0 < float(r["reacted_in"]) <= 6.0, log
    assert float(r["hand_motion_cm"]) >= 5.0, log       # the near LOD is animated, not stuck in its rest pose
    assert r["reload_state"] == "play" and float(r["reload_health"]) >= 60.0, log
    assert float(r["reload_y"]) > 100.0 and r["reload_radio"] == "1", log          # back at the exit, radio kept
    assert r["reload_objective"] == "subway", log


@needs_display
def test_chapter1_hands_off_to_chapter2():
    r, out = _scenario("transition")
    log = out.stdout[-2500:] + out.stderr[-2500:]
    assert r["c1_chapter"] == "1" and r["continues"] == "1", log
    assert r["chapter"] == "2" and r["level"] == "CityLevel", log
    assert r["state"] == "cinematic" and r["cinematic"] == "SurfaceExitCinematic", log
    assert float(r["cin_t"]) > 1.0, log
    assert r["enemies_are_street"] == "1" and int(r["agents"]) >= 15, log
    assert int(r["bodies"]) < int(r["c1_bodies"]) + 2000, log
    assert r["after_state"] == "play" and r["after_objective"] == "look", log
    assert r["cam_locked"] == "0" and float(r["after_y"]) > 100.0, log
