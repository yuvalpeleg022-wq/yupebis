"""AFTER HUMANITY — entry point.

    python3 -m game.main                 # play (title screen)
    python3 -m game.main --skip-menu     # straight into the opening cinematic
    python3 -m game.main --bot           # automated playthrough (testing / footage)
    python3 -m game.main --chapter 2     # Chapter 2: surface exit cinematic, then the first street
"""
from __future__ import annotations

import argparse
import sys

from panda3d.core import load_prc_file_data

from .config import GAME_TITLE
from .settings import Settings


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=GAME_TITLE)
    ap.add_argument("--skip-menu", action="store_true", help="start a new game immediately")
    ap.add_argument("--skip-intro", action="store_true", help="skip the opening cinematic")
    ap.add_argument("--checkpoint", action="store_true", help="continue from the last checkpoint")
    ap.add_argument("--res", default=None, help="WxH window size, e.g. 1920x1080")
    ap.add_argument("--quality", choices=["low", "medium", "high"], default=None)
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--bot", action="store_true", help="run the automated playthrough bot")
    ap.add_argument("--bot-route", default="full", help="bot scenario: full | encounter | walk")
    ap.add_argument("--quit-on-complete", action="store_true")
    ap.add_argument("--max-seconds", type=float, default=0.0, help="auto-quit after N seconds")
    ap.add_argument("--profile-label", default="")
    ap.add_argument("--summary-out", default="")
    ap.add_argument("--show-fps", action="store_true")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--shots", default="", help="comma-separated seconds at which to save screenshots")
    ap.add_argument("--shot-dir", default="", help="directory for --shots")
    ap.add_argument("--showcase", action="store_true", help="in-engine character showcase (Category 1.1)")
    ap.add_argument("--capture", default="", help="with --showcase: render at a fixed 30 fps and encode to this .mp4")
    ap.add_argument("--chapter", type=int, choices=[1, 2], default=1,
                    help="2: start Chapter 2 (City of the Dead) directly (surface exit cinematic unless --skip-intro)")
    ap.add_argument("--continue-chapter2", action="store_true",
                    help="with --bot / --quit-on-complete: continue from the Chapter 1 ending into Chapter 2")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    settings = Settings.load()
    if args.res:
        w, h = (int(v) for v in args.res.lower().split("x"))
        settings.resolution = [w, h]
    if args.quality:
        settings.quality = args.quality
    if args.show_fps:
        settings.show_fps = True
    w, h = settings.resolution
    prc = [
        f"window-title {GAME_TITLE}",
        f"win-size {w} {h}",
        f"fullscreen {1 if (args.fullscreen or settings.fullscreen) else 0}",
        f"sync-video {1 if settings.vsync else 0}",
        "framebuffer-srgb 0",
        "textures-power-2 none",
        "gl-coordinate-system default",
        "show-frame-rate-meter 0",
        "audio-cache-limit 64",
        "model-cache-dir",
        "notify-level-device fatal",
        "hardware-animated-vertices true",
        "basic-shaders-only false",
        "texture-minfilter linear-mipmap-linear",
        "texture-anisotropic-degree 1",      # anisotropic filtering is very costly on software GL
    ]
    if args.no_audio:
        prc.append("audio-library-name null")
    load_prc_file_data("", "\n".join(prc))
    import random
    random.seed(args.seed)
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase()
    base.disable_mouse()
    from .core.app import Game
    game = Game(base, settings, args)
    if args.bot:
        from .bot.autoplay import AutoPlayer
        AutoPlayer(game, args.bot_route)
    if args.shots:
        from pathlib import Path
        from panda3d.core import Filename
        out = Path(args.shot_dir or "media/screenshots")
        out.mkdir(parents=True, exist_ok=True)
        for i, t in enumerate(float(x) for x in args.shots.split(",") if x):
            def snap(task, i=i, t=t):
                f = out / f"shot_{i:02d}_{t:05.1f}s_{game.state}.png"
                base.win.save_screenshot(Filename.from_os_specific(str(f)))
                print("[shot]", f, flush=True)
            base.taskMgr.do_method_later(t, snap, f"shot{i}")
    if args.max_seconds > 0:
        base.taskMgr.do_method_later(args.max_seconds, lambda t: game.quit(), "max_seconds")
    base.run()


if __name__ == "__main__":
    sys.exit(main())
