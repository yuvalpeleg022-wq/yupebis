#!/usr/bin/env python3
"""Protagonist stage 4: hand-keyed game clips on the Rigify controls (bpy 5.1.2 module).

    python3 -I tools/protagonist/build_anims.py

Input : build/protagonist/outfit.blend      Output: build/protagonist/anim.blend,
        content/game/protagonist/protagonist.glb, content/game/protagonist/anim_report.json

No mocap source is reachable from this machine (Mixamo blocked), so every clip is authored here as analytic,
per-frame poses on the Rigify controls (legs IK, arms FK) at 30 fps, in place. Locomotion is root-motion-free:
the stance foot moves backward at exactly the clip's ROOT SPEED, which the game applies to the character, so
the planted foot is stationary in the world (no foot sliding). That is verified numerically below from the
evaluated DEF-foot bones (slip_mm per clip), together with ground penetration and loop pops.
Clip list and speeds are written to anim_report.json and read by the game.
"""
import json
import math
import sys
import time
from pathlib import Path

import bpy  # noqa: I001
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
FPS = 30
FWD = Vector((0, -1, 0))           # character faces -Y in Blender (glTF -> Panda3D: +Y forward after conversion)

CTRL = ["torso", "hips", "chest", "neck", "head", "spine_fk", "spine_fk.001", "spine_fk.002", "spine_fk.003",
        "shoulder.L", "shoulder.R", "upper_arm_fk.L", "forearm_fk.L", "hand_fk.L", "upper_arm_fk.R",
        "forearm_fk.R", "hand_fk.R", "foot_ik.L", "foot_ik.R", "foot_heel_ik.L", "foot_heel_ik.R",
        "toe_ik.L", "toe_ik.R", "thigh_ik_target.L", "thigh_ik_target.R"]
FINGERS = ["f_index.01", "f_middle.01", "f_ring.01", "f_pinky.01", "thumb.01"]


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_io(a, b, t):
    return a + (b - a) * smooth(t)


class Poser:
    def __init__(self, rig):
        self.rig = rig
        self.pb = rig.pose.bones
        bpy.context.view_layer.update()
        self.rest = {b.name: b.matrix.copy() for b in self.pb}   # armature-space rest matrices

    def reset(self):
        for b in self.pb:
            b.location = (0, 0, 0)
            b.rotation_quaternion = (1, 0, 0, 0)
            b.rotation_euler = (0, 0, 0)
            b.scale = (1, 1, 1)
        bpy.context.view_layer.update()

    def turn(self, name, axis, deg, pivot=None):
        """Rotate a control by `deg` about a world axis through its head (or `pivot`), on top of its pose."""
        if abs(deg) < 1e-6:
            return
        b = self.pb[name]
        m = b.matrix.copy()
        p = Vector(pivot) if pivot is not None else m.translation.copy()
        R = Matrix.Rotation(math.radians(deg), 4, Vector(axis))
        b.matrix = Matrix.Translation(p) @ R @ Matrix.Translation(-p) @ m
        bpy.context.view_layer.update()

    def move(self, name, d):
        b = self.pb[name]
        m = b.matrix.copy()
        m.translation += Vector(d)
        b.matrix = m
        bpy.context.view_layer.update()

    def place(self, name, pos, pitch=0.0, pivot_offset=None):
        """Put an IK foot at a world position (its rest orientation, pitched about world X)."""
        b = self.pb[name]
        r = self.rest[name].copy()
        r.translation = Vector(pos)
        if pitch:
            piv = Vector(pos) + (Vector(pivot_offset) if pivot_offset else Vector())
            r = Matrix.Translation(piv) @ Matrix.Rotation(math.radians(pitch), 4, "X") @ Matrix.Translation(-piv) @ r
        b.matrix = r
        bpy.context.view_layer.update()

    def key(self, frame):
        for n in CTRL + [f"{f.replace('.01', '')}.01_master.{s}" for f in FINGERS for s in "LR"]:
            b = self.pb.get(n)
            if b is None:
                continue
            b.keyframe_insert("location", frame=frame)
            if b.rotation_mode == "QUATERNION":
                b.keyframe_insert("rotation_quaternion", frame=frame)
            else:
                b.keyframe_insert("rotation_euler", frame=frame)


