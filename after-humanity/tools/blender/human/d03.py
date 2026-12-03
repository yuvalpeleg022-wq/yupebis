"""Directive 03 (Category 1.2) additions to the character assembly (called from build_human.stage_assemble).

* wire_skin_maps   albedo / tangent-space normal / ORM maps from detail.py on both skin materials
                   (ORM: R = skin (SSS) mask, G = roughness, B = metallic; glTF metallicRoughness keeps R)
* HairContext      the aligned head scan (headscan.py stage_scan) is the hair-volume and hair-colour reference:
                   rays from the fitted scalp along its normal find the scan's outer hair surface; the scan
                   texture under each hit says whether that point is hair or skin
* hair_cards       strands grown from scalp roots through that volume along a per-character style field
                   (Daniel: swept back; Okafor: falling from the crown).  Every strand becomes a flat card
                   (lying on the scalp, normal = scalp normal) textured from the strand atlas (strands.py):
                   dense / mid / wisp / fly-away layers + a reduced LOD mesh
* brows            individual short cards seeded between the MediaPipe brow landmarks of the scan
* lashes           curled ribbons rooted on the lid margin (where the lid lining meets the lid skin),
                   skinned with the lid weights so they follow blinks; plus a thin wet tear line
* mouth_ao/body_ao vertex-colour cavity occlusion (front-to-back depth for teeth/gums/tongue, ray-traced
                   hemisphere occlusion for the body); the runtime shader also applies it to specular

Everything is generated from seeds; there are no external hair or texture assets.
"""
from __future__ import annotations

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import strands as ST


def log(*a):
    print("[d03]", *a, flush=True)


def _norm(v, axis=-1):
    return v / np.maximum(np.linalg.norm(v, axis=axis, keepdims=True), 1e-9)


# ------------------------------------------------------------------ skin maps
def _load_img(path, non_color=False):
    img = bpy.data.images.load(str(path), check_existing=True)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def wire_skin_maps(body, name, tex_dir, rep, alb_override=None):
    done = []
    for mat in body.data.materials:
        alb = (alb_override or {}).get(mat.name) or tex_dir / f"{name}_{mat.name}_d03.png"
        nrm = tex_dir / f"{name}_{mat.name}_nrm_d03.png"
        orm = tex_dir / f"{name}_{mat.name}_orm_d03.png"
        if not (alb.exists() and nrm.exists() and orm.exists()):
            continue
        nt = mat.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        for n in [n for n in nt.nodes if n.type == "TEX_IMAGE"]:
            nt.nodes.remove(n)
        ta = nt.nodes.new("ShaderNodeTexImage")
        ta.image = _load_img(alb)
        nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = _load_img(nrm, True)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
        to = nt.nodes.new("ShaderNodeTexImage")
        to.image = _load_img(orm, True)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(to.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.5
        done.append(mat.name)
    rep["skin_maps"] = done
    log(f"skin maps wired: {done}")


# ------------------------------------------------------------------ geometry helpers
def mesh_from_arrays(name, V, F, uv=None, normals=None, colors=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in V], [], [tuple(f) for f in F])
    me.update()
    if uv is not None:
        layer = me.uv_layers.new(name="UVMap")
        loops = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", loops)
        layer.data.foreach_set("uv", np.asarray(uv, np.float32)[loops].ravel())
    if colors is not None:
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        rgba = np.ones((len(V), 4), np.float32)
        rgba[:, :3] = colors
        ca.data.foreach_set("color", rgba.ravel())
        me.color_attributes.active_color = ca
    for p in me.polygons:
        p.use_smooth = True
    if normals is not None:
        me.normals_split_custom_set_from_vertices([tuple(n) for n in _norm(np.asarray(normals, np.float64))])
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def set_point_colors(ob, rgb):
    me = ob.data
    ca = me.color_attributes.get("Color") or me.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    rgba = np.ones((len(me.vertices), 4), np.float32)
    rgba[:, :3] = rgb
    ca.data.foreach_set("color", rgba.ravel())
    me.color_attributes.active_color = ca


def vertex_normals(V, faces):
    N = np.zeros_like(V)
    for f in faces:
        f = list(f)
        for k in range(len(f)):
            a, b, c = V[f[k - 1]], V[f[k]], V[f[(k + 1) % len(f)]]
            N[f[k]] += np.cross(c - b, a - b)
    return _norm(N)


def weights_nearest(P, G, W, k=3):
    from scipy.spatial import cKDTree
    d, nn = cKDTree(G).query(P, k=k)
    w = 1.0 / np.maximum(d, 1e-5)
    w /= w.sum(1, keepdims=True)
    return (W[nn] * w[..., None]).sum(1)


