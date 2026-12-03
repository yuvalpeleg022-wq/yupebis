"""Runtime facial animation for the rebuilt characters (Category 1.1).

The face is driven by bones (GPU skinning stays on): 35 MakeHuman face joints — jaw, eyes, upper/lower
lids, brows, cheeks, lip ring, lip corners, tongue.  `content/characters/<folder>/<folder>_face.json`
holds, for each of the 59 MakeHuman face pose units (CC0), the local rotation (rotation vector) and
translation delta of every joint it moves (extracted by tools/showcase/extract_face_units.py).

Every frame the rig builds one weight vector over the units from
    expression (blended presets) + speech visemes (lip-sync track) + blinks + gaze + breathing/micro-motion
and composes each joint as   q = rest * exp(sum_k w_k r_k),   p = rest_p + sum_k w_k dp_k.
Combining in rotation-vector space keeps blends smooth and lets several shapes overlap (coarticulation,
talking while afraid).
"""
from __future__ import annotations

import json
import math
import random

import numpy as np
from panda3d.core import LQuaternionf, Vec3

from ..config import CHARACTERS, DIALOGUE

# ---------------------------------------------------------------- expression presets (unit weights)
EXPRESSIONS = {
    "neutral": {},
    "fear": {"LeftInnerBrowUp": 0.85, "RightInnerBrowUp": 0.85, "LeftOuterBrowUp": 0.45, "RightOuterBrowUp": 0.45,
             "LeftUpperLidOpen": 0.75, "RightUpperLidOpen": 0.75, "MouthLeftPullSide": 0.35,
             "MouthRightPullSide": 0.35, "MouthLeftPlatysma": 0.45, "MouthRightPlatysma": 0.45, "JawDrop": 0.08,
             "lowerLipDown": 0.25},
    "sadness": {"LeftInnerBrowUp": 0.75, "RightInnerBrowUp": 0.75, "LeftUpperLidClosed": 0.22,
                "RightUpperLidClosed": 0.22, "MouthLeftPullDown": 0.6, "MouthRightPullDown": 0.6,
                "lowerLipUp": 0.25, "ChinForward": 0.15},
    "anger": {"LeftBrowDown": 0.9, "RightBrowDown": 0.9, "NoseWrinkler": 0.45, "LeftLowerLidUp": 0.5,
              "RightLowerLidUp": 0.5, "LeftUpperLidOpen": 0.25, "RightUpperLidOpen": 0.25, "UpperLipUp": 0.35,
              "lowerLipDown": 0.3, "MouthLeftPullSide": 0.25, "MouthRightPullSide": 0.25},
    "pain": {"LeftBrowDown": 0.55, "RightBrowDown": 0.55, "LeftInnerBrowUp": 0.35, "RightInnerBrowUp": 0.35,
             "NoseWrinkler": 0.6, "LeftUpperLidClosed": 0.5, "RightUpperLidClosed": 0.5, "LeftCheekUp": 0.6,
             "RightCheekUp": 0.6, "LeftLowerLidUp": 0.55, "RightLowerLidUp": 0.55, "UpperLipUp": 0.5,
             "MouthLeftPullSide": 0.5, "MouthRightPullSide": 0.5, "JawDrop": 0.12},
    "confusion": {"LeftInnerBrowUp": 0.6, "LeftOuterBrowUp": 0.35, "RightBrowDown": 0.45, "MouthMoveRight": 0.25,
                  "MouthLeftPullSide": 0.15, "LeftUpperLidOpen": 0.2, "lowerLipUp": 0.15},
    "shock": {"LeftInnerBrowUp": 1.0, "RightInnerBrowUp": 1.0, "LeftOuterBrowUp": 0.9, "RightOuterBrowUp": 0.9,
              "LeftUpperLidOpen": 1.0, "RightUpperLidOpen": 1.0, "JawDrop": 0.45, "lowerLipDown": 0.3},
    "crying": {"LeftInnerBrowUp": 1.0, "RightInnerBrowUp": 1.0, "LeftBrowDown": 0.25, "RightBrowDown": 0.25,
               "LeftCheekUp": 0.5, "RightCheekUp": 0.5, "LeftUpperLidClosed": 0.45, "RightUpperLidClosed": 0.45,
               "LeftLowerLidUp": 0.5, "RightLowerLidUp": 0.5, "MouthLeftPullDown": 0.8, "MouthRightPullDown": 0.8,
               "MouthLeftPullSide": 0.4, "MouthRightPullSide": 0.4, "JawDrop": 0.18, "NasolabialDeepener": 0.4,
               "lowerLipDown": 0.25},
    "exhaustion": {"LeftUpperLidClosed": 0.42, "RightUpperLidClosed": 0.42, "LeftInnerBrowUp": 0.25,
                   "RightInnerBrowUp": 0.25, "JawDrop": 0.1, "MouthLeftPullDown": 0.2, "MouthRightPullDown": 0.2},
    "tension": {"LeftBrowDown": 0.25, "RightBrowDown": 0.25, "lowerLipUp": 0.3, "UpperLipBackward": 0.15,
                "MouthLeftPullSide": 0.12, "MouthRightPullSide": 0.12, "LeftLowerLidUp": 0.2, "RightLowerLidUp": 0.2},
    # infected aggression (Okafor after the turn)
    "snarl": {"LeftBrowDown": 1.0, "RightBrowDown": 1.0, "NoseWrinkler": 0.9, "UpperLipUp": 0.85,
              "lowerLipDown": 0.6, "JawDrop": 0.5, "LeftLowerLidUp": 0.6, "RightLowerLidUp": 0.6,
              "LeftUpperLidOpen": 0.5, "RightUpperLidOpen": 0.5, "MouthLeftPlatysma": 0.6, "MouthRightPlatysma": 0.6,
              "MouthLeftPullSide": 0.4, "MouthRightPullSide": 0.4},
}
# visemes (lip-sync set produced by tools/lipsync/lipsync.py) -> unit weights
VISEMES = {
    "rest": {},
    "A": {"JawDrop": 0.62, "UpperLipUp": 0.15, "lowerLipDown": 0.25},
    "E": {"JawDrop": 0.34, "MouthLeftPullSide": 0.4, "MouthRightPullSide": 0.4, "UpperLipUp": 0.12,
          "lowerLipDown": 0.15},
    "I": {"JawDrop": 0.14, "MouthLeftPullSide": 0.6, "MouthRightPullSide": 0.6, "UpperLipStretched": 0.35,
          "lowerLipDown": 0.12},
    "O": {"JawDrop": 0.42, "LipsKiss": 0.6, "lowerLipForward": 0.2, "UpperLipForward": 0.2},
    "U": {"JawDrop": 0.14, "LipsKiss": 0.95, "lowerLipForward": 0.35, "UpperLipForward": 0.35},
    "MBP": {"lowerLipUp": 0.5, "UpperLipBackward": 0.15, "MouthLeftPullSide": 0.08, "MouthRightPullSide": 0.08},
    "FV": {"JawDrop": 0.08, "lowerLipBackward": 0.65, "lowerLipUp": 0.35, "UpperLipUp": 0.3},
    "L": {"JawDrop": 0.32, "TongueUp": 0.85, "TonguePointUp": 0.55, "MouthLeftPullSide": 0.15,
          "MouthRightPullSide": 0.15},
    "SZ": {"JawDrop": 0.05, "MouthLeftPullSide": 0.35, "MouthRightPullSide": 0.35, "UpperLipUp": 0.22,
           "lowerLipDown": 0.3},
    "TH": {"JawDrop": 0.2, "TongueOut": 0.32, "UpperLipUp": 0.15},
    "WQ": {"JawDrop": 0.08, "LipsKiss": 1.0, "lowerLipForward": 0.45, "UpperLipForward": 0.45},
    "ETC": {"JawDrop": 0.22, "MouthLeftPullSide": 0.12, "MouthRightPullSide": 0.12, "TongueUp": 0.25},
}
# units the mouth owns while speaking (expression contributions to these are reduced)
MOUTH_UNITS = {"JawDrop", "JawDropStretched", "LipsKiss", "lowerLipUp", "lowerLipDown", "lowerLipBackward",
               "lowerLipForward", "UpperLipUp", "UpperLipBackward", "UpperLipForward", "UpperLipStretched",
               "MouthLeftPullSide", "MouthRightPullSide", "MouthMoveLeft", "MouthMoveRight", "TongueOut",
               "TongueUp", "TonguePointUp"}


