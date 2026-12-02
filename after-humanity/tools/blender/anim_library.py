"""Procedural animation authoring for AFTER HUMANITY characters (Blender 5.x).

Every clip is evaluated per frame from a small set of *pose parameters*:

    pelvis offset/rotation, spine/neck/head bends, leg IK targets (ankle
    position, foot pitch, knee pole), arm IK targets (wrist position in chest
    space, elbow pole, hand aim), finger curl, jaw.

Legs and arms are solved with an analytic two-bone IK so planted feet stay
exactly where they were put (in-place clips: stance feet slide backwards at
exactly the locomotion speed, which the game cancels by moving the root at
that speed -> no foot sliding in world space).  The solved pose is keyed as
FK quaternions on every frame and pushed to its own NLA track for export.

Clip sets:  "infected" (Okafor) and "survivor" (Daniel, incl. first-person
"fp_examine_hands").
"""
from __future__ import annotations

import math

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

UP = Vector((0, 0, 1))
FWD = Vector((0, 1, 0))


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def lerpv(a, b, t):
    return Vector(a).lerp(Vector(b), t)


def two_bone(a: Vector, c: Vector, l1: float, l2: float, pole: Vector) -> Vector:
    ac = c - a
    d = max(min(ac.length, (l1 + l2) * 0.999), abs(l1 - l2) * 1.001 + 1e-4)
    n = ac.normalized()
    cos_a = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
    sin_a = math.sqrt(max(0.0, 1 - cos_a * cos_a))
    perp = pole - n * pole.dot(n)
    if perp.length < 1e-6:
        perp = FWD - n * FWD.dot(n)
    perp.normalize()
    return a + n * (l1 * cos_a) + perp * (l1 * sin_a)


