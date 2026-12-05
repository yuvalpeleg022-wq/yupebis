#!/usr/bin/env python3
"""Protagonist head v2: real hair (scalp + strand cards) replacing the sculpted clay hair.

    python3 -I tools/protagonist/head_v2.py        (after garments_v2.py; edits build/protagonist/outfit.blend)

1 hair region   body vertices whose base-colour texel is hair-dark (linear luminance < 0.15) above the ears and
                behind the hairline (beard, brows and eyes excluded by position).
2 scalp         the sculpted clumps (up to ~3 cm proud) are low-passed away: Taubin smoothing of the hair region with
                the skin fixed, then sunk 6 mm along the normal, blended over 3 vertex rings at the hairline so the
                forehead is untouched. Topology and UVs are unchanged, so skin weights and the texture still apply;
                the scalp keeps its dark-brown paint (a scalp under hair reads as hair colour, as in film/game grooms).
3 cards         ~1,400 alpha-tested strand cards (atlas from make_hair_atlas.py) rooted on the scalp, following a
                groom direction field: top swept up and back with a lift at the front hairline, sides and back
                shorter and combed down/back. Each card is a 5-segment ribbon that follows the scalp at a growing
                offset (volume), its width across the flow. Vertex normals are the scalp normal (cards shade as a hair
                volume, not as flat planes). Rigidly bound to the head bone. Two-sided, glTF alphaMode MASK.
"""
import json
import math
import time
from pathlib import Path

import bpy  # noqa: I001
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
HEAD_BONE = "DEF-spine.006"
SKULL_C = Vector((0.0, -0.012, 1.668))                   # fitted to forehead, temples, nape and crown profiles
SKULL_R = Vector((0.081, 0.099, 0.108))
REP = {}


def vertex_colors_from_texture(body, size=1024):
    m = body.material_slots[0].material
    img = None
    for n in m.node_tree.nodes:
        if n.type == "TEX_IMAGE" and n.outputs["Color"].links and n.outputs["Color"].links[0].to_socket.name == "Base Color":
            img = n.image
    im = img.copy()
    im.scale(size, size)
    P = np.array(im.pixels[:]).reshape(size, size, 4)
    bpy.data.images.remove(im)
    me = body.data
    uv = me.uv_layers.active.data
    vuv = np.zeros((len(me.vertices), 2))
    for lp in me.loops:
        vuv[lp.vertex_index] = uv[lp.index].uv[:]
    px = np.clip((vuv * (size - 1)).astype(int), 0, size - 1)
    return P[px[:, 1], px[:, 0], :3]


def hair_region(V, col):
    lum = col @ np.array([0.2126, 0.7152, 0.0722])
    dark = lum < 0.15
    x, y, z = V[:, 0], V[:, 1], V[:, 2]
    face = (y < -0.06) & (z < 1.706)                     # brows (top ~1.705), eyes, beard: front, below hairline
    ears_down = z < 1.655
    hair = dark & ~face & ~ears_down
    hair |= (z > 1.735) | ((z > 1.706) & (lum < 0.30))   # clump highlights and tips are lighter than the base paint
    out = np.array([skull_out(Vector(p)) for p in V])    # clumps standing off the temples (skin there is on the skull)
    hair |= (np.abs(x) > 0.05) & (z > 1.68) & (out > 0.012) & (y > -0.125)
    return hair, lum


def grow_dark(me, hair, lum, zmin=1.68, steps=12):
    """Clumps lying flat on the forehead are as close to the skin as the brows; they differ in being joined to the
    hair by dark vertices, while the brows are separated from it by forehead skin. Grow through dark neighbours."""
    E = np.array([e.vertices[:] for e in me.edges])
    V = np.array([v.co[:] for v in me.vertices])
    ok = (lum < 0.22) & (V[:, 2] > zmin)
    n0 = hair.sum()
    for _ in range(steps):
        nb = np.zeros(len(hair), bool)
        nb[E[hair[E[:, 0]], 1]] = True
        nb[E[hair[E[:, 1]], 0]] = True
        hair = hair | (nb & ok)
    return hair, int(hair.sum() - n0)