# ------------------------------------------------------------------ strand atlas + card material
def card_material(name, atlas_img, cutoff, rough, spec=0.35, two_sided=True):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = atlas_img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    gt = nt.nodes.new("ShaderNodeMath")              # glTF MASK: alpha > cutoff
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = cutoff
    nt.links.new(tex.outputs["Alpha"], gt.inputs[0])
    nt.links.new(gt.outputs[0], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = rough
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    mat.use_backface_culling = not two_sided
    mat["d03_two_sided"] = two_sided
    return mat


def atlas_image(name, rgba, path):
    h, w = rgba.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=True)
    img.pixels.foreach_set(np.ascontiguousarray(rgba[::-1]).ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    img.alpha_mode = "STRAIGHT"
    return img


# ------------------------------------------------------------------ hair context (scan volume + colour)
class HairContext:
    def __init__(self, scan_path, G, faces, lm, cfg):
        self.G = G[:13380]
        self.faces = [list(f) for f in faces]
        self.N = vertex_normals(self.G, self.faces)
        self.body_bvh = BVHTree.FromPolygons([tuple(map(float, v)) for v in self.G], self.faces)
        self.lm = lm
        self.cfg = cfg
        self.scan = self._import(scan_path)
        self._prepare_scan()

    @staticmethod
    def _import(path):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(path))
        new = [o for o in bpy.data.objects if o not in before]
        # the aligned file may also carry the fitted body used during alignment: keep the scan only
        meshes = [o for o in new if o.type == "MESH" and not o.name.startswith("body")]
        for o in [o for o in new if o not in meshes]:
            bpy.data.objects.remove(o, do_unlink=True)
        for o in bpy.context.scene.objects:
            o.select_set(o in meshes)
        bpy.context.view_layer.objects.active = meshes[0]
        if len(meshes) > 1:
            bpy.ops.object.join()
        ob = bpy.context.view_layer.objects.active
        mw = ob.matrix_world.copy()
        ob.parent = None
        ob.data.transform(mw)
        ob.matrix_world.identity()
        ob.name = "_hair_ref_scan"
        return ob

    def _prepare_scan(self):
        import bmesh
        me = self.scan.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.to_mesh(me)
        bm.free()
        nv, nf = len(me.vertices), len(me.polygons)
        co = np.empty(nv * 3)
        me.vertices.foreach_get("co", co)
        self.sV = co.reshape(-1, 3)
        tri = np.empty(nf * 3, np.int64)
        me.polygons.foreach_get("vertices", tri)
        self.sF = tri.reshape(-1, 3)
        uv = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers.active.data.foreach_get("uv", uv)
        self.sUV = uv.reshape(-1, 3, 2)              # triangulated: loop k of face f = 3f + k
        self.sbvh = BVHTree.FromPolygons([tuple(v) for v in self.sV], [tuple(f) for f in self.sF])
        img = None
        for m in me.materials:
            if m and m.node_tree:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.image is not None:
                        img = n.image
                        break
            if img is not None:
                break
        small = img.copy()
        small.scale(1024, 1024)
        px = np.empty(1024 * 1024 * 4, np.float32)
        small.pixels.foreach_get(px)
        lin = px.reshape(1024, 1024, 4)[..., :3]
        self.tex = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.clip(lin, 0, 1), 1 / 2.4) - 0.055)
        bpy.data.images.remove(small)
        # reference colours: hair on top of the head, skin on forehead / cheeks
        top = self.G[:, 2].max()
        cx, cy = np.median(self.G[self.G[:, 2] > top - 0.05][:, :2], 0)
        hair_s = []
        for dx in np.linspace(-0.05, 0.05, 7):
            for dy in np.linspace(-0.07, 0.03, 7):
                hit = self.sbvh.ray_cast(Vector((cx + dx, cy + dy, top + 0.2)), Vector((0, 0, -1)), 0.4)
                if hit[0] is not None:
                    hair_s.append(self.color(hit[2], np.array(hit[0])))
        skin_s = []
        for i in (151, 108, 337, 50, 280, 205, 425):
            if not np.isnan(self.lm[i]).any():
                loc, _, fi, _ = self.sbvh.find_nearest(Vector(self.lm[i]))
                if loc is not None:
                    skin_s.append(self.color(fi, np.array(loc)))
        self.hair_ref = np.median(np.array(hair_s), 0)
        self.skin_ref = np.median(np.array(skin_s), 0)
        self.chin_z = float(self.lm[152][2])
        self.top_z = float(top)
        self.center = np.array([cx, cy, float(self.lm[168][2])])   # between the eyes height, crown x/y
        self.ear_y = float(np.mean([self.lm[234][1], self.lm[454][1]]))
        self.ear_z = float(np.mean([self.lm[234][2], self.lm[454][2]]))
        self.hairline_z = float(self.lm[10][2]) - 0.004
        log(f"hair ref colour {np.round(self.hair_ref, 3).tolist()} skin ref {np.round(self.skin_ref, 3).tolist()}")

    def color(self, fi, p):
        a, b, c = self.sV[self.sF[fi]]
        v0, v1, v2 = b - a, c - a, p - a
        d00, d01, d11 = v0 @ v0, v0 @ v1, v1 @ v1
        d20, d21 = v2 @ v0, v2 @ v1
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-18:
            w = np.array([1 / 3, 1 / 3, 1 / 3])
        else:
            v = (d11 * d20 - d01 * d21) / den
            w_ = (d00 * d21 - d01 * d20) / den
            w = np.clip(np.array([1 - v - w_, v, w_]), 0, 1)
            w /= w.sum()
        uv = (self.sUV[fi] * w[:, None]).sum(0)
        x = int(np.clip(uv[0] % 1.0 * 1024, 0, 1023))
        y = int(np.clip(uv[1] % 1.0 * 1024, 0, 1023))
        return self.tex[y, x]                           # Blender pixel rows run bottom-up, like v

    def is_hair(self, col):
        dh = np.linalg.norm(col - self.hair_ref)
        ds = np.linalg.norm(col - self.skin_ref)
        return dh < ds * self.cfg.get("hair_class_bias", 1.0)

    def body_nearest(self, p):
        loc, _, fi, _ = self.body_bvh.find_nearest(Vector(p))
        loc = np.array(loc)
        f = self.faces[fi]
        d = np.linalg.norm(self.G[f] - loc, axis=1)
        w = 1.0 / np.maximum(d, 1e-5)
        n = _norm((self.N[f] * w[:, None]).sum(0))
        return loc, n

    def outer(self, b, n, maxd=0.08):
        """Distance from the body point b along n to the scan's outer surface and its hair test."""
        hit = self.sbvh.ray_cast(Vector(b - n * 0.004), Vector(n), maxd)
        if hit[0] is None:
            return None, False, None
        t = float(hit[3]) - 0.004
        col = self.color(hit[2], np.array(hit[0]))
        return t, self.is_hair(col), col

    def style(self, p, n, style):
        c = self.center
        rel = p - c
        if style == "swept":
            front = np.clip((p[1] - self.ear_y - 0.02) / 0.05, 0, 1)
            down = np.clip((self.top_z - 0.035 - p[2]) / 0.07, 0, 1)
            d = np.array([0.18 * np.sign(rel[0]) * (1 - front), -1.0, 0.7 * front - 0.9 * down])
        else:                                            # "fall": radial from the crown + gravity
            crown = np.array([c[0], c[1] - 0.035, self.top_z])
            r = p - crown
            r[2] = min(r[2], 0.0) * 0.3
            d = _norm(r) + np.array([0, 0, -0.75])
        d = d - n * (d @ n)
        return _norm(d)


# ------------------------------------------------------------------ hair cards
LAYERS = {
    # name: depth fraction (0 = scalp, 1 = scan's outer surface), card width (m), share of cards,
    #       cells, root AO strength, twist (deg)
    "dense": (0.25, 0.016, 0.42, ("dense0", "dense1", "dense2", "dense3", "dense4", "dense5"), 0.55, 6),
    "mid": (0.60, 0.012, 0.30, ("mid0", "mid1", "mid2", "mid3"), 0.40, 14),
    "wisp": (0.92, 0.008, 0.20, ("wisp0", "wisp1", "wisp2"), 0.25, 22),
    "fly": (1.08, 0.004, 0.08, ("fly0",), 0.15, 35),
}


def _root_candidates(ctx):
    G, faces = ctx.G, ctx.faces
    cen = np.array([G[f].mean(0) for f in faces])
    lm10 = ctx.lm[10]
    front = cen[:, 1] > ctx.ear_y + 0.012
    ok = (cen[:, 2] > ctx.ear_z - ctx.cfg.get("root_below_ear", 0.035)) & (~front | (cen[:, 2] > lm10[2] - 0.012))
    ok &= cen[:, 2] > ctx.chin_z
    idx = np.where(ok)[0]
    area = np.array([np.linalg.norm(np.cross(G[faces[i][2]] - G[faces[i][0]], G[faces[i][1]] - G[faces[i][0]]))
                     for i in idx])
    return idx, area


