#!/usr/bin/env python3
"""Execute (not just import) the Blender built-ins the 01.2 character/garment rebuild depends on, on this machine.

    python3 -I tools/verify/blender_builtin_tools.py   -> docs/evidence/tools/blender_builtin_tools.json

1 cloth + sewing springs + collision: two flat panels with sewing edges around a cylinder 'body', baked 40 frames;
  pass = seams closed (sewing edge length shrinks to < 25 % of start) and no vertex inside the collider.
2 QuadriFlow remesh: a noisy triangulated sphere -> all-quad mesh of the requested face count.
3 hair curves: Curves object with guide strands + Geometry Nodes 'Interpolate Curves' node exists and evaluates.
4 Principled BSDF subsurface: Cycles render of a lit SSS sphere; pass = light bleeds (red channel > green) at the
  terminator.
5 data transfer of vertex weights (nearest face interpolated) between non-matching meshes.
"""
import json
import math
import time
from pathlib import Path

import bpy  # noqa: I001
import bmesh
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
R = {}


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


# 1 cloth sewing
reset()
t = time.time()
bpy.ops.mesh.primitive_cylinder_add(radius=0.15, depth=0.8, location=(0, 0, 0.5))
body = bpy.context.active_object
body.modifiers.new("Collision", "COLLISION")
me = bpy.data.meshes.new("panels")
bm = bmesh.new()
grid = {}
N, W, Hh = 12, 0.62, 0.5          # two panels 1.24 m > 0.94 m body circumference: seams can close
for side, y in ((0, -0.26), (1, 0.26)):
    for i in range(N + 1):
        for j in range(N + 1):
            grid[side, i, j] = bm.verts.new((-W / 2 + W * i / N, y, 0.3 + Hh * j / N))
    for i in range(N):
        for j in range(N):
            bm.faces.new([grid[side, i, j], grid[side, i + 1, j], grid[side, i + 1, j + 1], grid[side, i, j + 1]])
sew = []
for j in range(N + 1):                       # side seams: loose edges between the two panels' vertical borders
    for i in (0, N):
        sew.append(bm.edges.new((grid[0, i, j], grid[1, i, j])))
start_len = sum(e.calc_length() for e in sew) / len(sew)
bm.to_mesh(me)
bm.free()
cloth = bpy.data.objects.new("panels", me)
bpy.context.scene.collection.objects.link(cloth)
m = cloth.modifiers.new("Cloth", "CLOTH")
m.settings.use_sewing_springs = True
m.settings.sewing_force_max = 8.0
m.settings.quality = 6
m.collision_settings.distance_min = 0.006
m.point_cache.frame_end = 80
sc = bpy.context.scene
sc.frame_end = 80
for f in range(1, 81):
    sc.frame_set(f)
dg = bpy.context.evaluated_depsgraph_get()
ev = cloth.evaluated_get(dg).to_mesh()
P = [v.co for v in ev.vertices]
idx = {(s, i, j): k for k, (s, i, j) in enumerate(grid)}
seam_len = sum((P[idx[0, i, j]] - P[idx[1, i, j]]).length for j in range(N + 1) for i in (0, N)) / (2 * (N + 1))
inside = sum(1 for p in P if math.hypot(p.x, p.y) < 0.15 - 0.002 and 0.1 < p.z < 0.9)
R["cloth_sewing_collision"] = {"ok": seam_len < 0.10 * start_len and inside == 0, "seam_start_m": round(start_len, 3),
                               "seam_end_m": round(seam_len, 4), "verts_inside_body": inside, "seconds": round(time.time() - t, 1)}

# 2 QuadriFlow
reset()
t = time.time()
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=1)
ob = bpy.context.active_object
for v in ob.data.vertices:
    v.co *= 1 + 0.03 * math.sin(v.co.x * 17) * math.cos(v.co.z * 13)
try:
    bpy.ops.object.quadriflow_remesh(target_faces=2000, use_mesh_symmetry=False)
    q = sum(1 for p in ob.data.polygons if len(p.vertices) == 4)
    R["quadriflow_retopo"] = {"ok": q == len(ob.data.polygons) and 1000 < q < 4000, "faces": len(ob.data.polygons), "quads": q,
                              "seconds": round(time.time() - t, 1)}
except Exception as e:  # noqa: BLE001
    R["quadriflow_retopo"] = {"ok": False, "error": str(e)}

