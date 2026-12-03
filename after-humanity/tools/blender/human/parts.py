"""Separate anatomical parts for the rebuilt characters: eyeballs, teeth, gums, tongue, eyelashes, hair.

All parts are built in GAME space (metres, +Y forward, Z up) and returned as Blender objects with a
`bind` custom property naming the bone(s) they are skinned to (see build_human.stage_assemble).
"""
from __future__ import annotations

import math

import bpy
import bmesh
import numpy as np
from mathutils import Vector


# ------------------------------------------------------------------ materials
def pbr_material(name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, image=None, spec=0.5):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    if image is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = image
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def image_from_array(name, arr, path):
    """arr: (h, w, 3) float 0..1 (top row first)."""
    h, w = arr.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=False)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = arr[::-1]
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    return img


# ------------------------------------------------------------------ eyes
def eye_texture(iris_rgb, sclera_rgb, size=512, seed=3, bloodshot=0.0, pupil=0.115, iris=0.245):
    """Procedural eye albedo for a front-projected eyeball UV (centre = cornea apex)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    u = (xx + 0.5) / size - 0.5
    v = (yy + 0.5) / size - 0.5
    r = np.sqrt(u * u + v * v)
    ang = np.arctan2(v, u)
    img = np.zeros((size, size, 3))
    # sclera with soft shading toward the edges and veins
    scl = np.array(sclera_rgb)
    img[:] = scl[None, None] * (1.0 - 0.18 * np.clip((r - 0.25) / 0.25, 0, 1))[..., None]
    veins = np.zeros((size, size))
    for _ in range(int(26 + 60 * bloodshot)):
        a0 = rng.uniform(0, 2 * np.pi)
        wob = rng.uniform(0.02, 0.08)
        freq = rng.uniform(6, 14)
        width = rng.uniform(0.0015, 0.004)
        target = a0 + wob * np.sin(freq * r + rng.uniform(0, 6))
        d = np.abs(np.angle(np.exp(1j * (ang - target)))) * r
        veins += np.exp(-(d / width) ** 2) * np.clip((r - iris - 0.02) / 0.2, 0, 1) * rng.uniform(0.3, 1.0)
    vein_col = np.array([0.55, 0.12, 0.10])
    k = np.clip(veins * (0.35 + 0.8 * bloodshot), 0, 0.85)[..., None]
    img = img * (1 - k) + vein_col * k
    img = img * (1 - bloodshot * 0.25 * np.clip((r - 0.3) / 0.2, 0, 1))[..., None] + \
        np.array([0.5, 0.1, 0.08]) * bloodshot * 0.25 * np.clip((r - 0.3) / 0.2, 0, 1)[..., None]
    # iris: radial fibres + darker collarette and limbal ring
    fib = np.zeros((size, size))
    for f in (37, 61, 97, 149):
        fib += np.sin(ang * f + rng.uniform(0, 6) + 3 * np.sin(r * 40)) * rng.uniform(0.3, 1)
    fib = 0.5 + 0.12 * fib / 4
    noise = rng.normal(0, 1, (size // 8, size // 8))
    import cv2
    noise = cv2.resize(noise, (size, size), interpolation=cv2.INTER_CUBIC) * 0.06
    base = np.array(iris_rgb)
    iris_col = base[None, None] * (fib + noise)[..., None] * 1.6
    collar = np.exp(-((r - pupil * 1.55) / 0.02) ** 2)[..., None]
    iris_col = iris_col * (1 + 0.45 * collar) + np.array([0.18, 0.13, 0.06]) * collar * 0.4
    limbal = np.clip((r - (iris - 0.035)) / 0.035, 0, 1)[..., None]
    iris_col = iris_col * (1 - 0.75 * limbal)
    m_iris = np.clip((iris - r) / 0.006, 0, 1)[..., None]
    img = img * (1 - m_iris) + iris_col * m_iris
    m_pupil = np.clip((pupil - r) / 0.005, 0, 1)[..., None]
    img = img * (1 - m_pupil) + np.array([0.012, 0.010, 0.010]) * m_pupil
    return np.clip(img, 0, 1)


def eyeball(name, center, radius, image, forward=Vector((0, 1, 0))):
    """UV sphere looking along +Y with a cornea bulge; UV = front planar projection."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=36, v_segments=24, radius=radius)
    # rotate so the pole points forward (+Y)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0),
                     matrix=Vector((0, 0, 1)).rotation_difference(Vector((0, 1, 0))).to_matrix())
    uvl = bm.loops.layers.uv.new("UVMap")
    for v in bm.verts:
        d = v.co.normalized()
        theta = math.acos(max(-1.0, min(1.0, d.y)))
        if theta < math.radians(34):           # cornea bulge
            t = theta / math.radians(34)
            v.co = v.co * (1.0 + 0.085 * (1 - t * t))
    for f in bm.faces:
        for lp in f.loops:
            c = lp.vert.co
            # front planar projection; the back hemisphere maps outside the iris (sclera)
            lp[uvl].uv = (0.5 - c.x / (2.05 * radius), 0.5 + c.z / (2.05 * radius))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.transform(__import__("mathutils").Matrix.Translation(Vector(center)))
    return ob