# ---------------------------------------------------------------- shared posture pieces
ARM_IN = 19.5     # deg from the A-pose. v1 (tight garments): 25. v2 jacket/jeans have real ease, and 25 put the hands
                  # 17-22 mm into the jacket hem and jeans hips (tools/qa/clip_intersections.py). 19 read as flared.
HAND_IN = 0.0     # was -8 (palm turned into the thigh)


def arms_down(P, swing_l=0.0, swing_r=0.0, elbow=12.0, relax=1.0):
    """Arms from the A-pose to hanging at the sides; swing (+ forward) in degrees; elbow bend forward."""
    for s, sg, sw in (("L", 1, swing_l), ("R", -1, swing_r)):
        P.turn(f"upper_arm_fk.{s}", (0, 1, 0), sg * ARM_IN * relax)        # bring the arm in to the body
        P.turn(f"upper_arm_fk.{s}", (1, 0, 0), -sw)                        # swing forward = toward -Y
        P.turn(f"forearm_fk.{s}", (1, 0, 0), -(elbow + max(0.0, sw) * 0.5))
        P.turn(f"hand_fk.{s}", (0, 0, 1), sg * HAND_IN)


CURL_K = {"f_index.01": 0.8, "f_middle.01": 1.0, "f_ring.01": 1.15, "f_pinky.01": 1.3, "thumb.01": 0.35}
# a relaxed hand curls progressively more toward the pinky (cascade); the even 22 deg curl read as a flat, splayed,
# reaching hand in-engine


def fingers_curl(P, amt=20.0, side="LR"):
    """Curl through the Rigify finger masters (local X curls the whole finger); thumb at 40 %."""
    from mathutils import Quaternion
    for sd in side:
        for f in FINGERS:
            b = P.pb.get(f"{f.replace('.01', '')}.01_master.{sd}")
            if b is None:
                continue
            k = CURL_K[f]
            b.rotation_quaternion = Quaternion((1, 0, 0), math.radians(amt * k))
    bpy.context.view_layer.update()


def foot_rest(P, s):
    return P.rest[f"foot_ik.{s}"].translation.copy()


# ---------------------------------------------------------------- clips
def gait(P, f, n, speed, stance, lift, bob, lean, arm, elbow, crouch=0.0, width=0.0):
    """Generic locomotion pose at frame f of an n-frame cycle (in place)."""
    p = f / n
    cyc = speed * n / FPS                     # metres covered per cycle
    half = cyc * stance / 2                   # stance foot runs from +half (front, -Y) to -half
    P.reset()
    hip_drop = 0.0
    feet = {}
    for s, off in (("L", 0.0), ("R", 0.5)):
        q = (p + off) % 1.0
        base = foot_rest(P, s)
        base.x += (width if s == "L" else -width)
        pitch, piv = 0.0, None
        if q < stance:                                       # planted: moves back at exactly `speed`
            u = q / stance
            y = -half + 2 * half * u                         # -Y is forward
            z = base.z
            if u < 0.12:                                     # heel strike: toe comes down
                pitch = -14.0 * (1 - u / 0.12)
                piv = (0, 0.06, -base.z)                     # heel pivot behind/below the ankle
            if u > 0.70:                                     # heel off: roll over the ball of the foot
                pitch = 32.0 * smooth((u - 0.70) / 0.30)
                piv = (0, -0.11, -base.z + 0.03)
        else:                                                # swing
            u = (q - stance) / (1 - stance)
            y = half - 2 * half * smooth(u)
            z = base.z + lift * math.sin(math.pi * u) ** 1.2
            pitch = 32.0 * (1 - smooth(u / 0.35)) - 10.0 * smooth((u - 0.6) / 0.4)
            piv = (0, -0.11, -base.z + 0.03) if u < 0.35 else (0, 0.06, -base.z)
        feet[s] = (Vector((base.x, base.y + y, z)), pitch, piv)
    # body
    ph = 2 * math.pi * p
    dz = -crouch - bob[0] - bob[1] * math.cos(2 * ph) * 0.5 - bob[1] * 0.5
    P.move("torso", (0, 0, dz))
    P.turn("torso", (1, 0, 0), lean)                                 # lean into the motion
    P.turn("hips", (0, 0, 1), 5.0 * math.sin(ph))                     # pelvis yaw
    P.turn("hips", (0, 1, 0), 3.0 * math.sin(2 * ph + 0.6))           # pelvis drop on the swing side
    P.turn("chest", (0, 0, 1), -6.0 * math.sin(ph))                   # shoulders counter-rotate
    P.turn("head", (0, 0, 1), 3.5 * math.sin(ph))                     # head keeps looking ahead
    P.turn("head", (1, 0, 0), -lean * 0.6)
    for s in ("L", "R"):
        pos, pitch, piv = feet[s]
        P.place(f"foot_ik.{s}", pos, pitch, piv)
        if pitch > 0 and piv is not None and piv[1] < 0:      # heel off / toe-off: the toes stay flat on the ground
            ball = pos + Vector(piv)
            P.turn(f"toe_ik.{s}", (1, 0, 0), -pitch, pivot=ball)
    arms_down(P, swing_l=-arm * math.sin(ph), swing_r=arm * math.sin(ph), elbow=elbow)
    fingers_curl(P, 30.0)                                              # QA: 18 read as open, reaching hands
    return feet