def _sample_roots(ctx, rng, n, idx, area):
    out = []
    p_ = area / area.sum()
    tries = 0
    while len(out) < n and tries < n * 12:
        tries += 1
        fi = idx[rng.choice(len(idx), p=p_)]
        f = ctx.faces[fi]
        w = rng.dirichlet(np.ones(len(f)))
        p = (ctx.G[f] * w[:, None]).sum(0)
        b, nb = ctx.body_nearest(p)
        t, hair, _ = ctx.outer(b, nb)
        if t is None or not hair or t > 0.06:
            continue
        out.append((b, nb, t))
    return out


def grow_strand(ctx, root, nb0, layer, style, rng, step, lmax):
    f = LAYERS[layer][0]
    tcap = ctx.cfg.get("hair_tcap", 0.016)
    rise = ctx.cfg.get("hair_rise", 0.65)
    gap = 0.0015
    pts, nrm = [], []
    d = ctx.style(root, nb0, style)
    curl = ctx.cfg.get("hair_curl", 0.12) * (1.0 + (layer in ("wisp", "fly")))
    p = None
    L, misses = 0.0, 0
    q = root.copy()
    last_t = 0.0
    while True:
        b, nb = ctx.body_nearest(q)
        t, hair, _ = ctx.outer(b, nb)
        if t is None:
            # no scan surface along the normal (the skull touches / pokes through the scan's hair shell, typically
            # at the back): keep the last height for up to two steps instead of killing the strand
            misses += 1
            if misses > 2 or not pts:
                break
            t, hair = last_t, True
        elif not hair:
            misses += 1
            if misses > 1 or not pts:
                break
        else:
            misses = 0
        last_t = t
        depth = (1.0 - min(f, 1.0)) * min(max(t, 0.0), tcap)
        h = max(t - depth + max(f - 1.0, 0.0) * 0.04, gap)
        # hair leaves the scalp at a shallow angle: the strand rises to its layer height over its first
        # centimetres instead of starting in mid-air (a floating root shows the scalp under the card)
        h = min(h, gap + rise * L)
        q = b + nb * h
        if p is not None:
            L += float(np.linalg.norm(q - p))
        pts.append(q)
        nrm.append(nb)
        if L >= lmax or q[2] < ctx.chin_z - ctx.cfg.get("hair_below_chin", 0.0):
            break
        # loose strands must not wander across the face (forehead / eyes): stop them at the hairline
        if layer in ("wisp", "fly") and q[1] > ctx.ear_y + 0.03 and q[2] < ctx.hairline_z:
            break
        sd = ctx.style(q, nb, style)
        d = _norm(0.55 * d + 0.45 * sd + rng.normal(0, curl, 3))
        d = _norm(d - nb * (d @ nb))
        p = q
        q = q + d * step
        if len(pts) > 80:
            break
    return np.array(pts), np.array(nrm), L


def card_from_strand(P, N, width, rect, ao, twist_deg, rng, taper=0.45):
    k = len(P)
    T = np.gradient(P, axis=0)
    T = _norm(T)
    B = _norm(np.cross(T, N))
    ang = math.radians(rng.uniform(-twist_deg, twist_deg))
    B = _norm(B * math.cos(ang) + N * math.sin(ang))
    s = np.linspace(0, 1, k)
    w = width * (1.0 - taper * s ** 1.5)
    V = np.concatenate([P - B * (w / 2)[:, None], P + B * (w / 2)[:, None]])
    u0, v0, u1, v1 = rect
    uv = np.concatenate([np.stack([np.full(k, u0), v1 - s * (v1 - v0)], 1),
                         np.stack([np.full(k, u1), v1 - s * (v1 - v0)], 1)])
    a = 1.0 - ao * (1.0 - np.clip(s / 0.4, 0, 1)) ** 1.5
    col = np.concatenate([a, a])[:, None].repeat(3, 1)
    F = [(i, i + 1, k + i + 1, k + i) for i in range(k - 1)]
    Nn = np.concatenate([N, N])
    return V, F, uv, Nn, col


def build_cards(ctx, name, count, style, rng, step, lmax_rng, width_scale=1.0, layers=None, min_pts=3):
    layers = layers or list(LAYERS)
    idx, area = _root_candidates(ctx)
    shares = np.array([LAYERS[l][2] for l in layers])
    shares /= shares.sum()
    Vs, Fs, UVs, Ns, Cs = [], [], [], [], []
    off = 0
    stats = {}
    for layer, sh in zip(layers, shares):
        n = int(round(count * sh))
        roots = _sample_roots(ctx, rng, n, idx, area)
        made = 0
        for b, nb, t in roots:
            lmax = rng.uniform(*lmax_rng) * (0.75 if layer == "fly" else 1.0)
            P, N, L = grow_strand(ctx, b, nb, layer, style, rng, step, lmax)
            if len(P) < min_pts or L < step * 1.5:
                continue
            f, width, _, cells, ao, tw = LAYERS[layer]
            rect = ST.uv_rect(cells[rng.integers(len(cells))])
            if rng.random() < 0.5:                       # mirror the cell to double the variety
                rect = (rect[2], rect[1], rect[0], rect[3])
            V, F, uv, Nn, col = card_from_strand(P, N, width * width_scale * rng.uniform(0.8, 1.2), rect, ao, tw, rng)
            Vs.append(V)
            Fs.extend([tuple(i + off for i in q) for q in F])
            UVs.append(uv)
            Ns.append(Nn)
            Cs.append(col)
            off += len(V)
            made += 1
        stats[layer] = made
    V = np.concatenate(Vs)
    ob = mesh_from_arrays(name, V, Fs, np.concatenate(UVs), np.concatenate(Ns), np.concatenate(Cs))
    stats["triangles"] = 2 * len(Fs)
    return ob, stats


# ------------------------------------------------------------------ brows
BROW_LM = {"r": ([70, 63, 105, 66, 107], [46, 53, 52, 65, 55]),
           "l": ([300, 293, 334, 296, 336], [276, 283, 282, 295, 285])}