# ------------------------------------------------------------------ teeth / gums
UPPER_W = [8.6, 6.6, 7.6, 7.0, 6.6, 10.0, 9.0, 8.0]      # mm, central incisor -> 3rd molar
LOWER_W = [5.4, 5.9, 6.8, 7.0, 7.1, 11.0, 10.5, 10.0]
UPPER_H = [10.5, 9.0, 10.0, 8.0, 7.5, 7.0, 6.5, 6.0]
LOWER_H = [9.0, 9.0, 10.0, 8.0, 7.5, 7.0, 6.5, 6.0]


def arch_point(t, front_y, back_y, half_w):
    """t in [-1, 1] along a U-shaped dental arch (x from -half_w to half_w)."""
    x = t * half_w
    y = front_y - (front_y - back_y) * (abs(t) ** 1.7)
    return Vector((x, y, 0.0))


def arch_tangent(t, front_y, back_y, half_w, eps=1e-3):
    a = arch_point(t - eps, front_y, back_y, half_w)
    b = arch_point(t + eps, front_y, back_y, half_w)
    return (b - a).normalized()


def _arch_param_for_length(target_len, front_y, back_y, half_w, n=400):
    ts = np.linspace(0, 1, n)
    pts = [arch_point(t, front_y, back_y, half_w) for t in ts]
    acc = np.concatenate([[0], np.cumsum([(pts[i + 1] - pts[i]).length for i in range(n - 1)])])
    return ts, acc


