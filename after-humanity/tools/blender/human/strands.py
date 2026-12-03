"""Procedural strand textures for hair cards, eyebrows and eyelashes (Directive 03, Category 1.2).

One RGBA atlas per character (2048 x 2048, straight alpha):

  columns 0..7, rows 0..1   hair-card cells (256 x 1024): root at the top of the cell (texture v = 1),
                            tip at the bottom; each cell is a clump of anti-aliased strands with
                            per-strand colour, length, waviness and tapering
                            cells 0-3 dense (base layer), 4-5 medium, 6 sparse wisps, 7 flyaways
  bottom band (y 2048-...)  not used; brows and lashes live in row 1 cells 6 and 7 (see CELLS)

The colour carries a root-to-tip gradient (darker roots) and the alpha is the strand coverage, so the
runtime alpha test (u_alpha_cutoff) cuts individual strands out of the card.
Everything is generated from a seed; no external textures.
"""
from __future__ import annotations

import numpy as np

ATLAS = 2048
CELL_W, CELL_H = 256, 1024
# name -> (column, row, kind)
CELLS = {
    "dense0": (0, 0, "dense"), "dense1": (1, 0, "dense"), "dense2": (2, 0, "dense"), "dense3": (3, 0, "dense"),
    "mid0": (4, 0, "mid"), "mid1": (5, 0, "mid"), "wisp0": (6, 0, "wisp"), "fly0": (7, 0, "fly"),
    "dense4": (0, 1, "dense"), "dense5": (1, 1, "dense"), "mid2": (2, 1, "mid"), "mid3": (3, 1, "mid"),
    "wisp1": (4, 1, "wisp"), "wisp2": (5, 1, "wisp"), "brow": (6, 1, "brow"), "lash": (7, 1, "lash"),
}
KIND_PARAMS = {
    #        strands, width px (at 2x), min length, alpha, wave amp px, spread
    "dense": (260, 2.2, 0.70, 0.95, 5.0, 1.00),
    "mid": (150, 2.0, 0.55, 0.92, 7.0, 0.85),
    "wisp": (55, 1.8, 0.40, 0.88, 10.0, 0.70),
    "fly": (18, 1.6, 0.25, 0.80, 16.0, 0.90),
}


def uv_rect(name):
    """(u0, v0, u1, v1) of a cell in glTF/Blender UV space (v up)."""
    c, r, _ = CELLS[name]
    u0, u1 = c * CELL_W / ATLAS, (c + 1) * CELL_W / ATLAS
    v1 = 1.0 - r * CELL_H / ATLAS
    v0 = v1 - CELL_H / ATLAS
    pad_u = 2.0 / ATLAS
    return u0 + pad_u, v0 + 2.0 / ATLAS, u1 - pad_u, v1 - 2.0 / ATLAS


def _composite(dst_c, dst_a, mask, col):
    a = mask[..., None]
    dst_c[:] = dst_c * (1 - a) + col[None, None] * a
    dst_a[:] = dst_a + mask * (1 - dst_a)


