#!/usr/bin/env python3
"""Character cost benchmark (Category 1.1): same camera view of Okafor, power on, flashlight on.

Conditions
  new_face   rebuilt character, body clip playing, FaceRig updating every frame
  new_static rebuilt character, body clip playing, face not updated
  hidden     Okafor hidden (the room alone)
  old        Category 1 character (AH_CHARACTERS_DIR=<dir with the old .glb>), jaw-only mouth driver

Category 1.2: in new_face the HeadTracker (look-at joints) is also updated every frame when the character has
one, tracking the camera.  For the Category 1.1 assets as BEFORE: AH_LOOK=d02 AH_CHARACTERS_DIR=backups/d02_characters

    xvfb-run -a -s "-screen 0 1920x1080x24" python3 tools/bench/character_bench.py --quality low --res 1280x720
    AH_CHARACTERS_DIR=/path/to/old_models ... --condition old
Prints one JSON line: frame-time statistics (ms) per condition.
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--quality", default="low")
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--frames", type=int, default=150)
    ap.add_argument("--conditions", default="new_face,new_static,hidden")
    ap.add_argument("--anim", default="walk")
    a = ap.parse_args()
    from game.main import parse_args
    from game.settings import Settings
    from panda3d.core import load_prc_file_data
    w, h = a.res.split("x")
    load_prc_file_data("", f"win-size {w} {h}\nsync-video 0\naudio-library-name null\nframebuffer-srgb 0\n"
                           "textures-power-2 none\ntexture-anisotropic-degree 1\nnotify-level-device fatal\n"
                           "hardware-animated-vertices true\nmodel-cache-dir")
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase()
    base.disable_mouse()
    s = Settings()
    s.quality = a.quality
    s.resolution = [int(w), int(h)]
    g_args = parse_args(["--skip-menu", "--skip-intro", "--no-audio"])
    from game.core.app import Game
    g = Game(base, s, g_args)
    g.set_state("cinematic")
    g.cinematic = None
    g.player.camera.locked = True
    g.director.power_restored(from_checkpoint=True)
    g.player.flashlight.owned = True
    g.player.flashlight.toggle()
    ok = g.enemies[0]
    ok.root.set_pos(21.2, 11.4, 0)
    ok.root.set_h(90)                       # facing the camera (-X)
    ok.actor.stop()
    for n in ok.actor.get_anim_names():
        ok.actor.set_control_effect(n, 0.0)
    anim = a.anim if a.anim in ok.actor.get_anim_names() else "idle"
    ok.actor.set_control_effect(anim, 1.0)
    ok.actor.loop(anim)
    cam = g.player.camera.head
    cam.set_pos(base.render, 19.2, 11.4, 1.55)
    cam.look_at(base.render, 21.2, 11.4, 1.1)
    face = getattr(ok, "face", None)
    head = getattr(ok, "head", None)
    if head is not None:
        head.set_target(cam.get_pos(base.render))
    out = {"quality": a.quality, "res": a.res, "frames": a.frames, "anim": anim,
           "model": os.environ.get("AH_CHARACTERS_DIR", "content/characters"),
           "look": os.environ.get("AH_LOOK", "d03"), "head_tracker": head is not None,
           "renderer": base.win.get_gsg().get_driver_renderer()}
    for cond in a.conditions.split(","):
        ok.root.show() if cond != "hidden" else ok.root.hide()
        for _ in range(15):
            base.taskMgr.step()
        ft, fc, hc = [], [], []
        for _ in range(a.frames):
            t0 = time.perf_counter()
            if cond == "new_face" and head is not None:
                t1 = time.perf_counter()
                head.update(1 / 30)
                hc.append((time.perf_counter() - t1) * 1000)
            if cond in ("new_face", "old") and face is not None:
                face.update(1 / 30)
                fc.append(face.cost_ms)
            elif cond == "old":
                ok.mouth.update(1 / 30)
            base.taskMgr.step()
            ft.append((time.perf_counter() - t0) * 1000)
        ft.sort()
        out[cond] = {"avg_ms": round(sum(ft) / len(ft), 2), "p50_ms": round(ft[len(ft) // 2], 2),
                     "p95_ms": round(ft[int(len(ft) * 0.95)], 2), "fps": round(1000 / (sum(ft) / len(ft)), 1)}
        if fc:
            out[cond]["face_update_ms"] = round(sum(fc) / len(fc), 3)
        if hc:
            out[cond]["head_update_ms"] = round(sum(hc) / len(hc), 3)
    print("BENCH " + json.dumps(out), flush=True)
    base.destroy()


if __name__ == "__main__":
    main()
