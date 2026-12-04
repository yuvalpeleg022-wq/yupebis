"""In-game portraits of the four Chapter 2 street infected variants (the running game, city daylight, post).

    xvfb-run -a -s "-screen 0 1280x720x24" python3 tools/showcase/street_faces.py \
        --out media/screenshots/c2_faces/after [--res 1280x720 --quality high]

Chapter 2 is started (no intro), the street crowd is frozen and hidden, and one actor per variant is placed on
the Institute Terrace in the overcast light, playing its idle clip.  The player camera is moved to each face
(about 0.8 m away) and to a group view.  Used for BEFORE / AFTER evidence of the per-variant faces.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

VARIANTS = ("s1", "s2", "s3", "s4")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--quality", default="high")
    ap.add_argument("--out", required=True)
    ap.add_argument("--prc", default="", help="extra Panda3D config lines, separated by ';'")
    ap.add_argument("--group-only", action="store_true")
    a = ap.parse_args()
    w, h = (int(v) for v in a.res.split("x"))
    from panda3d.core import Filename, Point3, load_prc_file_data
    load_prc_file_data("", f"win-size {w} {h}\naudio-library-name null\nnotify-level-device fatal\n"
                           "framebuffer-srgb 0\ntextures-power-2 none\nhardware-animated-vertices true\n"
                           "texture-minfilter linear-mipmap-linear\ntexture-anisotropic-degree 1\n" + a.prc.replace(";", "\n"))
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase()
    base.disable_mouse()
    from game.core.app import Game
    from game.core.input import VirtualInput
    from game.main import parse_args
    from game.settings import Settings
    s = Settings()
    s.quality = a.quality
    s.resolution = [w, h]
    g = Game(base, s, parse_args(["--chapter", "2", "--skip-intro", "--no-audio"]))
    g.v = VirtualInput()
    g.input.virtual = g.v
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    # freeze the street: no other agent moves, perceives or attacks while the portraits are taken
    g.crowd.update = lambda dt, perceive=True: None
    for ag in g.crowd.agents:
        ag.root.hide()
    for f in getattr(g.crowd, "far", []) or []:
        f.hide()

    def step(n=1):
        for _ in range(n):
            base.taskMgr.step()

    step(30)
    # a row of the four variants along the terrace, facing north-east (soft key from the open sky)
    x0, y0 = -8.0, 116.0
    z0 = g.level.ground_z(x0, y0)
    actors = {}
    mine = []
    for i, v in enumerate(VARIANTS):           # the game's own agents (same actor setup, blending, LODs)
        ag = next(x for x in g.crowd.agents if x.variant == v and x.group in ("vista", "street"))
        ag.root.show()
        ag.home = Point3(x0 + i * 1.6, y0, z0)
        ag.home_h = 200.0
        ag.mode = "idle"
        ag.reset()
        mine.append(ag)
        actors[v] = ag.actor
    # only these four are updated, and they never perceive the player (they stand idle)
    g.crowd.update = lambda dt, perceive=True: [ag.update(dt, False) for ag in mine]
    step(40)

    def head_point(act):
        j = act.expose_joint(None, "modelRoot", "head", "hi")
        step(1)
        if j is None or j.is_empty():
            return act.get_pos(base.render) + Point3(0, 0, 1.62)
        return j.get_pos(base.render)

    def look_from(eye_xy, target, crouch=False):
        g.player.controller.teleport(Point3(eye_xy[0], eye_xy[1], g.level.ground_z(*eye_xy)))
        step(2)
        cam = base.camera.get_pos(base.render)
        d = target - cam
        yaw = math.degrees(math.atan2(-d.x, d.y))
        pitch = math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
        g.player.camera.set_view(yaw, pitch)
        step(4)
        g.player.camera.set_view(yaw, pitch)
        step(1)

    def save(name, cam=None):
        if cam is not None:                       # exact framing for the close-ups (set after the last game step)
            base.camera.set_pos(base.render, cam[0])
            base.camera.look_at(base.render, cam[1])
        base.graphics_engine.render_frame()
        f = out / f"{name}.png"
        base.win.save_screenshot(Filename.from_os_specific(str(f)))
        print("[shot]", f, flush=True)

    # group view
    mid = Point3(x0 + 2.4, y0, z0 + 1.2)
    look_from((x0 + 2.4 + 1.4, y0 - 5.2), mid)
    save("street_variants_group")
    if a.group_only:
        base.destroy()
        return
    # face close-ups: the camera 0.8 m in front of each face (the actors face heading 200)
    # the idle clip bows the head, so the camera sits a little below the face and looks up into it
    for v, act in actors.items():
        hp = head_point(act)
        hd = math.radians(200.0)
        fwd = Point3(-math.sin(hd), math.cos(hd), 0)
        eye = (hp.x + fwd.x * 0.9, hp.y + fwd.y * 0.9)
        look_from(eye, hp)
        cam = hp + fwd * 0.62 + Point3(0, 0, -0.16)
        target = hp + fwd * 0.10 + Point3(0, 0, 0.03)
        save(f"street_{v}_face", (cam, target))
    base.destroy()


if __name__ == "__main__":
    main()
