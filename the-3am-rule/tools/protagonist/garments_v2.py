#!/usr/bin/env python3
"""Protagonist clothing v2 — constructed garments (replaces the v1 'body shell' garments, see docs/GARMENT_DEFECTS.md).

    python3 -I tools/protagonist/garments_v2.py [jacket|jeans|all]   -> build/protagonist/outfit_v2.blend

Why v1 failed (measured, tools/qa/garment_edges.py): garments were the body's voxel proxy with regions chosen per
vertex, so every open edge followed the 9 mm voxel grid (edge length 2.6-4.8x the smooth curve, steps up to 68 mm),
there was no collar or waistband (just a cut), and an offset shell cannot fold.

v2, per garment (all Blender built-ins, each verified by tools/verify/blender_builtin_tools.py):
  1 ease volume   voxel remesh of the body, inflated along normals by a per-region ease, then a membrane pass that
                  bridges hollows (cloth does not follow muscle)
  2 clean cuts    level-set cuts along smooth analytic fields (planes, neck cylinder blended by a soft-min), the removed
                  piece chosen by seed point: hems, cuffs, neckline and the front opening are exact smooth curves
  3 retopology    QuadriFlow with boundary preservation -> even all-quad cloth mesh
  4 construction  collar (stand + fall), waistband, cuffs and hems built from the clean boundary loops; seams found
                  as plane sections and given a stitched crease + topstitch thread geometry; zipper teeth/slider
  5 drape         Blender cloth: gravity, body collision, extra length where real garments have it (sleeves,
                  trouser legs) so folds form physically
  6 finish        Solidify with rim (separate outer shell and lining surface), data-transfer skin weights
"""
import json
import math
import sys
import time
from pathlib import Path

import bpy  # noqa: I001
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
REP = {}
FIELDS = {}


# ------------------------------------------------------------------------------------------------ helpers
def bone_labels(V, rig):
    names, best, lab, bt = [], np.full(len(V), 1e9), np.full(len(V), -1), np.zeros(len(V))
    for b in rig.data.bones:
        if not b.name.startswith("DEF-"):
            continue
        h = np.array((rig.matrix_world @ b.head_local)[:])
        t = np.array((rig.matrix_world @ b.tail_local)[:])
        d = t - h
        tt = np.clip(((V - h) @ d) / max(float(d @ d), 1e-9), 0, 1)
        dist = np.linalg.norm(V - (h + tt[:, None] * d), axis=1)
        sel = dist < best
        best[sel], lab[sel], bt[sel] = dist[sel], len(names), tt[sel]
        names.append(b.name)
    return np.array(names)[lab], bt


def bone(rig, name):
    b = rig.data.bones[name]
    return rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local


def part(name):
    n = name.replace("DEF-", "")
    side = "L" if n.endswith(".L") or ".L." in n else ("R" if n.endswith(".R") or ".R." in n else "")
    for k in ("upper_arm", "forearm", "hand", "thigh", "shin", "foot", "toe", "shoulder", "breast", "pelvis",
              "spine", "f_", "thumb", "palm"):
        if n.startswith(k):
            return k, side
    return n, side


def mesh_arrays(me):
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    E = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get("vertices", E)
    return V.reshape(-1, 3), E.reshape(-1, 2)


def taubin(V, E, it, lam=0.5, mu=-0.53, fixed=None):
    """Volume-preserving low-pass (Taubin 1995): removes muscle-scale detail without shrinking the surface."""
    deg = np.bincount(E.ravel(), minlength=len(V)).astype(float)[:, None]
    for k in range(2 * it):
        S = np.zeros_like(V)
        np.add.at(S, E[:, 0], V[E[:, 1]])
        np.add.at(S, E[:, 1], V[E[:, 0]])
        D = S / np.maximum(deg, 1) - V
        if fixed is not None:
            D[fixed] = 0
        V = V + (lam if k % 2 == 0 else mu) * D
    return V


def ease_volume(body, rig, ease, voxel=0.010, rounds=4, min_clear=0.010):
    """Closed smooth shell around the body at a per-region ease (voxel remesh, inflate, Taubin low-pass). Used only
    to cut the garment outline; the fit comes from membrane() and the cloth drape."""
    ob = body.copy()
    ob.data = body.data.copy()
    ob.name = "EaseVolume"
    bpy.context.scene.collection.objects.link(ob)
    ob.modifiers.clear()
    ob.vertex_groups.clear()
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    ob.data.remesh_voxel_size = voxel
    bpy.ops.object.voxel_remesh()
    tree = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())
    me = ob.data
    V, E = mesh_arrays(me)
    lab, _ = bone_labels(V, rig)
    e = np.array([ease(part(l)[0]) for l in lab])
    N = np.empty(len(V) * 3)
    me.vertices.foreach_get("normal", N)
    V = V + N.reshape(-1, 3) * e[:, None]
    for r in range(rounds):
        V = taubin(V, E, 20)
        for i in range(len(V)):
            loc, nor, _, _ = tree.find_nearest(Vector(V[i]))
            if loc is not None and (Vector(V[i]) - loc).dot(nor) < min_clear:
                V[i] = np.array((loc + nor * min_clear)[:])
    me.vertices.foreach_set("co", V.ravel())
    me.update()
    return ob, lab


def collision_proxy(body, it=60, voxel=0.030):
    """The body as fabric 'feels' it: a coarse voxel remesh (closes clefts narrower than ~2 cm, which cloth spans:
    gluteal cleft, armpit creases, between the pecs) followed by a Taubin low-pass that drops millimetre detail
    (nipples, veins, ab grooves) a jacket with bending stiffness does not print. Returns (BVH tree, object)."""
    ob = body.copy()
    ob.data = body.data.copy()
    ob.name = "CollisionProxy"
    bpy.context.scene.collection.objects.link(ob)
    ob.modifiers.clear()
    ob.vertex_groups.clear()
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    ob.data.remesh_voxel_size = voxel
    bpy.ops.object.voxel_remesh()
    me = ob.data
    V, E = mesh_arrays(me)
    W = taubin(V, E, it)
    me.vertices.foreach_set("co", W.ravel())
    me.update()
    P = [p.vertices[:] for p in me.polygons]
    ob.hide_render = True
    collision_proxy.object = ob
    return BVHTree.FromPolygons([Vector(w) for w in W], P)


def grad(fn, p, h=1e-4):
    return Vector(((fn(p + Vector((h, 0, 0))) - fn(p - Vector((h, 0, 0)))) / (2 * h),
                   (fn(p + Vector((0, h, 0))) - fn(p - Vector((0, h, 0)))) / (2 * h),
                   (fn(p + Vector((0, 0, h))) - fn(p - Vector((0, 0, h)))) / (2 * h)))


def project_to_field(p, fn, nrm, steps=4):
    """Move p onto fn = 0 along the field gradient projected into the surface tangent plane."""
    for _ in range(steps):
        f = fn(p)
        g = grad(fn, p)
        g = g - nrm * g.dot(nrm)
        if g.length_squared < 1e-12 or abs(f) < 1e-6:
            break
        p = p - g * (f / g.length_squared)
    return p


