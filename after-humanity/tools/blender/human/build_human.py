#!/usr/bin/env python3
"""Rebuild a character on the CC0 MakeHuman base mesh (Directive 02, Category 1.1).

The Category 1 characters were single fused AI meshes (no eyeballs, sealed mouth,
mitten hands).  This tool keeps their identity (silhouette, face shape, clothing,
colours) and rebuilds the anatomy on clean MakeHuman topology:

  1. MakeHuman base mesh hm08 shaped with macro targets (gender/age/muscle/weight)
  2. skeleton-driven fit of the base mesh to the AI mesh landmarks
  3. surface fit (shrink-wrap displacement, smoothed; eyes, lids, lips, mouth interior
     and hands excluded and harmonically interpolated so their topology is kept)
  4. AI albedo baked onto the MakeHuman UV layout (Cycles, selected-to-active)
  5. separate eyeballs, teeth, gums, tongue, eyelashes, hair shell
  6. game rig: Category 1 body bone names + MakeHuman face bones (jaw, eyes, lids,
     lips, cheeks, brows, tongue) with the MakeHuman CC0 weights
  7. body clips (tools/blender/anim_library.py) + face pose-unit clip, glTF export

    python3 -I tools/blender/human/build_human.py --char okafor --stage align
    python3 -I tools/blender/human/build_human.py --char okafor --stage all
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy  # noqa: F401  (must be imported before bmesh/mathutils users)
import bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import mh  # noqa: E402
import rig_character as RC  # noqa: E402

ROOT = HERE.parents[2]
SHOTS = ROOT / "media" / "screenshots" / "d02_build"
CFG = json.loads((HERE / "characters.json").read_text())
T0 = time.time()


def log(*a):
    print(f"[human {time.time() - T0:6.1f}s]", *a, flush=True)


# ------------------------------------------------------------------ mesh helpers
def mesh_object(name, verts, faces, uvs=None, collection=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    if uvs is not None:
        uvl = me.uv_layers.new(name="UVMap")
        flat = np.array([uv for f in uvs for uv in f], dtype=np.float32)
        uvl.data.foreach_set("uv", flat.ravel())
    ob = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(ob)
    return ob


def co_array(ob):
    a = np.zeros(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)


def set_co(ob, co):
    ob.data.vertices.foreach_set("co", np.asarray(co, dtype=np.float64).ravel())
    ob.data.update()


def vert_adjacency(n, faces):
    nb = [set() for _ in range(n)]
    for f in faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            nb[a].add(b)
            nb[b].add(a)
    return [np.fromiter(s, dtype=np.int64) for s in nb]


def laplacian_smooth_field(field, nb, iters, fixed=None, lam=0.5):
    f = field.copy()
    for _ in range(iters):
        avg = np.array([f[n].mean(0) if len(n) else f[i] for i, n in enumerate(nb)])
        new = f + lam * (avg - f)
        if fixed is not None:
            new[fixed] = f[fixed]
        f = new
    return f


# ------------------------------------------------------------------ MakeHuman base
class MHChar:
    """The shaped MakeHuman base mesh in GAME space."""

    def __init__(self, cfg):
        self.base = mh.BaseMesh()
        self.targets = mh.Targets()
        self.skel = mh.Skeleton()
        V = self.base.V0.copy()
        for k, w in mh.macro_weights(**cfg["macro"]).items():
            if k in self.targets.names:
                self.targets.apply(V, k, w)
        race = "caucasian"
        for k, w in cfg.get("face_targets", {}).items():
            self.targets.apply(V, k.replace("{race}", race), w)
        self.V_mh = V                                    # MH space (used for proxies / joints)
        G = mh.to_game(V)
        body_idx = np.arange(13380)
        bz = G[body_idx, 2]
        s = cfg["height"] / (bz.max() - bz.min())
        G *= s
        low = G[body_idx][G[body_idx, 2] < G[body_idx, 2].min() + 0.5 * cfg["height"]]
        off = np.array([-(low[:, 0].min() + low[:, 0].max()) / 2, -low[:, 1].mean(), -G[body_idx, 2].min()])
        G += off
        self.scale, self.offset = s, off
        self.G = G
        self.body_faces = [self.base.faces[i] for i in self.base.group_faces("body")]
        self.body_fuv = [self.base.fuv[i] for i in self.base.group_faces("body")]
        # the mouth interior is its own UV island in the MakeHuman layout (bottom right)
        VT = self.base.VT
        self.mouth_faces = np.array([bool(np.all((VT[t][:, 0] > 0.74) & (VT[t][:, 1] < 0.16)))
                                     for t in (np.array(fu) for fu in self.body_fuv)])
        mv = np.zeros(13380, bool)
        for f in np.where(self.mouth_faces)[0]:
            mv[self.body_faces[f]] = True
        self.mouth_verts = mv
        self.head_uv_rotate = cfg.get("head_uv") == "d03"

    def mh_to_game(self, P):
        return mh.to_game(P) * self.scale + self.offset

    def joint(self, jname, G=None):
        G = self.G if G is None else G
        return G[self.skel.joints[jname]].mean(0)

    def bone_ht(self, bone, G=None):
        b = self.skel.bones[bone]
        return self.joint(b["head"], G), self.joint(b["tail"], G)

    def build_body_object(self):
        uvs = [[self.base.VT[t] for t in fu] for fu in self.body_fuv]
        ob = mesh_object("body", self.G[:13380], self.body_faces, uvs)
        return ob


def landmarks_mh(M: MHChar, G=None):
    """Same landmark names as rig_character.analyse_landmarks, measured on the MH mesh."""
    J = lambda n: M.joint(n, G)  # noqa: E731
    L = {}
    L["pelvis"] = J("spine05____head")
    L["spine_01"] = J("spine04____head")
    L["spine_02"] = J("spine03____head")
    L["spine_03"] = J("spine01____head")
    L["neck"] = J("neck01____head")
    L["head"] = J("head____head")
    L["head_top"] = J("head____tail")
    L["jaw_pivot"] = J("jaw____head")
    L["chin"] = J("jaw____tail")
    for s, S in (("l", "L"), ("r", "R")):
        L[f"eye_{s}"] = J(f"eye.{S}____head")
        L[f"shoulder_{s}"] = J(f"upperarm01.{S}____head")
        L[f"elbow_{s}"] = J(f"lowerarm01.{S}____head")
        L[f"wrist_{s}"] = J(f"wrist.{S}____head")
        L[f"fingertip_{s}"] = J(f"finger3-3.{S}____tail")
        L[f"hip_{s}"] = J(f"upperleg01.{S}____head")
        L[f"knee_{s}"] = J(f"lowerleg01.{S}____head")
        L[f"ankle_{s}"] = J(f"foot.{S}____head")
        L[f"ball_{s}"] = J(f"toe3-1.{S}____head")
        L[f"toe_{s}"] = J(f"toe3-3.{S}____tail")
    return L


# ------------------------------------------------------------------ AI identity mesh
def load_ai(cfg):
    ob = RC.import_and_normalise(str(ROOT / cfg["raw"]), cfg["height"])
    ob.name = "ai_identity"
    L = RC.analyse_landmarks(ob, cfg["height"])
    L = {k: np.array(v) if isinstance(v, list) else v for k, v in L.items()}
    return ob, L


def ai_hair_faces(ob, lum_max):
    """Boolean per polygon: True where the AI albedo is hair (dark, low saturation)."""
    me = ob.data
    img = None
    for mat in me.materials:
        if mat and mat.use_nodes:
            for nd in mat.node_tree.nodes:
                if nd.type == "TEX_IMAGE" and nd.image:
                    img = nd.image
                    break
        if img:
            break
    if img is None:
        return np.zeros(len(me.polygons), bool)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)[..., :3]
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    start = np.empty(len(me.polygons), dtype=np.int64)
    tot = np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", start)
    me.polygons.foreach_get("loop_total", tot)
    cuv = np.array([uv[a:a + t].mean(0) for a, t in zip(start, tot)])
    xi = np.clip((cuv[:, 0] % 1.0) * w, 0, w - 1).astype(int)
    yi = np.clip((cuv[:, 1] % 1.0) * h, 0, h - 1).astype(int)
    c = px[yi, xi]
    lum = c @ np.array([0.2126, 0.7152, 0.0722])
    sat = c.max(1) - c.min(1)
    return (lum < lum_max) & (sat < 0.12)


# ------------------------------------------------------------------ renders for alignment
def ortho_render(path, center, view, scale, objects, mode="texture", res=900):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "FLAT" if mode == "texture" else "STUDIO"
    sc.display.shading.color_type = "TEXTURE" if mode == "texture" else (
        "VERTEX" if any(o.type == "MESH" and o.data.color_attributes for o in objects) else "SINGLE")
    sc.display.shading.single_color = (0.75, 0.62, 0.55)
    sc.display.shading.show_cavity = mode != "texture"
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.film_transparent = False
    sc.world = sc.world or bpy.data.worlds.new("w")
    cam = bpy.data.objects.get("_cam") or bpy.data.objects.new("_cam", bpy.data.cameras.new("_cam"))
    if cam.name not in sc.collection.objects:
        sc.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = scale
    cam.data.clip_start, cam.data.clip_end = 0.01, 10
    c = Vector(center)
    if view == "front":
        cam.location = c + Vector((0, 1.5, 0))
        cam.rotation_euler = (math.pi / 2, 0, math.pi)
    else:   # side: looking from the character's right (+X) toward -X
        cam.location = c + Vector((1.5, 0, 0))
        cam.rotation_euler = (math.pi / 2, 0, math.pi / 2)
    sc.camera = cam
    hidden = []
    for o in sc.objects:
        if o.type == "MESH" and o not in objects:
            if not o.hide_render:
                hidden.append(o)
            o.hide_render = True
    for o in objects:
        o.hide_render = False
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    for o in hidden:
        o.hide_render = False


def stage_align(name, cfg):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ai, L_ai = load_ai(cfg)
    M = MHChar(cfg)
    body = M.build_body_object()
    L_mh = landmarks_mh(M)
    SHOTS.mkdir(parents=True, exist_ok=True)
    # put the MH head on the AI head (eyes centre) for the overlay
    eye_ai = (L_ai["eye_l"] + L_ai["eye_r"]) / 2
    eye_mh = (L_mh["eye_l"] + L_mh["eye_r"]) / 2
    d = eye_ai - eye_mh
    body.location = Vector(d)
    info = {"ai": {k: np.round(v, 4).tolist() for k, v in L_ai.items() if isinstance(v, np.ndarray)},
            "mh": {k: np.round(v, 4).tolist() for k, v in L_mh.items()}}
    (SHOTS / f"{name}_landmarks.json").write_text(json.dumps(info, indent=1))
    c = Vector(eye_ai) + Vector((0, 0, -0.035))
    for view in ("front", "side"):
        ortho_render(SHOTS / f"{name}_ai_{view}.png", c, view, 0.28, [ai], "texture")
        ortho_render(SHOTS / f"{name}_mh_{view}.png", c, view, 0.28, [body], "solid")
    log("align renders written", SHOTS)


# ------------------------------------------------------------------ game skeleton mapping
SIDES = (("l", "L"), ("r", "R"))
FINGER_NAMES = ["thumb", "index", "middle", "ring", "pinky"]


def body_bone_map():
    """game body bone -> MakeHuman bones whose weights it receives."""
    m = {"pelvis": ["root", "pelvis.L", "pelvis.R", "spine05"], "spine_01": ["spine04"], "spine_02": ["spine03"],
         "spine_03": ["spine02", "spine01", "breast.L", "breast.R"], "neck_01": ["neck01", "neck02", "neck03"],
         "head": ["head"]}
    for s, S in SIDES:
        m[f"clavicle_{s}"] = [f"clavicle.{S}", f"shoulder01.{S}"]
        m[f"upperarm_{s}"] = [f"upperarm01.{S}", f"upperarm02.{S}"]
        m[f"lowerarm_{s}"] = [f"lowerarm01.{S}", f"lowerarm02.{S}"]
        m[f"hand_{s}"] = [f"wrist.{S}"] + [f"metacarpal{i}.{S}" for i in range(1, 5)]
        for fi, fname in enumerate(FINGER_NAMES):
            for k in range(1, 4):
                m[f"{fname}_0{k}_{s}"] = [f"finger{fi + 1}-{k}.{S}"]
        m[f"thigh_{s}"] = [f"upperleg01.{S}", f"upperleg02.{S}"]
        m[f"calf_{s}"] = [f"lowerleg01.{S}", f"lowerleg02.{S}"]
        m[f"foot_{s}"] = [f"foot.{S}"]
        m[f"ball_{s}"] = [f"toe{t}-{k}.{S}" for t in range(1, 6) for k in range(1, 4)]
    return m


FACE_PREFIX = ("eye.", "jaw", "levator", "oculi", "orbicularis", "oris", "risorius", "special", "temporalis", "tongue")


def is_face_bone(b):
    return b.startswith(FACE_PREFIX)


def merged_weights(skel: mh.Skeleton, n_verts: int):
    """(n_verts, n_bones) dense weights over game bones (body merged + MH face bones), normalised."""
    bm = body_bone_map()
    mh_to_game = {mb: gb for gb, mbs in bm.items() for mb in mbs}
    face = [b for b in skel.order if is_face_bone(b)]
    names = list(bm.keys()) + face
    col = {n: i for i, n in enumerate(names)}
    W = np.zeros((n_verts, len(names)))
    for mb, lst in skel.weights.items():
        g = mh_to_game.get(mb, mb if is_face_bone(mb) else None)
        if g is None or g not in col:
            continue
        for vi, w in lst:
            if vi < n_verts:
                W[vi, col[g]] += w
    s = W.sum(1, keepdims=True)
    s[s == 0] = 1
    return names, W / s


# ------------------------------------------------------------------ fitting
def rot_between(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if c > 0 else -np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1 / (1 + c))


def chain_targets(M: MHChar, L_ai):
    """src/dst head-tail pairs for game body bones (GAME space)."""
    J = M.joint
    src, dst = {}, {}
    A = lambda k: np.array(L_ai[k])  # noqa: E731

    def pair(b, sh, st, dh, dt):
        src[b] = (np.array(sh), np.array(st))
        dst[b] = (np.array(dh), np.array(dt))
    pair("pelvis", J("spine05____head"), J("spine04____head"), A("pelvis"), A("spine_01"))
    pair("spine_01", J("spine04____head"), J("spine03____head"), A("spine_01"), A("spine_02"))
    pair("spine_02", J("spine03____head"), J("spine01____head"), A("spine_02"), A("spine_03"))
    pair("spine_03", J("spine01____head"), J("neck01____head"), A("spine_03"), A("neck"))
    pair("neck_01", J("neck01____head"), J("head____head"), A("neck"), A("head"))
    pair("head", J("head____head"), J("head____tail"), A("head"), A("head_top"))
    for s, S in SIDES:
        sh_src = J(f"upperarm01.{S}____head")
        pair(f"clavicle_{s}", J(f"clavicle.{S}____head"), sh_src,
             J(f"clavicle.{S}____head") + (A("neck") - J("neck01____head")), A(f"shoulder_{s}"))
        pair(f"upperarm_{s}", sh_src, J(f"lowerarm01.{S}____head"), A(f"shoulder_{s}"), A(f"elbow_{s}"))
        pair(f"lowerarm_{s}", J(f"lowerarm01.{S}____head"), J(f"wrist.{S}____head"), A(f"elbow_{s}"), A(f"wrist_{s}"))
        src_tip = J(f"finger3-3.{S}____tail")
        pair(f"hand_{s}", J(f"wrist.{S}____head"), src_tip, A(f"wrist_{s}"), A(f"fingertip_{s}"))
        pair(f"thigh_{s}", J(f"upperleg01.{S}____head"), J(f"lowerleg01.{S}____head"), A(f"hip_{s}"), A(f"knee_{s}"))
        pair(f"calf_{s}", J(f"lowerleg01.{S}____head"), J(f"foot.{S}____head"), A(f"knee_{s}"), A(f"ankle_{s}"))
        pair(f"foot_{s}", J(f"foot.{S}____head"), J(f"toe3-1.{S}____head"), A(f"ankle_{s}"), A(f"ball_{s}"))
        pair(f"ball_{s}", J(f"toe3-1.{S}____head"), J(f"toe3-3.{S}____tail"), A(f"ball_{s}"), A(f"toe_{s}"))
    return src, dst


def torso_center_y(V, z, half=0.012, xw=0.06):
    s = V[(np.abs(V[:, 2] - z) < half) & (np.abs(V[:, 0]) < xw)]
    if len(s) < 5:
        return None
    return 0.5 * (np.percentile(s[:, 1], 97) + np.percentile(s[:, 1], 3))


def lbs_fit(M: MHChar, L_ai, names, W, ai_co):
    """Skeleton-driven fit.
    torso/neck/head: translation only, following the AI torso centre line at each MH joint height
                     (the AI spine landmarks are heuristic; MH keeps its own spine proportions)
    limbs:           rotation onto the AI limb landmarks + clamped stretch along the bone
    fingers/face:    follow hand/head rigidly"""
    src, dst = chain_targets(M, L_ai)
    G = M.G
    body = G[:13380]
    torso = ["pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head"]
    xf = {}
    for b in torso:
        sh = src[b][0]
        zc = sh[2]
        ya, ym = torso_center_y(ai_co, zc), torso_center_y(body, zc)
        dy = (ya - ym) if (ya is not None and ym is not None) else 0.0
        xf[b] = (sh, sh + np.array([0.0, dy, 0.0]), np.eye(3))
    # neck/head: keep continuity with spine_03 (the face affine moves the head afterwards)
    for b in ("neck_01", "head"):
        sh = src[b][0]
        xf[b] = (sh, sh + (xf["spine_03"][1] - xf["spine_03"][0]) * 0.5 + (xf[b][1] - xf[b][0]) * 0.5, np.eye(3))

    def apply(b, p):
        sh, dh, A = xf[b]
        return (p - sh) @ A.T + dh
    for s_, _ in SIDES:
        chain = [(f"clavicle_{s_}", "spine_03"), (f"upperarm_{s_}", None), (f"lowerarm_{s_}", None),
                 (f"hand_{s_}", None), (f"thigh_{s_}", "pelvis"), (f"calf_{s_}", None), (f"foot_{s_}", None),
                 (f"ball_{s_}", None)]
        prev = None
        for b, par in chain:
            (sh, st), (dh, dt) = src[b], dst[b]
            if par is not None:
                prev = par
            # where the parent chain puts this bone's head
            base = apply(prev, sh)
            if b.startswith("clavicle"):
                # rotate the clavicle so its tail reaches the AI shoulder; no stretch beyond 10%
                d_dir = dt - base
                k = float(np.clip(np.linalg.norm(d_dir) / np.linalg.norm(st - sh), 0.9, 1.1))
            elif b.startswith(("foot", "ball")):
                d_dir = dt - dh
                k = 1.0
            else:
                d_dir = dt - dh
                k = float(np.clip(np.linalg.norm(dt - dh) / np.linalg.norm(st - sh), 0.88, 1.15))
            R = rot_between(st - sh, d_dir)
            u = (st - sh) / np.linalg.norm(st - sh)
            if b.startswith("hand_"):
                S = np.eye(3) * float(np.clip(k, 0.92, 1.08))
            else:
                S = np.eye(3) + (k - 1.0) * np.outer(u, u)
            xf[b] = (sh, base, R @ S)
            prev = b
    out = np.zeros_like(G)
    for j, n in enumerate(names):
        if n in xf:
            b = n
        elif n.startswith(tuple(FINGER_NAMES)):
            b = "hand_" + n[-1]
        else:
            b = "head"
        col = W[:, j]
        nz = col > 0
        if nz.any():
            out[nz] += col[nz, None] * apply(b, G[nz])
    none = W.sum(1) == 0
    out[none] = G[none]
    return out


def affine_fit(src, dst):
    X = np.hstack([src, np.ones((len(src), 1))])
    sol, *_ = np.linalg.lstsq(X, dst, rcond=None)
    return sol[:3].T, sol[3]


def rbf_compact(src, values, P, radius):
    """Wendland C2 compactly supported RBF interpolation of `values` at `src`, evaluated at P."""
    def phi(r):
        q = np.clip(1 - r / radius, 0, None)
        return q ** 4 * (4 * r / radius + 1)
    K = phi(np.linalg.norm(src[:, None] - src[None], axis=2))
    w = np.linalg.solve(K + 1e-9 * np.eye(len(src)), values)
    return phi(np.linalg.norm(P[:, None] - src[None], axis=2)) @ w


def face_points(marks, center, bvh, side_offset=None):
    """Convert mm measurements from the align renders into GAME-space 3-D points (raycast for depth)."""
    pts = {}
    c = np.array(center)
    for k, (u, v) in marks.items():
        if k.startswith("side_"):
            pts[k] = np.array([c[0], c[1] + u / 1000.0, c[2] + v / 1000.0])
            continue
        x, z = c[0] - u / 1000.0, c[2] + v / 1000.0
        hit = bvh.ray_cast(Vector((x, c[1] + 0.6, z)), Vector((0, -1, 0)), 1.2)
        if hit[0] is None:
            raise RuntimeError(f"face mark {k} missed the surface")
        pts[k] = np.array(hit[0])
    return pts


def build_bvh(verts, faces):
    return BVHTree.FromPolygons([tuple(v) for v in verts], [tuple(f) for f in faces], epsilon=0.0)


def vertex_normals(V, faces):
    N = np.zeros_like(V)
    for f in faces:
        p = V[f]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if len(f) == 4:
            n = n + np.cross(p[2] - p[0], p[3] - p[0])
        N[f] += n
    ln = np.linalg.norm(N, axis=1, keepdims=True)
    ln[ln == 0] = 1
    return N / ln


def graph_laplacian(n, faces):
    import scipy.sparse as sp
    rows, cols = [], []
    for f in faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            rows += [a, b]
            cols += [b, a]
    A = sp.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    A.data[:] = 1.0
    D = sp.diags(np.asarray(A.sum(1)).ravel())
    return (D - A).tocsr()


def fit_regions(M: MHChar, names, W, G, face):
    """Per-vertex surface-fit weight (0 = keep MakeHuman shape) and max snap distance for body verts."""
    n = 13380
    col = {nm: i for i, nm in enumerate(names)}
    Wb = W[:n]

    def wsum(pred):
        idx = [i for nm, i in col.items() if pred(nm)]
        return Wb[:, idx].sum(1)
    hand = wsum(lambda b: b.startswith(("hand_",) + tuple(FINGER_NAMES)))
    lids = wsum(lambda b: b.startswith(("orbicularis", "eye.")))
    lips = wsum(lambda b: b.startswith(("oris", "risorius")))
    headw = wsum(lambda b: b == "head" or is_face_bone(b))
    nose_wing = wsum(lambda b: b.startswith("levator06"))
    V = G[:n]
    w = np.ones(n)
    w *= 1 - np.clip(hand * 2.0, 0, 1)
    w *= 1 - np.clip((lids - 0.15) * 3.0, 0, 1)
    w *= 1 - np.clip((lips - 0.35) * 3.0, 0, 1)
    w *= 1 - np.clip((nose_wing - 0.15) * 3.0, 0, 1)      # alar folds fold over when snapped
    eye_z = (face["eye_l"][2] + face["eye_r"][2]) / 2
    mouth_z = (face["lip_up"][2] + face["lip_lo"][2]) / 2
    lip_y = max(face["lip_up"][1], face["lip_lo"][1])
    mw = abs(face["mouth_l"][0] - face["mouth_r"][0]) / 2
    inner = M.mouth_verts.copy()
    w[inner] = 0
    ear_y = face["subnasale"][1] - 0.085
    hairline_z = eye_z + 0.036
    scalp = (headw > 0.5) & ((V[:, 2] > hairline_z) | ((V[:, 1] < ear_y) & (V[:, 2] > mouth_z - 0.01)))
    ears = (headw > 0.5) & (np.abs(V[:, 0]) > 0.058) & (V[:, 2] > eye_z - 0.055) & (V[:, 2] < eye_z + 0.02) & \
           (V[:, 1] < ear_y + 0.035) & (V[:, 1] > ear_y - 0.035)
    w[ears] = 0
    w[scalp] *= 0.7
    dmax = np.where(headw > 0.5, 0.02, 0.06)
    arm = wsum(lambda b: b.startswith(("upperarm", "lowerarm")))
    dmax = np.where(arm > 0.5, 0.035, dmax)
    torso = wsum(lambda b: b.startswith(("spine", "pelvis", "clavicle")))
    dmax = np.where(torso > 0.5, 0.10, dmax)
    regions = {"hand": hand > 0.5, "lids": lids > 0.33, "lips": lips > 0.4, "mouth_inner": inner,
               "scalp": scalp, "ears": ears, "head": headw > 0.5}
    return w, dmax, regions


def surface_fit(V, faces, w0, dmax, ai_bvh, lam=1.5, hair=None, scalp=None, hair_thick=0.01):
    """Constrained smooth displacement field:  min sum w|F-D|^2 + lam * sum_edges |Fi-Fj|^2."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as spla
    n = len(V)
    N = vertex_normals(V, faces)
    D = np.zeros_like(V)
    w = w0.copy()
    for i in range(n):
        if w[i] <= 0:
            continue
        p = Vector(V[i])
        nv = Vector(N[i])
        best = None
        want_hair = scalp is not None and scalp[i]
        lim = 0.05 if want_hair else dmax[i]

        def ok(fidx):
            if hair is None:
                return True
            return bool(hair[fidx]) == want_hair or (want_hair and not hair[fidx] and False)
        for sgn in (1, -1):
            hit = ai_bvh.ray_cast(p, nv * sgn, lim)
            if hit[0] is not None and hit[1].dot(nv) > 0.0 and ok(hit[2]):
                if best is None or hit[3] < best[1]:
                    best = (np.array(hit[0]), hit[3])
        if best is None and not want_hair:
            loc, nrm, fi, dist = ai_bvh.find_nearest(p, lim)
            if loc is not None and nrm.dot(nv) > 0.0 and ok(fi):
                best = (np.array(loc), dist)
        if best is None:
            w[i] = 0
            continue
        tgt = best[0] - (N[i] * hair_thick if want_hair else 0.0)
        D[i] = tgt - V[i]
    L = graph_laplacian(n, faces)
    A = (sp.diags(w) + lam * L).tocsc()
    # tiny regularisation keeps the system definite where w == 0 in disconnected bits
    A = A + sp.identity(n) * 1e-8
    solve = spla.factorized(A)
    F = np.column_stack([solve(w * D[:, k]) for k in range(3)])
    return F, w