def _polyline_at(Pts, t):
    seg = np.linalg.norm(np.diff(Pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    s /= s[-1]
    i = int(np.clip(np.searchsorted(s, t) - 1, 0, len(seg) - 1))
    k = (t - s[i]) / max(s[i + 1] - s[i], 1e-9)
    return Pts[i] * (1 - k) + Pts[i + 1] * k


def build_brows(ctx, rng, per_brow=120, length=(0.0055, 0.0095), width=0.0016):
    lm = ctx.lm
    Vs, Fs, UVs, Ns, Cs = [], [], [], [], []
    off = 0
    u0c, v0c, u1c, v1c = ST.uv_rect("brow")
    for side, (up_i, lo_i) in BROW_LM.items():
        U = np.array([lm[i] for i in up_i])[::-1]       # inner -> outer
        Lo = np.array([lm[i] for i in lo_i])[::-1]
        if np.isnan(U).any() or np.isnan(Lo).any():
            continue
        for _ in range(per_brow):
            t = float(np.clip(rng.beta(1.3, 1.6), 0, 1))
            v = rng.uniform(-0.15, 1.1)
            a, b = _polyline_at(Lo, t), _polyline_at(U, t)
            root0 = a * (1 - v) + b * v
            r, n = ctx.body_nearest(root0)
            lat = _norm(_polyline_at(U, min(t + 0.05, 1.0)) - _polyline_at(U, max(t - 0.05, 0.0)))
            up = np.array([0, 0, 1.0])
            m = 1.0 - np.clip(t / 0.28, 0, 1)
            d = m * up + (1 - m) * (0.85 * lat + up * (0.35 if v > 0.5 else -0.08))
            d = _norm(d + rng.normal(0, 0.15, 3))
            d = _norm(d - n * (d @ n))
            L = rng.uniform(*length) * (1.0 - 0.35 * max(t - 0.75, 0) / 0.25)
            P = np.array([r + n * 0.0003, r + d * L * 0.5 + n * 0.0008, r + d * L + n * 0.0003])
            N = np.array([n, n, n])
            k = int(rng.integers(8))
            du = (u1c - u0c) / 8
            rect = (u0c + k * du + 0.5 / ST.ATLAS, v0c, u0c + (k + 1) * du - 0.5 / ST.ATLAS, v1c)
            V, F, uv, Nn, col = card_from_strand(P, N, width * rng.uniform(0.8, 1.2), rect, 0.2, 10, rng, taper=0.6)
            Vs.append(V)
            Fs.extend([tuple(i + off for i in q) for q in F])
            UVs.append(uv)
            Ns.append(Nn)
            Cs.append(col)
            off += len(V)
    V = np.concatenate(Vs)
    ob = mesh_from_arrays("brows", V, Fs, np.concatenate(UVs), np.concatenate(Ns), np.concatenate(Cs))
    return ob, V


# ------------------------------------------------------------------ lid margin, lashes, tear line
def lid_margins(M, G, eye_centres):
    """Ordered (medial -> lateral) upper and lower lid-margin polylines per eye: the vertices shared by the
    MakeHuman lid-lining faces and the lid skin faces."""
    VT = M.base.VT
    lining = np.array([bool(np.all(VT[np.array(fu)][:, 0] < 0.17)) for fu in M.body_fuv])
    lin_v, skin_v = set(), set()
    for fi, f in enumerate(M.body_faces):
        (lin_v if lining[fi] else skin_v).update(f)
    margin = np.array(sorted(lin_v & skin_v))
    out = {}
    for s, c in eye_centres.items():
        mv = margin[np.linalg.norm(G[margin] - c, axis=1) < 0.026]
        if len(mv) < 8:
            continue
        P = G[mv]
        # medial corner = the margin point closest to the face midline
        med = int(np.argmin(np.abs(P[:, 0])))
        lat = int(np.argmax(np.abs(P[:, 0])))
        a, b = P[med], P[lat]
        ax = _norm(b - a)
        side = P[:, 2] - (a[2] + (P - a) @ ax * (b[2] - a[2]) / max(np.linalg.norm(b - a), 1e-6))
        t = (P - a) @ ax / max(np.linalg.norm(b - a), 1e-6)
        up = (side > 0.0004) | (np.arange(len(P)) == med) | (np.arange(len(P)) == lat)
        lo = (side < -0.0004) | (np.arange(len(P)) == med) | (np.arange(len(P)) == lat)
        out[s] = {"upper": mv[up][np.argsort(t[up])], "lower": mv[lo][np.argsort(t[lo])], "centre": c}
    return out


def _resample(P, n):
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    s /= max(s[-1], 1e-9)
    ts = np.linspace(0, 1, n)
    return np.stack([np.interp(ts, s, P[:, k]) for k in range(3)], 1), ts, s


def build_lashes(ctx, margins, G, W, rng, length_up=0.0095, length_lo=0.0055, segs=16, root_out=0.0010,
                 root_fwd=0.0004):
    Vs, Fs, UVs, Ns, Cs, Ws = [], [], [], [], [], []
    off = 0
    u0, v0, u1, v1 = ST.uv_rect("lash")
    for s, m in margins.items():
        c = m["centre"]
        for lid in ("upper", "lower"):
            ids = m[lid]
            if len(ids) < 3:
                continue
            P, ts, s_ = _resample(G[ids], segs + 1)
            Wl = np.stack([np.interp(ts, s_, W[ids][:, j]) for j in range(W.shape[1])], 1)
            # the lining/skin boundary sits on the back of the lid margin; lashes grow from its front edge, so
            # move the roots out from the eyeball centre and forward (otherwise only the roots show, inside the eye)
            P = P + _norm(P - c) * root_out + np.array([0, 1.0, 0]) * root_fwd
            sign = 1.0 if lid == "upper" else -1.0
            L = (length_up if lid == "upper" else length_lo)
            prof = 0.5 + 0.5 * np.sin(np.clip(ts, 0, 1) * math.pi * 0.85 + 0.25)
            rows = []
            fwd = np.array([0, 1.0, 0])
            # upper lashes leave the margin forward, then curl up steeply (seen from the front they sit mostly above
            # the margin; a flatter fan hangs in front of the iris like a dark curtain)
            for k, (frac_f, frac_u, frac_o) in enumerate(((0.0, 0.0, 0.0), (0.34, 0.30, 0.08), (0.42, 0.86, 0.2))):
                outward = _norm(np.c_[P[:, 0] - c[0], np.zeros(len(P)), np.zeros(len(P))])
                lat_w = np.clip((ts - 0.55) / 0.45, 0, 1)[:, None]
                if lid == "lower":
                    frac_u = {0: 0.0, 1: 0.12, 2: 0.42}[k]
                    frac_f = {0: 0.0, 1: 0.42, 2: 0.62}[k]
                Lk = (L * prof)[:, None]
                row = P + fwd * (0.0005 + frac_f * Lk) + np.array([0, 0, sign]) * (0.0002 + frac_u * Lk) \
                    + outward * frac_o * Lk * lat_w
                rows.append(row)
            n = len(P)
            V = np.concatenate(rows)
            uv = np.concatenate([np.stack([np.full(n, u0 + r / 2 * (u1 - u0)), v0 + ts * (v1 - v0)], 1)
                                 for r in range(3)])
            Nr = _norm(np.tile(np.array([0, 0.4, sign * 1.0]), (n, 1)))
            F = []
            for r in range(2):
                for i in range(n - 1):
                    F.append((r * n + i, r * n + i + 1, (r + 1) * n + i + 1, (r + 1) * n + i))
            Vs.append(V)
            Fs.extend([tuple(i + off for i in q) for q in F])
            UVs.append(uv)
            Ns.append(np.concatenate([Nr] * 3))
            Cs.append(np.ones((3 * n, 3)))
            Ws.append(np.concatenate([Wl] * 3))
            off += len(V)
    ob = mesh_from_arrays("lashes", np.concatenate(Vs), Fs, np.concatenate(UVs), np.concatenate(Ns),
                          np.concatenate(Cs))
    return ob, np.concatenate(Ws)


def build_tearline(margins, G, W, eye_info, segs=14, width=0.0011):
    """Thin wet strip along the lower lid margin, lying on the eyeball (the tear meniscus)."""
    Vs, Fs, Ws, Ns = [], [], [], []
    off = 0
    for s, m in margins.items():
        ids = m["lower"]
        if len(ids) < 3 or s not in eye_info:
            continue
        ec, er = eye_info[s]
        P, ts, s_ = _resample(G[ids], segs + 1)
        Wl = np.stack([np.interp(ts, s_, W[ids][:, j]) for j in range(W.shape[1])], 1)
        d = _norm(P - ec)
        on_eye = ec + d * (er + 0.00025)
        inner = ec + _norm(on_eye + np.array([0, 0, width]) - ec) * (er + 0.00025)
        n = len(P)
        V = np.concatenate([on_eye, inner])
        F = [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)]
        Vs.append(V)
        Fs.extend([tuple(i + off for i in q) for q in F])
        Ws.append(np.concatenate([Wl, Wl]))
        Ns.append(_norm(V - ec))
        off += len(V)
    if not Vs:
        return None, None
    ob = mesh_from_arrays("tearline", np.concatenate(Vs), Fs, None, np.concatenate(Ns), None)
    return ob, np.concatenate(Ws)


# ------------------------------------------------------------------ cavity occlusion
def mouth_ao(objs, front_y, depth=0.040, floor=0.14, power=1.3, teeth=None, seed=7):
    """Cavity occlusion by depth behind the incisors (vertex colour).  `teeth` = {object: incisal edge z}:
    those parts also get enamel colour variation: a slightly cool, translucent-looking incisal third, a warmer
    cervical third toward the gums, and +-5 % brightness per crown."""
    rng = np.random.default_rng(seed)
    teeth = teeth or {}
    for ob, extra in objs:
        me = ob.data
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3) @ np.array(ob.matrix_world.to_3x3()).T + np.array(ob.matrix_world.translation)
        k = np.clip((co[:, 1] - (front_y - depth)) / depth, 0, 1) ** power
        a = (floor + (1 - floor) * k) * extra
        rgb = np.repeat(a[:, None], 3, 1)
        if ob in teeth:
            # D04 enamel variation (was: cool incisal / warm cervical tint and +-5 % per crown, which read as one
            # uniform white denture): translucent grey-blue incisal edges, ivory body, darker ochre necks at the
            # gums, darker contact areas between neighbouring crowns, and per-crown brightness / warmth, with
            # canines warmer and back teeth darker
            t = np.clip(np.abs(co[:, 2] - teeth[ob]) / 0.0095, 0, 1)[:, None]       # 0 incisal edge .. 1 cervical
            incisal = np.clip(1 - t / 0.32, 0, 1) ** 1.5
            cervical = np.clip((t - 0.5) / 0.5, 0, 1)
            tint = np.ones((len(co), 3))
            tint = tint * (1 - incisal) + incisal * np.array([0.76, 0.79, 0.86])
            tint = tint * (1 - cervical) + cervical * np.array([0.84, 0.68, 0.45])
            bm = bmesh.new()
            bm.from_mesh(me)
            bm.verts.ensure_lookup_table()
            crown = np.full(len(me.vertices), -1)
            for v in bm.verts:
                if crown[v.index] >= 0:
                    continue
                cid, stack = v.index, [v]
                while stack:
                    w = stack.pop()
                    if crown[w.index] >= 0:
                        continue
                    crown[w.index] = cid
                    stack.extend(e.other_vert(w) for e in w.link_edges if crown[e.other_vert(w).index] < 0)
            bm.free()
            ids = np.unique(crown)
            fac = np.ones((len(co), 3))
            for cid in ids:
                m = crown == cid
                c = co[m].mean(0)
                lateral = abs(float(c[0]))                         # distance from the midline
                gain = 1.0 + rng.uniform(-0.14, 0.09) - 0.20 * np.clip((lateral - 0.011) / 0.014, 0, 1)
                warm = rng.uniform(-0.05, 0.08) + (0.09 if 0.010 < lateral < 0.017 else 0.0)    # ~canines
                # contact areas: the crown's two ends along its widest horizontal axis
                d = co[m][:, :2] - c[:2]
                ev, evec = np.linalg.eigh(d.T @ d)
                s_ax = np.abs(d @ evec[:, -1])
                s_ax = s_ax / max(float(s_ax.max()), 1e-6)
                prox = 1.0 - 0.35 * np.clip((s_ax - 0.5) / 0.5, 0, 1) ** 1.5
                fac[m] = (gain * prox)[:, None] * np.array([1 + warm, 1 + 0.25 * warm, 1 - 1.3 * warm])
            rgb = rgb * tint * fac
        set_point_colors(ob, np.clip(rgb, 0, 1))