def membrane(ob, tree, rig, clear, fields, rounds=20, iters=8):
    """Make the cut garment behave like fabric over the body: plain Laplacian smoothing (which shrinks the surface
    onto the body's convex high points and bridges the hollows between them) alternating with a hard per-region
    minimum clearance. Boundary vertices take part in the smoothing but are put back on their own cut curve
    (the analytic field they were cut with) every round, so hems, cuffs and the neckline stay where designed."""
    me = ob.data
    V, E = mesh_arrays(me)
    bm = bmesh.new()
    bm.from_mesh(me)
    bnd = np.array([v.is_boundary for v in bm.verts])
    bm.free()
    which = {}
    for i in np.nonzero(bnd)[0]:
        p = Vector(V[i])
        which[i] = min(fields, key=lambda k: abs(fields[k](p)))
    polys = [list(p.vertices) for p in me.polygons]

    def vnormals(V):
        N = np.zeros_like(V)
        for pv in polys:
            a, b, c = V[pv[0]], V[pv[1]], V[pv[2]]
            n = np.cross(b - a, c - a)
            for k in pv:
                N[k] += n
        return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)

    def push(i, loc, nor, need, VN):
        # move along the garment's own normal (not the nearest-skin normal: in clefts and grooves that points
        # sideways and shoves neighbouring cloth vertices into each other)
        d = (Vector(V[i]) - loc).dot(nor)
        if d >= need:
            return False
        g = Vector(VN[i])
        if g.dot(nor) < 0:
            g = -g
        k = g.dot(nor)
        if k < 0.5:                                      # disagreeing normals: fall back to the skin normal
            g, k = nor, 1.0
        step = min((need - d) / k, need + 0.01)          # never more than one clearance per round
        V[i] = V[i] + np.array(g[:]) * step
        return True

    lab, _ = bone_labels(V, rig)
    try:
        cmin = np.array([clear(part(l)[0], V[i]) for i, l in enumerate(lab)])     # position-aware clearance
    except TypeError:
        cmin = np.array([clear(part(l)[0]) for l in lab])
    deg = np.bincount(E.ravel(), minlength=len(V)).astype(float)[:, None]
    for r in range(rounds):
        for _ in range(iters):
            S = np.zeros_like(V)
            np.add.at(S, E[:, 0], V[E[:, 1]])
            np.add.at(S, E[:, 1], V[E[:, 0]])
            V = V + 0.5 * (S / np.maximum(deg, 1) - V)
        resting = 0
        VN = vnormals(V)
        for i in range(len(V)):
            loc, nor, _, _ = tree.find_nearest(Vector(V[i]))
            if loc is None:
                continue
            if i in which:
                V[i] = np.array(project_to_field(Vector(V[i]), fields[which[i]], nor)[:])
            resting += push(i, loc, nor, cmin[i], VN)
    # hem band: a jacket hem is a stiff turned-up band, not a membrane over the hip; smooth it harder
    band = np.array([V[i][2] < 1.03 for i in range(len(V))])
    for r in range(10):
        for _ in range(6):
            S = np.zeros_like(V)
            np.add.at(S, E[:, 0], V[E[:, 1]])
            np.add.at(S, E[:, 1], V[E[:, 0]])
            D = S / np.maximum(deg, 1) - V
            D[~band] = 0
            V = V + 0.5 * D
        VN = vnormals(V)
        for i in np.nonzero(band)[0]:
            loc, nor, _, _ = tree.find_nearest(Vector(V[i]))
            if loc is None:
                continue
            if i in which:
                V[i] = np.array(project_to_field(Vector(V[i]), fields[which[i]], nor)[:])
            push(i, loc, nor, cmin[i] + 0.006, VN)
    me.vertices.foreach_set("co", V.ravel())
    me.update()
    return round(resting / len(V), 3)


def snap_boundary(ob, tree, fields, clear=0.012, iters=12):
    """After retopology: relax each boundary loop along itself (1-D Laplacian over boundary neighbours), put every
    boundary vertex back exactly on its cut curve, keep it off the body, and relax the first interior ring so the
    edge band has no kinks."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    B = [v for v in bm.verts if v.is_boundary]
    nb = {v: [e.other_vert(v) for e in v.link_edges if e.is_boundary] for v in B}
    which = {v: min(fields, key=lambda k: abs(fields[k](v.co))) for v in B}
    ring = {w for v in B for e in v.link_edges for w in [e.other_vert(v)] if not w.is_boundary}
    for _ in range(iters):
        new = {}
        for v in B:
            n = nb[v]
            if len(n) == 2 and which[n[0]] == which[v] == which[n[1]]:
                new[v] = v.co * 0.5 + (n[0].co + n[1].co) * 0.25
        for v, c in new.items():
            v.co = c
        for v in B:
            loc, nor, _, _ = tree.find_nearest(v.co)
            v.co = project_to_field(v.co.copy(), fields[which[v]], nor if nor is not None else v.normal)
            if loc is not None and (v.co - loc).dot(nor) < clear:
                v.co = loc + nor * clear
        for w in ring:
            nn = [e.other_vert(w).co for e in w.link_edges]
            w.co = w.co * 0.5 + sum(nn, Vector()) / len(nn) * 0.5
    bm.to_mesh(ob.data)
    bm.free()
    return len(B)


def drape(ob, proxy_ob, fields, rig, frames=48, grow=0.07, bending=3.5, pin_fn=None, grow_parts=("upper_arm", "forearm"),
          colliders=()):
    """Blender cloth (verified built-in): gravity + collision against the body proxy. Pinned where a real jacket is
    held: the collar line and shoulder yoke (it hangs from them) and the rib bands (elastic, they grip hip and
    wrist). Everything between settles under its own weight, so sleeves stack above the cuffs and fold at the
    elbow, and the back blouses over the hem band. The settled frame is applied as the garment's rest shape."""
    me = ob.data
    pin = ob.vertex_groups.new(name="Pin")
    for v in me.vertices:
        p = v.co
        w = 0.0
        if pin_fn is not None:
            if pin_fn(p):
                pin.add([v.index], 1.0, "REPLACE")
            continue
        if p.z > 1.40 and abs(p.x) < 0.20:
            w = 1.0
        if abs(fields["hem"](p)) < 0.040 or any(abs(fields[k](p)) < 0.035 for k in ("cuff_L", "cuff_R")):
            w = 1.0
        if abs(fields["neck"](p)) < 0.03:
            w = 1.0
        if w:
            pin.add([v.index], w, "REPLACE")
    # extra fabric: cloth rest length grown by `grow` on the sleeves, half on the body, none on collar/yoke/bands
    keep = ob.vertex_groups.new(name="NoGrow")
    V = np.array([v.co[:] for v in me.vertices])
    lab, _ = bone_labels(V, rig)
    for v, l in zip(me.vertices, lab):
        k = part(l)[0]
        w = 0.0 if k in grow_parts else 0.5
        if any(g.group == pin.index for g in v.groups):
            w = 1.0
        keep.add([v.index], w, "REPLACE")
    extra = []
    for o in colliders:                      # e.g. the shoes: the jeans hem must stack on them, not through
        extra.append((o, o.modifiers.new("Collision", "COLLISION")))
        o.collision.thickness_outer = 0.006
    col = proxy_ob.modifiers.new("Collision", "COLLISION")
    proxy_ob.collision.thickness_outer = 0.010
    proxy_ob.collision.cloth_friction = 8.0
    cl = ob.modifiers.new("Cloth", "CLOTH")
    st = cl.settings
    st.quality = 6
    st.mass = 0.35                         # kg/m^2-ish per vertex mass setting: medium canvas
    st.tension_stiffness = st.compression_stiffness = 25.0
    st.shear_stiffness = 8.0
    st.bending_stiffness = bending          # canvas/denim: broad folds, no crepe wrinkles
    st.air_damping = 2.0
    st.vertex_group_mass = "Pin"
    st.pin_stiffness = 1.0
    st.shrink_min, st.shrink_max = -grow, 0.0     # weight 0 -> grown by `grow`, weight 1 -> rest size
    st.vertex_group_shrink = "NoGrow"
    cs = cl.collision_settings
    cs.use_collision = True
    cs.distance_min = 0.006
    cs.use_self_collision = True
    cs.self_distance_min = 0.004
    sc = bpy.context.scene
    cl.point_cache.frame_start, cl.point_cache.frame_end = 1, frames
    t = time.time()
    for f in range(1, frames + 1):
        sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    co = [v.co.copy() for v in ev.data.vertices]
    moved = [((co[i] - me.vertices[i].co).length) for i in range(len(co))]
    ob.modifiers.remove(cl)
    proxy_ob.modifiers.remove(col)
    for o, m in extra:
        o.modifiers.remove(m)
    for i, c in enumerate(co):
        me.vertices[i].co = c
    me.update()
    ob.vertex_groups.remove(pin)
    ob.vertex_groups.remove(keep)
    sc.frame_set(1)
    return {"frames": frames, "seconds": round(time.time() - t, 1), "moved_mm_mean": round(1000 * float(np.mean(moved)), 1),
            "moved_mm_max": round(1000 * float(np.max(moved)), 1)}