def quad_normals(V, F):
    p0, p1, p2, p3 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]], V[F[:, 3]]
    n = np.cross(p1 - p0, p2 - p0) + np.cross(p2 - p0, p3 - p0)
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)


def unfold(V, faces, V_ref, iters=240, thresh=0.25):
    """Relax vertices of faces whose orientation flipped (vs V_ref) until none remain."""
    F = np.array(faces)
    ref = quad_normals(V_ref, F)
    nb = vert_adjacency(len(V), faces)
    V = V.copy()
    bad = []
    for it in range(iters):
        bad = np.where((quad_normals(V, F) * ref).sum(1) < thresh)[0]
        if len(bad) == 0:
            break
        vs = set(F[bad].ravel().tolist())
        ring = set()
        for v in vs:
            ring.update(nb[v].tolist())
        idx = np.array(sorted(vs | ring))
        if it % 30 == 29:
            # fallback: stubborn folds go back to the pre-snap shape, carried by the ring's mean displacement
            core = np.array(sorted(vs))
            outer = np.array(sorted(ring - vs)) if len(ring - vs) else core
            disp = (V[outer] - V_ref[outer]).mean(0)
            V[core] = V_ref[core] + disp
            continue
        avg = np.array([V[nb[i]].mean(0) for i in idx])
        V[idx] = 0.4 * V[idx] + 0.6 * avg
    return V, len(bad), it