def skull_out(p):
    d = p - SKULL_C
    r = Vector((d.x / SKULL_R.x, d.y / SKULL_R.y, d.z / SKULL_R.z)).length
    return d.length - d.length / max(r, 1e-6)


def rings(me, sel, n):
    """Vertex ring index from the selection boundary inward (1 = touching unselected)."""
    E = np.array([e.vertices[:] for e in me.edges])
    ring = np.zeros(len(sel), int)
    cur = ~sel
    for k in range(1, n + 1):
        nb = np.zeros(len(sel), bool)
        nb[E[cur[E[:, 0]], 1]] = True
        nb[E[cur[E[:, 1]], 0]] = True
        new = nb & sel & (ring == 0)
        ring[new] = k
        cur = cur | new
    return ring


def skull_push(p, clear):
    """Keep p at least `clear` outside the skull ellipsoid (radial from its centre)."""
    d = p - SKULL_C
    q = Vector((d.x / SKULL_R.x, d.y / SKULL_R.y, d.z / SKULL_R.z))
    r = q.length
    if r < 1e-6:
        return p
    surf = SKULL_C + d / r                               # ellipsoid point on the same ray
    need = (surf - SKULL_C).length + clear
    return p if d.length >= need else SKULL_C + d.normalized() * need


def make_scalp(body, hair, it=200, clear=0.004):
    """Membrane relaxation of the hair region: plain (shrinking) Laplacian with the skin fixed, bounded below by the
    skull ellipsoid + `clear`. The sculpted clumps are protrusions, so they shrink away; the result rests on the
    skull with hair-thickness clearance, joining the skin smoothly at the hairline."""
    me = body.data
    V = np.array([v.co[:] for v in me.vertices])
    E = np.array([e.vertices[:] for e in me.edges])
    deg = np.bincount(E.ravel(), minlength=len(V)).astype(float)[:, None]
    W = V.copy()
    idx = np.nonzero(hair)[0]
    for k in range(it):
        S = np.zeros_like(W)
        np.add.at(S, E[:, 0], W[E[:, 1]])
        np.add.at(S, E[:, 1], W[E[:, 0]])
        D = S / np.maximum(deg, 1) - W
        D[~hair] = 0
        W = W + 0.6 * D
        if k % 5 == 4 or k == it - 1:
            for i in idx:
                W[i] = np.array(skull_push(Vector(W[i]), clear)[:])
    me.vertices.foreach_set("co", W.ravel())
    me.update()
    d = np.linalg.norm(W - V, axis=1)
    return {"hair_verts": int(hair.sum()), "moved_mm_mean": round(float(d[hair].mean()) * 1000, 1),
            "moved_mm_max": round(float(d.max()) * 1000, 1), "skull_centre": SKULL_C[:], "skull_radii": SKULL_R[:]}


def groom_dir(p, n):
    """Flow direction at scalp point p (normal n): top swept back, sides/back combed down-back."""
    top = min(1.0, max(0.0, (p.z - 1.715) / 0.04))
    if p.y < -0.05 and p.z > 1.70:
        top = 1.0
    back = Vector((0.0, 1.0, 0.25))
    down = Vector((0.0, 0.55, -1.0))
    g = back * top + down * (1 - top)
    if p.x * 0 == 0 and abs(p.x) > 0.05:                 # sides drift toward the ear line, not straight back
        g += Vector((math.copysign(0.25, p.x), 0, 0)) * (1 - top)
    g = g - n * g.dot(n)
    return g.normalized() if g.length > 1e-6 else Vector((0, 1, 0))