def softmin(a, b, k=0.012):
    m = min(a, b)
    return m - k * math.log(math.exp((m - a) / k) + math.exp((m - b) / k))


def level_cut(ob, fn, seeds=None, remove_positive=True):
    """Cut a mesh along the zero set of a smooth field fn(co) (edges split at the interpolated crossing, faces split
    between the new vertices), then delete either the components containing the seed points or, without seeds, every
    component on the removal side. Gives an exact, smooth boundary independent of the mesh's grid."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    val = {}
    for v in bm.verts:
        x = fn(v.co)
        val[v] = x if abs(x) > 1e-7 else 1e-7
    zero = set()
    for e in list(bm.edges):
        a, b = e.verts
        fa, fb = val[a], val[b]
        if (fa < 0) != (fb < 0):
            t = fa / (fa - fb)
            ne, nv = bmesh.utils.edge_split(e, a, t)
            val[nv] = 0.0
            zero.add(nv)
    for f in list(bm.faces):
        zs = [v for v in f.verts if v in zero]
        if len(zs) == 2 and not any(e for e in zs[0].link_edges if e.other_vert(zs[0]) is zs[1]):
            try:
                bmesh.utils.face_split(f, zs[0], zs[1])
            except ValueError:
                pass
    cut = {e for e in bm.edges if e.verts[0] in zero and e.verts[1] in zero}
    comp, cid = {}, 0
    for f in bm.faces:
        if f in comp:
            continue
        stack = [f]
        comp[f] = cid
        while stack:
            g = stack.pop()
            for e in g.edges:
                if e in cut:
                    continue
                for h in e.link_faces:
                    if h not in comp:
                        comp[h] = cid
                        stack.append(h)
        cid += 1
    kill_c = set()
    if seeds:
        for s in seeds:
            s = Vector(s)
            fbest = min(bm.faces, key=lambda f: (f.calc_center_median() - s).length_squared)
            kill_c.add(comp[fbest])
    else:
        acc = {}
        for f in bm.faces:
            x = fn(f.calc_center_median())
            acc.setdefault(comp[f], []).append(x)
        kill_c = {c for c, xs in acc.items() if (np.mean(xs) > 0) == remove_positive}
    kill = [f for f in bm.faces if comp[f] in kill_c]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return len(kill)


PARTS = ["spine", "breast", "pelvis", "shoulder", "upper_arm", "forearm", "hand", "thigh", "shin", "foot", "toe",
         "f_", "thumb", "palm", "other"]


class Cutter:
    """All plane cuts of one garment in a single bmesh, with each vertex's body part kept in an int layer
    (code = part index * 4 + side: 0 centre, 1 L, 2 R) so labels survive the topology changes."""

    def __init__(self, ob, lab):
        self.ob = ob
        self.bm = bmesh.new()
        self.bm.from_mesh(ob.data)
        self.layer = self.bm.verts.layers.int.new("part")
        self.bm.verts.ensure_lookup_table()
        for v, l in zip(self.bm.verts, lab):
            p, sd = part(l)
            v[self.layer] = (PARTS.index(p) if p in PARTS else len(PARTS) - 1) * 4 + {"": 0, "L": 1, "R": 2}[sd]

    def tag(self, v):
        c = v[self.layer]
        return PARTS[c // 4], ["", "L", "R"][c % 4]

    def match(self, v, parts):
        p, sd = self.tag(v)
        return p in parts or (p + sd) in parts

    def cut(self, parts, co, no, remove_side, region=None):
        bm, co, no = self.bm, Vector(co), Vector(no).normalized()
        faces = [f for f in bm.faces if all(self.match(v, parts) for v in f.verts)
                 and (region is None or region(f.calc_center_median()))]
        geom = list({v for f in faces for v in f.verts}) + list({e for f in faces for e in f.edges}) + faces
        res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, dist=1e-6)
        for v in res["geom_cut"]:
            if isinstance(v, bmesh.types.BMVert):          # new vertex inherits a neighbour's part
                nbrs = [e.other_vert(v) for e in v.link_edges]
                if nbrs:
                    v[self.layer] = nbrs[0][self.layer]
        kill = [f for f in bm.faces if (f.calc_center_median() - co).dot(no) * remove_side > 1e-7
                and sum(self.match(v, parts) for v in f.verts) >= len(f.verts) - 1
                and (region is None or region(f.calc_center_median()))]
        bmesh.ops.delete(bm, geom=kill, context="FACES")
        return len(kill)

    def drop_parts(self, parts):
        kill = [v for v in self.bm.verts if self.match(v, parts)]
        bmesh.ops.delete(self.bm, geom=kill, context="VERTS")
        return len(kill)

    def done(self):
        loose = [v for v in self.bm.verts if not v.link_faces]
        bmesh.ops.delete(self.bm, geom=loose, context="VERTS")
        self.bm.to_mesh(self.ob.data)
        self.bm.free()
        self.ob.data.update()


def keep_largest(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    seen, comps = set(), []
    for f in bm.faces:
        if f in seen:
            continue
        stack, comp = [f], []
        seen.add(f)
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h not in seen:
                        seen.add(h)
                        stack.append(h)
        comps.append(comp)
    comps.sort(key=len)
    for c in comps[:-1]:
        bmesh.ops.delete(bm, geom=c, context="FACES")
    bm.to_mesh(ob.data)
    bm.free()
    return len(comps)


def manifold_fix(ob):
    """QuadriFlow needs a manifold mesh with consistent normals: report and repair what the cuts left."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    welded = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-4)   # level-cut splits at t~0/1 leave coincident verts
    welded -= len(bm.verts)
    nm_e = [e for e in bm.edges if len(e.link_faces) > 2]
    bmesh.ops.delete(bm, geom=list({f for e in nm_e for f in e.link_faces}), context="FACES")
    bowtie = 0
    for v in list(bm.verts):
        if v.is_valid and v.link_faces and not v.is_manifold and not v.is_boundary:
            bowtie += 1
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    nb = sum(1 for v in bm.verts if not v.is_manifold)
    bnd_bad = sum(1 for v in bm.verts if v.is_boundary and sum(e.is_boundary for e in v.link_edges) != 2)
    bm.to_mesh(ob.data)
    bm.free()
    return {"welded_coincident": welded, "nonmanifold_edges": len(nm_e), "bowtie": bowtie, "nonmanifold_verts_after": nb, "bad_boundary_verts": bnd_bad}


