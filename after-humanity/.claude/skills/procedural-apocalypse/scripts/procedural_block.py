#!/usr/bin/env python3
"""Procedural post-collapse city block in Blender (bpy 5.1, headless) -> game-ready glTF for Panda3D.

    python3 -I procedural_block.py --out DIR [--seed 7] [--tex DIR_WITH_POLYHAVEN_JPGS --wall ASSET]
                                   [--buildings 3] [--lods 0.5,0.2] [--blend]

Builds a row of 3-6 storey buildings (recessed window bays, shopfront ground floor, parapet, a share of
broken / boarded windows), a sidewalk with kerb and rubble, world-scale UVs (1 UV unit = 2 m), Principled
PBR materials (Poly Haven maps when --tex is given, flat colours otherwise), then exports:
    DIR/block.glb          LOD0 with tangents
    DIR/block_l1.glb ...   Decimate (collapse) copies per --lods ratio
    DIR/block_col.glb      box collision proxies (one per building + sidewalk), objects named col_*
    DIR/block_report.json  triangles per LOD, materials, objects, seconds
The same conventions as tools/blender/city/build_city.py: metres, Z up, ground at z=0, sidewalk WALK_H=0.15.
"""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy  # noqa: I001  (bpy must be imported before bmesh)
import bmesh

WALK_H = 0.15
FLOOR_H = 3.2
UV_SCALE = 0.5          # UV units per metre (a 2 m texture tile)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 1.0


