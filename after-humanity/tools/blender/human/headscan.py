#!/usr/bin/env python3
"""High-resolution head textures from a dedicated 8K head scan (Directive 03, Category 1.2).

The Category 1.1 faces were baked from full-body AI scans in which the head covered a small part of a
2K texture.  This stage takes a head-and-shoulders scan of the SAME identity (3D AI Studio: Nano Banana
2.1 portrait from the original concept image -> Hunyuan 3.6 image-to-3D, 8K PBR, ~2M faces), aligns it
to the fitted MakeHuman head and bakes albedo, tangent-space normals and roughness onto the existing
head UV layout.  The head geometry, UVs, rig, weights and face units are unchanged.

  1. front orthographic renders of the fitted head and of the scan
  2. MediaPipe face landmarks (478) on both renders, unprojected to 3D by ray casts
  3. similarity transform (Umeyama) + compact RBF warp of the scan onto the head (landmark residuals)
  4. Cycles selected-to-active bakes (tight + wide cage) at 4096: DIFFUSE colour, NORMAL, ROUGHNESS
  5. composite: misses filled, eyeball colour removed from the lid linings, mouth interior,
     neck blended into the body texture; body skin tone matched to the new face

    python3 -I tools/blender/human/headscan.py --char daniel
Outputs content/_cache/human_tex/<name>_head_{albedo,normal,rough}_d03.png and a report.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy  # noqa: F401
import bmesh  # noqa: F401
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_human as BH  # noqa: E402

ROOT = BH.ROOT
TEX = BH.TEX_DIR
SHOTS = ROOT / "media" / "screenshots" / "d03_build"
SCANS = ROOT / "content" / "_cache" / "3dai" / "d03"
MP_MODEL = ROOT / "tools" / "_models" / "face_landmarker.task"   # MediaPipe (Apache-2.0), see report
SIZE = 4096

# MediaPipe face-mesh indices that are unreliable for a 3D correspondence: eye openings (rays enter the
# socket on the MakeHuman head), iris, inner lip contour (mouth opening differs)
EYE_RING = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246,
            362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398]
INNER_LIP = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 191, 80, 81, 82, 13, 312, 311, 310, 415]
SKIP = set(EYE_RING) | set(INNER_LIP) | set(range(468, 478))


def log(*a):
    print(f"[headscan {time.time() - BH.T0:7.1f}s]", *a, flush=True)


# ------------------------------------------------------------------ helpers
def import_scan(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    for o in bpy.context.scene.objects:
        o.select_set(o in new)
    bpy.context.view_layer.objects.active = new[0]
    if len(new) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.data.transform(ob.matrix_world)
    ob.matrix_world.identity()
    for o in list(bpy.data.objects):
        if o.type != "MESH" and o not in before:
            bpy.data.objects.remove(o, do_unlink=True)
    # the scan faces -Y (glTF +Z); characters face +Y
    ob.data.transform(np.diag([-1.0, -1.0, 1.0, 1.0]).tolist())
    ob.name = "_scan"
    return ob


def verts(ob):
    co = np.empty(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def set_verts(ob, co):
    ob.data.vertices.foreach_set("co", co.ravel())
    ob.data.update()


def render_front(path, ob, center, scale, res=1024):
    BH.ortho_render(path, center, "front", scale, [ob], "texture", res=res)


def mediapipe_landmarks(png):
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(MP_MODEL)), num_faces=1)
    det = vision.FaceLandmarker.create_from_options(opts)
    res = det.detect(mp.Image.create_from_file(str(png)))
    if not res.face_landmarks:
        return None
    return np.array([(p.x, p.y) for p in res.face_landmarks[0]])


def unproject(lm2d, ob, center, scale, max_depth=0.5):
    """Ortho front camera at +Y looking -Y (image right = world -X).  Returns (n,3) with NaN for misses."""
    bvh = BVHTree.FromObject(ob, bpy.context.evaluated_depsgraph_get())
    out = np.full((len(lm2d), 3), np.nan)
    for i, (u, v) in enumerate(lm2d):
        x = center[0] - (u - 0.5) * scale
        z = center[2] - (v - 0.5) * scale
        hit = bvh.ray_cast(Vector((x, center[1] + max_depth, z)), Vector((0, -1, 0)), 2 * max_depth)
        if hit[0] is not None:
            out[i] = hit[0]
    return out


def umeyama(src, dst):
    mu_s, mu_d = src.mean(0), dst.mean(0)
    s0, d0 = src - mu_s, dst - mu_d
    cov = d0.T @ s0 / len(src)
    U, S, Vt = np.linalg.svd(cov)
    D = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        D[2, 2] = -1
    R = U @ D @ Vt
    var = (s0 ** 2).sum() / len(src)
    s = np.trace(np.diag(S) @ D) / var
    t = mu_d - s * R @ mu_s
    return s, R, t


def wendland(r):
    r = np.clip(r, 0, 1)
    return (1 - r) ** 4 * (4 * r + 1)


def rbf_warp(P, src, disp, radius, reg=1e-4):
    """Compactly supported RBF interpolation of displacements `disp` at `src`, evaluated at P (chunked)."""
    d = np.linalg.norm(src[:, None] - src[None], axis=2) / radius
    A = wendland(d) + reg * np.eye(len(src))
    coef = np.linalg.solve(A, disp)
    out = np.zeros_like(P)
    for a in range(0, len(P), 200000):
        q = P[a:a + 200000]
        k = wendland(np.linalg.norm(q[:, None] - src[None], axis=2) / radius)
        out[a:a + 200000] = k @ coef
    return out


def scan_material_setup(scan):
    """Make sure the scan's material exposes base colour / roughness / normal map to the baker."""
    for m in scan.data.materials:
        if m and m.use_nodes:
            b = m.node_tree.nodes.get("Principled BSDF")
            if b is not None and "Specular IOR Level" in b.inputs:
                b.inputs["Specular IOR Level"].default_value = 0.5