def make_cards(body, hair, n_cards=3000, n_hairline=0, seed=11):
    rng = np.random.default_rng(seed)
    dg = bpy.context.evaluated_depsgraph_get()
    me = body.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    ring = rings(me, hair, 2)
    faces = [f for f in bm.faces if all(hair[v.index] and ring[v.index] != 1 for v in f.verts)]
    area = np.array([f.calc_area() for f in faces])
    tree = BVHTree.FromBMesh(bm)
    pick = rng.choice(len(faces), n_cards, p=area / area.sum())
    roots = []
    for fi in pick:
        f = faces[fi]
        a, b = rng.random(2)
        if a + b > 1:
            a, b = 1 - a, 1 - b
        vs = [v.co for v in f.verts]
        roots.append((vs[0] + (vs[1] - vs[0]) * a + (vs[-1] - vs[0]) * b, False))
    # hairline: fine short hairs rooted just outside the painted edge (on the skin side), combed into the flow
    bm.verts.ensure_lookup_table()
    edge = [v for v in bm.verts if hair[v.index] and ring[v.index] == 1 and v.co.z > 1.66] or [None]
    for _ in range(n_hairline):
        v = edge[int(rng.integers(len(edge)))]
        skin = [e.other_vert(v) for e in v.link_edges if not hair[e.other_vert(v).index]]
        if not skin:
            continue
        w = skin[int(rng.integers(len(skin)))]
        t = rng.uniform(0.0, 0.6)
        roots.append((v.co.lerp(w.co, t), True))
    out = bmesh.new()
    uvl = out.loops.layers.uv.new("UVMap")
    norms = []
    for ci, (root, fine) in enumerate(roots):
        loc, nor, _, _ = tree.find_nearest(root)
        top = min(1.0, max(0.0, (loc.z - 1.715) / 0.04))
        if loc.y < -0.05 and loc.z > 1.70:               # front hairline: swept up and back, never a fringe
            top = 1.0
        front = max(0.0, min(1.0, (-loc.y - 0.06) / 0.04)) * top
        L = (0.032 + 0.048 * top + 0.012 * front) * rng.uniform(0.8, 1.12)
        width = rng.uniform(0.014, 0.024) * (0.85 + 0.3 * top)
        h0 = rng.uniform(0.0005, 0.006) * (0.6 + top)
        lift = 0.014 * front * rng.uniform(0.7, 1.1)
        if fine:
            L, width, h0, lift = rng.uniform(0.018, 0.032), rng.uniform(0.007, 0.011), 0.0006, 0.0
        col = int(rng.integers(0, 8))
        segs = 5
        pts, nrs = [], []
        p = loc.copy()
        n = nor.copy()
        twist = rng.normal(0, 0.10)
        for k in range(segs + 1):
            s = k / segs
            h = h0 + 0.006 * top * s + lift * math.sin(math.pi * min(1.0, s * 1.4))
            pts.append(p + n * h)
            nrs.append(n.copy())
            if k == segs:
                break
            d = groom_dir(p, n)
            d = (d + Vector(rng.normal(0, 0.035, 3))).normalized()
            d = d - n * d.dot(n)
            q = p + d.normalized() * (L / segs)
            loc2, nor2, _, _ = tree.find_nearest(q)
            if loc2 is None:
                break
            p, n = loc2, nor2
        if len(pts) < 3:
            continue
        verts = []
        for k, (c, nn) in enumerate(zip(pts, nrs)):
            fwd = (pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]).normalized()
            side = nn.cross(fwd).normalized()
            side = (side + nn * twist).normalized()
            wk = width * (1.0 - 0.45 * k / (len(pts) - 1))
            verts.append((out.verts.new(c - side * wk / 2), out.verts.new(c + side * wk / 2)))
            norms += [nn[:], nn[:]]
        u0, u1 = col / 8 + 0.004, (col + 1) / 8 - 0.004
        for k in range(len(verts) - 1):
            fc = out.faces.new((verts[k][0], verts[k][1], verts[k + 1][1], verts[k + 1][0]))
            v0, v1 = k / (len(verts) - 1), (k + 1) / (len(verts) - 1)
            for lp, uv in zip(fc.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uvl].uv = uv
    bm.free()
    mesh = bpy.data.meshes.new("Hair_Cards")
    out.to_mesh(mesh)
    out.free()
    ob = bpy.data.objects.new("Hair_Cards", mesh)
    bpy.context.scene.collection.objects.link(ob)
    mesh.normals_split_custom_set_from_vertices(norms)   # scalp normals: shade as a volume
    return ob


def scalp_material(body, hair):
    """Scalp faces get a matte copy of the skin material (hair-covered scalp has no skin sheen)."""
    src = body.material_slots[0].material
    m = src.copy()
    m.name = "M_Scalp"
    b = m.node_tree.nodes["Principled BSDF"]
    for l in list(b.inputs["Roughness"].links):
        m.node_tree.links.remove(l)
    b.inputs["Roughness"].default_value = 0.9
    b.inputs["Specular IOR Level"].default_value = 0.2
    body.data.materials.append(m)
    k = len(body.data.materials) - 1
    n = 0
    for poly in body.data.polygons:
        if sum(hair[i] for i in poly.vertices) >= len(poly.vertices) - 1:
            poly.material_index = k
            n += 1
    return n