def teeth_row(name, upper, front_y, back_y, half_w, edge_z, scale=1.0):
    """Individual crowns (box -> subdivided, tapered) along the arch. edge_z = incisal edge height."""
    widths = UPPER_W if upper else LOWER_W
    heights = UPPER_H if upper else LOWER_H
    ts, acc = _arch_param_for_length(1, front_y, back_y, half_w)
    bm = bmesh.new()
    total = sum(widths) * 1e-3 * scale
    usable = acc[-1]
    k = min(1.0, usable / total) * scale
    for side in (-1, 1):
        s_along = 0.0
        for i, (wmm, hmm) in enumerate(zip(widths, heights)):
            w = wmm * 1e-3 * k
            h = hmm * 1e-3 * scale
            mid = s_along + w / 2
            s_along += w
            t = float(np.interp(mid, acc, ts)) * side
            p = arch_point(t, front_y, back_y, half_w)
            tan = arch_tangent(t, front_y, back_y, half_w)
            outward = Vector((tan.y, -tan.x, 0)) * (-1 if side < 0 else 1)
            if outward.y < 0 and abs(t) < 0.3:
                outward = -outward
            depth = (6.5 if i < 3 else 9.0) * 1e-3 * scale
            res = bmesh.ops.create_cube(bm, size=1.0)
            vs = res["verts"]
            for v in vs:
                lx, ly, lz = v.co.x, v.co.y, v.co.z          # -0.5..0.5
                # crowns share one incisal line (edge_z); roots go up (upper) / down (lower) into the gums
                edge_t = (0.5 - lz) if upper else (lz + 0.5)    # 1 at the biting edge, 0 at the root
                thin = 1.0 - (0.45 if i < 2 else 0.2 if i == 2 else 0.08) * edge_t
                wid = 1.0
                z = (lz + 0.5) * h if upper else -(0.5 - lz) * h
                # posterior teeth sit a little higher (curve of Spee), incisors define the line
                z += (1 if upper else -1) * 0.0004 * scale * i
                pos = p + tan * (lx * w * 1.02 * wid) + outward * (ly * depth * thin) + Vector((0, 0, z))
                if i == 2:      # canine cusp
                    pos.z += (-1 if upper else 1) * 0.0008 * scale * (1 - abs(lx) * 2) * edge_t
                v.co = pos + Vector((0, 0, edge_z))
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=1, use_grid_fill=True, smooth=0.9)
    # the arch mapping mirrors the unit cube for some crowns on one side (negative determinant), which turned
    # those crowns inside out: inward normals, never lit by direct light, flat grey in the open mouth
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def gum_strip(name, upper, front_y, back_y, half_w, gum_z, scale=1.0):
    """Horseshoe gum band over the tooth necks; grows away from the biting edge."""
    n = 40
    rings = []
    sgn = 1 if upper else -1
    for j in range(n + 1):
        t = -1 + 2 * j / n
        p = arch_point(t * 0.99, front_y, back_y, half_w)
        tan = arch_tangent(t * 0.99, front_y, back_y, half_w)
        out = Vector((tan.y, -tan.x, 0))
        # outward = away from the arch centre
        centre = Vector((0, back_y + 0.25 * (front_y - back_y), 0))
        if out.dot(p - centre) < 0:
            out = -out
        th = 0.0042 * scale
        prof = [(1.05, -0.25), (1.25, 0.35), (0.9, 1.0), (-0.9, 1.0), (-1.2, 0.35), (-1.0, -0.25)]
        ring = [p + out * (a * th) + Vector((0, 0, gum_z + sgn * b * 0.0085 * scale)) for a, b in prof]
        rings.append(ring)
    bm = bmesh.new()
    vv = [[bm.verts.new(c) for c in ring] for ring in rings]
    m = len(rings[0])
    for j in range(n):
        for i in range(m - 1):
            bm.faces.new((vv[j][i], vv[j + 1][i], vv[j + 1][i + 1], vv[j][i + 1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


# ------------------------------------------------------------------ helper-derived parts
def mesh_from_helper(name, G, base, group, subdivide=0):
    fi = base.group_faces(group)
    vids = sorted({v for i in fi for v in base.faces[i]})
    remap = {v: k for k, v in enumerate(vids)}
    verts = [tuple(G[v]) for v in vids]
    faces = [tuple(remap[v] for v in base.faces[i]) for i in fi]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if subdivide:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=subdivide, use_grid_fill=True, smooth=1.0)
        bm.to_mesh(me)
        bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return ob, np.array(vids)


def lashes_from_helper(name, G, base, groups, length=0.0075, upward=1.0):
    """Eyelash ribbons: the helper lash strips extruded outward (thin dark geometry, no alpha)."""
    obs = []
    for g in groups:
        ob, vids = mesh_from_helper(name + "_" + g, G, base, g)
        obs.append(ob)
    return obs


def hair_shell(name, ai_obj, hair_faces, voxel=0.009, target_tris=5000, smooth_iters=10, thicken=0.012,
               scalp=None):
    """A smooth hair volume from the AI hair blades: separate -> voxel remesh -> smooth -> decimate."""
    me = ai_obj.data.copy()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not hair_faces[f.index]], context="FACES")
    bm.to_mesh(me)
    bm.free()
    for o in bpy.context.scene.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    # thin hair cards -> thick slabs so the voxel remesh merges them into one volume
    so = ob.modifiers.new("solid", "SOLIDIFY")
    so.thickness = thicken
    so.offset = 0.0
    bpy.ops.object.modifier_apply(modifier=so.name)
    if scalp is not None:
        # union with a slightly inflated scalp so the volume is closed against the head
        jn = scalp.copy()
        jn.data = scalp.data.copy()
        bpy.context.scene.collection.objects.link(jn)
        bpy.context.view_layer.objects.active = ob
        jn.select_set(True)
        ob.select_set(True)
        bpy.ops.object.join()
    mod = ob.modifiers.new("remesh", "REMESH")
    mod.mode = "VOXEL"
    mod.voxel_size = voxel
    mod.adaptivity = 0.0
    bpy.ops.object.modifier_apply(modifier=mod.name)
    # keep the largest connected piece(s) only (drop specks)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    islands = []
    seen = set()
    for f in bm.faces:
        if f.index in seen:
            continue
        stack, comp = [f], []
        seen.add(f.index)
        while stack:
            x = stack.pop()
            comp.append(x)
            for e in x.edges:
                for nf in e.link_faces:
                    if nf.index not in seen:
                        seen.add(nf.index)
                        stack.append(nf)
        islands.append(comp)
    islands.sort(key=len, reverse=True)
    keep = set(fc.index for comp in islands[:1] for fc in comp)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES")
    bm.to_mesh(ob.data)
    bm.free()
    sm = ob.modifiers.new("smooth", "LAPLACIANSMOOTH")
    sm.iterations = smooth_iters
    sm.lambda_factor = 0.8
    bpy.ops.object.modifier_apply(modifier=sm.name)
    tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    if tris > target_tris:
        dec = ob.modifiers.new("dec", "DECIMATE")
        dec.ratio = target_tris / tris
        bpy.ops.object.modifier_apply(modifier=dec.name)
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.materials.clear()
    for lay in list(ob.data.uv_layers):
        ob.data.uv_layers.remove(lay)
    return ob
