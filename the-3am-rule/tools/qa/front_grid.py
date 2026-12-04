#!/usr/bin/env python3
"""Front elevations (orthographic, from -Y) with a 1 m grid in asset coordinates, for measuring openings.

    python3 -I tools/qa/front_grid.py OUT.jpg house_a house_b ...

Grid lines every metre, labelled every 2 m (x across, z up, origin = asset origin: centred in X, ground z=0).
"""
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
out, names = sys.argv[1], sys.argv[2:]
R = 640
tiles = []
for nm in names:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "FLAT"
    sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x = sc.render.resolution_y = R
    bpy.ops.import_scene.gltf(filepath=str(ROOT / f"content/game/{nm}/{nm}.glb"))
    pts = [o.matrix_world @ Vector(c) for o in sc.objects if o.type == "MESH" for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    size = max(hi.x - lo.x, hi.z - lo.z) * 1.08
    cx, cz = (lo.x + hi.x) / 2, (lo.z + hi.z) / 2
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = size
    cam.location = (cx, lo.y - 30, cz)
    cam.rotation_euler = (1.5707963, 0, 0)
    p = f"/tmp/claude-0/s/997399979671/scratchpad/fg_{nm}.png"
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    im = Image.open(p).convert("RGB")
    d = ImageDraw.Draw(im)
    def px(x, z):
        return ((x - cx) / size + 0.5) * R, (0.5 - (z - cz) / size) * R
    import math
    for x in range(math.floor(lo.x), math.ceil(hi.x) + 1):
        a, b = px(x, lo.z), px(x, hi.z)
        d.line([a, b], fill=(255, 60, 60) if x % 2 == 0 else (120, 40, 40), width=1)
        if x % 2 == 0:
            d.text((a[0] + 2, R - 14), str(x), fill=(255, 120, 120))
    for z in range(0, math.ceil(hi.z) + 1):
        a, b = px(lo.x, z), px(hi.x, z)
        d.line([a, b], fill=(60, 200, 255) if z % 2 == 0 else (30, 90, 120), width=1)
        if z % 2 == 0:
            d.text((4, a[1] - 12), f"z{z}", fill=(120, 220, 255))
    d.text((6, 4), f"{nm}  front (-Y)  1 m grid", fill=(255, 255, 255))
    tiles.append(im)
cols = 3
S = Image.new("RGB", (cols * R, ((len(tiles) + cols - 1) // cols) * R), (0, 0, 0))
for i, t in enumerate(tiles):
    S.paste(t, ((i % cols) * R, (i // cols) * R))
S.save(out, quality=88)
print("@@JSON@@{\"ok\": true}")
