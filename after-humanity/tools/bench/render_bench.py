"""Render benchmark: fixed camera views, measures frame time for a given configuration.

xvfb-run -a python3 tools/bench/render_bench.py --quality medium --res 1280x720 [--scale 0.75]
Prints JSON with per-view average frame times.  Used to pick quality presets from
real measurements on the available hardware (docs/reports/PERFORMANCE.md).
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

VIEWS = {
    "recovery_room": ((1.9, 3.2, 1.64), (200, -5, 0)),
    "reception": ((9.0, 6.0, 1.64), (40, -3, 0)),
    "maintenance": ((17.0, 6.4, 1.64), (-90, 0, 0)),
    "quarantine": ((16.6, 11.6, 1.64), (-90, -2, 0)),
}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--quality", default="medium")
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--frames", type=int, default=40)
    ap.add_argument("--power", action="store_true")
    ap.add_argument("--flashlight", action="store_true")
    ap.add_argument("--shot-dir", default="")
    a, rest = ap.parse_known_args()
    from game.main import parse_args
    from game.settings import Settings
    from panda3d.core import load_prc_file_data, Filename
    w, h = a.res.split("x")
    load_prc_file_data("", f"win-size {w} {h}\nsync-video 0\naudio-library-name null\nframebuffer-srgb 0\n"
                           "textures-power-2 none\ntexture-anisotropic-degree 1\ntexture-minfilter linear-mipmap-linear\nnotify-level-device fatal")
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase()
    base.disable_mouse()
    s = Settings()
    s.quality = a.quality
    s.resolution = [int(w), int(h)]
    args = parse_args(["--skip-menu", "--skip-intro", "--no-audio"] + rest)
    from game.core.app import Game
    g = Game(base, s, args)
    g.set_state("cinematic")              # freeze gameplay, we drive the camera
    g.player.camera.locked = True
    if a.power:
        g.director.power_restored(from_checkpoint=True)
    if a.flashlight:
        g.player.flashlight.owned = True
        g.player.flashlight.toggle()
    res = {}
    for name, (pos, hpr) in VIEWS.items():
        g.player.camera.head.set_pos(base.render, *pos)
        g.player.camera.head.set_hpr(base.render, *hpr)
        for _ in range(8):
            base.taskMgr.step()
        t = time.perf_counter()
        for _ in range(a.frames):
            base.taskMgr.step()
        ms = (time.perf_counter() - t) * 1000 / a.frames
        res[name] = round(ms, 1)
        if a.shot_dir:
            Path(a.shot_dir).mkdir(parents=True, exist_ok=True)
            base.win.save_screenshot(Filename.from_os_specific(f"{a.shot_dir}/{name}.png"))
    out = dict(quality=a.quality, res=a.res, power=a.power, flashlight=a.flashlight,
               ms=res, avg_ms=round(sum(res.values()) / len(res), 1),
               fps=round(1000 / (sum(res.values()) / len(res)), 1))
    print("BENCH", json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
