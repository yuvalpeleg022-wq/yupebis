#!/usr/bin/env python3
"""Render a grid of facial expressions and visemes from the running Panda3D renderer (game pipeline).

    xvfb-run -a -s "-screen 0 1280x720x24" python3 tools/showcase/face_grid.py --char okafor --out media/screenshots/d02_after
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from panda3d.core import load_prc_file_data  # noqa: E402

CHARS = {"okafor": "infected_nurse", "daniel": "daniel_kane"}


def setup(res=(640, 640)):
    load_prc_file_data("", "\n".join([
        f"win-size {res[0]} {res[1]}", "window-title facegrid", "sync-video 0", "framebuffer-srgb 0",
        "textures-power-2 none", "model-cache-dir", "notify-level-device fatal", "notify-level-display fatal",
        "hardware-animated-vertices true", "texture-anisotropic-degree 1", "audio-library-name null"]))
    from direct.showbase.ShowBase import ShowBase
    from panda3d.core import AmbientLight, CardMaker, PerspectiveLens, PointLight, Spotlight

    from game.render.pipeline import RenderPipeline
    from game.settings import Settings
    base = ShowBase()
    base.disable_mouse()
    st = Settings()
    st.quality = "high"
    rp = RenderPipeline(base, st)
    rp.post.grain = 0.012
    rp.post.vignette = 0.35
    rp.set_fog(0.0)
    base.render.clear_fog()
    base.cam.node().get_lens().set_fov(22)
    base.cam.node().get_lens().set_near_far(0.03, 40)
    cm = CardMaker("bg")
    cm.set_frame(-5, 5, -5, 5)
    bg = base.render.attach_new_node(cm.generate())
    bg.set_pos(0, -2.5, 0)
    bg.set_color(0.012, 0.013, 0.015, 1)
    bg.set_light_off(1)

    def spot(name, color, pos, look, fov):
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
        return n
    lights = [spot("key", (4.2, 3.9, 3.5), (1.0, 1.7, 2.1), (0, 0, 1.45), 40),
              spot("rim", (1.3, 1.45, 1.9), (-0.9, -1.3, 2.4), (0, 0, 1.45), 45)]
    p = PointLight("fill")
    p.set_color((0.40, 0.40, 0.42, 1))
    p.set_attenuation((1, 0, 0.5))
    fill = base.render.attach_new_node(p)
    fill.set_pos(-1.4, 1.5, 1.5)
    base.render.set_light(fill)
    lights.append(fill)
    cf = PointLight("cam_fill")
    cf.set_color((0.9, 0.85, 0.8, 1))
    cf.set_attenuation((1, 0, 1.5))
    cam_fill = base.cam.attach_new_node(cf)
    cam_fill.set_pos(0.0, 0.0, 0.05)
    base.render.set_light(cam_fill)
    lights.append(cam_fill)
    amb = AmbientLight("amb")
    amb.set_color((0.04, 0.042, 0.05, 1))
    base.render.set_light(base.render.attach_new_node(amb))
    return base, rp, lights


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--char", default="okafor")
    ap.add_argument("--out", default=str(ROOT / "media" / "screenshots" / "d02_after"))
    ap.add_argument("--set", default="both", choices=["expressions", "visemes", "both"])
    ap.add_argument("--two-sided", action="store_true")
    ap.add_argument("--hide", default="")
    ap.add_argument("--tex-override", default="")
    ap.add_argument("--flat", action="store_true", help="unlit (texture only)")
    ap.add_argument("--ambient-only", action="store_true")
    ap.add_argument("--tag", default="")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    base, rp, lights = setup()
    from direct.actor.Actor import Actor
    from panda3d.core import ClockObject, Filename, PNMImage, Vec3

    from game.characters.face import EXPRESSIONS, VISEMES, FaceRig
    folder = CHARS[a.char]
    act = Actor(Filename.from_os_specific(str(ROOT / "content" / "characters" / folder / f"{folder}_game.glb")))
    act.reparent_to(base.render)
    if a.two_sided:
        act.set_two_sided(True)
    if a.tex_override:
        from panda3d.core import Texture
        tex = base.loader.load_texture(Filename.from_os_specific(a.tex_override))
        gn = act.find("**/body")
        for i, g in enumerate(gn.find_all_matches("**/+GeomNode")):
            pass
        geom_np = act.find("**/body")
        node = geom_np.node()
        from panda3d.core import TextureAttrib, TextureStage
        st0 = node.get_geom_state(0)
        ta = st0.get_attrib(TextureAttrib)
        print("geom0 textures:", [ta.get_on_stage(i).get_name() + ":" + ta.get_on_texture(ta.get_on_stage(i)).get_name()
                                  for i in range(ta.get_num_on_stages())] if ta else None)
        stage = ta.get_on_stage(0)
        node.set_geom_state(0, st0.set_attrib(ta.add_on_stage(stage, tex)))
    if a.flat:
        act.set_light_off(1)
    if a.ambient_only:
        from panda3d.core import AmbientLight
        for ln in lights:
            base.render.clear_light(ln)
        am = AmbientLight("amb_test")
        am.set_color((1.2, 1.2, 1.2, 1))
        base.render.set_light(base.render.attach_new_node(am))
    for nm in filter(None, a.hide.split(",")):
        act.find_all_matches(f"**/{nm}").hide()
    fp = act.find("**/fp_arms")
    if not fp.is_empty():
        fp.hide()
    face = FaceRig(act, folder)
    face.blink_t = 1e9
    face.saccade_t = 1e9
    head = act.expose_joint(None, "modelRoot", "head")
    clock = ClockObject.get_global_clock()
    clock.set_mode(ClockObject.M_non_real_time)
    clock.set_frame_rate(30)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    items = []
    if a.set in ("expressions", "both"):
        items += [("expr", n) for n in ["neutral", "fear", "sadness", "anger", "pain", "confusion", "shock",
                                        "crying", "exhaustion", "tension", "snarl"]]
    if a.set in ("visemes", "both"):
        items += [("vis", n) for n in VISEMES]
    if a.only:
        items = [it for it in items if it[1] in a.only.split(",")]
    tiles = []
    for kind, name in items:
        face.reset()
        if kind == "expr":
            face.set_expression(name, 1.0, blend=0.0)
        for _ in range(3):
            if kind == "vis":
                face.extra = dict(VISEMES[name])
            face.update(1 / 30)
            base.graphics_engine.render_frame()
        hp = head.get_pos(base.render) + Vec3(0, 0.02, 0.035)
        base.cam.set_pos(hp + Vec3(0.0, 0.62, 0.0))
        base.cam.look_at(hp)
        rp.update(1 / 30)
        base.graphics_engine.render_frame()
        base.graphics_engine.render_frame()
        img = PNMImage()
        base.win.get_screenshot(img)
        p = out / f"{a.char}_{kind}_{name}{'_2s' if a.two_sided else ''}{a.tag}.png"
        img.write(Filename.from_os_specific(str(p)))
        tiles.append(p)
    # contact sheet
    from PIL import Image, ImageDraw
    cols = 6
    w = 260
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * (w + 18)), (10, 10, 12))
    d = ImageDraw.Draw(sheet)
    for i, p in enumerate(tiles):
        im = Image.open(p).convert("RGB").resize((w, w))
        x, y = (i % cols) * w, (i // cols) * (w + 18)
        sheet.paste(im, (x, y + 18))
        d.text((x + 4, y + 3), p.stem.split("_", 1)[1], fill=(230, 220, 200))
    sheet.save(out / f"{a.char}_face_sheet.jpg", quality=88)
    print("sheet:", out / f"{a.char}_face_sheet.jpg")
    base.destroy()


if __name__ == "__main__":
    main()
