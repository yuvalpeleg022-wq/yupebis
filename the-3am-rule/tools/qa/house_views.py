#!/usr/bin/env python3
"""Four orthographic-ish elevations of each refined asset, labelled by the side's compass direction in the
asset's own frame (-Y = the side the refine step currently treats as the FRONT). Workbench, textured.

    python3 -I tools/qa/house_views.py OUT.jpg name1 name2 ...
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
out, names = sys.argv[1], sys.argv[2:]
R = 420
tiles = []
for nm in names:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x = sc.render.resolution_y = R
    bpy.ops.import_scene.gltf(filepath=str(ROOT / f"content/game/{nm}/{nm}.glb"))
    obs = [o for o in sc.objects if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    c = (lo + hi) / 2
    size = max(hi - lo)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = size * 1.15
    for i, (lab, az) in enumerate((("S(-Y,front)", 0), ("E(+X)", 90), ("N(+Y)", 180), ("W(-X)", 270))):
        a = math.radians(az)
        d = Vector((math.sin(a), -math.cos(a), 0.25)).normalized()
        cam.location = c + d * size * 3
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        p = f"/tmp/claude-0/s/997399979671/scratchpad/hv_{nm}_{i}.png"
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        tiles.append((nm, lab, p, tuple(round(v, 1) for v in (hi - lo))))
from PIL import Image, ImageDraw  # noqa: E402

S = Image.new("RGB", (4 * R, len(names) * (R + 22)), (20, 20, 22))
for k, (nm, lab, p, dims) in enumerate(tiles):
    i, j = divmod(k, 4)
    S.paste(Image.open(p).convert("RGB"), (j * R, i * (R + 22) + 22))
    ImageDraw.Draw(S).text((j * R + 6, i * (R + 22) + 5), f"{nm}  {lab}  {dims} m", fill=(235, 235, 235))
S.save(out, quality=85)
print("@@JSON@@{\"ok\": true}")