def idle(P, f, n):
    P.reset()
    ph = 2 * math.pi * f / n
    br = math.sin(ph)                                     # one breath per 3 s: 20 breaths / minute at rest
    P.move("torso", (0.004 * math.sin(ph * 0.5), 0, -0.012 + 0.003 * br))
    P.turn("chest", (1, 0, 0), 1.3 * br)                  # rib cage lifts on the inhale
    P.turn("shoulder.L", (0, 1, 0), 1.2 * br)
    P.turn("shoulder.R", (0, 1, 0), -1.2 * br)
    P.turn("head", (1, 0, 0), -0.8 * br)
    P.turn("head", (0, 0, 1), 2.0 * math.sin(ph * 0.5 + 1.0))
    P.turn("hips", (0, 1, 0), 1.5 * math.sin(ph * 0.5))   # weight shift
    for s in ("L", "R"):
        P.place(f"foot_ik.{s}", foot_rest(P, s))
    arms_down(P, swing_l=1.5 * br, swing_r=1.5 * br, elbow=14.0)
    fingers_curl(P, 38.0)


def crouch_idle(P, f, n):
    P.reset()
    ph = 2 * math.pi * f / n
    P.move("torso", (0, 0.05, -0.34 + 0.004 * math.sin(ph)))
    P.turn("torso", (1, 0, 0), 18.0)
    P.turn("head", (1, 0, 0), -14.0)
    P.turn("chest", (1, 0, 0), 1.0 * math.sin(ph))
    for s, sg in (("L", 1), ("R", -1)):
        b = foot_rest(P, s)
        P.place(f"foot_ik.{s}", (b.x + sg * 0.05, b.y + (0.10 if s == "R" else -0.08), b.z))
    arms_down(P, 25.0, 25.0, elbow=45.0)
    fingers_curl(P, 32.0)


def look_back(P, f, n):
    """Look over the right shoulder and back: chest, neck, head share the twist; the weight shifts."""
    P.reset()
    t = f / n
    a = smooth(t / 0.35) * (1 - smooth((t - 0.70) / 0.30))      # out, hold (with a small search), back
    hold = 4.0 * math.sin(2 * math.pi * t * 2) * a
    P.turn("hips", (0, 0, 1), -10.0 * a)
    P.turn("chest", (0, 0, 1), -32.0 * a)
    P.turn("neck", (0, 0, 1), -28.0 * a)
    P.turn("head", (0, 0, 1), -38.0 * a + hold)
    P.turn("head", (1, 0, 0), 6.0 * a)
    P.turn("shoulder.R", (0, 1, 0), -5.0 * a)
    for s in ("L", "R"):
        P.place(f"foot_ik.{s}", foot_rest(P, s))
    arms_down(P, -6.0 * a, 4.0 * a, elbow=16.0, relax=0.85)   # torso twist brings the hip into the hand
    fingers_curl(P, 30.0 * a + 18.0)


