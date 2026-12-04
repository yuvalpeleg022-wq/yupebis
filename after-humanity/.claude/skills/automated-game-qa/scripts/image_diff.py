#!/usr/bin/env python3
"""Screenshot regression diff: compare two renders of the same shot.  numpy + Pillow only.

    python3 image_diff.py BEFORE.png AFTER.png [--out diff.png] [--max-changed 0.02] [--json out.json]

Reports mean absolute difference (0-255), share of changed pixels (|delta| > 12 on any channel), a global SSIM on
luminance (8x8 block means/variances - enough to rank changes, not a perceptual study), the bounding box of the
change and per-quadrant change share (tells "the HUD moved" from "the whole frame got darker").
--out writes a heatmap (changed pixels in red over a dimmed AFTER image) for the report.
Exit 1 when changed share > --max-changed.  Use on stills captured by the game's own capture tools
(tools/capture/*, media/screenshots/...) at the same resolution, camera and quality preset - on llvmpipe the
renderer is deterministic, so identical inputs give a zero diff; any change is real.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def ssim(a, b, k=8):
    h, w = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    a = a[:h, :w].reshape(h // k, k, w // k, k)
    b = b[:h, :w].reshape(h // k, k, w // k, k)
    ma, mb = a.mean((1, 3)), b.mean((1, 3))
    va, vb = a.var((1, 3)), b.var((1, 3))
    cov = ((a - ma[:, None, :, None]) * (b - mb[:, None, :, None])).mean((1, 3))
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    s = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma ** 2 + mb ** 2 + c1) * (va + vb + c2))
    return float(s.mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--out")
    ap.add_argument("--max-changed", type=float, default=0.02)
    ap.add_argument("--json")
    a = ap.parse_args()
    A = np.asarray(Image.open(a.before).convert("RGB"), dtype=np.float32)
    B = np.asarray(Image.open(a.after).convert("RGB"), dtype=np.float32)
    if A.shape != B.shape:
        print(json.dumps({"error": f"size mismatch {A.shape} vs {B.shape}"}))
        sys.exit(2)
    d = np.abs(A - B)
    changed = d.max(axis=2) > 12
    lum = lambda x: x @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    h, w = changed.shape
    q = {"top_left": changed[:h // 2, :w // 2], "top_right": changed[:h // 2, w // 2:],
         "bottom_left": changed[h // 2:, :w // 2], "bottom_right": changed[h // 2:, w // 2:]}
    ys, xs = np.nonzero(changed)
    r = {"before": a.before, "after": a.after, "size": [w, h], "mean_abs_diff": round(float(d.mean()), 3),
         "changed_share": round(float(changed.mean()), 5), "ssim": round(ssim(lum(A), lum(B)), 4),
         "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else None,
         "quadrants": {k: round(float(v.mean()), 4) for k, v in q.items()},
         "mean_luma_delta": round(float(lum(B).mean() - lum(A).mean()), 2)}
    r["pass"] = r["changed_share"] <= a.max_changed
    if a.out:
        img = (B * 0.45).astype(np.uint8)
        img[changed] = [255, 40, 40]
        Image.fromarray(img).save(a.out)
        r["heatmap"] = a.out
    print(json.dumps(r))
    if a.json:
        Path(a.json).write_text(json.dumps(r, indent=1))
    sys.exit(0 if r["pass"] else 1)


if __name__ == "__main__":
    main()
