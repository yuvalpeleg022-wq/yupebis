"""Render the Northgate city level from fixed viewpoints (in-engine screenshots + frame timing).

    xvfb-run -a -s "-screen 0 1920x1080x24" python3 tools/showcase/city_view.py \
        --quality medium --res 1280x720 --out media/screenshots/c2 [--views terrace,street,...]

Uses the game's real render pipeline (simplepbr + patches + post) and the CityLevel loader.  For each view
it renders warm-up frames, then times N frames (wall clock, software GL) and saves a PNG.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

VIEWS = {
    # name: (pos, hpr)
    "terrace": ((-2.0, 113.6, 6.16), (182, -5, 0)),
    "kiosk": ((-2.5, 117.0, 6.1), (25, -3, 0)),
    "steps": ((3.5, 100.0, 1.8), (175, 2, 0)),
    "street_north": ((2.5, 84.0, 1.8), (186, 0, 0)),
    "street_mid": ((-1.0, 52.0, 1.8), (170, 0, 0)),
    "jam": ((5.0, 14.0, 1.8), (200, -2, 0)),
    "checkpoint": ((1.5, -30.0, 1.8), (180, 2, 0)),
    "look_back": ((1.0, -20.0, 1.8), (5, 6, 0)),
    "facade_w": ((5.5, 70.0, 1.8), (110, 18, 0)),
    "facade_e": ((-5.5, 20.0, 1.8), (-75, 22, 0)),
    # exit kiosk interior (Service Stair B-4), the cinematic marks
    "stair_bottom": ((-4.75, 130.45, 4.32), (180, 16, 0)),
    "stair_top": ((-5.05, 127.0, 6.16), (178, 0, 0)),
    "at_door": ((-6.0, 126.5, 6.16), (180, 0, 0)),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quality", default="medium")
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--out", default="media/screenshots/c2")
    ap.add_argument("--views", default=",".join(VIEWS))
    ap.add_argument("--frames", type=int, default=12)
    a = ap.parse_args()
    from panda3d.core import load_prc_file_data
    w, h = (int(v) for v in a.res.split("x"))
    load_prc_file_data("", "\n".join([
        f"win-size {w} {h}", "framebuffer-srgb 0", "textures-power-2 none", "sync-video 0",
        "audio-library-name null", "model-cache-dir", "notify-level-device fatal",
        "texture-minfilter linear-mipmap-linear", "texture-anisotropic-degree 1", "show-frame-rate-meter 0"]))
    from direct.showbase.ShowBase import ShowBase
    from panda3d.bullet import BulletWorld
    from panda3d.core import Filename
    from game.render.pipeline import RenderPipeline
    from game.settings import Settings
    from game.world.city import CityAtmosphere, CityLevel
    base = ShowBase()
    base.disable_mouse()
    s = Settings()
    s.quality = a.quality
    rp = RenderPipeline(base, s)
    t0 = time.perf_counter()
    world = BulletWorld()
    level = CityLevel(base, world, a.quality)
    atm = CityAtmosphere(base, rp, a.quality)
    load_s = time.perf_counter() - t0
    gsg = base.win.get_gsg()
    base.render.prepare_scene(gsg)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    report = dict(quality=a.quality, res=a.res, load_seconds=round(load_s, 2), stats=level.stats,
                  renderer=gsg.get_driver_renderer(), views={})
    for name in a.views.split(","):
        pos, hpr = VIEWS[name]
        base.camera.set_pos(*pos)
        base.camera.set_hpr(*hpr)
        level.update_visibility(pos[0], pos[1])
        for _ in range(3):
            rp.update(1 / 30)
            base.graphics_engine.render_frame()
        ts = []
        for _ in range(a.frames):
            t = time.perf_counter()
            rp.update(1 / 30)
            base.graphics_engine.render_frame()
            base.graphics_engine.sync_frame()
            ts.append((time.perf_counter() - t) * 1000)
        ts.sort()
        f = out / f"{name}_{a.quality}.png"
        base.win.save_screenshot(Filename.from_os_specific(str(f)))
        report["views"][name] = dict(ms_median=round(ts[len(ts) // 2], 1), ms_max=round(ts[-1], 1))
        print("[view]", name, report["views"][name], flush=True)
    (out / f"view_report_{a.quality}.json").write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps(report, default=str))


if __name__ == "__main__":
    main()