def propagate(G_old, G_new_body, extra_idx, k=6):
    """Move non-body vertices (helpers) with the displacement of their nearest body vertices."""
    from scipy.spatial import cKDTree
    body = G_old[:13380]
    disp = G_new_body - body
    tree = cKDTree(body)
    d, nn = tree.query(G_old[extra_idx], k=k)
    wts = 1.0 / np.maximum(d, 1e-4)
    wts /= wts.sum(1, keepdims=True)
    return G_old[extra_idx] + (disp[nn] * wts[..., None]).sum(1)


def stage_fit(name, cfg):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ai, L_ai = load_ai(cfg)
    M = MHChar(cfg)
    names, W = merged_weights(M.skel, len(M.G))
    G0 = M.G.copy()
    L_mh0 = landmarks_mh(M)
    eye_ai = (L_ai["eye_l"] + L_ai["eye_r"]) / 2
    eye_mh = (L_mh0["eye_l"] + L_mh0["eye_r"]) / 2
    d_align = eye_ai - eye_mh
    center = eye_ai + np.array([0, 0, -0.035])
    ai_faces = [tuple(p.vertices) for p in ai.data.polygons]
    ai_bvh = build_bvh(co_array(ai), ai_faces)
    # MH marks: measured on the aligned (translated) MH body + eye proxies
    eyes_mh, _ = mh.fit_mhclo(mh.MH_DIR / "high-poly.mhclo", M.V_mh)
    eV, _, eF, _ = mh.load_obj_simple(mh.MH_DIR / "high-poly.obj")
    eyes_g = M.mh_to_game(eyes_mh)
    mh_verts = np.vstack([G0[:13380], eyes_g]) + d_align
    mh_faces = M.body_faces + [[i + 13380 for i in f] for f in eF]
    mh_bvh = build_bvh(mh_verts, mh_faces)
    fm = cfg["face_marks"]
    P_ai = face_points(fm["ai"], center, ai_bvh)
    P_mh = {k: v - d_align for k, v in face_points(fm["mh"], center, mh_bvh).items()}
    log("face marks:", {k: np.round(P_ai[k] - P_mh[k], 4).tolist() for k in P_ai})

    # 1. skeleton-driven fit
    G1 = lbs_fit(M, L_ai, names, W, co_array(ai))
    log("LBS fit done")
    # carry MH marks through the LBS displacement (nearest vertices)
    from scipy.spatial import cKDTree
    tree = cKDTree(G0[:13380])
    keys = list(P_ai)
    src = []
    for k in keys:
        dd, nn = tree.query(P_mh[k], k=4)
        wt = 1 / np.maximum(dd, 1e-4)
        src.append(P_mh[k] + ((G1[nn] - G0[nn]) * (wt / wt.sum())[:, None]).sum(0))
    src = np.array(src)
    dst = np.array([P_ai[k] for k in keys])
    col = {nm: i for i, nm in enumerate(names)}
    headw = W[:, [i for nm, i in col.items() if nm == "head" or is_face_bone(nm)]].sum(1) + 0.5 * W[:, col["neck_01"]]
    headw = np.clip(headw, 0, 1)
    A, t = affine_fit(src, dst)
    sv = np.linalg.svd(A, compute_uv=False)
    log("head affine singular values:", np.round(sv, 3).tolist(), "t:", np.round(t, 4).tolist())
    src_a = src @ A.T + t
    G1a = G1 @ A.T + t
    resid = dst - src_a
    warped = G1a + rbf_compact(src_a, resid, G1a, radius=0.045)
    G2 = G1 + headw[:, None] * (warped - G1)
    chk = src_a + rbf_compact(src_a, resid, src_a, radius=0.045)
    log("head warp: affine residual (mm)", np.round(np.linalg.norm(resid, axis=1) * 1000, 1).tolist(),
        "after rbf", np.round(np.linalg.norm(chk - dst, axis=1).max() * 1000, 2))
    # 2. surface fit (body vertices)
    face2 = {k: P_ai[k] for k in P_ai}
    wfit, dmax, regions = fit_regions(M, names, W, G2, face2)
    hair = ai_hair_faces(ai, cfg.get("hair_lum", 0.10))
    log(f"AI hair polygons: {int(hair.sum())}/{len(hair)}")
    F, wused = surface_fit(G2[:13380], M.body_faces, wfit, dmax, ai_bvh, hair=hair, scalp=regions["scalp"],
                           hair_thick=cfg.get("hair_thickness", 0.01))
    body3 = G2[:13380] + F
    flips0 = int(((quad_normals(body3, np.array(M.body_faces)) *
                   quad_normals(G2[:13380], np.array(M.body_faces))).sum(1) < 0).sum())
    body3, left, its = unfold(body3, M.body_faces, G2[:13380])
    log(f"unfold: {flips0} flipped faces -> {left} after {its} relaxation passes")
    extra = np.arange(13380, len(G2))
    G3 = G2.copy()
    G3[:13380] = body3
    G3[13380:] = propagate(G2, body3, extra)
    log(f"surface fit: snapped {int((wused > 0).sum())}/{13380} verts, mean |F| {np.linalg.norm(F, axis=1).mean() * 1000:.1f} mm")
    cache = ROOT / "content" / "_cache" / f"{name}_fit.npz"
    np.savez_compressed(cache, G0=G0, G1=G1, G2=G2, G3=G3, wfit=wfit, wused=wused,
                        **{f"region_{k}": v for k, v in regions.items()},
                        names=np.array(names), W=W.astype(np.float32), d_align=d_align, center=center)
    # preview renders: fitted MH vs AI
    body = mesh_object("mh_fit", body3, M.body_faces)
    SHOTS.mkdir(parents=True, exist_ok=True)
    for view in ("front", "side"):
        ortho_render(SHOTS / f"{name}_fit_{view}.png", center, view, 0.28, [body], "solid")
        ortho_render(SHOTS / f"{name}_fitbody_{view}.png", Vector((0, 0, cfg["height"] / 2)), view,
                     cfg["height"] * 1.1, [body], "solid")
        ortho_render(SHOTS / f"{name}_aibody_{view}.png", Vector((0, 0, cfg["height"] / 2)), view,
                     cfg["height"] * 1.1, [ai], "texture")
    # debug: snapped vertices in red
    ca = body.data.color_attributes.new("snap", "FLOAT_COLOR", "POINT")
    cols = np.zeros((13380, 4))
    cols[:, 3] = 1
    cols[:, 0] = np.clip(wused, 0, 1)
    cols[:, 1] = cols[:, 2] = 0.35 * (1 - np.clip(wused, 0, 1)) + 0.1
    ca.data.foreach_set("color", cols.ravel())
    sc = bpy.context.scene
    ortho_render(SHOTS / f"{name}_snap_front.png", center, "front", 0.28, [body], "solid")
    ortho_render(SHOTS / f"{name}_snapbody_front.png", Vector((0, 0, cfg["height"] / 2)), "front",
                 cfg["height"] * 1.1, [body], "solid")
    ortho_render(SHOTS / f"{name}_snapbody_side.png", Vector((0, 0, cfg["height"] / 2)), "side",
                 cfg["height"] * 1.1, [body], "solid")
    log("fit stage done ->", cache)


