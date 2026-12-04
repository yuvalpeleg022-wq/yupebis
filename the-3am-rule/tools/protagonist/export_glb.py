#!/usr/bin/env python3
"""anim.blend -> content/game/protagonist/protagonist.glb for the engine.

Exports the body + garments + shoes + trims skinned to the Rigify DEF bones only (export_def_bones), with every NLA
track as its own glTF animation (sampled at 30 fps from the control rig, so IK/constraints are baked).
"""
import json
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "build/protagonist/anim.blend"))
sc = bpy.context.scene
sc.render.fps = 30
rig = bpy.data.objects["rig"]
keep = {"rig"} | {o.name for o in sc.objects if o.type == "MESH" and o.parent == rig and not o.name.startswith("WGT")}
for o in sc.objects:
    o.select_set(o.name in keep)
rig.animation_data.action = None
for t in rig.animation_data.nla_tracks:
    t.mute = False
out = ROOT / "content/game/protagonist/protagonist.glb"
out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", use_selection=True, export_def_bones=True,
                          export_animation_mode="NLA_TRACKS", export_force_sampling=True, export_frame_step=1,
                          export_skins=True, export_all_influences=False, export_morph=True, export_apply=True,   # applies Mask (hidden skin) + Solidify; Armature stays as the skin
                          export_image_format="JPEG", export_jpeg_quality=90, export_cameras=False, export_lights=False)
info = {"ok": True, "objects": sorted(keep), "tracks": [t.name for t in rig.animation_data.nla_tracks],
        "bytes": out.stat().st_size}
print("@@JSON@@" + json.dumps(info))