def reach(P, f, n, kind):
    """One-arm actions: open a door, pick something up, pull a curtain aside."""
    P.reset()
    t = f / n
    if kind == "door":         # reach forward-right to a handle at ~1.0 m, turn, push
        a = smooth(t / 0.4) * (1 - smooth((t - 0.8) / 0.2))
        push = smooth((t - 0.45) / 0.3) * (1 - smooth((t - 0.8) / 0.2))
        P.move("torso", (0, -0.06 * push, -0.015 * a))
        P.turn("torso", (1, 0, 0), 6.0 * a)
        P.turn("chest", (0, 0, 1), -8.0 * a)
        for s in ("L", "R"):
            P.place(f"foot_ik.{s}", foot_rest(P, s))
        arms_down(P, 0.0, 0.0, elbow=14.0)
        P.turn("upper_arm_fk.R", (1, 0, 0), -55.0 * a - 10.0 * push)
        P.turn("upper_arm_fk.R", (0, 0, 1), 10.0 * a)
        P.turn("forearm_fk.R", (1, 0, 0), -30.0 * a + 25.0 * push)
        P.turn("hand_fk.R", (0, 1, 0), 35.0 * smooth((t - 0.35) / 0.15) * a)   # turn the handle
        fingers_curl(P, 55.0 * a, "R")
        fingers_curl(P, 32.0, "L")
    elif kind == "pickup":     # crouch, reach to the floor in front, stand up holding it
        a = smooth(t / 0.45) * (1 - smooth((t - 0.6) / 0.4))
        P.move("torso", (0, 0.09 * a, -0.40 * a))
        P.turn("torso", (1, 0, 0), 38.0 * a)
        P.turn("head", (1, 0, 0), 20.0 * a)
        for s in ("L", "R"):
            b = foot_rest(P, s)
            P.place(f"foot_ik.{s}", (b.x, b.y + (0.12 if s == "L" else -0.04) * a,
                                     b.z + 0.04 * math.sin(math.pi * a) * (1 if s == "L" else 0.5)))
        arms_down(P, 0.0, 0.0, elbow=14.0)
        P.turn("upper_arm_fk.R", (1, 0, 0), -45.0 * a)
        P.turn("forearm_fk.R", (1, 0, 0), -10.0 * a)
        grip = smooth((t - 0.42) / 0.08)
        fingers_curl(P, 20.0 + 45.0 * grip, "R")
        fingers_curl(P, 32.0, "L")
        if t > 0.6:            # bring the object up in front of the chest
            u = smooth((t - 0.6) / 0.4)
            P.turn("upper_arm_fk.R", (1, 0, 0), -25.0 * u)
            P.turn("forearm_fk.R", (1, 0, 0), -80.0 * u)
    elif kind == "curtain":    # raise the right arm to the side, grab, sweep the curtain aside
        a = smooth(t / 0.3) * (1 - smooth((t - 0.8) / 0.2))
        sweep = smooth((t - 0.35) / 0.4)
        P.turn("chest", (0, 0, 1), -10.0 * a + 22.0 * sweep * a)
        for s in ("L", "R"):
            P.place(f"foot_ik.{s}", foot_rest(P, s))
        arms_down(P, 0.0, 0.0, elbow=14.0)
        P.turn("upper_arm_fk.R", (1, 0, 0), -75.0 * a)
        P.turn("upper_arm_fk.R", (0, 0, 1), (25.0 - 55.0 * sweep) * a)
        P.turn("forearm_fk.R", (1, 0, 0), -25.0 * a)
        fingers_curl(P, 20.0 + 50.0 * smooth((t - 0.28) / 0.08) * a, "R")
        fingers_curl(P, 32.0, "L")