class Poser:
    def __init__(self, rig, L, H):
        self.rig, self.L, self.H = rig, L, H
        self.pb = rig.pose.bones
        self.bones = rig.data.bones
        for p in self.pb:
            p.rotation_mode = "QUATERNION"
        self.len = {b.name: b.length for b in self.bones}
        self.rest = {b.name: b.matrix_local.copy() for b in self.bones}
        self.rest_rot = {k: m.to_3x3() for k, m in self.rest.items()}
        self.has_fingers = "index_01_l" in self.pb

    # ---- primitives
    def reset(self):
        for p in self.pb:
            p.rotation_quaternion = (1, 0, 0, 0)
            p.location = (0, 0, 0)
            p.scale = (1, 1, 1)

    def update(self):
        bpy.context.view_layer.update()

    def basis_world(self, name):
        b = self.bones[name]
        if b.parent is None:
            return b.matrix_local.to_3x3()
        P = self.pb[b.parent.name].matrix.to_3x3()
        rel = b.parent.matrix_local.to_3x3().inverted() @ b.matrix_local.to_3x3()
        return P @ rel

    def aim(self, name, direction, twist=0.0):
        self.update()
        B = self.basis_world(name)
        local = (B.inverted() @ Vector(direction)).normalized()
        q = Vector((0, 1, 0)).rotation_difference(local)
        if twist:
            q = q @ Quaternion((0, 1, 0), twist)
        self.pb[name].rotation_quaternion = q

    def orient(self, name, R):
        self.update()
        B = self.basis_world(name)
        self.pb[name].rotation_quaternion = (B.inverted() @ R).to_quaternion()

    def local(self, name, x=0.0, y=0.0, z=0.0):
        if name in self.pb:
            self.pb[name].rotation_quaternion = Euler(
                (math.radians(x), math.radians(y), math.radians(z)), "YXZ").to_quaternion()

    def head(self, name):
        self.update()
        return self.pb[name].head.copy()

    def chest_delta(self):
        self.update()
        return self.pb["spine_03"].matrix @ self.rest["spine_03"].inverted()

    def head_delta(self):
        self.update()
        return self.pb["head"].matrix @ self.rest["head"].inverted()

    # ---- body parts
    def set_pelvis(self, offset, pitch=0.0, roll=0.0, yaw=0.0):
        p = self.pb["pelvis"]
        B = self.rest_rot["pelvis"]
        p.location = B.inverted() @ Vector(offset)
        R = (Matrix.Rotation(math.radians(yaw), 3, "Z") @ Matrix.Rotation(math.radians(roll), 3, "Y")
             @ Matrix.Rotation(math.radians(pitch), 3, "X"))
        p.rotation_quaternion = (B.inverted() @ R @ B).to_quaternion()

    def set_spine(self, bends):
        """bends: list of (flex, twist, side) degrees for spine_01..03, neck, head."""
        for name, (fx, tw, sd) in zip(("spine_01", "spine_02", "spine_03", "neck_01", "head"), bends):
            self.local(name, fx, tw, sd)

    def leg(self, s, ankle, pitch=0.0, pole=FWD):
        hip = self.head(f"thigh_{s}")
        ankle = Vector(ankle)
        knee = two_bone(hip, ankle, self.len[f"thigh_{s}"], self.len[f"calf_{s}"], Vector(pole))
        self.aim(f"thigh_{s}", knee - hip)
        self.aim(f"calf_{s}", ankle - knee)
        R = Matrix.Rotation(math.radians(pitch), 3, "X") @ self.rest_rot[f"foot_{s}"]
        self.orient(f"foot_{s}", R)

    def arm(self, s, wrist_chest, pole=Vector((0, -1, -0.3)), hand_aim=None, hand_twist=0.0,
            clav=(0.0, 0.0)):
        """wrist_chest: wrist target expressed in rest-pose space, carried by the chest."""
        self.local(f"clavicle_{s}", clav[0], 0, clav[1])
        Cd = self.chest_delta()
        sh = self.head(f"upperarm_{s}")
        target = Cd @ Vector(wrist_chest)
        pole_w = (Cd.to_3x3() @ Vector(pole))
        el = two_bone(sh, target, self.len[f"upperarm_{s}"], self.len[f"lowerarm_{s}"], pole_w)
        self.aim(f"upperarm_{s}", el - sh)
        self.aim(f"lowerarm_{s}", target - el)
        if hand_aim is not None:
            self.aim(f"hand_{s}", Cd.to_3x3() @ Vector(hand_aim), hand_twist)
        else:
            self.pb[f"hand_{s}"].rotation_quaternion = Quaternion((0, 1, 0), hand_twist)

    def fingers(self, s, curl, thumb=None, spread=0.0):
        if not self.has_fingers:
            return
        sign = -1 if s == "l" else 1
        for i, f in enumerate(("index", "middle", "ring", "pinky")):
            c = curl * (1.0 + 0.08 * i)
            self.local(f"{f}_01_{s}", 0, 0, sign * c * 0.8 + sign * spread * (i - 1.5) * -4)
            self.local(f"{f}_02_{s}", 0, 0, sign * c * 1.0)
            self.local(f"{f}_03_{s}", 0, 0, sign * c * 0.7)
        t = curl * 0.5 if thumb is None else thumb
        self.local(f"thumb_01_{s}", 0, 0, sign * t * 0.5)
        self.local(f"thumb_02_{s}", 0, 0, sign * t * 0.7)
        self.local(f"thumb_03_{s}", 0, 0, sign * t * 0.6)

    def fingers_ind(self, s, curls, thumb=None, spread=0.0):
        """Independent articulation: curls = [index, middle, ring, pinky] degrees."""
        if not self.has_fingers:
            return
        sign = -1 if s == "l" else 1
        for i, (f, c) in enumerate(zip(("index", "middle", "ring", "pinky"), curls)):
            self.local(f"{f}_01_{s}", 0, 0, sign * c * 0.8 + sign * spread * (i - 1.5) * -4)
            self.local(f"{f}_02_{s}", 0, 0, sign * c * 1.05)
            self.local(f"{f}_03_{s}", 0, 0, sign * c * 0.75)
        t = (sum(curls) / 4) * 0.5 if thumb is None else thumb
        self.local(f"thumb_01_{s}", 0, 0, sign * t * 0.5)
        self.local(f"thumb_02_{s}", 0, 0, sign * t * 0.7)
        self.local(f"thumb_03_{s}", 0, 0, sign * t * 0.6)

    # ---- helpers producing rest-space targets
    def hang_wrist(self, s, pitch=0.0, abd=0.0, elbow=10.0):
        """FK-style wrist target (rest space): arm hangs, pitched fwd/back, abducted, elbow bent."""
        sign = -1 if s == "l" else 1
        sh = Vector(self.rest[f"upperarm_{s}"].translation)
        l1, l2 = self.len[f"upperarm_{s}"], self.len[f"lowerarm_{s}"]
        d1 = Matrix.Rotation(math.radians(pitch), 3, "X") @ Matrix.Rotation(math.radians(-sign * abd), 3, "Y") @ Vector((0, 0, -1))
        d2 = Matrix.Rotation(math.radians(pitch + elbow), 3, "X") @ Matrix.Rotation(math.radians(-sign * abd * 0.6), 3, "Y") @ Vector((0, 0, -1))
        return sh + d1 * l1 + d2 * l2

    def rest_ankle(self, s):
        return Vector(self.rest[f"foot_{s}"].translation)

    def key_all(self, frame):
        for p in self.pb:
            p.keyframe_insert("rotation_quaternion", frame=frame, group=p.name)
            if p.name in ("pelvis", "root"):
                p.keyframe_insert("location", frame=frame, group=p.name)


# ============================================================ pose parameter model
def base_params(P: Poser, infected=True):
    """Neutral standing parameters."""
    prm = {
        "pelvis": Vector((0, 0, -0.012 * P.H)), "prot": (0.0, 0.0, 0.0),
        "spine": [(2, 0, 0), (3, 0, 0), (3, 0, 0), (4, 0, 0), (3, 0, 0)],
        "ankle": {s: P.rest_ankle(s) + Vector((0, 0, 0)) for s in ("l", "r")},
        "fpitch": {"l": 0.0, "r": 0.0},
        "kpole": {"l": Vector((0.1, 1, 0)), "r": Vector((-0.1, 1, 0))},
        "wrist": {s: P.hang_wrist(s, pitch=4, abd=6, elbow=14) for s in ("l", "r")},
        "epole": {"l": Vector((-0.4, -1, -0.2)), "r": Vector((0.4, -1, -0.2))},
        "haim": {"l": None, "r": None}, "htwist": {"l": 0.0, "r": 0.0},
        "clav": {"l": (0, 0), "r": (0, 0)},
        "curl": {"l": 18.0, "r": 18.0},
        "jaw": 0.0,
    }
    if infected:
        prm["spine"] = [(4, 0, 0), (7, 0, 1), (8, 0, 1), (8, 0, 3), (6, 0, 6)]
        prm["clav"] = {"l": (4, -3), "r": (6, 3)}
        prm["curl"] = {"l": 26.0, "r": 32.0}
    return prm


