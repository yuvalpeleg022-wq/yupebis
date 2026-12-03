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


# ---------------------------------------------------------------- Category 1 closure (Directive 04) asset checks
def _glb(folder):
    """(json, accessor reader, image reader) for a character's game glb, read without Panda3D."""
    import io
    import struct

    import numpy as np
    b = (ROOT / "content" / "characters" / folder / f"{folder}_game.glb").read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + n])
    bo = 20 + n + 8
    ct = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def acc(i):
        a = j["accessors"][i]
        bv = j["bufferViews"][a["bufferView"]]
        off = bo + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        dt = ct[a["componentType"]]
        k = a["count"] * nc[a["type"]]
        out = np.frombuffer(b[off:off + k * np.dtype(dt).itemsize], dt).reshape(a["count"], nc[a["type"]])
        out = out.astype(np.float64)
        return out / np.iinfo(dt).max if a.get("normalized") else out

    def image(i):
        from PIL import Image
        bv = j["bufferViews"][j["images"][i]["bufferView"]]
        off = bo + bv.get("byteOffset", 0)
        return np.asarray(Image.open(io.BytesIO(b[off:off + bv["byteLength"]])).convert("RGB")) / 255.0
    return j, acc, image


@pytest.mark.parametrize("folder", CHARS)
def test_eyes_and_lids_turn_about_the_eyeball_centre(folder):
    """The eyeballs were seated up to 1.5 mm forward / back against the lids while the eye joints stayed at the
    MakeHuman eye centre, so in side gaze an eyeball swung into one corner of the eye and away from the other."""
    import numpy as np
    j, acc, _ = _glb(folder)
    skin = j["skins"][0]
    names = [j["nodes"][k]["name"] for k in skin["joints"]]
    ibm = acc(skin["inverseBindMatrices"])

    def joint(n):
        return np.linalg.inv(ibm[names.index(n)].reshape(4, 4).T)[:3, 3]
    for s in ("l", "r"):
        P = acc([m for m in j["meshes"] if m["name"] == f"eye_{s}"][0]["primitives"][0]["attributes"]["POSITION"])
        r = (P[:, 0].max() - P[:, 0].min()) / 2
        # glTF is Y-up with the face toward -Z: the back of the eyeball (no cornea bulge) is the +Z extreme
        centre = np.array([(P[:, 0].max() + P[:, 0].min()) / 2, (P[:, 1].max() + P[:, 1].min()) / 2, P[:, 2].max() - r])
        eye = joint(f"eye.{s.upper()}")
        assert np.linalg.norm(centre - eye) < 2e-4, (s, centre - eye)
        for lid in (f"orbicularis03.{s.upper()}", f"orbicularis04.{s.upper()}"):
            assert np.linalg.norm(joint(lid) - eye) < 5e-5, lid


def test_lids_follow_horizontal_gaze_about_the_eye_axis():
    """Okafor's pink inner eyelid: the horizontal eye-turn units now turn both lids about the eye's own axis by
    LID_FOLLOW of its angle (the source units tilted the lids about other axes, one with an 8 deg twist)."""
    import numpy as np
    from game.characters.face import LID_FOLLOW, FaceRig
    a = load_actor("infected_nurse")
    f = FaceRig(a, "infected_nurse")
    ji = {n: i for i, n in enumerate(f.joints)}
    for u in ("LeftEyeturnLeft", "LeftEyeturnRight", "RightEyeturnLeft", "RightEyeturnRight"):
        s = "L" if u.startswith("Left") else "R"
        eye = f.R[f.uidx[u], ji[f"eye.{s}"]]
        assert np.linalg.norm(eye) > 0.2
        for lid in (f"orbicularis03.{s}", f"orbicularis04.{s}"):
            assert np.allclose(f.R[f.uidx[u], ji[lid]], LID_FOLLOW * eye, atol=1e-6), (u, lid)
    # blinks and expressions keep their own lid units
    closed = f.R[f.uidx["LeftUpperLidClosed"], ji["orbicularis03.L"]]
    assert np.degrees(np.linalg.norm(closed)) > 25.0
    a.cleanup()


@pytest.mark.parametrize("folder", CHARS)
def test_teeth_enamel_varies_in_colour_and_roughness(folder):
    """No uniform white denture: enamel detail maps (albedo + roughness) and per-crown / per-region colour."""
    import numpy as np
    j, acc, image = _glb(folder)
    for part in ("teeth_upper", "teeth_lower"):
        prim = [m for m in j["meshes"] if m["name"] == part][0]["primitives"][0]
        pbr = j["materials"][prim["material"]]["pbrMetallicRoughness"]
        assert "baseColorTexture" in pbr and "metallicRoughnessTexture" in pbr, part
        rough = image(j["textures"][pbr["metallicRoughnessTexture"]["index"]]["source"])[..., 1]
        assert np.percentile(rough, 98) - np.percentile(rough, 2) > 0.12, part
        alb = image(j["textures"][pbr["baseColorTexture"]["index"]]["source"])
        assert alb.mean() < 0.9, part                                # ivory, not white
        c = acc(prim["attributes"]["COLOR_0"])[:, :3]
        lum = c.mean(1)
        front = lum > np.percentile(lum, 60)                         # the visible, unoccluded crowns
        chroma = (c[front] / c[front].mean(1, keepdims=True)).std(0).mean()
        assert chroma > 0.06, (part, chroma)                         # D03 assets: 0.044


@pytest.mark.parametrize("folder", CHARS)
def test_neck_weights_blend_between_jaw_and_neck(folder):
    """The head-group (head + jaw) vs neck skin weight changes gradually across the neck; D03 assets had a
    ~1 cm hard step under the jaw that folded into a rigid line in sharp head turns."""
    import numpy as np
    j, acc, _ = _glb(folder)
    names = [j["nodes"][k]["name"] for k in j["skins"][0]["joints"]]
    i_n, i_h, i_j = names.index("neck_01"), names.index("head"), names.index("jaw")
    grads = []
    for prim in [m for m in j["meshes"] if m["name"] == "body"][0]["primitives"]:
        P = acc(prim["attributes"]["POSITION"])
        J = acc(prim["attributes"]["JOINTS_0"]).astype(int)
        Wt = acc(prim["attributes"]["WEIGHTS_0"])
        hg = ((J == i_h) * Wt).sum(1) + ((J == i_j) * Wt).sum(1)
        nk = ((J == i_n) * Wt).sum(1)
        tri = acc(prim["indices"]).astype(int).reshape(-1, 3)
        for a_, b_ in ((0, 1), (1, 2), (2, 0)):
            va, vb = tri[:, a_], tri[:, b_]
            sel = (nk[va] > 0.02) | (nk[vb] > 0.02)
            g = np.abs(hg[va] - hg[vb]) / np.maximum(np.linalg.norm(P[va] - P[vb], axis=1), 1e-4)
            grads.append(g[sel])
    g = np.concatenate(grads)
    assert np.percentile(g, 99) < 0.8 * NECK_P99_D03[folder], (np.percentile(g, 99), NECK_P99_D03[folder])


# head-group weight change per metre, 99th percentile over the neck edges, of the D03 assets; D04 has to be at least
# 20 % lower (measured on the D04 assets: 22.0 / 27.1)
NECK_P99_D03 = {"infected_nurse": 31.4, "daniel_kane": 41.7}
