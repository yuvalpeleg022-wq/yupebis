#!/usr/bin/env python3
"""1104's front door, ajar. The AI house has its door painted on the facade; this cuts a real opening there and fits
a modelled door: casing, jamb lining, threshold, a 45 mm four-panel leaf hinged on the left and swung ~15 degrees
inward, a knob, and a short unlit hall behind it (the house interior proper comes later).

    python3 -I tools/street/protagonist_door.py           (reads house_12_protagonist_closed.glb, writes the .glb)

Opening = the door measured on the front-grid elevation (facades.json), grown to a real 0.90 x 2.03 m leaf where the
painted door was undersized. Faces whose centroid falls inside the opening volume are removed; the casing covers the
ragged edge of the cut.
"""
import json
import math
from pathlib import Path

import bpy  # noqa: I001  (bpy first: it provides bmesh/mathutils)
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "content/game/house_12_protagonist"
door = json.loads((ROOT / "content/game/street/facades.json").read_text())["house_12_protagonist"]["door"]
OPEN_DEG = 15.0

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(D / "house_12_protagonist_closed.glb"))
house = next(o for o in bpy.context.scene.objects if o.type == "MESH")
house.data.transform(house.matrix_world)
house.matrix_world.identity()

W, H = 0.90, 2.03
cx = door["x"]
z0 = door["z"] - door["h"] / 2 + 0.02          # sill: bottom of the painted leaf
bvh = BVHTree.FromObject(house, bpy.context.evaluated_depsgraph_get())
hits = []
for dx in (-0.3, 0.0, 0.3):
    for dz in (0.5, 1.0, 1.5):
        h = bvh.ray_cast(Vector((cx + dx, -20, z0 + dz)), Vector((0, 1, 0)))
        if h[0] is not None:
            hits.append(h[0].y)