def tremble(prm, t, amp=1.0, seed=0.0):
    """Involuntary tremor: small high-frequency noise on spine, head, wrists and finger curl."""
    def n(f, ph):
        return math.sin(2 * math.pi * f * t + ph + seed) * 0.6 + math.sin(2 * math.pi * f * 1.73 * t + ph * 2.1 + seed) * 0.4
    sp = prm["spine"]
    prm["spine"] = [(a + amp * 0.8 * n(7.1, i), b + amp * 0.6 * n(6.3, i + 2), c + amp * 0.5 * n(8.2, i + 4))
                    for i, (a, b, c) in enumerate(sp)]
    for k, s in enumerate(("l", "r")):
        prm["wrist"][s] = prm["wrist"][s] + Vector((amp * 0.0025 * n(9.0, k), amp * 0.002 * n(8.1, k + 1),
                                                    amp * 0.0025 * n(10.3, k + 2)))
        prm["curl"][s] = prm["curl"][s] + amp * 2.0 * n(11.0, k + 3)
    return prm


def copy_params(p):
    out = {}
    for k, v in p.items():
        if isinstance(v, dict):
            out[k] = {kk: (vv.copy() if isinstance(vv, Vector) else (list(vv) if isinstance(vv, list) else vv))
                      for kk, vv in v.items()}
        elif isinstance(v, list):
            out[k] = list(v)
        elif isinstance(v, Vector):
            out[k] = v.copy()
        else:
            out[k] = v
    return out


def blend_params(a, b, t):
    out = copy_params(a)
    out["pelvis"] = a["pelvis"].lerp(b["pelvis"], t)
    out["prot"] = tuple(lerp(x, y, t) for x, y in zip(a["prot"], b["prot"]))
    out["spine"] = [tuple(lerp(x, y, t) for x, y in zip(sa, sb)) for sa, sb in zip(a["spine"], b["spine"])]
    out["jaw"] = lerp(a["jaw"], b["jaw"], t)
    for s in ("l", "r"):
        out["ankle"][s] = a["ankle"][s].lerp(b["ankle"][s], t)
        out["fpitch"][s] = lerp(a["fpitch"][s], b["fpitch"][s], t)
        out["kpole"][s] = a["kpole"][s].lerp(b["kpole"][s], t)
        out["wrist"][s] = a["wrist"][s].lerp(b["wrist"][s], t)
        out["epole"][s] = a["epole"][s].lerp(b["epole"][s], t)
        ha, hb = a["haim"][s], b["haim"][s]
        out["haim"][s] = (ha.lerp(hb, t) if ha is not None and hb is not None else (hb if t > 0.5 else ha))
        out["htwist"][s] = lerp(a["htwist"][s], b["htwist"][s], t)
        out["clav"][s] = tuple(lerp(x, y, t) for x, y in zip(a["clav"][s], b["clav"][s]))
        out["curl"][s] = lerp(a["curl"][s], b["curl"][s], t)
    return out


def apply_params(P: Poser, prm):
    P.reset()
    P.set_pelvis(prm["pelvis"], *prm["prot"])
    P.set_spine(prm["spine"])
    for s in ("l", "r"):
        P.leg(s, prm["ankle"][s], prm["fpitch"][s], prm["kpole"][s])
    for s in ("l", "r"):
        P.arm(s, prm["wrist"][s], prm["epole"][s], prm["haim"][s], prm["htwist"][s], prm["clav"][s])
        fi = prm.get("fingers", {}).get(s)
        if fi is not None:
            P.fingers_ind(s, fi, prm.get("thumb", {}).get(s))
        else:
            P.fingers(s, prm["curl"][s])
    if "jaw" in P.pb:
        P.local("jaw", prm["jaw"], 0, 0)


# =================================================================== clip writer
class ClipWriter:
    def __init__(self, P: Poser, fps: int):
        self.P, self.fps = P, fps
        self.rig = P.rig
        self.clips = {}

    def write(self, name, n_frames, fn, loop=False):
        rig = self.rig
        if rig.animation_data is None:
            rig.animation_data_create()
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        rig.animation_data.action = act
        last = n_frames if loop else n_frames - 1
        for f in range(0, last + 1):
            t = f / self.fps
            u = (f % n_frames) / n_frames if loop else f / max(1, n_frames - 1)
            fn(t, u, f)
            self.P.key_all(f)
        # push to its own NLA track so the glTF exporter writes one animation per clip
        track = rig.animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 0, act)
        strip.name = name
        track.mute = True
        rig.animation_data.action = None
        self.clips[name] = {"frames": last + 1, "fps": self.fps, "loop": loop,
                            "duration": round(last / self.fps, 3)}
        print("[anim] clip", name, self.clips[name], flush=True)


