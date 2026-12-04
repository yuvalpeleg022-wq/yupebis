#!/usr/bin/env python3
"""Protagonist stage 3: separate, rigged garments on the skinned body (bpy 5.1.2 module).

    python3 -I tools/protagonist/build_outfit.py

Input : build/protagonist/body_rigged.blend (stage 1+2), content/textures/{cotton_shirt,jacket_canvas,denim}/,
        content/source/ai/shoe.glb (3D AI Studio)
Output: build/protagonist/outfit.blend, content/game/protagonist/outfit_report.json

Garments are real geometry, never paint on the body (vendored EL4CTEO blender-clothing garment.py):
  region from the body's own deform weights -> shell pushed out by the ease offset -> Solidify thickness ->
  weights copied from the body (Data Transfer, 4 influences) -> Armature modifier -> body faces under the cloth
  masked (Mask modifier; removed on export) -> poke-through check in the rest pose and in stress poses.
  shirt   cotton, 6 mm ease, 2 mm, long sleeves to the wrist, 6 buttons on the placket
  jacket  waxed canvas, 18 mm ease over the shirt, 4 mm, open front with two zipper tapes + pull
  jeans   denim, 8 mm ease, 3 mm, waist to the ankle
  socks   knit, 2 mm ease, ankle band visible between hem and shoe
  shoes   3D AI Studio shoe, fitted to each foot's measured length/width, rigid to DEF-foot / DEF-toe
Fabric UVs: cube projection at real-world scale (cube 0.35 m) so the weave has one physical size everywhere.
"""
import json
import math
import sys
import time
from pathlib import Path

import bpy  # noqa: I001
import bmesh
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
SK = ROOT / ".claude/skills"
sys.path.insert(0, str(SK / "blender-clothing/scripts"))
sys.path.insert(0, str(SK / "blender-character-rigging/scripts"))
import garment  # noqa: E402  (vendored EL4CTEO)

SETS = {
    "torso": ("DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-breast", "DEF-shoulder"),
    "hips": ("DEF-spine",),
    "arm": ("DEF-upper_arm", "DEF-forearm"),
    "hand": ("DEF-hand", "DEF-palm", "DEF-f_", "DEF-thumb"),
    "leg": ("DEF-pelvis", "DEF-thigh", "DEF-shin"),
    "foot": ("DEF-foot", "DEF-toe"),
    "head": ("DEF-spine.004", "DEF-spine.005", "DEF-spine.006"),
}


def set_weights(body):
    n = len(body.data.vertices)
    idx = {g.index: g.name for g in body.vertex_groups}
    out = {k: np.zeros(n) for k in SETS}
    for v in body.data.vertices:
        for g in v.groups:
            name = idx[g.group]
            for k, prefixes in SETS.items():
                if any(name == p or name.startswith(p + ".") or (p.endswith("_") and name.startswith(p)) for p in prefixes):
                    out[k][v.index] += g.weight
    return out


def make_proxy(body, rig, voxel=0.009):
    """Clean garment source: voxel remesh of the scan body (closed, uniform quads, consistent normals) +
    the body's deform weights copied over. The AI scan's decimated slivers made Solidify spike."""
    px = body.copy()
    px.data = body.data.copy()
    px.name = "GarmentProxy"
    bpy.context.scene.collection.objects.link(px)
    px.modifiers.clear()
    px.data.shape_keys and px.shape_key_clear()
    for vg in list(px.vertex_groups):
        if not vg.name.startswith("DEF-"):
            px.vertex_groups.remove(vg)
    bpy.ops.object.select_all(action="DESELECT")
    px.select_set(True)
    bpy.context.view_layer.objects.active = px
    px.data.remesh_voxel_size = voxel
    px.data.use_remesh_fix_poles = True
    bpy.ops.object.voxel_remesh()
    sm = px.modifiers.new("Smooth", "SMOOTH")
    sm.factor, sm.iterations = 0.5, 4
    bpy.ops.object.modifier_apply(modifier=sm.name)
    for vg in body.vertex_groups:
        if vg.name.startswith("DEF-") and vg.name not in px.vertex_groups:
            px.vertex_groups.new(name=vg.name)
    dt = px.modifiers.new("W", "DATA_TRANSFER")
    dt.object, dt.use_object_transform = body, True
    dt.use_vert_data, dt.data_types_verts = True, {"VGROUP_WEIGHTS"}
    dt.vert_mapping = "POLYINTERP_NEAREST"
    dt.layers_vgroup_select_src, dt.layers_vgroup_select_dst = "ALL", "NAME"
    bpy.ops.object.modifier_apply(modifier=dt.name)
    am = px.modifiers.new("Armature", "ARMATURE")
    am.object = rig
    return px