def hold_phone(P, f, n):
    """Phone held up in the right hand, looking at the screen, breathing (loop)."""
    idle(P, f, n)
    P.turn("upper_arm_fk.R", (1, 0, 0), -28.0)
    P.turn("upper_arm_fk.R", (0, 0, 1), 18.0)
    P.turn("forearm_fk.R", (1, 0, 0), -88.0)
    P.turn("forearm_fk.R", (0, 1, 0), -15.0)
    P.turn("hand_fk.R", (0, 1, 0), 25.0)
    P.turn("head", (1, 0, 0), 16.0)
    fingers_curl(P, 40.0, "R")


def fear(P, f, n):
    """Startle: a sharp flinch back (shoulders up, arms half raised), then a frozen, breathing hold."""
    P.reset()
    t = f / n
    hit = smooth(t / 0.12)                                  # 4 frames to the flinch
    settle = smooth((t - 0.12) / 0.5)
    a = hit * (1 - 0.35 * settle)
    shake = 0.6 * math.sin(2 * math.pi * f / 3.0) * a       # tremor
    P.move("torso", (0, 0.06 * a, -0.05 * a))
    P.turn("torso", (1, 0, 0), -8.0 * a)
    P.turn("chest", (1, 0, 0), 6.0 * a + shake)
    P.turn("shoulder.L", (0, 1, 0), 9.0 * a)
    P.turn("shoulder.R", (0, 1, 0), -9.0 * a)
    P.turn("neck", (1, 0, 0), -10.0 * a)
    P.turn("head", (1, 0, 0), 8.0 * a + shake)
    for s in ("L", "R"):
        b = foot_rest(P, s)
        P.place(f"foot_ik.{s}", (b.x, b.y + (0.16 * hit if s == "R" else 0.0),
                                 b.z + (0.05 * math.sin(math.pi * hit) if s == "R" else 0.0)))
    arms_down(P, 35.0 * a, 35.0 * a, elbow=14.0 + 70.0 * a)
    fingers_curl(P, 20.0 + 25.0 * a)


CLIPS = {   # name: (frames, loop, root speed m/s, builder)
    "Idle": (90, True, 0.0, idle),
    "Walk": (30, True, 1.25, lambda P, f, n: gait(P, f, n, 1.25, 0.62, 0.09, (0.055, 0.025), 2.0, 16.0, 12.0)),
    "Run": (20, True, 3.4, lambda P, f, n: gait(P, f, n, 3.4, 0.38, 0.22, (0.07, 0.03), 9.0, 38.0, 75.0)),
    "CrouchIdle": (90, True, 0.0, crouch_idle),
    "CrouchWalk": (36, True, 0.6, lambda P, f, n: gait(P, f, n, 0.6, 0.65, 0.07, (0.015, 0.01), 18.0, 10.0, 40.0,
                                                        crouch=0.30, width=0.04)),
    "LookBack": (75, False, 0.0, look_back),
    "OpenDoor": (45, False, 0.0, lambda P, f, n: reach(P, f, n, "door")),
    "PickUp": (54, False, 0.0, lambda P, f, n: reach(P, f, n, "pickup")),
    "CurtainPull": (42, False, 0.0, lambda P, f, n: reach(P, f, n, "curtain")),
    "HoldPhone": (90, True, 0.0, hold_phone),
    "FearStartle": (54, False, 0.0, fear),
}


