#!/usr/bin/env python3
"""Back-lit curtain textures for lit windows (luminance only; the engine multiplies by lamp colour/intensity).

    python3 -I tools/street/make_curtain_tex.py

Thick lined curtains transmit little light: the visible pattern is the fold structure (fabric thinner where it
stretches over a fold crest -> more transmission), the hem/pocket at the top (opaque), a brighter seam where the two
panels meet (gap), and a lamp-side gradient (one lamp in the room, not a uniformly glowing panel).
Writes content/game/street/curtain_{closed,gap}.png (gamma-encoded 8-bit, 256x384).
"""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
W, H = 256, 384


def make(gap_px, seed, lamp_x):
    r = np.random.default_rng(seed)
    x = np.linspace(0, 1, W)[None, :].repeat(H, 0)
    y = np.linspace(0, 1, H)[:, None].repeat(W, 1)
    folds = np.zeros_like(x)
    for f, a in ((9, 0.5), (17, 0.25), (31, 0.12)):
        ph = r.uniform(0, 6.28)
        folds += a * np.sin(2 * np.pi * f * (x + 0.012 * np.sin(y * 6 + ph)) + ph)
    trans = 0.10 + 0.05 * folds                                     # thick lined fabric: ~10 % transmission
    trans *= 0.75 + 0.25 * y                                        # folds spread at the bottom: more light
    lamp = np.exp(-((x - lamp_x) ** 2) / 0.18) * np.exp(-((y - 0.55) ** 2) / 0.6)
    img = trans * (0.35 + 0.9 * lamp)
    c = W // 2 + r.integers(-10, 10)
    if gap_px:
        g = np.abs(np.arange(W) - c)[None, :].repeat(H, 0)
        img = np.where(g < gap_px, 0.55 + 0.45 * lamp, img)        # the room seen through the gap
        img = np.where((g >= gap_px) & (g < gap_px + 4), img * 1.6, img)  # light wrapping the panel edges
    img[: int(H * 0.06)] *= 0.08                                    # header/rod pocket: opaque
    img = np.clip(img, 0, 1) ** (1 / 2.2)
    return Image.fromarray((img * 255).astype(np.uint8)).convert("RGB")


if __name__ == "__main__":
    out = ROOT / "content/game/street"
    make(0, 3, 0.3).save(out / "curtain_closed.png")
    make(5, 4, 0.7).save(out / "curtain_gap.png")
    print('@@JSON@@{"ok": true}')
