"""In-engine cinematics (opening "Waking" and ending "Up") built as keyed timelines.

The opening ends exactly on the player's starting camera pose so the hand-off
to gameplay is seamless (no cut).
"""
from __future__ import annotations

import math

from direct.actor.Actor import Actor
from panda3d.core import CardMaker, Point3, Vec3

from ..config import CHARACTERS, path_str


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


class Timeline:
    def __init__(self):
        self.events = []       # (time, fn)
        self.t = 0.0
        self.i = 0

    def at(self, t, fn):
        self.events.append((t, fn))
        self.events.sort(key=lambda e: e[0])
        return self

    def update(self, dt):
        self.t += dt
        while self.i < len(self.events) and self.events[self.i][0] <= self.t:
            self.events[self.i][1]()
            self.i += 1

    @property
    def done(self):
        return self.i >= len(self.events)


class OpeningCinematic:
    LENGTH = 38.5

    def __init__(self, game):
        self.game = game
        self.base = game.base
        self.done = False
        self.tl = Timeline()
        self.cam = game.player.camera
        ld = game.level.data
        self.bed = ld["bed_view"]
        self.start = ld["player_start"]
        self.cam.locked = True
        self.cam.root.set_pos(0, 0, 0)
        self.cam.root.set_h(0)
        self.cam.head.set_pos(0, 0, 0)
        self.cam.head.set_hpr(0, 0, 0)
        self.node = self.cam.head          # we drive the head directly in world space
        self.post = game.render.post
        self.post.eyelid = 0.0
        self.post.fade = 1.0
        self.post.blur = 1.0
        self.pose = dict(pos=Point3(*self.bed["pos"]), hpr=Vec3(*self.bed["hpr"]))
        self.hands = None
        self.skip_hold = 0.0
        self._build()

    # ------------------------------------------------------------------ helpers
    def _rec_led(self, on):
        n = self.game.director.recorder_led
        if n is not None:
            n.show() if on else n.hide()

    def _spawn_hands(self):
        """First-person arms: Daniel's rigged body, body mesh hidden, arms only (fp_arms)."""
        p = CHARACTERS / "daniel_kane" / "daniel_kane_game.glb"
        if not p.exists():
            return
        a = Actor(path_str(p))
        arms = a.find("**/fp_arms")
        from panda3d.core import BoundingSphere, Point3 as _P3
        for gn in a.find_all_matches("**/+GeomNode"):          # skinned bounds are bind-pose only
            gn.node().set_bounds(BoundingSphere(_P3(0, 0, 1.0), 1.8))
            gn.node().set_final(True)
        if not arms.is_empty():
            # only the first-person arms: hide body, head parts, eyes, teeth, hair (Category 1.1 model)
            for gn in a.find_all_matches("**/+GeomNode"):
                if gn.get_name() != "fp_arms":
                    gn.hide()
        # pivot at the eye, pitched up so the raised hands sit inside the vertical field of view
        pivot = self.base.camera.attach_new_node("fp_pivot")
        pivot.set_p(30.0)
        a.reparent_to(pivot)
        eye = 1.66           # eye height of Daniel's rebuilt rig at 1.82 m (rig_report.json, parts.eye_*)
        a.set_pos(0.0, -0.06, -eye)
        self.hands_pivot = pivot
        a.set_bin("fixed", 0)
        a.play("fp_examine_hands")
        self.hands = a

    def _remove_hands(self):
        if self.hands is not None:
            self.hands.cleanup()
            self.hands.remove_node()
            self.hands = None
            self.hands_pivot.remove_node()

    # ------------------------------------------------------------------ script
    def _build(self):
        g, A, tl = self.game, self.game.audio, self.tl
        d = g.director
        tl.at(0.0, lambda: A.layer("cine_heart", "sfx_heartbeat", 0.9, fade=0.2))
        tl.at(0.3, lambda: A.layer("cine_monitor", "sfx_monitor_loop", 0.35, fade=2.0, pos=(0.45, 1.45, 1.3)))
        tl.at(1.4, lambda: A.play("sfx_distant_impacts", 0.7))
        tl.at(3.6, lambda: A.layer("amb_base", "amb_underground_loop", 0.55, fade=6.0))
        tl.at(8.5, lambda: A.play("sfx_distant_impacts", 0.4, rate=0.85))
        tl.at(19.6, lambda: self._rec_led(True))
        tl.at(19.7, lambda: A.play("sfx_tape_play", 0.8, pos=(1.55, 3.55, 0.85)))
        tl.at(20.8, lambda: g.dialogue.say("rec_01", source=d.recorder_node, speaker="recorder"))
        tl.at(31.0, lambda: self._rec_led(False))
        tl.at(31.2, lambda: A.play("sfx_tape_play", 0.4, rate=1.4, pos=(1.55, 3.55, 0.85)))
        tl.at(31.8, lambda: g.dialogue.say("d_who_are_you", queue=False))
        tl.at(33.4, lambda: (A.layer_stop("cine_heart", 0.3), A.layer_stop("cine_monitor", 0.2),
                             A.duck_ambience(0.0, 0.6)))
        tl.at(36.4, self._impact)
        tl.at(37.0, lambda: A.duck_ambience(1.0, 3.0))
        tl.at(13.0, self._spawn_hands)
        tl.at(19.8, self._remove_hands)
        tl.at(self.LENGTH, self.finish)

    def _impact(self):
        g = self.game
        g.audio.play("sfx_door_impact", 1.0, pos=(2.2, 4.9, 1.2), min_dist=3.0)
        self.cam.add_trauma(0.9)
        g.particles.dust_fall(Point3(2.2, 4.0, 0), 50, 1.3, 2.75)
        g.particles.dust_fall(Point3(1.6, 2.8, 0), 25, 1.0, 2.75)

    # ------------------------------------------------------------------ body performance (Category 1.1)
    GASPS = (8.35, 10.45, 13.3, 14.9, 31.9, 36.45)     # failed sit-up, second try, seeing the hands, "Who are you?", impact

    @staticmethod
    def _breath(t):
        """Irregular breathing (metres of camera rise): ragged rhythm + sharp gasps, settling over time."""
        calm = min(1.0, t / 30.0)
        rate = 2.9 - 0.9 * calm
        b = 0.010 * math.sin(t * rate) + 0.005 * math.sin(t * rate * 1.63 + 1.1) * (0.5 + 0.5 * math.sin(t * 0.7))
        for g in OpeningCinematic.GASPS:
            d = t - g
            if 0 <= d < 1.2:
                b += 0.018 * math.exp(-d * 3.0) * math.sin(min(math.pi, d * 9.0))
        return b

    @staticmethod
    def _sway(t):
        """Disorientation and micro head motion (degrees h, p, r)."""
        dis = math.exp(-t / 18.0)
        h = 1.8 * dis * math.sin(t * 0.43) + 0.35 * math.sin(t * 2.3 + 0.5) * (0.4 + dis)
        p = 1.2 * dis * math.sin(t * 0.61 + 1.0) + 0.3 * math.sin(t * 3.1)
        r = 3.0 * dis * math.sin(t * 0.37 + 0.3)
        return Vec3(h, p, r)

    # ------------------------------------------------------------------ camera
    def _camera(self, t):
        """Hand-keyed camera performance (world space)."""
        bed = Point3(*self.bed["pos"])
        sit = Point3(self.start["pos"][0], self.start["pos"][1] - 0.15, 1.12)
        stand = Point3(self.start["pos"][0], self.start["pos"][1], 1.64)
        lying_hpr = Vec3(*self.bed["hpr"])
        P = self.post
        # eyes: closed .. blink .. open
        if t < 4.0:
            P.eyelid, P.fade = 0.0, max(0.0, 1.0 - t / 3.5)
        elif t < 4.6:
            P.eyelid = 0.35 * smooth((t - 4.0) / 0.6)
        elif t < 5.2:
            P.eyelid = 0.35 * (1 - smooth((t - 4.6) / 0.5))
        elif t < 6.4:
            P.eyelid = 0.75 * smooth((t - 5.2) / 1.2)
        elif t < 6.7:
            P.eyelid = 0.75 - 0.6 * smooth((t - 6.4) / 0.15)
        else:
            P.eyelid = min(1.0, 0.15 + (t - 6.7) * 0.9)
        P.blur = max(0.0, 1.0 - max(0.0, t - 5.0) / 6.0)
        # disorientation: vision swims back out of focus a few times while he comes round
        for c_ in (9.0, 15.5, 24.0):
            P.blur = max(P.blur, 0.35 * math.exp(-((t - c_) / 0.7) ** 2))
        breathe = self._breath(t)
        if t < 8.0:
            pos, hpr = bed + Vec3(0, 0, breathe), lying_hpr + Vec3(math.sin(t * 0.4) * 6, 0, 0)
        elif t < 9.6:            # first attempt to sit up fails
            k = math.sin(math.pi * smooth((t - 8.0) / 1.6)) * 0.35
            pos = bed.lerp(sit, k) if hasattr(bed, "lerp") else bed + (sit - bed) * k
            hpr = lying_hpr + (Vec3(-20, 5, 0) - lying_hpr) * k
            if 8.4 < t < 8.45:
                self.cam.add_trauma(0.25)
        elif t < 10.4:
            pos, hpr = bed + Vec3(0, 0, breathe), lying_hpr
        elif t < 13.0:           # second attempt: swing to the bed edge
            k = smooth((t - 10.4) / 2.6)
            pos = bed + (sit - bed) * k + Vec3(0, 0, math.sin(k * math.pi) * 0.12)
            hpr = lying_hpr + (Vec3(-10, -12, 0) - lying_hpr) * k
        elif t < 19.6:           # looks down at his hands
            k = smooth((t - 13.0) / 1.4)
            pos = sit + Vec3(0, 0, breathe)
            hpr = Vec3(-10, -12, 0) + (Vec3(-6, -38, 0) - Vec3(-10, -12, 0)) * k
            hpr += Vec3(math.sin(t * 0.9) * 3, math.sin(t * 1.3) * 2, 0)
        elif t < 22.0:           # turns to the recorder on the tray (left)
            k = smooth((t - 19.6) / 1.6)
            pos = sit + Vec3(0, 0, breathe)
            hpr = Vec3(-6, -38, 0) + (Vec3(36, -22, 0) - Vec3(-6, -38, 0)) * k
        elif t < 33.4:           # listens
            pos = sit + Vec3(0, 0, breathe)
            hpr = Vec3(36 + math.sin(t * 0.5) * 2, -22 + math.sin(t * 0.7), 0)
            if t > 31.5:
                k = smooth((t - 31.5) / 1.2)
                hpr = Vec3(36, -22, 0) + (Vec3(25, -5, 0) - Vec3(36, -22, 0)) * k
        elif t < 36.4:           # silence
            pos, hpr = sit, Vec3(25, -5, 0)
        elif t < 37.0:           # flinch toward the door
            k = smooth((t - 36.4) / 0.35)
            pos, hpr = sit, Vec3(25, -5, 0) + (Vec3(0, 4, 0) - Vec3(25, -5, 0)) * k
        else:                    # stands up — ends on the gameplay start pose
            k = smooth((t - 37.0) / 1.5)
            pos = sit + (stand - sit) * k
            hpr = Vec3(0, 4 * (1 - k), 0)
        # natural head motion + breathing-driven pitch, faded out so the hand-off pose is exact
        fade = 1.0 - smooth((t - 36.8) / 1.4)
        hpr = hpr + self._sway(t) * fade + Vec3(0, breathe * 40.0 * fade, 0)
        self.node.set_pos(self.base.render, pos)
        self.node.set_hpr(self.base.render, hpr)

    def update(self, dt):
        if self.done:
            return
        if self.game.input.held("skip") and self.tl.t > 2.0:
            self.skip_hold += dt
            self.game.hud.show_hint("Hold to skip", 0.3)
            if self.skip_hold > 1.0:
                self.skip()
                return
        else:
            self.skip_hold = 0.0
        self.tl.update(dt)
        if not self.done:
            self._camera(self.tl.t)

    def skip(self):
        self._remove_hands()
        self.game.audio.layer_stop("cine_heart", 0.2)
        self.game.audio.layer_stop("cine_monitor", 0.2)
        self.game.audio.duck_ambience(1.0, 1.0)
        self.game.audio.layer("amb_base", "amb_underground_loop", 0.55, fade=1.0)
        self._rec_led(False)
        self.finish()

    def finish(self):
        if self.done:
            return
        self.done = True
        P = self.post
        P.eyelid, P.fade, P.blur = 1.0, 0.0, 0.0
        cam = self.cam
        cam.locked = False
        cam.set_view(self.start["heading"], 0.0)
        self.game.on_opening_finished()