yf = sorted(hits)[len(hits) // 2]               # facade plane at the door (median: ignores trim)
print("facade y", yf, "sill z", z0)

# --- cut
bm = bmesh.new()
bm.from_mesh(house.data)
x0, x1, zt = cx - W / 2, cx + W / 2, z0 + H
kill = [f for f in bm.faces if x0 < f.calc_center_median().x < x1 and z0 < f.calc_center_median().z < zt
        and yf - 0.25 < f.calc_center_median().y < yf + 0.30]
bmesh.ops.delete(bm, geom=kill, context="FACES")
bm.to_mesh(house.data)
bm.free()
print("faces removed", len(kill))


def mat(name, rgb, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    return m


def boxobj(name, lo, hi, m, parent=None):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector([lo[i] + (v.co[i] + 0.5) * (hi[i] - lo[i]) for i in range(3)])
    # box-projected UVs (1 unit = 1 m): without UVs the exporter writes no tangents and simplepbr's normal-map path
    # shades these parts NaN-black in the engine (seen as a black, ragged doorway)
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        a, b = [(1, 2), (0, 2), (0, 1)][ax]
        for lp in f.loops:
            lp[uv].uv = (lp.vert.co[a], lp.vert.co[b])
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    me.materials.append(m)
    if parent:
        ob.parent = parent
    return ob


trim = mat("DoorTrim", (0.62, 0.61, 0.58), 0.55)            # weathered white paint
leafm = mat("DoorLeaf", (0.035, 0.075, 0.058), 0.42)         # the painted door's dark green
hall = mat("HallWall", (0.30, 0.27, 0.23), 0.85)
floor = mat("HallFloor", (0.16, 0.10, 0.06), 0.6)
brass = mat("Knob", (0.55, 0.42, 0.22), 0.35)
brass.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
parts = []
c, t = 0.11, 0.035                                             # casing width / projection
parts += [boxobj("CasingL", (x0 - c, yf - t, z0), (x0, yf + 0.02, zt + c), trim),
          boxobj("CasingR", (x1, yf - t, z0), (x1 + c, yf + 0.02, zt + c), trim),
          boxobj("Head", (x0 - c - 0.02, yf - t - 0.01, zt), (x1 + c + 0.02, yf + 0.02, zt + c + 0.04), trim),
          boxobj("Threshold", (x0 - 0.02, yf - 0.06, z0 - 0.03), (x1 + 0.02, yf + 0.16, z0 + 0.012), trim)]
jd = 0.16                                                      # wall thickness lining the opening
parts += [boxobj("JambL", (x0 - 0.02, yf, z0), (x0, yf + jd, zt), trim),
          boxobj("JambR", (x1, yf, z0), (x1 + 0.02, yf + jd, zt), trim),
          boxobj("JambH", (x0, yf, zt), (x1, yf + jd, zt + 0.02), trim)]
# a short hall: back + side walls, floor, ceiling
hy0, hy1 = yf + jd, yf + jd + 2.6
hx0, hx1 = cx - 0.75, cx + 1.25
parts += [boxobj("HallBack", (hx0, hy1, z0), (hx1, hy1 + 0.05, z0 + 2.5), hall),
          boxobj("HallL", (hx0 - 0.05, hy0, z0), (hx0, hy1, z0 + 2.5), hall),
          boxobj("HallR", (hx1, hy0, z0), (hx1 + 0.05, hy1, z0 + 2.5), hall),
          boxobj("HallFloor", (hx0, hy0, z0 - 0.05), (hx1, hy1, z0), floor),
          boxobj("HallCeil", (hx0, hy0, z0 + 2.5), (hx1, hy1, z0 + 2.55), hall)]     # no front wall: the facade is it
# leaf: hinge at the left jamb, inner face of the wall; four raised panels on the street side
hinge = bpy.data.objects.new("DoorHinge", None)
bpy.context.scene.collection.objects.link(hinge)
hinge.location = (x0 + 0.005, yf + 0.06, z0 + 0.005)
lw, lh, lt = W - 0.012, H - 0.012, 0.045
leaf = boxobj("DoorLeaf", (0, 0, 0), (lw, lt, lh), leafm, hinge)
for i, (px, pz, pw, ph) in enumerate(((0.12, 0.12, 0.29, 0.78), (lw - 0.41, 0.12, 0.29, 0.78),
                                     (0.12, 1.05, 0.29, 0.82), (lw - 0.41, 1.05, 0.29, 0.82))):
    boxobj(f"Panel{i}", (px, -0.008, pz), (px + pw, 0.0, pz + ph), leafm, hinge)
knob = bpy.ops.mesh.primitive_uv_sphere_add(radius=0.03, location=(lw - 0.08, -0.05, 0.95))
kb = bpy.context.active_object
kb.data.materials.append(brass)
kb.data.uv_layers.new(name="UVMap") if not kb.data.uv_layers else None
kb.parent = hinge
boxobj("Rose", (lw - 0.1, -0.012, 0.93), (lw - 0.06, 0.0, 0.97), brass, hinge)
hinge.rotation_euler = (0, 0, math.radians(OPEN_DEG))         # +Z rotation carries the latch edge to +Y: inward (QA caught -Z swinging it out)
bpy.context.view_layer.update()

for o in bpy.context.scene.objects:
    o.select_set(o.type == "MESH")
out = D / "house_12_protagonist.glb"
bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", use_selection=True, export_tangents=True,
                          export_cameras=False, export_lights=False, export_apply=True,
                          export_image_format="JPEG", export_jpeg_quality=88)
gap = (lw) * math.sin(math.radians(OPEN_DEG))
info = {"ok": True, "facade_y": round(yf, 3), "sill_z": round(z0, 3), "opening_m": [W, H], "faces_removed": len(kill),
        "open_deg": OPEN_DEG, "latch_gap_x_m": round(lw - lw * math.cos(math.radians(OPEN_DEG)), 3), "leaf_swing_depth_m": round(gap, 3), "bytes": out.stat().st_size}
(D / "door_ajar.json").write_text(json.dumps(info, indent=1))
print("@@JSON@@" + json.dumps(info))
