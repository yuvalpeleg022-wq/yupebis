#!/usr/bin/env python3
"""Frame-by-frame garment intersection check for every animation clip in build/protagonist/anim.blend.

    python3 -I tools/qa/clip_intersections.py [step]      (default step 1 = every frame)

For each NLA track (soloed), every `step` frames, the posed meshes are evaluated (Armature applied) and measured:

A  garment into visible skin: outer-shell vertices of Jacket / Jeans / Socks that are more than TOL inside the
   *visible* body surface (faces not hidden by the Mask modifiers). This is the visible failure (a collar sinking
   into the neck, a cuff into the wrist, a hem into the ankle). Penetration into masked (deleted) skin is invisible
   and is not counted.
B  layer order: Jeans vertices above the jacket hem that end up more than TOL outside the Jacket's outer shell,
   i.e. denim showing through the jacket.

Sign test: nearest point on the other surface, then the sign of (p - hit) . face normal. Only vertices within 3 cm of
the other surface are tested. Writes content/game/protagonist/clip_intersections.json with per-clip worst frame,
worst depth (mm) and offending vertex counts.
"""
import json
import os
import sys
from pathlib import Path

import bpy  # noqa: I001
import numpy as np
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
TOL = 0.0015
NEAR = 0.03


def evaluated(ob, dg):
    e = ob.evaluated_get(dg)
    me = e.to_mesh()
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3)
    F = [tuple(p.vertices) for p in me.polygons]
    e.to_mesh_clear()
    return V, F


def depth(points, tree, sign, ok_faces=None):
    """Signed distance of points against the full tree surface, keeping only those violating by > TOL in direction
    sign, and only when the nearest face is in ok_faces (visible skin / jacket interior, not an open edge)."""
    worst, n = 0.0, 0
    for p in points:
        loc, nrm, fi, d = tree.find_nearest(p, NEAR)
        if loc is None or (ok_faces is not None and not ok_faces[fi]):
            continue
        s = (p - np.array(loc)) @ np.array(nrm)
        v = -s if sign < 0 else s                # sign<0: violation when inside (s<0); sign>0: when outside (s>0)
        if v > TOL:
            n += 1
            worst = max(worst, v)
    return worst, n


def main():
    step = int(sys.argv[-1]) if sys.argv[-1].isdigit() else 1
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "build/protagonist/anim.blend"))
    sc = bpy.context.scene
    rig = bpy.data.objects["rig"]
    body = bpy.data.objects["Body"]
    garments = [bpy.data.objects[n] for n in ("Jacket", "Jeans", "Socks")]
    jacket, jeans = garments[0], garments[1]
    nshell = {g.name: len(g.data.vertices) for g in garments}   # Solidify offset -1: originals are the outer shell
    hidden = set()
    for gname in ("Hidden_Cloth", "Hidden_Shoes"):
        gi = body.vertex_groups[gname].index
        hidden |= {v.index for v in body.data.vertices if any(g.group == gi and g.weight > 0.5 for g in v.groups)}
    vis_faces = np.array([not any(v in hidden for v in p.vertices) for p in body.data.polygons])
    jb = set()                                                     # jacket open-edge vertices (hem, cuffs, collar, front)
    from collections import Counter
    ec = Counter(tuple(sorted(e)) for p in jacket.data.polygons for e in p.edge_keys)
    for e, c in ec.items():
        if c == 1:
            jb |= set(e)
    jacket_inner = np.array([not any(v in jb for v in p.vertices) for p in jacket.data.polygons])
    for m in body.modifiers:
        if m.type == "MASK":
            m.show_viewport = False
    hem_z = min(v.co.z for v in jacket.data.vertices) + 0.05   # above the 4.5 cm rib hem band (checked separately)
    jeans_upper = np.array([v.co.z > hem_z for v in jeans.data.vertices])
    rig.animation_data.action = None
    tracks = list(rig.animation_data.nla_tracks)
    only = [c for c in os.environ.get("CLIPS", "").split(",") if c]          # CLIPS=Idle,Walk to check a subset
    rep = {}
    for t in tracks:
        if only and t.name not in only:
            continue
        for o in tracks:
            o.mute = o is not t
        s = t.strips[0]
        frames = list(range(int(s.frame_start), int(s.frame_end) + 1, step))
        r = {"frames_checked": len(frames), "A_worst_mm": 0.0, "A_worst_frame": None, "A_frames_bad": 0,
             "B_worst_mm": 0.0, "B_worst_frame": None, "B_frames_bad": 0, "A_by_garment_mm": {}}
        for f in frames:
            sc.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            BV, BF = evaluated(body, dg)
            btree = BVHTree.FromPolygons(BV.tolist(), BF)
            bad_a = False
            for g in garments:
                GV, _ = evaluated(g, dg)
                w, n = depth(GV[:nshell[g.name]], btree, -1, vis_faces)
                if n:
                    bad_a = True
                    if w * 1000 > r["A_by_garment_mm"].get(g.name, 0):
                        r["A_by_garment_mm"][g.name] = round(float(w) * 1000, 2)
                    if w * 1000 > r["A_worst_mm"]:
                        r["A_worst_mm"], r["A_worst_frame"] = round(float(w) * 1000, 2), f
            r["A_frames_bad"] += bad_a
            JV, JF = evaluated(jacket, dg)
            jtree = BVHTree.FromPolygons(JV[:nshell["Jacket"]].tolist(), JF[:len(jacket_inner)])
            NV, _ = evaluated(jeans, dg)
            w, n = depth(NV[:nshell["Jeans"]][jeans_upper], jtree, +1, jacket_inner)
            if n:
                r["B_frames_bad"] += 1
                if w * 1000 > r["B_worst_mm"]:
                    r["B_worst_mm"], r["B_worst_frame"] = round(float(w) * 1000, 2), f
        rep[t.name] = r
        print(t.name, r, flush=True)
    out = ROOT / "content/game/protagonist/clip_intersections.json"
    out.write_text(json.dumps({"tolerance_mm": TOL * 1000, "step": step, "clips": rep}, indent=1))
    print("@@JSON@@" + json.dumps({"ok": True, "out": str(out.relative_to(ROOT))}))


if __name__ == "__main__":
    main()
