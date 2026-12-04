#!/usr/bin/env python3
"""Neutral-light check of 1104's ajar door: two perspective views (front-left, and close from the latch side)."""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
d = json.loads((ROOT / "content/game/house_12_protagonist/door_ajar.json").read_text())
door = json.loads((ROOT / "content/game/street/facades.json").read_text())["house_12_protagonist"]["door"]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "TEXTURE"
sc.display.shading.show_shadows = True
sc.display.shading.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 800, 600
bpy.ops.import_scene.gltf(filepath=str(ROOT / "content/game/house_12_protagonist/house_12_protagonist.glb"))
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
sc.collection.objects.link(cam)
sc.camera = cam
tgt = Vector((door["x"], d["facade_y"], d["sill_z"] + 1.0))
tiles = []
for i, off in enumerate((Vector((2.5, -6.0, 0.9)), Vector((1.3, -2.2, 0.75)))):
    cam.location = tgt + off
    cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 30
    p = f"/tmp/claude-0/s/997399979671/scratchpad/door_{i}.png"
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    tiles.append(Image.open(p).convert("RGB"))
S = Image.new("RGB", (1600, 600))
for i, t in enumerate(tiles):
    S.paste(t, (800 * i, 0))
S.save(sys.argv[1], quality=88)
print('@@JSON@@{"ok": true}')
