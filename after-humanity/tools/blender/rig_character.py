"""AFTER HUMANITY — character rigging pipeline (Blender 5.x, run headless).

Takes an AI-generated (3D AI Studio) A-pose character mesh and produces a
game-ready skinned glTF:

  1. normalise: single mesh, faces +Y (Panda3D forward), feet on z=0, real height
  2. decimate to a real-time triangle budget (UVs/textures kept)
  3. landmark analysis from horizontal mesh slices -> joint positions
  4. humanoid armature (spine chain, clavicles, arms, 5 finger chains per hand,
     legs with ball joints, neck/head, jaw and eye bones) with consistent rolls
  5. automatic (bone-heat) skinning with a nearest-bone fallback for any
     vertex bone-heat fails on, limited to 4 influences per vertex
  6. facial shape keys (visemes, blink, brows) built procedurally around
     detected facial landmarks (see docs/pipeline/FACIAL_ANIMATION.md)
  7. animation clips authored with analytic two-bone IK (feet planted, no
     sliding relative to the root) then keyed as FK and exported per NLA track

Usage:
  python3 tools/blender/rig_character.py --in RAW.glb --out OUT.glb \
      --height 1.66 --clips infected [--tris 24000] [--report report.json]

Nothing here is "production-final": the report lists every automatic step so a
character artist can inspect and correct it (see CHARACTER_PIPELINE.md).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anim_library  # noqa: E402  (clip authoring, kept in its own module)

FPS = 30


# --------------------------------------------------------------------------- utils
def log(*a):
    print("[rig]", *a, flush=True)


def ctx_override(obj, selected=None):
    sel = selected if selected is not None else [obj]
    return bpy.context.temp_override(object=obj, active_object=obj,
                                     selected_objects=sel, selected_editable_objects=sel)


def set_active(obj):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


# ----------------------------------------------------------------- 1. normalise
def import_and_normalise(path: str, height: float) -> bpy.types.Object:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for o in bpy.context.scene.objects:
        if o.type != "MESH":
            # keep meshes, drop empties after un-parenting with transform kept
            pass
    for m in meshes:
        set_active(m)
        mw = m.matrix_world.copy()
        m.parent = None
        m.matrix_world = mw
    if len(meshes) > 1:
        set_active(meshes[0])
        with ctx_override(meshes[0], meshes):
            bpy.ops.object.join()
    obj = meshes[0]
    for o in list(bpy.context.scene.objects):
        if o is not obj:
            bpy.data.objects.remove(o, do_unlink=True)
    obj.name = "body"
    # apply world transform into the mesh
    obj.data.transform(obj.matrix_world)
    obj.matrix_world = Matrix.Identity(4)
    # generated characters face -Y; game convention is +Y forward
    obj.data.transform(Matrix.Rotation(math.pi, 4, "Z"))
    co = np.array([v.co[:] for v in obj.data.vertices])
    zmin, zmax = co[:, 2].min(), co[:, 2].max()
    s = height / (zmax - zmin)
    obj.data.transform(Matrix.Scale(s, 4))
    co *= s
    zmin = co[:, 2].min()
    # centre on the feet/legs region in x/y, feet on the floor
    low = co[co[:, 2] < zmin + 0.5 * height]
    cx, cy = (low[:, 0].min() + low[:, 0].max()) / 2, low[:, 1].mean()
    obj.data.transform(Matrix.Translation((-cx, -cy, -zmin)))
    obj.data.update()
    return obj


# ------------------------------------------------------------------ 2. decimate
def decimate(obj, target_tris: int) -> int:
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    if tris > target_tris:
        mod = obj.modifiers.new("dec", "DECIMATE")
        mod.ratio = target_tris / tris
        mod.use_collapse_triangulate = True
        set_active(obj)
        with ctx_override(obj):
            bpy.ops.object.modifier_apply(modifier=mod.name)
    # weld UV-seam duplicates: glTF import splits vertices at seams; left split, they get
    # different smoothed skin weights and the seams crack open when the mesh deforms
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    before = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.to_mesh(obj.data)
    bm.free()
    log("welded seam duplicates:", before - len(obj.data.vertices))
    # smooth shading with sharp-edge-free normals (organic)
    for p in obj.data.polygons:
        p.use_smooth = True
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


# ----------------------------------------------------------------- 3. landmarks
def clusters_1d(xs: np.ndarray, gap: float):
    """Split sorted 1-D samples into clusters separated by > gap."""
    if len(xs) == 0:
        return []
    xs = np.sort(xs)
    breaks = np.where(np.diff(xs) > gap)[0]
    out, start = [], 0
    for b in list(breaks) + [len(xs) - 1]:
        out.append(xs[start:b + 1])
        start = b + 1
    return out


def surface_samples(obj, n=300000, seed=7):
    """Area-weighted random points on the mesh surface (dense, topology-independent)."""
    me = obj.data
    me.calc_loop_triangles()
    tri = np.array([t.vertices[:] for t in me.loop_triangles])
    co = np.array([v.co[:] for v in me.vertices])
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(tri), size=n, p=area / area.sum())
    r1, r2 = rng.random(n), rng.random(n)
    s1 = np.sqrt(r1)
    w0, w1, w2 = 1 - s1, s1 * (1 - r2), s1 * r2
    return a[pick] * w0[:, None] + b[pick] * w1[:, None] + c[pick] * w2[:, None]


def runs(occ_row: np.ndarray):
    """Contiguous occupied runs in a boolean row -> list of (start, end) indices."""
    d = np.diff(np.concatenate([[0], occ_row.astype(int), [0]]))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0] - 1))


def analyse_landmarks(obj, H: float) -> dict:
    co = np.array([v.co[:] for v in obj.data.vertices])
    pts = surface_samples(obj)
    L = {}
    cell = 0.006
    xs = np.arange(-0.6 * H, 0.6 * H, cell)
    zs = np.arange(0, H + cell, cell)
    occ, _, _ = np.histogram2d(pts[:, 0], pts[:, 2], bins=[xs, zs])
    occ = occ > 0
    xc = (xs[:-1] + xs[1:]) / 2
    zc = (zs[:-1] + zs[1:]) / 2

    # --- armpit: highest row (below 0.8H) with arm runs separated from the torso
    armpit_z = None
    for j in range(len(zc) - 1, -1, -1):
        z = zc[j]
        if z > 0.80 * H or z < 0.5 * H:
            continue
        rr = runs(occ[:, j])
        if len(rr) >= 3 and xc[rr[0][1]] < -0.10 * H and xc[rr[-1][0]] > 0.10 * H:
            # require the gap to persist for a few rows below (not noise)
            ok = all(len(runs(occ[:, j - k])) >= 3 for k in range(1, 4))
            if ok:
                armpit_z = z
                break
    if armpit_z is None:
        raise RuntimeError("arms not separated from torso - is the mesh in A/T pose?")
    L["armpit_z"] = float(armpit_z)

    for side, sign in (("l", -1), ("r", 1)):
        # arm centre-line samples from the outer silhouette runs below the armpit
        cl = []
        for j in range(len(zc)):
            z = zc[j]
            if not (0.40 * H < z < armpit_z):
                continue
            rr = runs(occ[:, j])
            if len(rr) < 3:
                continue
            r = rr[0] if sign < 0 else rr[-1]
            x0, x1 = xc[r[0]], xc[r[1]]
            if abs((x0 + x1) / 2) < 0.14 * H:
                continue
            sel = pts[(np.abs(pts[:, 2] - z) < cell) & (pts[:, 0] >= x0) & (pts[:, 0] <= x1)]
            if len(sel):
                cl.append(sel.mean(axis=0))
        cl = np.array(cl)
        side_pts = pts[(pts[:, 0] * sign > 0.14 * H) & (pts[:, 2] > 0.35 * H)]
        c = cl.mean(axis=0)
        _, _, vt = np.linalg.svd(cl - c)
        axis = vt[0] if vt[0][2] < 0 else -vt[0]          # pointing down the arm
        sh_z = float(np.clip(armpit_z + 0.09 * H, 0.78 * H, 0.81 * H))
        t_sh = (sh_z - c[2]) / axis[2]
        shoulder = c + axis * t_sh
        shoulder[0] = sign * float(np.clip(abs(shoulder[0]), 0.09 * H, 0.115 * H))
        shoulder[1] = float(cl[:5, 1].mean()) - 0.01 * H
        d = np.linalg.norm(side_pts - shoulder, axis=1)
        tip = side_pts[np.argmax(d)]
        hand_len = 0.108 * H
        dirn = (tip - shoulder) / np.linalg.norm(tip - shoulder)
        wrist = tip - dirn * hand_len
        # wrist sits on the arm centre-line: use the nearest centre-line sample height
        near = cl[np.argmin(np.abs(cl[:, 2] - wrist[2]))]
        wrist[0], wrist[1] = 0.5 * (wrist[0] + near[0]), 0.5 * (wrist[1] + near[1])
        ua, fa = 0.186 * H, 0.146 * H
        elbow = shoulder + (wrist - shoulder) * (ua / (ua + fa))
        nearb = cl[np.argmin(np.abs(cl[:, 2] - elbow[2]))]
        elbow[0], elbow[1] = nearb[0], nearb[1] - 0.006 * H
        L[f"shoulder_{side}"], L[f"elbow_{side}"], L[f"wrist_{side}"], L[f"fingertip_{side}"] = shoulder, elbow, wrist, tip
        hdir = (tip - wrist) / np.linalg.norm(tip - wrist)
        hv = side_pts[np.dot(side_pts - wrist, hdir) > 0.01 * H]
        if len(hv) > 50:
            hc = hv - hv.mean(axis=0)
            hc_perp = hc - np.outer(hc @ hdir, hdir)
            _, _, hvt = np.linalg.svd(hc_perp)
            wax = hvt[0]
            if wax[1] < 0:
                wax = -wax
            proj = hc_perp @ wax
            L[f"hand_width_{side}"] = float(np.percentile(proj, 97) - np.percentile(proj, 3))
            L[f"hand_width_axis_{side}"] = wax
        else:
            L[f"hand_width_{side}"] = 0.05 * H
            L[f"hand_width_axis_{side}"] = np.array([0, 1.0, 0])

    # --- legs: anatomical hip height (clothing hides the crotch), measured leg centres
    hip_z = 0.515 * H
    L["crotch_z"] = 0.47 * H
    for side, sign in (("l", -1), ("r", 1)):
        def leg_centre(z, w=0.012 * H):
            s = pts[(np.abs(pts[:, 2] - z) < w) & (pts[:, 0] * sign > 0.0) & (np.abs(pts[:, 0]) < 0.16 * H)]
            return s.mean(axis=0) if len(s) else np.array([sign * 0.06 * H, 0, z])
        knee = leg_centre(0.285 * H)
        knee[2] = 0.285 * H
        knee[1] += 0.008 * H
        thighc = leg_centre(0.42 * H)
        hip = np.array([sign * float(np.clip(abs(thighc[0]) * 0.9, 0.05 * H, 0.065 * H)), thighc[1], hip_z])
        ank = leg_centre(0.07 * H, 0.01 * H)
        ankle = np.array([ank[0], ank[1] - 0.012 * H, 0.045 * H])
        feet = pts[(pts[:, 2] < 0.04 * H) & (pts[:, 0] * sign > 0) & (np.abs(pts[:, 0]) < 0.16 * H)]
        toe = feet[np.argmax(feet[:, 1])] if len(feet) else ankle + np.array([0, 0.12 * H, -0.04 * H])
        heel_y = np.percentile(feet[:, 1], 1) if len(feet) else ankle[1] - 0.04 * H
        ball = np.array([toe[0] * 0.7 + ankle[0] * 0.3, heel_y + (toe[1] - heel_y) * 0.74, 0.018 * H])
        L[f"hip_{side}"], L[f"knee_{side}"], L[f"ankle_{side}"] = hip, knee, ankle
        L[f"ball_{side}"], L[f"toe_{side}"] = ball, np.array([toe[0], toe[1], 0.012 * H])

    # --- spine: torso-slice centroids shifted toward the back
    def spine_pt(z):
        s = pts[(np.abs(pts[:, 2] - z) < 0.01 * H) & (np.abs(pts[:, 0]) < 0.08 * H)]
        if not len(s):
            return np.array([0, 0, z])
        front, back = np.percentile(s[:, 1], 97), np.percentile(s[:, 1], 3)
        return np.array([0.0, 0.5 * (front + back) - 0.10 * (front - back), z])

    # --- face first (head proportions drive the neck/head joints)
    prof_z = np.arange(0.80 * H, 0.98 * H, 0.004 * H)
    prof_y = []
    for z in prof_z:
        s = pts[(np.abs(pts[:, 2] - z) < 0.003 * H) & (np.abs(pts[:, 0]) < 0.008 * H)]
        prof_y.append(s[:, 1].max() if len(s) else -1)
    prof_y = np.array(prof_y)
    face_band = (prof_z > 0.86 * H) & (prof_z < 0.93 * H)
    k = np.argmax(np.where(face_band, prof_y, -9))
    nose = np.array([0.0, prof_y[k], prof_z[k]])
    # chin: first strong drop of the profile below the nose
    chin_z = nose[2] - 0.045 * H
    for kk in range(k, 0, -1):
        if prof_y[kk] < nose[1] - 0.04 * H:
            chin_z = prof_z[kk + 1]
            break
    L["nose_tip"] = nose
    L["mouth"] = np.array([0.0, nose[1] - 0.012 * H, nose[2] - 0.38 * (nose[2] - chin_z) - 0.006 * H])
    L["chin"] = np.array([0.0, nose[1] - 0.016 * H, chin_z])
    L["jaw_pivot"] = np.array([0.0, nose[1] - 0.07 * H, nose[2] - 0.004 * H])
    for side, sign in (("l", -1), ("r", 1)):
        L[f"eye_{side}"] = np.array([sign * 0.0195 * H, nose[1] - 0.030 * H, nose[2] + 0.027 * H])
    L["pelvis"] = spine_pt(hip_z + 0.01 * H)
    L["spine_01"] = spine_pt(0.58 * H)
    L["spine_02"] = spine_pt(0.65 * H)
    L["spine_03"] = spine_pt(0.72 * H)
    L["neck"] = spine_pt(chin_z - 0.025 * H)
    L["head"] = spine_pt(chin_z + 0.015 * H)
    L["head"][1] = L["neck"][1] + 0.004 * H
    L["head_top"] = np.array([0.0, L["head"][1], H * 0.995])
    # smooth the spine curve (median filter over neighbours)
    chain = ["pelvis", "spine_01", "spine_02", "spine_03", "neck"]
    ys = [L[c][1] for c in chain]
    for i in range(1, len(chain) - 1):
        L[chain[i]][1] = float(np.median(ys[i - 1:i + 2]))
    return {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in L.items()}


# ------------------------------------------------------------------ 4. armature
FINGERS = ["thumb", "index", "middle", "ring", "pinky"]


def build_armature(L: dict, H: float) -> bpy.types.Object:
    arm = bpy.data.armatures.new("rig")
    rig = bpy.data.objects.new("rig", arm)
    bpy.context.scene.collection.objects.link(rig)
    set_active(rig)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    V = lambda k: Vector(L[k])  # noqa: E731
    fwd, up = Vector((0, 1, 0)), Vector((0, 0, 1))

    def bone(name, head, tail, parent=None, connect=False, roll_to=fwd):
        b = eb.new(name)
        b.head, b.tail = Vector(head), Vector(tail)
        if parent:
            b.parent = eb[parent]
            b.use_connect = connect
        axis = (b.tail - b.head).normalized()
        ref = roll_to if abs(axis.dot(roll_to)) < 0.9 else up
        b.align_roll(ref)
        return b

    bone("root", (0, 0, 0), (0, 0.25 * H * 0.4, 0), roll_to=up)
    bone("pelvis", V("pelvis"), V("spine_01"), "root")
    bone("spine_01", V("spine_01"), V("spine_02"), "pelvis", True)
    bone("spine_02", V("spine_02"), V("spine_03"), "spine_01", True)
    bone("spine_03", V("spine_03"), V("neck"), "spine_02", True)
    bone("neck_01", V("neck"), V("head"), "spine_03", True)
    bone("head", V("head"), V("head_top"), "neck_01", True)
    bone("jaw", V("jaw_pivot"), V("chin"), "head", roll_to=up)
    for s in ("l", "r"):
        e = V(f"eye_{s}")
        bone(f"eye_{s}", e, e + Vector((0, 0.02 * H, 0)), "head", roll_to=up)
        sh, el, wr, tip = V(f"shoulder_{s}"), V(f"elbow_{s}"), V(f"wrist_{s}"), V(f"fingertip_{s}")
        clav_head = Vector((math.copysign(0.012 * H, sh.x), V("neck").y + 0.005 * H, V("neck").z - 0.025 * H))
        bone(f"clavicle_{s}", clav_head, sh, "spine_03")
        bone(f"upperarm_{s}", sh, el, f"clavicle_{s}", True)
        bone(f"lowerarm_{s}", el, wr, f"upperarm_{s}", True)
        hand_dir = (tip - wr).normalized()
        hand_len = (tip - wr).length
        knuckle = wr + hand_dir * hand_len * 0.45
        bone(f"hand_{s}", wr, knuckle, f"lowerarm_{s}", True)
        wax = Vector(L[f"hand_width_axis_{s}"]).normalized()
        width = max(L[f"hand_width_{s}"], 0.03 * H)
        # four finger chains spread across the hand width (index on thumb side)
        for i, fname in enumerate(FINGERS[1:]):
            off = wax * (width * (0.30 - 0.20 * i))
            base = knuckle + off
            seg = hand_len * 0.55 * (1.0 - 0.08 * abs(i - 1))
            p1 = base + hand_dir * seg * 0.45
            p2 = p1 + hand_dir * seg * 0.30
            p3 = p2 + hand_dir * seg * 0.25
            bone(f"{fname}_01_{s}", base, p1, f"hand_{s}")
            bone(f"{fname}_02_{s}", p1, p2, f"{fname}_01_{s}", True)
            bone(f"{fname}_03_{s}", p2, p3, f"{fname}_02_{s}", True)
        # thumb: from the wrist, angled toward the front/thumb side
        tb = wr + hand_dir * hand_len * 0.12 + wax * width * 0.35
        tdir = (hand_dir * 0.6 + wax * 0.8).normalized()
        t1 = tb + tdir * hand_len * 0.22
        t2 = t1 + tdir * hand_len * 0.17
        t3 = t2 + tdir * hand_len * 0.14
        bone(f"thumb_01_{s}", tb, t1, f"hand_{s}")
        bone(f"thumb_02_{s}", t1, t2, f"thumb_01_{s}", True)
        bone(f"thumb_03_{s}", t2, t3, f"thumb_02_{s}", True)
        # legs
        bone(f"thigh_{s}", V(f"hip_{s}"), V(f"knee_{s}"), "pelvis")
        bone(f"calf_{s}", V(f"knee_{s}"), V(f"ankle_{s}"), f"thigh_{s}", True)
        bone(f"foot_{s}", V(f"ankle_{s}"), V(f"ball_{s}"), f"calf_{s}", True, roll_to=up)
        bone(f"ball_{s}", V(f"ball_{s}"), V(f"toe_{s}"), f"foot_{s}", True, roll_to=up)
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


# ------------------------------------------------------------------- 5. skinning
def _heat_parent(mesh_obj, rig):
    set_active(rig)
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = rig
    with bpy.context.temp_override(active_object=rig, object=rig, selected_objects=[mesh_obj, rig],
                                   selected_editable_objects=[mesh_obj, rig]):
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")


def _weights_matrix(mesh_obj):
    names = [g.name for g in mesh_obj.vertex_groups]
    W = np.zeros((len(mesh_obj.data.vertices), len(names)), dtype=np.float32)
    for v in mesh_obj.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    return names, W


def skin(obj, rig, voxel=0.011, smooth_iters=8) -> dict:
    """Bone-heat skinning computed on a clean voxel-remeshed proxy, then transferred.

    Decimated AI meshes are non-manifold with self-intersections, which makes
    Blender's bone-heat solver fail.  A voxel remesh gives a watertight proxy on
    which it succeeds; weights are interpolated back onto the real mesh.
    """
    info = {"method": "voxel-proxy bone heat + transfer", "attempts": []}
    proxy = None
    for attempt, vs in enumerate((voxel, voxel * 1.3, voxel * 1.7, voxel * 2.2)):
        if proxy is not None:
            bpy.data.objects.remove(proxy, do_unlink=True)
        proxy = obj.copy()
        proxy.data = obj.data.copy()
        proxy.name = "skin_proxy"
        bpy.context.scene.collection.objects.link(proxy)
        proxy.modifiers.clear()
        for g_ in list(proxy.vertex_groups):
            proxy.vertex_groups.remove(g_)
        rem = proxy.modifiers.new("vox", "REMESH")
        rem.mode = "VOXEL"
        rem.voxel_size = vs
        set_active(proxy)
        with ctx_override(proxy):
            bpy.ops.object.modifier_apply(modifier=rem.name)
        ptris = sum(len(p.vertices) - 2 for p in proxy.data.polygons)
        if ptris > 90000:          # decimation can re-introduce non-manifold edges; only when huge
            dec = proxy.modifiers.new("dec", "DECIMATE")
            dec.ratio = 90000 / ptris
            with ctx_override(proxy):
                bpy.ops.object.modifier_apply(modifier=dec.name)
        _heat_parent(proxy, rig)
        pn, PW = _weights_matrix(proxy)
        failed = int((PW.sum(axis=1) < 1e-4).sum())
        info["attempts"].append(dict(voxel=round(vs, 4), proxy_tris=sum(len(p.vertices) - 2 for p in proxy.data.polygons),
                                     unweighted=failed, of=len(PW)))
        if failed < 0.02 * len(PW):
            break
        proxy.parent = None
        proxy.modifiers.clear()
    info["proxy_tris"] = info["attempts"][-1]["proxy_tris"]
    info["proxy_unweighted"] = info["attempts"][-1]["unweighted"]
    # transfer proxy weights to the render mesh (nearest face, interpolated)
    for g in pn:
        if obj.vertex_groups.get(g) is None:
            obj.vertex_groups.new(name=g)
    dt = obj.modifiers.new("dt", "DATA_TRANSFER")
    dt.object = proxy
    dt.use_vert_data = True
    dt.data_types_verts = {"VGROUP_WEIGHTS"}
    dt.vert_mapping = "POLYINTERP_NEAREST"
    dt.layers_vgroup_select_src = "ALL"
    dt.layers_vgroup_select_dst = "NAME"
    set_active(obj)
    with ctx_override(obj):
        bpy.ops.object.modifier_apply(modifier=dt.name)
    bpy.data.objects.remove(proxy, do_unlink=True)
    am = obj.modifiers.new("Armature", "ARMATURE")
    am.object = rig
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()

    for vg_name in ("eye_l", "eye_r", "root"):
        vg = obj.vertex_groups.get(vg_name)
        if vg:
            obj.vertex_groups.remove(vg)
    names, W = _weights_matrix(obj)
    me = obj.data
    n = len(me.vertices)
    unweighted = np.where(W.sum(axis=1) < 1e-4)[0]
    info["render_unweighted_before_fallback"] = int(len(unweighted))
    if len(unweighted):
        heads = {b.name: (np.array(b.head_local[:]), np.array(b.tail_local[:])) for b in rig.data.bones}
        cov = np.array([me.vertices[i].co[:] for i in unweighted])
        dists = np.zeros((len(unweighted), len(names)), dtype=np.float32)
        for j, nm in enumerate(names):
            a, b = heads[nm]
            ab = b - a
            t = np.clip(((cov - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
            dists[:, j] = np.linalg.norm(cov - (a + t[:, None] * ab), axis=1)
        W[unweighted] = 1.0 / np.maximum(dists, 1e-4) ** 4
    # one pass of neighbour smoothing to remove transfer seams, then limit to 4
    me.calc_loop_triangles()
    edges = np.array([e.vertices[:] for e in me.edges])
    cnt = np.ones((n, 1), dtype=np.float32)
    np.add.at(cnt, edges[:, 0], 1)
    np.add.at(cnt, edges[:, 1], 1)
    for _ in range(smooth_iters):
        acc = W.copy()
        np.add.at(acc, edges[:, 0], W[edges[:, 1]])
        np.add.at(acc, edges[:, 1], W[edges[:, 0]])
        W = 0.5 * W + 0.5 * acc / cnt
    idx = np.argsort(-W, axis=1)[:, 4:]
    np.put_along_axis(W, idx, 0.0, axis=1)
    W[W < 0.01] = 0.0
    W /= np.maximum(W.sum(axis=1, keepdims=True), 1e-8)
    for g in obj.vertex_groups:
        g.remove(list(range(n)))
    for j, g in enumerate(obj.vertex_groups):
        nz = np.nonzero(W[:, j])[0]
        for i in nz:
            g.add([int(i)], float(W[i, j]), "REPLACE")
    info.update({"vertices": n, "groups": len(names)})
    return info


# ------------------------------------------------------------ 6. facial shapes
def facial_shape_keys(obj, L: dict, H: float) -> list[str]:
    """Procedural viseme / expression shape keys around facial landmarks.

    The AI mesh has no separate lips, teeth, eyelids or eyeballs, so these are
    surface deformations with smooth falloff.  Good enough for mid-distance
    in-game speech; a production face needs a hand-built facial topology.
    """
    me = obj.data
    co = np.array([v.co[:] for v in me.vertices])
    mouth, chin, nose = (np.array(L[k]) for k in ("mouth", "chin", "nose_tip"))
    head_c = np.array(L["head"])
    front = co[:, 1] > (head_c[1] + 0.012 * H)
    in_head = (co[:, 2] > L["chin"][2] - 0.03 * H) & (co[:, 2] < H * 0.99) & (np.abs(co[:, 0]) < 0.07 * H)
    face = front & in_head

    def falloff(center, radius):
        d = np.linalg.norm((co - center) * np.array([1.0, 0.6, 1.0]), axis=1)
        w = np.clip(1 - d / radius, 0, 1)
        return (w * w * (3 - 2 * w)) * face

    if not me.shape_keys:
        obj.shape_key_add(name="Basis")
    keys = []

    def add(name, delta):
        sk = obj.shape_key_add(name=name, from_mix=False)
        arr = (co + delta).astype(np.float32).ravel()
        sk.data.foreach_set("co", arr)
        keys.append(name)

    r_m = 0.035 * H
    wm = falloff(mouth, r_m)
    below = (co[:, 2] < mouth[2]).astype(float)
    above = 1 - below
    lateral = np.clip((co[:, 0]) / (0.025 * H), -1.5, 1.5)
    # jaw handled by bone; these shape the lips
    d = np.zeros_like(co)
    d[:, 2] = -wm * below * 0.012 * H
    d[:, 1] = -wm * below * 0.002 * H
    add("mouth_open", d)
    d = np.zeros_like(co)
    d[:, 0] = wm * lateral * 0.006 * H
    d[:, 2] = wm * 0.001 * H
    d[:, 1] = -wm * 0.002 * H
    add("mouth_wide", d)
    d = np.zeros_like(co)
    d[:, 0] = -wm * lateral * 0.006 * H
    d[:, 1] = wm * 0.005 * H
    add("mouth_round", d)
    d = np.zeros_like(co)
    d[:, 2] = wm * (below * 0.003 - above * 0.002) * H
    d[:, 1] = wm * 0.0015 * H
    add("lips_press", d)
    d = np.zeros_like(co)
    d[:, 2] = wm * below * 0.004 * H
    d[:, 1] = -wm * below * 0.004 * H
    add("lip_lower_tuck", d)
    d = np.zeros_like(co)
    corner = wm * np.clip(np.abs(lateral) - 0.4, 0, 1)
    d[:, 2] = -corner * 0.004 * H
    add("mouth_frown", d)
    # eyes: pull upper-lid region down over the eye (blink) per side
    for s in ("l", "r"):
        e = np.array(L[f"eye_{s}"])
        upper = falloff(e + np.array([0, 0.004 * H, 0.008 * H]), 0.018 * H)
        upper *= (co[:, 2] > e[2] - 0.004 * H)
        d = np.zeros_like(co)
        d[:, 2] = -upper * 0.008 * H
        d[:, 1] = upper * 0.0015 * H
        add(f"blink_{s}", d)
        brow = falloff(e + np.array([0, 0.004 * H, 0.020 * H]), 0.02 * H)
        inner = np.clip(1 - np.abs(co[:, 0] - e[0] * 0.4) / (0.02 * H), 0, 1)
        d = np.zeros_like(co)
        d[:, 2] = brow * inner * 0.005 * H
        add(f"brow_inner_up_{s}", d)
        d = np.zeros_like(co)
        d[:, 2] = -brow * 0.004 * H
        add(f"brow_down_{s}", d)
    return keys


# ------------------------------------------------------------------- texture prep
def prep_textures(max_size: int):
    for img in bpy.data.images:
        if img.size[0] > max_size:
            img.scale(max_size, max_size)


# ------------------------------------------------------------------------ main
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--height", type=float, default=1.70)
    ap.add_argument("--tris", type=int, default=24000)
    ap.add_argument("--clips", default="infected")
    ap.add_argument("--tex", type=int, default=1024)
    ap.add_argument("--blend", default="")
    ap.add_argument("--report", default="")
    a = ap.parse_args(argv)

    H = a.height
    obj = import_and_normalise(a.inp, H)
    tris = decimate(obj, a.tris)
    log("triangles after decimation:", tris)
    L = analyse_landmarks(obj, H)
    log("landmarks:", {k: [round(x, 3) for x in v] if isinstance(v, list) else round(v, 3) for k, v in L.items()})
    rig = build_armature(L, H)
    sk = skin(obj, rig)
    log("skinning:", sk)
    keys = facial_shape_keys(obj, L, H)
    log("shape keys:", keys)
    prep_textures(a.tex)
    clips = anim_library.author_clips(rig, a.clips, L, H, FPS)
    log("clips:", clips)
    if a.clips == "survivor":
        fp = make_fp_arms(obj)
        log("fp_arms vertices:", len(fp.data.vertices))
    if a.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(a.blend).resolve()))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    export(a.out)
    # game variant: no morph targets so skinning can run on the GPU (jaw bone still drives speech)
    for o in bpy.context.scene.objects:
        if o.type == "MESH" and o.data.shape_keys:
            o.shape_key_clear()
    export(str(Path(a.out).with_name(Path(a.out).stem + "_game.glb")))
    report = {"input": a.inp, "output": a.out, "height_m": H, "triangles": tris,
              "skinning": sk, "shape_keys": keys, "clips": clips,
              "bones": [b.name for b in rig.data.bones], "landmarks": L}
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1))
    log("done ->", a.out)


def make_fp_arms(body):
    """First-person arms: a copy of the body keeping only forearm/hand-dominated vertices."""
    arms = body.copy()
    arms.data = body.data.copy()
    arms.name = "fp_arms"
    arms.data.name = "fp_arms"
    bpy.context.scene.collection.objects.link(arms)
    keep_bones = {"lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky"}
    groups = {g.index: g.name for g in arms.vertex_groups}
    bm = bmesh.new()
    bm.from_mesh(arms.data)
    deform = bm.verts.layers.deform.active
    kill = []
    for v in bm.verts:
        w = 0.0
        for gi, wt in v[deform].items():
            if groups.get(gi, "").split("_")[0] in keep_bones:
                w += wt
        if w < 0.3:
            kill.append(v)
    bmesh.ops.delete(bm, geom=kill, context="VERTS")
    bm.to_mesh(arms.data)
    bm.free()
    if arms.data.shape_keys:
        arms.shape_key_clear()
    return arms


def export(path):
    bpy.ops.export_scene.gltf(
        filepath=str(Path(path).resolve()), export_format="GLB",
        export_animations=True, export_animation_mode="NLA_TRACKS",
        export_skins=True, export_morph=True, export_morph_normal=False,
        export_try_sparse_sk=False, export_try_omit_sparse_sk=False,
        export_image_format="JPEG", export_jpeg_quality=85,
        export_def_bones=False, export_force_sampling=True, export_frame_step=1,
        export_all_influences=False, export_yup=True, export_apply=False,
    )


if __name__ == "__main__":
    main()
