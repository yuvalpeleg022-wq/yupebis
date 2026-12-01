"""Render a contact sheet of animation poses for visual QA of a rigged character.

python3 -I tools/blender/render_pose_sheet.py RIG.blend OUT.png clip:frame [clip:frame ...]
"""
import math
import sys

import bpy
from mathutils import Vector

blend, out = sys.argv[1], sys.argv[2]
shots = [a.split(":") for a in sys.argv[3:]]
bpy.ops.wm.open_mainfile(filepath=blend)
sc = bpy.context.scene
rig = bpy.data.objects["rig"]
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.lens = 50
key = bpy.data.objects.new("key", bpy.data.lights.new("key", "SUN"))
key.data.energy = 3.5
key.rotation_euler = (math.radians(50), 0, math.radians(30))
sc.collection.objects.link(key)
rim = bpy.data.objects.new("rim", bpy.data.lights.new("rim", "SUN"))
rim.data.energy = 1.5
rim.rotation_euler = (math.radians(60), 0, math.radians(200))
sc.collection.objects.link(rim)
floor = bpy.data.meshes.new("floor")
floor.from_pydata([(-3, -3, 0), (3, -3, 0), (3, 3, 0), (-3, 3, 0)], [], [(0, 1, 2, 3)])
fo = bpy.data.objects.new("floor", floor)
sc.collection.objects.link(fo)
sc.world = bpy.data.worlds.new("w")
sc.world.color = (0.18, 0.18, 0.2)
sc.render.engine = "BLENDER_EEVEE"
sc.eevee.taa_render_samples = 8
sc.render.resolution_x, sc.render.resolution_y = 420, 560
tiles = []
for i, sh in enumerate(shots):
    clip, frame = sh[0], sh[1]
    act = bpy.data.actions[clip]
    rig.animation_data.action = act
    for t in rig.animation_data.nla_tracks:
        t.mute = True
    sc.frame_set(int(frame))
    view = (shots[i][2] if len(shots[i]) > 2 else "q")
    ang = {"q": 35, "s": 90, "f": 0, "b": 180}[view]
    r = 4.2
    a = math.radians(ang)
    cam.location = (r * math.sin(a), r * math.cos(a), 1.0)
    d = Vector((0, 0, 0.85)) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = f"{out}_{i}.png"
    bpy.ops.render.render(write_still=True)
    tiles.append((sc.render.filepath, f"{clip}:{frame}"))
from PIL import Image, ImageDraw
W, Hh = 420, 560
cols = min(5, len(tiles))
rows = (len(tiles) + cols - 1) // cols
sheet = Image.new("RGB", (cols * W, rows * Hh), "black")
dr = ImageDraw.Draw(sheet)
for i, (fp, lab) in enumerate(tiles):
    im = Image.open(fp).convert("RGB")
    x, y = (i % cols) * W, (i // cols) * Hh
    sheet.paste(im, (x, y))
    dr.text((x + 6, y + 6), lab, fill="yellow")
sheet.save(out)
print("sheet", out)
