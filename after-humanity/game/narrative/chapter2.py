"""Chapter 2 — CITY OF THE DEAD: surface exit cinematic and the street director (C2-1 slice).

SurfaceExitCinematic  continues straight from the Chapter 1 ending: Daniel climbs the last flight of
                      Service Stair B-4, pushes the emergency exit open and walks to the terrace edge.
                      Silence and wind; "What happened here?"; a distant broadcast; infected moving between
                      the abandoned vehicles; the title card; hand-off to gameplay from the exact camera pose.
Chapter2Director      objectives, the radio pickup (Sarah's fragmented transmission -> "Reach the subway
                      entrance."), street triggers, the checkpoint PA loop, ambient horror events with
                      cooldowns, interaction rules and checkpoint state.  Daniel's guilt is not touched.
"""
from __future__ import annotations

import math
import random

from panda3d.core import Point3, Vec3

from .cinematic import lerp, smooth

OBJ = {
    "look": "Look for survivors.",
    "subway": "Reach the subway entrance.",
}


def _ang(a, b, t):
    d = (b - a + 180.0) % 360.0 - 180.0
    return a + d * t


class SurfaceExitCinematic:
    LENGTH = 46.0

    def __init__(self, game, from_chapter1=False):
        self.game = game
        self.done = False
        self.t = 0.0
        self.from_ch1 = from_chapter1
        lv = game.level
        m = lv.data["cinematic"]
        self.m = {k: (Point3(*v["pos"]), v["hpr"]) for k, v in m.items() if isinstance(v, dict)}
        self.vista = [Point3(*p) for p in m["vista_targets"]]
        cam = game.player.camera
        self.cam = cam
        cam.locked = True
        game.player.enabled = False
        self.door = lv.kiosk_door
        self.door_h0 = self.door.get_h() if self.door is not None else 0.0
        self.door_open = 0.0
        self.fired = set()
        post = game.render.post
        post.fade = 1.0
        post.fade_color = Vec3(0.75, 0.77, 0.8) if from_chapter1 else Vec3(0, 0, 0)
        post.exposure = 1.25
        self.base_fov = game.settings.fov
        # the last flight: from the lower landing up to the door
        bottom, top = self.m["stair_bottom"], self.m["stair_top"]
        at_door = self.m["at_door"][0]
        dk = lv.data["kiosk"]["door"]
        door_mid = Point3(dk["hinge"][0] + dk["width"] / 2, dk["hinge"][1], dk["hinge"][2] + 1.3)
        yaw_b, pitch_b = self._look_at_angles(bottom[0], door_mid)
        yaw_door, _ = self._look_at_angles(top[0], door_mid)
        self.path = [                                  # the climb keeps the exit door in frame
            (0.0, bottom[0], yaw_b, min(14.0, pitch_b)),
            (4.6, top[0], yaw_door, 2.0),
            (6.0, top[0], yaw_door, -8.0),
            (7.6, at_door, 180.0, -22.0),              # eyes on the panic bar
            (8.5, at_door, 180.0, -18.0),
            (10.2, at_door, 180.0, -1.0),              # lift as the light floods in
            (13.0, self.m["outside"][0], 182.0, 1.0),
            (21.5, self.m["edge"][0], 182.0, -4.0),
        ]
        self._set_pose(bottom[0], yaw_b, min(14.0, pitch_b))
        self.atm = getattr(game, "atmosphere", None)
        if self.atm is not None:
            self.atm.set_daylight(0.06)          # inside the stairwell: only the failing fitting
        a = game.audio
        a.layer("amb_wind", "amb_city_wind_loop", 0.12, fade=1.0)      # muffled through the door
        game.events.emit("cinematic", which="surface_exit")

    # ------------------------------------------------------------------ helpers
    def _set_pose(self, eye, yaw, pitch, roll=0.0):
        cam = self.cam
        cam.root.set_pos(eye.x, eye.y, eye.z - 1.64)
        cam.yaw, cam.pitch = yaw, pitch
        cam.root.set_h(yaw)
        cam.head.set_pos(0, 0, 1.64)
        cam.head.set_hpr(0, pitch, roll)

    def _once(self, key, t):
        if key in self.fired or self.t < t:
            return False
        self.fired.add(key)
        return True

    def _look_at_angles(self, eye, target):
        d = target - eye
        yaw = math.degrees(math.atan2(-d.x, d.y))
        pitch = math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
        return yaw, pitch

    # ------------------------------------------------------------------ timeline
    def update(self, dt):
        if self.done:
            return
        self.t += dt
        t = self.t
        g = self.game
        post = g.render.post
        a = g.audio
        # fade in on the stairwell (white from the Chapter 1 hand-off, else black)
        if t < 2.2:
            post.fade = 1.0 - smooth(t / 2.2)
        elif self._once("faded", 2.2):
            post.fade = 0.0
            post.fade_color = Vec3(0, 0, 0)
        # ---- camera path (walk keys), then the reveal pans from the edge
        if t < self.path[-1][0]:
            for i in range(len(self.path) - 1):
                t0, p0, y0, q0 = self.path[i]
                t1, p1, y1, q1 = self.path[i + 1]
                if t0 <= t < t1:
                    k = smooth((t - t0) / (t1 - t0))
                    eye = Point3(lerp(p0.x, p1.x, k), lerp(p0.y, p1.y, k), lerp(p0.z, p1.z, k))
                    walking = (p1 - p0).length() > 0.3
                    bob = math.sin(t * 7.8) * 0.025 if walking else 0.0
                    sway = math.sin(t * 3.9) * 0.6 if walking else 0.0
                    eye.z += bob
                    self._set_pose(eye, _ang(y0, y1, k), lerp(q0, q1, k), sway)
                    if walking and math.sin(t * 7.8) > 0.97 and (t - getattr(self, "_last_step", -1)) > 0.3:
                        self._last_step = t
                        name = "sfx_step_bare" if t < 10.2 else "sfx_step_asphalt"
                        a.play(f"{name}_{random.randint(1, 4)}", 0.35, rate=random.uniform(0.9, 1.05))
                    break
        else:
            self._reveal(t)
        # ---- the door: push bar, swing outward, daylight
        if self._once("bar", 8.0):
            a.play("sfx_exit_door_open", 1.0)
            self.cam.add_trauma(0.12)
        if self.atm is not None and 8.6 <= t < 13.0:
            self.atm.set_daylight(0.06 + 0.94 * smooth((t - 8.6) / 3.5))        # daylight floods in
        elif self.atm is not None and self._once("daylight", 13.0):
            self.atm.set_daylight(1.0)
        if 8.6 <= t < 11.5:
            self.door_open = smooth((t - 8.6) / 2.9)
            if self.door is not None:
                self.door.set_h(self.door_h0 - 104.0 * self.door_open)
            post.exposure = 1.25 + 2.2 * math.sin(min(1.0, (t - 8.6) / 1.6) * math.pi / 2) * (1.0 - smooth((t - 9.6) / 4.0))
        elif 11.5 <= t < 14.0:
            post.exposure = 1.25 + 2.2 * (1.0 - smooth((t - 9.6) / 4.0))
        elif self._once("exposure", 14.0):
            post.exposure = 1.25
        if self._once("wind", 8.8):
            a.layer("amb_wind", "amb_city_wind_loop", 0.85, fade=2.5)         # silence and wind
        if self._once("distant", 16.0):
            a.layer("amb_city", "amb_city_distant_loop", 0.35, fade=6.0)
        # ---- words
        if self._once("whisper", 22.6):
            g.dialogue.say("c2_d_what_happened")
        if self._once("broadcast", 26.0):
            g.dialogue.say("c2_bc_no_evacuation", volume=0.55)
            a.duck_ambience(0.7, 2.0)
        if self._once("crowd", 30.0):
            g.director.start_pen_voice()
        # ---- title card and hand-off
        if self._once("title", 40.2):
            a.duck_ambience(1.0, 3.0)
            g.hud.big("CHAPTER TWO", "CITY OF THE DEAD", seconds=6.5)
            g.events.emit("chapter_title", chapter=2)
        if self._once("door_close", 41.5):
            if self.door is not None:
                self.door.set_h(self.door_h0)
            k = g.level.data["kiosk"]["door"]["hinge"]
            a.play("sfx_door_close", 0.8, pos=(k[0], k[1], k[2] + 1.0), min_dist=3.0, rate=0.85)
        if t >= self.LENGTH:
            self.finish()

    def _reveal(self, t):
        """From the edge: hold on the city, then slow pans across the street, the jam, the checkpoint."""
        eye = Point3(self.m["edge"][0])
        T = self.path[-1][0]
        # (start time, look target or (yaw, pitch), fov)
        keys = [
            (T, (182.0, -4.0), 0.0),
            (T + 3.0, (184.0, -2.0), 0.0),                     # hold on the city: silence and wind
            (T + 6.0, (171.0, -17.0), -4.0),                   # down to the foot of the steps
            (T + 9.5, self.vista[0], -12.0),                   # the first of them, wandering by the steps
            (T + 13.5, self.vista[1], -27.0),                  # push in: figures moving between the cars
            (T + 17.5, Point3(self.vista[1].x - 2.5, self.vista[1].y - 14.0, self.vista[1].z), -29.0),
            (T + 20.5, self.vista[2], -16.0),                  # the quarantine gate
            (T + 23.0, self.vista[3], 0.0),                    # and the smoke over the skyline
            (T + 24.5, (182.0, 0.0), 0.0),
        ]

        def ang(spec):
            return spec if isinstance(spec, tuple) else self._look_at_angles(eye, spec)
        for i in range(len(keys) - 1):
            t0, s0, f0 = keys[i]
            t1, s1, f1 = keys[i + 1]
            if t0 <= t < t1 or (i == len(keys) - 2 and t >= t1):
                k = smooth((t - t0) / (t1 - t0))
                y0, p0 = ang(s0)
                y1, p1 = ang(s1)
                breath = math.sin(t * 1.3) * 0.25
                self._set_pose(eye, _ang(y0, y1, k), lerp(p0, p1, k) + breath)
                fb = lerp(f0, f1, k)
                if abs(fb - self.cam.fov_bonus) > 0.05:
                    self.cam.fov_bonus = fb
                    self.cam.apply_fov()
                break

    def finish(self):
        if self.done:
            return
        self.done = True
        g = self.game
        g.render.post.fade = 0.0
        g.render.post.exposure = 1.25
        if self.atm is not None:
            self.atm.set_daylight(1.0)
        if self.door is not None:
            self.door.set_h(self.door_h0)
        self.cam.fov_bonus = 0.0
        self.cam.apply_fov()
        g.audio.layer("amb_wind", "amb_city_wind_loop", 0.85, fade=1.0)
        g.audio.layer("amb_city", "amb_city_distant_loop", 0.35, fade=1.0)
        g.director.start_pen_voice()
        g.on_c2_opening_finished(self.cam.yaw, self.cam.pitch)


