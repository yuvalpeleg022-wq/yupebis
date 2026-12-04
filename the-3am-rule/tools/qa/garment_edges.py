#!/usr/bin/env python3
"""Garment edge diagnostics: for every open edge loop of each garment, the ratio of its polyline length to the
length of the same loop after heavy 1-D smoothing (1.00 = smooth curve; stair-stepped cuts read 1.3-1.6), the
largest per-vertex step off the smoothed curve, and the triangle quality (min angle) of faces on the boundary.

    python3 -I tools/qa/garment_edges.py file.blend [more.blend]
"""
import json
import sys

import bpy  # noqa: I001
import bmesh
import math


def loops(bm):
    bnd = {v for v in bm.verts if v.is_boundary}
    nb = {v: [e.other_vert(v) for e in v.link_edges if e.is_boundary] for v in bnd}
    seen, out = set(), []
    for s in bnd:
        if s in seen or len(nb[s]) != 2:
            continue
        lp, prev, cur = [s], None, s
        seen.add(s)
        while True:
            nx = [w for w in nb[cur] if w is not prev and len(nb[w]) == 2]
            if not nx or nx[0] is s or nx[0] in seen:
                break
            prev, cur = cur, nx[0]
            lp.append(cur)
            seen.add(cur)
        if len(lp) > 12:
            out.append([v.co.copy() for v in lp])
    return out


def stats(pts):
    n = len(pts)
    L = sum((pts[(i + 1) % n] - pts[i]).length for i in range(n))
    sm = [p.copy() for p in pts]
    for _ in range(200):
        sm = [(sm[i - 1] + sm[i] * 2 + sm[(i + 1) % n]) / 4 for i in range(n)]
    Ls = sum((sm[(i + 1) % n] - sm[i]).length for i in range(n))
    dev = max((pts[i] - sm[i]).length for i in range(n))
    return L / max(Ls, 1e-9), dev


rep = {}
for f in sys.argv[1:]:
    bpy.ops.wm.open_mainfile(filepath=f)
    r = {}
    for name in ("Jacket", "Shirt", "Jeans", "Socks"):
        ob = bpy.data.objects.get(name)
        if not ob:
            continue
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        st = [stats(p) for p in loops(bm)]
        angs = []
        for fc in bm.faces:
            if any(e.is_boundary for e in fc.edges) and len(fc.verts) == 3:
                a = [l.calc_angle() for l in fc.loops]
                angs.append(math.degrees(min(a)))
        angs.sort()
        r[name] = {"loops": len(st), "verts": len(bm.verts), "faces": len(bm.faces),
                   "edge_len_ratio_max": round(max(s[0] for s in st), 3) if st else None,
                   "edge_len_ratio_mean": round(sum(s[0] for s in st) / len(st), 3) if st else None,
                   "edge_step_max_mm": round(max(s[1] for s in st) * 1000, 1) if st else None,
                   "boundary_tri_min_angle_p10_deg": round(angs[len(angs) // 10], 1) if angs else None,
                   "quads": sum(1 for fc in bm.faces if len(fc.verts) == 4), "tris": sum(1 for fc in bm.faces if len(fc.verts) == 3)}
        bm.free()
    rep[f.split("/")[-2] + "/" + f.split("/")[-1]] = r
print("@@JSON@@" + json.dumps(rep))
