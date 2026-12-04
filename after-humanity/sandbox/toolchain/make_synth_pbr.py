#!/usr/bin/env python3
"""Write an offline, procedurally generated PBR map set in the Poly Haven file naming, for networks without Poly Haven.

    python3 sandbox/toolchain/make_synth_pbr.py OUT_DIR [--asset synth_brick] [--size 512]

Writes OUT_DIR/<asset>_{diff,nor,rough,ao}_1k.jpg (brick pattern: albedo, OpenGL tangent-space normal, roughness,
AO).  procedural_block.py --tex OUT_DIR --wall <asset> then builds the same material graph as with Poly Haven maps,
so the PBR path (Blender material -> glb -> Panda3D simplepbr) is tested without any download.
Requires Pillow and numpy.  Prints one JSON line.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def brick_height(n):
    y, x = np.mgrid[0:n, 0:n] / n
    rows = 8
    row = np.floor(y * rows)
    xs = (x * 4 + 0.5 * (row % 2)) % 1.0
    ys = (y * rows) % 1.0
    mortar = 0.06
    edge = np.minimum(np.minimum(xs, 1 - xs) * 4, np.minimum(ys, 1 - ys))
    h = np.clip(edge / mortar, 0, 1)
    rng = np.random.default_rng(7)
    return h * (0.9 + 0.1 * rng.random((n, n))), h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--asset", default="synth_brick")
    ap.add_argument("--size", type=int, default=512)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    h, mask = brick_height(a.size)
    diff = np.stack([0.30 + 0.25 * mask, 0.16 + 0.10 * mask, 0.12 + 0.07 * mask], -1) * (0.85 + 0.15 * h[..., None])
    gy, gx = np.gradient(h * 4.0)
    nrm = np.stack([-gx, gy, np.ones_like(h)], -1)          # OpenGL convention (+Y up), as Poly Haven nor_gl
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    rough = 0.65 + 0.3 * (1 - mask)
    ao = 0.55 + 0.45 * mask
    maps = {"diff": diff, "nor": nrm * 0.5 + 0.5, "rough": rough, "ao": ao}
    files = {}
    for k, v in maps.items():
        p = out / f"{a.asset}_{k}_1k.jpg"
        Image.fromarray((np.clip(v, 0, 1) * 255).astype(np.uint8)).save(p, quality=92)
        files[k] = str(p)
    print(json.dumps({"ok": True, "asset": a.asset, "size": a.size, "maps": files}))


if __name__ == "__main__":
    main()