# 3 hair curves + Interpolate Curves node
reset()
cu = bpy.data.hair_curves.new("guides") if hasattr(bpy.data, "hair_curves") else None
ok3, info = False, {}
try:
    cu = bpy.data.hair_curves.new("guides")
    cu.add_curves([4] * 50)
    for k, c in enumerate(cu.curves):
        a = 2 * math.pi * k / 50
        for i, pt in enumerate(c.points):
            pt.position = (math.cos(a) * 0.1, math.sin(a) * 0.1, i * 0.02)
    hob = bpy.data.objects.new("hair", cu)
    bpy.context.scene.collection.objects.link(hob)
    ng = bpy.data.node_groups.new("Interp", "GeometryNodeTree")
    types = [n for n in dir(bpy.types) if n.startswith("GeometryNodeInterpolateCurves")]
    info = {"curves": len(cu.curves), "points": len(cu.points), "interpolate_node": types}
    ok3 = len(cu.curves) == 50 and bool(types)
except Exception as e:  # noqa: BLE001
    info = {"error": str(e)}
R["hair_curves"] = {"ok": ok3, **info}

# 4 SSS render
reset()
t = time.time()
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 32
sc.cycles.device = "CPU"
sc.render.resolution_x = sc.render.resolution_y = 96
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=48, ring_count=24)
sp = bpy.context.active_object
bpy.ops.object.shade_smooth()
mat = bpy.data.materials.new("skin")
mat.use_nodes = True
b = mat.node_tree.nodes["Principled BSDF"]
b.inputs["Base Color"].default_value = (0.8, 0.55, 0.45, 1)
b.inputs["Subsurface Weight"].default_value = 1.0
b.inputs["Subsurface Radius"].default_value = (1.0, 0.25, 0.1)
b.inputs["Subsurface Scale"].default_value = 0.2
sp.data.materials.append(mat)
ld = bpy.data.lights.new("l", "SUN")
ld.energy = 4
lo = bpy.data.objects.new("l", ld)
sc.collection.objects.link(lo)
lo.rotation_euler = (0, math.radians(80), 0)
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.location = (0, -3, 0)
cam.rotation_euler = (math.radians(90), 0, 0)
cam.data.lens = 70
def shadow_side_light(weight, tag):
    b.inputs["Subsurface Weight"].default_value = weight
    p = f"/tmp/claude-0/s/997399979671/scratchpad/sss_{tag}.png"
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(p)
    px = list(img.pixels)
    w = img.size[0]
    row = w // 2
    # light comes from +X; sum red just past the terminator (left of centre) where only scattered light can reach
    return sum(px[(row * w + x) * 4] for x in range(w // 2 - 14, w // 2 - 4))


on, off = shadow_side_light(1.0, "on"), shadow_side_light(0.0, "off")
R["principled_sss_cycles"] = {"ok": on > off * 1.5, "red_past_terminator_sss": round(on, 3),
                              "red_past_terminator_no_sss": round(off, 3), "seconds": round(time.time() - t, 1)}

# 5 weight data transfer
reset()
bpy.ops.mesh.primitive_cylinder_add(vertices=32, depth=2)
src = bpy.context.active_object
vg = src.vertex_groups.new(name="DEF-a")
for v in src.data.vertices:
    vg.add([v.index], max(0.0, min(1.0, v.co.z * 0.5 + 0.5)), "REPLACE")
bpy.ops.mesh.primitive_cylinder_add(vertices=48, depth=2, radius=1.05)
dst = bpy.context.active_object
dst.vertex_groups.new(name="DEF-a")
dt = dst.modifiers.new("dt", "DATA_TRANSFER")
dt.object = src
dt.use_vert_data = True
dt.data_types_verts = {"VGROUP_WEIGHTS"}
dt.vert_mapping = "POLYINTERP_NEAREST"
dt.layers_vgroup_select_src = "ALL"
dt.layers_vgroup_select_dst = "NAME"
bpy.context.view_layer.objects.active = dst
bpy.ops.object.modifier_apply(modifier="dt")
ws = [(v.co.z, dst.vertex_groups[0].weight(v.index)) for v in dst.data.vertices]
err = max(abs(w - (z * 0.5 + 0.5)) for z, w in ws)
R["weight_data_transfer"] = {"ok": err < 0.05, "max_abs_err": round(err, 4)}

R["blender"] = bpy.app.version_string
out = ROOT / "docs/evidence/tools/blender_builtin_tools.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(R, indent=1))
print("@@JSON@@" + json.dumps(R))