def hair_material():
    m = bpy.data.materials.new("M_Hair_Cards")
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    d = ROOT / "content/textures/hair_cards"
    img = nt.nodes.new("ShaderNodeTexImage")
    img.image = bpy.data.images.load(str(d / "basecolor.png"))
    nt.links.new(img.outputs["Color"], b.inputs["Base Color"])
    rnd = nt.nodes.new("ShaderNodeMath")                 # alpha -> step: the glTF exporter writes alphaMode MASK
    rnd.operation = "ROUND"
    nt.links.new(img.outputs["Alpha"], rnd.inputs[0])
    nt.links.new(rnd.outputs[0], b.inputs["Alpha"])
    nimg = nt.nodes.new("ShaderNodeTexImage")
    nimg.image = bpy.data.images.load(str(d / "normal.png"))
    nimg.image.colorspace_settings.name = "Non-Color"
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(nimg.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    oimg = nt.nodes.new("ShaderNodeTexImage")             # ORM: R occlusion, G roughness, B metallic (one texture)
    oimg.image = bpy.data.images.load(str(d / "orm.png"))
    oimg.image.colorspace_settings.name = "Non-Color"
    grp = bpy.data.node_groups.get("glTF Material Output")
    if grp is None:
        grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = grp
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(oimg.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs[0], gn.inputs["Occlusion"])
    nt.links.new(sep.outputs[1], b.inputs["Roughness"])
    nt.links.new(sep.outputs[2], b.inputs["Metallic"])
    b.inputs["Specular IOR Level"].default_value = 0.5
    m.use_backface_culling = False
    m.diffuse_color = (0.08, 0.055, 0.04, 1)
    return m


EYES = ((-0.040, 1.641), (0.0265, 1.641))                # eye-opening centres (x, z), from the base-colour face map
EYE_R = (0.012, 0.0048)                                  # half width / half height of the wet region


def eye_wetness(body, rough=0.06, tmp="/tmp/head_v2_mr.png"):
    """Corneal wetness: the scanned eyes are painted on the skin at skin roughness (~0.5), so they never show a
    specular highlight. Faces inside each eye opening (ellipse in x/z, front-facing) are rasterised in UV space and
    the roughness channel (G of the metal-roughness map) is lowered to a wet-cornea value with a 2-face feather,
    so the eye catches a sharp light reflection in Blender and in-engine (glTF metallicRoughness)."""
    from PIL import Image, ImageDraw, ImageFilter
    me = body.data
    uv = me.uv_layers.active.data
    node = next(n for m in me.materials for n in m.node_tree.nodes
                if n.type == "TEX_IMAGE" and any(l.to_node.type == "SEPARATE_COLOR" for o in n.outputs for l in o.links))
    img = node.image
    W, H = img.size
    img.filepath_raw = tmp
    img.file_format = "PNG"
    img.save()
    mask = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(mask)
    n = 0
    for p in me.polygons:
        c = p.center
        if c.y > -0.08:
            continue
        for ex, ez in EYES:
            d = ((c.x - ex) / EYE_R[0]) ** 2 + ((c.z - ez) / EYE_R[1]) ** 2
            if d < 1.6:
                w = int(255 * min(1.0, max(0.0, (1.6 - d) / 0.8)))
                dr.polygon([(uv[li].uv[0] * W, (1 - uv[li].uv[1]) * H) for li in p.loop_indices], fill=max(w, 1))
                n += 1
    mask = mask.filter(ImageFilter.GaussianBlur(2))
    mr = np.asarray(Image.open(tmp).convert("RGB")).copy()
    m = np.asarray(mask, np.float32)[..., None] / 255.0
    g = mr[..., 1:2].astype(np.float32)
    mr[..., 1:2] = np.clip(g * (1 - m) + rough * 255 * m, 0, 255).astype(np.uint8)
    Image.fromarray(mr).save(tmp)
    new = bpy.data.images.load(tmp)
    new.colorspace_settings.name = "Non-Color"
    new.name = img.name + "_wet"
    node.image = new
    new.pack()
    return {"eye_faces": n, "roughness": rough, "texels": int((m > 0.5).sum())}


def iris_match(body, tmp="/tmp/head_v2_bc.png"):
    """The generated texture paints the two irises in different colours (one reddish-brown, one olive: measured mean
    of the 0.3-0.5 value band (0.395, 0.299, 0.267) vs (0.358, 0.322, 0.255)), which reads as heterochromia in close-up.
    Transfer the right iris's colour to the left one: per-channel gain from the mean ratio of the dark-to-mid iris
    texels (max < 0.65; sclera and catchlights untouched), applied only inside the iris ellipse."""
    from PIL import Image, ImageDraw
    me = body.data
    uv = me.uv_layers.active.data
    node = next(n for m in me.materials for n in m.node_tree.nodes
                if n.type == "TEX_IMAGE" and any(l.to_socket.name == "Base Color" for o in n.outputs for l in o.links))
    img = node.image
    W, H = img.size
    img.filepath_raw = tmp
    img.file_format = "PNG"
    img.save()
    B = np.asarray(Image.open(tmp).convert("RGB")).astype(np.float32) / 255
    masks = []
    for ex, ez in EYES:
        mk = Image.new("L", (W, H), 0)
        dr = ImageDraw.Draw(mk)
        for p in me.polygons:
            c = p.center
            if c.y < -0.08 and ((c.x - ex) / 0.0075) ** 2 + ((c.z - ez) / 0.0045) ** 2 < 1:
                dr.polygon([(uv[li].uv[0] * W, (1 - uv[li].uv[1]) * H) for li in p.loop_indices], fill=255)
        m = np.asarray(mk) > 0
        masks.append(m & (B.max(2) < 0.65) & (B.max(2) > 0.12))
    src, ref = masks
    gain = B[ref].mean(0) / np.maximum(B[src].mean(0), 1e-3)
    B[src] = np.clip(B[src] * gain, 0, 1)
    Image.fromarray((B * 255 + 0.5).astype(np.uint8)).save(tmp)
    new = bpy.data.images.load(tmp)
    new.name = img.name + "_iris"
    node.image = new
    new.pack()
    return {"texels": int(src.sum()), "gain": [round(float(g), 3) for g in gain]}


def main():
    t0 = time.time()
    import os
    path = Path(os.environ.get("HEAD_V2_FILE", ROOT / "build/protagonist/outfit.blend"))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    body, rig = bpy.data.objects["Body"], bpy.data.objects["rig"]
    if "Hair_Cards" in bpy.data.objects:
        raise SystemExit("head_v2 already applied to outfit.blend: re-run garments_v2.py first")
    for o in [o for o in bpy.data.objects if o.name.startswith(("CollisionProxy", "EaseVolume"))]:
        bpy.data.objects.remove(o)
    REP["eyes"] = eye_wetness(body)
    REP["iris_match"] = iris_match(body)
    V = np.array([v.co[:] for v in body.data.vertices])
    col = vertex_colors_from_texture(body)
    hair, lum = hair_region(V, col)
    hair, grown = grow_dark(body.data, hair, lum)
    REP["hair_grown_verts"] = grown
    REP["scalp"] = make_scalp(body, hair)
    REP["scalp"]["matte_faces"] = scalp_material(body, hair)
    cards = make_cards(body, hair)
    cards.data.materials.append(hair_material())
    vg = cards.vertex_groups.new(name=HEAD_BONE)
    vg.add(list(range(len(cards.data.vertices))), 1.0, "REPLACE")
    m = cards.modifiers.new("Armature", "ARMATURE")
    m.object = rig
    cards.parent = rig
    cards.matrix_parent_inverse = rig.matrix_world.inverted()
    REP["cards"] = {"faces": len(cards.data.polygons), "tris": 2 * len(cards.data.polygons)}
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    REP["seconds"] = round(time.time() - t0, 1)
    (ROOT / "content/game/protagonist/head_v2_report.json").write_text(json.dumps(REP, indent=1))
    print("@@JSON@@" + json.dumps(REP))


if __name__ == "__main__":
    main()
