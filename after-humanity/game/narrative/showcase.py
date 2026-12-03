"""In-engine character showcase (Directive 03, Category 1.2) — 90 s, identical BEFORE/AFTER cameras.

    python3 -m game.main --showcase                       # plays in the running game (real time)
    python3 -m game.main --showcase --capture out.mp4     # same, rendered at a fixed 30 fps and encoded
    AH_CHARACTERS_DIR=backups/d02_characters ...          # same shots with another set of character assets
    AH_SC_STILLS=dir                                      # also write full-resolution PNG stills (STILLS times)
    AH_SC_STILL_TIMES=4.0,33.5 AH_SC_START=3.8 AH_SC_END=4.1 # look-dev: only these stills, short run

Runs inside the game: the real level (Quarantine Chamber), the game's render pipeline (simplepbr +
post-process), audio/dialogue tracks, the runtime FaceRig and (when the character has look bones) the
HeadTracker.  Shots 1-9 use a temporary showcase light rig; shot 10 uses the game's own horror lighting
(level lights + the player's flashlight).  Gameplay AI is paused; two showcase actors perform.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
import time
from pathlib import Path

from direct.actor.Actor import Actor
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (AmbientLight, PerspectiveLens, Point3, PointLight, Spotlight, TextNode, Vec3)

from ..characters.face import FaceRig
from ..config import AUDIO, CHARACTERS, DIALOGUE, path_str


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


OK_POS = Point3(20.6, 11.6, 0.0)
OK_H = -90.0            # facing +X
DAN_POS = Point3(20.6, 11.0, 0.0)
DAN_H = -90.0
# full-resolution stills for inspection (seconds)
STILLS = [4.0, 11.6, 20.0, 27.0, 33.5, 39.5, 44.6, 54.0, 63.5, 68.0, 71.5, 79.5, 88.0]
# Face shots are framed and lit from the two eye pivots.  Directive 04 moved the eye joints onto the eyeball
# centres (0.6-1.5 mm along the eye axis), which turned that eye-to-eye axis by up to 1.8 degrees and the key
# light with it.  These are the earlier pivot positions in the eye joints' parent space (special05.L/.R, metres,
# measured from the Category 1.2 assets), so face shots keep the camera and lighting of the existing footage
# with either asset version.  Characters or rigs not listed here use the eye joints themselves.
FACE_ANCHORS = {
    "infected_nurse": {"L": (0.0, 0.0, 0.115619), "R": (0.0, 0.0, 0.116095)},
    "daniel_kane": {"L": (0.0, 0.0, 0.120122), "R": (0.0, 0.0, 0.128365)},
}


def characters_root() -> Path:
    r = os.environ.get("AH_CHARACTERS_DIR")
    return Path(r).resolve() if r else CHARACTERS


class Showcase:
    LENGTH = 90.0

    def __init__(self, game, capture: str = ""):
        self.game = game
        self.base = game.base
        self.t = 0.0
        self.done = False
        self.capture = capture
        g = game
        for e in g.enemies:
            e.root.hide()
        g.audio.layer_stop("okafor_cry", 0.1)
        for l in g.lights.lights:
            self.base.render.clear_light(l.np)
            l.bound = False
        g.lights.selected = []
        self.cam = g.player.camera
        self.cam.locked = True
        self.lens = self.base.cam.node().get_lens()
        self.lens.set_near(0.03)
        g.render.post.vignette = 0.42
        g.render.post.grain = 0.018
        g.render.set_fog(0.03)
        root = characters_root()
        self.root = root
        self.ok = Actor(path_str(root / "infected_nurse" / "infected_nurse_game.glb"))
        self.dan = Actor(path_str(root / "daniel_kane" / "daniel_kane_game.glb"))
        fp = self.dan.find("**/fp_arms")
        if not fp.is_empty():
            fp.hide()
        from panda3d.core import OmniBoundingVolume
        for a, p, h in ((self.ok, OK_POS, OK_H), (self.dan, DAN_POS, DAN_H)):
            for gn in a.find_all_matches("**/+GeomNode"):   # skinned bounds are bind-pose only
                gn.node().set_bounds(OmniBoundingVolume())
                gn.node().set_final(True)
            a.reparent_to(self.base.render)
            a.set_pos(p)
            a.set_h(h)
            a.enable_blend()
        try:
            from ..characters.materials import apply_character_materials
            for a in (self.ok, self.dan):
                apply_character_materials(a, g.settings.preset, cinematic=True)
        except ImportError:
            pass
        self.ok_face = FaceRig(self.ok, "infected_nurse", seed=3, root=root)
        self.dan_face = FaceRig(self.dan, "daniel_kane", seed=9, root=root)
        from ..characters.materials import legacy_look
        if legacy_look():                                   # BEFORE capture: Category 1.1 behaviour
            self.ok_face.secondary = self.dan_face.secondary = False
        self.heads = {}
        try:
            from ..characters.head import HeadTracker
            for nm, a, f in (("ok", self.ok, self.ok_face), ("dan", self.dan, self.dan_face)):
                ht = HeadTracker(a, face=f)
                if ht.available:
                    self.heads[nm] = ht
        except ImportError:
            pass
        self.joints = {}
        for nm, a in (("ok", self.ok), ("dan", self.dan)):
            for j in ("head", "hand_r", "hand_l", "pelvis", "eye.L", "eye.R"):
                self.joints[(nm, j)] = a.expose_joint(None, "modelRoot", j)
            self._face_anchors(nm, a, "infected_nurse" if nm == "ok" else "daniel_kane")
        self.cur_anim = {"ok": None, "dan": None}
        self.track_cam = {"ok": False, "dan": False}
        self.lighting = "showcase"
        self._lights()
        self.caption = OnscreenText(text="", pos=(-1.72, -0.93), scale=0.04, fg=(0.85, 0.82, 0.76, 0.9),
                                    align=TextNode.A_left, mayChange=True)
        self.sub = OnscreenText(text="", pos=(0, -0.80), scale=0.052, fg=(1, 1, 1, 1), shadow=(0, 0, 0, 0.8),
                                mayChange=True)
        label = "AFTER HUMANITY - in-engine (Panda3D game renderer) - character showcase"
        self.tag = OnscreenText(text=label + f"  [{root.name}]", pos=(-1.72, 0.93), scale=0.032,
                                fg=(0.7, 0.68, 0.62, 0.8), align=TextNode.A_left)
        self.events = []
        self.audio_log = []
        self.face_ms = []
        self.frame_ms = []
        self.stills_dir = os.environ.get("AH_SC_STILLS", "")
        self.stills = list(STILLS)
        if os.environ.get("AH_SC_STILL_TIMES"):          # look-dev: custom still times
            self.stills = sorted(float(x) for x in os.environ["AH_SC_STILL_TIMES"].split(","))
        self._build()
        self.debug = bool(os.environ.get("AH_SC_DEBUG"))
        start = float(os.environ.get("AH_SC_START", "0") or 0)
        self.end = float(os.environ.get("AH_SC_END", "0") or 0) or self.LENGTH
        if start > 0:
            self.t = start
            self._run_events(start)
            self.stills = [s for s in self.stills if s >= start]
        if capture or self.stills_dir:
            self._start_capture()

    def _face_anchors(self, nm, actor, folder):
        """Replace the eye joints used for face framing by fixed points in their parent joints (FACE_ANCHORS)."""
        anchors = FACE_ANCHORS.get(folder)
        if not anchors or any(self.joints[(nm, f"eye.{s}")] is None for s in anchors):
            return
        actor.update(force=True)
        new = {}
        for s, pos in anchors.items():
            parent = actor.expose_joint(None, "modelRoot", f"special05.{s}")
            if parent is None or parent.is_empty():
                return
            if (self.joints[(nm, f"eye.{s}")].get_pos(parent) - Point3(*pos)).length() > 0.005:
                return                                      # a different rig: keep the eye joints
            n = parent.attach_new_node(f"face_anchor.{s}")
            n.set_pos(*pos)
            new[(nm, f"eye.{s}")] = n
        self.joints.update(new)

    # ------------------------------------------------------------------ lights
    def _lights(self):
        R = self.base.render
        self.rig = R.attach_new_node("showcase_lights")

        def spot(name, col, fov, shadow):
            s = Spotlight(name)
            s.set_color((*col, 1))
            lens = PerspectiveLens()
            lens.set_fov(fov)
            lens.set_near_far(0.3, 12)
            s.set_lens(lens)
            if shadow:
                s.set_shadow_caster(True, 2048, 2048)
            n = self.rig.attach_new_node(s)
            R.set_light(n)
            return n
        self.key = spot("sc_key", (4.0, 3.75, 3.4), 40, True)
        self.rim = spot("sc_rim", (2.0, 2.3, 2.9), 50, False)
        pl = PointLight("sc_fill")
        pl.set_color((0.55, 0.53, 0.52, 1))
        pl.set_attenuation((1, 0, 0.35))
        self.fill = self.base.camera.attach_new_node(pl)
        self.fill.set_pos(0.25, 0.0, 0.15)
        R.set_light(self.fill)
        amb = AmbientLight("sc_amb")
        amb.set_color((0.05, 0.05, 0.055, 1))
        self.amb = R.attach_new_node(amb)
        R.set_light(self.amb)
        self.rig_lights = [self.key, self.rim, self.fill, self.amb]

    def set_lighting(self, mode):
        """'showcase' = temporary rig; 'game' = the level's own lights + the player's flashlight."""
        R = self.base.render
        g = self.game
        self.lighting = mode
        if mode == "game":
            for n in self.rig_lights:
                R.clear_light(n)
            g.lights.set_power(True, stagger=False)
            fl = g.player.flashlight
            fl.owned = True
            fl.battery = 100.0
            if not fl.on:
                fl.toggle()
        else:
            for n in self.rig_lights:
                R.set_light(n)

    def _place_lights(self, target: Point3, cam_pos: Point3):
        d = target - cam_pos
        d.z = 0
        if d.length_squared() < 1e-6:
            d = Vec3(0, 1, 0)
        d.normalize()
        right = Vec3(d.y, -d.x, 0)
        self.key.set_pos(target - d * 1.6 + right * 1.3 + Vec3(0, 0, 1.1))
        self.key.look_at(target)
        self.rim.set_pos(target + d * 1.5 - right * 1.0 + Vec3(0, 0, 1.2))
        self.rim.look_at(target)

    # ------------------------------------------------------------------ helpers
    def at(self, t, fn):
        import heapq
        self._seq = getattr(self, "_seq", 0) + 1
        heapq.heappush(self.events, (t, self._seq, fn))

    def play(self, who, anim, loop=True, rate=1.0, start=0.0):
        a = self.ok if who == "ok" else self.dan
        if anim not in a.get_anim_names():
            anim = "idle"
        for nm in a.get_anim_names():
            a.set_control_effect(nm, 0.0)
        a.set_control_effect(anim, 1.0)
        if loop:
            a.loop(anim, fromFrame=int(start * 30))
        else:
            a.play(anim, fromFrame=int(start * 30))
        a.set_play_rate(rate, anim)
        self.cur_anim[who] = anim

    def say(self, who, line):
        face = self.ok_face if who == "ok" else self.dan_face
        meta = DIALOGUE / "visemes" / f"{line}.json"
        dur = json.loads(meta.read_text())["duration"] if meta.exists() else 2.0
        face.speak(line, dur)
        if who in self.heads:
            self.heads[who].speaking_for(dur)
        self.sfx(f"voice/{line}.ogg", 1.0)
        text = json.loads((DIALOGUE / "chapter1.json").read_text()).get(line, {}).get("text", "")
        self.sub.setText(text)
        self.at(self.t + dur + 0.3, lambda: self.sub.setText(""))

    def sfx(self, rel, vol=0.8, dur=None):
        p = AUDIO / rel
        if not p.exists():
            return
        self.audio_log.append((self.t, p, vol, dur))
        if not self.capture:
            snd = self.base.loader.load_sfx(path_str(p))
            snd.set_volume(vol)
            snd.play()
            if dur:
                self.at(self.t + dur, snd.stop)

    def show(self, *who):
        self.ok.show() if "ok" in who else self.ok.hide()
        self.dan.show() if "dan" in who else self.dan.hide()

    def look(self, who, point):
        """Eyes (and head, when the character has look bones) toward a world point; None = forward;
        "cam" = keep tracking the (moving) camera."""
        self.track_cam[who] = point == "cam"
        if point == "cam":
            point = self.cam_point()
        face = self.ok_face if who == "ok" else self.dan_face
        face.look_at(point)
        if who in self.heads:
            self.heads[who].set_target(point)

    def cam_point(self):
        return self.base.camera.get_pos(self.base.render)

    # ------------------------------------------------------------------ shot list
    def _build(self):
        okf, dnf = self.ok_face, self.dan_face
        cap = self.caption.setText
        self.shots = []

        def shot(t0, t1, who, joint, offset, toff, fov, label, setup=None, move=None, orbit=0.0, show=None):
            self.shots.append(dict(t0=t0, t1=t1, who=who, joint=joint, offset=Vec3(*offset), toff=Vec3(*toff),
                                   fov=fov, move=move, orbit=orbit))

            def go():
                self.show(*(show or (who,)))
                cap(label)
                if setup:
                    setup()
            self.at(t0, go)

        def reset(who, pos, h):
            a = self.ok if who == "ok" else self.dan
            a.set_pos(pos)
            a.set_h(h)

        # 1. Daniel, neutral lighting
        def d1():
            reset("dan", DAN_POS, DAN_H)
            self.play("dan", "idle")
            dnf.set_expression("neutral", 1.0, blend=0.0)
            self.look("dan", None)
        shot(0.0, 7.0, "dan", "face", (0.04, 0.62, -0.02), (0, 0.0, -0.035), 24,
             "1  Daniel - face, neutral light", d1)

        # 2. Daniel speaking
        def d2():
            self.play("dan", "breath_heavy")
            dnf.mix_expressions({"confusion": 0.7, "fear": 0.3}, blend=0.6)
            self.look("dan", "cam")
            self.at(7.4, lambda: self.say("dan", "d_who_are_you"))
            self.at(9.8, lambda: (dnf.mix_expressions({"fear": 0.6, "exhaustion": 0.5}, blend=0.8),
                                  self.say("dan", "d_breathe")))
            self.at(13.3, lambda: (dnf.mix_expressions({"sadness": 0.7, "exhaustion": 0.4}, blend=0.8),
                                   self.say("dan", "d_sorry")))
        shot(7.0, 17.0, "dan", "face", (0.22, 0.52, -0.03), (0, 0.0, -0.04), 22,
             "2  Daniel - speaking, lip sync", d2)

        # 3. Daniel's eyes
        def d3():
            dnf.set_expression("exhaustion", 0.5, blend=0.5)
            self.look("dan", "cam")
            for tt, dx in ((18.4, 0.5), (19.6, -0.5), (20.8, 0.0), (21.8, 0.25)):
                self.at(tt, lambda dx=dx: self.look("dan", self.cam_point() + Vec3(0, dx, -0.15 * abs(dx))))
        shot(17.0, 23.0, "dan", "face", (0.0, 0.34, 0.0), (0, 0.0, -0.014), 16,
             "3  Daniel - eyes: blinks, saccades, gaze", d3)

        # 4. Daniel's hands
        def d4():
            self.play("dan", "fp_examine_hands", loop=False, start=1.6)
            dnf.set_expression("shock", 0.5, blend=0.4)
        shot(23.0, 30.0, "dan", "hand_r", (0.30, 0.85, 0.08), (0, 0.0, 0.0), 30,
             "4  Daniel - hands, independent fingers", d4)

        # 5. Okafor before aggression
        def o1():
            reset("ok", OK_POS, OK_H)
            self.play("ok", "idle")
            okf.mix_expressions({"sadness": 0.7, "exhaustion": 0.4}, blend=0.0)
            self.look("ok", None)
        shot(30.0, 37.0, "ok", "face", (0.18, 0.58, -0.04), (0, 0.0, -0.035), 24,
             "5  Okafor - face before aggression", o1)

        # 6. crying and pleading
        def o2():
            self.play("ok", "kneel_weep")
            okf.set_expression("crying", 1.0, blend=0.3)
            self.look("ok", None)
            self.sfx("sfx/sfx_sobbing_loop.ogg", 0.7, dur=5.0)
        shot(37.0, 42.0, "ok", "face", (0.55, 0.80, -0.08), (0, 0.0, -0.06), 30,
             "6  Okafor - crying", o2)

        def o3():
            self.play("ok", "kneel_look", loop=False)
            okf.mix_expressions({"fear": 0.85, "crying": 0.55}, blend=0.8)
            self.at(42.9, lambda: self.look("ok", "cam"))
            self.at(43.2, lambda: self.say("ok", "ok_please"))
        shot(42.0, 47.0, "ok", "face", (0.05, 0.60, -0.06), (0, 0.0, -0.035), 24,
             "6  Okafor - pleading: \"Please... don't let me hurt anyone.\"", o3)

        def o4():
            reset("ok", OK_POS, OK_H)
            self.play("ok", "plead")
            okf.mix_expressions({"fear": 0.8, "crying": 0.6}, blend=0.4)
            self.look("ok", "cam")
            self.at(47.4, lambda: self.say("ok", "ok_please2"))
        shot(47.0, 50.0, "ok", "face", (0.12, 0.62, -0.05), (0, 0.0, -0.035), 26,
             "6  Okafor - pleading, standing", o4)

        # 7. tracking the player (camera orbits, her eyes + head follow, body stays)
        def o5():
            self.play("ok", "idle")
            okf.mix_expressions({"fear": 0.6, "sadness": 0.5}, blend=0.5)
            self.look("ok", "cam")
        shot(50.0, 58.0, "ok", "face", (0.0, 0.95, 0.0), (0, 0.0, -0.05), 30,
             "7  Okafor - tracking the player: eyes lead, head follows, body stays", o5, orbit=100.0)

        # 8. transition into infected aggression
        def o6():
            self.play("ok", "transform", loop=False)
            okf.mix_expressions({"fear": 0.7, "pain": 0.7}, blend=0.2)
            self.at(58.3, lambda: self.say("ok", "ok_run"))
            self.at(58.7, lambda: self.sfx("sfx/sfx_stinger.ogg", 0.6))
            self.at(59.7, lambda: okf.set_expression("snarl", 1.0, blend=0.45))
            self.at(59.7, lambda: self.sfx("sfx/sfx_infected_attack_2.ogg", 0.7))
            self.at(60.5, lambda: self.look("ok", "cam"))
        shot(58.0, 66.0, "ok", "face", (0.18, 0.58, -0.16), (0, 0.0, -0.035), 27,
             "8  Okafor - transition into infected aggression", o6)

        # 9. locomotion
        def o7():
            reset("ok", Point3(26.4, 11.0, 0), 90.0)
            self.play("ok", "run")
            okf.set_expression("snarl", 1.0, blend=0.0)
            self.look("ok", None)
            self.sfx("sfx/sfx_infected_chase_loop.ogg", 0.6, dur=4.0)

        def ok_run(dt):
            if self.ok.get_x() > 17.6:
                self.ok.set_x(self.ok.get_x() - 3.6 * dt)
        shot(66.0, 70.0, "ok", "pelvis", (-2.6, 0.9, 0.1), (0, 0, 0.1), 46,
             "9  Okafor - run", o7, ok_run)

        def d5():
            reset("dan", Point3(17.4, 11.0, 0), -90.0)
            self.play("dan", "walk")
            dnf.set_expression("exhaustion", 0.7, blend=0.0)
            self.look("dan", None)

        def dan_walk(dt):
            self.dan.set_x(self.dan.get_x() + 1.35 * dt)
        shot(70.0, 73.5, "dan", "pelvis", (-2.7, 0.6, 0.15), (0, 0, 0.1), 44, "9  Daniel - walk", d5, dan_walk)

        def d6():
            reset("dan", Point3(22.3, 8.3, 0), 0.0)
            self.play("dan", "run")
            dnf.set_expression("fear", 0.9, blend=0.0)

        def dan_run(dt):
            if self.dan.get_y() < 14.9:
                self.dan.set_y(self.dan.get_y() + 3.9 * dt)
        shot(73.5, 76.0, "dan", "pelvis", (2.2, 0.9, 0.1), (0, 0, 0.1), 50, "9  Daniel - run", d6, dan_run)

        # 10. the game's original horror lighting (level lights + the player's flashlight)
        def h1():
            self.set_lighting("game")
            reset("ok", Point3(21.8, 11.4, 0), -90.0)
            self.play("ok", "kneel_weep")
            okf.set_expression("crying", 1.0, blend=0.0)
            self.look("ok", None)
            self.sfx("sfx/sfx_sobbing_loop.ogg", 0.6, dur=5.0)
        shot(76.0, 81.0, "ok", "head", (1.7, 0.3, 0.45), (0, 0, -0.1), 60,
             "10  game lighting - Okafor in the player's flashlight", h1)

        def h2():
            self.play("ok", "kneel_look", loop=False)
            okf.mix_expressions({"fear": 0.9, "crying": 0.4}, blend=0.5)
            self.at(81.6, lambda: self.look("ok", "cam"))
            self.at(83.4, lambda: okf.set_expression("snarl", 0.9, blend=0.5))
        shot(81.0, 85.0, "ok", "face", (0.9, 0.6, 0.15), (0, 0, -0.04), 50,
             "10  game lighting - she looks up at the player", h2)

        def h3():
            reset("dan", Point3(20.4, 10.4, 0), -90.0)
            self.play("dan", "breath_heavy")
            dnf.mix_expressions({"fear": 0.8, "exhaustion": 0.4}, blend=0.0)
            self.look("dan", "cam")
        shot(85.0, 90.0, "dan", "face", (0.25, 1.2, 0.05), (0, 0, -0.05), 46,
             "10  game lighting - Daniel in the flashlight", h3)

    # ------------------------------------------------------------------ per frame
    def update(self, dt):
        if self.done:
            return
        t0 = time.perf_counter()
        self.t += dt
        self._run_events(self.t)
        if self.t >= self.end:
            self.finish()
            return
        shot = None
        for s in self.shots:
            if s["t0"] <= self.t < s["t1"]:
                shot = s
        if shot is None:
            return
        if shot["move"]:
            shot["move"](dt)
        a = self.ok if shot["who"] == "ok" else self.dan
        R = self.base.render
        if shot["joint"] == "face":
            el = self.joints[(shot["who"], "eye.L")].get_pos(R)
            er = self.joints[(shot["who"], "eye.R")].get_pos(R)
            target = (el + er) * 0.5 + a.get_quat(R).xform(shot["toff"])
        else:
            target = self.joints[(shot["who"], shot["joint"])].get_pos(R) + shot["toff"]
        k = (self.t - shot["t0"]) / max(0.1, shot["t1"] - shot["t0"])
        off_local = shot["offset"] + Vec3(0.03 * math.sin(self.t * 0.6), -0.05 * k, 0.01 * math.sin(self.t * 0.8))
        if shot["orbit"]:
            ang = math.radians(-shot["orbit"] / 2 + shot["orbit"] * smooth(k))
            ca, sa = math.cos(ang), math.sin(ang)
            off_local = Vec3(off_local.x * ca - off_local.y * sa, off_local.x * sa + off_local.y * ca, off_local.z)
        if shot["joint"] == "face":
            # follow the head's yaw (eye axis against world up) so close-ups stay on the face when she
            # turns her head; heights stay per shot
            left = el - er
            left.z = 0
            if left.length_squared() < 1e-8:
                left = a.get_quat(R).xform(Vec3(-1, 0, 0))
            left.normalize()
            up = Vec3(0, 0, 1)
            fwd = left.cross(up)
            fwd.normalize()
            right = -left
            cam_pos = target + right * off_local.x + fwd * off_local.y + up * off_local.z
            cam_pos.z = max(cam_pos.z, 0.35)
        else:
            cam_pos = target + a.get_quat(R).xform(off_local)
        node = self.cam.head
        node.set_pos(R, cam_pos)
        node.look_at(R, target)
        self.lens.set_fov(shot["fov"])
        if self.lighting == "showcase":
            self._place_lights(target, cam_pos)
        else:
            g = self.game
            g.player.flashlight.update(dt)
            if g.level.update_visibility(cam_pos.x, cam_pos.y):
                pass
            cr = g.level.current_room
            rooms = {cr.id, *cr.visible} if cr else set()
            g.lights.update(dt, cam_pos, rooms)
        # moving targets: keep the gaze on the camera while it moves (orbit / dolly)
        for who in ("ok", "dan"):
            if self.track_cam[who]:
                f = self.ok_face if who == "ok" else self.dan_face
                f.look_point = self.cam_point()
                if who in self.heads:
                    self.heads[who].set_target(f.look_point)
        if self.debug and int(self.t * 2) != int((self.t - dt) * 2):
            print(f"[showcase] t={self.t:5.1f} who={shot['who']} anim={self.cur_anim[shot['who']]} "
                  f"target={target} cam={cam_pos}", flush=True)
        f0 = time.perf_counter()
        for nm, ht in self.heads.items():
            ht.update(dt)
        self.ok_face.update(dt)
        self.dan_face.update(dt)
        self.face_ms.append((time.perf_counter() - f0) * 1000.0)
        self.frame_ms.append((time.perf_counter() - t0) * 1000.0)

    def _run_events(self, now):
        import heapq
        while self.events and self.events[0][0] <= now:
            _, _, fn = heapq.heappop(self.events)
            fn()

    def finish(self):
        if self.done:
            return
        self.done = True
        fm = sorted(self.face_ms) or [0.0]
        stats = {"face_and_head_update_ms_mean_two_characters": round(sum(fm) / len(fm), 3),
                 "face_and_head_update_ms_p95": round(fm[int(0.95 * (len(fm) - 1))], 3),
                 "showcase_cpu_ms_mean": round(sum(self.frame_ms) / max(1, len(self.frame_ms)), 3),
                 "frames": len(self.face_ms), "characters": str(self.root),
                 "head_trackers": sorted(self.heads)}
        self.game.showcase_stats = stats
        print("[showcase] stats", json.dumps(stats), flush=True)
        if self.capture or self.stills_dir:
            self._finish_capture()
        self.game.quit()

    # ------------------------------------------------------------------ capture (fixed 30 fps)
    def _start_capture(self):
        from panda3d.core import ClockObject
        self.clock = ClockObject.get_global_clock()
        self.clock.set_mode(ClockObject.M_non_real_time)
        self.clock.set_frame_rate(30)
        w, h = self.base.win.get_x_size(), self.base.win.get_y_size()
        self.size = (w, h)
        self.ff = None
        if self.capture:
            self.tmp = Path(tempfile.mkdtemp())
            self.silent = self.tmp / "video.mp4"
            self.ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                        "-s", f"{w}x{h}", "-r", "30", "-i", "-", "-vf", "vflip", "-c:v", "libx264",
                                        "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(self.silent)],
                                       stdin=subprocess.PIPE)
        if self.stills_dir:
            Path(self.stills_dir).mkdir(parents=True, exist_ok=True)
        self.base.taskMgr.add(self._grab, "showcase_grab", sort=55)

    def _grab(self, task):
        if self.done:
            return task.done
        if self.ff is not None:
            tex = self.base.win.get_screenshot()
            if tex is not None:
                img = tex.get_ram_image_as("RGB")
                if len(img) == self.size[0] * self.size[1] * 3:
                    self.ff.stdin.write(bytes(img))
        if self.stills_dir and self.stills and self.t >= self.stills[0]:
            from panda3d.core import Filename
            ts = self.stills.pop(0)
            name = f"still_{ts:05.1f}s.png"
            self.base.win.save_screenshot(Filename.from_os_specific(str(Path(self.stills_dir) / name)))
        return task.cont

    def _finish_capture(self):
        if self.ff is None:
            return
        self.ff.stdin.close()
        self.ff.wait()
        out = Path(self.capture)
        out.parent.mkdir(parents=True, exist_ok=True)
        ev = [e for e in self.audio_log if e[1].exists()]
        if not ev:
            self.silent.replace(out)
            return
        inputs, filt = [], []
        for i, (t0, p, vol, dur) in enumerate(ev):
            inputs += ["-i", str(p)]
            ms = int(t0 * 1000)
            trim = f"atrim=0:{dur},afade=t=out:st={max(0.0, dur - 0.4)}:d=0.4," if dur else ""
            filt.append(f"[{i + 1}:a]{trim}adelay={ms}|{ms},volume={vol},aformat=channel_layouts=stereo[a{i}]")
        filt.append("".join(f"[a{i}]" for i in range(len(ev))) + f"amix=inputs={len(ev)}:normalize=0,apad[aout]")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(self.silent), *inputs, "-filter_complex",
                        ";".join(filt), "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        "-t", f"{self.LENGTH:.2f}", str(out)], check=True)
        print("[showcase] wrote", out, flush=True)
