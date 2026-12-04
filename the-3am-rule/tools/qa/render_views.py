#!/usr/bin/env python3
"""Workbench QA renders of a .blend (bpy module): N views of the objects, textured, armature shown in front.

    python3 -I tools/qa/render_views.py FILE.blend OUT.png [--views front,side,back] [--res 640x900]
        [--pose ACTION:FRAME] [--target z_center] [--dist 3.2] [--hide NAME,...]
Writes one horizontal strip. Used for rig fitting, clothing and pose evidence.
"""
import argparse, math, sys
from pathlib import Path
import bpy
from mathutils import Vector

ap = argparse.ArgumentParser()
ap.add_argument("blend"); ap.add_argument("out")
ap.add_argument("--views", default="front,side,back"); ap.add_argument("--res", default="560x900")
ap.add_argument("--pose"); ap.add_argument("--dist", type=float, default=3.4); ap.add_argument("--zc", type=float, default=0.95)
ap.add_argument("--lens", type=float, default=50); ap.add_argument("--hide", default=""); ap.add_argument("--bones", action="store_true")
a = ap.parse_args()
bpy.ops.wm.open_mainfile(filepath=a.blend)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "TEXTURE"
sc.display.shading.show_cavity = True
w, h = map(int, a.res.split("x")); sc.render.resolution_x, sc.render.resolution_y = w, h
sc.render.film_transparent = False
for n in filter(None, a.hide.split(",")):
    if n in bpy.data.objects: bpy.data.objects[n].hide_render = True
for o in bpy.data.objects:
    if o.type == "ARMATURE":
        o.hide_render = not a.bones
        o.show_in_front = True
if a.pose:
    act, fr = a.pose.split(":")
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o.name == "rig")
    rig.animation_data_create(); rig.animation_data.action = bpy.data.actions[act]
    sc.frame_set(int(fr))
cam = bpy.data.objects.new("qa_cam", bpy.data.cameras.new("qa_cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.lens = a.lens
angles = {"front": -90, "side": 0, "back": 90, "left": 180, "q": -55}
paths = []
for v in a.views.split(","):
    ang = math.radians(angles[v])
    cam.location = (a.dist * math.cos(ang), a.dist * math.sin(ang), a.zc)
    cam.rotation_euler = (Vector((0, 0, a.zc)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    p = Path(a.out).with_suffix(f".{v}.png"); sc.render.filepath = str(p)
    bpy.ops.render.render(write_still=True); paths.append(p)
from PIL import Image
ims = [Image.open(p) for p in paths]; W = Image.new("RGB", (w * len(ims), h))
for i, im in enumerate(ims): W.paste(im, (w * i, 0)); paths[i].unlink()
W.save(a.out); print("@@JSON@@{\"ok\": true}")
