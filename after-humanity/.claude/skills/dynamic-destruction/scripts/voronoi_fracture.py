#!/usr/bin/env python3
"""Pre-fractured destructible (Voronoi cells by bisection) in Blender bpy 5.1, headless -> glTF.

    python3 -I voronoi_fracture.py --out DIR [--size 3,0.25,2.6] [--cells 14] [--seed 3] [--bias 0.0,0,0]

Stand-in for the Cell Fracture extension, which is NOT installable here (extensions.blender.org and
projects.blender.org are blocked by the network policy).  Algorithm: one convex cell per random seed point,
each built by bisecting a copy of the source box with the perpendicular-bisector plane to every other seed
(bmesh.ops.bisect_plane, clear_outer, fill holes).  Seeds can be biased toward an impact point (--bias,
--impact) so cracks are denser where the hit lands.  Each piece is re-origined to its centre of mass so
Panda3D Bullet bodies can be created directly from node positions.

Writes DIR/fracture.glb (intact object "intact" + pieces "frag_000".. in a hidden-at-start collection is not
expressible in glTF, so the runtime hides frag_* until the break) and DIR/fracture_report.json
(piece count, volume conservation, triangles, seconds).
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

import bpy  # noqa: I001  (bpy before bmesh)
import bmesh
from mathutils import Vector


def box_bm(sx, sy, sz):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * sx, v.co.y * sy, v.co.z * sz + sz / 2))
    return bm


def volume(bm):
    return bm.calc_volume(signed=False)


def to_object(bm, name, mat):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def fracture(out, size=(3.0, 0.25, 2.6), cells=14, seed=3, impact=(0.0, 0.0, 1.3), bias=0.6):
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rng = random.Random(seed)
    sx, sy, sz = size
    mat = bpy.data.materials.new("concrete")
    mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.5, 0.49, 0.46, 1)
    inner = bpy.data.materials.new("concrete_break")
    inner.use_nodes = True
    inner.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.62, 0.6, 0.55, 1)
    src = box_bm(sx, sy, sz)
    v0 = volume(src)
    intact = to_object(src.copy(), "intact", mat)
    seeds = []
    imp = Vector(impact)
    while len(seeds) < cells:
        p = Vector((rng.uniform(-sx / 2, sx / 2), rng.uniform(-sy / 2, sy / 2), rng.uniform(0, sz)))
        if bias > 0:                                   # pull toward the impact point
            p = p.lerp(imp, bias * rng.random() ** 2)
        seeds.append(p)
    pieces, vsum, tris = [], 0.0, 0
    for i, s in enumerate(seeds):
        bm = src.copy()
        for j, o in enumerate(seeds):
            if i == j:
                continue
            n = (o - s).normalized()
            mid = (s + o) / 2
            geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
            r = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=mid, plane_no=n, clear_outer=True)
            cut = [e for e in r["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
            if cut:
                f = bmesh.ops.contextual_create(bm, geom=cut)
                for face in f.get("faces", []):
                    face.material_index = 1
            if not bm.verts:
                break
        if len(bm.verts) < 4:
            bm.free()
            continue
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        vol = volume(bm)
        if vol < 1e-5:
            bm.free()
            continue
        com = sum((v.co for v in bm.verts), Vector()) / len(bm.verts)
        for v in bm.verts:
            v.co -= com
        vsum += vol
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        tris += len(bm.faces)
        ob = to_object(bm, f"frag_{len(pieces):03d}", mat)
        ob.data.materials.append(inner)
        ob.location = com
        pieces.append(ob)
        bm.free()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=str(out / "fracture.glb"), export_format="GLB", use_selection=True,
                              export_apply=True)
    rep = {"cells_requested": cells, "pieces": len(pieces), "source_volume": round(v0, 5),
           "pieces_volume": round(vsum, 5), "volume_error_pct": round(abs(vsum - v0) / v0 * 100, 3),
           "piece_triangles": tris, "seconds": round(time.time() - t0, 2), "intact": intact.name}
    (out / "fracture_report.json").write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", default="3,0.25,2.6")
    ap.add_argument("--cells", type=int, default=14)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--impact", default="0,0,1.3")
    ap.add_argument("--bias", type=float, default=0.6)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    r = fracture(a.out, tuple(float(v) for v in a.size.split(",")), a.cells, a.seed,
                 tuple(float(v) for v in a.impact.split(",")), a.bias)
    print("@@JSON@@" + json.dumps(r))
