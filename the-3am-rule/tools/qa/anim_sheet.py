#!/usr/bin/env python3
"""Contact sheets of the protagonist's clips: side view (+X) and front view, N evenly spaced frames, Workbench
studio light, camera follows the root horizontally, a fixed floor line at z=0 and a 10 cm grid for judging contact.

    python3 -I tools/qa/anim_sheet.py OUT.jpg Walk,Run,CrouchWalk [frames_per_clip]
"""
import sys
from pathlib import Path

import bpy
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
out, clips = sys.argv[1], sys.argv[2].split(",")
N = int(sys.argv[3]) if len(sys.argv) > 3 else 8
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "build/protagonist/anim.blend"))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "TEXTURE"
sc.display.shading.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 300, 420
sc.render.film_transparent = False
for o in sc.objects:
    if o.name.startswith("WGT") or o.name == "metarig":
        o.hide_render = True
rig = bpy.data.objects["rig"]
ad = rig.animation_data
for t in ad.nla_tracks:
    t.mute = True
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = "ORTHO"
cam.data.ortho_scale = 2.3
# floor plane so contact reads
bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
tmp = Path("/tmp/claude-0/s/997399979671/scratchpad/as.png")
rows = []
for clip in clips:
    act = bpy.data.actions[clip]
    ad.action = act
    if hasattr(ad, "action_slot") and act.slots:
        ad.action_slot = act.slots[0]
    f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
    frames = [round(f0 + (f1 - f0) * i / N) for i in range(N)]
    for view in ("side", "front"):
        row = []
        for f in frames:
            sc.frame_set(f)
            hips = rig.matrix_world @ rig.pose.bones["torso"].head
            if view == "side":
                cam.location = (6.0, hips.y, 1.0)
                cam.rotation_euler = (1.5708, 0, 1.5708)
            else:
                cam.location = (hips.x, hips.y - 6.0, 1.0)
                cam.rotation_euler = (1.5708, 0, 0)
            sc.render.filepath = str(tmp)
            bpy.ops.render.render(write_still=True)
            im = Image.open(tmp).convert("RGB")
            d = ImageDraw.Draw(im)
            zpx = lambda z: (0.5 - (z - 1.0) / 2.3) * 420          # ortho_scale spans the larger (vertical) side
            for z10 in range(0, 4):
                y = zpx(z10 * 0.1)
                d.line([(0, y), (300, y)], fill=(255, 40, 40) if z10 == 0 else (90, 90, 160), width=1)
            d.text((4, 4), f"{clip} {view} f{f}", fill=(255, 255, 0))
            row.append(im)
        rows.append(row)
S = Image.new("RGB", (300 * N, 420 * len(rows)))
for j, row in enumerate(rows):
    for i, im in enumerate(row):
        S.paste(im, (i * 300, j * 420))
S.save(out, quality=86)
print('@@JSON@@{"ok": true}')