# =============================================================== locomotion core
def gait(P: Poser, base, u, speed, period, stance, lift, stride_scale=1.0, kick=0.0,
         bob=0.012, sway=0.018, yaw_amp=5.0, arm_amp=12.0, elbow=(14, 28), lean=0.0,
         lowering=0.025, limp=0.0):
    """Return gait params at normalised cycle time u (0..1) for an in-place clip."""
    prm = copy_params(base)
    H = P.H
    D = speed * period                 # body travel per cycle
    Ls = D * stance                    # stance foot travel (backwards)
    for s, off in (("l", 0.0), ("r", 0.5)):
        p = (u + off) % 1.0
        a0 = P.rest_ankle(s)
        if p < stance:                 # stance: foot planted, moves back at speed
            k = p / stance
            y = Ls * (0.5 - k) * stride_scale
            z = a0.z
            pitch = 0.0
            if k < 0.12:               # heel strike -> flat
                pitch = lerp(10.0, 0.0, smooth(k / 0.12))
            elif k > 0.70:             # heel rise before toe-off, pivot on the ball
                r = smooth((k - 0.70) / 0.30)
                pitch = -22.0 * r
                foot_len = P.len[f"foot_{s}"]
                z = a0.z + foot_len * math.sin(math.radians(-pitch)) * 0.9
            ank = Vector((a0.x, a0.y + y, z))
        else:                          # swing
            k = (p - stance) / (1 - stance)
            e = smooth(k)
            y = lerp(-Ls * 0.5, Ls * 0.5, e) * stride_scale
            h = math.sin(math.pi * k)
            z = a0.z + lift * h + kick * math.sin(math.pi * min(1, k * 1.6)) * (1 - k)
            y -= kick * 0.6 * math.sin(math.pi * min(1, k * 1.4)) * (1 - k)
            pitch = lerp(-22.0, 8.0, smooth(k * 1.2))
            ank = Vector((a0.x, a0.y + y, z))
        prm["ankle"][s] = ank
        prm["fpitch"][s] = pitch
    ph = 2 * math.pi * u
    prm["pelvis"] = base["pelvis"] + Vector((
        -sway * math.sin(ph),
        0.0,
        -lowering * H * 0.6 - bob * math.cos(2 * ph) - limp * max(0, math.sin(ph)) * 0.02))
    prm["prot"] = (lean * 0.3, 2.5 * math.sin(ph) * (sway / 0.018), -yaw_amp * math.cos(ph))
    sp = base["spine"]
    prm["spine"] = [
        (sp[0][0] + lean * 0.3, sp[0][1] + yaw_amp * 0.5 * math.cos(ph), sp[0][2]),
        (sp[1][0] + lean * 0.4, sp[1][1] + yaw_amp * 0.5 * math.cos(ph), sp[1][2] - 1.5 * math.sin(ph)),
        (sp[2][0] + lean * 0.3 + 1.0 * math.cos(2 * ph), sp[2][1] + yaw_amp * 0.4 * math.cos(ph), sp[2][2]),
        (sp[3][0] - lean * 0.3, sp[3][1] - yaw_amp * 0.3 * math.cos(ph), sp[3][2]),
        (sp[4][0] - lean * 0.2 - 1.0 * math.cos(2 * ph), sp[4][1], sp[4][2]),
    ]
    for s, sgn in (("l", -1.0), ("r", 1.0)):
        swing = arm_amp * sgn * math.cos(ph)            # opposite to same-side leg
        fwdness = max(0.0, sgn * math.cos(ph))
        el = lerp(elbow[0], elbow[1], fwdness)
        if limp and s == "r":
            swing *= 0.4
        prm["wrist"][s] = P.hang_wrist(s, pitch=swing + 3, abd=7, elbow=el)
    return prm