def quadriflow(ob, faces):
    """QuadriFlow (Blender built-in). Its manifold/orientation check rejects some cut meshes with concave n-gons, so
    the input is prepared in increasing steps (as-is, triangulated, welded+triangulated) until it is accepted."""
    keep = ob.data.copy()
    tried = []
    for step in ("asis", "tri", "weld_tri"):
        ob.data = keep.copy()
        if step != "asis":
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            if step == "weld_tri":
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=5e-4)
            bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(ob.data)
            bm.free()
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        r = bpy.ops.object.quadriflow_remesh(target_faces=faces, use_preserve_boundary=True, use_preserve_sharp=False,
                                             use_mesh_symmetry=False, smooth_normals=True, seed=1)
        tried.append(step)
        if "FINISHED" in r:
            break
    else:
        ob.data = keep
    nq = sum(len(p.vertices) == 4 for p in ob.data.polygons)
    return {"result": sorted(r), "input_prep": tried, "faces": len(ob.data.polygons), "quads": nq}


def boundary_loops(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bnd = {v for v in bm.verts if v.is_boundary}
    nb = {v: [e.other_vert(v) for e in v.link_edges if e.is_boundary] for v in bnd}
    seen, out = set(), []
    for s in bnd:
        if s in seen or len(nb[s]) != 2:
            continue
        lp, prev, cur = [s], None, s
        seen.add(s)
        while True:
            nx = [w for w in nb[cur] if w is not prev and w not in seen and len(nb[w]) == 2]
            if not nx:
                break
            prev, cur = cur, nx[0]
            lp.append(cur)
            seen.add(cur)
        out.append([v.co.copy() for v in lp])
    bm.free()
    return out


def edge_ratio(pts):
    """Boundary jaggedness, mm: 90th percentile of the discrete second difference |p[i-1] - 2 p[i] + p[i+1]| along
    the loop. Insensitive to a handful of true corners; a smooth curve with ~1 cm spacing scores < 1 mm, the v1 voxel
    staircase scored 5-15 mm."""
    n = len(pts)
    d = [((pts[i - 1] - pts[i] * 2 + pts[(i + 1) % n]).length * 1000) for i in range(n)]
    return float(np.percentile(d, 90))


# ------------------------------------------------------------------------------------------------ jacket
def jacket(body, rig):
    t0 = time.time()
    EASE = {"spine": 0.034, "breast": 0.036, "pelvis": 0.034, "shoulder": 0.028, "upper_arm": 0.032,
            "forearm": 0.030, "hand": 0.03, "thigh": 0.03}
    CLEAR = {"spine": 0.014, "breast": 0.014, "pelvis": 0.018, "shoulder": 0.012, "upper_arm": 0.022,
             "forearm": 0.022}
    ob, lab = ease_volume(body, rig, lambda p: EASE.get(p, 0.02))
    ob.name = "Jacket"
    rep, F = {}, {}
    for s in ("L", "R"):                # cuffs: square to the forearm, 2 cm above the wrist; hand side removed
        h, t = bone(rig, f"DEF-forearm.{s}.001")
        d = (t - h).normalized()
        c = t - d * 0.02
        hh, ht = bone(rig, f"DEF-hand.{s}")
        F["cuff_" + s] = lambda p, c=c, d=d: (p - c).dot(d)
        rep["cuff_" + s] = level_cut(ob, F["cuff_" + s], seeds=[hh + (ht - hh) * 0.5])
    z_hem = 0.955                       # hem at the top of the hip, square to the body; lower body removed
    F["hem"] = lambda p: z_hem - p.z
    rep["hem"] = level_cut(ob, F["hem"], seeds=[(0, 0, 0.80), (0.10, 0, 0.5), (-0.10, 0, 0.5)])
    nh, _ = bone(rig, "DEF-spine.004")  # neckline: neck-base height at the back, lower at the front (-Y)
    ax = Vector((0.0, 0.012))
    def neck(p):
        above = p.z - (nh.z - 0.025 + 0.40 * p.y)
        inside = 0.125 - (Vector((p.x, p.y)) - ax).length
        return softmin(above, inside)
    F["neck"] = neck
    rep["neck"] = level_cut(ob, neck, seeds=[(0, 0, 1.78)])
    keep_largest(ob)
    manifold_fix(ob)
    tree = collision_proxy(body)
    rep["membrane_resting_frac"] = membrane(ob, tree, rig, lambda p: CLEAR.get(p, 0.012), F)
    # front opening (after the fit, so the two edges meet at the centre line): 9 mm either side, front only
    F["front"] = lambda p: softmin(0.009 - abs(p.x), -p.y - 0.02)
    rep["front"] = level_cut(ob, F["front"])
    comps = keep_largest(ob)
    fix = manifold_fix(ob)
    before = [round(edge_ratio(p), 3) for p in boundary_loops(ob) if len(p) > 12]
    q = quadriflow(ob, 9000)
    rep["snapped"] = snap_boundary(ob, tree, F)
    if "--no-drape" not in sys.argv:
        rep["drape"] = drape(ob, collision_proxy.object, F, rig)
    after = [round(edge_ratio(p), 3) for p in boundary_loops(ob) if len(p) > 12]
    REP["jacket"] = {"cuts": rep, "components_after": comps, "manifold": fix, "quadriflow": q,
                     "jag_mm_p95_before_retopo": before, "jag_mm_p95_after_retopo": after,
                     "seconds": round(time.time() - t0, 1)}
    FIELDS["jacket"] = F
    REP["jacket"]["construction"] = construct_jacket(ob, body, rig, F, tree)
    REP["jacket"]["seconds"] = round(time.time() - t0, 1)
    return ob


# ------------------------------------------------------------------------------------------------ construction
def loops_of(bm, pred):
    """Boundary edges whose two vertices satisfy pred."""
    return [e for e in bm.edges if e.is_boundary and pred(e.verts[0]) and pred(e.verts[1])]


def add_collar(ob, fields, tree, height=0.052, rows=6, clear=0.010):
    """Stand collar: rows of quads grown from the neckline, leaning in toward the neck at the base and rising
    straight at the top (the shape a stand collar's interfacing gives), kept off the neck. Returns new face ids."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    which = lambda v: min(fields, key=lambda k: abs(fields[k](v.co)))
    edges = loops_of(bm, lambda v: which(v) == "neck")
    ax = Vector((0.0, 0.012))
    new_faces = []
    for r in range(rows):
        res = bmesh.ops.extrude_edge_only(bm, edges=edges)
        nv = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
        for v in nv:
            rad = Vector((v.co.x, v.co.y)) - ax
            inward = Vector((-rad.x, -rad.y, 0)).normalized() if rad.length > 1e-6 else Vector()
            lean = 0.45 if r < 2 else 0.12
            v.co = v.co + (Vector((0, 0, 1)) + inward * lean).normalized() * (height / rows)
            loc, nor, _, _ = tree.find_nearest(v.co)
            if loc is not None and (v.co - loc).dot(nor) < clear:
                v.co = loc + nor * clear
        edges = [g for g in res["geom"] if isinstance(g, bmesh.types.BMEdge) and g.is_boundary
                 and all(v in nv for v in g.verts)]
        new_faces += [g for g in res["geom"] if isinstance(g, bmesh.types.BMFace)]
    for f in new_faces:
        f.material_index = 1                         # collar: shell fabric, own index so seams/UVs can find it
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return len(new_faces)


def add_zip_tape(ob, half=0.0032):
    """Zipper tape: the front edges (hem to collar top) extended toward the centre line, own material."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    front = lambda v: abs(v.co.x) < 0.02 and v.co.y < 0
    edges = [e for e in loops_of(bm, front)
             if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.5 * abs(e.verts[0].co.x - e.verts[1].co.x)]
    res = bmesh.ops.extrude_edge_only(bm, edges=edges)
    nv = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
    for v in nv:
        v.co.x = math.copysign(half, v.co.x)
    faces = [g for g in res["geom"] if isinstance(g, bmesh.types.BMFace)]
    for f in faces:
        f.material_index = 3
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    edge_pts = sorted([((v.co.y, v.co.z)) for v in nv], key=lambda t: t[1])
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return len(faces), edge_pts


def rib_bands(ob, fields, width=0.045, gather=0.004):
    """Hem and cuff bands (bomber construction): their faces get the rib-knit material and are gathered inward
    (a rib band is narrower than the body of the garment), tapering to nothing at the band seam."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    keys = [k for k in fields if k == "hem" or k.startswith("cuff")]
    n = 0
    for f in bm.faces:
        c = f.calc_center_median()
        if f.material_index in (0,) and any(abs(fields[k](c)) < width and (k != "hem" or abs(c.x) < 0.24) for k in keys):
            f.material_index = 2
            n += 1
    bm.normal_update()
    for v in bm.verts:
        d = min(abs(fields[k](v.co)) for k in keys)
        if d < width and any(f.material_index == 2 for f in v.link_faces):
            v.co -= v.normal * gather * (1 - d / width)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return n


def contour_segments(ob, fn, region):
    """Zero set of fn on the mesh surface as a list of (a, b, normal) segments inside region(p)."""
    me = ob.data
    out = []
    for poly in me.polygons:
        vs = [me.vertices[i].co for i in poly.vertices]
        vals = [fn(v) for v in vs]
        pts = []
        for i in range(len(vs)):
            a, b = vals[i], vals[(i + 1) % len(vs)]
            if (a < 0) != (b < 0):
                t = a / (a - b)
                pts.append(vs[i].lerp(vs[(i + 1) % len(vs)], t))
        if len(pts) == 2 and region((pts[0] + pts[1]) / 2):
            out.append((pts[0], pts[1], poly.normal.copy()))
    return out


def stitches(segs, name, mat, pitch=0.0042, dash=0.0028, r=0.00045, lift=0.0006):
    """Topstitch thread: a dash of thread (thin 4-sided prism) every `pitch` metres along the seam segments."""
    bm = bmesh.new()
    carry = 0.0
    for a, b, n in segs:
        d = b - a
        L = d.length
        if L < 1e-6:
            continue
        t = d / L
        side = n.cross(t).normalized()
        s = carry
        while s < L:
            c0 = a + t * s + n * lift
            c1 = a + t * min(L, s + dash) + n * lift
            ring = []
            for c in (c0, c1):
                ring.append([bm.verts.new(c + side * r), bm.verts.new(c + n * r), bm.verts.new(c - side * r),
                             bm.verts.new(c - n * r * 0.3)])
            for i in range(4):
                bm.faces.new((ring[0][i], ring[0][(i + 1) % 4], ring[1][(i + 1) % 4], ring[1][i]))
            s += pitch
        carry = s - L
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(mat)
    return o


def zipper_teeth(edge_pts, z0, z1, mat, pitch=0.0042):
    """Coil-free metal zipper: interlocking teeth alternating left/right along the centre line, a slider at the
    top and its pull tab hanging down. Y follows the tape (interpolated from the tape's inner edge)."""
    zs = np.array([p[1] for p in edge_pts])
    ys = np.array([p[0] for p in edge_pts])
    order = np.argsort(zs)
    zs, ys = zs[order], ys[order]
    def y_at(z):
        return float(np.interp(z, zs, ys))
    bm = bmesh.new()
    def box(c, sx, sy, sz):
        m = np.diag([sx, sy, sz, 1.0])
        m[:3, 3] = c
        bmesh.ops.create_cube(bm, size=1.0, matrix=__import__("mathutils").Matrix(m.tolist()))
    k = 0
    z = z0 + 0.004
    while z < z1 - 0.004:
        sgn = 1 if k % 2 else -1
        box((sgn * 0.0011, y_at(z) - 0.0005, z), 0.0050, 0.0030, 0.0026)
        z += pitch / 2
        k += 1
    zt = z1 - 0.012
    yt = y_at(zt) - 0.003
    box((0, yt, zt), 0.0105, 0.0055, 0.020)                   # slider body
    box((0, yt - 0.0035, zt - 0.003), 0.004, 0.0015, 0.012)   # bridge
    box((0, yt - 0.0045, zt - 0.022), 0.0075, 0.0014, 0.024)  # pull tab, hanging
    me = bpy.data.meshes.new("Zipper")
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("Zipper", me)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(mat)
    return o, k


def mat_principled(name, color, rough, metal=0.0, sheen=0.0, tex=None, tex_scale=None):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Sheen Weight"].default_value = sheen
    m.diffuse_color = (*color, 1) if not tex else (0.17, 0.17, 0.16, 1)                      # viewport/workbench colour for QA renders
    m.roughness, m.metallic = rough, metal
    if tex and (ROOT / "content/textures" / tex / "basecolor.png").exists():
        d = ROOT / "content/textures" / tex
        def img(fn, noncolor):
            n = nt.nodes.new("ShaderNodeTexImage")
            n.image = bpy.data.images.load(str(d / fn))
            if noncolor:
                n.image.colorspace_settings.name = "Non-Color"
            return n
        c = img("basecolor.png", False)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["B"].default_value = (*color, 1)
        nt.links.new(c.outputs["Color"], mix.inputs["A"])
        nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
        nt.links.new(img("roughness.png", True).outputs["Color"], b.inputs["Roughness"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(img("normal.png", True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


def bind(ob, body, rig, smooth=True, no_hand=False):
    """Skin weights copied from the body (nearest face, interpolated), limited to 4 influences, normalised, then
    smoothed on the garment so the armpit and crotch do not tear where the nearest skin changes bone.
    no_hand: hand / palm / finger weights are moved onto the distal forearm bone, so a cuff follows the forearm and
    does not twist into the wrist with the hand (clip_intersections: 25 mm cuff-into-wrist in Run/Crouch before)."""
    for vg in body.vertex_groups:
        if vg.name.startswith("DEF-") and vg.name not in ob.vertex_groups:
            ob.vertex_groups.new(name=vg.name)
    dt = ob.modifiers.new("Weights", "DATA_TRANSFER")
    dt.object, dt.use_object_transform = body, True
    dt.use_vert_data, dt.data_types_verts = True, {"VGROUP_WEIGHTS"}
    dt.vert_mapping = "POLYINTERP_NEAREST"
    dt.layers_vgroup_select_src, dt.layers_vgroup_select_dst = "ALL", "NAME"
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.modifier_move_to_index(modifier=dt.name, index=0)
    bpy.ops.object.modifier_apply(modifier=dt.name)
    for vg in list(ob.vertex_groups):
        if not vg.name.startswith("DEF-"):
            ob.vertex_groups.remove(vg)
    if no_hand:
        for vg in list(ob.vertex_groups):
            n = vg.name
            if not n.startswith(("DEF-hand", "DEF-palm", "DEF-f_", "DEF-thumb")):
                continue
            sd = n[-1] if n[-2] == "." else n.rsplit(".", 2)[-2][-1]
            dst = ob.vertex_groups.get(f"DEF-forearm.{sd}.001") or ob.vertex_groups.get(f"DEF-forearm.{sd}")
            for v in ob.data.vertices:
                for g in v.groups:
                    if g.group == vg.index and g.weight > 0:
                        dst.add([v.index], g.weight, "ADD")
            ob.vertex_groups.remove(vg)
    if smooth:                          # weight smoothing over the garment's own edges (numpy; the operator needs
        me = ob.data                    # weight-paint context)
        G = len(ob.vertex_groups)
        W = np.zeros((len(me.vertices), G))
        for v in me.vertices:
            for g in v.groups:
                W[v.index, g.group] = g.weight
        _, E = mesh_arrays(me)
        deg = np.bincount(E.ravel(), minlength=len(W)).astype(float)[:, None]
        for _ in range(4):
            S = np.zeros_like(W)
            np.add.at(S, E[:, 0], W[E[:, 1]])
            np.add.at(S, E[:, 1], W[E[:, 0]])
            W = 0.5 * W + 0.5 * S / np.maximum(deg, 1)
        for gi, vg in enumerate(ob.vertex_groups):
            nz = np.nonzero(W[:, gi] > 1e-4)[0]
            vg.remove(list(range(len(W))))
            for i in nz:
                vg.add([int(i)], float(W[i, gi]), "REPLACE")
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
    bpy.ops.object.vertex_group_clean(group_select_mode="ALL", limit=0.001)
    m = ob.modifiers.new("Armature", "ARMATURE")
    m.object = rig
    ob.parent = rig
    ob.matrix_parent_inverse = rig.matrix_world.inverted()


def construct_jacket(ob, body, rig, F, tree):
    rep = {}
    ob.data.materials.clear()
    M = {"shell": mat_principled("M_Jacket_Shell", (1, 1, 1), 0.82, sheen=0.3, tex="jacket_canvas"),
         "rib": mat_principled("M_Jacket_Rib", (1, 1, 1), 0.9, sheen=0.4, tex="rib_knit"),
         "tape": mat_principled("M_Zip_Tape", (0.05, 0.05, 0.05), 0.75, sheen=0.2),
         "lining": mat_principled("M_Jacket_Lining", (0.12, 0.13, 0.12), 0.55),
         "metal": mat_principled("M_Zip_Metal", (0.30, 0.29, 0.27), 0.38, metal=1.0),
         "thread": mat_principled("M_Thread", (0.30, 0.31, 0.27), 0.7, sheen=0.3)}
    for k in ("shell", "shell", "rib", "tape", "lining"):          # 0 body, 1 collar, 2 rib, 3 tape, 4 lining
        ob.data.materials.append(M[k])
    z_top_before = max(v.co.z for v in ob.data.vertices)
    rep["collar_faces"] = add_collar(ob, F, tree)
    rep["rib_faces"] = rib_bands(ob, F)
    rep["tape_faces"], edge_pts = add_zip_tape(ob)
    zc = [p[1] for p in edge_pts]
    zip_o, rep["zip_teeth"] = zipper_teeth(edge_pts, min(zc), max(zc), M["metal"])
    # seams (topstitched): shoulder, armhole, side, band seams, collar seam, both sides of the zipper
    segs = []
    sh = {s: bone(rig, f"DEF-upper_arm.{s}") for s in "LR"}
    for s, sg in (("L", 1), ("R", -1)):
        h, t = sh[s]
        d = (t - h).normalized()
        j = h + d * 0.035
        segs += contour_segments(ob, lambda p, j=j, d=d: (p - j).dot(d), lambda p, j=j: (p - j).length < 0.17)
        segs += contour_segments(ob, lambda p: p.y - 0.035, lambda p, sg=sg: p.z > 1.38 and 0.07 < sg * p.x < 0.20)
        segs += contour_segments(ob, lambda p: p.y - 0.01, lambda p, sg=sg, j=j: sg * p.x > 0.08 and p.z < j.z - 0.07
                                 and (p - j).dot(d) < 0)
    hem = F["hem"]
    segs += contour_segments(ob, lambda p: hem(p) + 0.045, lambda p: abs(p.x) < 0.24)
    for k in ("cuff_L", "cuff_R"):
        segs += contour_segments(ob, lambda p, k=k: F[k](p) + 0.045, lambda p: True)
    segs += contour_segments(ob, lambda p: F["neck"](p) - 0.006, lambda p: p.z > 1.3)
    for sg in (1, -1):
        segs += contour_segments(ob, lambda p, sg=sg: sg * p.x - 0.020, lambda p: p.y < -0.03 and p.z > hem_z(F) + 0.005)
    st = stitches(segs, "Jacket_Stitches", M["thread"])
    rep["stitch_segments"] = len(segs)
    rep["stitch_tris"] = len(st.data.polygons) * 2
    # UVs: world-scale box projection (fabric weave at real size), then thickness: shell out, lining in
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.cube_project(cube_size=0.35, correct_aspect=True, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    uv = ob.data.uv_layers.active.data
    for poly in ob.data.polygons:                                # rib knit: ~5 mm rib pitch
        if poly.material_index == 2:
            for li in poly.loop_indices:
                uv[li].uv = uv[li].uv * 2.2
    so = ob.modifiers.new("Thickness", "SOLIDIFY")
    so.thickness, so.offset = 0.0035, -1.0
    so.use_rim, so.use_even_offset = True, False
    so.material_offset = 4                                       # inner surface -> lining (slot 4)
    so.material_offset_rim = 0
    bpy.ops.object.shade_smooth()
    for o in (ob, zip_o, st):
        bind(o, body, rig, smooth=(o is ob), no_hand=True)
    rep["tris"] = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) * (2 if o is ob else 1)
                   for o in (ob, zip_o, st)}
    return rep


def hem_z(F):
    return 0.955


# ------------------------------------------------------------------------------------------------ jeans
def surface_path(ob, pts, view):
    """Project a polyline drawn in the front (view=+1: seen from -Y) or back (view=-1) elevation onto the garment
    surface by ray casting; returns stitch segments (a, b, normal)."""
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(ob, dg)
    hits = []
    for x, z in pts:
        o = Vector((x, -0.6 * view, z))
        loc, nor, _, _ = tree.ray_cast(o, Vector((0, view, 0)))
        hits.append((loc, nor) if loc is not None else None)
    segs = []
    for a, b in zip(hits, hits[1:]):
        if a and b and (a[0] - b[0]).length < 0.05:
            segs.append((a[0], b[0], a[1]))
    return segs


def poly(*pts, n=6):
    """Densify a polyline (x, z) so its projection follows the surface."""
    out = []
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        for i in range(n):
            t = i / n
            out.append((x0 + (x1 - x0) * t, z0 + (z1 - z0) * t))
    out.append(pts[-1])
    return out


def arc(cx, cz, r, a0, a1, n=12):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cz + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def offset_segs(segs, d):
    """A second, parallel stitch row (double topstitching) d metres to the side of the first."""
    out = []
    for a, b, n in segs:
        t = (b - a).normalized()
        sd = n.cross(t).normalized() * d
        out.append((a + sd, b + sd, n))
    return out


def small_parts(specs, name, mat):
    """Rivets/buttons: (location, normal, radius, height) -> one mesh of short cylinders."""
    bm = bmesh.new()
    for loc, nor, r, h in specs:
        q = Vector((0, 0, 1)).rotation_difference(nor).to_matrix().to_4x4()
        q.translation = loc + nor * (h / 2)
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=r, radius2=r * 0.85, depth=h, matrix=q)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(mat)
    return o


def belt_loops(ob, specs, mat, w=0.011, h=0.048, t=0.0025, lift=0.0004):
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(ob, dg)
    bm = bmesh.new()
    n = 0
    for x, z, view in specs:
        loc, nor, _, _ = tree.ray_cast(Vector((x, -0.6 * view, z)), Vector((0, view, 0)))
        if loc is None:
            continue
        up = Vector((0, 0, 1))
        side = up.cross(nor).normalized()
        up = nor.cross(side).normalized()
        m = __import__("mathutils").Matrix((side * w, up * h, nor * t)).transposed().to_4x4()
        m.translation = loc + nor * (lift + t / 2)
        bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        n += 1
    me = bpy.data.meshes.new("Jeans_BeltLoops")
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("Jeans_BeltLoops", me)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(mat)
    return o, n


def jeans(body, rig):
    t0 = time.time()
    EASE = {"pelvis": 0.022, "spine": 0.020, "thigh": 0.024, "shin": 0.030, "foot": 0.03}
    CLEAR = {"pelvis": 0.008, "spine": 0.008, "thigh": 0.013, "shin": 0.022, "foot": 0.022}
    ob, lab = ease_volume(body, rig, lambda p: EASE.get(p, 0.02))
    ob.name = "Jeans"
    rep, F = {}, {}
    zw = 0.990                                          # mid-rise: front 1.5 cm lower than back
    F["waist"] = lambda p: p.z - (zw + 0.09 * p.y)
    rep["waist"] = level_cut(ob, F["waist"], seeds=[(0, 0, 1.40)])
    keep_largest(ob)                                    # arms/hands below the waist are separate tubes
    z_hem = 0.088                                       # just above the shoe collar (shoes are separate meshes)
    F["hem"] = lambda p: z_hem - p.z
    rep["hem"] = level_cut(ob, F["hem"], seeds=[(0.10, -0.05, 0.02), (-0.10, -0.05, 0.02)])
    keep_largest(ob)
    manifold_fix(ob)
    tree = collision_proxy(body)
    def jclear(pn, co):                                  # straight leg: below the calf the leg stops following the
        c = CLEAR.get(pn, 0.010)                         # shin and hangs to a ~19 cm hem opening
        if pn in ("shin", "foot") and co[2] < 0.36:
            c += 0.012 * (0.36 - co[2]) / 0.27
        return c
    rep["membrane_resting_frac"] = membrane(ob, tree, rig, jclear, F)
    fix = manifold_fix(ob)
    q = quadriflow(ob, 7000)
    rep["snapped"] = snap_boundary(ob, tree, F, clear=0.008)
    if "--no-drape" not in sys.argv:
        rep["drape"] = drape(ob, collision_proxy.object, F, rig, frames=48, grow=0.03, bending=4.0,
                             pin_fn=lambda p: F["waist"](p) > -0.07 or abs(p.x) < 0.035 and p.z > 0.80
                             or F["hem"](p) > -0.03,
                             grow_parts=("shin",),
                             colliders=[bpy.data.objects[n] for n in ("Shoe.L", "Shoe.R") if n in bpy.data.objects])
    after = [round(edge_ratio(p), 3) for p in boundary_loops(ob) if len(p) > 12]
    # ---- construction
    ob.data.materials.clear()
    M = {"denim": mat_principled("M_Jeans_Denim", (1, 1, 1), 0.85, sheen=0.2, tex="denim"),
         "thread": mat_principled("M_Jeans_Thread", (0.72, 0.52, 0.22), 0.6, sheen=0.3),   # classic copper-gold
         "rivet": mat_principled("M_Jeans_Rivet", (0.55, 0.38, 0.22), 0.35, metal=1.0),
         "lining": mat_principled("M_Jeans_Inside", (0.32, 0.36, 0.44), 0.9)}
    for k in ("denim", "denim", "lining"):              # 0 body, 1 waistband, 2 inside
        ob.data.materials.append(M[k])
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    nb = 0
    for f in bm.faces:
        if F["waist"](f.calc_center_median()) > -0.042:
            f.material_index = 1
            nb += 1
    bm.normal_update()
    for v in bm.verts:                                  # waistband sits proud: it is two layers + interfacing
        d = F["waist"](v.co)
        if d > -0.045:
            v.co += v.normal * 0.0018
    bm.to_mesh(ob.data)
    bm.free()
    rep["waistband_faces"] = nb
    W = lambda z: zw + 0.09 * 0.0 + z                  # elevation helper (z relative to the waist at the side)
    segs = []
    segs += contour_segments(ob, lambda p: F["waist"](p) + 0.040, lambda p: True)          # band bottom seam
    segs += contour_segments(ob, lambda p: F["waist"](p) + 0.004, lambda p: True)          # band top edge stitch
    segs += contour_segments(ob, lambda p: F["hem"](p) - 0.015, lambda p: True)            # hem
    for sg in (1, -1):                       # felled inseam (the outseam is a plain, un-topstitched seam on jeans)
        segs += contour_segments(ob, lambda p: p.y - 0.004,
                                 lambda p, sg=sg: 0.0 < sg * p.x < 0.11 and p.z < 0.80)
    fr = []                                                                                   # front, seen from -Y
    for sg in (1, -1):                                                                        # scoop pockets
        fr += surface_path(ob, [(sg * x, z) for x, z in arc(0.165, zw - 0.006, 0.090, 180, 268, 14)], +1)
    coin = poly((-0.105, zw - 0.045), (-0.060, zw - 0.045), (-0.058, zw - 0.105), (-0.108, zw - 0.100), n=5)
    fr += surface_path(ob, coin, +1)
    fly = poly((-0.002, zw - 0.045), (-0.036, zw - 0.045), (-0.036, zw - 0.165), n=6) + \
        [(x, z) for x, z in arc(-0.012, zw - 0.165, 0.024, 180, 300, 8)]                    # J-stitch
    fr += surface_path(ob, fly, +1)
    fr += surface_path(ob, poly((0.0, zw - 0.045), (0.0, zw - 0.215), n=10), +1)            # centre front seam
    bk = []                                                                                   # back, seen from +Y
    bk += surface_path(ob, poly((0.175, zw - 0.050), (0.0, zw - 0.105), (-0.175, zw - 0.050), n=12), -1)   # yoke
    for cx in (0.088, -0.088):                                                                # back pockets
        pk = poly((cx - 0.070, zw - 0.090), (cx + 0.070, zw - 0.090), (cx + 0.064, zw - 0.225),
                  (cx, zw - 0.252), (cx - 0.064, zw - 0.225), (cx - 0.070, zw - 0.090), n=6)
        bk += surface_path(ob, pk, -1)
    bk += surface_path(ob, poly((0.0, zw - 0.105), (0.0, zw - 0.30), n=10), -1)             # centre back seam
    pocket_rows = fr + bk
    segs += pocket_rows + offset_segs(pocket_rows, 0.0055)                                   # double topstitch
    st = stitches(segs, "Jeans_Stitches", M["thread"], pitch=0.0045, dash=0.003, r=0.0005)
    rep["stitch_segments"] = len(segs)
    # rivets at the front pocket corners, coin pocket; shank button at the band
    dg = bpy.context.evaluated_depsgraph_get()
    jt = BVHTree.FromObject(ob, dg)
    def hit(x, z, view):
        loc, nor, _, _ = jt.ray_cast(Vector((x, -0.6 * view, z)), Vector((0, view, 0)))
        return loc, nor
    rv = []
    for x, z in ((0.075, zw - 0.050), (-0.075, zw - 0.050), (0.165, zw - 0.098), (-0.165, zw - 0.098),
                 (-0.060, zw - 0.048), (-0.105, zw - 0.048)):
        loc, nor = hit(x, z, +1)
        if loc is not None:
            rv.append((loc, nor, 0.0032, 0.002))
    loc, nor = hit(0.0, zw - 0.020, +1)
    if loc is not None:
        rv.append((loc, nor, 0.0085, 0.0035))
    rivets = small_parts(rv, "Jeans_Rivets", M["rivet"])
    loops, rep["belt_loops"] = belt_loops(ob, [(0.095, zw - 0.022, +1), (-0.095, zw - 0.022, +1),
                                               (0.165, zw - 0.022, +1), (-0.165, zw - 0.022, +1),
                                               (0.0, zw - 0.018, -1)], M["denim"])
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.cube_project(cube_size=0.30, correct_aspect=True, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    so = ob.modifiers.new("Thickness", "SOLIDIFY")
    so.thickness, so.offset, so.use_rim = 0.003, -1.0, True
    so.material_offset = 2
    bpy.ops.object.shade_smooth()
    for o in (ob, st, rivets, loops):
        bind(o, body, rig, smooth=(o is ob))
    FIELDS["jeans"] = F
    REP["jeans"] = {"cuts": rep, "manifold": fix, "quadriflow": q, "jag_mm_p90": after,
                    "tris": {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) * (2 if o is ob else 1)
                             for o in (ob, st, rivets, loops)}, "seconds": round(time.time() - t0, 1)}
    return ob


def rebuild_body_mask(body, rig, margin=0.02):
    """Hide exactly the skin the v2 garments cover (their own cut fields, `margin` inside every opening), so no
    skin pokes through cloth in motion and no hole shows at a cuff, collar or hem. Socks area keeps v1's mask."""
    me = body.data
    V = np.array([(body.matrix_world @ v.co)[:] for v in me.vertices])
    lab, _ = bone_labels(V, rig)
    limb = np.array([part(l)[0] in ("hand", "f_", "thumb", "palm") for l in lab])
    old = body.vertex_groups.get("Hidden_Cloth")
    oldw = np.zeros(len(V), bool)
    if old:
        for v in me.vertices:
            for g in v.groups:
                if g.group == old.index and g.weight > 0.5:
                    oldw[v.index] = True
    hide = np.zeros(len(V), bool)
    J, D = FIELDS.get("jacket"), FIELDS.get("jeans")
    for i, p in enumerate(V):
        if limb[i]:
            continue
        q = Vector(p)
        if J and p[2] < 1.50 and all(J[k](q) < -margin for k in ("hem", "cuff_L", "cuff_R", "neck")):
            hide[i] = True
        if D and D["waist"](q) < -margin and D["hem"](q) < -margin and part(lab[i])[0] not in ("forearm", "upper_arm"):
            hide[i] = True
    hide |= oldw & (V[:, 2] < 0.12)
    if old:
        body.vertex_groups.remove(old)
    vg = body.vertex_groups.new(name="Hidden_Cloth")
    vg.add([int(i) for i in np.nonzero(hide)[0]], 1.0, "REPLACE")
    mk = body.modifiers.get("Mask_Cloth")
    if mk:
        mk.vertex_group = "Hidden_Cloth"
    return {"hidden_verts": int(hide.sum()), "was": int(oldw.sum())}


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    # base: the rigged v1 outfit (body, shirt, socks, shoes); v1 jacket/zipper/jeans are replaced. v1 is kept in
    # backup/protagonist_v1_reviewed_0112/ and build/protagonist/outfit_v1.blend.
    src = ROOT / "build/protagonist/outfit_v1.blend"
    if not src.exists():
        import shutil
        shutil.copy(ROOT / "build/protagonist/outfit.blend", src)
    bpy.ops.wm.open_mainfile(filepath=str(src))
    body, rig = bpy.data.objects["Body"], bpy.data.objects["rig"]
    masks = [m for m in body.modifiers if m.type == "MASK"]
    for m in masks:                     # fitting/weights need the whole skin, not the cloth-masked render body
        m.show_viewport = False
    if what in ("jacket", "all"):
        for n in ("Jacket", "Zipper.L", "Zipper.R"):
            if n in bpy.data.objects:
                bpy.data.objects.remove(bpy.data.objects[n])
        jacket(body, rig)
    if what in ("jeans", "all"):
        if "Jeans" in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects["Jeans"])
        jeans(body, rig)
    # the v1 shirt is not visible under the zipped jacket and was the remaining poke-through source
    removed = []
    for o in list(bpy.data.objects):
        if o.name == "Shirt" or o.name.startswith("Button_"):
            removed.append(o.name)
            bpy.data.objects.remove(o)
    REP["removed_hidden_objects"] = removed
    REP["body_mask"] = rebuild_body_mask(body, rig)
    for m in masks:
        m.show_viewport = True
    for o in list(bpy.data.objects):
        if o.name.startswith(("EaseVolume", "CollisionProxy")):
            bpy.data.objects.remove(o)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "build/protagonist/outfit_v2.blend"))
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "build/protagonist/outfit.blend"))   # input of build_anims
    (ROOT / "content/game/protagonist/garments_v2_report.json").write_text(json.dumps(REP, indent=1))
    print("@@JSON@@" + json.dumps(REP))


if __name__ == "__main__":
    main()
