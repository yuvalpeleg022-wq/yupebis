"""In-game Chapter 2 stills: the running game (HUD, infected, FX, post), with the player placed at chosen spots.

    xvfb-run -a -s "-screen 0 1920x1080x24" python3 tools/showcase/c2_shots.py \
        --res 1920x1080 --quality high --out media/screenshots/c2

This is the game itself (game.core.app.Game, Chapter 2), not a separate renderer. The player is teleported to
each spot and the game runs for a few seconds of game time before the frame is saved, so the infected move,
smoke animates and the HUD shows the current objective. With --cinematic the game starts from the surface exit
cinematic (as a player sees it) and saves frames at given cinematic times before the street spots.

Benchmark mode (--bench-frames N, --no-save): at every spot, after settling, N full game frames (AI, crowd,
FX, post, render) are timed with a wall clock; the per-spot mean / p95 ms and process RSS go to the report.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# name: (player x, y, yaw, pitch, crouch, settle seconds)
SPOTS = {
    "terrace_edge": (-2.0, 113.6, 182, -6, False, 2.0),
    "steps_down": (1.0, 106.5, 178, -3, False, 2.0),
    "kessler_north": (6.4, 93.0, 186, -2, True, 3.0),
    "kessler_vista": (8.8, 62.0, 172, -1, True, 3.0),
    "triage": (9.0, 44.0, 205, -8, True, 3.0),
    "jam": (8.6, 20.0, 188, -2, True, 3.0),
    "crowd": (6.0, -14.0, 192, -1, True, 3.0),
    "gate3": (1.0, -41.0, 182, 2, False, 3.0),
    "look_back": (2.0, -24.0, 2, 8, False, 2.0),
}
CINEMATIC = [3.0, 7.6, 10.4, 13.2, 19.0, 24.5, 29.0, 34.0, 41.5]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="1920x1080")
    ap.add_argument("--quality", default="high")
    ap.add_argument("--out", default="media/screenshots/c2")
    ap.add_argument("--spots", default=",".join(SPOTS))
    ap.add_argument("--cinematic", action="store_true", help="also save surface exit cinematic stills")
    ap.add_argument("--bench-frames", type=int, default=0, help="time N game frames at every spot")
    ap.add_argument("--no-save", action="store_true", help="benchmark only, no PNGs")
    a = ap.parse_args()
    w, h = (int(v) for v in a.res.split("x"))
    from panda3d.core import Filename, Point3, load_prc_file_data
    load_prc_file_data("", f"win-size {w} {h}\naudio-library-name null\nnotify-level-device fatal\n"
                           "framebuffer-srgb 0\ntextures-power-2 none\nhardware-animated-vertices true\n"
                           "texture-minfilter linear-mipmap-linear\ntexture-anisotropic-degree 1")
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
    # with --cinematic the game starts exactly as a player sees it: Chapter 2 from the surface exit cinematic
    g = Game(base, s, parse_args(["--chapter", "2", "--no-audio"] + ([] if a.cinematic else ["--skip-intro"])))
    g.v = VirtualInput()
    g.input.virtual = g.v
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {"res": a.res, "quality": a.quality, "renderer": base.win.get_gsg().get_driver_renderer(), "shots": []}

    def run_for(sec):
        t0 = g.clock.get_frame_time()
        while g.clock.get_frame_time() - t0 < sec:
            base.taskMgr.step()

    def save(name):
        t0 = time.perf_counter()
        base.graphics_engine.render_frame()
        ms = (time.perf_counter() - t0) * 1000.0
        f = out / f"{name}.png"
        base.win.save_screenshot(Filename.from_os_specific(str(f)))
        report["shots"].append(dict(name=name, file=str(f), frame_ms=round(ms, 1), state=g.state))
        print("[shot]", f, f"{ms:.0f} ms", flush=True)

    def rss_mb():
        for line in open("/proc/self/status"):
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024.0, 1)
        return 0.0

    if a.cinematic:
        cin = g.cinematic
        for t in CINEMATIC:
            while cin.t < t and g.cinematic is cin:
                base.taskMgr.step()
            save(f"cinematic_{t:04.1f}s")
        while g.state != "play":                 # the hand-off to gameplay
            base.taskMgr.step()
    run_for(1.0)
    g.director.take_radio()                      # objective: reach the subway entrance (HUD)
    run_for(1.0)
    for name in a.spots.split(","):
        x, y, yaw, pitch, crouch, settle = SPOTS[name]
        g.player.controller.teleport(Point3(x, y, g.level.ground_z(x, y)))
        g.player.camera.set_view(yaw, pitch)
        if crouch:
            g.v.held.add("crouch")
        else:
            g.v.held.discard("crouch")
        run_for(settle)
        g.player.camera.set_view(yaw, pitch)
        base.taskMgr.step()
        if a.bench_frames:
            ft = []
            for _ in range(a.bench_frames):
                t0 = time.perf_counter()
                base.taskMgr.step()
                ft.append((time.perf_counter() - t0) * 1000.0)
            ft.sort()
            report.setdefault("bench", {})[name] = dict(
                mean_ms=round(sum(ft) / len(ft), 2), p95_ms=round(ft[int(0.95 * (len(ft) - 1))], 2),
                rss_mb=rss_mb())
            print("[bench]", name, report["bench"][name], flush=True)
        if not a.no_save:
            save(f"play_{name}")
        if g.player.stats.dead or g.state != "play":
            g.player.stats.dead = False
            g.player.stats.health = 100.0
            g.crowd.reset()
            g.set_state("play")
    g.v.held.discard("crouch")
    if a.bench_frames:
        b = report["bench"]
        report["bench_mean_ms"] = round(sum(v["mean_ms"] for v in b.values()) / len(b), 2)
        print("BENCH " + json.dumps(dict(quality=a.quality, res=a.res, renderer=report["renderer"],
                                         frames=a.bench_frames, spots=b, mean_ms=report["bench_mean_ms"])), flush=True)
    name = "bench_report.json" if a.no_save else "shots_report.json"
    (out / name).write_text(json.dumps(report, indent=1))
    base.destroy()


if __name__ == "__main__":
    main()
