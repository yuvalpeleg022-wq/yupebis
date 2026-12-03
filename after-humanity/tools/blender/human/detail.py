#!/usr/bin/env python3
"""Texture composition and detail maps for the Category 1.2 characters (Directive 03).

Head (4096, D03 head UV layout), from the 8K head-scan bakes (tools/blender/human/headscan.py):
  albedo   tight/wide bake composite, misses inpainted, eyeball colour removed from the lid skin,
           lid linings and mouth interior repainted, slight sharpening
  normal   baked scan normals (tangent space) + procedural pores and fine wrinkles (UDN blend)
  orm      R = subsurface mask (skin 1, scalp hair 0.3), G = roughness (T-zone, lips, sweat zones),
           B = metallic (0)
Body (2048, MakeHuman UV layout), from the Category 1.1 body albedo:
  albedo   skin re-toned to the new face, fingernails, clothing weave shading
  normal   fabric weave + folds + hem seams on clothing; pores, knuckle creases, nail plates on skin
  orm      R = skin mask, G = roughness (cloth 0.85, skin 0.55, nails 0.3), B = 0

Everything is procedural or derived from the character's own scans (no external textures).

    python3 -I tools/blender/human/detail.py --char daniel
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_human as BH  # noqa: E402

TEX = BH.TEX_DIR
SHOTS = BH.ROOT / "media" / "screenshots" / "d03_build"
T0 = time.time()


def log(*a):
    print(f"[detail {time.time() - T0:6.1f}s]", *a, flush=True)


# ------------------------------------------------------------------ rasterisation in UV space
def loop_starts(faces):
    n = np.array([len(f) for f in faces])
    return np.concatenate([[0], np.cumsum(n)[:-1]])


def raster(faces, uv, starts, vals, size, sel):
    """Interpolate per-vertex values `vals` (n, k) over the UV triangles of faces `sel`.
    Returns (size, size, k) float32 (top row first) and a coverage mask."""
    k = vals.shape[1]
    out = np.zeros((size, size, k), np.float32)
    cov = np.zeros((size, size), bool)
    for fi in sel:
        f = faces[fi]
        L = uv[starts[fi]:starts[fi] + len(f)]
        P = np.stack([L[:, 0] * size - 0.5, (1 - L[:, 1]) * size - 0.5], 1)
        for a, b, c in ((0, 1, 2), (0, 2, 3)) if len(f) == 4 else ((0, 1, 2),):
            t = P[[a, b, c]]
            x0, y0 = np.floor(t.min(0)).astype(int)
            x1, y1 = np.ceil(t.max(0)).astype(int) + 1
            x0, y0 = max(x0, 0), max(y0, 0)
            x1, y1 = min(x1, size), min(y1, size)
            if x1 <= x0 or y1 <= y0:
                continue
            ys, xs = np.mgrid[y0:y1, x0:x1]
            v0, v1 = t[1] - t[0], t[2] - t[0]
            den = v0[0] * v1[1] - v1[0] * v0[1]
            if abs(den) < 1e-12:
                continue
            px, py = xs - t[0, 0], ys - t[0, 1]
            w1 = (px * v1[1] - v1[0] * py) / den
            w2 = (v0[0] * py - px * v0[1]) / den
            w0 = 1 - w1 - w2
            m = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
            if not m.any():
                continue
            vv = vals[[f[a], f[b], f[c]]]
            val = w0[..., None] * vv[0] + w1[..., None] * vv[1] + w2[..., None] * vv[2]
            out[y0:y1, x0:x1][m] = val[m]
            cov[y0:y1, x0:x1][m] = True
    return out, cov


def vertex_normals(V, faces):
    N = np.zeros_like(V)
    for f in faces:
        p = V[list(f)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if len(f) == 4:
            n += np.cross(p[2] - p[0], p[3] - p[0])
        N[list(f)] += n
    return N / (np.linalg.norm(N, axis=1, keepdims=True) + 1e-12)


def gauss(P, c, sigma):
    if c is None or np.isnan(c).any():
        return np.zeros(P.shape[:-1], np.float32)
    d2 = ((P - np.asarray(c)[None, None]) ** 2).sum(-1)
    return np.exp(-d2 / (2 * sigma * sigma)).astype(np.float32)


def seg_dist(P, a, b):
    a, b = np.asarray(a), np.asarray(b)
    ab = b - a
    t = np.clip(((P - a) * ab).sum(-1) / max((ab * ab).sum(), 1e-12), 0, 1)
    return np.linalg.norm(P - (a + t[..., None] * ab), axis=-1)


def height_to_normal(h, strength):
    """Tangent-space normal (x = +u, y = +v) from a height map with top-row-first storage."""
    import cv2
    gx = cv2.Sobel(h, cv2.CV_32F, 1, 0, ksize=3) / 8.0
    gy = -cv2.Sobel(h, cv2.CV_32F, 0, 1, ksize=3) / 8.0       # rows go down, v goes up
    n = np.stack([-gx * strength, -gy * strength, np.ones_like(h)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def udn(base, detail):
    n = np.concatenate([base[..., :2] + detail[..., :2], base[..., 2:3]], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def pores(size, rng, scale=1.0):
    """Band-passed noise with sparse dimples (pores) + fine grain; ~0 mean, ~1 std."""
    import cv2
    n = rng.normal(0, 1, (size, size)).astype(np.float32)
    s1, s2 = 0.9 * scale, 2.6 * scale
    dog = cv2.GaussianBlur(n, (0, 0), s1) - cv2.GaussianBlur(n, (0, 0), s2)
    dog /= dog.std() + 1e-6
    dimples = -np.clip(-dog - 1.4, 0, None) * 1.6            # pits
    grain = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 0.6 * scale)
    h = dimples + 0.35 * grain / (grain.std() + 1e-6) + 0.25 * dog
    return (h - h.mean()) / (h.std() + 1e-6)


def to_u8(x):
    return np.clip(x * 255 + 0.5, 0, 255).astype(np.uint8)


def save_rgb(path, rgb01):
    import cv2
    cv2.imwrite(str(path), cv2.cvtColor(to_u8(rgb01), cv2.COLOR_RGB2BGR))


def save_normal(path, n):
    save_rgb(path, n * 0.5 + 0.5)


# ------------------------------------------------------------------ head
def compose_head(name, cfg, M, fit, rep):
    import cv2
    g = np.load(TEX / f"{name}_d03_uvgeom.npz")
    d = np.load(TEX / f"{name}_d03_bakes.npz")
    faces = M.body_faces
    uv = g["uv"]
    starts = loop_starts(faces)
    head_face = g["head_face"]
    size = d["tight_c"].shape[0]
    G = fit["G3"][:13380]
    sel = np.where(head_face)[0]
    lo = 1024
    P, cov = raster(faces, uv, starts, G, lo, sel)
    P = cv2.resize(P, (size, size), interpolation=cv2.INTER_LINEAR)
    cov = cv2.resize(cov.astype(np.uint8), (size, size), interpolation=cv2.INTER_NEAREST) > 0
    names = list(fit["names"])
    W = fit["W"][:13380].astype(np.float32)
    col = {nm: i for i, nm in enumerate(names)}
    lids = W[:, [i for nm, i in col.items() if nm.startswith(("orbicularis", "eye."))]].sum(1)

    def face_mask(sel_faces, dil=0):
        m = np.zeros((size, size), np.uint8)
        polys = []
        for fi in sel_faces:
            L = uv[starts[fi]:starts[fi] + len(faces[fi])]
            polys.append(np.stack([L[:, 0] * size, (1 - L[:, 1]) * size], 1).astype(np.int32))
        if polys:
            cv2.fillPoly(m, polys, 255)
        if dil:
            m = cv2.dilate(m, np.ones((dil, dil), np.uint8))
        return m > 0
    island = face_mask(sel)
    VT = M.base.VT
    lid_isl = [i for i in sel if np.all(VT[np.array(M.body_fuv[i])][:, 0] < 0.17)]
    lining = face_mask(lid_isl, 5)
    lid_skin = face_mask([i for i in sel if lids[faces[i]].min() > 0.55 and i not in set(lid_isl)], 3)
    mouth = face_mask([i for i in sel if M.mouth_faces[i]], 5)

    # ---- albedo
    tc, wc = d["tight_c"], d["wide_c"]
    ta, wa = tc[..., 3] > 127, wc[..., 3] > 127
    alb = np.where(ta[..., None], tc[..., :3], np.where(wa[..., None], wc[..., :3], 0)).astype(np.uint8)
    miss = island & ~ta & ~wa
    rep["head_bake_coverage_tight"] = round(float((island & ta).sum() / island.sum()), 3)
    rep["head_bake_coverage_any"] = round(float((island & (ta | wa)).sum() / island.sum()), 3)
    hsv = cv2.cvtColor(alb, cv2.COLOR_RGB2HSV).astype(np.float32)
    # eyeball colour baked onto the lid skin (bright, unsaturated) -> remove
    sclera = lid_skin & (hsv[..., 2] > 150) & (hsv[..., 1] < 70)
    sclera = cv2.dilate(sclera.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    skin_px = alb[island & ~lining & ~mouth & ~miss & (hsv[..., 2] > 60)]
    tone = np.median(skin_px, 0)
    lid_tone = np.median(alb[lid_skin & ~sclera & ~miss], 0) if (lid_skin & ~sclera & ~miss).any() else tone
    rng = np.random.default_rng(11)
    nz = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 6)
    lin_col = np.clip(lid_tone * np.array([1.0, 0.78, 0.78]) * 0.82, 0, 255)
    fill = np.clip(lin_col[None, None] * (1 + 0.05 * nz[..., None]), 0, 255).astype(np.uint8)
    alb[lining] = fill[lining]
    mouth_col = np.array([92, 30, 38], np.float32)
    alb[mouth] = np.clip(mouth_col[None, None] * (1 + 0.08 * nz[..., None]), 0, 255).astype(np.uint8)[mouth]
    holes = ((miss | sclera) & ~lining & ~mouth).astype(np.uint8) * 255
    alb = cv2.inpaint(alb, holes, 7, cv2.INPAINT_TELEA)
    rep["lid_sclera_texels_removed"] = int(sclera.sum())
    # mild sharpening (bake filtering softens the scan texture)
    blur = cv2.GaussianBlur(alb.astype(np.float32), (0, 0), 1.6)
    alb = np.clip(alb + 0.45 * (alb - blur), 0, 255).astype(np.uint8)
    alb = BH.pushpull_pad(alb, island.astype(np.uint8) * 255)
    hsv = cv2.cvtColor(alb, cv2.COLOR_RGB2HSV).astype(np.float32)

    # ---- landmarks (scan landmarks after the refit similarity) for regional maps
    lm = fit.get("lm3d")
    L = (lambda i: lm[i] if lm is not None and i < len(lm) and not np.isnan(lm[i]).any() else None)
    nose = gauss(P, L(1), 0.016) + 0.7 * gauss(P, L(6), 0.012)
    forehead = gauss(P, L(151), 0.03) + 0.6 * gauss(P, L(10), 0.025)
    cheeks = gauss(P, L(50), 0.024) + gauss(P, L(280), 0.024)
    chin = gauss(P, L(152), 0.02)
    lipm = np.zeros((size, size), np.float32)
    if L(61) is not None and L(291) is not None:
        for a, b in ((61, 0), (0, 291), (61, 17), (17, 291)):
            if L(a) is not None and L(b) is not None:
                lipm = np.maximum(lipm, np.exp(-(seg_dist(P, L(a), L(b)) / 0.0045) ** 2))
    eyes = gauss(P, L(468), 0.014) + gauss(P, L(473), 0.014)
    scalp_hair = island & (hsv[..., 2] < 95) & (P[..., 2] > (L(10)[2] - 0.015 if L(10) is not None else 9))

    # ---- nose tip: the scan's flushed, glossy-looking tip reads as swollen in game -> pull it toward the face tone
    if cfg.get("nose_desat", 0.0) > 0 and L(1) is not None:
        k = (np.clip(gauss(P, L(1), 0.012) + 0.6 * gauss(P, L(4), 0.01), 0, 1) * cfg["nose_desat"] * island)[..., None]
        face_tone = tone.astype(np.float32)[None, None]
        a32 = alb.astype(np.float32)
        lum_r = a32.mean(-1, keepdims=True) / max(float(face_tone.mean()), 1.0)
        alb = np.clip(a32 * (1 - k) + face_tone * lum_r * k, 0, 255).astype(np.uint8)

    # ---- stray scan hair strands painted across the forehead / temples (thin, dark, unsaturated lines above
    # the brows, outside the solid scalp-hair region) -> inpaint them; wounds (saturated red) are kept
    if L(105) is not None and L(334) is not None:
        lum = cv2.cvtColor(alb, cv2.COLOR_RGB2GRAY)
        ks = int(17 * size / 4096) | 1
        bh = cv2.morphologyEx(lum, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ks, ks)))
        brow_z = 0.5 * (L(105)[2] + L(334)[2])
        brows = sum(gauss(P, L(i), 0.011) for i in (70, 63, 105, 66, 107, 300, 293, 334, 296, 336) if L(i) is not None)
        ko = int(25 * size / 4096) | 1
        scalp_solid = cv2.morphologyEx(scalp_hair.astype(np.uint8), cv2.MORPH_OPEN,
                                       cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ko, ko))) > 0
        strands = island & (P[..., 2] > brow_z + 0.006) & ~scalp_solid & ~lining & (bh > 30) & \
            (hsv[..., 1] < 110) & (brows < 0.25)
        strands = cv2.dilate(strands.astype(np.uint8), np.ones((5, 5), np.uint8))
        alb = cv2.inpaint(alb, strands * 255, 6, cv2.INPAINT_TELEA)
        scalp_hair = scalp_hair & ~(strands > 0)
        rep["forehead_strand_texels_removed"] = int(strands.sum())

    # ---- nape: the scan's hair (and its background) baked onto the neck below the hair cards -> skin
    if cfg.get("nape_clean", 0.0) > 0 and L(234) is not None and L(454) is not None:
        ear_z = 0.5 * (L(234)[2] + L(454)[2])
        ear_y = 0.5 * (L(234)[1] + L(454)[1])
        nape = island & (P[..., 2] < ear_z - cfg["nape_clean"]) & (P[..., 1] < ear_y + 0.01) & \
            ((hsv[..., 2] < 100) | (hsv[..., 1] < 25) & (hsv[..., 2] > 200))
        nape = cv2.dilate(nape.astype(np.uint8), np.ones((9, 9), np.uint8))
        nz_n = cv2.GaussianBlur(np.random.default_rng(8).normal(0, 1, alb.shape[:2]).astype(np.float32), (0, 0), 16)
        fill = tone.astype(np.float32)[None, None] * (1 + 0.05 * nz_n / (nz_n.std() + 1e-6))[..., None]
        k = cv2.GaussianBlur(nape.astype(np.float32), (0, 0), 4)[..., None]
        alb = np.clip(alb.astype(np.float32) * (1 - k) + fill * k, 0, 255).astype(np.uint8)
        rep["nape_texels_cleaned"] = int(nape.sum())

    # ---- normal: scan bake (face only) + pores + fine wrinkles
    tn, wn = d["tight_n"].astype(np.float32) / 65535, d["wide_n"].astype(np.float32) / 65535
    nb = np.where((tn[..., 3] > 0.5)[..., None], tn[..., :3], np.where((wn[..., 3] > 0.5)[..., None], wn[..., :3],
                                                                         np.array([0.5, 0.5, 1.0])))
    nb = nb * 2 - 1
    nb[lining | mouth | ~island] = (0, 0, 1)
    nb /= np.linalg.norm(nb, axis=-1, keepdims=True)
    # the AI scan's surface is only trustworthy on the face itself: off the face (neck, scalp, behind the ears)
    # its normals carry mesh noise and baked hair geometry -> fade to flat there, and soften the triangle noise
    if lm is not None:
        from scipy.spatial import cKDTree
        lmv = lm[~np.isnan(lm).any(1)]
        Plo = cv2.resize(P, (512, 512), interpolation=cv2.INTER_AREA).reshape(-1, 3)
        dl, _ = cKDTree(lmv).query(Plo)
        fw = np.clip(1.0 - (dl.reshape(512, 512) - 0.006) / 0.012, 0, 1).astype(np.float32)
        fw = cv2.resize(cv2.GaussianBlur(fw, (0, 0), 4), (size, size), interpolation=cv2.INTER_LINEAR)
    else:
        fw = np.ones((size, size), np.float32)
    nbs = cv2.GaussianBlur(nb.astype(np.float32), (0, 0), 1.4 * size / 4096)
    # nasal sidewalls: the scan nose is baked at grazing angles there, which leaves stretched vertical ridges that
    # light up as a white specular streak -> heavier blur and less weight on the sidewalls and the bridge
    side = np.clip(gauss(P, L(196), 0.011) + gauss(P, L(419), 0.011) + 0.8 * gauss(P, L(6), 0.010)
                   + 0.6 * gauss(P, L(197), 0.010), 0, 1)[..., None]
    nbb = cv2.GaussianBlur(nb.astype(np.float32), (0, 0), 7.0 * size / 4096)
    nbs = nbs * (1 - side) + nbb * side
    k_scan = (fw * cfg.get("scan_normal_gain", 0.75))[..., None] * (1 - 0.55 * side)
    xy = nbs[..., :2] * k_scan
    # soft tilt clamp (~19 deg): large scan-vs-head deviations are geometry differences, not skin relief
    tmax = 0.34
    mag = np.linalg.norm(xy, axis=-1, keepdims=True)
    xy = xy * (tmax * np.tanh(mag / tmax) / np.maximum(mag, 1e-6))
    nb = np.concatenate([xy, np.ones_like(nbs[..., 2:3])], -1)
    nb /= np.linalg.norm(nb, axis=-1, keepdims=True)
    rep["scan_normal_face_fraction"] = round(float((fw[island] > 0.5).mean()), 3)
    pore_w = np.clip(0.55 + 0.45 * nose + 0.5 * cheeks + 0.45 * forehead + 0.3 * chin - 0.9 * lipm - 0.6 * eyes, 0.08, 1.6)
    pore_w[scalp_hair] *= 0.3
    # nasal sidewalls: the UV layout is stretched there, so procedural pores turn into vertical streaks that catch the
    # key light as a pale smear -> almost no pore relief on the sidewalls
    side_k = np.clip(gauss(P, L(196), 0.011) + gauss(P, L(419), 0.011) + 0.8 * gauss(P, L(6), 0.010)
                     + 0.6 * gauss(P, L(197), 0.010), 0, 1)
    pore_w *= 1.0 - 0.85 * side_k
    h = pores(size, np.random.default_rng(3), scale=size / 4096) * pore_w
    # fine wrinkles: forehead lines (broken), crow's feet, lip lines
    age = cfg.get("skin_age", 0.5)
    if L(151) is not None:
        band = np.sin(2 * np.pi * (P[..., 2] - L(151)[2]) / 0.0065)
        brk = cv2.GaussianBlur(np.random.default_rng(5).random((size, size)).astype(np.float32), (0, 0), 40)
        brk = np.clip((brk - brk.mean()) / (brk.std() + 1e-6) * 0.8 + 0.3, 0, 1)
        h += -1.1 * age * np.clip(band - 0.7, 0, None) * forehead * brk
    for corner in (33, 263):
        c = L(corner)
        if c is None:
            continue
        rel = P - c
        ang = np.arctan2(rel[..., 2], np.abs(rel[..., 0]) + 1e-6)
        r = np.linalg.norm(rel, axis=-1)
        rays = np.clip(np.sin(ang * 14) - 0.7, 0, None)
        h += -2.2 * age * rays * np.exp(-((r - 0.012) / 0.007) ** 2) * (np.abs(rel[..., 1]) < 0.02)
    lines = np.clip(np.sin((P[..., 0]) / 0.0016 * np.pi) - 0.75, 0, None)
    h += -0.8 * age * lines * lipm
    nd = height_to_normal(h.astype(np.float32), strength=cfg.get("pore_strength", 0.38))
    nrm = udn(nb, nd)
    nrm[~island] = (0, 0, 1)

    # ---- roughness + SSS mask
    sweat = cfg.get("sweat", 0.0)
    nose_side = np.clip(gauss(P, L(196), 0.011) + gauss(P, L(419), 0.011) + 0.8 * gauss(P, L(6), 0.010), 0, 1)
    rough = 0.63 - 0.10 * np.clip(nose + 0.6 * forehead, 0, 1) * (1 - 0.6 * nose_side) - 0.16 * lipm \
        - sweat * (0.08 + 0.10 * np.clip(forehead + nose, 0, 1))
    rough += 0.04 * np.clip(-h, 0, 2)                            # pores slightly rougher
    stubble = island & (hsv[..., 2] < 110) & ~scalp_hair & (cheeks + chin + lipm > 0.05)
    rough = np.where(stubble, rough + 0.08, rough)
    rough += 0.06 * nose_side                                    # sidewalls: no glossy streak
    rough = np.where(scalp_hair, 0.62, rough)
    rough[lining] = 0.25                                         # wet lid margin
    rough[mouth] = 0.3
    rough = np.clip(rough, 0.18, 0.95)
    skin = np.ones((size, size), np.float32)
    skin[scalp_hair] = 0.3
    orm = np.stack([skin, rough, np.zeros_like(skin)], -1)
    orm = cv2.resize(orm, (size // 2, size // 2), interpolation=cv2.INTER_AREA)
    save_rgb(TEX / f"{name}_skin_head_d03.png", alb.astype(np.float32) / 255)
    save_normal(TEX / f"{name}_skin_head_nrm_d03.png", nrm)
    save_rgb(TEX / f"{name}_skin_head_orm_d03.png", orm)
    rep["head_texture"] = {"albedo": size, "normal": size, "orm": size // 2}
    rep["head_skin_tone_rgb"] = tone.round(1).tolist()
    log("head maps written")
    return tone


# ------------------------------------------------------------------ body
def fabric_height(size, rng, freq=520.0):
    import cv2
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
    warp = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 30) * 0.0015
    wu = np.sin(2 * np.pi * (xx + warp) * freq)
    wv = np.sin(2 * np.pi * (yy - warp) * freq)
    weave = np.where(np.sin(2 * np.pi * xx * freq / 2) * np.sin(2 * np.pi * yy * freq / 2) > 0, wu, wv)
    fuzz = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 0.8)
    return 0.5 * weave + 0.25 * fuzz / (fuzz.std() + 1e-6)


def compose_body(name, cfg, M, fit, head_tone, rep):
    import cv2
    faces = M.body_faces
    uvl = np.load(TEX / f"{name}_d03_uvgeom.npz")["uv"]
    head_face = np.load(TEX / f"{name}_d03_uvgeom.npz")["head_face"]
    starts = loop_starts(faces)
    alb_bgr = cv2.imread(str(TEX / f"{name}_skin_body.png"))
    alb = cv2.cvtColor(alb_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
    size = alb.shape[0]
    G = fit["G3"][:13380]
    GJ = fit["G3"]                                   # joints may reference helper vertices
    Nv = vertex_normals(G, faces)
    names = list(fit["names"])
    W = fit["W"][:13380].astype(np.float32)
    col = {nm: i for i, nm in enumerate(names)}
    sel = np.where(~head_face)[0]
    lo = 1024

    def wsum(pred):
        idx = [i for nm, i in col.items() if pred(nm)]
        return W[:, idx].sum(1, keepdims=True)
    hand = wsum(lambda b: b.startswith(("hand_", "thumb", "index", "middle", "ring", "pinky")))
    fore = wsum(lambda b: b.startswith("lowerarm"))
    neck = wsum(lambda b: b in ("neck_01", "head"))
    foot = wsum(lambda b: b.startswith(("foot", "ball")))
    distal = wsum(lambda b: b.endswith(("_03_l", "_03_r")))
    vals = np.concatenate([G, Nv, hand, fore, neck, foot, distal], 1).astype(np.float32)
    R, cov = raster(faces, uvl, starts, vals, lo, sel)
    R = cv2.resize(R, (size, size), interpolation=cv2.INTER_LINEAR)
    cov = cv2.resize(cov.astype(np.uint8), (size, size), interpolation=cv2.INTER_NEAREST) > 0
    P, Nn = R[..., 0:3], R[..., 3:6]
    hand_m, fore_m, neck_m, foot_m, distal_m = (R[..., k] for k in range(6, 11))
    island = cov
    # ---- nape: the scan's hair baked onto the back of the neck below the hair cards -> neck skin colour
    lm = fit.get("lm3d")
    if cfg.get("nape_clean", 0.0) > 0 and lm is not None:
        ear_z = 0.5 * (lm[234][2] + lm[454][2])
        ear_y = 0.5 * (lm[234][1] + lm[454][1])
        a8 = np.clip(alb, 0, 255).astype(np.uint8)
        hsv_b = cv2.cvtColor(a8, cv2.COLOR_RGB2HSV).astype(np.float32)
        region = island & (P[..., 1] < ear_y + 0.01) & (P[..., 2] > ear_z - 0.12)
        bad = region & ((hsv_b[..., 2] < 105) | ((hsv_b[..., 1] < 25) & (hsv_b[..., 2] > 200)))
        bad = cv2.dilate(bad.astype(np.uint8), np.ones((9, 9), np.uint8)) * island.astype(np.uint8)
        # whole UV islands can be hair here, so inpainting would only pull in the dark padding: fill with the
        # measured skin tone (low-frequency variation) and feather the edge
        nz_b = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 1, alb.shape[:2]).astype(np.float32), (0, 0), 12)
        fill = np.asarray(head_tone, np.float32)[None, None] * (1 + 0.05 * nz_b / (nz_b.std() + 1e-6))[..., None]
        k = cv2.GaussianBlur(bad.astype(np.float32), (0, 0), 3)[..., None]
        alb = alb * (1 - k) + fill * k
        rep["body_nape_texels_cleaned"] = int(bad.sum())
    # ---- skin vs cloth (Lab nearest-prototype with region priors)
    lab = cv2.cvtColor(np.clip(alb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    skin_ref = (hand_m + fore_m > 0.6) & island
    torso_ref = island & (hand_m + fore_m + neck_m + foot_m < 0.05) & (np.abs(P[..., 0]) < 0.12) & \
        (P[..., 2] > 0.9) & (P[..., 2] < 1.3)
    s_lab = np.median(lab[skin_ref], 0)
    c_lab = np.median(lab[torso_ref], 0)
    ds = np.linalg.norm(lab - s_lab, axis=-1)
    dc = np.linalg.norm(lab - c_lab, axis=-1)
    prior = np.clip(hand_m + fore_m + neck_m, 0, 1)          # feet: shoes/socks decided by colour alone
    skin = (ds + 18 * (1 - prior) < dc + 8 * prior) & island
    skin = cv2.morphologyEx(skin.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    skin = cv2.GaussianBlur(skin.astype(np.float32), (0, 0), 2.0)
    skin = np.clip(skin * 1.4 - 0.2, 0, 1) * island
    rep["body_skin_fraction"] = round(float(skin[island].mean()), 3)
    # ---- re-tone skin to the new face (neck region reference on both sides of the seam)
    neck_ref = (neck_m > 0.5) & (skin > 0.8)
    old = np.median(alb[neck_ref], 0) if neck_ref.any() else np.median(alb[skin > 0.8], 0)
    ratio = np.clip(np.asarray(head_tone, np.float32) / np.maximum(old, 1), 0.6, 1.6)
    alb = alb * (1 + skin[..., None] * (ratio[None, None] - 1))
    rep["body_skin_retone_ratio"] = ratio.round(3).tolist()
    # ---- nails: dorsal side of the distal phalanges near the finger tips
    rng = np.random.default_rng(17)
    nail = np.zeros((size, size), np.float32)
    for s in ("l", "r"):
        jt = {f: M.joint(f"finger{k}-3.{s.upper()}____tail", GJ) for k, f in
              ((1, "thumb"), (2, "index"), (3, "middle"), (4, "ring"), (5, "pinky"))}
        jb = {f: M.joint(f"finger{k}-3.{s.upper()}____head", GJ) for k, f in
              ((1, "thumb"), (2, "index"), (3, "middle"), (4, "ring"), (5, "pinky"))}
        fdir = jt["middle"] - M.joint(f"wrist.{s.upper()}____head", GJ)
        fdir /= np.linalg.norm(fdir)
        tside = jt["thumb"] - jt["middle"]
        tside -= fdir * (tside @ fdir)
        tside /= np.linalg.norm(tside)
        dorsal = np.cross(fdir, tside) if s == "r" else np.cross(tside, fdir)
        for f in jt:
            a, b = jb[f], jt[f]
            seg = b - a
            ln = np.linalg.norm(seg)
            t = ((P - a) * seg).sum(-1) / (ln * ln)
            radial = np.linalg.norm((P - a) - t[..., None] * seg, axis=-1)
            nd = dorsal if f != "thumb" else (0.5 * dorsal + 0.85 * tside) / np.linalg.norm(0.5 * dorsal + 0.85 * tside)
            dor = (Nn * nd).sum(-1)
            m = (t > 0.45) & (t < 1.02) & (radial < 0.012) & (dor > 0.45) & (distal_m > 0.4)
            nail = np.maximum(nail, m.astype(np.float32) * np.clip((dor - 0.45) * 4, 0, 1))
    nail = cv2.GaussianBlur(nail, (0, 0), 1.2)
    nail_col = np.array(cfg.get("nail_rgb", (205, 160, 150)), np.float32)
    alb = alb * (1 - nail[..., None] * 0.85) + nail_col[None, None] * nail[..., None] * 0.85
    rep["nail_texels"] = int((nail > 0.5).sum())
    # ---- normals
    cloth = np.clip(1 - skin, 0, 1) * island
    hf = fabric_height(size, rng, freq=cfg.get("weave_freq", 420.0))
    folds = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), 14)
    folds = cv2.GaussianBlur(np.abs(folds) / (np.abs(folds).std() + 1e-6), (0, 0), 3)
    edge = cv2.morphologyEx((cloth > 0.5).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    hem = cv2.GaussianBlur(edge.astype(np.float32), (0, 0), 2.5) * 3.0
    hp = pores(size, rng, scale=size / 2048 * 0.5)
    knuckle = np.zeros((size, size), np.float32)
    for s in ("L", "R"):
        for k in range(1, 6):
            for seg in (2, 3):
                j = M.joint(f"finger{k}-{seg}.{s}____head", GJ)
                d_ = np.linalg.norm(P - j, axis=-1)
                knuckle += np.exp(-(d_ / 0.006) ** 2) * (np.sin(d_ / 0.0011 * np.pi) * 0.5 + 0.5)
    # body skin texels are ~1.5 mm: real pores are far below that, so only a faint grain + knuckle creases
    h = cloth * (0.6 * hf - 0.8 * folds + hem) + skin * (0.12 * hp - 0.9 * knuckle) + nail * 1.0
    nrm = height_to_normal(h.astype(np.float32), strength=1.0)
    nrm[~island] = (0, 0, 1)
    # cloth shading: weave + fold occlusion darkens the albedo slightly; grime in folds
    alb = alb * (1 - cloth[..., None] * (0.05 * hf[..., None] + 0.06 * np.clip(folds[..., None] - 1, 0, 2)))
    alb = np.clip(alb, 0, 255)
    rough = 0.88 * cloth + skin * (0.62 - cfg.get("sweat", 0.0) * 0.06) + 0.04 * np.clip(-hp, 0, 2) * skin
    rough = rough * (1 - nail) + 0.3 * nail
    stains = (alb[..., 0] > alb[..., 1] * 1.6) & (cloth > 0.5)       # dark red blood on fabric
    rough[stains] = 0.55
    rough = np.clip(rough, 0.2, 0.95)
    mask = np.clip(skin * (1 - nail), 0, 1)
    orm = np.stack([mask, rough, np.zeros_like(mask)], -1)
    alb_u8 = alb.astype(np.uint8)
    alb_u8 = BH.pushpull_pad(alb_u8, (island * 255).astype(np.uint8))
    save_rgb(TEX / f"{name}_skin_body_d03.png", alb_u8.astype(np.float32) / 255)
    save_normal(TEX / f"{name}_skin_body_nrm_d03.png", nrm)
    save_rgb(TEX / f"{name}_skin_body_orm_d03.png", orm)
    rep["body_texture"] = size
    log("body maps written")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--char", required=True)
    a = ap.parse_args(argv)
    cfg = BH.CFG[a.char]
    M = BH.MHChar(cfg)
    fit = BH.load_fit(a.char)
    rep = {"character": a.char}
    tone = compose_head(a.char, cfg, M, fit, rep)
    compose_body(a.char, cfg, M, fit, tone, rep)
    SHOTS.mkdir(parents=True, exist_ok=True)
    (SHOTS / f"{a.char}_detail_report.json").write_text(json.dumps(rep, indent=1))
    log(json.dumps(rep))


if __name__ == "__main__":
    main()
