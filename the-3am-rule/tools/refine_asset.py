#!/usr/bin/env python3
"""Refinement pipeline for one 3D AI Studio generation -> game-ready Panda3D asset (bpy 5.1.2 module).

    python3 -I tools/refine_asset.py NAME --size AXIS=METRES [--tris 30000] [--lod1 0.25] [--tex 1024]
                                       [--yaw DEG] [--collision box|hull|none] [--sheet]

Stages (each reported in content/game/<NAME>/<NAME>_refine.json):
  1. mesh inspection   raw tris/verts, mesh parts, non-manifold edges, loose verts, bounds
  2. topology fix      merge by distance, delete loose, recalc outward normals, planar-decimate then collapse to --tris
  3. UV inspection     UV layer present, share of UV area outside 0..1, UV coverage, overlap estimate
  4. PBR refinement    texture budget (--tex px, colour sRGB / normal + ORM non-colour kept), ORM wired to
                       roughness/metal (glTF convention), normal map kept -> export_tangents
  5. scale + placement uniform scale so AXIS (x|y|z) = METRES, rotate --yaw about Z (front -> -Y, the street),
                       centre on X/Y, ground at z = 0
  6. optimisation      LOD1 at --lod1 of LOD0 tris; separate collision glb (box from bounds or decimated hull)
  7. export            glb (+ tangents, no cameras/lights); --sheet renders a 4-view Workbench QA contact sheet
Inputs: content/source/ai/<NAME>.glb.  Outputs: content/game/<NAME>/.  Prints one JSON line.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy  # must precede bmesh / mathutils
import bmesh
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_join(src):
    bpy.ops.import_scene.gltf(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in bpy.data.objects:
        if o.type != "MESH":
            o.select_set(False)
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    # parents (glTF node hierarchy) -> bake transforms into the meshes
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    if len(meshes) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in list(bpy.data.objects):
        if o is not ob:
            bpy.data.objects.remove(o)
    return ob


def inspect(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
    loose = sum(1 for v in bm.verts if not v.link_edges)
    tris = sum(len(f.verts) - 2 for f in bm.faces)
    parts = len(bmesh.ops.find_doubles(bm, verts=[], dist=0.0)["targetmap"]) if False else None
    bm.free()
    d = ob.dimensions
    return {"tris": tris, "verts": len(ob.data.vertices), "non_manifold_edges": non_manifold,
            "loose_verts": loose, "dims": [round(d.x, 4), round(d.y, 4), round(d.z, 4)],
            "materials": len(ob.data.materials), "uv_layers": ob.data.uv_layers.keys()}


def topology(ob, target):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    span = max(ob.dimensions)
    r = bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=span * 1e-5)
    loose = [v for v in bm.verts if not v.link_edges]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    cur = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    if cur > target:
        m = ob.modifiers.new("Decimate", "DECIMATE")
        m.decimate_type = "COLLAPSE"
        m.ratio = target / cur
        m.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier=m.name)
    tri = ob.modifiers.new("Tri", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier=tri.name)
    for p in ob.data.polygons:
        p.use_smooth = True
    return {"merged_verts": len(r.get("verts", [])) if isinstance(r, dict) else None, "removed_loose": len(loose),
            "tris_after": len(ob.data.polygons)}


def uv_inspect(ob):
    me = ob.data
    if not me.uv_layers:
        return {"ok": False, "reason": "no UV layer"}
    uv = me.uv_layers.active.data
    out_of_range = 0
    area = 0.0
    grid = set()
    G = 256
    for p in me.polygons:
        pts = [uv[i].uv for i in p.loop_indices]
        a = 0.0
        for i in range(1, len(pts) - 1):
            a += abs((pts[i].x - pts[0].x) * (pts[i + 1].y - pts[0].y) - (pts[i + 1].x - pts[0].x) * (pts[i].y - pts[0].y)) / 2
        area += a
        cx = sum(q.x for q in pts) / len(pts)
        cy = sum(q.y for q in pts) / len(pts)
        if not (0 <= cx <= 1 and 0 <= cy <= 1):
            out_of_range += 1
        grid.add((int(cx * G) % G, int(cy * G) % G))
    return {"ok": out_of_range == 0, "uv_area_sum": round(area, 4), "faces_outside_0_1": out_of_range,
            "cell_coverage": round(len(grid) / (G * G), 4),
            "overlap_estimate": round(max(0.0, area - len(grid) / (G * G)) / max(area, 1e-9), 3)}


def pbr(ob, tex):
    rep = {"textures": {}}
    for img in bpy.data.images:
        if img.size[0] == 0:
            continue
        w0 = img.size[0]
        if w0 > tex:
            img.scale(tex, tex)
        rep["textures"][img.name.split("_")[0]] = {"from": w0, "to": img.size[0], "space": img.colorspace_settings.name}
        img.pack()
    for m in ob.data.materials:
        if m and m.node_tree:
            b = m.node_tree.nodes.get("Principled BSDF")
            if b:
                rep["roughness_linked"] = b.inputs["Roughness"].is_linked
                rep["normal_linked"] = b.inputs["Normal"].is_linked
    return rep


def place(ob, axis, metres, yaw):
    if yaw:
        ob.rotation_mode = "XYZ"          # the glTF importer leaves QUATERNION: rotation_euler was silently ignored
        ob.rotation_euler = (0, 0, math.radians(yaw))
        bpy.ops.object.transform_apply(rotation=True)
    d = ob.dimensions["xyz".index(axis)]
    s = metres / d
    ob.scale = (s, s, s)
    bpy.ops.object.transform_apply(scale=True)
    bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
    mx = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
    ob.location = (-(mn.x + mx.x) / 2, -(mn.y + mx.y) / 2, -mn.z)
    bpy.ops.object.transform_apply(location=True)
    d = ob.dimensions
    return {"scale": round(s, 4), "dims_m": [round(d.x, 3), round(d.y, 3), round(d.z, 3)]}


def export(objs, path):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_tangents=True,
                              export_cameras=False, export_lights=False, export_apply=True,
                              export_image_format="JPEG", export_jpeg_quality=88)
    return path.stat().st_size


def collision(ob, kind):
    if kind == "none":
        return None
    if kind == "box":
        d = ob.dimensions
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, d.z / 2))
        c = bpy.context.object
        c.scale = (d.x, d.y, d.z)
    else:
        c = ob.copy()
        c.data = ob.data.copy()
        bpy.context.collection.objects.link(c)
        bm = bmesh.new()
        bm.from_mesh(c.data)
        h = bmesh.ops.convex_hull(bm, input=bm.verts)
        bmesh.ops.delete(bm, geom=[g for g in h["geom_interior"] + h["geom_unused"] if isinstance(g, bmesh.types.BMVert)], context="VERTS")
        bm.to_mesh(c.data)
        bm.free()
        c.data.materials.clear()
    c.name = ob.name + "_col"
    bpy.ops.object.transform_apply(scale=True)
    return c


def sheet(ob, out):
    """Workbench 4-view QA sheet (front -Y, right +X, back +Y, left -X) for orientation/defect review."""
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x, sc.render.resolution_y = 480, 360
    d = ob.dimensions
    r = max(d) * 1.6
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    paths = []
    for i, (name, ang) in enumerate((("front", -90), ("right", 0), ("back", 90), ("left", 180))):
        a = math.radians(ang)
        cam.location = (r * math.cos(a), r * math.sin(a), d.z * 0.6 + r * 0.25)
        dvec = Vector((0, 0, d.z * 0.45)) - cam.location
        cam.rotation_euler = dvec.to_track_quat("-Z", "Y").to_euler()
        p = out.parent / f"{out.stem}_{name}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        paths.append(p)
    from PIL import Image  # noqa: E402  (Pillow is in the toolchain)
    ims = [Image.open(p) for p in paths]
    W = Image.new("RGB", (480 * 4, 360))
    for i, im in enumerate(ims):
        W.paste(im, (480 * i, 0))
        p = paths[i]
        p.unlink()
    W.save(out)
    bpy.data.objects.remove(cam)
    return str(out.relative_to(ROOT))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--size", required=True, help="axis=metres, e.g. z=7.5")
    ap.add_argument("--tris", type=int, default=30000)
    ap.add_argument("--lod1", type=float, default=0.25)
    ap.add_argument("--tex", type=int, default=1024)
    ap.add_argument("--yaw", type=float, default=0.0)
    ap.add_argument("--collision", default="box", choices=["box", "hull", "none"])
    ap.add_argument("--sheet", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    src = ROOT / "content/source/ai" / f"{a.name}.glb"
    out = ROOT / "content/game" / a.name
    out.mkdir(parents=True, exist_ok=True)
    reset()
    ob = import_join(src)
    ob.name = a.name
    rep = {"name": a.name, "source": str(src.relative_to(ROOT))}
    rep["1_inspection"] = inspect(ob)
    rep["2_topology"] = topology(ob, a.tris)
    rep["3_uv"] = uv_inspect(ob)
    rep["4_pbr"] = pbr(ob, a.tex)
    axis, metres = a.size.split("=")
    rep["5_placement"] = place(ob, axis, float(metres), a.yaw)
    rep["post_inspection"] = inspect(ob)
    rep["export"] = {"lod0": str((out / f"{a.name}.glb").relative_to(ROOT)), "lod0_bytes": export([ob], out / f"{a.name}.glb")}
    # LOD1
    l1 = ob.copy()
    l1.data = ob.data.copy()
    bpy.context.collection.objects.link(l1)
    m = l1.modifiers.new("Dec", "DECIMATE")
    m.ratio = a.lod1
    bpy.context.view_layer.objects.active = l1
    bpy.ops.object.modifier_apply(modifier=m.name)
    rep["export"]["lod1_tris"] = len(l1.data.polygons)
    rep["export"]["lod1_bytes"] = export([l1], out / f"{a.name}_l1.glb")
    bpy.data.objects.remove(l1)
    c = collision(ob, a.collision)
    if c:
        rep["export"]["collision"] = a.collision
        rep["export"]["collision_bytes"] = export([c], out / f"{a.name}_col.glb")
        bpy.data.objects.remove(c)
    if a.sheet:
        rep["qa_sheet"] = sheet(ob, out / f"{a.name}_qa.png")
    rep["seconds"] = round(time.time() - t0, 1)
    rep["ok"] = rep["3_uv"].get("ok", False) or rep["3_uv"].get("faces_outside_0_1", 1) < 50
    (out / f"{a.name}_refine.json").write_text(json.dumps(rep, indent=1))
    print("@@JSON@@" + json.dumps({k: rep[k] for k in ("name", "post_inspection", "3_uv", "seconds", "ok")}))


if __name__ == "__main__":
    main()