def _hair_cell(rng, kind, base, root_dark, tip_light, grey=0.0):
    import cv2
    n, wpx, lmin, alpha, wave, spread = KIND_PARAMS[kind]
    S = 2
    W, H = CELL_W * S, CELL_H * S
    col = np.zeros((H, W, 3), np.float32)
    acc = np.zeros((H, W), np.float32)
    groups = 24                     # strand groups with their own tone: individual strands read apart
    for g in range(groups):
        mask = np.zeros((H, W), np.uint8)
        polys = []
        for _ in range(max(1, n // groups)):
            x0 = W * 0.5 + (rng.random() - 0.5) * W * 0.92 * spread
            length = H * (lmin + (1 - lmin) * rng.random() ** 0.7)
            lean = (rng.random() - 0.5) * W * 0.35 * spread
            ph, fr = rng.random() * 6.28, 1.2 + rng.random() * 2.5
            amp = wave * S * (0.4 + rng.random())
            ys = np.linspace(0, length, 24)
            t = ys / H
            xs = x0 + lean * t ** 1.5 + amp * np.sin(ph + fr * 6.28 * t) * t
            if kind == "fly":
                xs += (rng.random() - 0.5) * W * 0.8 * t ** 2
            polys.append(np.stack([xs, ys + 2], 1).astype(np.int32))
        th = max(1, int(round(wpx * S * (0.7 + 0.6 * rng.random()) / 2)))
        cv2.polylines(mask, polys, False, 255, th, cv2.LINE_AA)
        m = mask.astype(np.float32) / 255.0
        # taper: tips fade, roots fully opaque
        yy = np.linspace(0, 1, H)[:, None]
        m *= alpha * np.clip(1.15 - yy ** 3 * 0.55, 0, 1)
        # per-group colour: root-dark to tip-light gradient + jitter
        v = rng.normal(0, 0.15) + rng.normal(0, 0.025, 3)   # mostly value, a little hue
        c0 = np.clip(base * (root_dark + v), 0, 1)
        c1 = np.clip(base * (tip_light + v), 0, 1)
        if grey > 0 and rng.random() < grey:
            c0 = c1 = np.array([0.55, 0.54, 0.52]) * (0.8 + 0.4 * rng.random())
        grad = c0[None] * (1 - yy) + c1[None] * yy        # (H,1,3) broadcast over x
        a = m[..., None]
        col = col * (1 - a) + grad[:, None, :].reshape(H, 1, 3) * a
        acc = acc + m * (1 - acc)
    col = cv2.resize(col, (CELL_W, CELL_H), interpolation=cv2.INTER_AREA)
    acc = cv2.resize(acc, (CELL_W, CELL_H), interpolation=cv2.INTER_AREA)
    return col, acc


def _brow_cell(rng, base):
    """Short tapered hairs, each one a separate tiny card in game; cell holds 8 variants side by side."""
    import cv2
    S = 2
    W, H = CELL_W * S, CELL_H * S
    col = np.zeros((H, W, 3), np.float32)
    acc = np.zeros((H, W), np.float32)
    for k in range(8):                    # 8 sub-cells of 32 x 1024 px
        mask = np.zeros((H, W), np.uint8)
        polys = []
        cx = (k + 0.5) * W / 8
        for _ in range(5):
            x0 = cx + (rng.random() - 0.5) * W / 8 * 0.5
            ys = np.linspace(0, H * (0.6 + 0.4 * rng.random()), 16)
            xs = x0 + (rng.random() - 0.5) * 18 * (ys / H) ** 2
            polys.append(np.stack([xs, ys], 1).astype(np.int32))
        cv2.polylines(mask, polys, False, 255, 3, cv2.LINE_AA)
        m = mask.astype(np.float32) / 255.0
        yy = np.linspace(0, 1, H)[:, None]
        m *= np.clip(1.05 - yy ** 2, 0, 1)
        c = np.clip(base * (0.8 + rng.normal(0, 0.08)), 0, 1)
        a = m[..., None]
        col = col * (1 - a) + c[None, None] * a
        acc = acc + m * (1 - acc)
    col = cv2.resize(col, (CELL_W, CELL_H), interpolation=cv2.INTER_AREA)
    acc = cv2.resize(acc, (CELL_W, CELL_H), interpolation=cv2.INTER_AREA)
    return col, acc


def _lash_cell(rng, base):
    """Eyelash ribbon texture, laid out SIDEWAYS: texture u = root (left, u0) -> tip (right, u1),
    texture v = position along the lid margin (cell height).  Curved, tapered lashes with gaps,
    longer towards the outer half of the lid."""
    import cv2
    S = 2
    W, H = CELL_W * S, CELL_H * S
    col = np.zeros((H, W, 3), np.float32)
    mask = np.zeros((H, W), np.uint8)
    polys = []
    n = 90
    for i in range(n):
        y0 = (i + rng.random() * 0.8) / n * H
        along = y0 / H
        mid = 1.0 - abs(along - 0.6) * 1.3
        length = W * (0.45 + 0.5 * mid) * (0.75 + 0.3 * rng.random())
        xs = np.linspace(0, length, 14)
        t = xs / max(length, 1)
        ys = y0 + (along - 0.45) * 160 * t ** 1.6 + (rng.random() - 0.5) * 40 * t
        polys.append(np.stack([xs, ys], 1).astype(np.int32))
    # tapered: thick at the root, fine at the tip (a constant width reads as black blocks in close-up)
    for pl in polys:
        for k in range(len(pl) - 1):
            th = max(1, int(round(4.0 * (1.0 - k / (len(pl) - 1)) ** 0.8)))
            cv2.line(mask, tuple(int(x) for x in pl[k]), tuple(int(x) for x in pl[k + 1]), 255, th, cv2.LINE_AA)
    m = mask.astype(np.float32) / 255.0
    xx = np.linspace(0, 1, W)[None, :]
    m *= np.clip(1.1 - xx ** 1.5, 0, 1)
    col[:] = np.clip(base, 0, 1)[None, None]
    col = cv2.resize(col, (CELL_W, CELL_H), interpolation=cv2.INTER_AREA)
    acc = cv2.resize(m, (CELL_W, CELL_H), interpolation=cv2.INTER_AREA)
    return col, acc


def build_atlas(hair_rgb, brow_rgb, lash_rgb=(0.035, 0.028, 0.024), seed=1, grey=0.0):
    """Returns (ATLAS, ATLAS, 4) float32 RGBA, top row first (straight alpha, colour dilated under alpha=0)."""
    import cv2
    rng = np.random.default_rng(seed)
    base = np.array(hair_rgb, np.float32)
    rgba = np.zeros((ATLAS, ATLAS, 4), np.float32)
    for name, (c, r, kind) in CELLS.items():
        if kind == "brow":
            col, a = _brow_cell(rng, np.array(brow_rgb, np.float32))
        elif kind == "lash":
            col, a = _lash_cell(rng, np.array(lash_rgb, np.float32))
        else:
            col, a = _hair_cell(rng, kind, base, 0.55, 1.25, grey)
        # un-premultiply (colour was composited over black)
        col = col / np.maximum(a[..., None], 1e-3)
        y0, x0 = r * CELL_H, c * CELL_W
        rgba[y0:y0 + CELL_H, x0:x0 + CELL_W, :3] = np.clip(col, 0, 1)
        rgba[y0:y0 + CELL_H, x0:x0 + CELL_W, 3] = np.clip(a, 0, 1)
    # bleed colour into transparent texels (avoid dark fringes when filtering)
    a = rgba[..., 3]
    known = (a > 0.02).astype(np.float32)
    c = rgba[..., :3] * known[..., None]
    for _ in range(6):
        blur = cv2.blur(c, (9, 9))
        wk = cv2.blur(known, (9, 9))
        fill = blur / np.maximum(wk[..., None], 1e-4)
        c = np.where(known[..., None] > 0, c, fill)
        known = np.maximum(known, (wk > 0).astype(np.float32))
    rgba[..., :3] = np.where((a > 0.02)[..., None], rgba[..., :3], np.clip(c, 0, 1))
    return rgba
