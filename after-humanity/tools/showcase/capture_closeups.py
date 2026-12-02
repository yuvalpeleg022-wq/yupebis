#!/usr/bin/env python3
"""In-engine character close-up capture (Panda3D, the game's own render pipeline).

Renders a fixed shot list (face close-ups with dialogue, hands, full-body
locomotion) frame by frame at a fixed time step and pipes the frames to ffmpeg,
then muxes the dialogue audio at the times the lines are spoken.  Used to record
BEFORE/AFTER evidence of character quality under identical cameras and lights.

    xvfb-run -a -s "-screen 0 1280x720x24" python3 tools/showcase/capture_closeups.py \
        --face old --out media/footage/before_characters.mp4 --stills media/screenshots/before

--face old : Category 1 runtime (jaw-only MouthDriver from game/ai/infected.py)
--face new : Category 1.1 FaceRig (game/characters/face.py): visemes, expressions, blinks, gaze
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from panda3d.core import load_prc_file_data  # noqa: E402

FPS = 30

# joint names in the Category 1 rig and in the Category 1.1 rig (same body names; MH face bones added)
TARGETS = {"head": "head", "hand_r": "hand_r", "hand_l": "hand_l", "pelvis": "pelvis"}

# character, clip, camera (offset from target in the character's frame: x right, y forward, z up),
# target joint, target offset, duration, dialogue line, expression (new face only)
SHOTS = [
    dict(name="okafor_face_front", char="okafor", clip="idle", target="head", toff=(0, 0.02, 0.07),
         cam=(0.04, 0.60, -0.10), dur=6.2, lines=[(0.3, "ok_please_slow"), (3.4, "ok_run")], expr="fear"),
    dict(name="okafor_face_34", char="okafor", clip="kneel_weep", target="head", toff=(0, 0.02, 0.06),
         cam=(0.30, 0.44, -0.22), dur=4.0, lines=[(0.4, "ok_sorry")], expr="crying"),
    dict(name="okafor_hands", char="okafor", clip="clutch_head", target="hand_r", toff=(0, 0, 0),
         cam=(0.25, 0.45, 0.10), dur=3.0, lines=[], expr="pain"),
    dict(name="okafor_walk", char="okafor", clip="walk", target="pelvis", toff=(0, 0, -0.05),
         cam=(2.6, 2.0, 0.15), dur=3.0, lines=[], expr="sadness", fov=58),
    dict(name="okafor_run", char="okafor", clip="run", target="pelvis", toff=(0, 0, -0.05),
         cam=(2.9, 1.6, 0.15), dur=2.2, lines=[], expr="anger", fov=58),
    dict(name="daniel_face_front", char="daniel", clip="idle", target="head", toff=(0, 0.02, 0.07),
         cam=(0.04, 0.62, -0.02), dur=4.2, lines=[(0.4, "d_who_are_you"), (2.2, "d_breathe")], expr="confusion"),
    dict(name="daniel_hands", char="daniel", clip="fp_examine_hands", target="hand_r", toff=(0, 0, 0),
         cam=(0.15, 0.42, 0.12), dur=4.0, lines=[], expr="shock", clip_start=2.0),
    dict(name="daniel_walk", char="daniel", clip="walk", target="pelvis", toff=(0, 0, -0.05),
         cam=(2.8, 2.2, 0.15), dur=3.0, lines=[], expr="exhaustion", fov=58),
]

CHARS = {"okafor": "infected_nurse", "daniel": "daniel_kane"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--face", choices=["old", "new"], default="new")
    ap.add_argument("--out", required=True)
    ap.add_argument("--stills", default="")
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--only", default="", help="comma-separated shot names")
    ap.add_argument("--models-dir", default="", help="load characters from here (e.g. the Category 1 models)")
    ap.add_argument("--variant", default="game", choices=["game", "full"],
                    help="which exported model to load (game = GPU-skinned runtime asset)")
    a = ap.parse_args(argv)
    w, h = (int(x) for x in a.res.split("x"))
    load_prc_file_data("", "\n".join([
        f"win-size {w} {h}", "window-title closeups", "sync-video 0", "framebuffer-srgb 0",
        "textures-power-2 none", "model-cache-dir", "notify-level-device fatal",
        "hardware-animated-vertices true", "texture-anisotropic-degree 1", "audio-library-name null",
    ]))
    from direct.actor.Actor import Actor
    from direct.showbase.ShowBase import ShowBase
    from panda3d.core import (AmbientLight, CardMaker, ClockObject, NodePath, PointLight, Spotlight, Vec3,
                              PerspectiveLens)

    from game.config import CHARACTERS, path_str
    from game.render.pipeline import RenderPipeline
    from game.settings import Settings

    base = ShowBase()
    base.disable_mouse()
    settings = Settings()
    settings.quality = "high"
    rp = RenderPipeline(base, settings)
    rp.post.grain = 0.02
    rp.post.vignette = 0.45
    rp.set_fog(0.0)
    base.render.clear_fog()
    base.cam.node().get_lens().set_fov(32)
    base.cam.node().get_lens().set_near_far(0.03, 60)

    # backdrop + floor
    cm = CardMaker("floor")
    cm.set_frame(-6, 6, -6, 6)
    floor = base.render.attach_new_node(cm.generate())
    floor.set_p(-90)
    floor.set_color(0.05, 0.05, 0.055, 1)
    wall = base.render.attach_new_node(cm.generate())
    wall.set_pos(0, -3.0, 0)
    from panda3d.core import Material
    for card, col in ((floor, (0.05, 0.05, 0.055, 1)), (wall, (0.03, 0.031, 0.035, 1))):
        m = Material()
        m.set_base_color(col)
        m.set_roughness(0.9)
        card.set_material(m, 1)

    # three-point showcase lighting (temporary, allowed for the demo)
    lights = []

    def spot(name, color, pos, look, fov=38, exp=None):
        s = Spotlight(name)
        s.set_color((*color, 1))
        lens = PerspectiveLens()
        lens.set_fov(fov)
        s.set_lens(lens)
        s.set_shadow_caster(True, 1024, 1024)
        lens.set_near_far(0.3, 8.0)
        n = base.render.attach_new_node(s)
        n.set_pos(*pos)
        n.look_at(*look)
        base.render.set_light(n)
        lights.append(n)
        return n

    def point(name, color, pos):
        p = PointLight(name)
        p.set_color((*color, 1))
        p.set_attenuation((1, 0, 0.6))
        n = base.render.attach_new_node(p)
        n.set_pos(*pos)
        base.render.set_light(n)
        lights.append(n)
        return n

    rig_root = base.render.attach_new_node("light_rig")
    for n in (spot("key", (5.2, 4.7, 4.2), (1.4, 1.8, 2.0), (0, 0, 1.3), 46),
              spot("rim", (2.6, 3.0, 3.8), (-1.2, -1.6, 2.2), (0, 0, 1.4), 50),
              point("fill", (0.30, 0.34, 0.42), (-1.6, 1.4, 1.5))):
        n.wrt_reparent_to(rig_root)
    amb = AmbientLight("amb")
    amb.set_color((0.035, 0.037, 0.045, 1))
    base.render.set_light(base.render.attach_new_node(amb))

    actors = {}
    drivers = {}
    for key, folder in CHARS.items():
        d = (Path(a.models_dir) / folder) if a.models_dir else CHARACTERS / folder
        model = d / f"{folder}_game.glb" if a.variant == "game" and (d / f"{folder}_game.glb").exists() \
            else d / f"{folder}.glb"
        act = Actor(path_str(model))
        from panda3d.core import OmniBoundingVolume
        for gn in act.find_all_matches("**/+GeomNode"):      # skinned bounds are bind-pose only
            gn.node().set_bounds(OmniBoundingVolume())
            gn.node().set_final(True)
        act.reparent_to(base.render)
        act.hide()
        fp = act.find("**/fp_arms")
        if not fp.is_empty():
            fp.hide()
        act.enable_blend()
        actors[key] = act
        if a.face == "old":
            from game.ai.infected import MouthDriver
            drivers[key] = MouthDriver(act)
        else:
            from game.characters.face import FaceRig
            drivers[key] = FaceRig(act, CHARS[key])

    clock = ClockObject.get_global_clock()
    clock.set_mode(ClockObject.M_non_real_time)
    clock.set_frame_rate(FPS)
    dt = 1.0 / FPS

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    silent = tmp / "video.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                           "-r", str(FPS), "-i", "-", "-vf", "vflip", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "21", "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    stills = Path(a.stills) if a.stills else None
    if stills:
        stills.mkdir(parents=True, exist_ok=True)
    audio_events = []
    t_global = 0.0
    shots = [s for s in SHOTS if not a.only or s["name"] in a.only.split(",")]
    lines_db = json.loads((ROOT / "content" / "dialogue" / "chapter1.json").read_text())
    for shot in shots:
        act = actors[shot["char"]]
        for k, other in actors.items():
            other.hide()
        act.show()
        act.set_pos(0, 0, 0)
        act.set_h(0)
        drv = drivers[shot["char"]]
        clip = shot["clip"]
        if clip not in act.get_anim_names():
            clip = "idle"
        act.stop()
        for an in act.get_anim_names():
            act.set_control_effect(an, 0.0)
        act.set_control_effect(clip, 1.0)
        act.loop(clip)
        if shot.get("clip_start"):
            act.pose(clip, int(shot["clip_start"] * FPS))
            act.loop(clip, restart=0, fromFrame=int(shot["clip_start"] * FPS))
        def joint(nm):
            names = {j.get_name() for j in act.get_joints()}
            return act.expose_joint(None, "modelRoot", nm) if nm in names else None
        eyes = None
        if shot["target"] == "head":
            el, er = joint("eye.L") or joint("eye_l"), joint("eye.R") or joint("eye_r")
            eyes = (el, er) if el is not None and er is not None else None
        tj = joint(TARGETS[shot["target"]]) or act
        if a.face == "new" and shot.get("expr"):
            drv.set_expression(shot["expr"], 1.0, blend=0.0)
        base.cam.node().get_lens().set_fov(shot.get("fov", 32))
        pending = list(shot["lines"])
        nframes = int(shot["dur"] * FPS)
        still_at = {nframes // 2}
        for f in range(nframes):
            t = f * dt
            while pending and pending[0][0] <= t:
                _, line = pending.pop(0)
                p = ROOT / "content" / "audio" / "voice" / f"{line}.ogg"
                dur = float(json.loads((ROOT / "content" / "dialogue" / "visemes" / f"{line}.json").read_text())
                            ["duration"]) if (ROOT / "content" / "dialogue" / "visemes" / f"{line}.json").exists() else 2.0
                drv.speak(line, dur)
                if p.exists():
                    audio_events.append((t_global + t, p))
            drv.update(dt)
            # camera follows the target joint, offset in the character's frame
            if eyes:
                tp = (eyes[0].get_pos(base.render) + eyes[1].get_pos(base.render)) * 0.5 + Vec3(0, 0, -0.035)
            else:
                tp = tj.get_pos(base.render) + Vec3(*shot["toff"])
            cx, cy, cz = shot["cam"]
            drift = 0.015 * math.sin(t * 0.7)
            base.cam.set_pos(tp + Vec3(cx + drift, cy, cz))
            base.cam.look_at(tp)
            rig_root.set_pos(act.get_pos())
            rp.update(dt)
            base.graphics_engine.render_frame()
            clock.tick()
            tex = base.win.get_screenshot()
            if tex is None:
                continue
            img = tex.get_ram_image_as("RGB")
            ff.stdin.write(bytes(img))
            if stills and f in still_at:
                base.win.save_screenshot(str(stills / f"{shot['name']}.png"))
        t_global += nframes * dt
        if a.face == "new":
            drv.reset()
    ff.stdin.close()
    ff.wait()
    # mux dialogue audio at the recorded times
    if audio_events:
        inputs, filt = [], []
        for i, (t0, p) in enumerate(audio_events):
            inputs += ["-i", str(p)]
            ms = int(t0 * 1000)
            filt.append(f"[{i + 1}:a]adelay={ms}|{ms},aformat=channel_layouts=stereo[a{i}]")
        mix = "".join(f"[a{i}]" for i in range(len(audio_events)))
        filt.append(f"{mix}amix=inputs={len(audio_events)}:normalize=0[aout]")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), *inputs, "-filter_complex", ";".join(filt),
                        "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        "-t", f"{t_global:.2f}", str(out)], check=True)
    else:
        silent.replace(out)
    print(json.dumps({"out": str(out), "seconds": round(t_global, 2), "shots": [s["name"] for s in shots],
                      "lines": [str(p.name) for _, p in audio_events]}))
    base.destroy()


if __name__ == "__main__":
    main()
