"""The Mourner agent (Chapter 1: Miriam Okafor).

State machine:
  DORMANT -> AWAKENING -> CHASE <-> ATTACK / STAGGER / LUCID
  CHASE -> SEARCH -> RETURN -> DORMANT        (she goes back to where she locked herself in)
  WANDER / INVESTIGATE for noises heard when not hunting
Everything here is driven by perception (sight + hearing) — no cheating
knowledge of the player's position except through those senses.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

from direct.actor.Actor import Actor
from panda3d.bullet import BulletSphereShape
from panda3d.core import BitMask32, NodePath, Point3, TransformState, Vec3

from .. import config as C
from ..config import CHARACTERS, DIALOGUE, path_str
from . import perception as P

DORMANT, AWAKENING, WANDER, INVESTIGATE, CHASE, ATTACK, STAGGER, LUCID, SEARCH, RETURN = (
    "dormant", "awakening", "wander", "investigate", "chase", "attack", "stagger", "lucid", "search", "return")

CLIP_SPEED = {"walk": 0.95, "run": 3.6}
SPEED = {WANDER: 0.8, INVESTIGATE: 1.35, CHASE: 3.45, SEARCH: 0.9, RETURN: 1.0}
TURN_RATE = {CHASE: 300.0, ATTACK: 200.0, "default": 160.0}
ATTACK_RANGE = 1.35
HIT_RANGE = 1.75
DAMAGE = 34.0
import os as _os
_DEBUG = bool(_os.environ.get("AH_DEBUG_AI"))


class Infected:
    def __init__(self, game, spawn: dict):
        self.game = game
        base = game.base
        import os as _o
        cdir = Path(_o.environ["AH_CHARACTERS_DIR"]).resolve() if _o.environ.get("AH_CHARACTERS_DIR") else CHARACTERS
        game_model = cdir / "infected_nurse" / "infected_nurse_game.glb"
        model = game_model if game_model.exists() else cdir / "infected_nurse" / "infected_nurse.glb"
        self.actor = Actor(path_str(model))
        # GPU skinning keeps bind-pose bounds, so close-range poses (lunge at the camera, kneeling) could be
        # frustum-culled.  A fixed sphere covering every pose (1.7 m around the hips) keeps her visible up
        # close while still letting the renderer cull her when she is out of view (infinite bounds cost
        # ~4 ms/frame on the software renderer: she was drawn from every room).
        from panda3d.core import BoundingSphere, Point3 as _P3
        for gn in self.actor.find_all_matches("**/+GeomNode"):
            gn.node().set_bounds(BoundingSphere(_P3(0, 0, 0.95), 1.7))
            gn.node().set_final(True)
        self.root = game.level.root.attach_new_node("okafor")
        self.actor.reparent_to(self.root)
        self.actor.set_two_sided(False)
        self.pos = Point3(*spawn["pos"])
        self.home = Point3(self.pos)
        self.home_h = spawn["heading"]
        self.h = spawn["heading"]
        self.root.set_pos(self.pos)
        self.root.set_h(self.h)
        self.state = DORMANT
        self.state_t = 0.0
        self.anim = None
        self.anim_blend: dict[str, float] = {}
        self.actor.enable_blend()
        self.path: list = []
        self.path_timer = 0.0
        self.goal = None
        self.last_seen = None
        self.last_seen_t = 99.0
        self.sees = False
        self.awareness = 0.0               # beam/proximity build-up while dormant
        self.noise_queue: list = []
        self.attack_done = False
        self.cooldown = 0.0
        self.lucid_cd = 14.0
        self.stun = 0.0
        self.push = Vec3(0, 0, 0)
        self.door_wait = 0.0
        self.step_phase = 0.0
        self.rng = random.Random(7)
        self.shape = BulletSphereShape(0.27)
        self.mask = BitMask32.bit(C.BIT_WORLD) | BitMask32.bit(C.BIT_DOOR)
        self.sight = P.SightParams()
        self.voice = None
        self.cry_node = self.root.attach_new_node("voice_src")
        self.cry_node.set_z(1.35)
        # Category 1.1: bone-driven face (expressions, visemes, blinks, gaze); the old jaw-only
        # MouthDriver remains below for models without a face rig
        try:
            from ..characters.face import FaceRig
            self.face = None if _o.environ.get("AH_CHARACTERS_DIR") else FaceRig(self.actor, "infected_nurse")
        except (OSError, KeyError, ValueError):
            self.face = None
        self.mouth = self.face if self.face is not None else MouthDriver(self.actor)
        # Category 1.2: character materials (normal / roughness maps, SSS, alpha-tested hair) and the
        # head / neck look-at joints.  Neither touches the root, so perception, navigation and attack
        # timing are unchanged.
        self.head = None
        try:
            from ..characters.materials import apply_character_materials, legacy_look
            apply_character_materials(self.actor, game.settings.preset)
            if self.face is not None and legacy_look():
                self.face.secondary = False
            from ..characters.head import HeadTracker
            ht = HeadTracker(self.actor, face=self.face)
            self.head = ht if ht.available and not legacy_look() else None
        except ImportError:
            self.head = None
        self.events: list[str] = []         # for the test bot / logs
        self.awakened = False
        self.play_anim("kneel_weep", loop=True, blend=0.0)
        game.audio.layer("okafor_cry", "sfx_sobbing_loop", 0.0, fade=0.1, node=self.cry_node, min_dist=1.5)

    # ------------------------------------------------------------- animation
    def play_anim(self, name, loop=True, rate=1.0, blend=0.25, restart=True):
        if self.anim == name and not restart:
            self.actor.set_play_rate(rate, name)
            return
        if loop:
            self.actor.loop(name, restart=restart)
        else:
            self.actor.play(name)
        self.actor.set_play_rate(rate, name)
        if blend <= 0.0:
            for a in list(self.anim_blend):
                if a != name:
                    self.actor.set_control_effect(a, 0.0)
                    self.actor.stop(a)
            self.anim_blend = {name: 1.0}
            self.actor.set_control_effect(name, 1.0)
        else:
            self.anim_blend.setdefault(name, 0.0)
            self.blend_time = blend
        self.anim = name

    def _update_blend(self, dt):
        if len(self.anim_blend) <= 1 and self.anim in self.anim_blend and self.anim_blend[self.anim] >= 1.0:
            return
        step = dt / max(getattr(self, "blend_time", 0.25), 1e-3)
        for a in list(self.anim_blend):
            w = self.anim_blend[a]
            w = min(1.0, w + step) if a == self.anim else max(0.0, w - step)
            self.anim_blend[a] = w
            self.actor.set_control_effect(a, w)
            if w <= 0.0 and a != self.anim:
                self.actor.stop(a)
                del self.anim_blend[a]

    # ------------------------------------------------------------- state
    def set_state(self, s):
        if s == self.state:
            return
        self.events.append(f"{self.state}->{s}")
        self.game.events.emit("okafor_state", old=self.state, new=s)
        self.state = s
        self.state_t = 0.0
        self.path = []
        a = self.game.audio
        if s == CHASE:
            a.layer_stop("okafor_cry", 0.6)
            a.layer("okafor_breath", "sfx_infected_chase_loop", 0.9, fade=0.4, node=self.cry_node, min_dist=1.5)
        elif s in (WANDER, RETURN, DORMANT, SEARCH):
            a.layer_stop("okafor_breath", 1.2)
            a.layer("okafor_cry", "sfx_sobbing_loop", 0.8 if s == DORMANT else 0.6, fade=1.5,
                    node=self.cry_node, min_dist=1.5)
        if s == DORMANT and _DEBUG and int(self.state_t * 2) != int((self.state_t - dt) * 2):
            print(f"[okafor] dormant aware={self.awareness:.2f} dist={dist:.2f} beam={beam:.2f} "
                  f"toward={beam_toward:.2f} crouch={pl.controller.crouching} noises={len(noises)}", flush=True)
        if s == DORMANT:
            self.play_anim("kneel_weep", loop=True, blend=0.6)
            self.awakened = False            # back on her knees: the full encounter can happen again
            self.awareness = 0.0

    def say(self, line, delay=0.0):
        def _go(task=None):
            dur = self.game.dialogue.say(line, source=self.cry_node, speaker="okafor")
            self.mouth.speak(line, dur)
            return None
        if delay > 0:
            self.game.base.taskMgr.do_method_later(delay, _go, f"okafor_say_{line}")
        else:
            _go()

    # ------------------------------------------------------------- senses
    def hear(self, pos, loudness, kind):
        self.noise_queue.append((Point3(pos), loudness, kind))

    def _los(self, a: Point3, b: Point3) -> bool:
        r = self.game.world.ray_test_closest(a, b, self.mask)
        return not r.has_hit()

    def _perceive(self):
        pl = self.game.player
        eye = self.pos + Vec3(0, 0, 1.5)
        target = pl.controller.pos + Vec3(0, 0, 0.8 if pl.controller.crouching else 1.25)
        fwd = Vec3(-math.sin(math.radians(self.h)), math.cos(math.radians(self.h)), 0)
        dist = (target - eye).length()
        beam = pl.flashlight.beam_strength()
        to_agent = Vec3(eye - pl.camera.eye_pos())
        to_agent.normalize()
        beam_toward = pl.camera.forward().dot(to_agent) if beam > 0 else -1.0
        light = self.game.lights.light_level_at(pl.controller.pos + Vec3(0, 0, 1.0))
        rng = P.sight_range(self.sight, light, beam, beam_toward, pl.controller.crouching)
        fov = self.sight.fov_deg
        sees = dist <= rng and P.in_fov((eye.x, eye.y), (fwd.x, fwd.y), (target.x, target.y), fov) and self._los(eye, target)
        # point-blank: always notices someone touching distance
        if dist < 1.1 and self._los(eye, target):
            sees = True
        self.sees = sees
        if sees:
            self.last_seen = Point3(pl.controller.pos)
            self.last_seen_t = 0.0
        return sees, dist, beam, beam_toward

    # ------------------------------------------------------------- movement
    def _turn_to(self, target_h, dt, rate=None):
        rate = rate or TURN_RATE.get(self.state, TURN_RATE["default"])
        d = (target_h - self.h + 180) % 360 - 180
        step = rate * dt
        self.h += max(-step, min(step, d))
        return abs(d) < 8

    def _heading_to(self, p):
        return math.degrees(math.atan2(-(p.x - self.pos.x), p.y - self.pos.y))

    def _move(self, dt, speed):
        """Follow the current path at `speed`; returns True when the goal is reached."""
        if not self.path:
            return True
        wp = Point3(self.path[0][0], self.path[0][1], 0)
        to = wp - Point3(self.pos.x, self.pos.y, 0)
        if to.length() < 0.35:
            self.path.pop(0)
            return not self.path
        th = self._heading_to(wp)
        facing = self._turn_to(th, dt)
        # slow down for sharp turns (no moonwalking)
        fwd = Vec3(-math.sin(math.radians(self.h)), math.cos(math.radians(self.h)), 0)
        align = max(0.15, fwd.dot(to.normalized()))
        v = fwd * speed * align
        # doors on the way
        door = self.game.doors.nearest(self.pos + fwd * 0.6, 1.2)
        if door is not None and not door.is_open and door.unlocked:
            self.door_wait += dt
            if self.door_wait > 0.55:
                door.open(fast=True, from_pos=self.pos)
                self.game.audio.play("sfx_door_impact" if self.state == CHASE else "sfx_door_open",
                                     0.8, pos=door.center, min_dist=2.0)
                self.door_wait = 0.0
            return False
        self.door_wait = 0.0
        self._slide(v * dt)
        self.current_speed = speed * align
        return False

    def _slide(self, delta: Vec3):
        pos = Point3(self.pos)
        for _ in range(3):
            if delta.length_squared() < 1e-10:
                break
            a = TransformState.make_pos(pos + Vec3(0, 0, 0.9))
            b = TransformState.make_pos(pos + delta + Vec3(0, 0, 0.9))
            r = self.game.world.sweep_test_closest(self.shape, a, b, self.mask, 0.0)
            if not r.has_hit():
                pos += delta
                break
            f = r.get_hit_fraction()
            d = Vec3(delta)
            ln = d.length()
            d.normalize()
            pos += d * max(0.0, f * ln - 0.01)
            n = Vec3(r.get_hit_normal())
            n.z = 0
            if n.length_squared() < 1e-8:
                break
            n.normalize()
            rem = delta * (1 - f)
            delta = rem - n * rem.dot(n)
        # personal space around the player (never overlap the camera)
        pp = self.game.player.controller.pos
        sep = Vec3(pos.x - pp.x, pos.y - pp.y, 0)
        if 1e-6 < sep.length() < 0.62:
            sep.normalize()
            pos = Point3(pp.x, pp.y, pos.z) + sep * 0.62
        self.pos = pos

    def _repath(self, goal, every=0.35, dt=0.0):
        self.path_timer -= dt
        if self.path_timer > 0 and self.path and self.goal is not None and (self.goal - goal).length() < 0.6:
            return
        self.path_timer = every
        self.goal = Point3(goal)
        p = self.game.nav.find_path((self.pos.x, self.pos.y), (goal.x, goal.y))
        self.path = p or []

    # ------------------------------------------------------------- update
    def update(self, dt):
        self.state_t += dt
        self.last_seen_t += dt
        self.cooldown = max(0.0, self.cooldown - dt)
        self.lucid_cd -= dt
        self.current_speed = 0.0
        sees, dist, beam, beam_toward = self._perceive()
        noises = self.noise_queue
        self.noise_queue = []
        s = self.state
        pl = self.game.player

        if s == DORMANT and _DEBUG and int(self.state_t * 2) != int((self.state_t - dt) * 2):
            print(f"[okafor] dormant aware={self.awareness:.2f} dist={dist:.2f} beam={beam:.2f} "
                  f"toward={beam_toward:.2f} crouch={pl.controller.crouching} noises={len(noises)}", flush=True)
        if s == DORMANT:
            # facing away, hands over face: hearing + proximity + light on her
            gain = 0.0
            if beam > 0.05 and beam_toward > 0.93 and dist < 9.0 and self._los(self.pos + Vec3(0, 0, 1.2), pl.camera.eye_pos()):
                gain += 0.55 * beam                      # light on her: she turns toward it
            if dist < 3.4 and not pl.controller.crouching:
                gain += 0.9                               # someone standing over her
            elif dist < 2.0:
                gain += 0.5                               # even crouched, too close
            if gain > 0.0:
                self.awareness += dt * gain
            else:
                self.awareness = max(0.0, self.awareness - dt * 0.2)
            for (np_, loud, kind) in noises:
                if kind in ("generator", "breaker"):
                    continue                     # machinery through the walls doesn't rouse her
                occl = not self._los(self.pos + Vec3(0, 0, 1.2), np_ + Vec3(0, 0, 1.0))
                if occl and kind not in ("door_slam", "exit_bar", "shove"):
                    continue                     # kneeling, hands over her face: only sharp sounds carry
                if P.can_hear((self.pos.x, self.pos.y), (np_.x, np_.y), loud * (0.6 if kind in ("walk", "crouch") else 1.0), occl):
                    if kind in ("sprint", "door_slam", "exit_bar", "shove", "land") or loud >= 9:
                        self.awareness = 1.0
                    else:
                        self.awareness += 0.25
            if self.awareness >= 1.0:
                self.awaken()

        elif s == AWAKENING:
            t = self.state_t
            names = self.actor.get_anim_names()
            if "kneel_look" in names:
                # 0-1.6 s: hands come down, she looks up at the player and pleads; 1.6-3.6 s: rises;
                # 3.7 s "...Run." while the infection takes her (transform); chase at 5.0 s (unchanged timing)
                if t > 1.6 and self.anim == "kneel_look":
                    self.play_anim("kneel_rise", loop=False, rate=1.25, blend=0.25)
                if t > 1.2:
                    self._turn_to(self._heading_to(pl.controller.pos), dt, 70.0)
                if t > 3.7 and self.anim == "kneel_rise" and "transform" in names:
                    self.play_anim("transform", loop=False, rate=2.0, blend=0.2)
            elif t > 2.25:
                face = self._turn_to(self._heading_to(pl.controller.pos), dt, 120.0)
                if self.anim != "turn" and not face:
                    self.play_anim("turn", loop=True, blend=0.3)
                elif face and self.anim == "turn":
                    self.play_anim("idle", loop=True, blend=0.3)
            if t > 5.0:
                self.play_anim("run", loop=True, blend=0.3)
                self.set_state(CHASE)

        elif s in (WANDER, RETURN, INVESTIGATE, SEARCH):
            if sees:
                self.game.audio.play("sfx_infected_attack_2", 0.9, node=self.cry_node)
                self.set_state(CHASE)
            else:
                for (np_, loud, kind) in noises:
                    occl = not self._los(self.pos + Vec3(0, 0, 1.2), np_ + Vec3(0, 0, 1.0))
                    if P.can_hear((self.pos.x, self.pos.y), (np_.x, np_.y), loud, occl):
                        self.goal = Point3(np_)
                        self.path = []
                        self.set_state(INVESTIGATE)
                        self._repath(np_)
                        break
                if self.state == INVESTIGATE:
                    if not self.path:
                        self._repath(self.goal)
                    if self._move(dt, SPEED[INVESTIGATE]) or self.state_t > 14:
                        self.set_state(SEARCH)
                elif self.state == SEARCH:
                    if self.state_t < 0.2 and self.last_seen is not None and (self.last_seen - self.pos).length() > 1.0:
                        self._repath(self.last_seen)
                    if self.path:
                        self._move(dt, SPEED[SEARCH])
                    if self.state_t > 3.0 and self.rng.random() < dt * 0.15:
                        self.say(self.rng.choice(["ok_where", "ok_please2"]))
                    if self.state_t > 9.0:
                        self.set_state(RETURN)
                elif self.state == RETURN:
                    if not self.path:
                        self._repath(self.home)
                    if self._move(dt, SPEED[RETURN]) and (self.pos - self.home).length() < 0.8:
                        if self._turn_to(self.home_h, dt):
                            self.set_state(DORMANT)
                            self.awareness = 0.0
                elif self.state == WANDER:
                    if not self.path:
                        tgt = self.game.nav.random_walkable(self.rng, (self.home.x, self.home.y), 5.0)
                        if tgt:
                            self._repath(Point3(tgt[0], tgt[1], 0))
                    self._move(dt, SPEED[WANDER])

        elif s == CHASE:
            target = pl.controller.pos if sees else self.last_seen
            if target is None:
                self.set_state(SEARCH)
            else:
                self._repath(target, 0.3, dt)
                if dist < ATTACK_RANGE + 0.3 and sees and self.cooldown <= 0:
                    self.set_state(ATTACK)
                    self.play_anim("attack", loop=False, blend=0.12)
                    self.attack_done = False
                    self.game.audio.play_random(["sfx_infected_attack_1", "sfx_infected_attack_2"], volume=1.0,
                                                node=self.cry_node, min_dist=2.0)
                else:
                    arrived = self._move(dt, SPEED[CHASE])
                    if arrived and not sees:
                        self.set_state(SEARCH)
                    elif self.last_seen_t > 3.5:
                        self.set_state(SEARCH)
                    elif dist > 3.0 and self.lucid_cd <= 0 and self.rng.random() < 0.35:
                        self.lucid_cd = 16.0
                        self.set_state(LUCID)
                        self.play_anim("clutch_head", loop=False, blend=0.2)
                        self.say("ok_sorry")
                    elif self.lucid_cd <= 0:
                        self.lucid_cd = 5.0

        elif s == ATTACK:
            self._turn_to(self._heading_to(pl.controller.pos), dt, 220.0)
            if not self.attack_done and self.state_t >= 0.52:
                self.attack_done = True
                to = pl.controller.pos - self.pos
                fwd = Vec3(-math.sin(math.radians(self.h)), math.cos(math.radians(self.h)), 0)
                if to.length() < HIT_RANGE and fwd.dot(Vec3(to.x, to.y, 0).normalized()) > 0.35:
                    pl.take_hit(DAMAGE, self.pos)
            if self.state_t > 0.38 and self.state_t < 0.62:
                fwd = Vec3(-math.sin(math.radians(self.h)), math.cos(math.radians(self.h)), 0)
                self._slide(fwd * dt * 1.4)        # lunge
            if self.state_t >= 1.25:
                self.cooldown = 0.6
                self.set_state(CHASE)
                self.play_anim("run", loop=True, blend=0.2)

        elif s == STAGGER:
            if self.state_t < 0.35:
                self._slide(self.push * dt / 0.35)
            if self.state_t >= self.stun:
                self.set_state(CHASE)
                self.play_anim("run", loop=True, blend=0.25)

        elif s == LUCID:
            if self.state_t >= 2.2:
                self.set_state(CHASE if sees else SEARCH)

        self._animate_locomotion(dt)
        self._update_blend(dt)
        self.root.set_pos(self.pos)
        self.root.set_h(self.h)
        if self.face is not None:
            self._update_face()
            # far from the camera the face is not readable: update it at ~7.5 Hz
            cam_d = (self.game.base.camera.get_pos(self.game.base.render) - self.pos).length()
            self._face_acc = getattr(self, "_face_acc", 0.0) + dt
            self._face_n = getattr(self, "_face_n", 0) + 1
            if cam_d < 9.0 or self._face_n % 4 == 0 or self.mouth.speaking:
                self.mouth.update(self._face_acc)
                self._face_acc = 0.0
            if self.head is not None:
                self.head.update(dt)
            far = cam_d > 6.0                       # hair LOD: ~30 % of the cards beyond 6 m
            if far != getattr(self, "_hair_far", None):
                self._hair_far = far
                from ..characters.materials import set_hair_lod
                set_hair_lod(self.actor, far)
        else:
            self.mouth.update(dt)

    # ------------------------------------------------------------- face performance
    FACE_BY_STATE = {
        DORMANT: ({"crying": 0.95}, 0.8), WANDER: ({"exhaustion": 0.6, "sadness": 0.5}, 1.0),
        RETURN: ({"sadness": 0.7, "exhaustion": 0.5}, 1.2), INVESTIGATE: ({"tension": 0.8, "anger": 0.3}, 0.6),
        SEARCH: ({"tension": 0.7, "anger": 0.45}, 0.6), CHASE: ({"snarl": 1.0}, 0.25),
        ATTACK: ({"snarl": 1.0, "anger": 0.3}, 0.12), STAGGER: ({"pain": 1.0}, 0.1),
        LUCID: ({"crying": 0.9, "pain": 0.3}, 0.3),
    }

    def _update_face(self):
        f = self.face
        s, t = self.state, self.state_t
        if s == AWAKENING:
            if t < 1.4:
                target = ({"fear": 0.9, "crying": 0.5}, 0.5)       # "Please... don't let me hurt anyone."
            elif t < 3.7:
                target = ({"fear": 1.0, "pain": 0.35}, 0.6)
            elif t < 4.3:
                target = ({"fear": 0.6, "pain": 0.8}, 0.2)         # "...Run." - it is taking her
            else:
                target = ({"snarl": 1.0}, 0.35)
        else:
            target = self.FACE_BY_STATE.get(s, ({"neutral": 1.0}, 0.5))
        if target[0] != getattr(self, "_face_target", None):
            self._face_target = target[0]
            f.mix_expressions(target[0], blend=target[1])
        looking = s in (AWAKENING, CHASE, ATTACK, LUCID) and not (s == AWAKENING and self.state_t < 0.6)
        eye = self.game.player.camera.eye_pos()
        f.look_at(eye if looking else None)
        if self.head is not None:
            # the head follows the eyes; while searching she scans toward where she last saw the player
            tgt = eye if looking else None
            if tgt is None and s in (SEARCH, INVESTIGATE) and self.last_seen is not None and self.sees is False:
                tgt = Point3(self.last_seen.x, self.last_seen.y, 1.45)
            self.head.set_target(tgt)

    def _animate_locomotion(self, dt):
        s = self.state
        if s in (CHASE, INVESTIGATE, SEARCH, RETURN, WANDER):
            spd = getattr(self, "current_speed", 0.0)
            if spd > 1.8:
                self.play_anim("run", loop=True, rate=max(0.6, spd / CLIP_SPEED["run"]), restart=False)
                period = 0.70 / max(0.6, spd / CLIP_SPEED["run"])
            elif spd > 0.1:
                self.play_anim("walk", loop=True, rate=max(0.5, spd / CLIP_SPEED["walk"]), restart=False)
                period = 1.25 / max(0.5, spd / CLIP_SPEED["walk"])
            else:
                if s == SEARCH and self.anim != "search":
                    self.play_anim("search", loop=True, blend=0.4)
                elif s != SEARCH and self.anim not in ("idle",):
                    self.play_anim("idle", loop=True, blend=0.4)
                return
            self.step_phase += dt / period * 2
            if self.step_phase >= 1.0:
                self.step_phase -= 1.0
                self.game.audio.play(f"sfx_step_bare_{self.rng.randint(1, 4)}", 0.9 if spd > 1.8 else 0.5,
                                     pos=(self.pos.x, self.pos.y, 0.05), rate=self.rng.uniform(0.85, 1.05), min_dist=1.2)

    # ------------------------------------------------------------- triggers
    def awaken(self):
        if self.awakened:
            return
        self.awakened = True
        self.set_state(AWAKENING)
        self.game.audio.layer_stop("okafor_cry", 0.4)
        if "kneel_look" in self.actor.get_anim_names():
            self.play_anim("kneel_look", loop=False, rate=1.6, blend=0.3)
        else:
            self.play_anim("kneel_rise", loop=False, blend=0.3)
        self.say("ok_please_slow", 0.2)
        self.game.audio.play("sfx_stinger", 0.55)
        self.say("ok_run", 3.7)
        self.game.events.emit("okafor_awakened")

    def shoved(self, from_pos) -> bool:
        if self.state in (DORMANT, AWAKENING, STAGGER):
            return False
        d = self.pos - from_pos
        d.z = 0
        if d.length() > 1.9:
            return False
        d.normalize()
        self.push = d * 0.9
        self.stun = 1.8
        self.set_state(STAGGER)
        self.play_anim("stagger", loop=False, blend=0.1)
        self.last_seen = Point3(self.game.player.controller.pos)
        return True


class MouthDriver:
    """Drives jaw + mouth morph sliders from viseme tracks (tools/lipsync)."""

    def __init__(self, actor):
        self.actor = actor
        self.track = None
        self.t = 0.0
        self.jaw = None
        self.sliders = {}
        try:
            self.jaw = actor.control_joint(None, "modelRoot", "jaw")
            self.jaw_rest = self.jaw.get_hpr()
        except Exception:      # model without a jaw bone
            self.jaw = None
        names = set()
        bundle = actor.get_part_bundle("modelRoot")
        stack = [bundle]
        while stack:
            n = stack.pop()
            for i in range(n.get_num_children()):
                c = n.get_child(i)
                names.add(c.get_name())
                stack.append(c)
        for s in ("mouth_open", "mouth_wide", "mouth_round", "lips_press"):
            if s in names:
                self.sliders[s] = actor.control_joint(None, "modelRoot", s)

    def speak(self, line, duration):
        p = DIALOGUE / "visemes" / f"{line}.json"
        if p.exists():
            self.track = json.loads(p.read_text())["frames"]
            self.fps = 30.0
        else:
            self.track = None
        self.t = 0.0

    def update(self, dt):
        if self.jaw is None:
            return
        vals = {"jaw": 0.0, "mouth_open": 0.0, "mouth_wide": 0.0, "mouth_round": 0.0, "lips_press": 0.0}
        if self.track:
            self.t += dt
            i = int(self.t * 30.0)
            if i < len(self.track):
                vals.update(self.track[i])
            else:
                self.track = None
        # negative pitch opens the jaw (bone roll convention, see tools/blender/rig_character.py)
        self.jaw.set_hpr(self.jaw_rest.x, self.jaw_rest.y - vals["jaw"] * 20.0, self.jaw_rest.z)
        for k, np_ in self.sliders.items():
            np_.set_x(vals.get(k, 0.0))
