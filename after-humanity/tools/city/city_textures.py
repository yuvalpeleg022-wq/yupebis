#!/usr/bin/env python3
"""Procedural texture atlases for the Northgate district (PIL + numpy; no Blender needed).

    python3 tools/city/city_textures.py

Inputs: CC0 Poly Haven diffuse maps in content/_cache/polyhaven/textures (city manifest) and the plan.
Outputs (content/textures/city/, committed):
  facade_<style>.jpg   4x4 atlas of window cells (one bay x one storey, 3.2 x 3.2 m) cut from the style's wall
                       texture at its real-world scale: intact, curtained, broken, boarded, burnt windows.
                       Used by mid / far buildings (texture windows) and the skyline.
  glass.jpg            8x4 atlas of window interiors seen through glass (hero buildings, real recessed windows)
  signs.png            shop and building signs (one 512x128 cell each), index in signs.json
  markings.png         worn road markings (alpha)
  decals.png           4x4 ground / wall decals (alpha): cracks, oil, puddles, leaves, paper, blood, soot...
  notices.png          4x4 quarantine signage, notices, posters and graffiti (alpha)
  tower.jpg            skyline tower facade (curtain wall + concrete bands)
  smoke.png            4x4 smoke puff sprites (alpha)
  sky.jpg              overcast sky (equirectangular, from the CC0 Poly Haven HDRI preview)
All text is fictional (CANON.md section 13).
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
TEX = ROOT / "content" / "_cache" / "polyhaven" / "textures"
HDR = ROOT / "content" / "_cache" / "polyhaven" / "hdris"
OUT = ROOT / "content" / "textures" / "city"
PLAN = ROOT / "content" / "levels" / "northgate" / "plan.json"
DIMS = json.loads((ROOT / "content" / "_cache" / "polyhaven" / "texture_dims.json").read_text())

F_BOLD = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
F_SEMI = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
F_SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
F_MONO = "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"
F_HAND = "/usr/share/fonts/truetype/freefont/FreeSansOblique.ttf"
F_COND = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
F_SLAB = "/usr/share/fonts/truetype/crosextra/Caladea-Bold.ttf"

# style -> (wall texture, warm/cool tint multiplier)
STYLE_TEX = {
    "brick_red": ("red_brick", (1.0, 1.0, 1.0)),
    "brick_dark": ("dark_brick_wall", (1.0, 1.0, 1.0)),
    "factory_brick": ("factory_brick", (1.0, 1.0, 1.0)),
    "painted_brick": ("painted_worn_brick", (0.92, 0.92, 0.9)),
    "plaster_grey": ("grey_plaster_02", (0.95, 0.96, 0.98)),
    "plaster_beige": ("beige_wall_001", (0.95, 0.92, 0.86)),
    "concrete_tile": ("concrete_tile_facade", (1.0, 1.0, 1.0)),
    "precast": ("precast_concrete_wall", (1.0, 1.0, 1.0)),
    "stone_block": ("stone_block_wall", (1.0, 1.0, 1.0)),
    "stone_base_brick": ("red_brick", (0.95, 0.95, 0.95)),
    "cladding": ("exterior_wall_cladding", (1.0, 1.0, 1.0)),
    "institute": ("rectangular_facade_tiles", (0.9, 0.92, 0.95)),
    "station": ("concrete_tile_facade", (0.9, 0.9, 0.9)),
}


def font(path, size):
    return ImageFont.truetype(path, size)          # fail loudly: a missing font must not become a tiny default


def fit_font(d, text, path, max_w, max_size, min_size=12):
    size = max_size
    while size > min_size:
        f = font(path, size)
        bb = d.multiline_textbbox((0, 0), text, font=f) if "\n" in text else d.textbbox((0, 0), text, font=f)
        if bb[2] - bb[0] <= max_w:
            return f
        size -= 2
    return font(path, min_size)


def diffuse(tex):
    p = next((TEX / tex).glob(f"{tex}_diff_*"))
    return Image.open(p).convert("RGB")


def wall_patch(tex, w_m, h_m, px_w, px_h, rng):
    """A w_m x h_m piece of the wall texture at real-world scale, resampled to px_w x px_h."""
    img = diffuse(tex)
    tw_m, th_m = [d / 1000.0 for d in DIMS.get(tex, [2000, 2000])]
    sx = img.width / tw_m
    need_w, need_h = int(w_m * sx) + 2, int(h_m * sx) + 2
    tiled = Image.new("RGB", (max(need_w, img.width) * 2, max(need_h, img.height) * 2))
    for x in range(0, tiled.width, img.width):
        for y in range(0, tiled.height, img.height):
            tiled.paste(img, (x, y))
    ox, oy = rng.randrange(0, img.width), rng.randrange(0, img.height)
    crop = tiled.crop((ox, oy, ox + need_w, oy + need_h))
    return crop.resize((px_w, px_h), Image.LANCZOS)


def noise(w, h, scale, rng, octaves=4):
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        s = max(1, int(scale / (2 ** o)))
        g = rng.random((h // s + 2, w // s + 2)).astype(np.float32)
        im = Image.fromarray((g * 255).astype(np.uint8)).resize((w + s * 2, h + s * 2), Image.BICUBIC)
        a = np.asarray(im, np.float32)[s:s + h, s:s + w] / 255.0
        out += a * amp
        tot += amp
        amp *= 0.5
    return out / tot


# =============================================================================== glass interiors
def glass_cell(kind, w, h, rng):
    """Window interior seen through dirty glass. kind: dark, curtain, blinds, broken, boarded, burnt, reflect."""
    im = Image.new("RGB", (w, h), (12, 13, 15))
    d = ImageDraw.Draw(im)
    nrng = np.random.default_rng(rng.randrange(1 << 30))
    if kind in ("dark", "reflect", "curtain", "blinds"):
        # room depth: a lighter back wall, a darker floor band, a ceiling line
        back = rng.randint(18, 34)
        d.rectangle([0, 0, w, h], fill=(back, back + 1, back + 3))
        d.rectangle([0, int(h * 0.72), w, h], fill=(back - 8, back - 8, back - 7))
        if rng.random() < 0.5:       # a piece of furniture silhouette
            x0 = rng.randint(0, w // 2)
            d.rectangle([x0, int(h * 0.5), x0 + rng.randint(w // 4, w // 2), int(h * 0.75)],
                        fill=(back - 12, back - 12, back - 11))
    if kind == "curtain":
        col = rng.choice([(96, 84, 70), (70, 78, 92), (120, 104, 88), (84, 60, 58), (150, 148, 140), (60, 70, 62)])
        drawn = rng.uniform(0.25, 0.9)
        for side in (0, 1):
            cw = int(w * drawn / 2)
            x0 = 0 if side == 0 else w - cw
            for i in range(cw):
                f = 0.75 + 0.25 * math.sin((x0 + i) * 0.45)
                d.line([(x0 + i, 0), (x0 + i, h)], fill=tuple(int(c * f) for c in col))
    if kind == "blinds":
        col = rng.choice([(150, 146, 136), (120, 118, 112), (170, 164, 150)])
        down = rng.uniform(0.3, 1.0)
        for y in range(0, int(h * down), 5):
            d.line([(0, y), (w, y)], fill=col, width=3)
        if rng.random() < 0.5:    # a slat hanging loose
            d.line([(0, int(h * down)), (w, int(h * down) + rng.randint(8, 20))], fill=col, width=3)
    if kind == "broken":
        d.rectangle([0, 0, w, h], fill=(6, 6, 7))
        # shards left in the frame
        for _ in range(rng.randint(2, 5)):
            edge = rng.choice(["t", "b", "l", "r"])
            if edge == "t":
                pts = [(rng.randint(0, w), 0), (rng.randint(0, w), 0), (rng.randint(0, w), rng.randint(h // 6, h // 2))]
            elif edge == "b":
                pts = [(rng.randint(0, w), h), (rng.randint(0, w), h), (rng.randint(0, w), h - rng.randint(h // 6, h // 2))]
            elif edge == "l":
                pts = [(0, rng.randint(0, h)), (0, rng.randint(0, h)), (rng.randint(w // 6, w // 2), rng.randint(0, h))]
            else:
                pts = [(w, rng.randint(0, h)), (w, rng.randint(0, h)), (w - rng.randint(w // 6, w // 2), rng.randint(0, h))]
            g = rng.randint(70, 110)
            d.polygon(pts, fill=(g, g + 4, g + 8))
    if kind == "boarded":
        wood = [(112, 92, 66), (96, 78, 56), (128, 110, 84)]
        y = 0
        while y < h:
            bh = rng.randint(h // 7, h // 4)
            c = rng.choice(wood)
            d.rectangle([0, y, w, y + bh - 2], fill=c)
            for _ in range(6):
                yy = rng.randint(y, y + bh)
                d.line([(0, yy), (w, yy + rng.randint(-2, 2))], fill=tuple(int(v * 0.85) for v in c))
            d.ellipse([6, y + bh // 2 - 2, 10, y + bh // 2 + 2], fill=(40, 40, 40))
            d.ellipse([w - 10, y + bh // 2 - 2, w - 6, y + bh // 2 + 2], fill=(40, 40, 40))
            y += bh
        if rng.random() < 0.6:     # spray-painted X
            d.line([(8, 8), (w - 8, h - 8)], fill=(170, 40, 30), width=6)
            d.line([(w - 8, 8), (8, h - 8)], fill=(170, 40, 30), width=6)
    if kind == "burnt":
        d.rectangle([0, 0, w, h], fill=(4, 4, 4))
        for _ in range(3):
            x = rng.randint(0, w)
            d.line([(x, h), (x + rng.randint(-10, 10), int(h * 0.3))], fill=(18, 14, 12), width=rng.randint(3, 8))
    a = np.asarray(im, np.float32)
    if kind not in ("broken", "boarded", "burnt"):
        # dirty glass: sky reflection gradient + grime noise
        yy = np.linspace(1.0, 0.0, h)[:, None]
        refl = np.clip(0.18 + 0.5 * yy ** 1.6, 0, 1) * (0.9 if kind == "reflect" else 0.45)
        sky = np.array([150, 156, 164], np.float32)
        a = a * (1 - refl[..., None]) + sky * refl[..., None]
        streak = noise(w, h, 24, nrng)
        a *= (0.85 + 0.25 * streak)[..., None]
        grime = noise(w, h, 6, nrng, 2)
        a = a * (1 - 0.15 * grime[..., None]) + np.array([70, 66, 58]) * 0.15 * grime[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


GLASS_KINDS = (["dark"] * 7 + ["reflect"] * 6 + ["curtain"] * 7 + ["blinds"] * 4 + ["broken"] * 4 +
               ["boarded"] * 2 + ["burnt"] * 2)


def make_glass(rng):
    cw, ch = 128, 160
    atlas = Image.new("RGB", (cw * 8, ch * 4))
    kinds = []
    for i, k in enumerate(GLASS_KINDS[:32]):
        atlas.paste(glass_cell(k, cw, ch, rng), ((i % 8) * cw, (i // 8) * ch))
        kinds.append(k)
    atlas = atlas.resize((1024, 1024), Image.LANCZOS)
    atlas.save(OUT / "glass.jpg", quality=88)
    return kinds


# =============================================================================== facade window cells
def facade_atlas(style, rng):
    tex, tint = STYLE_TEX[style]
    cell = 256
    atlas = Image.new("RGB", (cell * 4, cell * 4))
    kinds = ["reflect", "dark", "curtain", "dark", "curtain", "blinds", "reflect", "curtain",
             "dark", "broken", "blinds", "broken", "boarded", "burnt", "dark", "curtain"]
    for i, k in enumerate(kinds):
        wall = wall_patch(tex, 3.2, 3.2, cell, cell, rng)
        a = np.asarray(wall, np.float32) * np.array(tint)
        # weathering: darker towards the bottom of each storey + vertical rain streaks
        nrng = np.random.default_rng(rng.randrange(1 << 30))
        streak = noise(cell, cell, 40, nrng, 3)
        streak = np.repeat(streak.mean(axis=0, keepdims=True), cell, axis=0) * 0.5 + streak * 0.5
        a *= (0.82 + 0.3 * streak)[..., None]
        wall = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(wall)
        if style == "institute":
            # curtain wall: big glazing with mullions
            wx0, wx1, wy0, wy1 = 16, cell - 16, 18, cell - 30
        else:
            ww, wh = 1.35, 1.75
            wx0 = int((3.2 - ww) / 2 * 80)
            wx1 = wx0 + int(ww * 80)
            wy1 = cell - int(0.9 * 80)
            wy0 = wy1 - int(wh * 80)
        gl = glass_cell(k, wx1 - wx0, wy1 - wy0, rng)
        # reveal shadow (window set back into the wall)
        d.rectangle([wx0 - 4, wy0 - 5, wx1 + 4, wy1 + 4], fill=(26, 24, 22))
        wall.paste(gl, (wx0, wy0))
        fr = (196, 192, 182) if style not in ("brick_dark", "factory_brick", "institute") else (52, 54, 56)
        d.rectangle([wx0, wy0, wx1, wy1], outline=fr, width=4)
        if style != "institute":
            d.line([((wx0 + wx1) // 2, wy0), ((wx0 + wx1) // 2, wy1)], fill=fr, width=3)
            d.line([(wx0, wy0 + (wy1 - wy0) // 3), (wx1, wy0 + (wy1 - wy0) // 3)], fill=fr, width=3)
            # sill + lintel
            d.rectangle([wx0 - 8, wy1 + 2, wx1 + 8, wy1 + 9], fill=(150, 146, 138))
            d.rectangle([wx0 - 6, wy1 + 10, wx1 + 6, wy1 + 12], fill=(40, 38, 36))
            if style.startswith("brick") or style in ("factory_brick", "stone_base_brick"):
                d.rectangle([wx0 - 6, wy0 - 14, wx1 + 6, wy0 - 5], fill=(122, 116, 106))
        else:
            for x in range(wx0, wx1, (wx1 - wx0) // 3):
                d.line([(x, wy0), (x, wy1)], fill=fr, width=5)
        if k == "burnt":   # soot plume above the window
            for j in range(40):
                yy = wy0 - j * 2
                if yy < 0:
                    break
                al = 1.0 - j / 40
                x0 = wx0 - j // 2
                x1 = wx1 + j // 2
                seg = np.asarray(wall.crop((x0, yy, x1, yy + 2)), np.float32) * (1 - 0.7 * al)
                wall.paste(Image.fromarray(seg.astype(np.uint8)), (x0, yy))
        atlas.paste(wall, ((i % 4) * cell, (i // 4) * cell))
    atlas.save(OUT / f"facade_{style}.jpg", quality=86)


# =============================================================================== signs
def make_signs(plan, rng):
    names = []
    for b in plan["buildings"]:
        if b.get("sign") and b["sign"] not in names:
            names.append(b["sign"])
    extra = ["DRY CLEANING", "NEWS & TOBACCO", "QUICK PRINT", "DENTAL CARE", "KEY CUTTING", "TAILOR",
             "HAIR STUDIO", "PAWN & LOAN", "NOODLE BAR", "OFFICE TO LET"]
    names += [e for e in extra if e not in names]
    cols, rows, cw, ch = 4, 8, 512, 128
    atlas = Image.new("RGBA", (cols * cw, rows * ch), (0, 0, 0, 0))
    palettes = [((24, 52, 44), (214, 206, 180)), ((112, 28, 26), (236, 226, 204)), ((22, 30, 54), (220, 214, 196)),
                ((206, 200, 186), (34, 34, 36)), ((40, 40, 42), (220, 176, 86)), ((54, 76, 58), (236, 232, 214)),
                ((150, 120, 64), (24, 22, 20)), ((236, 232, 220), (120, 30, 28))]
    special = {"NORTHGATE PHARMACY": ((26, 104, 70), (240, 240, 236)),
               "CALDER FRESH MARKET": ((30, 92, 54), (244, 236, 210)),
               "NORTHGATE PRECINCT": ((20, 32, 66), (236, 236, 236)),
               "HOTEL ARDEN": ((30, 26, 24), (214, 186, 120)),
               "NORTHGATE STATION": ((24, 60, 120), (245, 245, 245)),
               "NORTHGATE PRIMARY SCHOOL": ((96, 30, 30), (240, 232, 214)),
               "CAR PARK": ((24, 60, 120), (245, 245, 245)),
               "ORMOND WALK-IN CLINIC": ((240, 240, 236), (180, 30, 34))}
    index = {}
    for i, name in enumerate(names[:cols * rows]):
        bg, fg = special.get(name, palettes[i % len(palettes)])
        im = Image.new("RGB", (cw, ch), bg)
        d = ImageDraw.Draw(im)
        fpath = rng.choice([F_BOLD, F_SERIF, F_COND, F_SEMI, F_SLAB]) if name not in special else F_BOLD
        f = fit_font(d, name, fpath, cw - 44, 66)
        d.text((cw // 2, ch // 2), name, fill=fg, font=f, anchor="mm")
        d.rectangle([4, 4, cw - 5, ch - 5], outline=tuple(int(c * 0.7) for c in fg), width=3)
        a = np.asarray(im, np.float32)
        nrng = np.random.default_rng(i * 7 + 3)
        n = noise(cw, ch, 20, nrng)
        a *= (0.62 + 0.38 * n)[..., None]                       # faded / grimy
        drip = noise(cw, ch, 6, nrng, 2)
        a[drip > 0.72] *= 0.55                                  # chipped paint
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
        if rng.random() < 0.25 and name not in special:          # a missing corner / broken board
            m = Image.new("L", (cw, ch), 255)
            ImageDraw.Draw(m).polygon([(cw, 0), (cw - rng.randint(60, 160), 0), (cw, rng.randint(40, ch))], fill=0)
            im.putalpha(m)
        atlas.paste(im, ((i % cols) * cw, (i // cols) * ch))
        index[name] = [i % cols, i // cols]
    atlas.save(OUT / "signs.png")
    return dict(cols=cols, rows=rows, cells=index)


# =============================================================================== road markings / decals / notices
def make_markings():
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    W = (226, 222, 210, 235)
    Y = (214, 172, 60, 235)
    # cells 256 wide strips: 0 white dash, 1 solid white, 2 solid yellow, 3 crosswalk bar
    d.rectangle([20, 0, 236, 1024], fill=W)
    d.rectangle([276, 0, 492, 1024], fill=W)
    d.rectangle([532, 0, 748, 1024], fill=Y)
    d.rectangle([788, 0, 1004, 1024], fill=W)
    a = np.asarray(im, np.float32)
    rng = np.random.default_rng(5)
    wear = noise(1024, 1024, 18, rng, 4)
    fine = noise(1024, 1024, 3, rng, 2)
    alpha = a[..., 3] * np.clip((wear - 0.28) * 2.2, 0, 1) * np.clip((fine - 0.2) * 2.5, 0.2, 1)
    a[..., 3] = alpha
    a[..., :3] *= (0.8 + 0.2 * fine)[..., None]
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(OUT / "markings.png")


def make_decals(rng):
    S = 512
    atlas = Image.new("RGBA", (S * 4, S * 4), (0, 0, 0, 0))
    nr = np.random.default_rng(11)

    def put(i, img):
        atlas.paste(img, ((i % 4) * S, (i // 4) * S))

    def blob_alpha(scale, thresh, soft=4.0, seed=0):
        n = noise(S, S, scale, np.random.default_rng(seed), 4)
        yy, xx = np.mgrid[0:S, 0:S]
        r = np.sqrt((xx - S / 2) ** 2 + (yy - S / 2) ** 2) / (S / 2)
        v = n - r * 0.55
        return np.clip((v - thresh) * soft, 0, 1)

    # 0-1 cracks
    for i in range(2):
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for _ in range(3):
            x, y = rng.randint(100, 400), rng.randint(100, 400)
            ang = rng.uniform(0, 6.28)
            for _ in range(60):
                nx = x + math.cos(ang) * rng.uniform(4, 10)
                ny = y + math.sin(ang) * rng.uniform(4, 10)
                d.line([(x, y), (nx, ny)], fill=(14, 13, 12, 230), width=rng.randint(2, 4))
                if rng.random() < 0.08:
                    bx, by, ba = x, y, ang + rng.uniform(-1.2, 1.2)
                    for _ in range(12):
                        nbx, nby = bx + math.cos(ba) * 6, by + math.sin(ba) * 6
                        d.line([(bx, by), (nbx, nby)], fill=(14, 13, 12, 200), width=1)
                        bx, by = nbx, nby
                x, y = nx, ny
                ang += rng.uniform(-0.5, 0.5)
                if not (0 < x < S and 0 < y < S):
                    break
        put(i, im.filter(ImageFilter.GaussianBlur(0.6)))
    # 2-3 oil stains / dark wet patches
    for i in (2, 3):
        al = blob_alpha(90, 0.15, 3.0, seed=i) * 0.75
        rgb = np.zeros((S, S, 3), np.float32) + np.array([18, 17, 16])
        put(i, Image.fromarray(np.dstack([rgb, al * 255]).astype(np.uint8), "RGBA"))
    # 4-5 puddles: standing water darkens the asphalt (no reflection probe outdoors; the low roughness of the
    # wet decal material catches the light), grey-neutral so it never reads as paint
    for i in (4, 5):
        al = blob_alpha(120, 0.05, 6.0, seed=10 + i) * 0.7
        n = noise(S, S, 40, nr)
        rgb = np.dstack([14 + 14 * n, 15 + 14 * n, 16 + 15 * n])
        put(i, Image.fromarray(np.dstack([rgb, al * 255]).astype(np.uint8), "RGBA"))
    # 6-7 leaves + litter
    leaves = diffuse("dry_decay_leaves").resize((S, S))
    for i in (6, 7):
        al = blob_alpha(60, 0.1, 3.0, seed=20 + i)
        put(i, Image.fromarray(np.dstack([np.asarray(leaves, np.float32), al * 255]).astype(np.uint8), "RGBA"))
    # 8 scattered paper sheets
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(14):
        cx, cy = rng.randint(40, S - 40), rng.randint(40, S - 40)
        w, h = rng.randint(30, 60), rng.randint(40, 75)
        a = rng.uniform(0, math.pi)
        pts = [(cx + math.cos(a) * dx - math.sin(a) * dy, cy + math.sin(a) * dx + math.cos(a) * dy)
               for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
        g = rng.randint(170, 215)
        d.polygon(pts, fill=(g, g - 4, g - 14, 240))
        for k in range(5):
            t = (k + 1) / 7
            p0 = (pts[0][0] + (pts[3][0] - pts[0][0]) * t + 4, pts[0][1] + (pts[3][1] - pts[0][1]) * t)
            p1 = (pts[1][0] + (pts[2][0] - pts[1][0]) * t - 4, pts[1][1] + (pts[2][1] - pts[1][1]) * t)
            d.line([p0, p1], fill=(90, 90, 96, 200), width=1)
    put(8, im)
    # 9 blood smear / drag
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x, y = 80, 260
    for k in range(70):
        r = max(4, 34 - k * 0.4 + rng.uniform(-6, 6))
        d.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6], fill=(64, 10, 8, int(200 - k * 1.8)))
        x += 5
        y += rng.uniform(-2, 2)
    for _ in range(30):
        px, py = rng.randint(40, 200), rng.randint(200, 330)
        r = rng.randint(2, 9)
        d.ellipse([px - r, py - r, px + r, py + r], fill=(58, 8, 6, 220))
    put(9, im.filter(ImageFilter.GaussianBlur(1.2)))
    # 10 soot / scorch (wall, alpha)
    al = blob_alpha(110, 0.0, 2.0, seed=33)
    rgb = np.zeros((S, S, 3)) + 8
    put(10, Image.fromarray(np.dstack([rgb, al * 235]).astype(np.uint8), "RGBA"))
    # 11 tyre marks
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for off in (175, 325):                      # two skid streaks, slight drift, fading at both ends
        for t in range(0, S - 8, 8):
            fade = min(1.0, t / 120, (S - t) / 120)
            x0 = off + 14 * (t / S) ** 2
            x1 = off + 14 * ((t + 8) / S) ** 2
            d.line([(x0, t), (x1, t + 8)], fill=(10, 10, 10, int(150 * fade)), width=30)
    put(11, im.filter(ImageFilter.GaussianBlur(3)))
    # 12 manhole cover (opaque disk)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([16, 16, S - 16, S - 16], fill=(58, 56, 54, 255), outline=(36, 34, 33, 255), width=14)
    for k in range(-200, 220, 26):
        d.line([(S / 2 - 200, S / 2 + k), (S / 2 + 200, S / 2 + k)], fill=(44, 42, 40, 255), width=8)
    d.text((S // 2, S // 2), "PCWA", fill=(70, 68, 66, 255), font=font(F_BOLD, 60), anchor="mm")
    put(12, im)
    # 13 drain grate
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 140, S - 40, S - 140], fill=(30, 30, 30, 255), outline=(60, 58, 56, 255), width=12)
    for x in range(60, S - 50, 28):
        d.rectangle([x, 150, x + 12, S - 150], fill=(64, 62, 58, 255))
    put(13, im)
    # 14 sandbag fabric (opaque) 15 tarp
    sand = noise(S, S, 4, nr, 3)
    rgb = np.dstack([120 + 30 * sand, 104 + 26 * sand, 74 + 20 * sand])
    weave = ((np.mgrid[0:S, 0:S][0] % 6) < 3) ^ ((np.mgrid[0:S, 0:S][1] % 6) < 3)
    rgb *= (0.9 + 0.1 * weave)[..., None]
    put(14, Image.fromarray(np.dstack([rgb, np.full((S, S), 255)]).astype(np.uint8), "RGBA"))
    tarp = noise(S, S, 30, nr, 3)
    rgb = np.dstack([58 + 20 * tarp, 70 + 22 * tarp, 54 + 18 * tarp])
    put(15, Image.fromarray(np.dstack([rgb, np.full((S, S), 255)]).astype(np.uint8), "RGBA"))
    atlas.save(OUT / "decals.png")


def make_notices(rng):
    S = 512
    atlas = Image.new("RGBA", (S * 4, S * 4), (0, 0, 0, 0))

    def put(i, img):
        atlas.paste(img, ((i % 4) * S, (i // 4) * S))

    def board(lines, bg, fg, sizes, stripe=None, fnt=F_BOLD, wear=0.35, seed=0):
        im = Image.new("RGB", (S, S), bg)
        d = ImageDraw.Draw(im)
        if stripe:
            for k in range(-S, S * 2, 60):
                d.polygon([(k, 0), (k + 30, 0), (k + 30 - S // 5, S // 5), (k - S // 5, S // 5)], fill=stripe)
                d.polygon([(k, S - S // 5), (k + 30, S - S // 5), (k + 30 - S // 5, S), (k - S // 5, S)], fill=stripe)
        y = S // 2 - sum(sizes) * 0.62
        for t, sz in zip(lines, sizes):
            f = fit_font(d, t, fnt, S - 40, sz)
            d.text((S // 2, y + sz * 0.6), t, fill=fg, font=f, anchor="mm")
            y += sz * 1.25
        a = np.asarray(im, np.float32)
        n = noise(S, S, 24, np.random.default_rng(seed))
        a *= (1 - wear + wear * n)[..., None]
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")

    put(0, board(["QUARANTINE ZONE", "QZ NORTHGATE", "NO ENTRY", "BEYOND THIS POINT"], (214, 176, 40), (20, 20, 20),
                 [56, 64, 70, 40], stripe=(20, 20, 20), fnt=F_COND, seed=1))
    put(1, board(["CHECKPOINT", "3"], (236, 234, 226), (150, 24, 22), [70, 180], fnt=F_COND, seed=2))
    put(2, board(["DECONTAMINATION", "ALL PERSONS", "MUST BE SCREENED"], (232, 232, 228), (30, 60, 140),
                 [44, 38, 38], fnt=F_BOLD, seed=3))
    put(3, board(["CURFEW 18:00", "BY ORDER OF THE", "PORT CALDER", "EMERGENCY AUTHORITY"], (240, 238, 230),
                 (30, 30, 30), [52, 34, 40, 34], fnt=F_SERIF, wear=0.45, seed=4))
    # 4-6 missing posters (handwritten, taped)
    missing = [("HAVE YOU SEEN", "MARGO", "age 7 - yellow coat", "last seen Kessler Ave"),
               ("MISSING", "DAD - TOMAS H.", "we went to the station", "please call"),
               ("PLEASE", "my mother RUTH", "she was at the clinic", "on Kessler")]
    for k, lines in enumerate(missing):
        im = Image.new("RGB", (S, S), (232, 228, 214))
        d = ImageDraw.Draw(im)
        d.text((S // 2, 70), lines[0], fill=(20, 20, 20), font=font(F_BOLD, 48), anchor="mm")
        d.rectangle([140, 120, S - 140, 330], fill=(160, 156, 146), outline=(40, 40, 40), width=3)
        # a faceless silhouette instead of a photograph
        d.ellipse([S // 2 - 40, 150, S // 2 + 40, 236], fill=(90, 88, 84))
        d.rectangle([S // 2 - 70, 236, S // 2 + 70, 330], fill=(90, 88, 84))
        d.text((S // 2, 375), lines[1], fill=(20, 20, 20), font=font(F_HAND, 46), anchor="mm")
        d.text((S // 2, 425), lines[2], fill=(40, 40, 40), font=font(F_HAND, 30), anchor="mm")
        d.text((S // 2, 465), lines[3], fill=(40, 40, 40), font=font(F_HAND, 30), anchor="mm")
        for tx, ty in ((20, 20), (S - 70, 20), (20, S - 50), (S - 70, S - 50)):
            d.rectangle([tx, ty, tx + 50, ty + 26], fill=(200, 196, 170))
        a = np.asarray(im, np.float32)
        n = noise(S, S, 30, np.random.default_rng(40 + k))
        a *= (0.7 + 0.3 * n)[..., None]
        a[..., 2] *= 0.92
        put(4 + k, Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA"))
    # 7-11 graffiti (alpha), spray look
    graffiti = [("NO EVAC", (190, 30, 26)), ("THEY CRY\nBEFORE THEY BITE", (230, 226, 214)),
                ("DON'T GO\nUNDERGROUND?", (40, 40, 40)), ("12 INSIDE\nALL GONE", (200, 40, 30)),
                ("WHO SIGNED IT?", (220, 220, 210))]
    for k, (txt, col) in enumerate(graffiti):
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        f = fit_font(d, txt, F_HAND, S - 40, 92 if "\n" not in txt else 76)
        d.multiline_text((S // 2, S // 2), txt, fill=col + (255,), font=f, anchor="mm", align="center", spacing=10)
        im = im.filter(ImageFilter.GaussianBlur(1.6))
        a = np.asarray(im, np.float32)
        rr = np.random.default_rng(60 + k)
        drips = np.zeros((S, S), np.float32)
        ys, xs = np.nonzero(a[..., 3] > 120)
        for _ in range(16):
            if len(xs) == 0:
                break
            j = rr.integers(0, len(xs))
            L = rr.integers(10, 60)
            drips[ys[j]:min(S, ys[j] + L), xs[j]:xs[j] + 3] = 1
        a[..., 3] = np.maximum(a[..., 3], drips * 200)
        a[..., :3] = np.where(drips[..., None] > 0, np.array(col, np.float32), a[..., :3])
        a[..., 3] *= 0.92
        put(7 + k, Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA"))
    # 12 search mark (X code), 13 red cross (medical), 14 hazard tape, 15 green pharmacy cross
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = (230, 120, 30, 240)
    d.line([(90, 90), (S - 90, S - 90)], fill=col, width=22)
    d.line([(S - 90, 90), (90, S - 90)], fill=col, width=22)
    f = font(F_HAND, 58)
    d.text((S // 2, 120), "9/14", fill=col, font=f, anchor="mm")
    d.text((120, S // 2), "QZ3", fill=col, font=f, anchor="mm")
    d.text((S - 110, S // 2), "0", fill=col, font=f, anchor="mm")
    d.text((S // 2, S - 110), "4†", fill=col, font=f, anchor="mm")
    put(12, im.filter(ImageFilter.GaussianBlur(1.4)))
    im = Image.new("RGBA", (S, S), (240, 240, 236, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([S // 2 - 60, 80, S // 2 + 60, S - 80], fill=(196, 30, 34, 255))
    d.rectangle([80, S // 2 - 60, S - 80, S // 2 + 60], fill=(196, 30, 34, 255))
    put(13, im)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for k in range(-S, S * 2, 64):
        d.polygon([(k, 0), (k + 32, 0), (k + 32 - S, S), (k - S, S)], fill=(20, 20, 20, 255))
    a = np.asarray(im, np.float32)
    a[..., :3] = np.where(a[..., 3:4] > 0, a[..., :3], np.array([226, 190, 30]))
    a[..., 3] = 255
    put(14, Image.fromarray(a.astype(np.uint8), "RGBA"))
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([S // 2 - 70, 60, S // 2 + 70, S - 60], fill=(40, 150, 90, 255))
    d.rectangle([60, S // 2 - 70, S - 60, S // 2 + 70], fill=(40, 150, 90, 255))
    put(15, im)
    atlas.save(OUT / "notices.png")


# =============================================================================== skyline tower, smoke, sky
def make_tower(rng):
    W, H = 512, 1024
    im = Image.new("RGB", (W, H), (60, 64, 70))
    d = ImageDraw.Draw(im)
    nr = np.random.default_rng(3)
    floors = 16
    fh = H // floors
    for f in range(floors):
        y0 = f * fh
        d.rectangle([0, y0, W, y0 + fh // 5], fill=(96, 98, 100))          # concrete spandrel band
        for b in range(8):
            x0 = b * (W // 8) + 3
            g = rng.randint(30, 70)
            k = rng.random()
            col = (g, g + 6, g + 14) if k > 0.25 else ((8, 8, 9) if k > 0.1 else (110, 116, 124))
            d.rectangle([x0, y0 + fh // 5 + 2, x0 + W // 8 - 6, y0 + fh - 2], fill=col)
    a = np.asarray(im, np.float32)
    a *= (0.8 + 0.3 * noise(W, H, 60, nr))[..., None]
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(OUT / "tower.jpg", quality=86)


def make_smoke():
    S = 256
    atlas = np.zeros((S * 4, S * 4, 4), np.float32)
    for i in range(16):
        nr = np.random.default_rng(100 + i)
        n = noise(S, S, 48, nr, 5)
        yy, xx = np.mgrid[0:S, 0:S]
        r = np.sqrt((xx - S / 2) ** 2 + (yy - S / 2) ** 2) / (S / 2)
        al = np.clip((n * 1.2 - r * 0.9) * 1.8, 0, 1) ** 1.3
        g = 70 + 50 * n
        cell = np.dstack([g, g * 0.98, g * 0.96, al * 255])
        atlas[(i // 4) * S:(i // 4 + 1) * S, (i % 4) * S:(i % 4 + 1) * S] = cell
    Image.fromarray(np.clip(atlas, 0, 255).astype(np.uint8), "RGBA").save(OUT / "smoke.png")


def make_sky():
    src = next((HDR / "kloofendal_overcast_puresky").glob("*_tonemapped.jpg"))
    im = Image.open(src).convert("RGB").resize((2048, 1024), Image.LANCZOS)
    a = np.asarray(im, np.float32)
    # colder, flatter grade for the late-autumn city
    lum = a.mean(axis=2, keepdims=True)
    a = lum + (a - lum) * 0.45
    a *= np.array([0.92, 0.96, 1.04])
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(OUT / "sky.jpg", quality=90)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1207)
    plan = json.loads(PLAN.read_text())
    styles = sorted({b["style"] for b in plan["buildings"]} | {"institute", "station"})
    for st in styles:
        facade_atlas(st, rng)
        print("[tex] facade", st, flush=True)
    kinds = make_glass(rng)
    signs = make_signs(plan, rng)
    make_markings()
    make_decals(rng)
    make_notices(rng)
    make_tower(rng)
    make_smoke()
    make_sky()
    (OUT / "atlas.json").write_text(json.dumps(dict(glass=kinds, signs=signs, styles=styles,
                                                    facade_kinds=["reflect", "dark", "curtain", "dark", "curtain",
                                                                  "blinds", "reflect", "curtain", "dark", "broken",
                                                                  "blinds", "broken", "boarded", "burnt", "dark",
                                                                  "curtain"]), indent=1))
    print("[tex] done", OUT)


if __name__ == "__main__":
    main()
