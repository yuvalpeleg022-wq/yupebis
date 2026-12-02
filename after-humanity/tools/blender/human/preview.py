#!/usr/bin/env python3
"""Close-up previews of an assembled character (.blend) in face pose units and body clips.

    python3 -I tools/blender/human/preview.py --char okafor --units Rest,JawDrop,LipsKiss --out DIR
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[3]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--char", required=True)
    ap.add_argument("--units", default="Rest,JawDrop,LipsKiss,LeftUpperLidClosed,MouthLeftPullUp")
    ap.add_argument("--clip", default="")
    ap.add_argument("--frames", default="")
    ap.add_argument("--out", default=str(ROOT / "media" / "screenshots" / "d02_build"))
    ap.add_argument("--view", default="face", choices=["face", "face34", "hands", "body"])
    ap.add_argument("--engine", default="EEVEE")
    a = ap.parse_args(argv)
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "content" / "_cache" / f"{a.char}_human.blend"))
    sc = bpy.context.scene
    rig = bpy.data.objects["rig"]
    tracks = rig.animation_data.nla_tracks
    units = None
    for t in tracks:
        if t.name == "face_units":
            act = t.strips[0].action
            units = act
    sc.render.engine = "BLENDER_EEVEE_NEXT" if a.engine == "EEVEE" and "BLENDER_EEVEE_NEXT" in \
        [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else \
        ("BLENDER_EEVEE" if a.engine == "EEVEE" else "BLENDER_WORKBENCH")
    sc.render.resolution_x, sc.render.resolution_y = 720, 720
    world = sc.world or bpy.data.worlds.new("w")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.02, 0.02, 0.025, 1)
    for nm, loc, energy, size in (("key", (0.9, 1.4, 1.9), 60, 0.5), ("fill", (-1.2, 1.0, 1.6), 18, 1.0),
                                  ("rim", (-0.6, -1.2, 1.9), 40, 0.4)):
        ld = bpy.data.lights.new(nm, "AREA")
        ld.energy = energy
        ld.size = size
        lo = bpy.data.objects.new(nm, ld)
        sc.collection.objects.link(lo)
        lo.location = loc
        d = Vector((0, 0, 1.45)) - Vector(loc)
        lo.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 85
    cam.data.clip_start = 0.01

    def frame_cam():
        bpy.context.view_layer.update()
        pb = rig.pose.bones
        if a.view in ("face", "face34"):
            h = rig.matrix_world @ pb["head"].head
            tgt = h + Vector((0, 0.03, 0.06))
            off = Vector((0, 0.62, 0.0)) if a.view == "face" else Vector((0.36, 0.5, 0.02))
        elif a.view == "hands":
            tgt = rig.matrix_world @ pb["hand_r"].tail
            off = Vector((0.12, 0.38, 0.12))
        else:
            tgt = rig.matrix_world @ pb["pelvis"].head + Vector((0, 0, 0.1))
            off = Vector((1.4, 3.2, 0.2))
            cam.data.lens = 50
        cam.location = tgt + off
        cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.clip:
        for t in tracks:
            t.mute = t.name != a.clip
            t.is_solo = False
        frames = [int(x) for x in a.frames.split(",")] if a.frames else [0]
        for f in frames:
            sc.frame_set(f)
            frame_cam()
            sc.render.filepath = str(out / f"{a.char}_{a.clip}_{f:03d}_{a.view}.png")
            bpy.ops.render.render(write_still=True)
        return
    # unit index = frame number; map names via the json order used at build time
    import json
    order = json.loads((ROOT / "content" / "_cache" / "makehuman" / "face-poseunits.json").read_text())["framemapping"]
    for un in a.units.split(","):
        for t in tracks:
            t.mute = t.name != "fu_" + un
        sc.frame_set(1)
        frame_cam()
        sc.render.filepath = str(out / f"{a.char}_unit_{un}_{a.view}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