# ------------------------------------------------------------------ texture bake
TEX_DIR = ROOT / "content" / "_cache" / "human_tex"


def load_fit(name):
    d = np.load(ROOT / "content" / "_cache" / f"{name}_fit.npz", allow_pickle=False)
    return {k: d[k] for k in d.files}


def build_fitted_body(M: MHChar, fit):
    """Body mesh from the fitted vertices with two materials (head / body) and a single UV map:
    body faces keep the MakeHuman UVs, head faces get their own 0..1 island layout (dedicated head texture)."""
    G3 = fit["G3"]
    names = list(fit["names"])
    W = fit["W"]
    col = {nm: i for i, nm in enumerate(names)}
    headw = W[:13380, [i for nm, i in col.items() if nm == "head" or is_face_bone(nm)]].sum(1) + \
        0.4 * W[:13380, col["neck_01"]]
    uvs = [[M.base.VT[t] for t in fu] for fu in M.body_fuv]
    ob = mesh_object("body", G3[:13380], M.body_faces, uvs)
    me = ob.data
    head_face = np.array([headw[f].min() > 0.55 for f in M.body_faces])
    for nm in ("skin_head", "skin_body"):
        mat = bpy.data.materials.get(nm) or bpy.data.materials.new(nm)
        mat.use_nodes = True
        me.materials.append(mat)
    me.polygons.foreach_set("material_index", (~head_face).astype(np.int32))
    # head faces: their MakeHuman UV islands (head, ears, mouth interior) repacked into the head texture
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    starts = np.empty(len(me.polygons), dtype=np.int64)
    me.polygons.foreach_get("loop_start", starts)
    hf = np.where(head_face)[0]
    # union-find over MakeHuman uv indices -> islands
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for fi in hf:
        t = M.body_fuv[fi]
        for k in t[1:]:
            ra, rb = find(t[0]), find(k)
            if ra != rb:
                parent[ra] = rb
    islands = {}
    for fi in hf:
        islands.setdefault(find(M.body_fuv[fi][0]), []).append(fi)
    isl = []
    for faces_ in islands.values():
        loops = np.concatenate([np.arange(starts[f], starts[f] + len(M.body_faces[f])) for f in faces_])
        lo, hi = uv[loops].min(0), uv[loops].max(0)
        isl.append((loops, lo, hi))
    isl.sort(key=lambda x: -np.prod(x[2] - x[1]))
    main = isl[0]
    mw, mh_ = main[2] - main[1]
    if getattr(M, "head_uv_rotate", False) and mh_ > mw:
        # Category 1.2: the main head island is taller than wide -> rotate it 90 degrees so it fills the
        # texture width (about twice the texel density of the Category 1.1 layout)
        loops = main[0]
        c_ = uv[loops] - main[1]
        uv[loops] = np.stack([mh_ - c_[:, 1], c_[:, 0]], 1) + main[1]
        mw, mh_ = mh_, mw
    s_main = min(0.98 / mw, 0.80 / mh_)
    uv[main[0]] = (uv[main[0]] - main[1]) * s_main + np.array([0.01, 0.01])
    # small islands in a shelf along the top band
    x = 0.01
    band = 0.98 - (0.01 + mh_ * s_main) - 0.01
    for loops, lo, hi in isl[1:]:
        w_, h_ = hi - lo
        sc_ = min(s_main, band / max(h_, 1e-6))
        if x + w_ * sc_ > 0.99:
            sc_ = max((0.99 - x) / w_, 0.0)
        uv[loops] = (uv[loops] - lo) * sc_ + np.array([x, 0.99 - h_ * sc_])
        x += w_ * sc_ + 0.01
    me.uv_layers.active.data.foreach_set("uv", uv.ravel())
    log(f"head UV: {len(isl)} islands, main scale {s_main:.2f}")
    return ob, head_face, headw


def bake_from_ai(name, cfg, ob, ai, size_head=2048, size_body=2048, cage=0.008, dist=0.03, tag="raw"):
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 4
    sc.render.bake.use_selected_to_active = True
    sc.render.bake.cage_extrusion = cage
    sc.render.bake.max_ray_distance = dist
    sc.render.bake.margin = 8
    sc.render.bake.use_pass_direct = False
    sc.render.bake.use_pass_indirect = False
    sc.render.bake.use_pass_color = True
    imgs = {}
    for mat, size in ((ob.data.materials[0], size_head), (ob.data.materials[1], size_body)):
        img = bpy.data.images.new(f"{name}_{mat.name}_{tag}", size, size, alpha=False)
        img.colorspace_settings.name = "sRGB"
        nt = mat.node_tree
        node = nt.nodes.get("bake_target") or nt.nodes.new("ShaderNodeTexImage")
        node.name = "bake_target"
        node.image = img
        nt.nodes.active = node
        imgs[mat.name] = img
    for o in sc.objects:
        o.select_set(False)
    ai.select_set(True)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    t = time.time()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_clear=True)
    log(f"bake done in {time.time() - t:.1f}s")
    out = {}
    for k, img in imgs.items():
        p = TEX_DIR / f"{name}_{k}_{tag}.png"
        img.filepath_raw = str(p)
        img.file_format = "PNG"
        img.save()
        out[k] = p
    return out


def uv_face_polys(ob, size, faces_sel):
    me = ob.data
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    out = []
    for fi in faces_sel:
        poly = me.polygons[int(fi)]
        pts = uv[poly.loop_start:poly.loop_start + poly.loop_total]
        out.append(np.stack([pts[:, 0] * size, (1 - pts[:, 1]) * size], 1).astype(np.int32))
    return out