def smooth_neck_weights(W, names, faces, iters=20, rings=1, lam=0.5, pos=None, min_len=0.002):
    """D04: soften the head / neck / chest split of the skin weights around the neck.

    The MakeHuman neck01-03 weights are merged onto one game neck bone, and under the chin they meet the jaw / head
    weights within about 1 cm, so a sharp head turn (head_look carries 60 % of the turn, neck_look 40 %) folded the
    skin along one hard line between the jaw and the neck.  Here the split between spine_03, neck_01 and the head
    group (head + jaw) is diffused over the mesh (iters x lam Laplacian steps, i.e. a few centimetres) on the
    vertices that carry neck weight plus `rings` rings around them.  Each vertex keeps its total weight on these
    bones and every other bone's weight; vertices weighted only to the head group or only to the chest stay fixed,
    so the face, the jaw opening (the jaw weight never grows) and the shoulders deform as before; skin with a
    large jaw share (chin, lips) keeps at least its head-group weight.
    With `pos` (rest positions) each neighbour is weighted by 1 / edge length (edges under `min_len` count as
    `min_len`): under the jaw some edges are only 1-3 mm long, and a uniform average left the same weight step on
    them as on 1 cm edges, i.e. a ten times steeper change.
    Returns (W', number of changed vertices)."""
    W = np.asarray(W, np.float64)
    n = len(W)
    nb = [set() for _ in range(n)]
    for f in faces:
        f = list(f)
        for i in range(len(f)):
            a, c = f[i], f[(i + 1) % len(f)]
            nb[a].add(c)
            nb[c].add(a)
    iS, iN, iH, iJ = (names.index(k) for k in ("spine_03", "neck_01", "head", "jaw"))
    hg = W[:, iH] + W[:, iJ]
    X = np.stack([W[:, iS], W[:, iN], hg], 1)
    own = X.sum(1)
    Xn = X / np.maximum(own, 1e-9)[:, None]
    core = (W[:, iN] > 0.005) & (own > 0.5)
    free = core.copy()
    for _ in range(rings):
        grow = free.copy()
        for v in np.where(free)[0]:
            for c in nb[v]:
                grow[c] = True
        free = grow
    free &= (own > 0.6) & ((Xn[:, 2] < 0.9995) | ~core) & (Xn[:, 0] < 0.995)
    fi = np.where(free)[0]
    lists = [np.array([c for c in nb[v] if own[c] > 0.5], int) for v in fi]
    if pos is not None:
        P = np.asarray(pos, np.float64)
        wts = [1.0 / np.maximum(np.linalg.norm(P[c] - P[v], axis=1), min_len) if len(c) else c
               for v, c in zip(fi, lists)]
        wts = [w / w.sum() if len(w) else w for w in wts]
    else:
        wts = [np.full(len(c), 1.0 / max(len(c), 1)) for c in lists]
    # the chin and lips (jaw-weighted skin) must not lose head-group weight: the teeth, gums and mouth interior
    # follow the head and jaw rigidly, so the skin around the mouth has to stay with them (a precaution; no
    # defect was traced to it).  Full protection from a jaw share of 0.4, none below 0.15.
    floor = Xn[:, 2] * np.clip((W[:, iJ] / np.maximum(own, 1e-9) - 0.15) / 0.25, 0.0, 1.0)
    for _ in range(iters):
        Y = Xn.copy()
        for k, v in enumerate(fi):
            if len(lists[k]):
                Y[v] = (1 - lam) * Xn[v] + lam * (wts[k][:, None] * Xn[lists[k]]).sum(0)
        low = Y[fi, 2] < floor[fi]
        if low.any():
            v = fi[low]
            rest = np.maximum(Y[v, 0] + Y[v, 1], 1e-9)
            keep = 1.0 - floor[v]
            Y[v, 0] *= keep / rest
            Y[v, 1] *= keep / rest
            Y[v, 2] = floor[v]
        Xn = Y
    out = W.copy()
    new = Xn * own[:, None]
    out[fi, iS] = new[fi, 0]
    out[fi, iN] = new[fi, 1]
    jaw = np.minimum(W[fi, iJ], new[fi, 2])
    out[fi, iJ] = jaw
    out[fi, iH] = new[fi, 2] - jaw
    return out, len(fi)