LID_FOLLOW = 0.25          # share of the eye's horizontal turn that the lids follow (about the eye's axis)


def _expmap(v):
    a = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if a < 1e-9:
        return LQuaternionf(1, 0, 0, 0)
    s = math.sin(a / 2) / a
    return LQuaternionf(math.cos(a / 2), v[0] * s, v[1] * s, v[2] * s)


class FaceRig:
    def __init__(self, actor, folder: str, seed: int = 5, root=None):
        self.actor = actor
        import os
        from pathlib import Path
        base_dir = Path(root) if root else (Path(os.environ["AH_CHARACTERS_DIR"]) if os.environ.get("AH_CHARACTERS_DIR")
                                            else CHARACTERS)
        data = json.loads((base_dir / folder / f"{folder}_face.json").read_text())
        self.joints = data["joints"]
        self.units = sorted(data["units"])
        self.uidx = {u: i for i, u in enumerate(self.units)}
        J, U = len(self.joints), len(self.units)
        jidx = {j: i for i, j in enumerate(self.joints)}
        self.R = np.zeros((U, J, 3))
        self.P = np.zeros((U, J, 3))
        for u, d in data["units"].items():
            for j, v in d.items():
                self.R[self.uidx[u], jidx[j]] = v["r"]
                self.P[self.uidx[u], jidx[j]] = v["p"]
        self.amp = data.get("max_angle_deg", {})
        # per-character resting offsets (e.g. lid closure where the fitted eye opening is too tall)
        self.rest_bias = data.get("rest_bias", {})
        self.rest_q = [LQuaternionf(*data["rest"][j]["q"]) for j in self.joints]
        self.rest_p = [Vec3(*data["rest"][j]["p"]) for j in self.joints]
        self._fix_lid_follow(jidx, data.get("lid_follow", LID_FOLLOW))
        self.ctrl = [actor.control_joint(None, "modelRoot", j) for j in self.joints]
        self.rng = random.Random(seed)
        self.expr_w = {"neutral": 1.0}       # current blend
        self.expr_target = {"neutral": 1.0}
        self.expr_rate = 2.5
        self.track = None
        self.t = 0.0
        self.speak_gain = 1.0
        self.blink_t = self.rng.uniform(0.6, 2.5)
        self.blink_phase = -1.0
        self.blink_rate = 1.0
        self.gaze = np.zeros(2)               # yaw, pitch (deg) current
        self.gaze_target = np.zeros(2)
        self.saccade_t = 0.4
        self.look_point = None                # world point or None
        self.time = 0.0
        self.breath = 0.0
        self.extra = {}                       # direct unit overrides (e.g. tremble), cleared every frame
        self.cost_ms = 0.0
        # Category 1.2 secondary motion (see _secondary): per-character brow / mouth asymmetry, partial
        # blinks with variable speed, emotional breathing, lip tremble, jaw tension, hesitation gaze
        self.secondary = True
        self.asym = self.rng.uniform(0.08, 0.16) * (1 if self.rng.random() < 0.5 else -1)
        self.blink_depth = 1.0
        self.blink_dur = 1.0
        self.blink_log: list[float] = []
        self.sob_t = self.rng.uniform(1.5, 3.5)
        self.sob_phase = -1.0
        self.avert = 0.0
        self.apply(np.zeros(U))

    # ------------------------------------------------------------ control API
    def _fix_lid_follow(self, jidx, k: float):
        """Horizontal gaze: the lids turn about the eye's own axis, by a fraction k of the eye's angle.

        The source pose units turn the upper and lower lid joints by about half of the eye's angle, but for one
        gaze direction about other axes (the lower lid also twists ~8 deg).  The lids then tilt off the eyeball
        and their pink inner lining shows beside the iris when the character looks sideways (Okafor, Category
        1.2 showcase 44.6 s).  Unit rotations are parent-frame rotation vectors (q = rest * exp(r), Panda order)
        and the eye and lid joints share one parent, so the lid's turn is simply k times the eye's.  The eye
        joints themselves, blinks, lid open/close and expressions are untouched."""
        for u in ("LeftEyeturnLeft", "LeftEyeturnRight", "RightEyeturnLeft", "RightEyeturnRight"):
            side = "L" if u.startswith("Left") else "R"
            if u not in self.uidx or f"eye.{side}" not in jidx:
                continue
            ui, ei = self.uidx[u], jidx[f"eye.{side}"]
            for lid in (f"orbicularis03.{side}", f"orbicularis04.{side}"):
                if lid in jidx:
                    self.R[ui, jidx[lid]] = self.R[ui, ei] * k

    def set_expression(self, name: str, intensity: float = 1.0, blend: float = 0.4):
        self.expr_target = {name: intensity} if name != "neutral" else {"neutral": 1.0}
        if blend <= 0:
            self.expr_w = dict(self.expr_target)
        self.expr_rate = 1.0 / max(blend, 1e-3)

    def mix_expressions(self, weights: dict, blend: float = 0.4):
        self.expr_target = dict(weights)
        self.expr_rate = 1.0 / max(blend, 1e-3)
        if blend <= 0:
            self.expr_w = dict(weights)

    def speak(self, line: str, duration: float = 0.0, gain: float = 1.0):
        p = DIALOGUE / "visemes" / f"{line}.json"
        self.track = None
        if p.exists():
            d = json.loads(p.read_text())
            self.track = d.get("vis")
            self.fps = float(d.get("fps", 30))
        self.t = 0.0
        self.speak_gain = gain

    def look_at(self, point):
        self.look_point = point

    def reset(self):
        self.track = None
        self.expr_w = {"neutral": 1.0}
        self.expr_target = {"neutral": 1.0}
        self.look_point = None

    @property
    def speaking(self):
        return self.track is not None

    # ------------------------------------------------------------ per-frame
    def _vis_weights(self, dt):
        if not self.track:
            return {}
        self.t += dt
        f = self.t * self.fps
        i = int(f)
        if i + 1 >= len(self.track):
            self.track = None
            return {}
        a, b, k = self.track[i], self.track[i + 1], f - i
        keys = set(a) | set(b)
        return {v: (1 - k) * a.get(v, 0.0) + k * b.get(v, 0.0) for v in keys}

    def update(self, dt: float):
        import time as _t
        t0 = _t.perf_counter()
        self.time += dt
        w = np.zeros(len(self.units))

        def add(d, s):
            for u, x in d.items():
                i = self.uidx.get(u)
                if i is not None:
                    w[i] += x * s
        # expression blend (exponential approach)
        k = min(1.0, dt * self.expr_rate * 2.0)
        names = set(self.expr_w) | set(self.expr_target)
        for n in names:
            cur = self.expr_w.get(n, 0.0)
            self.expr_w[n] = cur + (self.expr_target.get(n, 0.0) - cur) * k
        vis = self._vis_weights(dt)
        talking = sum(x for v, x in vis.items() if v != "rest")
        for n, x in self.expr_w.items():
            if x < 1e-3 or n not in EXPRESSIONS:
                continue
            for u, val in EXPRESSIONS[n].items():
                s = x * (1.0 - 0.6 * min(1.0, talking)) if u in MOUTH_UNITS else x
                i = self.uidx.get(u)
                if i is not None:
                    w[i] += val * s
        for v, x in vis.items():
            add(VISEMES.get(v, {}), x * self.speak_gain)
        # blinks (faster when frightened)
        fear = self.expr_w.get("fear", 0) + self.expr_w.get("shock", 0) + self.expr_w.get("crying", 0) * 0.5
        self.blink_t -= dt
        if self.blink_phase < 0 and self.blink_t <= 0:
            self.blink_phase = 0.0
            self.blink_t = self.rng.uniform(1.4, 3.2) if fear > 0.4 else self.rng.uniform(2.4, 5.5)
            if self.rng.random() < 0.15:
                self.blink_t = 0.25           # occasional double blink
            # irregular blinks: some are partial, closing speed varies (slower when exhausted / sad)
            tired = self.expr_w.get("exhaustion", 0) + self.expr_w.get("sadness", 0) * 0.5
            self.blink_depth = 1.0 if self.rng.random() > 0.18 else self.rng.uniform(0.55, 0.8)
            self.blink_dur = self.rng.uniform(0.85, 1.2) * (1.0 + 0.5 * min(1.0, tired))
            self.blink_log.append(self.time)
        if self.blink_phase >= 0:
            self.blink_phase += dt
            ph = self.blink_phase / self.blink_dur
            c = ph / 0.07 if ph < 0.07 else (1.0 if ph < 0.10 else max(0.0, 1.0 - (ph - 0.10) / 0.12))
            c *= self.blink_depth
            if ph > 0.22:
                self.blink_phase = -1.0
            lid_open = w[self.uidx["LeftUpperLidOpen"]] if "LeftUpperLidOpen" in self.uidx else 0.0
            add({"LeftUpperLidClosed": c * (1.05 + lid_open), "RightUpperLidClosed": c * (1.05 + lid_open),
                 "LeftLowerLidUp": 0.25 * c, "RightLowerLidUp": 0.25 * c}, 1.0)
        # gaze: saccades around the look target; lids follow vertical gaze
        self.saccade_t -= dt
        if self.saccade_t <= 0:
            self.saccade_t = self.rng.uniform(0.25, 1.4) if fear < 0.4 else self.rng.uniform(0.12, 0.6)
            base = self._target_angles()
            jit = 2.5 + 4.0 * fear
            self.gaze_target = base + np.array([self.rng.uniform(-jit, jit), self.rng.uniform(-jit * 0.6, jit * 0.6)])
            # hesitation: while speaking, or when sad / ashamed, the gaze breaks away (down and to the side)
            # for a moment, then returns to the target
            sad = self.expr_w.get("sadness", 0) + self.expr_w.get("crying", 0) * 0.6
            p_avert = (0.22 if self.speaking else 0.0) + 0.18 * min(1.0, sad)
            if self.secondary and self.look_point is not None and self.avert <= 0 and self.rng.random() < p_avert:
                self.gaze_target = base + np.array([self.rng.choice((-1, 1)) * self.rng.uniform(7, 13),
                                                    -self.rng.uniform(5, 10)])
                self.saccade_t = self.rng.uniform(0.45, 1.1)
                self.avert = self.saccade_t
        self.avert -= dt
        self.gaze += (self.gaze_target - self.gaze) * min(1.0, dt * 25.0)
        yaw, pitch = float(np.clip(self.gaze[0], -28, 28)), float(np.clip(self.gaze[1], -20, 18))
        ay = max(self.amp.get("LeftEyeturnLeft", 18.0), 1.0)
        ap = max(self.amp.get("LeftEyeUp", 18.0), 1.0)
        if yaw > 0:
            add({"LeftEyeturnLeft": yaw / ay, "RightEyeturnLeft": yaw / ay}, 1.0)
        else:
            add({"LeftEyeturnRight": -yaw / ay, "RightEyeturnRight": -yaw / ay}, 1.0)
        if pitch > 0:
            add({"LeftEyeUp": pitch / ap, "RightEyeUp": pitch / ap, "LeftUpperLidOpen": pitch / 40.0,
                 "RightUpperLidOpen": pitch / 40.0}, 1.0)
        else:
            add({"LeftEyeDown": -pitch / ap, "RightEyeDown": -pitch / ap, "LeftUpperLidClosed": -pitch / 45.0,
                 "RightUpperLidClosed": -pitch / 45.0}, 1.0)
        # breathing and micro-motion keep the face alive (faster, deeper when afraid / crying)
        arousal = min(1.0, fear + self.expr_w.get("pain", 0) * 0.5) if self.secondary else 0.0
        self.breath += dt * (1.0 + 1.4 * arousal)
        add({"JawDrop": 0.015 + (0.015 + 0.02 * arousal) * math.sin(self.breath * 1.6),
             "LeftInnerBrowUp": 0.04 * math.sin(self.time * 0.37),
             "RightInnerBrowUp": 0.04 * math.sin(self.time * 0.41 + 1.0)}, 1.0)
        if self.secondary:
            self._secondary(w, dt, add, talking)
        add(self.rest_bias, 1.0)
        add(self.extra, 1.0)
        self.extra = {}
        np.clip(w, -0.2, 1.6, out=w)
        self.apply(w)
        self.cost_ms = (_t.perf_counter() - t0) * 1000.0

    def _secondary(self, w, dt, add, talking):
        """Category 1.2 emotional secondary motion: small, irregular, never cartoon-sized."""
        ew = self.expr_w
        t = self.time
        fear = ew.get("fear", 0) + ew.get("shock", 0) * 0.7
        cry = ew.get("crying", 0)
        sad = ew.get("sadness", 0)
        tense = ew.get("tension", 0) + 0.6 * ew.get("anger", 0) + 0.4 * fear
        # lip / chin tremble (fear, crying): incommensurate sines = irregular 6-11 Hz shiver
        tr = min(1.0, 0.6 * fear + cry + 0.4 * sad)
        if tr > 0.05:
            n1 = math.sin(t * 41.0) * 0.6 + math.sin(t * 57.3 + 1.3) * 0.4
            n2 = math.sin(t * 47.9 + 0.7) * 0.6 + math.sin(t * 66.1) * 0.4
            add({"lowerLipDown": 0.05 * tr * n1, "MouthLeftPullDown": 0.04 * tr * n2,
                 "MouthRightPullDown": 0.04 * tr * n1, "ChinForward": 0.03 * tr * n2}, 1.0 - 0.7 * min(1.0, talking))
        # jaw tension / clench (lips pressed, platysma) when not talking
        if tense > 0.05 and talking < 0.3:
            k = min(1.0, tense) * (0.8 + 0.2 * math.sin(t * 0.9))
            add({"MouthLeftPlatysma": 0.10 * k, "MouthRightPlatysma": 0.10 * k, "lowerLipUp": 0.07 * k,
                 "UpperLipBackward": 0.04 * k}, 1.0)
        # sob hitches while crying: a quick catch of breath every few seconds
        if cry > 0.4:
            self.sob_t -= dt
            if self.sob_t <= 0 and self.sob_phase < 0:
                self.sob_phase = 0.0
                self.sob_t = self.rng.uniform(1.8, 4.0)
            if self.sob_phase >= 0:
                self.sob_phase += dt
                e = math.sin(min(1.0, self.sob_phase / 0.35) * math.pi)
                add({"JawDrop": 0.07 * e, "LeftInnerBrowUp": 0.12 * e, "RightInnerBrowUp": 0.12 * e,
                     "NoseWrinkler": 0.08 * e, "LeftUpperLidClosed": 0.08 * e, "RightUpperLidClosed": 0.08 * e}, cry)
                if self.sob_phase > 0.35:
                    self.sob_phase = -1.0
        # asymmetry: one brow (and mouth corner) works harder than the other
        a = self.asym
        for left, right in (("LeftInnerBrowUp", "RightInnerBrowUp"), ("LeftOuterBrowUp", "RightOuterBrowUp"),
                            ("LeftBrowDown", "RightBrowDown"), ("MouthLeftPullDown", "MouthRightPullDown"),
                            ("MouthLeftPullSide", "MouthRightPullSide")):
            il, ir = self.uidx.get(left), self.uidx.get(right)
            if il is not None and ir is not None:
                w[il] *= 1.0 + a
                w[ir] *= 1.0 - a

    def _target_angles(self):
        """Gaze angles (deg) toward look_point, measured in the actor frame from the head joint
        (characters face +Y, Z up; positive yaw = toward the character's left)."""
        if self.look_point is None:
            return np.zeros(2)
        if getattr(self, "_head_np", None) is None:
            self._head_np = self.actor.expose_joint(None, "modelRoot", "head")
        top = self.actor.get_top()
        origin = self.actor.get_relative_point(self._head_np, Vec3(0, 0, 0)) + Vec3(0, 0, 0.09)
        loc = self.actor.get_relative_point(top, self.look_point) - origin
        yaw = math.degrees(math.atan2(-loc.x, max(1e-3, loc.y)))
        pitch = math.degrees(math.atan2(loc.z, math.hypot(loc.x, loc.y)))
        return np.array([yaw, pitch])

    def apply(self, w):
        rv = np.tensordot(w, self.R, axes=1)          # (J, 3)
        dp = np.tensordot(w, self.P, axes=1)
        for j, c in enumerate(self.ctrl):
            q = self.rest_q[j] * _expmap(rv[j])
            c.set_quat(q)
            c.set_pos(self.rest_p[j] + Vec3(*dp[j]))