class EndingCinematic:
    """Surface door opens on grey daylight and rain; walk out; title card."""

    def __init__(self, game, door):
        self.game = game
        self.done = False
        self.t = 0.0
        self.door = door
        cam = game.player.camera
        self.start_pos = Point3(cam.root.get_pos())
        self.yaw = cam.yaw
        game.player.enabled = False
        cm = CardMaker("daylight")
        cm.set_frame(-3, 3, -0.2, 4)
        self.sky = game.base.render.attach_new_node(cm.generate())
        self.sky.set_pos(door.center.x, door.center.y + 2.2, door.base_z)
        self.sky.set_color(1.6, 1.7, 1.8, 1)
        self.sky.set_light_off(1)
        self.sky.set_shader_off(1)
        self.sky.set_fog_off(1)
        door.open(fast=False, from_pos=game.player.controller.pos)
        game.audio.layer("amb_rain", "amb_rain_loop", 0.9, fade=3.0)
        game.audio.layer_stop("amb_base", 3.0)
        game.audio.layer_stop("amb_tension", 2.0)

    def update(self, dt):
        self.t += dt
        g = self.game
        t = self.t
        cam = g.player.camera
        if t < 4.5:
            k = smooth(t / 4.5)
            fwd = Vec3(0, 1, 0) * 2.6 * k
            cam.root.set_pos(self.start_pos + fwd)
            cam.yaw += ((0.0) - cam.yaw) * min(1.0, dt * 2.0)
            cam.pitch += (6.0 - cam.pitch) * min(1.0, dt * 1.5)
            cam.root.set_h(cam.yaw)
            cam.head.set_hpr(0, cam.pitch, 0)
            g.render.post.exposure = 1.25 + 2.5 * k
        if t >= 5.9 and not self.done and g.continues_into_chapter2():
            # the daylight white-out is the hand-off frame: Chapter 2 continues the same moment
            self.done = True
            g.render.post.fade = 1.0
            self.sky.remove_node()
            g.chapter1_to_chapter2()
            return
        g.render.post.fade_color = Vec3(0.75, 0.77, 0.8) if t < 6.0 else Vec3(0, 0, 0)
        if 3.0 < t < 6.0:
            g.render.post.fade = smooth((t - 3.0) / 3.0)
        elif t >= 6.0:
            g.render.post.fade = 1.0
        if 6.2 < t < 6.3:
            g.hud.big("AFTER HUMANITY", "Chapter One — THE AWAKENING")
        if 10.5 < t < 10.6:
            g.hud.big("AFTER HUMANITY", "Chapter One — THE AWAKENING\n\nTo be continued.")
        if t > 14.0 and not self.done:
            self.done = True
            g.on_chapter_complete()
