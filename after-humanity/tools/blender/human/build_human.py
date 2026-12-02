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
    V = G[:n]
    w = np.ones(n)
    w *= 1 - np.clip(hand * 2.0, 0, 1)
    w *= 1 - np.clip((lids - 0.15) * 3.0, 0, 1)
    w *= 1 - np.clip((lips - 0.35) * 3.0, 0, 1)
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
        holes = ((miss | (rim > 0)) & (mouth == 0)).astype(np.uint8) * 255
        img = cv2.inpaint(img, holes, 6, cv2.INPAINT_TELEA)
        # pad outside the islands so mip-mapping does not bleed black into seams
        outside = (island == 0).astype(np.uint8) * 255
        img = cv2.inpaint(cv2.resize(img, (size // 4, size // 4)), cv2.resize(outside, (size // 4, size // 4)), 3,
                          cv2.INPAINT_TELEA) if False else img
        bg = cv2.blur(cv2.resize(img, (64, 64), interpolation=cv2.INTER_AREA), (3, 3))
        bg = cv2.resize(bg, (size, size), interpolation=cv2.INTER_LINEAR)
        img = np.where(island[..., None] > 0, img, bg)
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
    else:
        raise SystemExit(f"unknown stage {a.stage}")


if __name__ == "__main__":
    main()