def material(name, color, tex=None, asset=None, rough=0.85, metal=0.0, tile=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    if tex and asset:
        d = Path(tex)

        def img(short, noncolor):
            p = next(iter(sorted(d.glob(f"{asset}_{short}_*.jpg"))), None)
            if p is None:
                return None
            n = nt.nodes.new("ShaderNodeTexImage")
            n.image = bpy.data.images.load(str(p))
            if noncolor:
                n.image.colorspace_settings.name = "Non-Color"
            return n
        diff, nor, rgh = img("diff", False), img("nor", True), img("rough", True)
        if diff:
            nt.links.new(diff.outputs["Color"], bsdf.inputs["Base Color"])
        if rgh:
            nt.links.new(rgh.outputs["Color"], bsdf.inputs["Roughness"])
        if nor:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(nor.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def world_uv(bm, scale=UV_SCALE):
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for lp in f.loops:
            c = lp.vert.co
            if ax == 2:
                u, v = c.x, c.y
            elif ax == 0:
                u, v = c.y * (1 if n.x > 0 else -1), c.z
            else:
                u, v = c.x * (-1 if n.y > 0 else 1), c.z
            lp[uv].uv = (u * scale, v * scale)


def building(name, x0, width, depth, floors, rng, mats, damage=0.25):
    """Box building with per-bay recessed windows on the street (-Y) and side faces."""
    bm = bmesh.new()
    h = floors * FLOOR_H
    bays = max(2, int(width / 3.0))
    bw = width / bays
    # street facade (y = 0) as a grid of quads; other walls and roof as single quads
    grid = {}
    for i in range(bays + 1):
        for j in range(floors + 1):
            grid[i, j] = bm.verts.new((x0 + i * bw, 0.0, j * FLOOR_H))
    bays_faces = []
    for i in range(bays):
        for j in range(floors):
            f = bm.faces.new((grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]))
            f.material_index = 0
            bays_faces.append((f, j))
    b = [bm.verts.new((x0 + width, depth, 0)), bm.verts.new((x0, depth, 0)),
         bm.verts.new((x0 + width, depth, h)), bm.verts.new((x0, depth, h))]
    # right, back, left walls, roof
    bm.faces.new((grid[bays, 0], b[0], b[2], grid[bays, floors]))
    bm.faces.new((b[0], b[1], b[3], b[2]))
    bm.faces.new((b[1], grid[0, 0], grid[0, floors], b[3]))
    top = [grid[i, floors] for i in range(bays + 1)] + [b[2], b[3]]
    roof = bm.faces.new(top)
    roof.material_index = 2
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    # window recess: inset each bay, push the inner face into the wall, classify by damage
    stats = {"windows": 0, "broken": 0, "boarded": 0}
    for f, j in bays_faces:
        r = bmesh.ops.inset_individual(bm, faces=[f], thickness=0.55 if j else 0.25, depth=0.0)
        inner = f
        if j == 0:          # shopfront: wide opening down to the sidewalk line
            for v in inner.verts:
                if v.co.z < 0.5:
                    v.co.z = WALK_H + 0.05
        n = inner.normal.copy()
        for v in inner.verts:
            v.co -= n * 0.18
        stats["windows"] += 1
        roll = rng.random()
        if roll < damage * 0.6:
            inner.material_index = 3            # broken: dark interior
            stats["broken"] += 1
        elif roll < damage:
            inner.material_index = 4            # boarded
            stats["boarded"] += 1
        else:
            inner.material_index = 1            # glass
        for g in r.get("faces", []):
            g.material_index = 5                # reveal / trim
    # parapet: inset the roof and drop the inner face 0.8 m (a walkable roof well behind a low wall)
    bmesh.ops.inset_individual(bm, faces=[roof], thickness=0.3, depth=0.0)
    for v in roof.verts:
        v.co.z -= 0.8
    world_uv(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    for m in mats:
        me.materials.append(m)
    bpy.context.collection.objects.link(ob)
    return ob, stats, h


def slab(name, x0, x1, y0, y1, z0, z1, mat):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x = x0 if v.co.x < 0 else x1
        v.co.y = y0 if v.co.y < 0 else y1
        v.co.z = z0 if v.co.z < 0 else z1
    world_uv(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def tris(objs):
    dg = bpy.context.evaluated_depsgraph_get()
    n = 0
    for o in objs:
        me = o.evaluated_get(dg).to_mesh()
        me.calc_loop_triangles()
        n += len(me.loop_triangles)
        o.evaluated_get(dg).to_mesh_clear()
    return n


def export(objs, path, materials="EXPORT"):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                              export_tangents=materials != "NONE", export_yup=True,
                              export_materials=materials)


def build(out, seed=7, tex=None, wall="red_brick_03", n=3, lods=(0.5, 0.2), save_blend=False):
    t0 = time.time()
    reset()
    rng = random.Random(seed)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    mats = [material("wall", (0.45, 0.3, 0.25), tex, wall, 0.9),
            material("glass", (0.05, 0.06, 0.07), rough=0.15, metal=0.0),
            material("roof", (0.2, 0.2, 0.2), rough=0.95),
            material("broken", (0.01, 0.01, 0.012), rough=1.0),
            material("boards", (0.32, 0.25, 0.17), rough=0.9),
            material("trim", (0.55, 0.53, 0.5), rough=0.8)]
    walk = material("sidewalk", (0.4, 0.4, 0.38), tex, "asphalt_02" if tex else None, 0.95)
    objs, cols, info = [], [], []
    x = 0.0
    for i in range(n):
        w, d, f = rng.uniform(9, 16), rng.uniform(10, 14), rng.randint(3, 6)
        ob, st, h = building(f"bld_{i}", x, w, d, f, rng, mats, damage=rng.uniform(0.15, 0.45))
        objs.append(ob)
        cols.append(slab(f"col_bld_{i}", x, x + w, 0.0, d, 0.0, h, mats[2]))
        info.append(dict(name=ob.name, width=round(w, 2), floors=f, **st))
        x += w + rng.uniform(0.0, 1.5)
    objs.append(slab("sidewalk", -1.0, x + 1.0, -4.0, 0.0, 0.0, WALK_H, walk))
    cols.append(slab("col_sidewalk", -1.0, x + 1.0, -4.0, 0.0, 0.0, WALK_H, walk))
    for k in range(int(6 + x / 3)):                      # rubble at the building line
        s = rng.uniform(0.12, 0.45)
        rx, ry = rng.uniform(0, x), rng.uniform(-1.8, -0.2)
        objs.append(slab(f"rubble_{k}", rx - s, rx + s, ry - s * 0.7, ry + s * 0.7, WALK_H, WALK_H + s * 0.8,
                         mats[5]))
    for c in cols:
        c.hide_render = True
    rep = {"seed": seed, "buildings": info, "objects": len(objs), "materials": [m.name for m in mats] + ["sidewalk"],
           "textured": bool(tex), "lod": {}}
    export(objs, out / "block.glb")
    rep["lod"]["l0"] = tris(objs)
    for li, ratio in enumerate(lods, start=1):
        dup = []
        for o in objs:
            c = o.copy()
            c.data = o.data.copy()
            bpy.context.collection.objects.link(c)
            if len(c.data.polygons) > 12:
                m = c.modifiers.new("dec", "DECIMATE")
                m.ratio = ratio
                m.use_collapse_triangulate = True
            dup.append(c)
        export(dup, out / f"block_l{li}.glb")
        rep["lod"][f"l{li}"] = tris(dup)
        for c in dup:
            bpy.data.objects.remove(c, do_unlink=True)
    export(cols, out / "block_col.glb", materials="NONE")
    rep["collision_boxes"] = len(cols)
    if save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(out / "block.blend"))
    rep["seconds"] = round(time.time() - t0, 2)
    (out / "block_report.json").write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--tex")
    ap.add_argument("--wall", default="red_brick_03")
    ap.add_argument("--buildings", type=int, default=3)
    ap.add_argument("--lods", default="0.5,0.2")
    ap.add_argument("--blend", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    r = build(a.out, a.seed, a.tex, a.wall, a.buildings, tuple(float(v) for v in a.lods.split(",")), a.blend)
    print("@@JSON@@" + json.dumps(r))
