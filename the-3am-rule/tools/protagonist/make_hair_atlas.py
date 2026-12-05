#!/usr/bin/env python3
"""Hair-card strand atlas (original, procedural): content/textures/hair_cards/{basecolor,normal}.png

    python3 -I tools/protagonist/make_hair_atlas.py

8 columns x 1 row, each column one card (u across the card, v from root v=0 at the bottom to tip v=1 at the top).
Each card is a clump of 40-90 tapered strands with slight wave and drift. Strands are dense at the root and thin out
toward the tip (fewer strands reach full length), so the card silhouette tapers like a real lock. Alpha carries
coverage (used with glTF alphaMode MASK); colour is a dark brown with per-strand melanin variation, darker roots
and slightly lighter, sun-faded tips. The normal map gives each strand a cylindrical cross-section across the card.
Drawn at 2x and box-filtered down, so strand edges are anti-aliased.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
COLS, CW, H, SS = 8, 128, 1024, 2


def main():
    rng = np.random.default_rng(7)
    W = COLS * CW
    col = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    nrm = Image.new("RGB", (W * SS, H * SS), (128, 128, 255))
    dc, dn = ImageDraw.Draw(col), ImageDraw.Draw(nrm)
    base = np.array([84, 60, 43], float)               # sRGB dark brown, matched to the scalp paint
    for c in range(COLS):
        x0, x1 = c * CW * SS, (c + 1) * CW * SS
        n = int(rng.integers(40, 90))
        for s in range(n):
            reach = rng.uniform(0.55, 1.0) ** 0.6       # most strands reach far, some stop short (taper)
            u = rng.normal(0.5, 0.17)
            if not 0.06 < u < 0.94:
                continue
            amp, freq, ph = rng.uniform(0.002, 0.012), rng.uniform(1.0, 3.0), rng.uniform(0, 6.28)
            drift = rng.normal(0, 0.05)
            w = rng.uniform(1.4, 2.6) * SS
            tone = base * rng.uniform(0.7, 1.35)
            pts = []
            for k in range(41):
                t = k / 40 * reach
                uu = u + drift * t * t + amp * np.sin(freq * 6.28 * t + ph)
                pts.append((x0 + uu * (x1 - x0), (1 - t) * H * SS))
            for k in range(40):
                t = k / 40 * reach
                tip = t / max(reach, 1e-3)
                width = max(1, int(round(w * (1 - 0.75 * tip))))
                shade = tone * (0.72 + 0.45 * t)       # dark roots, lighter tips
                a = int(255 * min(1.0, 0.25 + 4.0 * t) * (1 - 0.35 * tip))   # soft root so the card base never shows
                dc.line([pts[k], pts[k + 1]], fill=(*np.clip(shade, 0, 255).astype(int), a), width=width)
                dx = pts[k + 1][0] - pts[k][0]
                dn.line([pts[k], pts[k + 1]], fill=(int(128 + 60 * np.clip(dx / 6, -1, 1)), 128, 230), width=width)
    out = ROOT / "content/textures/hair_cards"
    out.mkdir(parents=True, exist_ok=True)
    col.resize((W, H), Image.BOX).save(out / "basecolor.png")
    nrm.resize((W, H), Image.BOX).save(out / "normal.png")
    # occlusion (glTF occlusionTexture, R): roots sit under the hair above them and get little sky light; tips are
    # open. Without it the image-based specular off bright sky turns dark-brown cards silver in-engine (measured).
    v = 1.0 - (np.arange(H) + 0.5) / H                    # PNG row 0 is the tip (v = 1)
    occ = (255 * (0.15 + 0.75 * v ** 0.7)).astype(np.uint8)
    # packed ORM (R occlusion, G roughness 0.42, B metallic 0): simplepbr reads occlusion only from the R channel of
    # the metallic-roughness texture, so a separate occlusion map is ignored in-engine
    orm = np.zeros((H, 8, 3), np.uint8)
    orm[..., 0] = occ[:, None]
    orm[..., 1] = int(round(0.42 * 255))
    Image.fromarray(orm).save(out / "orm.png")
    a = np.array(col.resize((W, H), Image.BOX))[..., 3]
    print('@@JSON@@{"ok": true, "size": [%d, %d], "coverage": %.3f}' % (W, H, (a > 100).mean()))


if __name__ == "__main__":
    main()