def teeth_maps(enamel_rgb, size=256, seed=5):
    """D04: tileable enamel detail for the box-projected tooth UVs (one tile ~ 2.5 cm).  Albedo: the enamel colour
    with soft mottling, faint horizontal growth bands (perikymata, ~1 mm) and a few opaque whiter flecks.
    Roughness 0.2-0.45 (smoother polished facets, rougher bands and flecks) instead of one uniform 0.3.
    `enamel_rgb` is linear; the albedo map is written as sRGB.  Returns (albedo, orm) float arrays."""
    rng = np.random.default_rng(seed)

    def wrap_noise(sigma):                    # Gaussian-filtered noise, periodic (filtered in frequency space)
        f = np.fft.fftfreq(size)
        g = np.exp(-2.0 * (np.pi * sigma) ** 2 * (f[:, None] ** 2 + f[None, :] ** 2))
        nz = np.real(np.fft.ifft2(np.fft.fft2(rng.normal(0, 1, (size, size))) * g))
        return nz / (nz.std() + 1e-9)
    yy, xx = np.mgrid[0:size, 0:size] / size
    wob = wrap_noise(size / 10)
    bands = np.sin(2 * np.pi * (24 * yy + 0.35 * wob))                  # integer cycles: still tileable
    mott, warmth, fine = wrap_noise(size / 20), wrap_noise(size / 14), wrap_noise(1.0)
    fleck = np.clip(wrap_noise(size / 64) - 2.0, 0, 1)
    lum = 1.0 + 0.08 * mott + 0.025 * bands + 0.015 * fine + 0.12 * fleck
    col = np.asarray(enamel_rgb, np.float64)[None, None] * lum[..., None]
    col *= 1.0 + 0.06 * warmth[..., None] * np.array([1.0, 0.35, -0.9])
    albedo = np.clip(col, 0, 1) ** (1 / 2.2)
    rough = np.clip(0.30 + 0.05 * mott + 0.035 * bands + 0.08 * fleck + 0.02 * fine, 0.2, 0.45)
    orm = np.stack([np.ones_like(rough), rough, np.zeros_like(rough)], -1)
    return albedo, orm


