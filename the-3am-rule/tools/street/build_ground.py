#!/usr/bin/env python3
"""Street ground from layout.json -> content/game/street/ground.glb (bpy 5.1.2 module).

    python3 -I tools/street/build_ground.py

Real geometry for everything the player walks on, with real-world UVs (1 UV unit = TILE metres):
  road      crowned (8 cm at the axis), low-frequency settlement (+-12 mm) so water collects at real lows,
            utility-trench patches, sealed cracks, faded/worn centre dashes, manholes
  gutter    curb inlets (cast-iron grates) at the layout's drain points, puddles at the gutter lows
  curb      15 cm concrete curb, real curb cuts (ramped) at every driveway
  strip     grass planting strip between curb and sidewalk
  sidewalk  1.5 m slabs with 6 mm joints, each slab with its own settle/tilt (+-6 mm / 0.4 deg); some cracked
  lots      lawn rising from the sidewalk to each house's base, driveways, front walks, planting beds,
            gravel for the gravel garden, bare/patchy turf for the neglected one
Materials are 3D AI Studio PBR sets (content/textures/*) through the vendored EL4CTEO
blender-pbr-materials builder; wet/dry is an engine-side roughness/darkening, not baked here.
"""
import json
import math
import random
import sys
from pathlib import Path

import bpy  # noqa: I001
import bmesh
from mathutils import Vector, noise

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/blender-pbr-materials/scripts"))
import build_pbr_material as pbr  # noqa: E402

L = json.loads((ROOT / "content/game/street/layout.json").read_text())
S = L["section"]
ROAD, CURB, STRIP, WALK = S["road"], S["curb"], S["strip"], S["walk"]
X0, X1 = -40.0, L["length"] + 40.0
rnd = random.Random(7)
OBJS = []


# ------------------------------------------------------------------ helpers
def road_z(x, y):
    c = 0.08 * max(0.0, 1 - (y / ROAD) ** 2)                                    # crown
    s = 0.012 * noise.noise(Vector((x * 0.09, y * 0.25, 1.7)))                   # settlement
    return c + s


def mesh_obj(name, bm, mat):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if mat:
        me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    OBJS.append(ob)
    return ob


def world_uv(bm, tile, axis="z"):
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        for lp in f.loops:
            co = lp.vert.co
            if abs(n.z) > 0.6:
                lp[uv].uv = (co.x / tile, co.y / tile)
            elif abs(n.x) > abs(n.y):
                lp[uv].uv = (co.y / tile, co.z / tile)
            else:
                lp[uv].uv = (co.x / tile, co.z / tile)


def grid(x0, x1, y0, y1, dx, dy, zf):
    bm = bmesh.new()
    nx, ny = max(1, int(math.ceil((x1 - x0) / dx))), max(1, int(math.ceil((y1 - y0) / dy)))
    vs = [[bm.verts.new((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny, 0)) for j in range(ny + 1)] for i in range(nx + 1)]
    for row in vs:
        for v in row:
            v.co.z = zf(v.co.x, v.co.y)
    for i in range(nx):
        for j in range(ny):
            bm.faces.new((vs[i][j], vs[i + 1][j], vs[i + 1][j + 1], vs[i][j + 1]))
    bm.normal_update()
    return bm


