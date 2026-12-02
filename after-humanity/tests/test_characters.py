"""Category 1.1 character regression tests (no window needed).

Checks the rebuilt characters' anatomy (separate eyes, teeth, tongue, hair, independent finger joints),
the face rig (pose units, expressions, visemes, blinks) and the fine-viseme lip-sync output.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CHARS = ["infected_nurse", "daniel_kane"]
FINGERS = ["thumb", "index", "middle", "ring", "pinky"]


def load_actor(folder):
    import gltf
    from direct.actor.Actor import Actor
    from panda3d.core import NodePath
    return Actor(NodePath(gltf.load_model(str(ROOT / "content" / "characters" / folder / f"{folder}_game.glb"))))


@pytest.fixture(scope="module", params=CHARS)
def actor(request):
    a = load_actor(request.param)
    a.folder = request.param
    yield a
    a.cleanup()


def test_separate_anatomical_parts(actor):
    geoms = {g.get_name() for g in actor.find_all_matches("**/+GeomNode")}
    for part in ("body", "eye_l", "eye_r", "teeth_upper", "teeth_lower", "gums_upper", "gums_lower", "tongue", "hair"):
        assert part in geoms, part


def test_five_independent_fingers_per_hand(actor):
    names = {j.get_name() for j in actor.get_joints()}
    for s in ("l", "r"):
        for f in FINGERS:
            for k in (1, 2, 3):
                assert f"{f}_0{k}_{s}" in names
    # face bones: jaw, both eyes, upper + lower lids, lip ring, tongue
    for j in ("jaw", "eye.L", "eye.R", "orbicularis03.L", "orbicularis04.R", "oris01", "oris05", "tongue00"):
        assert j in names, j
    assert len(names) <= 100           # simplepbr hardware-skinning limit (p3d_TransformTable[100])


def test_performance_clips_present(actor):
    anims = set(actor.get_anim_names())
    if actor.folder == "infected_nurse":
        need = {"kneel_weep", "kneel_look", "kneel_rise", "plead", "transform", "walk", "run", "attack",
                "search", "clutch_head", "stagger"}
    else:
        need = {"idle", "walk", "run", "breath_heavy", "fp_examine_hands"}
    assert need <= anims, need - anims


def test_expression_and_viseme_presets_use_known_units():
    from game.characters.face import EXPRESSIONS, VISEMES
    data = json.loads((ROOT / "content" / "characters" / "infected_nurse" / "infected_nurse_face.json").read_text())
    units = set(data["units"])
    assert len(units) >= 55
    for name, d in list(EXPRESSIONS.items()) + list(VISEMES.items()):
        assert set(d) <= units, (name, set(d) - units)
    assert {"neutral", "fear", "sadness", "anger", "pain", "confusion", "shock", "crying", "exhaustion",
            "tension"} <= set(EXPRESSIONS)
    assert {"rest", "A", "E", "I", "O", "U", "MBP", "FV", "L", "SZ", "TH", "WQ"} <= set(VISEMES)


def _joint_angles(face, w_extra, joints):
    face.extra = dict(w_extra)
    face.update(1 / 30)
    return {j: face.ctrl[face.joints.index(j)].get_quat() for j in joints}


def test_face_rig_mouth_shapes_and_lids():
    a = load_actor("infected_nurse")
    from game.characters.face import VISEMES, FaceRig
    f = FaceRig(a, "infected_nurse")
    f.blink_t = 1e9
    f.saccade_t = 1e9
    js = ["jaw", "oris01", "oris05", "oris03.L", "orbicularis03.L"]
    rest = _joint_angles(f, {}, js)
    shapes = {v: _joint_angles(f, VISEMES[v], js) for v in ("A", "O", "MBP", "I")}
    # open vowel drops the jaw a lot, the bilabial closure barely
    assert rest["jaw"].angle_deg(shapes["A"]["jaw"]) > 8.0
    assert rest["jaw"].angle_deg(shapes["MBP"]["jaw"]) < 3.0
    # rounded O and spread I move the lip ring differently (not jaw-only)
    assert shapes["O"]["oris03.L"].angle_deg(shapes["I"]["oris03.L"]) > 3.0
    closed = _joint_angles(f, {"LeftUpperLidClosed": 1.0}, js)
    assert rest["orbicularis03.L"].angle_deg(closed["orbicularis03.L"]) > 20.0
    a.cleanup()


def test_lipsync_fine_visemes():
    sys.path.insert(0, str(ROOT / "tools" / "lipsync"))
    import lipsync as L
    d = json.loads((ROOT / "content" / "dialogue" / "visemes" / "d_who_are_you.json").read_text())
    assert d["viseme_set"] == L.VISEMES2
    seq = [v for _, v, _ in d["viseme_targets"]]
    assert "U" in seq and ("WQ" in seq or "O" in seq) and "A" in seq
    assert all(set(fr) <= set(L.VISEMES2) for fr in d["vis"])
    # silence before the first word is 'rest'
    assert d["vis"][0].get("rest", 0) > 0.5