# ===================================================================== clip sets
def infected_clips(P: Poser, W: ClipWriter):
    H, fps = P.H, W.fps
    base = base_params(P, infected=True)

    # ---------------------------------------------------------------- idle
    def idle(t, u, f):
        prm = copy_params(base)
        ph = 2 * math.pi * u
        prm["pelvis"] = base["pelvis"] + Vector((0.012 * math.sin(ph), 0, -0.004 * math.cos(2 * ph)))
        prm["prot"] = (0, 1.5 * math.sin(ph), 1.5 * math.sin(ph + 1))
        breath = math.sin(2 * ph * 2)  # 2 breaths per 4 s loop... ragged
        sp = base["spine"]
        prm["spine"] = [sp[0], (sp[1][0] + 1.2 * breath, sp[1][1], sp[1][2]),
                        (sp[2][0] + 1.5 * breath, sp[2][1], sp[2][2]),
                        (sp[3][0], 3 * math.sin(ph), sp[3][2]),
                        (sp[4][0] + 2 * math.sin(ph * 2 + 0.5), -4 * math.sin(ph + 0.3), sp[4][2] + 3 * math.sin(ph))]
        # a single involuntary head twitch around 60-65 % of the loop
        tw = math.exp(-((u - 0.62) / 0.015) ** 2)
        prm["spine"][4] = (prm["spine"][4][0] + 6 * tw, prm["spine"][4][1] + 12 * tw, prm["spine"][4][2] - 8 * tw)
        prm["clav"] = {"l": (4, -3 + 1.5 * breath), "r": (6, 3 - 1.5 * breath)}
        apply_params(P, prm)
    W.write("idle", 4 * fps, idle, loop=True)

    # ---------------------------------------------------------------- walk (shamble)
    walk_speed, walk_T = 0.95, 1.25
    def walk(t, u, f):
        prm = gait(P, base, u, walk_speed, walk_T, stance=0.62, lift=0.035, bob=0.010, sway=0.022,
                   yaw_amp=5.0, arm_amp=9.0, elbow=(16, 26), lean=6.0, limp=0.6)
        apply_params(P, prm)
    W.write("walk", round(walk_T * fps), walk, loop=True)
    W.clips["walk"]["speed"] = walk_speed

    # ---------------------------------------------------------------- run (chase)
    run_speed, run_T = 3.6, 0.70
    def run(t, u, f):
        prm = gait(P, base, u, run_speed, run_T, stance=0.40, lift=0.09, kick=0.22, bob=0.022,
                   sway=0.014, yaw_amp=8.0, arm_amp=32.0, elbow=(45, 85), lean=16.0,
                   lowering=0.05)
        ph = 2 * math.pi * u
        # desperate, reaching hands
        for s in ("l", "r"):
            prm["curl"][s] = 14 + 10 * math.sin(ph * 2)
        prm["spine"][4] = (prm["spine"][4][0] - 10, prm["spine"][4][1], prm["spine"][4][2])
        apply_params(P, prm)
    W.write("run", round(run_T * fps), run, loop=True)
    W.clips["run"]["speed"] = run_speed

    # ---------------------------------------------------------------- attack (lunge + claw)
    wind = copy_params(base)
    wind["pelvis"] = base["pelvis"] + Vector((0.02, -0.08, -0.04))
    wind["spine"] = [(0, -8, 0), (-4, -10, 0), (-6, -8, 0), (6, 0, 4), (10, 0, 6)]
    wind["wrist"] = {"l": P.hang_wrist("l", pitch=55, abd=30, elbow=80), "r": P.hang_wrist("r", pitch=70, abd=25, elbow=95)}
    wind["curl"] = {"l": 45.0, "r": 50.0}
    wind["ankle"]["r"] = P.rest_ankle("r") + Vector((0, -0.10, 0))
    strike = copy_params(base)
    strike["pelvis"] = base["pelvis"] + Vector((0, 0.30, -0.10))
    strike["spine"] = [(12, 8, 0), (14, 10, 0), (12, 6, 0), (-6, 0, 0), (-8, 0, 0)]
    strike["wrist"] = {"l": P.hang_wrist("l", pitch=85, abd=12, elbow=10), "r": P.hang_wrist("r", pitch=95, abd=8, elbow=5)}
    strike["curl"] = {"l": 35.0, "r": 40.0}
    strike["ankle"]["r"] = P.rest_ankle("r") + Vector((0, 0.42, 0))
    strike["ankle"]["l"] = P.rest_ankle("l") + Vector((0, -0.05, 0.0))
    strike["fpitch"]["l"] = -18.0
    strike["jaw"] = 18.0

    def attack(t, u, f):
        if t < 0.42:
            prm = blend_params(base, wind, smooth(t / 0.42))
        elif t < 0.58:
            prm = blend_params(wind, strike, smooth((t - 0.42) / 0.16))
        elif t < 0.80:
            prm = strike
        else:
            prm = blend_params(strike, base, smooth((t - 0.80) / 0.50))
        apply_params(P, prm)
    W.write("attack", round(1.30 * fps), attack)
    W.clips["attack"]["hit_time"] = 0.52

    # ---------------------------------------------------------------- stagger (shoved)
    pushed = copy_params(base)
    pushed["pelvis"] = base["pelvis"] + Vector((0.0, -0.22, -0.05))
    pushed["spine"] = [(-10, 4, 0), (-12, 6, 2), (-10, 4, 2), (-6, 0, 6), (-12, 8, 10)]
    pushed["wrist"] = {"l": P.hang_wrist("l", pitch=30, abd=45, elbow=40), "r": P.hang_wrist("r", pitch=20, abd=50, elbow=35)}
    pushed["ankle"]["l"] = P.rest_ankle("l") + Vector((0, -0.38, 0))
    pushed["curl"] = {"l": 10.0, "r": 10.0}

    def stagger(t, u, f):
        if t < 0.18:
            prm = blend_params(base, pushed, smooth(t / 0.18))
        elif t < 0.55:
            prm = pushed
        else:
            prm = blend_params(pushed, base, smooth((t - 0.55) / 0.55))
        apply_params(P, prm)
    W.write("stagger", round(1.10 * fps), stagger)

    # ---------------------------------------------------------------- kneel + weep
    def kneel_params(rock=0.0, sob=0.0, hands_on_face=1.0):
        prm = copy_params(base)
        hip0 = Vector(P.rest["thigh_l"].translation)
        l1 = P.len["thigh_l"]
        knee_fwd = 0.16
        hip_z = 0.06 + math.sqrt(max(0.01, l1 * l1 - knee_fwd * knee_fwd))
        prm["pelvis"] = Vector((0, -0.02, hip_z - hip0.z))
        prm["prot"] = (8 + rock * 3, 0, 0)
        prm["spine"] = [(14 + rock * 2, 0, 0), (16 + sob * 3, 0, 0), (14 + sob * 4, 0, 0), (18, 0, 0), (22 + sob * 2, 0, 4)]
        for s in ("l", "r"):
            hy = hip0.y - 0.02
            knee_y = hy + knee_fwd
            prm["ankle"][s] = Vector((P.rest_ankle(s).x * 0.95, knee_y - P.len[f"calf_{s}"] * 0.98, 0.095))
            prm["fpitch"][s] = -165.0
            prm["kpole"][s] = Vector((0, 1, -0.6))
        # hands toward the face, carried by the chest
        face = Vector(P.L["nose_tip"])
        for s, sg in (("l", -1), ("r", 1)):
            on_face = face + Vector((sg * 0.035, 0.02, -0.08))
            hang = P.hang_wrist(s, pitch=25, abd=8, elbow=60)
            prm["wrist"][s] = hang.lerp(on_face, hands_on_face)
            prm["epole"][s] = Vector((sg * 0.6, -0.4, -1))
            prm["haim"][s] = (Vector((sg * -0.15, 0.25, 1)) if hands_on_face > 0.5 else None)
            prm["htwist"][s] = 0.0
            prm["curl"][s] = lerp(25.0, 8.0, hands_on_face)
            prm["clav"][s] = (8 + sob * 4, sg * -(4 + sob * 3))
        return prm

    def kneel_weep(t, u, f):
        rock = math.sin(2 * math.pi * u)
        # sobs: bursts of fast shudders
        burst = max(0.0, math.sin(2 * math.pi * u * 2 + 0.7)) ** 3
        sob = burst * math.sin(2 * math.pi * t * 4.5)
        apply_params(P, tremble(kneel_params(rock, sob, 1.0), t, 0.6))
    W.write("kneel_weep", 3 * fps, kneel_weep, loop=True)

    # ---------------------------------------------------------------- kneel, stop crying, look up at the player
    def kneel_look(t, u, f):
        hands = 1.0 - smooth((t - 0.5) / 1.1)
        sob = math.sin(2 * math.pi * t * 4.5) * max(0.0, 1.0 - t / 1.2)
        prm = kneel_params(0.0, sob, hands)
        up = smooth((t - 0.9) / 1.0)
        sp = prm["spine"]
        prm["spine"] = [sp[0], sp[1], (sp[2][0] - 6 * up, 0, 0), (sp[3][0] - 16 * up, 0, 0),
                        (sp[4][0] - 30 * up, 0, sp[4][2] * (1 - up))]
        for s, sg in (("l", -1), ("r", 1)):
            prm["fingers"] = prm.get("fingers", {})
            # fingers uncurl one by one as the hands come down
            prm["fingers"][s] = [lerp(8, 30, 1 - hands) + 6 * math.sin(t * 3 + i) * (1 - hands) for i in range(4)]
        apply_params(P, tremble(prm, t, 0.7 + 0.5 * up, 1.0))
    W.write("kneel_look", round(2.6 * fps), kneel_look)

    # ---------------------------------------------------------------- kneel -> stand
    k0 = kneel_params(0, 0, 1.0)
    k1 = kneel_params(0, 0, 0.0)
    half = copy_params(k1)                   # half-kneel: right foot planted forward
    half["pelvis"] = k1["pelvis"] + Vector((0, 0.05, 0.10))
    half["ankle"]["r"] = P.rest_ankle("r") + Vector((0, 0.30, 0.0))
    half["fpitch"]["r"] = 0.0
    half["kpole"]["r"] = Vector((-0.1, 1, 0.2))
    half["spine"] = [(26, 0, 0), (18, 0, 0), (12, 0, 0), (10, 0, 0), (12, 0, 4)]
    half["wrist"]["r"] = P.hang_wrist("r", pitch=40, abd=10, elbow=70)
    stand = copy_params(base)

    def kneel_rise(t, u, f):
        if t < 0.6:
            prm = blend_params(k0, k1, smooth(t / 0.6))
        elif t < 1.3:
            prm = blend_params(k1, half, smooth((t - 0.6) / 0.7))
        elif t < 2.2:
            prm = blend_params(half, stand, smooth((t - 1.3) / 0.9))
        else:
            prm = copy_params(stand)
        apply_params(P, tremble(prm, t, 1.0, 2.0))
    W.write("kneel_rise", round(2.5 * fps), kneel_rise)

    # ---------------------------------------------------------------- pleading while speaking (standing)
    plead = copy_params(base)
    plead["spine"] = [(6, 0, 0), (8, 0, 0), (6, 0, 0), (-2, 0, 0), (-6, 0, 2)]
    for s, sg in (("l", -1), ("r", 1)):
        plead["wrist"][s] = P.hang_wrist(s, pitch=48, abd=10, elbow=78) + Vector((-sg * 0.06, 0.04, 0.0))
        plead["haim"][s] = Vector((sg * 0.2, 1.0, 0.4))
        plead["htwist"][s] = sg * math.radians(70)        # palms up / open
        plead["curl"][s] = 14.0

    def plead_speak(t, u, f):
        prm = blend_params(base, plead, smooth(t / 0.6))
        ph = 2 * math.pi * u
        for s, k in (("l", 0.0), ("r", 1.3)):
            prm["fingers"] = prm.get("fingers", {})
            prm["fingers"][s] = [12 + 8 * math.sin(ph * 2 + k + i * 0.7) for i in range(4)]
        prm["spine"][4] = (prm["spine"][4][0] + 3 * math.sin(ph * 3), 4 * math.sin(ph), prm["spine"][4][2])
        apply_params(P, tremble(prm, t, 1.2, 3.0))
    W.write("plead", round(3.0 * fps), plead_speak, loop=True)



    # ---------------------------------------------------------------- turn in place (stepping)
    def turn(t, u, f):
        prm = copy_params(base)
        for s, off in (("l", 0.0), ("r", 0.5)):
            p = (u * 2 + off) % 1.0
            lift = max(0.0, math.sin(2 * math.pi * p)) * 0.05
            prm["ankle"][s] = P.rest_ankle(s) + Vector((0, 0, lift))
        prm["pelvis"] = base["pelvis"] + Vector((0, 0, -0.01 - 0.008 * math.cos(4 * math.pi * u)))
        apply_params(P, prm)
    W.write("turn", round(1.0 * fps), turn, loop=True)

    # ---------------------------------------------------------------- clutch head (lucid flicker)
    clutch = copy_params(base)
    clutch["spine"] = [(10, 0, 0), (14, 0, 0), (14, 0, 0), (16, 0, 0), (20, 0, 0)]
    face = Vector(P.L["head"]) + Vector((0, 0.02, 0.06))
    for s, sg in (("l", -1), ("r", 1)):
        clutch["wrist"][s] = face + Vector((sg * 0.09, -0.02, -0.03))
        clutch["epole"][s] = Vector((sg * 1, 0.3, -0.6))
        clutch["haim"][s] = Vector((-sg * 0.3, 0.2, 1))
        clutch["curl"][s] = 40.0
    clutch["pelvis"] = base["pelvis"] + Vector((0, -0.03, -0.06))

    def clutch_head(t, u, f):
        if t < 0.35:
            prm = blend_params(base, clutch, smooth(t / 0.35))
        elif t < 1.7:
            prm = copy_params(clutch)
            sh = math.sin(2 * math.pi * t * 5) * 2.5
            prm["spine"][4] = (clutch["spine"][4][0] + sh, 6 * math.sin(2 * math.pi * t * 1.3), 0)
        else:
            prm = blend_params(clutch, base, smooth((t - 1.7) / 0.5))
        apply_params(P, prm)
    W.write("clutch_head", round(2.2 * fps), clutch_head)

    # ---------------------------------------------------------------- transformation: distress -> infected aggression
    snap = copy_params(base)
    snap["pelvis"] = base["pelvis"] + Vector((0, 0.05, -0.06))
    snap["spine"] = [(10, 0, 0), (12, 0, 0), (8, 0, 0), (-14, 0, 0), (-18, 0, 0)]
    for s, sg in (("l", -1), ("r", 1)):
        snap["wrist"][s] = P.hang_wrist(s, pitch=40, abd=38, elbow=70)
        snap["curl"][s] = 55.0
    snap["jaw"] = 14.0

    def transform(t, u, f):
        if t < 0.5:
            prm = blend_params(base, clutch, smooth(t / 0.5))
        elif t < 1.5:
            prm = copy_params(clutch)
            spasm = math.sin(2 * math.pi * t * 7) * (1.0 - (t - 0.5))
            prm["spine"][3] = (prm["spine"][3][0] + 6 * spasm, 10 * spasm, 0)
            prm["spine"][4] = (prm["spine"][4][0] + 8 * spasm, -12 * spasm, 6 * spasm)
        elif t < 1.75:
            prm = blend_params(clutch, snap, smooth((t - 1.5) / 0.25))     # head snaps up
        else:
            prm = copy_params(snap)
            prm["spine"][4] = (snap["spine"][4][0] + 2 * math.sin(2 * math.pi * t * 3), 0, 0)
        apply_params(P, tremble(prm, t, 1.6 if t < 1.5 else 0.8, 4.0))
    W.write("transform", round(2.6 * fps), transform)

    # ---------------------------------------------------------------- search (look around)
    def search(t, u, f):
        prm = copy_params(base)
        ph = 2 * math.pi * u
        look = math.sin(ph) * 40
        prm["spine"][2] = (base["spine"][2][0], look * 0.3, 0)
        prm["spine"][3] = (base["spine"][3][0] - 4, look * 0.3, 0)
        prm["spine"][4] = (base["spine"][4][0] - 6, look * 0.4, 6 * math.sin(ph * 2))
        prm["pelvis"] = base["pelvis"] + Vector((0, 0, -0.006 * math.cos(2 * ph)))
        apply_params(P, prm)
    W.write("search", round(4.0 * fps), search, loop=True)