LOOSE = {"Socks": 3, "Jeans": 25, "Shirt": 25, "Jacket": 45}   # smoothing passes: how much anatomy the cloth bridges


def loosen(g, proxy, ease, iters):
    """Cloth bridges anatomy instead of following every muscle: an iterated membrane. Each pass smooths the
    shell one step (umbrella), then pushes only vertices closer than the ease back out along the body normal.
    Hollows (between pecs/abs, small of the back) fill in; convex hard points (shoulders, chest) hold it up."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(proxy, dg)
    bm = bmesh.new()
    bm.from_mesh(g.data)
    bnd = {v.index for v in bm.verts if v.is_boundary}
    pushed = 0
    for _ in range(iters):
        bmesh.ops.smooth_vert(bm, verts=[v for v in bm.verts if v.index not in bnd], factor=0.5,
                              use_axis_x=True, use_axis_y=True, use_axis_z=True)
        for v in bm.verts:
            loc, nor, _, _ = tree.find_nearest(v.co)
            if loc is None:
                continue
            d = (v.co - loc).dot(nor)
            if d < ease:
                v.co = loc + nor * ease
                pushed += 1
    bm.to_mesh(g.data)
    bm.free()
    g.data.update()
    return pushed


def hang(g, groups, slope, zmax=None, nth=40, dz=0.01, side=None):
    """Cloth falls from its support points: in cylindrical coordinates about the part's vertical axis, the
    radius in each direction may shrink going down by at most `slope` m per m (a jacket drops straight from
    the chest instead of dipping into the abs; denim falls from the thigh/calf). Only ever pushes outward."""
    me = g.data
    gi = [vg.index for vg in g.vertex_groups if any(vg.name.startswith(k) for k in groups)]
    w = np.zeros(len(me.vertices))
    for v in me.vertices:
        w[v.index] = sum(x.weight for x in v.groups if x.group in gi)
    V = np.array([v.co[:] for v in me.vertices])
    sel = w > 0.5
    if side is not None:
        sel &= side * V[:, 0] > 0
    if zmax is not None:
        sel &= V[:, 2] < zmax
    if sel.sum() < 50:
        return 0
    P = V[sel]
    zb = np.floor(P[:, 2] / dz).astype(int)
    cx, cy = {}, {}
    for b in np.unique(zb):
        m = zb == b
        cx[b], cy[b] = P[m, 0].mean(), P[m, 1].mean()
    bs = sorted(cx)
    def sm(d, k=6):                                  # centre line smoothed along height (no slice jitter)
        a = np.array([d[b] for b in bs])
        pad = np.pad(a, k, mode="edge")
        return dict(zip(bs, np.convolve(pad, np.ones(2 * k + 1) / (2 * k + 1), "valid")))
    cx, cy = sm(cx), sm(cy)
    C = np.array([[cx[b], cy[b]] for b in zb])
    rel = P[:, :2] - C
    th = ((np.arctan2(rel[:, 1], rel[:, 0]) + np.pi) / (2 * np.pi) * nth).astype(int) % nth
    r = np.linalg.norm(rel, axis=1)
    z0, z1 = zb.min(), zb.max()
    R = np.zeros((z1 - z0 + 1, nth))
    np.maximum.at(R, (zb - z0, th), r)
    for i in range(len(R)):                          # fill empty bins from neighbours, then soften around
        if (R[i] == 0).any() and (R[i] > 0).any():
            R[i][R[i] == 0] = R[i][R[i] > 0].min()
    Rp = np.concatenate([R[:, -2:], R, R[:, :2]], axis=1)
    R = np.maximum(R, sum(Rp[:, j:j + nth] for j in range(5)) / 5)
    env = R.copy()
    for i in range(len(env) - 2, -1, -1):          # top -> down
        env[i] = np.maximum(env[i], env[i + 1] - slope * dz)
    for _ in range(3):                               # soften the envelope along height too
        env[1:-1] = np.maximum(env[1:-1], (env[:-2] + env[1:-1] + env[2:]) / 3)
    tgt = env[zb - z0, th]
    k = np.where(r > 1e-6, np.maximum(tgt, r) / np.maximum(r, 1e-6), 1.0)
    V[np.nonzero(sel)[0], 0] = C[:, 0] + rel[:, 0] * k
    V[np.nonzero(sel)[0], 1] = C[:, 1] + rel[:, 1] * k
    me.vertices.foreach_set("co", V.ravel())
    me.update()
    return int((k > 1.001).sum())


def bone_labels(ob, rig):
    """Nearest DEF bone segment for every vertex (+ normalised position t along it): geometry, not weights,
    so hand weights bleeding up the forearm no longer cut the sleeves at the elbow."""
    V = np.array([(ob.matrix_world @ v.co)[:] for v in ob.data.vertices])
    names, best, bt = [], np.full(len(V), 1e9), np.zeros(len(V))
    lab = np.full(len(V), -1)
    for b in rig.data.bones:
        if not b.name.startswith("DEF-"):
            continue
        h = np.array((rig.matrix_world @ b.head_local)[:]); t = np.array((rig.matrix_world @ b.tail_local)[:])
        d = t - h; L2 = max(float(d @ d), 1e-9)
        tt = np.clip(((V - h) @ d) / L2, 0, 1)
        dist = np.linalg.norm(V - (h + tt[:, None] * d), axis=1)
        sel = dist < best
        best[sel], bt[sel], lab[sel] = dist[sel], tt[sel], len(names)
        names.append(b.name)
    return [names[i] for i in lab], bt, V


def region_group(body, name, mask):
    vg = body.vertex_groups.get(name) or body.vertex_groups.new(name=name)
    vg.add([int(i) for i in np.nonzero(mask)[0]], 1.0, "REPLACE")
    return name


def fabric_material(name, tex, rough_scale=1.0, tint=None):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    d = ROOT / "content/textures" / tex
    def img(fn, noncolor):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(str(d / fn))
        if noncolor:
            n.image.colorspace_settings.name = "Non-Color"
        return n
    c = img("basecolor.png", False)
    if tint:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["B"].default_value = (*tint, 1)
        nt.links.new(c.outputs["Color"], mix.inputs["A"])
        nt.links.new(mix.outputs["Result"], b.inputs["Base Color"])
    else:
        nt.links.new(c.outputs["Color"], b.inputs["Base Color"])
    r = img("roughness.png", True)
    nt.links.new(r.outputs["Color"], b.inputs["Roughness"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 1.0
    nt.links.new(img("normal.png", True).outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Specular IOR Level"].default_value = 0.35
    b.inputs["Sheen Weight"].default_value = 0.25          # fabric fuzz (exported as KHR sheen where supported)
    return m


def world_uv(ob, cube=0.35):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.cube_project(cube_size=cube, correct_aspect=True, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")


def smooth_boundary(g, proxy, ease, iters=40, ring=2):
    """Open edges (neck, cuffs, hems, the jacket front) inherit the voxel proxy's stair steps when a region is cut.
    Relax every boundary loop as a 1-D curve (each boundary vertex toward the mean of its two boundary neighbours),
    let the first `ring` rows of faces follow with a gentler umbrella smooth, then put the moved vertices back at
    the garment's ease distance from the body so the hem neither sinks in nor floats."""
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromObject(proxy, bpy.context.evaluated_depsgraph_get())
    bm = bmesh.new()
    bm.from_mesh(g.data)
    bnd = [v for v in bm.verts if v.is_boundary]
    nb = {v: [e.other_vert(v) for e in v.link_edges if e.is_boundary] for v in bnd}
    rows, seen = [], set(bnd)
    front = set(bnd)
    for _ in range(ring):
        nxt = {w for v in front for e in v.link_edges for w in (e.other_vert(v),) if w not in seen}
        rows.append(list(nxt))
        seen |= nxt
        front = nxt
    moved = set(bnd)
    for _ in range(iters):
        new = {v: v.co * 0.5 + (sum((w.co for w in nb[v]), Vector()) / len(nb[v])) * 0.5 for v in bnd if len(nb[v]) == 2}
        for v, c in new.items():
            v.co = c
        for k, row in enumerate(rows):
            bmesh.ops.smooth_vert(bm, verts=row, factor=0.35 / (k + 1), use_axis_x=True, use_axis_y=True, use_axis_z=True)
            moved |= set(row)
    for v in moved:
        loc, nor, _, _ = tree.find_nearest(v.co)
        if loc is not None:
            d = (v.co - loc).dot(nor)
            if d < ease:
                v.co = loc + nor * ease
    bm.to_mesh(g.data)
    bm.free()
    g.data.update()
    return len(bnd)