def teeth_material(name, alb_img, orm_img, spec=0.6):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = alb_img
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
    orm_img.colorspace_settings.name = "Non-Color"
    to = nt.nodes.new("ShaderNodeTexImage")
    to.image = orm_img
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(to.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    return mat


def calm_lid_skin(body, W, names, src, dst, rep, mat_index=0, inner=0.30, outer=0.12):
    """D04: eyelid skin colour in the head albedo.

    The head scan's own painted eyes (red sclera, dark iris, white glints) were baked onto the MakeHuman lid
    skin around the opening.  Whenever more of the upper lid faces the camera (lid lowered, eye turned down /
    sideways, camera below the face) that shows as a smooth pink sheet that reads as the inner surface of the
    eyelid.  On the lid faces (lid-joint weight > `inner`) the colour is replaced by the periorbital skin tone
    measured on the ring around them (weight `outer`..`inner`), keeping the fine skin detail and the large-scale
    shading within -15 / +5 %; a feathered mask blends it into the surroundings."""
    import cv2
    img = cv2.imread(str(src)).astype(np.float32)
    size = img.shape[0]
    me = body.data
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    lid_cols = [i for i, n in enumerate(names) if n.startswith(("orbicularis", "eye."))]
    lids = np.asarray(W)[:, lid_cols].sum(1)
    # UV islands (faces joined where they share a vertex at the same UV); only the main face island is used --
    # the lid linings and the small inner-lid islands carry lid weights too but are painted separately
    parent = list(range(len(me.polygons)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    first = {}
    for poly in me.polygons:
        if poly.material_index != mat_index:
            continue
        for li in range(poly.loop_start, poly.loop_start + poly.loop_total):
            key = (me.loops[li].vertex_index, round(float(uv[li, 0]), 5), round(float(uv[li, 1]), 5))
            if key in first:
                ra, rb = find(first[key]), find(poly.index)
                if ra != rb:
                    parent[ra] = rb
            else:
                first[key] = poly.index
    cand = [p.index for p in me.polygons if p.material_index == mat_index and lids[list(p.vertices)].mean() > inner]
    roots = [find(i) for i in cand]
    main = max(set(roots), key=roots.count)
    zone = np.zeros((size, size), np.uint8)
    ring = np.zeros((size, size), np.uint8)
    for poly in me.polygons:
        if poly.material_index != mat_index or find(poly.index) != main:
            continue
        m = float(lids[list(poly.vertices)].mean())
        if m <= outer:
            continue
        pts = uv[poly.loop_start:poly.loop_start + poly.loop_total]
        pts = np.stack([pts[:, 0] * size, (1 - pts[:, 1]) * size], 1).astype(np.int32)
        cv2.fillPoly(zone if m > inner else ring, [pts], 255)
    ring &= ~zone
    px = img[ring > 0]
    lum = px.mean(1)
    sel = (lum > np.percentile(lum, 40)) & (lum < np.percentile(lum, 90))      # skin, not the darkest creases
    tone = np.median(px[sel], 0)
    L = img.mean(2)
    t_lum = max(float(tone.mean()), 1.0)
    # the painted iris / pupil / glints are far from the skin tone: they must not survive as shading or detail
    coarse = cv2.GaussianBlur(np.clip(L, 0.85 * t_lum, 1.05 * t_lum), (0, 0), size / 256)
    feat = np.abs(cv2.GaussianBlur(L, (0, 0), 3.0) - t_lum)
    damp = np.clip(1.0 - (feat - 18.0) / 25.0, 0.1, 1.0)
    detail = np.clip(L - cv2.GaussianBlur(L, (0, 0), 2.0), -10, 10) * damp
    shade = np.clip(coarse / t_lum, 0.85, 1.05)
    new = tone[None, None, :] * shade[..., None] + 0.8 * detail[..., None]
    mask = cv2.GaussianBlur(zone.astype(np.float32) / 255.0, (0, 0), size / 512 * 2.5)
    out = img * (1 - mask[..., None]) + new * mask[..., None]
    cv2.imwrite(str(dst), np.clip(out, 0, 255).astype(np.uint8))
    rep["lid_skin_recolour"] = {"tone_bgr": [round(float(x), 1) for x in tone], "zone_px": int((zone > 0).sum())}
    log(f"lid skin recoloured with periorbital tone {tone.astype(int).tolist()} ({int((zone > 0).sum())} px)")
    return dst


def lining_vertices(M, G, eye_centres, radius=0.026):
    """Body vertices of the MakeHuman lid linings (UV island u < 0.17) around the eyes."""
    VT = M.base.VT
    out = set()
    for fi, f in enumerate(M.body_faces):
        if np.all(VT[np.array(M.body_fuv[fi])][:, 0] < 0.17):
            out.update(f)
    v = np.array(sorted(out), int)
    near = np.zeros(len(v), bool)
    for c in eye_centres:
        near |= np.linalg.norm(G[v] - np.asarray(c), axis=1) < radius
    return v[near]


def body_ao(body, extra_objs, n_rays=20, maxd=0.05, floor=0.45, mouth_verts=None, rng=None, soft_verts=None,
            soft_floor=0.72):
    rng = rng or np.random.default_rng(2)
    me = body.data
    nv = len(me.vertices)
    co = np.empty(nv * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    faces = [list(p.vertices) for p in me.polygons]
    N = vertex_normals(co, faces)
    Vall, Fall = [co], [faces]
    off = nv
    for ob in extra_objs:
        c2 = np.empty(len(ob.data.vertices) * 3)
        ob.data.vertices.foreach_get("co", c2)
        c2 = c2.reshape(-1, 3) @ np.array(ob.matrix_world.to_3x3()).T + np.array(ob.matrix_world.translation)
        Vall.append(c2)
        Fall.append([[i + off for i in p.vertices] for p in ob.data.polygons])
        off += len(c2)
    V = np.concatenate(Vall)
    F = [f for fl in Fall for f in fl]
    bvh = BVHTree.FromPolygons([tuple(v) for v in V], F)
    # cosine-weighted hemisphere directions around +Z
    u1, u2 = rng.random(n_rays), rng.random(n_rays)
    r, phi = np.sqrt(u1), 2 * np.pi * u2
    H = np.stack([r * np.cos(phi), r * np.sin(phi), np.sqrt(1 - u1)], 1)
    occ = np.zeros(nv)
    for i in range(nv):
        n = N[i]
        a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
        t1 = _norm(np.cross(n, a))
        t2 = np.cross(n, t1)
        rot = rng.random() * 2 * np.pi
        cr, sr = math.cos(rot), math.sin(rot)
        t1, t2 = t1 * cr + t2 * sr, -t1 * sr + t2 * cr
        o = Vector(co[i] + n * 0.0012)
        acc = 0.0
        for h in H:
            d = t1 * h[0] + t2 * h[1] + n * h[2]
            hit = bvh.ray_cast(o, Vector(d), maxd)
            if hit[0] is not None:
                acc += 1.0 - (hit[3] / maxd) ** 0.5
        occ[i] = acc / n_rays
    ao = np.clip(1.0 - 1.15 * occ, floor, 1.0)
    if mouth_verts is not None:
        ao[mouth_verts] = np.clip(1.0 - 1.6 * occ[mouth_verts], 0.12, 1.0)
    if soft_verts is not None and len(soft_verts):
        ao[soft_verts] = np.maximum(ao[soft_verts], soft_floor)
    # one smoothing pass over the mesh graph (removes ray noise)
    nb = [[] for _ in range(nv)]
    for f in faces:
        for k in range(len(f)):
            nb[f[k]].append(f[k - 1])
    ao_s = np.array([0.5 * ao[i] + 0.5 * ao[nb[i]].mean() if nb[i] else ao[i] for i in range(nv)])
    set_point_colors(body, np.repeat(ao_s[:, None], 3, 1))
    return float(ao_s.mean()), float(ao_s.min())


# ------------------------------------------------------------------ eyes
def eye_maps(iris_rgb, sclera_rgb, size=1024, seed=3, bloodshot=0.0, pupil=0.112, iris=0.245):
    """Albedo + tangent-space normal for the front-projected eyeball UV (centre = cornea apex).
    Iris: two-tone stroma (amber collarette ring around the pupil fading to the base colour), radial fibres at
    several scales, crypts (dark lacunae), concentric contraction furrows, a soft limbal ring.  Sclera: warm
    tint toward the canthi, pink limbal flush, fine and coarse veins (more with `bloodshot`), micro-bumps."""
    import cv2
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    u = (xx + 0.5) / size - 0.5
    v = (yy + 0.5) / size - 0.5
    r = np.sqrt(u * u + v * v)
    ang = np.arctan2(v, u)
    scl = np.array(sclera_rgb, np.float64)
    img = np.empty((size, size, 3))
    edge = np.clip((r - 0.25) / 0.25, 0, 1)
    img[:] = scl[None, None]
    canthus = np.exp(-((np.abs(u) - 0.42) / 0.12) ** 2) * (np.abs(v) < 0.2)          # medial / lateral corners
    img = img * (1 - 0.10 * canthus[..., None]) + np.array([0.80, 0.62, 0.48]) * 0.10 * canthus[..., None]
    # toward the edges a little warmer and darker, but still sclera.  D04: at full horizontal gaze the outer band
    # turns into direct light, where the former warm-brown edge (x0.74 / 0.67 / 0.60) read as pink flesh beside
    # the iris
    img *= 1.0 - edge[..., None] * np.array([0.12, 0.15, 0.19])
    # the upper lid shades the top of the eyeball (MetaHuman-style eye occlusion, baked into the albedo;
    # the eye rotates only ~20 deg so the band stays under the lid)
    lid_sh = np.clip((-v - 0.04) / 0.22, 0, 1) ** 1.3
    shade = (0.38 * lid_sh + 0.16 * np.clip((v - 0.16) / 0.2, 0, 1))[..., None]
    img *= 1.0 - shade * np.array([0.92, 1.0, 1.08])
    flush = np.exp(-((r - iris - 0.03) / 0.03) ** 2) * (0.25 + 0.6 * bloodshot)
    img = img * (1 - 0.18 * flush[..., None]) + np.array([0.78, 0.42, 0.40]) * 0.18 * flush[..., None]
    nz = cv2.GaussianBlur(rng.normal(0, 1, (size, size)).astype(np.float32), (0, 0), size / 180)
    img *= (1 + 0.018 * nz / (nz.std() + 1e-6))[..., None]
    veins = np.zeros((size, size))
    for k in range(int(40 + 80 * bloodshot)):
        a0 = rng.choice((0.0, np.pi)) + rng.normal(0, 0.75)    # veins gather toward the canthi
        wob, freq = rng.uniform(0.02, 0.10), rng.uniform(5, 16)
        width = rng.uniform(0.0008, 0.0026) * (1.6 if k % 5 == 0 else 1.0)
        target = a0 + wob * np.sin(freq * r + rng.uniform(0, 6))
        d = np.abs(np.angle(np.exp(1j * (ang - target)))) * r
        start = iris + rng.uniform(0.03, 0.12)
        # veins fade out before the silhouette: the planar UV projection stretches them radially there (striped
        # look in side gaze)
        veins += np.exp(-(d / width) ** 2) * np.clip((r - start) / 0.12, 0, 1) * np.clip((0.47 - r) / 0.09, 0, 1) \
            * rng.uniform(0.25, 1.0)
    k_v = np.clip(veins * (0.30 + 0.8 * bloodshot), 0, 0.85)[..., None]
    img = img * (1 - k_v) + np.array([0.56, 0.13, 0.11]) * k_v
    # iris
    base = np.array(iris_rgb, np.float64)
    inner = np.clip(base * np.array([1.35, 1.15, 0.75]) + np.array([0.06, 0.04, 0.0]), 0, 1)   # warm collarette
    t_r = np.clip((r - pupil) / (iris - pupil), 0, 1)
    col = inner[None, None] * (1 - np.clip(t_r / 0.45, 0, 1))[..., None] + \
        base[None, None] * np.clip(t_r / 0.45, 0, 1)[..., None]
    fib = np.zeros((size, size))
    for f, amp in ((23, 0.8), (41, 1.0), (67, 0.8), (109, 0.6), (173, 0.45), (251, 0.3)):
        fib += amp * np.sin(ang * f + rng.uniform(0, 6) + 2.5 * np.sin(r * rng.uniform(25, 60) + rng.uniform(0, 6)))
    fib /= 3.95
    crypts = np.zeros((size, size))
    for _ in range(26):
        ca, cr = rng.uniform(0, 2 * np.pi), rng.uniform(pupil * 1.3, iris * 0.85)
        cx, cy = cr * np.cos(ca), cr * np.sin(ca)
        sz = rng.uniform(0.006, 0.016)
        crypts += np.exp(-(((u - cx) ** 2 + (v - cy) ** 2) / (sz * sz)) * np.array(1.0)) * rng.uniform(0.5, 1.0)
    furrow = np.clip(np.sin((r - pupil) / (iris - pupil) * np.pi * 5.0) - 0.75, 0, None) * (t_r > 0.45)
    lum = 1.0 + 0.16 * fib - 0.35 * np.clip(crypts, 0, 1) - 0.25 * furrow
    col = col * lum[..., None]
    collar = np.exp(-((t_r - 0.42) / 0.05) ** 2)
    col = col * (1 + 0.20 * collar)[..., None]
    limbal = np.clip((r - (iris - 0.04)) / 0.04, 0, 1)
    col = col * (1 - 0.72 * limbal)[..., None]
    m_iris = np.clip((iris - r) / 0.007, 0, 1)
    img = img * (1 - m_iris[..., None]) + col * m_iris[..., None]
    m_pup = np.clip((pupil - r) / 0.004, 0, 1)
    img = img * (1 - m_pup[..., None]) + np.array([0.010, 0.009, 0.009]) * m_pup[..., None]
    img *= (1.0 - 0.30 * lid_sh * m_iris)[..., None]               # lid shadow continues over the iris top
    # normal: fibre ridges + crypt pits in the iris, fine sclera micro-surface
    h = m_iris * (0.6 * fib - 1.2 * np.clip(crypts, 0, 1) - 0.8 * furrow) * (1 - m_pup) \
        + (1 - m_iris) * 0.25 * nz / (nz.std() + 1e-6)
    h = cv2.GaussianBlur(h.astype(np.float32), (0, 0), 0.8)
    gy, gx = np.gradient(h)
    s = 2.2
    n = np.stack([-gx * s, gy * s, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    # roughness: wet cornea (sharp catch-light), slightly rougher sclera (no broad white smear across the eye)
    rough = 0.035 + 0.125 * np.clip((r - (iris + 0.01)) / 0.05, 0, 1) + 0.03 * np.clip(veins, 0, 1)
    orm = np.stack([np.zeros_like(rough), rough, np.zeros_like(rough)], -1)
    return np.clip(img, 0, 1), n * 0.5 + 0.5, orm


def eye_material(name, alb_img, nrm_img, orm_img=None):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = alb_img
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = nrm_img
    tn.image.colorspace_settings.name = "Non-Color"
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.6
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = 0.05            # wet cornea / tear film
    if orm_img is not None:                                  # per-texel: cornea 0.035, sclera ~0.16
        orm_img.colorspace_settings.name = "Non-Color"
        to = nt.nodes.new("ShaderNodeTexImage")
        to.image = orm_img
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(to.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.9
    return mat


def ensure_box_uvs(objs, scale=40.0):
    """Give every mesh without UVs a box-projected UV map, so the glTF exporter writes tangents for it.

    simplepbr normalises the tangent attribute in its vertex shader; on a mesh exported without tangents
    that is normalize(0) = NaN, which poisons the shading normal: the part gets no direct light at all, only
    a flat ambient tint (the teeth, gums, tongue and tear line read as flat grey plates)."""
    done = []
    for ob in objs:
        me = ob.data
        if len(me.uv_layers):
            continue
        me.uv_layers.new(name="UVMap")
        bm = bmesh.new()
        bm.from_mesh(me)
        lay = bm.loops.layers.uv.active
        for f in bm.faces:
            ax = max(range(3), key=lambda i: abs(f.normal[i]))
            a, b = [i for i in range(3) if i != ax]
            for lp in f.loops:
                lp[lay].uv = (lp.vert.co[a] * scale, lp.vert.co[b] * scale)
        bm.to_mesh(me)
        bm.free()
        done.append(ob.name)
    return sorted(done)