class Chapter2Director:
    def __init__(self, game):
        self.game = game
        self.flags: dict = {}
        self.objective = OBJ["look"]
        d = game.level.data
        self.triggers = {t["id"]: dict(t, fired=False, inside=False) for t in d.get("triggers", [])}
        self.rng = random.Random(23)
        self.ambient_t = 45.0
        self.radio_t = 4.0
        self.pa_t = 20.0
        self.pa = d.get("pa_speaker")
        r = d["radio"]
        lv = game.level
        z = r["pos"][2]
        if z is None:
            crate = lv.named_props.get(r.get("prop_on", ""), [])
            near = min(crate, key=lambda n: (n.get_pos() - Point3(r["pos"][0], r["pos"][1], 0)).length(), default=None)
            if near is not None:
                lo, hi = near.get_tight_bounds(game.base.render)
                z = hi.z + 0.005
            else:
                z = lv.ground_z(r["pos"][0], r["pos"][1]) + 0.6
        self.radio_pos = Point3(r["pos"][0], r["pos"][1], z)
        self.radio_node = None
        if lv.radio_template is not None:
            self.radio_node = lv.root.attach_new_node("radio")
            lv.radio_template.copy_to(self.radio_node)
            self.radio_node.set_pos(self.radio_pos)
            self.radio_node.set_h(r.get("h", 0.0))
        self.radio_src = lv.root.attach_new_node("radio_src")
        self.radio_src.set_pos(self.radio_pos)
        gate = dict(id="c2_gate3", kind="gate", pos=[0.0, -44.3, 1.1], prompt="Chained gate", radius=2.6)
        radio = dict(id="c2_radio", kind="radio", pos=[self.radio_pos.x, self.radio_pos.y, self.radio_pos.z],
                     prompt="Pick up the radio", radius=2.2)
        d["interactables"] = [radio, gate]

    # ------------------------------------------------------------------ helpers
    def set_objective(self, key):
        self.objective = OBJ[key]
        self.flags["objective_key"] = key
        self.game.hud.set_objective(self.objective)
        self.game.events.emit("objective", key=key, text=self.objective)

    def later(self, seconds, fn, name="director"):
        def _run(task):
            fn()
            return None
        self.game.base.taskMgr.do_method_later(seconds, _run, name)

    def bark(self, line, delay=0.0):
        if delay:
            self.later(delay, lambda: self.game.dialogue.say(line))
        else:
            self.game.dialogue.say(line)

    def start_pen_voice(self):
        if self.game.crowd is not None:
            self.game.crowd._voice_t = 0.0

    # ------------------------------------------------------------------ prompts / interaction
    def prompt_for(self, it):
        if it["kind"] == "radio" and self.flags.get("radio_taken"):
            return None
        return it["prompt"]

    def door_prompt(self, door):
        return None, 0.0

    def on_hold_start(self, target):
        pass

    def on_hold_cancel(self, target):
        pass

    def on_interact(self, target):
        g = self.game
        it = target.data
        if it.get("kind") == "radio":
            self.take_radio()
        elif it.get("kind") == "gate":
            g.audio.play("sfx_door_locked", 0.9, pos=it["pos"], rate=0.6)
            g.player.emit_noise("door", pos=Point3(*it["pos"]))
            if not self.flags.get("said_sealed"):
                self.flags["said_sealed"] = True
                self.bark("c2_d_sealed", 0.5)
            else:
                g.hud.show_hint("Chained and padlocked. The chain won't give.", 3)

    def take_radio(self):
        g = self.game
        if self.flags.get("radio_taken"):
            return
        self.flags["radio_taken"] = True
        g.interaction.items["c2_radio"]["used"] = True
        if self.radio_node is not None:
            self.radio_node.hide()
        g.inventory.add("radio")
        g.audio.play("sfx_pickup", 0.8)
        g.hud.notify("Picked up: Handheld radio")
        g.events.emit("radio_taken")
        self.transmission(handheld=True)

    def transmission(self, handheld=True):
        """Sarah's fragmented broadcast (she is not named; she does not know who is listening)."""
        g = self.game
        if self.flags.get("sarah_heard"):
            return
        self.flags["sarah_heard"] = True
        src = None if handheld else self.radio_src
        g.audio.play("sfx_radio_static_1", 0.7, node=src, min_dist=2.0) if src is not None else g.audio.play("sfx_radio_static_1", 0.7)
        g.audio.duck_ambience(0.55, 1.0)
        self.later(1.4, lambda: g.dialogue.say("c2_sarah_radio_01", source=src, speaker="radio",
                                               volume=0.95 if handheld else 1.0))
        dur = g.audio.length("c2_sarah_radio_01") or 14.0
        self.later(1.4 + dur, lambda: (g.audio.play("sfx_radio_static_2", 0.55, node=src, min_dist=2.0) if src is not None
                                       else g.audio.play("sfx_radio_static_2", 0.55), g.audio.duck_ambience(1.0, 2.0)))
        self.later(3.2 + dur, lambda: self.bark("c2_d_northgate_station"))
        self.later(6.0 + dur, lambda: self.set_objective("subway"))
        g.events.emit("transmission")

    # ------------------------------------------------------------------ triggers
    def _fire(self, tid):
        g = self.game
        g.events.emit("trigger", event=tid)
        if tid == "crowd_seen":
            self.bark("c2_d_so_many", 0.6)
            g.audio.play("sfx_stinger", 0.35)
        elif tid == "checkpoint_seen":
            if not self.flags.get("said_sealed"):
                self.flags["said_sealed"] = True
                self.bark("c2_d_sealed", 0.8)
            g.save_checkpoint("c2_checkpoint", silent=True)
        elif tid == "marlow":
            # the barrier line on Marlow Street east rattles: the ones behind it heard something
            g.audio.play("sfx_door_impact", 0.7, pos=(14.5, 40.0, 1.2), min_dist=4.0, rate=0.8)
            if g.crowd is not None:
                for a_ in g.crowd.agents:
                    if a_.group == "beyond":
                        a_.alerted_t = 10.0
                        a_.set_state("fence")

    # ------------------------------------------------------------------ per frame
    def update(self, dt):
        g = self.game
        p = g.player.controller.pos
        for t in self.triggers.values():
            x0, y0, x1, y1 = t["rect"]
            inside = x0 <= p.x <= x1 and y0 <= p.y <= y1
            if inside and not t["inside"] and not (t.get("once", True) and t["fired"]):
                t["fired"] = True
                self._fire(t["id"])
            t["inside"] = inside
        # the radio crackles on its crate until it is taken; walking past it delivers the message anyway
        if not self.flags.get("radio_taken"):
            self.radio_t -= dt
            d = (p - self.radio_pos).length()
            if self.radio_t <= 0.0:
                self.radio_t = self.rng.uniform(5.0, 8.0)
                g.audio.play(f"sfx_radio_static_{self.rng.randint(1, 2)}", 0.55, node=self.radio_src, min_dist=1.5)
                if d < 9.0 and not self.flags.get("radio_hint"):
                    self.flags["radio_hint"] = True
                    g.hud.show_hint("A radio, crackling on a crate.", 3)
            if p.y < 100.0 and not self.flags.get("sarah_heard"):
                self.transmission(handheld=False)
        # the checkpoint PA repeats the evacuation notice
        if self.pa:
            self.pa_t -= dt
            if self.pa_t <= 0.0:
                lo, hi = self.pa.get("interval", [55.0, 80.0])
                self.pa_t = self.rng.uniform(lo, hi)
                pp = self.pa["pos"]
                d = math.hypot(p.x - pp[0], p.y - pp[1])
                if d < 120.0 and g.dialogue.busy_t <= 0.0:
                    g.audio.play("c2_bc_no_evacuation", 0.85, pos=tuple(pp), min_dist=14.0)
                    g.events.emit("pa_broadcast")
        # ambient horror events (cooldown 40-75 s, never during a chase)
        self.ambient_t -= dt
        hunting = g.crowd is not None and g.crowd.hostile_count() > 0
        if hunting:
            g.audio.layer("amb_tension", "amb_tension_loop", 0.45, fade=1.5)
        elif self.flags.get("tension_on"):
            g.audio.layer_stop("amb_tension", 5.0)
        self.flags["tension_on"] = hunting
        if self.ambient_t <= 0.0 and not hunting and g.player.enabled:
            self.ambient_t = self.rng.uniform(40.0, 75.0)
            self._ambient_event(p)

    def _ambient_event(self, p):
        g = self.game
        kind = self.rng.choice(["collapse", "wail", "radio"] if self.flags.get("radio_taken") else ["collapse", "wail"])
        ang = self.rng.uniform(0, 2 * math.pi)
        r = self.rng.uniform(35.0, 70.0)
        pos = (p.x + math.cos(ang) * r, p.y + math.sin(ang) * r, self.rng.uniform(2.0, 12.0))
        if kind == "collapse":
            g.audio.play("sfx_distant_impacts", self.rng.uniform(0.5, 0.8), pos=pos, min_dist=25.0, rate=self.rng.uniform(0.6, 0.8))
        elif kind == "wail":
            g.audio.play(f"sfx_mourner_male_attack_{self.rng.randint(1, 2)}", 0.6, pos=pos, min_dist=18.0,
                         rate=self.rng.uniform(0.6, 0.75))
        else:
            g.audio.play(f"sfx_radio_static_{self.rng.randint(1, 2)}", 0.35)
        g.events.emit("ambient_sound", sound=kind)

    # ------------------------------------------------------------------ checkpoints
    def get_state(self) -> dict:
        return dict(chapter=2, flags=dict(self.flags), objective=self.objective,
                    triggers=[k for k, v in self.triggers.items() if v["fired"]])

    def set_state(self, st: dict):
        g = self.game
        self.flags = dict(st.get("flags", {}))
        self.objective = st.get("objective", self.objective)
        for k in st.get("triggers", []):
            if k in self.triggers:
                self.triggers[k]["fired"] = True
        if self.flags.get("radio_taken"):
            g.interaction.items["c2_radio"]["used"] = True
            if self.radio_node is not None:
                self.radio_node.hide()
        g.hud.set_objective(self.objective)