def apply_mods(ob, keep=("Armature",)):
    bpy.context.view_layer.objects.active = ob
    for m in list(ob.modifiers):
        if m.type in ("SOLIDIFY", "SUBSURF", "DATA_TRANSFER"):
            bpy.ops.object.modifier_apply(modifier=m.name)


def open_front(jacket, half_gap=0.035):
    """Cut the jacket open at the front centre (x ~ 0, front half), return the two edge loops' points."""
    bm = bmesh.new()
    bm.from_mesh(jacket.data)
    kill = [f for f in bm.faces if abs(f.calc_center_median().x) < half_gap and f.calc_center_median().y < -0.02
            and f.calc_center_median().z > 0.80]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    edge_pts = {1: [], -1: []}
    for e in bm.edges:
        if e.is_boundary:
            c = (e.verts[0].co + e.verts[1].co) / 2
            if c.y < -0.02 and c.z > 0.82 and abs(c.x) < half_gap * 2.2:
                edge_pts[1 if c.x > 0 else -1].append(c.copy())
    bm.to_mesh(jacket.data)
    bm.free()
    return edge_pts, len(kill)


def strip_along(points, name, width=0.012, depth=0.004, mat=None):
    """Zipper tape: a thin box strip following a sorted edge polyline."""
    pts = sorted(points, key=lambda p: p.z)
    if len(pts) < 2:
        return None
    # thin to every ~2 cm
    keep, last = [], None
    for p in pts:
        if last is None or (p - last).length > 0.02:
            keep.append(p)
            last = p
    bm = bmesh.new()
    prev = None
    for p in keep:
        q = p + Vector((0, -0.004, 0))
        vs = [bm.verts.new(q + Vector((dx, dy, 0))) for dx, dy in ((-width / 2, 0), (width / 2, 0), (width / 2, depth), (-width / 2, depth))]
        if prev:
            for i in range(4):
                bm.faces.new((prev[i], prev[(i + 1) % 4], vs[(i + 1) % 4], vs[i]))
        prev = vs
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if mat:
        ob.data.materials.append(mat)
    return ob


