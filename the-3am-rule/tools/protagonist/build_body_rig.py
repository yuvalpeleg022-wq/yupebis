#!/usr/bin/env python3
"""Protagonist stage 1+2: AI body -> oriented, scaled, optimised mesh -> fitted Rigify rig -> skinned .blend.

    python3 -I tools/protagonist/build_body_rig.py [--tris 70000] [--height 1.80]

Input : content/source/ai/protagonist_body.glb (3D AI Studio, Hunyuan 3.6 image-to-3D from an A-pose reference)
Output: build/protagonist/body_rigged.blend and content/game/protagonist/body_rig_report.json

1. import + join, find the facing direction from the feet (toes point forward) and rotate so the body faces -Y
   (Blender/Rigify convention, Panda3D forward after glTF export), scale to --height, ground at z = 0
2. topology: merge doubles, recalc normals, collapse-decimate to --tris (UVs kept), 2K textures
3. landmarks measured from the mesh: ankles, knees, hip centres, toe tips, heels, fingertips, torso depth per height
4. Rigify human meta-rig (fingers, no face rig: the face uses joint/shape units later), fitted:
   uniform scale to the measured height, spine re-centred in the torso, legs moved to the measured joints,
   each arm chain (with palm/fingers) rotated + scaled about the shoulder so the middle fingertip lands on the
   measured fingertip
5. rigify_generate -> control rig with IK/FK; mesh bound with automatic (heat) weights to the DEF bones,
   max 4 influences, normalised (vendored blender-character-rigging bind_mesh.py)
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy  # noqa: I001
import addon_utils
import bmesh
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
SK = ROOT / ".claude/skills"


def verts_np(ob):
    me = ob.data
    a = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", a)
    a = a.reshape(-1, 3)
    mw = np.array(ob.matrix_world)
    return a @ mw[:3, :3].T + mw[:3, 3]


def prep(src, height, tris, rep):
    bpy.ops.import_scene.gltf(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    if len(meshes) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    for o in list(bpy.data.objects):
        if o is not ob:
            bpy.data.objects.remove(o)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    ob.name = "Body"
    rep["raw_tris"] = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    V = verts_np(ob)
    zmin, zmax = V[:, 2].min(), V[:, 2].max()
    H = zmax - zmin
    # facing: feet region, principal horizontal axis, toes are farther from the ankle than the heel
    feet = V[V[:, 2] < zmin + 0.03 * H]
    ank = V[(V[:, 2] > zmin + 0.04 * H) & (V[:, 2] < zmin + 0.06 * H)]
    c = ank[:, :2].mean(0)
    best = None
    for ang in range(0, 360, 5):
        d = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
        ext = ((feet[:, :2] - c) @ d).max()
        if best is None or ext > best[0]:
            best = (ext, ang)
    front = best[1]
    yaw = -90 - front                    # rotate front direction onto -Y (angle -90 deg)
    ob.rotation_euler = (0, 0, math.radians(yaw))
    bpy.ops.object.transform_apply(rotation=True)
    s = height / H
    ob.scale = (s, s, s)
    bpy.ops.object.transform_apply(scale=True)
    V = verts_np(ob)
    ob.location = (-(V[:, 0].min() + V[:, 0].max()) / 2, -V[:, 1].mean(), -V[:, 2].min())
    bpy.ops.object.transform_apply(location=True)
    rep["facing_deg_raw"] = front
    rep["yaw_applied_deg"] = yaw
    # topology
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    cur = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    m = ob.modifiers.new("Dec", "DECIMATE")
    m.ratio = min(1.0, tris / cur)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier=m.name)
    for p in ob.data.polygons:
        p.use_smooth = True
    rep["tris"] = len(ob.data.polygons) if all(len(p.vertices) == 3 for p in ob.data.polygons) else \
        sum(len(p.vertices) - 2 for p in ob.data.polygons)
    for img in bpy.data.images:
        if img.size[0] > 2048:
            img.scale(2048, 2048)
    return ob


def landmarks(ob):
    V = verts_np(ob)
    H = V[:, 2].max()
    L = {"H": float(H)}

    def ctr(z0, z1, side, xmax):
        sel = V[(V[:, 2] > z0 * H) & (V[:, 2] < z1 * H) & (side * V[:, 0] > 0.004) & (np.abs(V[:, 0]) < xmax * H)]
        return Vector(((sel[:, 0].min() + sel[:, 0].max()) / 2, (sel[:, 1].min() + sel[:, 1].max()) / 2,
                       (z0 + z1) / 2 * H))
    for sd, side in (("L", 1), ("R", -1)):
        L[f"ankle.{sd}"] = ctr(0.045, 0.06, side, 0.2)
        L[f"knee.{sd}"] = ctr(0.27, 0.295, side, 0.2)
        L[f"thigh.{sd}"] = ctr(0.44, 0.46, side, 0.16)
        foot = V[(V[:, 2] < 0.035 * H) & (side * V[:, 0] > 0.004) & (np.abs(V[:, 0]) < 0.2 * H)]
        L[f"toe.{sd}"] = Vector((float(np.median(foot[:, 0])), float(foot[:, 1].min()), 0.02 * H))
        L[f"heel.{sd}"] = Vector((float(np.median(foot[:, 0])), float(foot[:, 1].max()), 0.0))
        i = np.argmax(side * V[:, 0])
        L[f"tip.{sd}"] = Vector(V[i].tolist())
    for z in (0.53, 0.60, 0.67, 0.74, 0.82, 0.87, 0.90, 0.95):
        sel = V[(np.abs(V[:, 2] - z * H) < 0.01 * H) & (np.abs(V[:, 0]) < 0.06 * H)]
        L[f"torso_y@{z}"] = float((sel[:, 1].min() + sel[:, 1].max()) / 2) if len(sel) else 0.0
    return L


def fit_metarig(L, rep):
    addon_utils.enable("rigify", default_set=True)
    bpy.ops.object.armature_human_metarig_add()
    meta = bpy.context.object
    meta.name = "metarig"
    bpy.ops.object.mode_set(mode="EDIT")
    eb = meta.data.edit_bones
    # drop the face rig (budget; the face is driven by its own units)
    face = eb.get("face")
    if face:
        for b in [face] + list(face.children_recursive):
            eb.remove(b)
    top = eb["spine.006"].tail.z
    s = L["H"] / top
    for b in eb:
        b.head *= s
        b.tail *= s
        b.roll = b.roll
    H = L["H"]
    # spine: keep heights, centre depth in the torso
    zs = {"spine": 0.53, "spine.001": 0.60, "spine.002": 0.67, "spine.003": 0.74, "spine.004": 0.82,
          "spine.005": 0.87, "spine.006": 0.90}
    names = list(zs)
    pts = [Vector((0.0, L[f"torso_y@{z}"], b_z)) for z, b_z in ((z, eb[n].head.z) for n, z in zs.items())]
    pts.append(Vector((0.0, L["torso_y@0.95"], H)))
    for i, n in enumerate(names):          # explicit chain: head_i = tail_{i-1}, so Rigify sees it connected
        eb[n].head, eb[n].tail = pts[i], pts[i + 1]
    for sd in ("L", "R"):
        th, sh, ft, toe, heel = (eb[f"thigh.{sd}"], eb[f"shin.{sd}"], eb[f"foot.{sd}"], eb[f"toe.{sd}"], eb[f"heel.02.{sd}"])
        hip = L[f"thigh.{sd}"].copy()
        hip.z = eb["spine"].head.z + 0.01 * H
        th.head = hip
        th.tail = L[f"knee.{sd}"] + Vector((0, -0.012 * H, 0))      # knee slightly forward of the leg centre
        sh.tail = L[f"ankle.{sd}"]
        ft.tail = Vector((L[f"ankle.{sd}"].x, (L[f"ankle.{sd}"].y + L[f"toe.{sd}"].y) / 2 - 0.01, 0.015 * H))
        toe.tail = L[f"toe.{sd}"]
        hx = L[f"heel.{sd}"]
        heel.head = Vector((hx.x - 0.025 * H * (1 if sd == "L" else -1), hx.y, 0))
        heel.tail = Vector((hx.x + 0.025 * H * (1 if sd == "L" else -1), hx.y, 0))
        p = eb[f"pelvis.{sd}"]
        p.head = eb["spine"].head
        # arm chain: similarity transform about the shoulder joint
        ua = eb[f"upper_arm.{sd}"]
        piv = ua.head.copy()
        tip_meta = eb[f"f_middle.03.{sd}"].tail.copy()
        a, b = tip_meta - piv, L[f"tip.{sd}"] - piv
        q = a.rotation_difference(b)
        k = b.length / a.length
        T = Matrix.Translation(piv) @ (q.to_matrix().to_4x4() @ Matrix.Scale(k, 4)) @ Matrix.Translation(-piv)
        chain = [ua] + list(ua.children_recursive)
        # snapshot first: a connected child's head IS its parent's tail, so in-place updates applied T twice
        snap = {e.name: (e.head.copy(), e.tail.copy()) for e in chain}
        for e in chain:
            h, t = snap[e.name]
            e.head, e.tail = T @ h, T @ t
        rep[f"arm_fit_{sd}"] = {"angle_deg": round(math.degrees(q.angle), 2), "scale": round(k, 3)}
    bpy.ops.object.mode_set(mode="OBJECT")
    rep["metarig_scale"] = round(s, 4)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tris", type=int, default=70000)
    ap.add_argument("--height", type=float, default=1.80)
    a = ap.parse_args()
    t0 = time.time()
    rep = {}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    body = prep(ROOT / "content/source/ai/protagonist_body.glb", a.height, a.tris, rep)
    L = landmarks(body)
    rep["landmarks"] = {k: (list(map(lambda x: round(x, 4), v)) if isinstance(v, Vector) else round(v, 4)) for k, v in L.items()}
    meta = fit_metarig(L, rep)
    bpy.context.view_layer.objects.active = meta
    bpy.ops.pose.rigify_generate()
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not meta)
    rig.name = "rig"
    meta.hide_set(True)
    sys.path.insert(0, str(SK / "blender-character-rigging/scripts"))
    import bind_mesh  # vendored EL4CTEO skill
    rep["bind"] = bind_mesh.run(armature=rig.name, meshes=[body.name], method="auto", limit=4)
    rep["deform_bones"] = sum(1 for b in rig.data.bones if b.use_deform)
    out = ROOT / "build/protagonist"
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "body_rigged.blend"))
    rep["seconds"] = round(time.time() - t0, 1)
    d = ROOT / "content/game/protagonist"
    d.mkdir(parents=True, exist_ok=True)
    (d / "body_rig_report.json").write_text(json.dumps(rep, indent=1))
    print("@@JSON@@" + json.dumps({k: rep[k] for k in rep if k != "landmarks"}))


if __name__ == "__main__":
    main()
