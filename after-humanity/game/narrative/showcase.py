"""In-engine character showcase (Directive 02, Category 1.1).

    python3 -m game.main --showcase                       # plays in the running game (real time)
    python3 -m game.main --showcase --capture out.mp4     # same, rendered at a fixed 30 fps and encoded

Runs inside the game: the real level (Quarantine Chamber), the game's render pipeline (simplepbr +
post-process), the game's audio/dialogue tracks and the runtime FaceRig (expressions, visemes, blinks,
gaze).  Only the lighting is temporary showcase lighting (key/rim/fill rig that follows the subject).
Gameplay AI is paused; two showcase actors perform a fixed shot list (~58 s).
"""
from __future__ import annotations

import json
import math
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


class Showcase:
    LENGTH = 58.0

    def __init__(self, game, capture: str = ""):
        self.game = game
        self.base = game.base
        self.t = 0.0
        self.done = False
        self.capture = capture
        g = game
        # quiet the gameplay world
        for e in g.enemies:
            e.root.hide()
        g.audio.layer_stop("okafor_cry", 0.1)
        g.player.flashlight.on = False if hasattr(g.player.flashlight, "on") else None
        for l in g.lights.lights:
            self.base.render.clear_light(l.np)
        self.cam = g.player.camera
        self.cam.locked = True
        self.lens = self.base.cam.node().get_lens()
        self.fov0 = self.lens.get_fov()[0]
        self.lens.set_near(0.03)
        g.render.post.vignette = 0.42
        g.render.post.grain = 0.018
        g.render.set_fog(0.03)
        # actors
        self.ok = Actor(path_str(CHARACTERS / "infected_nurse" / "infected_nurse_game.glb"))
        self.dan = Actor(path_str(CHARACTERS / "daniel_kane" / "daniel_kane_game.glb"))
        fp = self.dan.find("**/fp_arms")
        if not fp.is_empty():
            fp.hide()
        from panda3d.core import OmniBoundingVolume
        for a, p, h in ((self.ok, OK_POS, OK_H), (self.dan, DAN_POS, DAN_H)):
            # GPU-skinned geometry keeps its bind-pose bounds; extreme poses (kneeling, close camera)
            # were culled -> never cull the showcase actors
            for gn in a.find_all_matches("**/+GeomNode"):
                gn.node().set_bounds(OmniBoundingVolume())
                gn.node().set_final(True)
            a.reparent_to(self.base.render)
            a.set_pos(p)
            a.set_h(h)
            a.enable_blend()
        self.ok_face = FaceRig(self.ok, "infected_nurse", seed=3)
        self.dan_face = FaceRig(self.dan, "daniel_kane", seed=9)
        self.joints = {}
        for nm, a in (("ok", self.ok), ("dan", self.dan)):
            for j in ("head", "hand_r", "hand_l", "pelvis", "eye.L", "eye.R"):
                self.joints[(nm, j)] = a.expose_joint(None, "modelRoot", j)
        self.cur_anim = {"ok": None, "dan": None}
        self._lights()
        self.caption = OnscreenText(text="", pos=(-1.72, -0.93), scale=0.042, fg=(0.85, 0.82, 0.76, 0.9),
                                    align=TextNode.A_left, mayChange=True)
        self.sub = OnscreenText(text="", pos=(0, -0.80), scale=0.055, fg=(1, 1, 1, 1), shadow=(0, 0, 0, 0.8),
                                mayChange=True)
        self.tag = OnscreenText(text="AFTER HUMANITY · in-engine (Panda3D game renderer) · Category 1.1 character test",
                                pos=(-1.72, 0.93), scale=0.034, fg=(0.7, 0.68, 0.62, 0.8), align=TextNode.A_left)
        self.events = []            # (t, fn) one-shot
        self.audio_log = []         # (t, path, volume) for the capture soundtrack
        self.face_ms = []
        self.frame_ms = []
        self._build()
        self.ev_i = 0
        import os
        self.debug = bool(os.environ.get("AH_SC_DEBUG"))
        start = float(os.environ.get("AH_SC_START", "0") or 0)
        self.end = float(os.environ.get("AH_SC_END", "0") or 0) or self.LENGTH
        if start > 0:                     # jump ahead (debug): run the setup events up to `start`
            self.t = start
            self._run_events(start)
        if capture:
            self._start_capture()

    # ------------------------------------------------------------------ lights (temporary showcase rig)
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
                s.set_shadow_caster(True, 1024, 1024)
            n = self.rig.attach_new_node(s)
            R.set_light(n)
            return n
        self.key = spot("sc_key", (4.2, 3.8, 3.4), 40, True)
        self.rim = spot("sc_rim", (2.2, 2.6, 3.4), 50, False)
        pl = PointLight("sc_fill")
        pl.set_color((0.55, 0.55, 0.6, 1))
        pl.set_attenuation((1, 0, 0.35))
        self.fill = self.base.camera.attach_new_node(pl)
        self.fill.set_pos(0.25, 0.0, 0.15)
        R.set_light(self.fill)
        amb = AmbientLight("sc_amb")
        amb.set_color((0.05, 0.052, 0.06, 1))
        self.amb = R.attach_new_node(amb)
        R.set_light(self.amb)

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

    def play(self, who, anim, loop=True, rate=1.0, start=0.0, blend=True):
        a = self.ok if who == "ok" else self.dan
        for nm in a.get_anim_names():
            a.set_control_effect(nm, 0.0)
        a.set_control_effect(anim, 1.0)
        if loop:
            a.loop(anim, fromFrame=int(start * 30))
        else:
            a.play(anim, fromFrame=int(start * 30))
        a.set_play_rate(rate, anim)
        self.cur_anim[who] = anim

    def say(self, who, line, label=True):
        face = self.ok_face if who == "ok" else self.dan_face
        meta = DIALOGUE / "visemes" / f"{line}.json"
        dur = json.loads(meta.read_text())["duration"] if meta.exists() else 2.0
        face.speak(line, dur)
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

    def show(self, who):
        self.ok.show() if who == "ok" else self.ok.hide()
        self.dan.show() if who == "dan" else self.dan.hide()

    # ------------------------------------------------------------------ shot list
    def _build(self):
        okf, dnf = self.ok_face, self.dan_face
        cap = self.caption.setText
        self.shots = []

        def shot(t0, t1, who, joint, offset, toff, fov, label, setup=None, move=None):
            self.shots.append(dict(t0=t0, t1=t1, who=who, joint=joint, offset=Vec3(*offset), toff=Vec3(*toff),
                                   fov=fov, move=move))
            def go():
                self.show(who)
                cap(label)
                if setup:
                    setup()
            self.at(t0, go)

        # ---------------- OKAFOR
        def s1():
            self.ok.set_pos(OK_POS)
            self.ok.set_h(OK_H)
            self.play("ok", "kneel_weep")
            okf.set_expression("crying", 1.0, blend=0.0)
            okf.look_at(None)
            self.sfx("sfx/sfx_sobbing_loop.ogg", 0.7, dur=5.6)
        shot(0.0, 5.0, "ok", "face", (0.30, 0.42, -0.22), (0, 0.0, -0.03), 30,
             "Okafor · kneeling, crying · trembling · blinks · eyelids", s1)

        def s2():
            self.play("ok", "kneel_look", loop=False)
            okf.mix_expressions({"fear": 0.9, "crying": 0.55}, blend=0.8)
            self.at(5.9, lambda: okf.look_at(self.base.camera.get_pos(self.base.render)))
            self.at(6.4, lambda: self.say("ok", "ok_please"))
        shot(5.0, 11.0, "ok", "face", (0.05, 0.60, -0.06), (0, 0.0, -0.035), 24,
             "Okafor · looks up at the player · lip sync (visemes A E I O U MBP FV L SZ TH WQ) · fear", s2)

        def s3():
            self.play("ok", "kneel_rise", loop=False)
            okf.mix_expressions({"fear": 1.0, "pain": 0.3}, blend=0.6)
        shot(11.0, 14.0, "ok", "pelvis", (1.15, 1.75, 0.35), (0, 0, 0.25), 38,
             "Okafor · slowly standing (IK legs, weight transfer)", s3)

        def s4():
            self.play("ok", "plead")
            okf.mix_expressions({"fear": 0.8, "crying": 0.6}, blend=0.5)
            self.at(14.4, lambda: self.say("ok", "ok_please2"))
        shot(14.0, 18.0, "ok", "hand_r", (0.10, 0.45, 0.10), (0, 0.04, 0.02), 32,
             "Okafor · pleading hands · five fingers, independent articulation", s4)

        def s5():
            self.play("ok", "transform", loop=False)
            okf.mix_expressions({"fear": 0.7, "pain": 0.7}, blend=0.2)
            self.at(18.2, lambda: self.say("ok", "ok_run"))
            self.at(18.6, lambda: self.sfx("sfx/sfx_stinger.ogg", 0.6))
            self.at(19.6, lambda: okf.set_expression("snarl", 1.0, blend=0.35))
            self.at(19.6, lambda: self.sfx("sfx/sfx_infected_attack_2.ogg", 0.7))
        shot(18.0, 22.0, "ok", "face", (0.18, 0.58, -0.16), (0, 0.0, -0.035), 27,
             "Okafor · \"...Run.\" · transformation: distress -> infected aggression", s5)

        def s6():
            self.ok.set_pos(Point3(26.4, 11.0, 0))
            self.ok.set_h(90.0)
            self.play("ok", "run")
            okf.set_expression("snarl", 1.0, blend=0.0)
            self.sfx("sfx/sfx_infected_chase_loop.ogg", 0.6, dur=3.6)

        def run_move(dt):
            p = self.ok.get_pos()
            if p.x > 17.6:
                self.ok.set_x(p.x - 3.6 * dt)
        shot(22.0, 25.6, "ok", "pelvis", (-2.6, 0.9, 0.1), (0, 0, 0.1), 46,
             "Okafor · run (alternating gait, foot planting, arm counter-swing)", s6, run_move)

        def s7():
            self.ok.set_pos(Point3(20.6, 11.6, 0))
            self.ok.set_h(-90.0)
            self.play("ok", "attack", loop=False)
            self.sfx("sfx/sfx_infected_attack_1.ogg", 0.8)
        shot(25.6, 28.6, "ok", "pelvis", (0.35, 2.3, 0.45), (0, 0, 0.35), 40,
             "Okafor · attack", s7)

        # ---------------- DANIEL
        def d1():
            self.play("dan", "breath_heavy")
            dnf.set_expression("confusion", 0.9, blend=0.0)
            dnf.look_at(None)
            self.at(29.4, lambda: self.say("dan", "d_who_are_you"))
            self.at(31.6, lambda: dnf.mix_expressions({"fear": 0.6, "exhaustion": 0.4}, blend=0.6))
            self.at(32.2, lambda: self.say("dan", "d_breathe"))
            self.at(34.0, lambda: dnf.look_at(self.base.camera.get_pos(self.base.render)))
        shot(28.6, 36.0, "dan", "face", (0.08, 0.58, -0.02), (0, 0.0, -0.035), 25,
             "Daniel · irregular breathing · lip sync · gaze, saccades, blinks", d1)

        def d2():
            self.play("dan", "idle")
            seq = [("neutral", 36.0), ("sadness", 37.1), ("anger", 38.2), ("shock", 39.3), ("crying", 40.4),
                   ("tension", 41.5)]
            for name, tt in seq:
                self.at(tt, lambda n=name: (dnf.set_expression(n, 1.0, blend=0.35), cap(
                    f"Daniel · expression blend -> {n}")))
            dnf.look_at(self.base.camera.get_pos(self.base.render))
        shot(36.0, 42.6, "dan", "face", (0.26, 0.50, -0.01), (0, 0.0, -0.035), 24,
             "Daniel · expression blend", d2)

        def d3():
            self.play("dan", "fp_examine_hands", loop=False, start=1.6)
            dnf.set_expression("shock", 0.6, blend=0.3)
        shot(42.6, 48.0, "dan", "hand_r", (0.05, 0.38, 0.16), (0, 0.04, 0.02), 34,
             "Daniel · hands: fingers flex one by one, then close (independent finger joints)", d3)

        def d4():
            self.dan.set_pos(Point3(17.4, 11.0, 0))
            self.dan.set_h(-90.0)
            self.play("dan", "walk")
            dnf.set_expression("exhaustion", 0.7, blend=0.0)

        def walk_move(dt):
            self.dan.set_x(self.dan.get_x() + 1.35 * dt)
        shot(48.0, 53.0, "dan", "pelvis", (2.7, 0.6, 0.15), (0, 0, 0.1), 44,
             "Daniel · walk (heel-toe, hip rotation, arm counter-swing)", d4, walk_move)

        def d5():
            self.dan.set_pos(Point3(22.3, 8.3, 0))
            self.dan.set_h(0.0)                    # +Y, between the strip curtains
            self.play("dan", "run")
            dnf.set_expression("fear", 0.9, blend=0.0)

        def drun_move(dt):
            if self.dan.get_y() < 14.9:
                self.dan.set_y(self.dan.get_y() + 3.9 * dt)
        shot(53.0, 54.8, "dan", "pelvis", (2.2, 0.9, 0.1), (0, 0, 0.1), 50,
             "Daniel · run", d5, drun_move)

        def d6():
            self.dan.set_pos(DAN_POS)
            self.dan.set_h(DAN_H)
            self.play("dan", "breath_heavy")
            dnf.set_expression("shock", 1.0, blend=0.0)
            dnf.look_at(self.base.camera.get_pos(self.base.render))
            self.sfx("sfx/sfx_stinger.ogg", 0.5)
            self.at(56.4, lambda: dnf.mix_expressions({"fear": 1.0, "crying": 0.3}, blend=0.5))
        shot(54.8, 58.0, "dan", "face", (0.06, 0.55, -0.03), (0, 0.0, -0.035), 24,
             "Daniel · shock -> fear (blend while breathing)", d6)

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
            if self.t >= self.LENGTH:
                self.finish()
            return
        if shot["move"]:
            shot["move"](dt)
        a = self.ok if shot["who"] == "ok" else self.dan
        if shot["joint"] == "face":
            # between the eyes and the mouth
            el = self.joints[(shot["who"], "eye.L")].get_pos(self.base.render)
            er = self.joints[(shot["who"], "eye.R")].get_pos(self.base.render)
            target = (el + er) * 0.5 + a.get_quat(self.base.render).xform(shot["toff"])
        else:
            j = self.joints[(shot["who"], shot["joint"])]
            target = j.get_pos(self.base.render) + shot["toff"]
        k = (self.t - shot["t0"]) / max(0.1, shot["t1"] - shot["t0"])
        drift = Vec3(0.03 * math.sin(self.t * 0.6), -0.05 * k, 0.01 * math.sin(self.t * 0.8))
        off = a.get_quat(self.base.render).xform(shot["offset"] + drift)
        cam_pos = target + off
        node = self.cam.head
        node.set_pos(self.base.render, cam_pos)
        node.look_at(self.base.render, target)
        self.lens.set_fov(shot["fov"])
        self._place_lights(target, cam_pos)
        if self.debug and int(self.t * 2) != int((self.t - dt) * 2):
            print(f"[showcase] t={self.t:5.1f} who={shot['who']} anim={self.cur_anim[shot['who']]} "
                  f"actor={a.get_pos(self.base.render)} hidden={a.is_hidden()} target={target} cam={cam_pos}", flush=True)
        f0 = time.perf_counter()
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
        stats = {"face_update_ms_mean_two_rigs": round(sum(fm) / len(fm), 3),
                 "face_update_ms_p95": round(fm[int(0.95 * (len(fm) - 1))], 3),
                 "showcase_cpu_ms_mean": round(sum(self.frame_ms) / max(1, len(self.frame_ms)), 3),
                 "frames": len(self.face_ms)}
        self.game.showcase_stats = stats
        print("[showcase] stats", json.dumps(stats), flush=True)
        if self.capture:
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
        self.tmp = Path(tempfile.mkdtemp())
        self.silent = self.tmp / "video.mp4"
        self.ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                    "-s", f"{w}x{h}", "-r", "30", "-i", "-", "-vf", "vflip", "-c:v", "libx264",
                                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(self.silent)],
                                   stdin=subprocess.PIPE)
        self.base.taskMgr.add(self._grab, "showcase_grab", sort=55)

    def _grab(self, task):
        if self.done:
            return task.done
        tex = self.base.win.get_screenshot()
        if tex is not None:
            img = tex.get_ram_image_as("RGB")
            if len(img) == self.size[0] * self.size[1] * 3:
                self.ff.stdin.write(bytes(img))
        return task.cont

    def _finish_capture(self):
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