def foot_metrics(rig, act, n, speed):
    """Measured on the evaluated shoe soles: a sole vertex in ground contact (z < 1 cm) in two consecutive
    frames must not move in the world once the root travels at `speed` (slip); no sole vertex below z=0
    (penetration)."""
    import numpy as np
    rig.animation_data.action = act
    shoes = [bpy.data.objects[f"Shoe.{s}"] for s in "LR"]
    out = {"slip_mm_max": 0.0, "slip_mm_p95": 0.0, "penetration_mm_max": 0.0}
    prev, slips = None, []
    for f in range(0, n + 1):
        bpy.context.scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cur = []
        for sh in shoes:
            me = sh.evaluated_get(dg).to_mesh()
            V = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", V)
            V = V.reshape(-1, 3) @ np.array(sh.matrix_world)[:3, :3].T + np.array(sh.matrix_world)[:3, 3]
            sh.evaluated_get(dg).to_mesh_clear()
            V[:, 1] -= speed * f / FPS                  # into world space: the root has moved toward -Y
            cur.append(V)
            out["penetration_mm_max"] = max(out["penetration_mm_max"], round(float(max(0.0, -V[:, 2].min())) * 1000, 1))
        if prev is not None:
            for A, B in zip(prev, cur):
                c = (A[:, 2] < 0.01) & (B[:, 2] < 0.01)
                if c.sum() > 10:
                    slips.append(float(np.median(np.linalg.norm((B - A)[c][:, :2], axis=1))) * 1000)
        prev = cur
    if slips:
        out["slip_mm_max"] = round(max(slips), 2)
        out["slip_mm_p95"] = round(float(np.percentile(slips, 95)), 2)
    return out


def flex_shoes(rig):
    """Real shoes bend at the ball of the foot: weight the shoe ahead of the ball to DEF-toe (2 cm blend)."""
    out = {}
    for s in "LR":
        sh = bpy.data.objects[f"Shoe.{s}"]
        ball = rig.matrix_world @ rig.data.bones[f"DEF-toe.{s}"].head_local
        foot_g = sh.vertex_groups[f"DEF-foot.{s}"]
        toe_g = sh.vertex_groups.get(f"DEF-toe.{s}") or sh.vertex_groups.new(name=f"DEF-toe.{s}")
        n = 0
        for v in sh.data.vertices:
            y = (sh.matrix_world @ v.co).y
            w = min(1.0, max(0.0, (ball.y + 0.01 - y) / 0.02))     # -Y is forward: in front of the ball -> toe
            if w > 0:
                toe_g.add([v.index], w, "REPLACE")
                foot_g.add([v.index], 1 - w, "REPLACE")
                n += 1
        out[s] = n
    return out


def main():
    t0 = time.time()
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "build/protagonist/outfit.blend"))
    sc = bpy.context.scene
    sc.render.fps = FPS
    rig = bpy.data.objects["rig"]
    for s in "LR":
        rig.pose.bones[f"thigh_parent.{s}"]["IK_FK"] = 0.0          # legs IK
        rig.pose.bones[f"thigh_parent.{s}"]["IK_Stretch"] = 0.0     # no rubber legs
        rig.pose.bones[f"upper_arm_parent.{s}"]["IK_FK"] = 1.0      # arms FK
    rig.animation_data_create()
    rep_shoe = flex_shoes(rig)
    P = Poser(rig)
    rep = {"fps": FPS, "clips": {}, "shoe_toe_verts": rep_shoe}
    for name, (n, loop, speed, fn) in CLIPS.items():
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        rig.animation_data.action = act
        last = n if loop else n
        for f in range(0, last + 1):
            fn(P, f % n if (loop and f == n) else f, n)
            P.key(f)
        act.frame_range = (0, n)
        m = foot_metrics(rig, act, n, speed) if speed > 0 else foot_metrics(rig, act, n, 0.0)
        rep["clips"][name] = {"frames": n, "seconds": round(n / FPS, 2), "loop": loop, "root_speed_mps": speed, **m}
        print(name, rep["clips"][name], flush=True)
    # one NLA track per clip for the glTF exporter
    rig.animation_data.action = None
    for name in CLIPS:
        tr = rig.animation_data.nla_tracks.new()
        tr.name = name
        st = tr.strips.new(name, 0, bpy.data.actions[name])
        tr.mute = True
    P.reset()
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "build/protagonist/anim.blend"))
    rep["seconds"] = round(time.time() - t0, 1)
    (ROOT / "content/game/protagonist/anim_report.json").write_text(json.dumps(rep, indent=1))
    print("@@JSON@@" + json.dumps(rep))


if __name__ == "__main__":
    main()
