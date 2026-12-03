"""Category 1.2 regression tests: head / neck tracking, emotional face motion, character materials.

No window is needed: actors are posed with Actor.update(force=True), which also refreshes exposed joints.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CHARS = ["infected_nurse", "daniel_kane"]


def load_actor(folder):
    import gltf
    from direct.actor.Actor import Actor
    from panda3d.core import NodePath
    return Actor(NodePath(gltf.load_model(str(ROOT / "content" / "characters" / folder / f"{folder}_game.glb"))))


@pytest.fixture(params=CHARS)
def rig(request):
    from game.characters.head import HeadTracker
    a = load_actor(request.param)
    a.folder = request.param
    ht = HeadTracker(a)
    a.update(force=True)
    yield a, ht
    a.cleanup()


def _head_pos(a, ht):
    return ht.head.get_pos(a)


def _target(a, ht, yaw_deg, pitch_deg=0.0, dist=2.0):
    from panda3d.core import Point3
    p = _head_pos(a, ht)
    y, pt = math.radians(yaw_deg), math.radians(pitch_deg)
    # characters face +Y; positive yaw = toward the character's left (-X)
    return Point3(p.x - math.sin(y) * math.cos(pt) * dist, p.y + math.cos(y) * math.cos(pt) * dist,
                  p.z + 0.08 + math.sin(pt) * dist)


def _run(a, ht, seconds, dt=1 / 60, face=None):
    for _ in range(int(seconds / dt)):
        ht.update(dt)
        if face is not None:
            face.update(dt)
        a.update(force=True)


def test_look_joints_present_and_unweighted(rig):
    a, ht = rig
    names = {j.get_name() for j in a.get_joints()}
    assert {"neck_look", "head_look"} <= names
    assert len(names) <= 100
    assert ht.available


@pytest.mark.parametrize("yaw", [-45.0, 30.0, 55.0])
def test_tracks_target_yaw(rig, yaw):
    a, ht = rig
    ht.set_target(_target(a, ht, yaw))
    _run(a, ht, 2.5)
    hy, hp = ht.measured_head_angles()
    assert abs(hy - yaw) < 5.0, (hy, yaw)
    assert abs(hp) < 6.0


def test_anatomical_limits(rig):
    a, ht = rig
    ht.set_target(_target(a, ht, 100.0))           # beyond the neck's range: stops at the limit
    _run(a, ht, 2.5)
    hy, _ = ht.measured_head_angles()
    assert 60.0 < hy <= 72.0, hy
    ht.set_target(_target(a, ht, 0.0, 80.0))       # straight up: pitch limited to +25
    _run(a, ht, 2.5)
    _, hp = ht.measured_head_angles()
    assert hp <= 27.0, hp
    ht.set_target(_target(a, ht, 0.0, -80.0))      # straight down: -35
    _run(a, ht, 2.5)
    _, hp = ht.measured_head_angles()
    assert hp >= -37.0, hp


def test_smooth_motion_no_snap(rig):
    a, ht = rig
    ht.set_target(_target(a, ht, 60.0))
    prev = 0.0
    steps = []
    for _ in range(90):
        ht.update(1 / 60)
        steps.append(abs(ht.yaw - prev))
        prev = ht.yaw
    assert max(steps) < 6.0                          # deg per frame at 60 fps: no snapping
    assert ht.yaw > 30.0                             # but it gets there


def test_root_and_body_untouched(rig):
    """Only the head / neck move: the actor root and the pelvis / spine stay where the animation puts them."""
    a, ht = rig
    pelvis = a.expose_joint(None, "modelRoot", "pelvis")
    spine = a.expose_joint(None, "modelRoot", "spine_03")
    a.update(force=True)
    before = (a.get_pos(), a.get_hpr(), pelvis.get_mat(a), spine.get_mat(a))
    ht.set_target(_target(a, ht, 50.0, 15.0))
    _run(a, ht, 1.5)
    assert a.get_pos() == before[0] and a.get_hpr() == before[1]
    assert pelvis.get_mat(a).almost_equal(before[2], 1e-5)
    assert spine.get_mat(a).almost_equal(before[3], 1e-5)


def test_tracking_on_top_of_animation():
    """While a clip moves the head, the tracker adds only the difference (kneeling Okafor looks up at the camera)."""
    from game.characters.head import HeadTracker
    a = load_actor("infected_nurse")
    try:
        ht = HeadTracker(a)
        a.pose("kneel_weep", 20)
        a.update(force=True)
        anim_y, anim_p = ht.measured_head_angles()
        tgt = _target(a, ht, 35.0, 10.0)
        ht.set_target(tgt)
        for _ in range(150):
            ht.update(1 / 60)
            a.update(force=True)
        hy, hp = ht.measured_head_angles()
        # the kneeling torso is pitched forward, so the target's angles are measured in the torso frame
        fwd, up, left, _ = ht._basis()
        d = ht.char.get_relative_point(a, tgt) - (ht.head.get_pos(ht.char) + up * 0.08)
        d.normalize()
        want_y, want_p = ht._angles(d, fwd, up, left)
        assert abs(hy - want_y) < 6.0, (hy, want_y, anim_y)
        # the clip holds the head down; the offset raises it by up to the +25 deg limit, toward the target
        exp_p = anim_p + min(25.0, want_p - anim_p)
        assert abs(hp - exp_p) < 8.0, (hp, exp_p, anim_p)
        assert hp - anim_p > 15.0, (hp, anim_p)
    finally:
        a.cleanup()


def test_eyes_lead_head():
    from game.characters.face import FaceRig
    from game.characters.head import HeadTracker
    a = load_actor("daniel_kane")
    try:
        face = FaceRig(a, "daniel_kane", seed=2)
        ht = HeadTracker(a, face=face)
        a.update(force=True)
        tgt = _target(a, ht, 40.0)
        face.look_at(tgt)
        ht.set_target(tgt)
        face.saccade_t = 0.0
        for _ in range(9):                             # 0.15 s
            face.update(1 / 60)
            ht.update(1 / 60)
            a.update(force=True)
        eye_frac = face.gaze[0] / 40.0
        head_frac = ht.yaw / 40.0
        assert eye_frac > 0.3 and eye_frac > head_frac * 1.5, (eye_frac, head_frac)
    finally:
        a.cleanup()


def test_speech_head_motion(rig):
    a, ht = rig
    ht.speaking_for(2.0)
    vals = []
    for _ in range(60):
        ht.update(1 / 60)
        vals.append(ht.applied[1])
    amp = max(vals) - min(vals)
    assert 0.5 < amp < 8.0                           # visible, not cartoon-sized


# ------------------------------------------------------------------ emotional face motion
def _face(folder="infected_nurse", seed=4):
    from game.characters.face import FaceRig
    a = load_actor(folder)
    f = FaceRig(a, folder, seed=seed)
    return a, f


def test_irregular_and_partial_blinks():
    a, f = _face()
    try:
        depths = []
        for _ in range(int(90 / (1 / 30))):
            f.update(1 / 30)
            if f.blink_phase >= 0:
                depths.append(f.blink_depth)
        iv = np.diff(f.blink_log)
        assert len(iv) >= 12
        assert iv.std() > 0.4                       # irregular timing
        assert min(depths) < 0.85                    # some partial blinks
    finally:
        a.cleanup()


def test_lip_tremble_and_breathing_follow_emotion():
    a, f = _face()
    try:
        cap = []
        f.apply = lambda w: cap.append(w.copy())
        i = f.uidx["lowerLipDown"]
        f.mix_expressions({"crying": 1.0}, blend=0.0)
        for _ in range(60):
            f.update(1 / 60)
        crying = np.array([w[i] for w in cap[-40:]])
        cap.clear()
        f.mix_expressions({"neutral": 1.0}, blend=0.0)
        for _ in range(60):
            f.update(1 / 60)
        calm = np.array([w[i] for w in cap[-40:]])
        assert np.abs(np.diff(crying)).mean() > 3 * np.abs(np.diff(calm)).mean()   # tremble
        assert np.abs(np.diff(crying)).max() < 0.12                                 # small
    finally:
        a.cleanup()


def test_brow_asymmetry_is_subtle():
    a, f = _face()
    try:
        cap = []
        f.apply = lambda w: cap.append(w.copy())
        f.mix_expressions({"fear": 1.0}, blend=0.0)
        for _ in range(10):
            f.update(1 / 60)
        w = cap[-1]
        l, r = w[f.uidx["LeftInnerBrowUp"]], w[f.uidx["RightInnerBrowUp"]]
        ratio = max(l, r) / max(min(l, r), 1e-6)
        assert 1.05 < ratio < 1.5, ratio
    finally:
        a.cleanup()


# ------------------------------------------------------------------ materials / parts
@pytest.mark.parametrize("folder", CHARS)
def test_hair_cards_brows_lashes(folder):
    from game.characters.materials import apply_character_materials
    a = load_actor(folder)
    try:
        geoms = {g.get_name(): g for g in a.find_all_matches("**/+GeomNode")}
        for part in ("hair_cards", "hair_cards_lod", "brows", "lashes", "hair"):
            assert part in geoms, part
        out = apply_character_materials(a, {"char_detail": 1})
        assert out["hair_cards"]["u_alpha_cutoff"] > 0
        assert out["body"]["u_sss"] == 1.0
        assert a.find("**/hair_cards_lod").is_hidden()

        def tris(np_):
            n = 0
            for k in range(np_.node().get_num_geoms()):
                g = np_.node().get_geom(k)
                for p in range(g.get_num_primitives()):
                    n += g.get_primitive(p).decompose().get_num_primitives()
            return n
        near, far = tris(geoms["hair_cards"]), tris(geoms["hair_cards_lod"])
        assert 3000 < near <= 32000, near
        assert far < 0.5 * near, (far, near)
    finally:
        a.cleanup()


@pytest.mark.parametrize("folder", CHARS)
def test_every_part_has_tangents(folder):
    """simplepbr builds its shading normal from the tangent frame: a part without tangents gets a NaN normal
    and no direct light (the Category 1.1 teeth, gums and tongue rendered as flat grey plates)."""
    a = load_actor(folder)
    try:
        missing = []
        for g in a.find_all_matches("**/+GeomNode"):
            for k in range(g.node().get_num_geoms()):
                fmt = g.node().get_geom(k).get_vertex_data().get_format()
                names = [fmt.get_column(i).get_name().get_name() for i in range(fmt.get_num_columns())]
                if "tangent" not in names:
                    missing.append(g.get_name())
        assert not missing, missing
    finally:
        a.cleanup()


@pytest.mark.parametrize("folder", CHARS)
def test_skin_has_normal_and_roughness_maps(folder):
    from panda3d.core import TextureStage
    a = load_actor(folder)
    try:
        body = a.find("**/body")
        modes = set()
        for st in body.find_all_texture_stages():
            modes.add(st.get_mode())
        assert TextureStage.M_normal in modes
        assert TextureStage.M_selector in modes or TextureStage.M_modulate in modes
    finally:
        a.cleanup()


def test_shader_patches_apply_to_simplepbr():
    from game.render import shader_patches as SP
    done = SP.apply()
    for tag in ("soft_spotlight", "no_ibl", "uniforms", "pcf", "alpha_test", "sss_normal", "sss_hair_lighting",
                "hemi_ambient"):
        assert tag in done, tag