def pushpull_pad(img, mask):
    """Fill everything outside `mask` with colours pulled from the nearest islands (mip-safe padding)."""
    import cv2
    imgs = [img.astype(np.float32) * (mask[..., None] > 0)]
    ws = [(mask > 0).astype(np.float32)]
    while min(imgs[-1].shape[:2]) > 4:
        c = cv2.resize(imgs[-1], (imgs[-1].shape[1] // 2, imgs[-1].shape[0] // 2), interpolation=cv2.INTER_AREA)
        w = cv2.resize(ws[-1], (ws[-1].shape[1] // 2, ws[-1].shape[0] // 2), interpolation=cv2.INTER_AREA)
        imgs.append(c)
        ws.append(w)
    # normalise each level, then fill from coarse to fine
    norm = [im / np.maximum(w[..., None], 1e-6) for im, w in zip(imgs, ws)]
    filled = norm[-1]
    for lvl in range(len(norm) - 2, -1, -1):
        up = cv2.resize(filled, (norm[lvl].shape[1], norm[lvl].shape[0]), interpolation=cv2.INTER_LINEAR)
        w = np.clip(ws[lvl], 0, 1)[..., None]
        filled = norm[lvl] * w + up * (1 - w)
    out = np.where(mask[..., None] > 0, img.astype(np.float32), filled)
    return np.clip(out, 0, 255).astype(np.uint8)


def postprocess_textures(name, cfg, ob, M, fit, tight, wide):
    """Composite bake passes, fill misses, repaint eyelid rims and the mouth interior."""
    import cv2
    names = list(fit["names"])
    W = fit["W"][:13380]
    col = {nm: i for i, nm in enumerate(names)}
    lids = W[:, [i for nm, i in col.items() if nm.startswith(("orbicularis", "eye."))]].sum(1)
    inner = fit["region_mouth_inner"]
    mats = np.empty(len(ob.data.polygons), dtype=np.int32)
    ob.data.polygons.foreach_get("material_index", mats)
    finals = {}
    for mi, key in enumerate(("skin_head", "skin_body")):
        a = cv2.imread(str(tight[key]))
        b = cv2.imread(str(wide[key]))
        size = a.shape[0]
        sel = np.where(mats == mi)[0]
        island = np.zeros(a.shape[:2], np.uint8)
        polys = uv_face_polys(ob, size, sel)
        cv2.fillPoly(island, polys, 255)
        island = cv2.dilate(island, np.ones((5, 5), np.uint8))
        miss_a = a.sum(2) < 4
        img = np.where(miss_a[..., None], b, a)
        miss = (img.sum(2) < 4) & (island > 0)
        # eyelid rims (painted eyeballs of the source) and the mouth interior
        rim = np.zeros_like(island)
        lid_faces = [i for k, i in enumerate(sel) if lids[M.body_faces[i]].min() > 0.55]
        if lid_faces:
            cv2.fillPoly(rim, uv_face_polys(ob, size, lid_faces), 255)
        mouth = np.zeros_like(island)
        mouth_faces = [i for i in sel if M.mouth_faces[i]]
        if mouth_faces:
            cv2.fillPoly(mouth, uv_face_polys(ob, size, mouth_faces), 255)
        img[mouth > 0] = (38, 30, 92)       # BGR: dark red mouth interior
        if mi == 0:
            # eyelids are their own MakeHuman UV islands (x < 0.17); the source bake there holds the AI's
            # painted eyes/lashes -> repaint with the periorbital skin tone (lid shading comes from geometry)
            VT = M.base.VT
            lid_isl = [i for i in sel if np.all(VT[np.array(M.body_fuv[i])][:, 0] < 0.17)]
            peri = [i for i in sel if 0.12 < lids[M.body_faces[i]].mean() < 0.45 and i not in set(lid_isl)]
            if lid_isl and peri:
                pm = np.zeros_like(island)
                cv2.fillPoly(pm, uv_face_polys(ob, size, peri), 255)
                tone = np.median(img[(pm > 0) & ~miss], 0)
                lm = np.zeros_like(island)
                cv2.fillPoly(lm, uv_face_polys(ob, size, lid_isl), 255)
                lm = cv2.dilate(lm, np.ones((9, 9), np.uint8))
                rng_ = np.random.default_rng(3)
                noise = cv2.GaussianBlur(rng_.normal(0, 6, img.shape[:2]).astype(np.float32), (0, 0), 3)
                fill = np.clip(tone[None, None, :] + noise[..., None], 0, 255).astype(np.uint8)
                img[lm > 0] = fill[lm > 0]
                log(f"eyelid islands repainted with periorbital tone {tone.astype(int).tolist()}")
        if cfg.get("ear_fill") and mi == 0:
            ears = np.zeros_like(island)
            ear_v = fit["region_ears"]
            ear_faces = [i for i in sel if ear_v[M.body_faces[i]].all()]
            if ear_faces:
                cv2.fillPoly(ears, uv_face_polys(ob, size, ear_faces), 255)
                skin_sel = (island > 0) & (ears == 0) & (mouth == 0) & (rim == 0) & ~miss
                face_px = img[skin_sel]
                lum = face_px.sum(1)
                med = np.median(face_px[(lum > np.percentile(lum, 40)) & (lum < np.percentile(lum, 80))], 0)
                shade = cv2.GaussianBlur(img, (0, 0), 6).astype(np.float32)
                shade = shade.sum(2, keepdims=True) / max(1.0, float(shade[ears > 0].sum(1).mean()))
                ear_col = np.clip(med[None, None] * (0.75 + 0.25 * shade), 0, 255).astype(np.uint8)
                img[ears > 0] = ear_col[ears > 0]
        if mi == 1:
            # hands: the source had fused mitten hands with painted stripes -> forearm skin tone
            hand_v = fit["region_hand"]
            col_ = {nm: i for i, nm in enumerate(names)}
            fore = W[:, col_["lowerarm_l"]] + W[:, col_["lowerarm_r"]]
            hand_f = [i for i in sel if hand_v[M.body_faces[i]].all()]
            fore_f = [i for i in sel if fore[M.body_faces[i]].min() > 0.7 and not hand_v[M.body_faces[i]].any()]
            if hand_f and fore_f:
                fm = np.zeros_like(island)
                cv2.fillPoly(fm, uv_face_polys(ob, size, fore_f), 255)
                px = img[(fm > 0) & ~miss].astype(np.float32)
                lum = px.sum(1)
                sat = px.max(1) - px.min(1)
                skin = px[(lum > np.percentile(lum, 35)) & (lum < np.percentile(lum, 90)) & (sat < np.percentile(sat, 70))]
                tone = np.median(skin, 0)
                hm = np.zeros_like(island)
                cv2.fillPoly(hm, uv_face_polys(ob, size, hand_f), 255)
                hm = cv2.dilate(hm, np.ones((7, 7), np.uint8))
                rng_ = np.random.default_rng(5)
                nz = cv2.GaussianBlur(rng_.normal(0, 7, img.shape[:2]).astype(np.float32), (0, 0), 2.5)
                fill = np.clip(tone[None, None, :] * (1 + nz[..., None] / 120.0), 0, 255).astype(np.uint8)
                img[hm > 0] = fill[hm > 0]
                miss = miss & (hm == 0)
                log(f"hands repainted with forearm tone {tone.astype(int).tolist()} ({len(hand_f)} faces)")
        holes = ((miss | (rim > 0)) & (mouth == 0)).astype(np.uint8) * 255
        img = cv2.inpaint(img, holes, 6, cv2.INPAINT_TELEA)
        # pad outside the islands so mip-mapping does not bleed black into small islands
        core = np.zeros_like(island)
        cv2.fillPoly(core, polys, 255)
        img = pushpull_pad(img, core)
        p = TEX_DIR / f"{name}_{key}.png"
        cv2.imwrite(str(p), img)
        finals[key] = p
        log(f"{key}: filled {int(miss.sum())} missed px, {int((rim > 0).sum())} lid-rim px, {len(mouth_faces)} mouth faces")
    return finals


def stage_bake(name, cfg):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ai, L_ai = load_ai(cfg)
    M = MHChar(cfg)
    fit = load_fit(name)
    ob, head_face, headw = build_fitted_body(M, fit)
    # bake source without the hair blades (they would occlude the face/scalp; hair gets its own mesh)
    hair = ai_hair_faces(ai, cfg.get("hair_lum", 0.10))
    bm = bmesh.new()
    bm.from_mesh(ai.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.where(hair)[0]], context="FACES")
    bm.to_mesh(ai.data)
    bm.free()
    paths = bake_from_ai(name, cfg, ob, ai)
    wide = bake_from_ai(name, cfg, ob, ai, cage=0.03, dist=0.09, tag="wide")
    finals = postprocess_textures(name, cfg, ob, M, fit, paths, wide)
    # keep the head UVs for later stages
    uv = np.empty(len(ob.data.loops) * 2, dtype=np.float32)
    ob.data.uv_layers.active.data.foreach_get("uv", uv)
    np.savez_compressed(TEX_DIR / f"{name}_uv.npz", uv=uv.reshape(-1, 2), head_face=head_face)
    # UV layout preview of the head island packing
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1024, 1024))
    dr = ImageDraw.Draw(im)
    uvr = uv.reshape(-1, 2)
    for poly in ob.data.polygons:
        if poly.material_index == 0:
            pts = [(float(uvr[li][0]) * 1023, (1 - float(uvr[li][1])) * 1023) for li in poly.loop_indices]
            dr.polygon(pts, outline=(0, 255, 0))
    im.save(TEX_DIR / f"{name}_head_uv.png")
    for mat in ob.data.materials:
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        tex = nt.nodes["bake_target"]
        tex.image = bpy.data.images.load(str(finals[mat.name]))
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    ai.hide_render = True
    c = np.array(fit["center"])
    ortho_render(SHOTS / f"{name}_bake_face.png", Vector(c), "front", 0.28, [ob], "texture")
    ortho_render(SHOTS / f"{name}_bake_body.png", Vector((0, 0, cfg["height"] / 2)), "front", cfg["height"] * 1.1,
                 [ob], "texture")
    log("bake stage done", {k: str(v) for k, v in paths.items()})


# ------------------------------------------------------------------ assembly: rig, parts, clips, export
FPS = 30


def finger_flex_axis(J, chain):
    """Unit axis about which a positive rotation bends the finger chain further (toward the palm)."""
    a, b, c = (np.array(J(x)) for x in chain)
    n = np.cross(b - a, c - b)
    ln = np.linalg.norm(n)
    return n / ln if ln > 1e-7 else None


def seat_eyeball(c, r, bvh, gap=0.0007):
    """Move the eyeball along +Y so its surface meets the lids around the opening.

    Rays from the eye centre in a ring 14-34 deg off the forward axis hit the inner lid lining; the
    centre offset d is chosen so the sphere surface lies `gap` behind the median hit in those directions
    (otherwise the inward-facing lid lining shows as dark crescents)."""
    c = Vector(c)
    hits = []
    for th in np.radians([14, 20, 26, 32]):
        for ph in np.radians(np.arange(0, 360, 15)):
            u = Vector((math.sin(th) * math.cos(ph), math.cos(th), math.sin(th) * math.sin(ph)))
            h = bvh.ray_cast(c, u, 0.05)
            if h[0] is not None:
                hits.append((th, h[3]))
    if len(hits) < 8:
        return np.array(c), 0.0
    best, err = 0.0, 1e9
    for d in np.linspace(-0.004, 0.009, 131):
        surf = [d * math.cos(th) + math.sqrt(max(r * r - (d * math.sin(th)) ** 2, 0)) for th, _ in hits]
        e = float(np.median([dist - gap - sf for (th, dist), sf in zip(hits, surf)]))
        if abs(e) < err:
            best, err = d, abs(e)
    best = float(np.clip(best, -0.0015, 0.0015))
    return np.array(c + Vector((0, best, 0))), best


def build_game_rig(M: MHChar, G, H, look_bones=False, pivots=None):
    """pivots: {bone: head position} overrides (bone moved rigidly, direction and length kept)."""
    J = lambda n: M.joint(n, G)  # noqa: E731
    arm = bpy.data.armatures.new("rig")
    rig = bpy.data.objects.new("rig", arm)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    fwd, up = Vector((0, 1, 0)), Vector((0, 0, 1))

    def bone(name, head, tail, parent=None, connect=False, roll_to=fwd, z_axis=None, deform=True):
        b = eb.new(name)
        h, t = Vector(head), Vector(tail)
        if (t - h).length < 1e-4:
            t = h + Vector((0, 0.004, 0))
        b.head, b.tail = h, t
        if parent:
            b.parent = eb[parent]
            b.use_connect = connect and (eb[parent].tail - h).length < 1e-5
        if z_axis is not None:
            b.align_roll(Vector(z_axis))
        else:
            axis = (b.tail - b.head).normalized()
            ref = roll_to if abs(axis.dot(roll_to)) < 0.9 else up
            b.align_roll(ref)
        b.use_deform = deform
        return b

    bone("root", (0, 0, 0), (0, 0.25 * H * 0.4, 0), roll_to=up)
    bone("pelvis", J("spine05____head"), J("spine04____head"), "root")
    bone("spine_01", J("spine04____head"), J("spine03____head"), "pelvis", True)
    bone("spine_02", J("spine03____head"), J("spine01____head"), "spine_01", True)
    bone("spine_03", J("spine01____head"), J("neck01____head"), "spine_02", True)
    if look_bones:
        # Category 1.2: runtime look-at joints (no skin weights, never keyed by clips).  The game rotates
        # them on top of the animation (game/characters/head.py) so the head/neck can track a target.
        n0, h0 = J("neck01____head"), J("head____head")
        bone("neck_look", n0, n0 + np.array([0, 0, 0.02]), "spine_03", roll_to=fwd)
        bone("neck_01", n0, h0, "neck_look")
        bone("head_look", h0, h0 + np.array([0, 0, 0.02]), "neck_01", roll_to=fwd)
        bone("head", h0, J("head____tail"), "head_look")
    else:
        bone("neck_01", J("neck01____head"), J("head____head"), "spine_03", True)
        bone("head", J("head____head"), J("head____tail"), "neck_01", True)
    for s, S in SIDES:
        sign = -1 if s == "l" else 1
        bone(f"clavicle_{s}", J(f"clavicle.{S}____head"), J(f"upperarm01.{S}____head"), "spine_03")
        bone(f"upperarm_{s}", J(f"upperarm01.{S}____head"), J(f"lowerarm01.{S}____head"), f"clavicle_{s}", True)
        bone(f"lowerarm_{s}", J(f"lowerarm01.{S}____head"), J(f"wrist.{S}____head"), f"upperarm_{s}", True)
        bone(f"hand_{s}", J(f"wrist.{S}____head"), J(f"finger3-1.{S}____head"), f"lowerarm_{s}", True)
        # four fingers share an averaged flexion axis (robust); the thumb uses its own plane
        axes = [finger_flex_axis(J, (f"finger{i}-1.{S}____head", f"finger{i}-2.{S}____head",
                                     f"finger{i}-3.{S}____tail")) for i in range(2, 6)]
        axes = [a for a in axes if a is not None]
        fax = np.mean(axes, 0)
        fax /= np.linalg.norm(fax)
        tax = finger_flex_axis(J, (f"finger1-1.{S}____head", f"finger1-2.{S}____head", f"finger1-3.{S}____tail"))
        if tax is None:
            tax = fax
        for fi, fname in enumerate(FINGER_NAMES):
            ax = tax if fi == 0 else fax
            for k in range(1, 4):
                par = f"hand_{s}" if k == 1 else f"{fname}_0{k - 1}_{s}"
                # anim_library curls fingers about local Z with a side sign: Z = sign * flexion axis
                bone(f"{fname}_0{k}_{s}", J(f"finger{fi + 1}-{k}.{S}____head"), J(f"finger{fi + 1}-{k}.{S}____tail"),
                     par, k > 1, z_axis=sign * ax)
        bone(f"thigh_{s}", J(f"upperleg01.{S}____head"), J(f"lowerleg01.{S}____head"), "pelvis")
        bone(f"calf_{s}", J(f"lowerleg01.{S}____head"), J(f"foot.{S}____head"), f"thigh_{s}", True)
        bone(f"foot_{s}", J(f"foot.{S}____head"), J(f"toe3-1.{S}____head"), f"calf_{s}", True, roll_to=up)
        bone(f"ball_{s}", J(f"toe3-1.{S}____head"), J(f"toe3-3.{S}____tail"), f"foot_{s}", True, roll_to=up)
    weighted = {b for b, lst in M.skel.weights.items() if len(lst)}
    for b in M.skel.order:
        if not is_face_bone(b):
            continue
        par = M.skel.bones[b]["parent"]
        h, t = M.bone_ht(b, G)
        bone(b, h, t, par if par in eb else "head", deform=b in weighted)
    for b, head in (pivots or {}).items():
        if b in eb:
            d = Vector(head) - eb[b].head
            eb[b].head, eb[b].tail = eb[b].head + d, eb[b].tail + d
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.data["finger_axis"] = "Z_signed"
    return rig


def add_ik_controls(rig):
    """Animator controls in the source .blend: IK targets + pole vectors for arms and legs, with IK
    constraints at influence 0 (FK by default = what the game exports).  Set 'ik_<limb>' custom
    property / constraint influence to 1 for IK.  Control bones are non-deforming and are not exported."""
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    ctl = {}
    for s in ("l", "r"):
        for limb, end, mid, pole_dir in (("leg", "foot", "calf", Vector((0, 0.45, 0))),
                                         ("arm", "hand", "lowerarm", Vector((0, -0.35, 0)))):
            e = eb[f"{end}_{s}"]
            t = eb.new(f"ik_{limb}_{s}")
            t.head, t.tail = e.head.copy(), e.head + Vector((0, 0.08, 0))
            t.parent = eb["root"]
            t.use_deform = False
            m = eb[f"{mid}_{s}"]
            p = eb.new(f"pole_{limb}_{s}")
            p.head = m.head + pole_dir
            p.tail = p.head + Vector((0, 0, 0.06))
            p.parent = eb["root"]
            p.use_deform = False
            ctl[(limb, s)] = (mid, t.name, p.name)
    bpy.ops.object.mode_set(mode="POSE")
    for (limb, s), (mid, tgt, pole) in ctl.items():
        c = rig.pose.bones[f"{mid}_{s}"].constraints.new("IK")
        c.name = f"IK_{limb}_{s}"
        c.target = rig
        c.subtarget = tgt
        c.pole_target = rig
        c.pole_subtarget = pole
        c.pole_angle = math.radians(-90)
        c.chain_count = 2
        c.influence = 0.0
        rig[f"ik_{limb}_{s}"] = 0.0
    bpy.ops.object.mode_set(mode="OBJECT")
    return [n for v in ctl.values() for n in v[1:]]


def assign_weights(ob, names, Wrows, max_infl=4):
    Wr = np.asarray(Wrows, dtype=np.float64)
    groups = {n: ob.vertex_groups.new(name=n) for n in names}
    order = np.argsort(-Wr, axis=1)[:, :max_infl]
    for vi in range(len(Wr)):
        idx = order[vi]
        w = Wr[vi, idx]
        tot = w.sum()
        if tot <= 0:
            continue
        for j, wj in zip(idx, w):
            if wj > 1e-4:
                groups[names[j]].add([vi], float(wj / tot), "REPLACE")


def bind_rigid(ob, bone_name):
    vg = ob.vertex_groups.new(name=bone_name)
    vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")


def parent_to_rig(ob, rig):
    ob.parent = rig
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = rig


def pose_unit_tracks(rig, units):
    """One two-frame clip per MakeHuman face pose unit (NLA track 'fu_<unit>'), exported to a separate
    offline file and read back in Panda3D by tools/showcase/extract_face_units.py.  Separate clips avoid
    any dependence on the exporter's frame range."""
    pb = rig.pose.bones
    face = [b.name for b in rig.data.bones if is_face_bone(b.name)]
    for b in pb:
        b.rotation_mode = "QUATERNION"
    rig.animation_data_create()
    for un, bones in units.items():
        act = bpy.data.actions.new("fu_" + un)
        rig.animation_data.action = act
        for bn in face:
            pb[bn].rotation_quaternion = (1, 0, 0, 0)
        for bn, R in bones.items():
            if bn not in pb:
                continue
            Rest = rig.data.bones[bn].matrix_local.to_3x3()
            L = Rest.inverted() @ Matrix([list(r) for r in R]) @ Rest
            pb[bn].rotation_quaternion = L.to_quaternion()
        for fr in (1, 2):
            for bn in face:
                pb[bn].keyframe_insert("rotation_quaternion", frame=fr, group=bn)
        rig.animation_data.action = None
        tr = rig.animation_data.nla_tracks.new()
        tr.name = "fu_" + un
        st = tr.strips.new("fu_" + un, 1, act)
        st.name = "fu_" + un
    for b in pb:
        b.rotation_quaternion = (1, 0, 0, 0)
    return list(units.keys())


def export_glb(path):
    bpy.ops.export_scene.gltf(
        filepath=str(Path(path).resolve()), export_format="GLB",
        export_animations=True, export_animation_mode="NLA_TRACKS",
        export_skins=True, export_morph=False, export_tangents=True,
        export_vertex_color="ACTIVE", export_all_vertex_colors=False,
        export_image_format="JPEG", export_jpeg_quality=88,
        export_def_bones=True, export_force_sampling=True, export_frame_step=1,
        export_all_influences=False, export_yup=True, export_apply=False,
    )


def stage_assemble(name, cfg):
    import parts as PT
    import anim_library
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    H = cfg["height"]
    ai, L_ai = load_ai(cfg)
    ai.name = "_ai_source"
    M = MHChar(cfg)
    fit = load_fit(name)
    G = fit["G3"]
    names = list(fit["names"])
    W = fit["W"].astype(np.float64)
    body, head_face, headw = build_fitted_body(M, fit)
    d03 = cfg.get("head_uv") == "d03"
    for mat in ([] if d03 else body.data.materials):
        img = bpy.data.images.load(str(TEX_DIR / f"{name}_{mat.name}.png"))
        nt = mat.node_tree
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        bsdf = nt.nodes.get("Principled BSDF")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.58
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.35
    for p in body.data.polygons:
        p.use_smooth = True
    report = {"character": name, "base": "MakeHuman hm08 (CC0)", "parts": {}}
    if d03:
        import d03 as D3
        import strands as ST
        alb_override = {}
        if cfg.get("calm_lids"):
            alb_override["skin_head"] = D3.calm_lid_skin(body, fit["W"][:13380], list(fit["names"]),
                                                         TEX_DIR / f"{name}_skin_head_d03.png",
                                                         TEX_DIR / f"{name}_skin_head_d04.png", report)
        D3.wire_skin_maps(body, name, TEX_DIR, report, alb_override)
    eye_info = {}

    # ---- eyes
    eyes = []
    body_bvh = build_bvh(G[:13380], M.body_faces)
    for s, S in SIDES:
        c = M.joint(f"eye.{S}____head", G)
        vi = M.base.group_verts(f"helper-{s}-eye")
        hz = G[vi][:, 2].max() - G[vi][:, 2].min()
        r = float(np.clip(hz / 2, 0.0115, 0.0128))
        c, shift = seat_eyeball(c, r, body_bvh)
        report["parts"].setdefault("eye_seat_shift_mm", {})[s] = round(shift * 1000, 2)
        if d03:
            tex, etn, eorm = D3.eye_maps(cfg["eye_color"], cfg["sclera_tint"], bloodshot=cfg.get("bloodshot", 0.0),
                                         seed=7 if s == "l" else 11)
            img = PT.image_from_array(f"{name}_eye_{s}", tex, TEX_DIR / f"{name}_eye_{s}_d03.png")
            nimg = PT.image_from_array(f"{name}_eye_{s}_nrm", etn, TEX_DIR / f"{name}_eye_{s}_nrm_d03.png")
            oimg = PT.image_from_array(f"{name}_eye_{s}_orm", eorm, TEX_DIR / f"{name}_eye_{s}_orm_d03.png")
            ob = PT.eyeball(f"eye_{s}", c, r, img)
            ob.data.materials.append(D3.eye_material(f"eye_{s}", img, nimg, oimg))
        else:
            tex = PT.eye_texture(cfg["eye_color"], cfg["sclera_tint"], bloodshot=cfg.get("bloodshot", 0.0),
                                 seed=7 if s == "l" else 11)
            img = PT.image_from_array(f"{name}_eye_{s}", tex, TEX_DIR / f"{name}_eye_{s}.png")
            ob = PT.eyeball(f"eye_{s}", c, r, img)
            ob.data.materials.append(PT.pbr_material(f"eye_{s}", rough=0.07, image=img, spec=0.8))
        bind_rigid(ob, f"eye.{S}")
        eyes.append(ob)
        report["parts"][f"eye_{s}"] = {"radius_mm": round(r * 1000, 1), "centre": np.round(c, 4).tolist()}
        eye_info[s] = (np.array(c), r)

    # ---- teeth, gums, tongue
    up = G[M.base.group_verts("helper-upper-teeth")]
    lo = G[M.base.group_verts("helper-lower-teeth")]
    sc_ = 1.0 if cfg["macro"]["gender"] > 0.5 else 0.93
    front_u = up[:, 1].max() - 0.0025
    half_w = float(min((up[:, 0].max() - up[:, 0].min()) / 2 - 0.004, 0.029 * sc_))
    edge_u = up[:, 2].min() - 0.0016          # upper incisal edge just below the relaxed upper lip
    edge_l = lo[:, 2].max() - 0.0008
    teeth_u = PT.teeth_row("teeth_upper", True, front_u, front_u - 0.044 * sc_, half_w, edge_u, sc_)
    teeth_l = PT.teeth_row("teeth_lower", False, front_u - 0.0022, front_u - 0.0022 - 0.042 * sc_, half_w - 0.0025,
                           edge_l, sc_)
    gums_u = PT.gum_strip("gums_upper", True, front_u - 0.0006, front_u - 0.044 * sc_, half_w, edge_u + 0.0088 * sc_, sc_)
    gums_l = PT.gum_strip("gums_lower", False, front_u - 0.0028, front_u - 0.0028 - 0.042 * sc_, half_w - 0.0025,
                          edge_l - 0.0078 * sc_, sc_)
    # linear albedo of real enamel is ivory, well below white; Okafor's (sick, nights on the ward) duller
    enamel_rgb = (0.74, 0.69, 0.58) if name == "daniel" else (0.64, 0.58, 0.46)
    if d03:
        # D04: enamel detail maps (mottling, growth bands, roughness variation) instead of one flat colour
        t_alb, t_orm = D3.teeth_maps(enamel_rgb, seed=5 if name == "daniel" else 6)
        enamel = D3.teeth_material("teeth", PT.image_from_array(f"{name}_teeth", t_alb, TEX_DIR / f"{name}_teeth_d04.png"),
                                   PT.image_from_array(f"{name}_teeth_orm", t_orm, TEX_DIR / f"{name}_teeth_orm_d04.png"))
    else:
        enamel = PT.pbr_material("teeth", color=enamel_rgb, rough=0.3, spec=0.6)
    gum_m = PT.pbr_material("gums", color=(0.55, 0.22, 0.23), rough=0.38, spec=0.6)
    for ob in (teeth_u, teeth_l):
        ob.data.materials.append(enamel)
    for ob in (gums_u, gums_l):
        ob.data.materials.append(gum_m)
    bind_rigid(teeth_u, "head")
    bind_rigid(gums_u, "head")
    bind_rigid(teeth_l, "jaw")
    bind_rigid(gums_l, "jaw")
    tongue, tv = PT.mesh_from_helper("tongue", G, M.base, "helper-tongue", subdivide=1)
    tongue.data.materials.append(PT.pbr_material("tongue", color=(0.52, 0.20, 0.21), rough=0.35, spec=0.6))
    # subdivided verts: weights from the nearest helper vertices
    from scipy.spatial import cKDTree
    tco = co_array(tongue)
    tree = cKDTree(G[tv])
    _, nn = tree.query(tco, k=3)
    assign_weights(tongue, names, W[tv][nn].mean(1))
    report["parts"]["teeth"] = {"upper": 16, "lower": 16, "arch_half_width_mm": round(half_w * 1000, 1)}

    # ---- eyelashes (helper strips, skinned with the MakeHuman lid weights)
    lash_m = PT.pbr_material("lashes", color=(0.06, 0.045, 0.035), rough=0.85, spec=0.2)
    lashes = []
    for g in ():   # lash helper strips read as black bars / lid smears in close-up -> not used (see report)
        ob, vids = PT.mesh_from_helper("lash_" + g[7:], G, M.base, g)
        lco = co_array(ob)
        from scipy.spatial import cKDTree as _KD
        _, nnb = _KD(G[:13380]).query(lco)
        lco = lco + 0.55 * (G[nnb] - lco)
        set_co(ob, lco)
        ob.data.materials.append(lash_m)
        assign_weights(ob, names, W[vids])
        lashes.append(ob)

    # ---- Category 1.2: hair cards, brows, lashes, tear line, scalp cap (tools/blender/human/d03.py)
    hc = cfg.get("hair_cards") if d03 else None
    extra_parts = []
    if hc:
        bpy.data.objects.remove(ai, do_unlink=True)
        rng = np.random.default_rng(cfg.get("hair_seed", 5))
        scan_p = ROOT / "content" / "_cache" / "3dai" / "d03" / f"{name}_head_aligned.glb"
        ctx = D3.HairContext(scan_p, G, M.body_faces, fit["lm3d"], hc)
        brow_cols = []
        for i in (105, 66, 334, 296, 52, 282):
            loc, _, fi, _ = ctx.sbvh.find_nearest(Vector(fit["lm3d"][i]))
            brow_cols.append(ctx.color(fi, np.array(loc)))
        brow_rgb = np.median(np.array(brow_cols), 0) * hc.get("brow_gain", 0.8)
        hair_rgb = np.array(hc.get("rgb", ctx.hair_ref.tolist()))
        lash_rgb = np.array(hc.get("lash_rgb", (0.035, 0.028, 0.024)))
        atlas = ST.build_atlas(hair_rgb, brow_rgb, lash_rgb, seed=hc.get("seed", 3), grey=hc.get("grey", 0.0))
        aimg = D3.atlas_image(f"{name}_strands", atlas, TEX_DIR / f"{name}_strands.png")
        m_cards = D3.card_material("hair_cards", aimg, 0.38, hc.get("rough", 0.55))
        m_brows = D3.card_material("brows", aimg, 0.40, 0.7)
        m_lash = D3.card_material("lashes", aimg, 0.30, 0.82, spec=0.12)      # matte: no grey sheen on the lashes
        t0 = time.time()
        ws = hc.get("width_scale", 1.0)
        cards, st = D3.build_cards(ctx, "hair_cards", hc["count"], hc["style"], rng, hc["step"], tuple(hc["lmax"]),
                                   width_scale=ws, layers=hc.get("layers"))
        lod, st_lod = D3.build_cards(ctx, "hair_cards_lod", int(hc["count"] * 0.28), hc["style"], rng,
                                     hc["step"] * 1.6, tuple(hc["lmax"]), width_scale=1.9 * ws, layers=["dense", "mid"])
        for ob in (cards, lod):
            ob.data.materials.append(m_cards)
            bind_rigid(ob, "head")
        report["parts"]["hair_cards"] = {**st, "seconds": round(time.time() - t0, 1)}
        report["parts"]["hair_cards_lod"] = st_lod
        report["parts"]["hair_colour_srgb"] = np.round(hair_rgb, 3).tolist()
        # scalp cap ("hair"): the scalp faces under the hair, raised 0.8 mm, hair-root coloured
        scalp_v = fit["region_scalp"] > 0.5
        Nb = vertex_normals(G[:13380], M.body_faces)
        cap_faces, cap_idx = [], []
        for fi, f in enumerate(M.body_faces):
            if not scalp_v[f].all():
                continue
            c_ = G[f].mean(0)
            b_, n_ = ctx.body_nearest(c_)
            t_, is_h, _ = ctx.outer(b_, n_)
            if t_ is not None and is_h:
                cap_faces.append(f)
                cap_idx.append(fi)
        sp_ids = sorted({v for f in cap_faces for v in f})
        remap = {v: k for k, v in enumerate(sp_ids)}
        # the cap carries the head's own scan texture (the scan's hair, painted onto the scalp) instead of a
        # flat colour, so gaps between cards show hair, not a dark plate
        buv = np.empty(len(body.data.loops) * 2, dtype=np.float32)
        body.data.uv_layers.active.data.foreach_get("uv", buv)
        buv = buv.reshape(-1, 2)
        bls = np.empty(len(body.data.polygons), dtype=np.int64)
        body.data.polygons.foreach_get("loop_start", bls)
        cap_uv = [[tuple(buv[bls[fi] + k]) for k in range(len(f))] for fi, f in zip(cap_idx, cap_faces)]
        hair = mesh_object("hair", G[sp_ids] + Nb[sp_ids] * 0.0008, [[remap[v] for v in f] for f in cap_faces],
                           cap_uv)
        for m_ in body.data.materials:                              # skin_head / skin_body, per source face
            hair.data.materials.append(m_)
        bmi = np.empty(len(body.data.polygons), dtype=np.int32)
        body.data.polygons.foreach_get("material_index", bmi)
        hair.data.polygons.foreach_set("material_index", bmi[np.array(cap_idx, dtype=np.int64)])
        bind_rigid(hair, "head")
        report["parts"]["hair"] = {"role": "scalp cap under the cards",
                                   "triangles": sum(len(p.vertices) - 2 for p in hair.data.polygons)}
        # brows
        brows, Vb = D3.build_brows(ctx, rng, per_brow=hc.get("brow_count", 120))
        brows.data.materials.append(m_brows)
        assign_weights(brows, names, D3.weights_nearest(Vb, G[:13380], W[:13380]))
        report["parts"]["brows"] = {"cards": len(brows.data.polygons) // 2,
                                    "colour_srgb": np.round(brow_rgb, 3).tolist()}
        # lashes + tear line on the lid margin
        margins = D3.lid_margins(M, G[:13380], {s: eye_info[s][0] for s in eye_info})
        lash_ob, Wl = D3.build_lashes(ctx, margins, G[:13380], W[:13380], rng,
                                      length_up=hc.get("lash_len", 0.0095), length_lo=hc.get("lash_len", 0.0095) * 0.45)
        lash_ob.data.materials.append(m_lash)
        assign_weights(lash_ob, names, Wl)
        report["parts"]["lashes"] = {"ribbons": sum(1 for s in margins for k in ("upper", "lower")
                                                    if len(margins[s][k]) >= 3),
                                     "margin_vertices": {s: {k: int(len(margins[s][k])) for k in ("upper", "lower")}
                                                         for s in margins}}
        tear, Wt = D3.build_tearline(margins, G[:13380], W[:13380], eye_info)
        if tear is not None:
            tear.data.materials.append(PT.pbr_material("tearline", color=(0.62, 0.42, 0.40), rough=0.06, spec=0.8))
            assign_weights(tear, names, Wt)
            extra_parts.append(tear)
        extra_parts += [cards, lod, brows, lash_ob]
        bpy.data.objects.remove(ctx.scan, do_unlink=True)
        # cavity occlusion as vertex colour (teeth/gums/tongue by depth, body by ray-traced hemisphere)
        D3.mouth_ao([(teeth_u, 1.0), (teeth_l, 1.0), (gums_u, 0.9), (gums_l, 0.9), (tongue, 0.75)], front_u,
                    teeth={teeth_u: edge_u, teeth_l: edge_l})
        t0 = time.time()
        lin_v = D3.lining_vertices(M, G[:13380], [eye_info[s][0] for s in eye_info])
        ao_mean, ao_min = D3.body_ao(body, eyes + [teeth_u, teeth_l, tongue], mouth_verts=M.mouth_verts,
                                     soft_verts=lin_v)
        report["parts"]["lid_lining_ao_floor"] = {"vertices": int(len(lin_v)), "floor": 0.72}
        report["body_ao"] = {"mean": round(ao_mean, 3), "min": round(ao_min, 3), "seconds": round(time.time() - t0, 1)}
        log(f"d03 parts: cards {st} lod {st_lod} ao {report['body_ao']}")
    if not hc:
        # ---- hair shell from the AI hair blades + albedo bake
        hair_f = ai_hair_faces(ai, cfg.get("hair_lum", 0.10))
        # scalp patch of the fitted body, inflated by the hair thickness, closes the hair volume
        scalp_v = fit["region_scalp"]
        sp_faces = [f for f in M.body_faces if scalp_v[f].all()]
        sp_ids = sorted({v for f in sp_faces for v in f})
        remap = {v: k for k, v in enumerate(sp_ids)}
        Nb = vertex_normals(G[:13380], M.body_faces)
        sp_co = G[sp_ids] + Nb[sp_ids] * cfg.get("hair_thickness", 0.01) * 0.8
        scalp_ob = mesh_object("_scalp", sp_co, [[remap[v] for v in f] for f in sp_faces])
        hair = PT.hair_shell("hair", ai, hair_f, voxel=cfg.get("hair_voxel", 0.009), scalp=scalp_ob,
                             thicken=cfg.get("hair_card_thicken", 0.012))
        bpy.data.objects.remove(scalp_ob, do_unlink=True)
        # bake hair colour from the hair cards only
        bm = bmesh.new()
        bm.from_mesh(ai.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.where(~hair_f)[0]], context="FACES")
        bm.to_mesh(ai.data)
        bm.free()
        for o in bpy.context.scene.objects:
            o.select_set(False)
        bpy.context.view_layer.objects.active = hair
        hair.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
        bpy.ops.object.mode_set(mode="OBJECT")
        hm = PT.pbr_material("hair", color=(0.05, 0.04, 0.035), rough=0.78, spec=0.35)
        hair.data.materials.append(hm)
        himg = bpy.data.images.new(f"{name}_hair", 1024, 1024, alpha=False)
        nt = hm.node_tree
        hn = nt.nodes.new("ShaderNodeTexImage")
        hn.image = himg
        nt.nodes.active = hn
        sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        sc.cycles.samples = 4
        sc.render.bake.use_selected_to_active = True
        sc.render.bake.cage_extrusion = 0.025
        sc.render.bake.max_ray_distance = 0.06
        sc.render.bake.margin = 8
        for o in sc.objects:
            o.select_set(False)
        ai.select_set(True)
        hair.select_set(True)
        bpy.context.view_layer.objects.active = hair
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_clear=True)
        himg.filepath_raw = str(TEX_DIR / f"{name}_hair.png")
        himg.file_format = "PNG"
        himg.save()
        import cv2
        hp = cv2.imread(str(TEX_DIR / f"{name}_hair.png"))
        miss = (hp.sum(2) < 4).astype(np.uint8) * 255
        hp = cv2.inpaint(hp, miss, 5, cv2.INPAINT_TELEA)
        hmask = np.zeros(hp.shape[:2], np.uint8)
        cv2.fillPoly(hmask, uv_face_polys(hair, hp.shape[0], range(len(hair.data.polygons))), 255)
        hp = pushpull_pad(hp, hmask)
        cv2.imwrite(str(TEX_DIR / f"{name}_hair.png"), hp)
        himg.reload()
        nt.links.new(hn.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
        hair.data.name = "hair"
        bind_rigid(hair, "head")
        report["parts"]["hair"] = {"triangles": sum(len(p.vertices) - 2 for p in hair.data.polygons)}
        bpy.data.objects.remove(ai, do_unlink=True)

    # ---- rig + skinning
    # D04: the eyeballs were seated along +Y against the lid linings (seat_eyeball, up to 1.5 mm), but the eye
    # joints stayed at the MakeHuman eye centre, so each eyeball turned about a point up to 1.5 mm in front of or
    # behind its own centre and swung sideways into one canthus at full gaze (and away from the other).  The eye
    # joints, and the upper / lower lid joints that share their pivot, now sit at the seated centre.
    pivots = {}
    for s, S in SIDES:
        if s in eye_info:
            for b in (f"eye.{S}", f"orbicularis03.{S}", f"orbicularis04.{S}"):
                pivots[b] = eye_info[s][0]
    report["eye_pivot_moved_mm"] = {s: round(float(np.linalg.norm(eye_info[s][0] - M.joint(f"eye.{S}____head", G)))
                                             * 1000, 2) for s, S in SIDES if s in eye_info}
    rig = build_game_rig(M, G, H, look_bones=cfg.get("look_bones", False), pivots=pivots)
    Wb = W[:13380]
    if d03:
        Wb, n_neck = D3.smooth_neck_weights(Wb, names, M.body_faces, pos=G[:13380])
        report["neck_weight_smoothing_verts"] = n_neck
    assign_weights(body, names, Wb)
    for ob in [body, tongue, teeth_u, teeth_l, gums_u, gums_l, hair] + eyes + lashes + extra_parts:
        parent_to_rig(ob, rig)
    report["bones"] = len(rig.data.bones)
    report["deform_bones"] = sum(1 for b in rig.data.bones if b.use_deform)
    # ---- body clips (procedural library; landmarks from the new rig)
    J = lambda n: M.joint(n, G)  # noqa: E731
    co = G[:13380]
    near_face = co[(np.abs(co[:, 0]) < 0.01) & (co[:, 2] > J("eye.L____head")[2] - 0.06)]
    L = {"eye_l": J("eye.L____head").tolist(), "head": J("head____head").tolist(),
         "nose_tip": near_face[np.argmax(near_face[:, 1])].tolist()}
    clips = anim_library.author_clips(rig, cfg["clips"], L, H, FPS)
    report["clips"] = clips
    if cfg["clips"] == "survivor":
        fp = RC.make_fp_arms(body)
        parent_to_rig(fp, rig) if fp.parent is None else None
        report["fp_arms_vertices"] = len(fp.data.vertices)
    # single-sided materials: glTF doubleSided would make Panda draw the backs of the inner lid lining,
    # mouth bag and hair shell (they light black)
    for mat in bpy.data.materials:
        mat.use_backface_culling = not mat.get("d03_two_sided", False)
    # tangents for every exported mesh (parts without UVs get a box projection; see D3.ensure_box_uvs)
    import d03 as d03_parts
    report["box_uv_parts"] = d03_parts.ensure_box_uvs([o for o in bpy.data.objects if o.type == "MESH"])
    out_dir = ROOT / "content" / "characters" / cfg["folder"]
    out_dir.mkdir(parents=True, exist_ok=True)
    report["ik_controls"] = add_ik_controls(rig)
    blend = ROOT / "content" / "_cache" / f"{name}_human.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    out = out_dir / f"{cfg['folder']}.glb"
    export_glb(out)
    import shutil
    shutil.copyfile(out, out_dir / f"{cfg['folder']}_game.glb")
    # ---- face pose units: separate offline file (body clip tracks removed first)
    for tr in list(rig.animation_data.nla_tracks):
        rig.animation_data.nla_tracks.remove(tr)
    report["face_units"] = pose_unit_tracks(rig, mh.load_poseunits())
    export_glb(ROOT / "content" / "_cache" / f"{cfg['folder']}_faceunits.glb")
    # rig source for animators (IK/FK controls, NLA clips, face units) next to the exported asset
    src = out_dir / "source"
    src.mkdir(exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(src / f"{cfg['folder']}_rig.blend"), compress=True)
    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in bpy.context.scene.objects
               if o.type == "MESH" and o.name != "fp_arms")
    report["triangles"] = tris
    report["output"] = str(out.relative_to(ROOT))
    (out_dir / "rig_report.json").write_text(json.dumps(report, indent=1))
    log(f"assembled {name}: {tris} tris, {report['bones']} bones ({report['deform_bones']} deform) -> {out}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--char", required=True, choices=sorted(k for k in CFG if not k.startswith("_")))
    ap.add_argument("--stage", default="all")
    a = ap.parse_args(argv)
    cfg = CFG[a.char]
    if a.stage == "align":
        stage_align(a.char, cfg)
    elif a.stage == "fit":
        stage_fit(a.char, cfg)
    elif a.stage == "bake":
        stage_bake(a.char, cfg)
    elif a.stage == "assemble":
        stage_assemble(a.char, cfg)
    elif a.stage == "all":
        stage_fit(a.char, cfg)
        stage_bake(a.char, cfg)
        stage_assemble(a.char, cfg)
    else:
        raise SystemExit(f"unknown stage {a.stage}")


if __name__ == "__main__":
    main()