def bake_pass(body, scan, kind, cage, dist, tag, size=SIZE, samples=1):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    rb = sc.render.bake
    rb.use_selected_to_active = True
    rb.cage_extrusion = cage
    rb.max_ray_distance = dist
    rb.margin = 6
    rb.use_pass_direct = False
    rb.use_pass_indirect = False
    rb.use_pass_color = True
    rb.normal_space = "TANGENT"
    colour = kind == "DIFFUSE"
    img = bpy.data.images.new(f"_bake_{kind}_{tag}", size, size, alpha=True, float_buffer=not colour)
    img.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    dummy = bpy.data.images.new("_dummy", 32, 32, alpha=False)
    for mi, mat in enumerate(body.data.materials):
        nt = mat.node_tree
        node = nt.nodes.get("bake_target") or nt.nodes.new("ShaderNodeTexImage")
        node.name = "bake_target"
        node.image = img if mi == 0 else dummy
        nt.nodes.active = node
    for o in sc.objects:
        o.select_set(False)
    scan.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    t = time.time()
    if colour:
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, use_clear=True)
    else:
        bpy.ops.object.bake(type=kind, use_clear=True)
    px = np.empty(size * size * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(size, size, 4)[::-1].copy()      # top row first
    log(f"bake {kind} {tag} ({cage=}, {dist=}) {time.time() - t:.1f}s")
    bpy.data.images.remove(img)
    bpy.data.images.remove(dummy)
    return px


# ------------------------------------------------------------------ landmark pairing
def textured_body(name, M, fit):
    """Fitted body with the Category 1.1 albedo (its head UV layout) for the landmark renders."""
    rot = M.head_uv_rotate
    M.head_uv_rotate = False
    body, head_face, headw = BH.build_fitted_body(M, fit)
    M.head_uv_rotate = rot
    for mat in body.data.materials:
        img = bpy.data.images.load(str(TEX / f"{name}_{mat.name}.png"))
        nt = mat.node_tree
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        nt.links.new(tex.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
    return body, head_face, headw


def landmark_pairs(name, body, scan, c_head, tag):
    """MediaPipe landmarks on front renders of both heads -> 3D pairs and a similarity scan->head."""
    S = verts(scan)
    body_png = SHOTS / f"{name}_lm_head_{tag}.png"
    scan_png = SHOTS / f"{name}_lm_scan_{tag}.png"
    head_scale = 0.30
    render_front(body_png, body, Vector(c_head), head_scale)
    top = S[:, 2].max()
    s_scale = (S[:, 2].max() - S[:, 2].min()) * 0.62
    s_center = np.array([np.median(S[:, 0]), 0.0, top - 0.475 * s_scale])
    render_front(scan_png, scan, Vector(s_center), s_scale)
    lb = mediapipe_landmarks(body_png)
    ls = mediapipe_landmarks(scan_png)
    if lb is None or ls is None:
        raise SystemExit(f"face landmarks not found (head={lb is not None}, scan={ls is not None})")
    Pb = unproject(lb, body, c_head, head_scale)
    Ps = unproject(ls, scan, s_center, s_scale, max_depth=2.0)
    ok = ~np.isnan(Pb).any(1) & ~np.isnan(Ps).any(1)
    ok[list(SKIP)] = False
    idx = np.where(ok)[0]
    s, R, t = umeyama(Ps[idx], Pb[idx])
    res = np.linalg.norm((s * (R @ Ps[idx].T)).T + t - Pb[idx], axis=1)
    keep = idx[res < max(0.004, np.percentile(res, 90))]
    s, R, t = umeyama(Ps[keep], Pb[keep])
    im = __import__("cv2").imread(str(body_png))
    for q in lb[keep]:
        __import__("cv2").circle(im, (int(q[0] * im.shape[1]), int(q[1] * im.shape[0])), 2, (0, 255, 0), -1)
    __import__("cv2").imwrite(str(SHOTS / f"{name}_lm_head_{tag}_marked.png"), im)
    return Pb, Ps, keep, s, R, t


def apply_similarity(P, s, R, t):
    return (s * (R @ P.T)).T + t


# ------------------------------------------------------------------ stage 1: head refit
def cranium_fit(M, G3, regions, scan, lm, cfg, headw):
    import scipy.sparse as sp
    import scipy.sparse.linalg as spla
    n = 13380
    V = G3[:n].copy()
    faces = M.body_faces
    ear_y = float(np.mean([lm[234][1], lm[454][1]]))
    brow_z = float(np.nanmax(lm[[105, 334]][:, 2]))
    crown = regions["scalp"] & ~regions["ears"] & ((V[:, 1] < ear_y + 0.02) | (V[:, 2] > brow_z + 0.045))
    # minimum hair thickness over the skull: thick on the crown, thin on the sides / back, ~skin at the nape
    m_top, m_side = cfg.get("refit_hair_top", 0.012), cfg.get("refit_hair_min", 0.006)
    ear_z = float(np.mean([lm[234][2], lm[454][2]]))
    zz = V[:, 2]
    k_top = np.clip((zz - (brow_z + 0.03)) / 0.06, 0, 1)
    k_nape = np.clip((ear_z - zz) / 0.03, 0, 1)
    margin_v = (m_side + (m_top - m_side) * k_top) * (1 - 0.7 * k_nape)
    bvh = BVHTree.FromObject(scan, bpy.context.evaluated_depsgraph_get())
    D = np.zeros_like(V)
    w = np.zeros(n)
    head = headw[:n] > 0.3
    w[head] = 1.0                       # anchors: everything in the head keeps its shape ...
    w[crown] = 0.02                     # ... the crown prefers to, unless it is outside the scan
    viol = 0
    worst = 0.0
    for i in np.where(crown)[0]:
        loc, nrm, _, _ = bvh.find_nearest(Vector(V[i]))
        if loc is None:
            continue
        sd = float(np.dot(V[i] - np.array(loc), np.array(nrm)))      # > 0: outside the scan
        need = sd + margin_v[i]
        if need > 0:
            D[i] = -np.array(nrm) * need
            w[i] = 1.0
            viol += 1
            worst = max(worst, need)
    L = BH.graph_laplacian(n, faces)
    A = (sp.diags(w) + cfg.get("cranium_lam", 4.0) * L).tocsc() + sp.identity(n) * 1e-8
    solve = spla.factorized(A)
    F = np.column_stack([solve(w * D[:, k]) for k in range(3)])
    F[~head] = 0.0
    out = G3.copy()
    out[:n] = V + F
    out[n:] = BH.propagate(G3, out[:n], np.arange(n, len(G3)))
    mv = np.linalg.norm(F, axis=1)
    return out, {"crown_vertices": int(crown.sum()), "outside": viol, "max_pull_mm": round(worst * 1000, 1),
                 "moved_mean_mm": round(float(mv[crown].mean() * 1000), 2), "moved_max_mm": round(float(mv.max() * 1000), 1)}


def stage_refit(name, cfg):
    """Fit the MakeHuman head to the scan's proportions (topology, UVs and weights unchanged)."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    M = BH.MHChar(cfg)
    fit = BH.load_fit(name)
    backup = ROOT / "content" / "_cache" / f"{name}_fit_d02.npz"
    if not backup.exists():
        import shutil
        shutil.copyfile(ROOT / "content" / "_cache" / f"{name}_fit.npz", backup)
    fit = {k: v for k, v in np.load(backup).items()}            # always refit from the D02 fit
    G = fit["G3"].copy()
    names = list(fit["names"])
    W = fit["W"].astype(np.float64)
    body, _, _ = textured_body(name, M, fit)
    c_head = np.array(fit["center"], float)
    scan = import_scan(SCANS / f"{name}_head.glb")
    Pb, Ps, keep, s, R, t = landmark_pairs(name, body, scan, c_head, "refit")
    S2 = apply_similarity(verts(scan), s, R, t)
    set_verts(scan, S2)
    Ps2 = apply_similarity(Ps, s, R, t)
    # eye centres: our eyeball centre + 11 mm forward <-> scan iris centre (468 right, 473 left)
    src = list(Pb[keep])
    dst = list(Ps2[keep])
    for iris, S_ in ((468, "R"), (473, "L")):
        if not np.isnan(Ps2[iris]).any():
            e = M.joint(f"eye.{S_}____head", G)
            src.append(e + np.array([0.0, 0.011, 0.0]))
            dst.append(Ps2[iris])
    src, dst = np.array(src), np.array(dst)
    # robust: a pair whose offset disagrees with its landmark neighbours by > 3 mm is a bad ray hit
    # (nostrils, lid creases); drop it
    from scipy.spatial import cKDTree
    d0 = dst - src
    _, nn = cKDTree(src).query(src, k=9)
    med = np.median(d0[nn[:, 1:]], axis=1)
    good = np.linalg.norm(d0 - med, axis=1) < 0.003
    good[-2:] = True                                   # eye centres
    log(f"refit: dropped {int((~good).sum())} inconsistent landmark pairs")
    src, dst = src[good], dst[good]
    col = {nm: i for i, nm in enumerate(names)}
    headw = W[:, [i for nm, i in col.items() if nm == "head" or BH.is_face_bone(nm)]].sum(1) + 0.5 * W[:, col["neck_01"]]
    headw = np.clip(headw, 0, 1)
    disp = dst - src
    log(f"refit: {len(src)} pairs, similarity scale {s:.4f}, landmark offset mean {np.linalg.norm(disp, axis=1).mean() * 1000:.1f} mm "
        f"max {np.linalg.norm(disp, axis=1).max() * 1000:.1f} mm")
    G_rbf = G + headw[:, None] * rbf_warp(G, src, disp, radius=0.05, reg=cfg.get("refit_reg", 0.05))
    # surface fit of the face/neck to the scan surface (lids, lips, nose wings, mouth, ears, scalp kept smooth)
    face = {"eye_l": Ps2[473], "eye_r": Ps2[468], "lip_up": Ps2[0], "lip_lo": Ps2[17], "mouth_l": Ps2[291],
            "mouth_r": Ps2[61], "subnasale": Ps2[2]}
    wfit, dmax, regions = BH.fit_regions(M, names, W, G_rbf, face)
    wfit[regions["scalp"]] = 0.0
    wfit *= np.clip((headw[:13380] - 0.35) / 0.35, 0, 1)
    dmax = np.minimum(dmax, cfg.get("refit_dmax", 0.008))
    wfit *= cfg.get("refit_w", 0.5)
    bvh = BVHTree.FromObject(scan, bpy.context.evaluated_depsgraph_get())
    F, wused = BH.surface_fit(G_rbf[:13380], M.body_faces, wfit, dmax, bvh, lam=cfg.get("refit_lam", 6.0))
    body3 = G_rbf[:13380] + F
    flips0 = int(((BH.quad_normals(body3, np.array(M.body_faces)) *
                   BH.quad_normals(G_rbf[:13380], np.array(M.body_faces))).sum(1) < 0).sum())
    body3, left, its = BH.unfold(body3, M.body_faces, G_rbf[:13380])
    G3 = G_rbf.copy()
    G3[:13380] = body3
    G3[13380:] = BH.propagate(G_rbf, body3, np.arange(13380, len(G)))
    moved = np.linalg.norm(G3[:13380] - G[:13380], axis=1)
    log(f"surface fit: snapped {int((wused > 0).sum())} verts, flips {flips0} -> {left}; head vertices moved "
        f"mean {moved[headw[:13380] > 0.5].mean() * 1000:.1f} mm, max {moved.max() * 1000:.1f} mm")
    # cranium: the MakeHuman skull may poke out of the scan's hair surface (typically at the back of the head).
    # One-sided fit: every scalp vertex must sit at least `refit_hair_min` inside the scan surface; violating
    # vertices are pulled in along the scan normal, the face / ears / neck are anchored, a Laplacian spreads it.
    G3, crep = cranium_fit(M, G3, regions, scan, Ps2, cfg, headw)
    log(f"cranium fit: {crep}")
    fit["G3"] = G3
    fit["center"] = np.array(c_head)
    fit["scan_sim"] = np.concatenate([[s], R.ravel(), t])          # scan -> head similarity (bake stage)
    fit["lm3d"] = Ps2                                              # scan landmarks on the refitted head
    np.savez_compressed(ROOT / "content" / "_cache" / f"{name}_fit.npz", **fit)
    # side-by-side shape check (solid shading, same camera)
    old = BH.mesh_object("_old", G[:13380], M.body_faces)
    new = BH.mesh_object("_new", G3[:13380], M.body_faces)
    for o in (old, new):
        for poly in o.data.polygons:
            poly.use_smooth = True
    for view in ("front", "side"):
        BH.ortho_render(SHOTS / f"{name}_refit_old_{view}.png", Vector(c_head), view, 0.30, [old], "solid")
        BH.ortho_render(SHOTS / f"{name}_refit_new_{view}.png", Vector(c_head), view, 0.30, [new], "solid")
        BH.ortho_render(SHOTS / f"{name}_refit_scan_{view}.png", Vector(c_head), view, 0.30, [scan], "texture")
    rep = {"pairs": int(len(src)), "similarity_scale": round(float(s), 5),
           "landmark_offset_mm_mean": round(float(np.linalg.norm(disp, axis=1).mean() * 1000), 2),
           "snapped_vertices": int((wused > 0).sum()), "flipped_faces_after_unfold": int(left),
           "head_vertex_move_mm_mean": round(float(moved[headw[:13380] > 0.5].mean() * 1000), 2)}
    (SHOTS / f"{name}_refit_report.json").write_text(json.dumps(rep, indent=1))
    log("refit stored")


# ------------------------------------------------------------------ stage 2: bakes
def stage_scan(name, cfg):
    SHOTS.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    M = BH.MHChar(cfg)
    fit = BH.load_fit(name)
    G = fit["G3"][:13380]
    scan = import_scan(SCANS / f"{name}_head.glb")
    scan_material_setup(scan)
    S = verts(scan)
    report = {"character": name, "scan": f"content/_cache/3dai/d03/{name}_head.glb", "scan_vertices": int(len(S))}
    if "scan_sim" in fit:
        # the head was refitted to this scan: the refit's similarity already puts the scan on the head
        sim = fit["scan_sim"]
        s, R, t = float(sim[0]), sim[1:10].reshape(3, 3), sim[10:13]
        set_verts(scan, apply_similarity(S, s, R, t))
        Pb, keep = np.zeros((0, 3)), np.zeros(0, int)
        report["alignment"] = "refit similarity (head geometry fitted to the scan)"
    else:
        body, _, _ = textured_body(name, M, fit)
        c_head = np.array(fit["center"], float)
        Pb, Ps, keep, s, R, t = landmark_pairs(name, body, scan, c_head, "bake")
        Ps2 = apply_similarity(Ps, s, R, t)
        S2 = apply_similarity(S, s, R, t)
        res = np.linalg.norm(Ps2[keep] - Pb[keep], axis=1)
        log(f"similarity: scale {s:.4f}, landmarks {len(keep)}, residual mean {res.mean() * 1000:.2f} mm")
        disp = Pb[keep] - Ps2[keep]
        set_verts(scan, S2 + rbf_warp(S2, Ps2[keep], disp, radius=0.06))
        bpy.data.objects.remove(body, do_unlink=True)
        report["alignment"] = "landmark similarity + RBF warp of the scan"
    report["similarity_scale"] = round(float(s), 5)
    # bake target: the body with the D03 head UV layout
    body, head_face, headw = BH.build_fitted_body(M, fit)
    tight_c = bake_pass(body, scan, "DIFFUSE", 0.004, 0.012, "tight")
    wide_c = bake_pass(body, scan, "DIFFUSE", 0.035, 0.10, "wide")
    tight_n = bake_pass(body, scan, "NORMAL", 0.004, 0.012, "tight")
    wide_n = bake_pass(body, scan, "NORMAL", 0.035, 0.10, "wide")
    tight_r = bake_pass(body, scan, "ROUGHNESS", 0.004, 0.012, "tight")
    wide_r = bake_pass(body, scan, "ROUGHNESS", 0.035, 0.10, "wide")
    np.savez_compressed(TEX / f"{name}_d03_bakes.npz",
                        tight_c=(np.clip(tight_c, 0, 1) * 255).astype(np.uint8),
                        wide_c=(np.clip(wide_c, 0, 1) * 255).astype(np.uint8),
                        tight_n=(np.clip(tight_n, 0, 1) * 65535).astype(np.uint16),
                        wide_n=(np.clip(wide_n, 0, 1) * 65535).astype(np.uint16),
                        tight_r=(np.clip(tight_r, 0, 1) * 255).astype(np.uint8),
                        wide_r=(np.clip(wide_r, 0, 1) * 255).astype(np.uint8))
    uv = np.empty(len(body.data.loops) * 2, np.float32)
    body.data.uv_layers.active.data.foreach_get("uv", uv)
    np.savez_compressed(TEX / f"{name}_d03_uvgeom.npz", uv=uv.reshape(-1, 2), G=G, head_face=head_face,
                        headw=headw, lm_body=Pb, lm_keep=keep)
    # the aligned scan (decimated) is the hair-volume reference for the hair cards
    dec = scan.modifiers.new("dec", "DECIMATE")
    dec.ratio = 0.1
    bpy.context.view_layer.objects.active = scan
    bpy.ops.object.modifier_apply(modifier="dec")
    bpy.ops.export_scene.gltf(filepath=str(SCANS / f"{name}_head_aligned.glb"), export_format="GLB",
                              use_selection=False, export_image_format="JPEG", export_jpeg_quality=85,
                              export_yup=True, export_apply=True)
    (SHOTS / f"{name}_scan_report.json").write_text(json.dumps(report, indent=1))
    log("bakes stored", TEX / f"{name}_d03_bakes.npz")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--char", required=True)
    ap.add_argument("--stage", default="all", choices=["refit", "scan", "all"])
    a = ap.parse_args(argv)
    cfg = BH.CFG[a.char]
    if a.stage in ("refit", "all"):
        stage_refit(a.char, cfg)
    if a.stage in ("scan", "all"):
        stage_scan(a.char, cfg)


if __name__ == "__main__":
    main()
