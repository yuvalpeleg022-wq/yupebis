#!/usr/bin/env python3
"""Rigify (bundled with Blender 5.1) -> deform-only game skeleton -> glTF with a walk clip, headless.

    python3 -I rigify_game_rig.py --out DIR [--metarig basic|human] [--frames 32]

1. adds a Rigify meta-rig (basic human: no face/fingers; human: full), generates the control rig
2. builds a segmented mannequin: one capsule-ish cylinder per DEF bone, rigid-weighted to that bone
3. animates a two-step walk cycle on the CONTROL bones (foot_ik.*, torso) - the deform bones follow through
   Rigify's constraints, exactly how an animator would work
4. exports glTF with export_def_bones=True (only deforming joints reach the engine) and sampled animation

Writes DIR/rigify_mannequin.glb and DIR/rigify_report.json (bone counts, joint budget check, clip frames).
Project budget: <= 100 skinned joints per character (simplepbr/GPU skinning; the hero rigs use 88-90).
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
from mathutils import Vector

JOINT_BUDGET = 100


def build(out, metarig="basic", frames=32):
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("rigify", default_set=True)
    if metarig == "basic":
        bpy.ops.object.armature_basic_human_metarig_add()
    else:
        bpy.ops.object.armature_human_metarig_add()
    meta = bpy.context.active_object
    bpy.ops.pose.rigify_generate()
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not meta)
    bones = rig.data.bones
    deform = [b for b in bones if b.use_deform]
    # mannequin
    bm = bmesh.new()
    groups = []
    for gi, b in enumerate(deform):
        h, t = rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local
        L = (t - h).length
        r = max(0.02, min(0.09, L * 0.22))
        ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=r, radius2=r * 0.8, depth=L)
        axis = (t - h).normalized()
        q = Vector((0, 0, 1)).rotation_difference(axis)
        for v in ret["verts"]:
            v.co = q @ v.co + (h + t) / 2
        groups.append((b.name, ret["verts"]))
    me = bpy.data.meshes.new("mannequin")
    bm.verts.index_update()
    vmap = {name: [v.index for v in vs] for name, vs in groups}
    bm.to_mesh(me)
    bm.free()
    body = bpy.data.objects.new("mannequin", me)
    bpy.context.collection.objects.link(body)
    for name, ids in vmap.items():
        vg = body.vertex_groups.new(name=name)
        vg.add(ids, 1.0, "REPLACE")
    body.parent = rig
    mod = body.modifiers.new("rig", "ARMATURE")
    mod.object = rig
    meta.hide_set(True)
    # walk cycle on control bones
    scn = bpy.context.scene
    scn.frame_start, scn.frame_end = 1, frames
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="POSE")
    pb = rig.pose.bones
    keyed = []
    for f in range(1, frames + 1, 2):
        ph = (f - 1) / frames * 2 * math.pi
        for side, off in (("L", 0.0), ("R", math.pi)):
            n = f"foot_ik.{side}"
            if n in pb:
                pb[n].location = (0.0, 0.28 * math.sin(ph + off), max(0.0, 0.09 * math.cos(ph + off)))
                pb[n].keyframe_insert("location", frame=f)
                keyed.append(n)
        if "torso" in pb:
            pb["torso"].location = (0.0, 0.0, -0.03 * abs(math.cos(ph)))
            pb["torso"].keyframe_insert("location", frame=f)
            keyed.append("torso")
    bpy.ops.object.mode_set(mode="OBJECT")
    # push the clip to an NLA track named like the clip: the project exports NLA_TRACKS (see
    # tools/blender/human/build_human.py export_glb) and Actor then sees exactly one clip called "walk"
    ad = rig.animation_data
    act = ad.action
    act.name = "walk"
    tr = ad.nla_tracks.new()
    tr.name = "walk"
    tr.strips.new("walk", int(act.frame_range[0]), act)
    ad.action = None
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    body.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(out / "rigify_mannequin.glb"), export_format="GLB",
                              use_selection=True, export_def_bones=True, export_animations=True,
                              export_force_sampling=True, export_animation_mode="NLA_TRACKS",
                              # keep every channel at the full frame count: panda3d-gltf 1.3.0 asserts
                              # "mismatched number of frames" on optimised (pruned) channels
                              export_optimize_animation_size=False)
    rep = {"metarig": metarig, "rig_bones": len(bones), "deform_bones": len(deform),
           "joint_budget": JOINT_BUDGET, "within_budget": len(deform) <= JOINT_BUDGET,
           "keyed_controls": sorted(set(keyed)), "frames": frames, "deform_names": [b.name for b in deform],
           "seconds": round(time.time() - t0, 2)}
    (out / "rigify_report.json").write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--metarig", default="basic", choices=["basic", "human"])
    ap.add_argument("--frames", type=int, default=32)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    r = build(a.out, a.metarig, a.frames)
    r.pop("deform_names")
    print("@@JSON@@" + json.dumps(r))