def box(bm, x0, x1, y0, y1, z0, z1, tilt=(0, 0)):
    """Axis box; tilt (dz/dx, dz/dy) applied to the top face only (settled slab)."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    vs = []
    for z, top in ((z0, False), (z1, True)):
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            dz = (tilt[0] * (x - cx) + tilt[1] * (y - cy)) if top else 0.0
            vs.append(bm.verts.new((x, y, z + dz)))
    for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        bm.faces.new([vs[i] for i in f])


def blob(bm, cx, cy, r, z, seed, n=20):
    vs = []
    for i in range(n):
        a = 2 * math.pi * i / n
        k = 1 + 0.35 * noise.noise(Vector((math.cos(a) * 1.3, math.sin(a) * 1.3, seed)))
        vs.append(bm.verts.new((cx + r * k * math.cos(a) * 1.6, cy + r * k * math.sin(a), z)))
    c = bm.verts.new((cx, cy, z))
    for i in range(n):
        bm.faces.new((c, vs[i], vs[(i + 1) % n]))


def mat(name, tex, tint=None, rough=None):
    r = pbr.run(name=name, textures=str(ROOT / "content/textures" / tex))
    m = bpy.data.materials[r["material"]]
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    if tint:
        link = next((lk for lk in m.node_tree.links if lk.to_socket == b.inputs["Base Color"]), None)
        if link:
            mx = m.node_tree.nodes.new("ShaderNodeMix")
            mx.data_type, mx.blend_type = "RGBA", "MULTIPLY"
            mx.inputs["Factor"].default_value = 1.0
            mx.inputs["B"].default_value = (*tint, 1)
            m.node_tree.links.new(link.from_socket, mx.inputs["A"])
            m.node_tree.links.new(mx.outputs["Result"], b.inputs["Base Color"])
    return m


def flat(name, color, rough, metal=0.0):
    m = bpy.data.materials.new(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


def paint_texture(path, seed):
    """Worn road paint: yellow where the paint survives, asphalt-grey where tyres wore it off."""
    from PIL import Image
    import numpy as np
    r = np.random.default_rng(seed)
    h, w = 64, 512
    base = r.random((h // 8, w // 8))
    up = np.kron(base, np.ones((8, 8)))
    fine = r.random((h, w))
    wear = (0.6 * up + 0.4 * fine) > 0.42
    img = np.zeros((h, w, 3), np.uint8)
    img[...] = (52, 50, 47)
    img[wear] = (168, 132, 40)
    Image.fromarray(img).save(path)


# ------------------------------------------------------------------ materials
M = {
    "asphalt": mat("M_Asphalt_Wet", "wet_asphalt"),
    "patch": mat("M_Asphalt_Patch", "wet_asphalt", tint=(0.62, 0.62, 0.64)),
    "concrete": mat("M_Concrete", "concrete_sidewalk"),
    "curb": mat("M_Curb", "concrete_sidewalk", tint=(0.82, 0.81, 0.78)),
    "drive": mat("M_Driveway", "concrete_sidewalk", tint=(0.74, 0.72, 0.70)),
    "lawn": mat("M_Lawn", "lawn"),
    "lawn_dry": mat("M_Lawn_Neglected", "lawn", tint=(0.78, 0.70, 0.52)),
    "soil": mat("M_Soil", "soil"),
    "gravel": mat("M_Gravel", "concrete_sidewalk", tint=(0.62, 0.60, 0.57)),
    "tar": flat("M_CrackSeal", (0.012, 0.012, 0.012), 0.22),
    "iron": flat("M_CastIron", (0.035, 0.033, 0.03), 0.55, 1.0),
    "water": flat("M_Puddle", (0.015, 0.016, 0.018), 0.03),
}
pt = ROOT / "content/textures/road_paint_worn.png"
paint_texture(pt, 11)
mp = bpy.data.materials.new("M_RoadPaint")
img = mp.node_tree.nodes.new("ShaderNodeTexImage")
img.image = bpy.data.images.load(str(pt))
bp = mp.node_tree.nodes["Principled BSDF"]
mp.node_tree.links.new(img.outputs["Color"], bp.inputs["Base Color"])
bp.inputs["Roughness"].default_value = 0.55
M["paint"] = mp

# ------------------------------------------------------------------ road
bm = grid(X0, X1, -ROAD, ROAD, 1.0, 0.5, road_z)
world_uv(bm, 4.0)
mesh_obj("Road", bm, M["asphalt"])

# trench patches (rectangular, slightly raised) and sealed cracks (thin meandering strips)
bm = bmesh.new()
for x, y, w, d in ((33.0, -1.8, 9.0, 1.1), (88.0, 1.2, 2.6, 2.4), (131.0, -0.6, 14.0, 0.9), (160.0, 2.2, 3.1, 1.6)):
    sub = grid(x, x + w, y, y + d, 0.5, 0.5, lambda a, b: road_z(a, b) + 0.004)
    sub.to_mesh(tmp := bpy.data.meshes.new("t"))
    sub.free()
    bm.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
world_uv(bm, 4.0)
mesh_obj("RoadPatches", bm, M["patch"])

bm = bmesh.new()
for k in range(26):
    x, y = rnd.uniform(-10, L["length"] + 10), rnd.uniform(-ROAD + 0.3, ROAD - 0.3)
    ang = rnd.uniform(0, math.pi)
    prev = None
    for i in range(rnd.randint(6, 16)):
        ang += rnd.uniform(-0.5, 0.5)
        x2, y2 = x + 0.35 * math.cos(ang), max(-ROAD + 0.1, min(ROAD - 0.1, y + 0.35 * math.sin(ang)))
        nx, ny = -(y2 - y), (x2 - x)
        ln = math.hypot(nx, ny) or 1
        w = rnd.uniform(0.012, 0.03)
        nx, ny = nx / ln * w, ny / ln * w
        a = [bm.verts.new((px + sx * nx, py + sx * ny, road_z(px, py) + 0.002)) for (px, py) in ((x, y), (x2, y2)) for sx in (-1, 1)]
        bm.faces.new((a[0], a[1], a[3], a[2]))
        x, y = x2, y2
world_uv(bm, 1.0)
mesh_obj("RoadCrackSeal", bm, M["tar"])

# centre line: dashed, worn (3 m dash / 9 m gap), slight wander
bm = bmesh.new()
uvl = bm.loops.layers.uv.verify()
x = -30.0
while x < L["length"] + 30:
    y = 0.02 * math.sin(x * 0.05)
    vs = [bm.verts.new((xx, y + yy, road_z(xx, y) + 0.003)) for xx, yy in ((x, -0.05), (x + 3, -0.05), (x + 3, 0.05), (x, 0.05))]
    f = bm.faces.new(vs)
    u0 = rnd.random() * 0.8
    for lp, (u, v) in zip(f.loops, ((u0, 0), (u0 + 0.19, 0), (u0 + 0.19, 1), (u0, 1))):
        lp[uvl].uv = (u, v)
    x += 12.0
mesh_obj("RoadPaint", bm, M["paint"])

# manholes
bm = bmesh.new()
for x, y in ((25.0, 1.1), (96.0, -1.4), (150.0, 0.7)):
    r = 0.33
    c = bm.verts.new((x, y, road_z(x, y) + 0.006))
    ring = [bm.verts.new((x + r * math.cos(a), y + r * math.sin(a), road_z(x, y) + 0.006))
            for a in (2 * math.pi * i / 24 for i in range(24))]
    for i in range(24):
        bm.faces.new((c, ring[i], ring[(i + 1) % 24]))
world_uv(bm, 0.66)
mesh_obj("Manholes", bm, M["iron"])

# ------------------------------------------------------------------ curbs, strip, sidewalk
cuts = {"N": [], "S": []}
for lot in L["lots"]:
    cuts[lot["side"]].append((lot["driveway_x"] - lot["driveway_w"] / 2 - 0.6, lot["driveway_x"] + lot["driveway_w"] / 2 + 0.6))
drains = [(d[0], 1 if d[1] > 0 else -1) for d in L["drains"]]


def segments(side):
    xs, segs, x = sorted(cuts[side]), [], X0
    for a, b in xs:
        segs.append((x, a, False))
        segs.append((a, b, True))
        x = b
    segs.append((x, X1, False))
    return segs


bm_curb, bm_strip, bm_walk, bm_drive = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
for side, sg in (("N", 1), ("S", -1)):
    for a, b, cut in segments(side):
        y0, y1 = sorted((sg * ROAD, sg * CURB))
        top = 0.05 if cut else 0.15
        x = a
        while x < b - 1e-6:                                     # curb in 1.8 m units with joints
            x2 = min(b, x + 1.8)
            if not cut and any(abs(x - dx) < 1.0 and dsg == sg for dx, dsg in drains):
                box(bm_curb, x, x2 - 0.004, y0, y1, -0.1, top - 0.05)    # curb inlet: opening under the lid
            else:
                box(bm_curb, x, x2 - 0.004, y0, y1, -0.1, top + rnd.uniform(-0.004, 0.004))
            x = x2
        ys0, ys1 = sorted((sg * CURB, sg * STRIP))
        if cut:                                                 # driveway apron through the strip
            box(bm_drive, a, b, ys0, ys1, -0.05, 0.06)
        else:
            sub = grid(a, b, ys0, ys1, 1.0, 0.6, lambda u, v: 0.14 + 0.02 * noise.noise(Vector((u * 0.4, v * 0.4, 3.0))))
            sub.to_mesh(tmp := bpy.data.meshes.new("t"))
            sub.free()
            bm_strip.from_mesh(tmp)
            bpy.data.meshes.remove(tmp)
    wy0, wy1 = sorted((sg * STRIP, sg * WALK))
    x = X0
    while x < X1:                                               # slabs: settle, tilt, occasional big heave
        heave = 0.018 if rnd.random() < 0.04 else 0.0
        box(bm_walk, x + 0.003, x + 1.5 - 0.003, wy0 + 0.003, wy1 - 0.003, -0.05,
            0.16 + rnd.uniform(-0.006, 0.006) + heave, (rnd.uniform(-0.007, 0.007), rnd.uniform(-0.007, 0.007)))
        x += 1.5
for b_, nm, m_ in ((bm_curb, "Curbs", "curb"), (bm_strip, "PlantingStrip", "lawn"), (bm_walk, "Sidewalk", "concrete"),
                   (bm_drive, "DriveAprons", "drive")):
    b_.normal_update()
    world_uv(b_, 2.0 if m_ != "lawn" else 3.0)
    mesh_obj(nm, b_, M[m_])

# gutter grates at the drains
bm = bmesh.new()
for x, sg in drains:
    y0, y1 = sorted((sg * (ROAD - 0.45), sg * (ROAD - 0.02)))
    box(bm, x - 0.5, x + 0.5, y0, y1, -0.02, road_z(x, sg * ROAD) - 0.012)
    for i in range(9):                                          # grate bars (raised)
        xx = x - 0.45 + i * 0.1125
        box(bm, xx, xx + 0.03, y0 + 0.02, y1 - 0.02, road_z(x, sg * ROAD) - 0.012, road_z(x, sg * ROAD) - 0.004)
world_uv(bm, 0.5)
mesh_obj("StormGrates", bm, M["iron"])

# ------------------------------------------------------------------ lots
bm_lawn, bm_dry, bm_drv, bm_path, bm_bed, bm_grv = (bmesh.new() for _ in range(6))
for lot in L["lots"]:
    sg = 1 if lot["side"] == "N" else -1
    hx, hy, hz = lot["house_pos"]
    w, d, _ = lot["house_dims"]
    back = sg * 55.0
    target = bm_dry if lot["garden"] == "neglected" else bm_lawn
    y0, y1 = sorted((sg * WALK, back))
    fy = abs(lot["front_y"])

    def lawn_z(u, v, hz=hz, fy=fy):
        t = min(1.0, max(0.0, (abs(v) - WALK) / max(1.0, fy - WALK)))
        return 0.15 + (hz - 0.06 - 0.15) * (t * t * (3 - 2 * t)) + 0.035 * noise.noise(Vector((u * 0.3, v * 0.3, hz * 9)))
    sub = grid(lot["x0"], lot["x1"], y0, y1, 1.0, 1.0, lawn_z)
    sub.to_mesh(tmp := bpy.data.meshes.new("t"))
    sub.free()
    target.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
    # driveway from the sidewalk to beside the house (garage side)
    dx, dw = lot["driveway_x"], lot["driveway_w"]
    dy0, dy1 = sorted((sg * WALK, sg * ((fy - 0.05) if lot.get("drive_to_garage") else (fy + d * 0.6))))
    sub = grid(dx - dw / 2, dx + dw / 2, dy0, dy1, dw / 2, 1.0, lambda u, v: lawn_z(u, v) + 0.03)
    sub.to_mesh(tmp := bpy.data.meshes.new("t"))
    sub.free()
    bm_drv.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
    box(bm_walk2 := bm_path, dx - dw / 2, dx + dw / 2, *sorted((sg * STRIP, sg * WALK)), -0.05, 0.165)   # driveway crosses the walk
    # front walk: sidewalk -> front door (door x measured on the elevations, tools/street/facades.py)
    px = lot["door_x"]
    rnd.uniform(-0.6, 0.6)
    py0, py1 = sorted((sg * WALK, sg * (fy - 0.1)))
    sub = grid(px - 0.6, px + 0.6, py0, py1, 1.2, 0.75, lambda u, v: lawn_z(u, v) + 0.025)
    sub.to_mesh(tmp := bpy.data.meshes.new("t"))
    sub.free()
    bm_path.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)
    # planting bed along the facade (not for the gravel / neglected gardens)
    by0, by1 = sorted((sg * (fy - 1.4), sg * (fy + 0.05)))
    bed_target = bm_grv if lot["garden"] == "gravel" else (None if lot["garden"] == "neglected" else bm_bed)
    if bed_target is not None:
        spans = [(hx - w / 2 + 0.2, px - 0.8), (px + 0.8, hx + w / 2 - 0.2)]
        if lot.get("drive_to_garage"):                     # no bed across the garage apron
            g0, g1 = dx - dw / 2 - 0.25, dx + dw / 2 + 0.25
            spans = [q for a_, b_ in spans for q in ((a_, min(b_, g0)), (max(a_, g1), b_))]
        for a, b in spans:
            if b - a > 0.6:
                sub = grid(a, b, by0, by1, 0.5, 0.5, lambda u, v: lawn_z(u, v) + 0.02)
                sub.to_mesh(tmp := bpy.data.meshes.new("t"))
                sub.free()
                bed_target.from_mesh(tmp)
                bpy.data.meshes.remove(tmp)
for b_, nm, m_, t in ((bm_lawn, "Lawns", "lawn", 3.0), (bm_dry, "LawnNeglected", "lawn_dry", 3.0),
                      (bm_drv, "Driveways", "drive", 2.0), (bm_path, "FrontWalks", "concrete", 1.5),
                      (bm_bed, "PlantingBeds", "soil", 1.5), (bm_grv, "GravelBeds", "gravel", 0.8)):
    b_.normal_update()
    world_uv(b_, t)
    mesh_obj(nm, b_, M[m_])

# ------------------------------------------------------------------ puddles: gutter lows, drains, driveway dips
bm = bmesh.new()
k = 0
for x, sg in drains:
    blob(bm, x + rnd.uniform(-0.6, 0.6), sg * (ROAD - 0.35), rnd.uniform(0.45, 0.8), road_z(x, sg * (ROAD - 0.35)) + 0.004, k)
    k += 1
xs = [x * 0.5 for x in range(int(X0 * 2), int(X1 * 2))]
for sg in (1, -1):                                             # extra puddles at the lowest gutter points
    lows = sorted(xs, key=lambda x: road_z(x, sg * (ROAD - 0.3)))[:40]
    picked = []
    for x in lows:
        if all(abs(x - p) > 12 for p in picked) and 0 < x < L["length"]:
            picked.append(x)
    for x in picked[:4]:
        blob(bm, x, sg * (ROAD - 0.4), rnd.uniform(0.35, 0.7), road_z(x, sg * (ROAD - 0.4)) + 0.004, k)
        k += 1
for x, y in ((57.0, 0.9), (118.0, -1.6)):                       # two in the travelled lane (settled spots)
    blob(bm, x, y, rnd.uniform(0.5, 0.9), road_z(x, y) + 0.005, k)
    k += 1
world_uv(bm, 1.0)
mesh_obj("Puddles", bm, M["water"])

# ------------------------------------------------------------------ export
bpy.ops.object.select_all(action="DESELECT")
for o in OBJS:
    o.select_set(True)
dst = ROOT / "content/game/street/ground.glb"
bpy.ops.export_scene.gltf(filepath=str(dst), use_selection=True, export_format="GLB", export_image_format="JPEG",
                          export_jpeg_quality=88, export_tangents=True, export_apply=True)
stats = {o.name: len(o.data.polygons) for o in OBJS}
(ROOT / "content/game/street/ground_report.json").write_text(json.dumps({"objects": stats, "puddles": k}, indent=1))
print("@@JSON@@" + json.dumps({"ok": True, "objects": len(OBJS), "faces": sum(stats.values()), "puddles": k,
                               "bytes": dst.stat().st_size}))
