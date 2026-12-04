#!/usr/bin/env python3
"""Workbench views (front, side, back, 3/4 close of neck, 3/4 close of back hem) of objects in a .blend, open edges drawn in red.

    python3 -I tools/qa/garment_view.py file.blend OUT.jpg Obj1,Obj2 [Body]
"""
import sys
from pathlib import Path

import bpy  # noqa: I001
import bmesh
from mathutils import Vector
from PIL import Image

blend, out, names = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
show_body = len(sys.argv) > 4
bpy.ops.wm.open_mainfile(filepath=blend)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = __import__("os").environ.get("GV_COLOR", "OBJECT")
sc.display.shading.show_cavity = True
sc.display.shading.show_shadows = False
sc.render.resolution_x, sc.render.resolution_y = 420, 620
for o in sc.objects:
    o.hide_render = not (o.name in names or (show_body and o.name == "Body"))
    o.color = (0.75, 0.6, 0.5, 1) if o.name == "Body" else (0.45, 0.5, 0.6, 1)
# open edges -> thin red tubes
for nm in names:
    ob = bpy.data.objects[nm]
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    cu = bpy.data.curves.new(nm + "_edges", "CURVE")
    cu.bevel_depth = 0.0025
    for e in bm.edges:
        if e.is_boundary:
            sp = cu.splines.new("POLY")
            sp.points.add(1)
            for i, v in enumerate(e.verts):
                p = ob.matrix_world @ v.co
                sp.points[i].co = (p.x, p.y, p.z, 1)
    eo = bpy.data.objects.new(nm + "_edges", cu)
    eo.color = (1, 0.05, 0.05, 1)
    sc.collection.objects.link(eo)
    bm.free()
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
sc.collection.objects.link(cam)
sc.camera = cam
import os
LEGS = os.environ.get("GV_LEGS")
views = [((0, -4, 1.1), (0, 0, 1.1), 2.0), ((4, 0, 1.1), (0, 0, 1.1), 2.0), ((0, 4, 1.1), (0, 0, 1.1), 2.0),
         ((0.45, -0.75, 1.62), (0, 0, 1.42), 0.6), ((0.35, 1.0, 1.05), (0, 0.05, 1.0), 0.6)]
if LEGS:
    views = [((0, -4, 0.6), (0, 0, 0.6), 1.3), ((4, 0, 0.6), (0, 0, 0.6), 1.3), ((0, 4, 0.6), (0, 0, 0.6), 1.3),
             ((0.3, -0.75, 0.95), (0, 0, 0.88), 0.6), ((0.3, 0.75, 0.9), (0, 0, 0.85), 0.6)]
tiles = []
for i, (loc, at, scale) in enumerate(views):
    cam.location = loc
    cam.rotation_euler = (Vector(at) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cam.data.type = "ORTHO" if i < 3 else "PERSP"
    cam.data.ortho_scale = scale
    cam.data.lens = 40
    p = f"/tmp/claude-0/s/997399979671/scratchpad/gv_{i}.png"
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    tiles.append(Image.open(p).convert("RGB"))
S = Image.new("RGB", (420 * len(tiles), 620))
for i, t in enumerate(tiles):
    S.paste(t, (420 * i, 0))
S.save(out, quality=88)
print('@@JSON@@{"ok": true}')