def survivor_clips(P: Poser, W: ClipWriter):
    """Daniel: idle, walk, plus the first-person 'examine hands' performance."""
    fps = W.fps
    base = base_params(P, infected=False)

    def idle(t, u, f):
        prm = copy_params(base)
        ph = 2 * math.pi * u
        b = math.sin(2 * ph)
        prm["spine"] = [base["spine"][0], (3 + 1.0 * b, 0, 0), (3 + 1.3 * b, 0, 0), (4, 2 * math.sin(ph), 0), (3, -3 * math.sin(ph), 0)]
        prm["pelvis"] = base["pelvis"] + Vector((0.008 * math.sin(ph), 0, 0))
        apply_params(P, prm)
    W.write("idle", 4 * fps, idle, loop=True)

    speed, T = 1.35, 1.05
    def walk(t, u, f):
        apply_params(P, gait(P, base, u, speed, T, stance=0.60, lift=0.06, bob=0.012, sway=0.016,
                             yaw_amp=5.0, arm_amp=14.0, elbow=(12, 24), lean=3.0))
    W.write("walk", round(T * fps), walk, loop=True)
    W.clips["walk"]["speed"] = speed

    rspeed, rT = 3.9, 0.68
    def run(t, u, f):
        prm = gait(P, base, u, rspeed, rT, stance=0.38, lift=0.10, kick=0.24, bob=0.024, sway=0.012,
                   yaw_amp=7.0, arm_amp=34.0, elbow=(55, 90), lean=12.0, lowering=0.045)
        for s in ("l", "r"):
            prm["curl"][s] = 35.0
        apply_params(P, prm)
    W.write("run", round(rT * fps), run, loop=True)
    W.clips["run"]["speed"] = rspeed

    # disoriented, irregular breathing (after waking)
    def breath_heavy(t, u, f):
        prm = copy_params(base)
        ph = 2 * math.pi * u
        # irregular: two quick breaths, a held one, a long exhale
        br = 0.6 * math.sin(ph * 3) + 0.4 * math.sin(ph * 5 + 1.3) * max(0.0, math.sin(ph))
        prm["spine"] = [(3, 0, 0), (5 + 2.2 * br, 0, 0), (5 + 2.8 * br, 0, 0), (8 - 2 * br, 6 * math.sin(ph * 0.5), 0),
                        (10 - 3 * br, -8 * math.sin(ph * 0.5 + 0.4), 3 * math.sin(ph))]
        prm["clav"] = {"l": (1 + 2.5 * br, -1), "r": (1 + 2.5 * br, 1)}
        prm["pelvis"] = base["pelvis"] + Vector((0.01 * math.sin(ph), 0, -0.004 * br))
        for s in ("l", "r"):
            prm["curl"][s] = 22.0
        apply_params(P, tremble(prm, t, 0.5, 5.0))
    W.write("breath_heavy", round(5.0 * fps), breath_heavy, loop=True)

    # first person: hands rise into view, palms turn up, then down, tremble
    sh_l = Vector(P.rest["upperarm_l"].translation)
    eye_h = Vector(P.L["eye_l"]).z
    def examine(t, u, f):
        prm = copy_params(base)
        prm["spine"] = [(2, 0, 0), (4, 0, 0), (4, 0, 0), (14, 0, 0), (24, 0, 0)]
        rise = smooth(t / 1.2) - smooth((t - 6.2) / 1.0)
        palms_up = smooth((t - 1.6) / 1.0) - smooth((t - 4.2) / 0.9)
        trem = math.sin(2 * math.pi * t * 9) * 0.004 + math.sin(2 * math.pi * t * 5.3) * 0.003
        for s, sg in (("l", -1), ("r", 1)):
            hang = P.hang_wrist(s, pitch=4, abd=6, elbow=14)
            view = Vector((sg * 0.12, sh_l.y + 0.36, eye_h - 0.26 + (0.0 if s == "l" else -0.02)))
            prm["wrist"][s] = hang.lerp(view, rise) + Vector((trem, 0, trem * 0.7))
            prm["epole"][s] = Vector((sg * 0.8, -0.3, -1))
            prm["haim"][s] = Vector((sg * 0.25, 1.0, 0.35)) if rise > 0.05 else None
            prm["htwist"][s] = sg * math.radians(lerp(-80, 95, palms_up)) * rise
            # real five-finger hands (Category 1.1): fingers flex one after another (checking each finger),
            # then curl into loose fists as the palms turn down
            prm["curl"][s] = 8.0
            wave = [max(0.0, math.sin(2 * math.pi * (t - 2.0) * 0.9 - i * 0.9)) for i in range(4)]
            fist = smooth((t - 4.6) / 0.8) - smooth((t - 6.0) / 0.6)
            prm["fingers"] = prm.get("fingers", {})
            prm["fingers"][s] = [8 + 55 * wave[i] * (1 - fist) * (2.0 <= t <= 4.4) + 60 * fist for i in range(4)]
            prm["thumb"] = prm.get("thumb", {})
            prm["thumb"][s] = 10 + 40 * fist
        apply_params(P, prm)
    W.write("fp_examine_hands", round(7.5 * fps), examine)


def author_clips(rig, clip_set: str, L: dict, H: float, fps: int) -> dict:
    bpy.context.scene.render.fps = fps
    P = Poser(rig, L, H)
    W = ClipWriter(P, fps)
    if clip_set == "infected":
        infected_clips(P, W)
    elif clip_set == "survivor":
        survivor_clips(P, W)
    P.reset()
    return W.clips