def metal(name, color, rough=0.35):
    m = bpy.data.materials.new(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = 1.0
    b.inputs["Roughness"].default_value = rough
    return m


def plastic(name, color, rough=0.45):
    m = bpy.data.materials.new(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    return m


def buttons(shirt, n, z0, z1, mat):
    """Buttons on the placket: ray-cast the shirt from the front at x=0 for each height."""
    obs = []
    dg = bpy.context.evaluated_depsgraph_get()
    se = shirt.evaluated_get(dg)
    for i in range(n):
        z = z0 + (z1 - z0) * i / (n - 1)
        hit, loc, nor, _ = se.ray_cast(Vector((0.0, -0.5, z)), Vector((0, 1, 0)))
        if not hit:
            continue
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.0055, depth=0.0025,
                                            location=loc + nor * 0.0015)
        b = bpy.context.object
        b.rotation_euler = Vector((0, 0, 1)).rotation_difference(nor).to_euler()
        b.name = f"Button_{i}"
        b.data.materials.append(mat)
        obs.append(b)
    return obs


def rigid_bind(ob, rig, bone):
    vg = ob.vertex_groups.new(name=bone)
    vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
    m = ob.modifiers.new("Armature", "ARMATURE")
    m.object = rig
    ob.parent = rig
    ob.matrix_parent_inverse = rig.matrix_world.inverted()


def fit_shoes(body, rig, W, rep):
    bpy.ops.import_scene.gltf(filepath=str(ROOT / "content/source/ai/shoe.glb"))
    src = [o for o in bpy.context.selected_objects if o.type == "MESH"][0]
    bpy.ops.object.select_all(action="DESELECT")
    src.select_set(True)
    bpy.context.view_layer.objects.active = src
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    me = src.data
    m = src.modifiers.new("Dec", "DECIMATE")
    m.ratio = min(1.0, 6000 / max(1, len(me.polygons)))
    bpy.ops.object.modifier_apply(modifier=m.name)
    V = np.array([v.co[:] for v in me.vertices])
    ext = V.max(0) - V.min(0)
    long_axis = int(np.argmax(ext[:2]))
    # orient: length along -Y (toes forward). The toe end is the lower/flatter end: use the end whose top is lower.
    if long_axis == 0:
        src.rotation_euler = (0, 0, math.radians(90))
        bpy.ops.object.transform_apply(rotation=True)
        V = np.array([v.co[:] for v in me.vertices])
    y0, y1 = V[:, 1].min(), V[:, 1].max()
    lo = V[V[:, 1] < y0 + 0.2 * (y1 - y0)][:, 2].max()
    hi = V[V[:, 1] > y1 - 0.2 * (y1 - y0)][:, 2].max()
    if lo > hi:              # the high (heel collar) end must be at +Y
        src.rotation_euler = (0, 0, math.pi)
        bpy.ops.object.transform_apply(rotation=True)
    BV = np.array([(body.matrix_world @ v.co)[:] for v in body.data.vertices])
    shoes = []
    for side, sgn in (("L", 1), ("R", -1)):
        sel = (W["foot"] > 0.5) & (sgn * BV[:, 0] > 0)
        F = BV[sel]
        fmin, fmax = F.min(0), F.max(0)
        foot_len, foot_w = fmax[1] - fmin[1], fmax[0] - fmin[0]
        o = src.copy()
        o.data = src.data.copy()
        bpy.context.scene.collection.objects.link(o)
        Vs = np.array([v.co[:] for v in o.data.vertices])
        smin, smax = Vs.min(0), Vs.max(0)
        sx = (foot_w * 1.18) / (smax[0] - smin[0])
        sy = (foot_len * 1.10) / (smax[1] - smin[1])
        sz = (sx + sy) / 2
        if sgn < 0:
            sx = -sx                            # mirror for the right foot
        o.scale = (sx, sy, sz)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.ops.object.transform_apply(scale=True)
        if sgn < 0:
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.mesh.flip_normals()
            bpy.ops.object.mode_set(mode="OBJECT")
        Vs = np.array([v.co[:] for v in o.data.vertices])
        smin, smax = Vs.min(0), Vs.max(0)
        o.location = (((fmin[0] + fmax[0]) - (smin[0] + smax[0])) / 2,
                      ((fmin[1] + fmax[1]) - (smin[1] + smax[1])) / 2 - 0.004, -smin[2])
        bpy.ops.object.transform_apply(location=True)
        o.name = f"Shoe.{side}"
        rigid_bind(o, rig, f"DEF-foot.{side}")
        shoes.append(o)
        rep[f"shoe_{side}"] = {"foot_len_m": round(float(foot_len), 3), "foot_w_m": round(float(foot_w), 3),
                               "tris": len(o.data.polygons)}
    bpy.data.objects.remove(src)
    return shoes


def stress_check(rig, body, garments):
    """Poke-through in the rest pose and in each stress pose of the vendored stress_poses skill."""
    import stress_poses  # noqa: E402
    r = stress_poses.run(armature=rig.name)
    act = bpy.data.actions.get("QA_Stress")
    out = {}
    for f in r.get("frames", [1]):
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        out[f] = {g.name: garment.penetration(g, body) for g in garments}
    rig.animation_data.action = None
    for pb in rig.pose.bones:
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
    bpy.context.scene.frame_set(1)
    return out, act


def main():
    t0 = time.time()
    rep = {}
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "build/protagonist/body_rigged.blend"))
    body = bpy.data.objects["Body"]
    rig = bpy.data.objects["rig"]
    BV = np.array([(body.matrix_world @ v.co)[:] for v in body.data.vertices])
    Z = BV[:, 2]
    H = Z.max()
    W = set_weights(body)
    waist = 0.585 * H
    proxy = make_proxy(body, rig)
    lab, t, PV = bone_labels(proxy, rig)
    PZ = PV[:, 2]
    def isin(*keys):          # "DEF-spine" must not match DEF-spine.00x
        return np.array([any(n == k or (n.startswith(k + ".") and n[len(k) + 1:] in ("L", "R", "L.001", "R.001"))
                             for k in keys) for n in lab])
    trunk = isin("DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-breast", "DEF-shoulder")
    hips = isin("DEF-spine", "DEF-pelvis") & ~trunk
    upper = isin("DEF-upper_arm")
    fore = isin("DEF-forearm")
    neck = isin("DEF-spine.004")
    thigh, shin = isin("DEF-thigh"), isin("DEF-shin")
    foot = isin("DEF-foot", "DEF-toe")
    shirt_m = (trunk | upper | (fore & (t < 0.96)) | (hips & (PZ > waist - 0.07)) | (neck & (t < 0.25)))
    jacket_m = (trunk | upper | (fore & (t < 0.93)) | ((hips | thigh) & (PZ > waist - 0.12)) | (neck & (t < 0.35)))
    jeans_m = ((hips | thigh | shin) & (PZ < waist + 0.01) & (PZ > 0.065 * H))
    socks_m = ((foot | shin) & (PZ < 0.125 * H) & (PZ > 0.035 * H))
    rep["region_verts"] = {k: int(v.sum()) for k, v in (("shirt", shirt_m), ("jacket", jacket_m), ("jeans", jeans_m), ("socks", socks_m))}
    rep["proxy_verts"] = len(PV)
    region_masks = {"R_shirt": shirt_m, "R_jacket": jacket_m, "R_jeans": jeans_m, "R_socks": socks_m}
    # body faces under opaque cloth are masked: body vertex -> nearest proxy vertex's region
    from mathutils.kdtree import KDTree
    kd = KDTree(len(PV))
    for i, co in enumerate(PV):
        kd.insert(co, i)
    kd.balance()
    near = np.array([kd.find(co)[1] for co in BV])
    hide = (shirt_m | jeans_m | socks_m)[near] & (W["hand"] < 0.5) & (W["head"] < 0.5)
    vg = body.vertex_groups.new(name="Hidden_Cloth")
    vg.add([int(i) for i in np.nonzero(hide)[0]], 1.0, "REPLACE")
    mkc = body.modifiers.new("Mask_Cloth", "MASK")
    mkc.vertex_group, mkc.invert_vertex_group = "Hidden_Cloth", True
    rep["body_hidden_verts"] = int(hide.sum())
    specs = [  # name, group, offset, thickness, hide body (done above, on the real body)
        ("Socks", "R_socks", 0.003, 0.0015, False),
        ("Jeans", "R_jeans", 0.016, 0.003, False),
        ("Shirt", "R_shirt", 0.007, 0.002, False),
        ("Jacket", "R_jacket", 0.026, 0.004, False),
    ]
    garments = {}
    rep["garments"] = {}
    for name, grp, off, th, hide in specs:
        region_group(proxy, grp, region_masks[grp])     # exists only while this garment is cut
        r = garment.run(body=proxy.name, group=grp, name=name, offset=off, thickness=th, hide_body=hide, max_influences=4)
        garments[name] = bpy.data.objects[name]
        # the region group must not reach the garment: at weight 1.0 it took one of the 4 influences and the
        # influence limit dropped real DEF weights. Remove it, then copy the deform weights again.
        proxy.vertex_groups.remove(proxy.vertex_groups[grp])
        gob = garments[name]
        gob.vertex_groups.clear()
        bpy.ops.object.select_all(action="DESELECT")
        garment._transfer_weights(gob, proxy, 4)
        r["vertex_groups"] = len(gob.vertex_groups)
        r["non_def_groups"] = [vg.name for vg in gob.vertex_groups if not vg.name.startswith("DEF-")]
        r["boundary_smoothed"] = smooth_boundary(garments[name], proxy, off)
        loosen(garments[name], proxy, off, LOOSE[name])
        if name in ("Jacket", "Shirt"):
            rep.setdefault("hang", {})[name] = hang(garments[name], ("DEF-spine", "DEF-breast", "DEF-pelvis"),
                                                     0.25 if name == "Jacket" else 0.45, zmax=0.80 * H)
        if name == "Jeans":
            rep.setdefault("hang", {})[name] = [hang(garments[name], ("DEF-thigh", "DEF-shin"), 0.18, side=sd)
                                                for sd in (1, -1)]
        if name in ("Jacket", "Shirt", "Jeans"):
            loosen(garments[name], proxy, off, 10)       # relax the ridges the hang leaves between slices
        so = garments[name].modifiers.get("Thickness")
        if so:
            so.use_even_offset = False      # even offset explodes at sharp/degenerate corners
        r.update(garment.penetration(garments[name], body))
        rep["garments"][name] = {k: r[k] for k in r if k in ("region_verts", "vertex_groups", "non_def_groups", "covered_verts", "poke_verts", "poke_max_m", "hidden_verts")}
    # jacket: open front + zipper tapes
    jk = garments["Jacket"]
    edges, cut = open_front(jk)
    rep["jacket_front_edge_smoothed"] = smooth_boundary(jk, proxy, 0.026, iters=60)
    edges = {sd: [] for sd in (1, -1)}                    # zipper tapes follow the smoothed edge, not the steps
    bmj = bmesh.new()
    bmj.from_mesh(jk.data)
    for e in bmj.edges:
        if e.is_boundary:
            c = (e.verts[0].co + e.verts[1].co) / 2
            if c.y < -0.02 and c.z > 0.82 and abs(c.x) < 0.035 * 2.6:
                edges[1 if c.x > 0 else -1].append(c.copy())
    bmj.free()
    zmat = metal("M_Zipper", (0.05, 0.05, 0.055), 0.4)
    tapes = [strip_along(pts, f"Zipper.{'L' if s > 0 else 'R'}", mat=zmat) for s, pts in edges.items()]
    rep["jacket_open_front_faces_removed"] = cut
    # materials + world-scale UVs
    mats = {"Shirt": fabric_material("M_Shirt_Cotton", "cotton_shirt"),
            "Jacket": fabric_material("M_Jacket_Canvas", "jacket_canvas"),
            "Jeans": fabric_material("M_Jeans_Denim", "denim"),
            "Socks": fabric_material("M_Socks_Knit", "carpet", tint=(0.08, 0.08, 0.09))}   # dark knit: low-pile weave
    for name, ob in garments.items():
        world_uv(ob, 0.35 if name != "Socks" else 0.15)
        ob.data.materials.clear()
        ob.data.materials.append(mats[name])
    # buttons on the shirt placket (visible in the jacket opening)
    bmat = plastic("M_Button", (0.75, 0.72, 0.66), 0.3)
    btns = buttons(garments["Shirt"], 6, 0.62 * H, 0.80 * H, bmat)
    for b in btns + [t for t in tapes if t]:
        rigid_bind(b, rig, "DEF-spine.002" if b.location.z < 0.72 * H else "DEF-spine.003")
    rep["buttons"] = len(btns)
    rep["zipper_tapes"] = sum(1 for t in tapes if t)
    shoes = fit_shoes(body, rig, W, rep)
    foot_hide = (W["foot"] > 0.3) & (Z < 0.06 * H)
    vg = body.vertex_groups.new(name="Hidden_Shoes")
    vg.add([int(i) for i in np.nonzero(foot_hide)[0]], 1.0, "REPLACE")
    mk = body.modifiers.new("Mask_Shoes", "MASK")
    mk.vertex_group = "Hidden_Shoes"
    mk.invert_vertex_group = True
    # stress poses: poke-through per garment
    try:
        st, _ = stress_check(rig, body, list(garments.values()))
        rep["stress_poke"] = {str(f): {g: v["poke_verts"] for g, v in d.items()} for f, d in st.items()}
    except Exception as e:  # noqa: BLE001
        rep["stress_poke"] = f"FAILED: {e}"
    bpy.data.objects.remove(proxy)
    rep["tris"] = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in bpy.data.objects if o.type == "MESH"}
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "build/protagonist/outfit.blend"))
    rep["seconds"] = round(time.time() - t0, 1)
    (ROOT / "content/game/protagonist/outfit_report.json").write_text(json.dumps(rep, indent=1))
    print("@@JSON@@" + json.dumps(rep)[:3000])


if __name__ == "__main__":
    main()
