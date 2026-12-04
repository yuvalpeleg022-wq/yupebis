"""Distinct faces for the Chapter 2 street infected (Blender 5.x, headless).

    xvfb-run -a python3 -I tools/blender/human/street_heads.py [--only s1,s2] [--scalp-only]

The C2-1 street variants first had a t-blend of the two leads' heads, so the crowd looked related. Each
variant now has its own identity from a dedicated 3D AI Studio head scan. The scan came from a Nano Banana 2.1
portrait of a fictional infected civilian, put through Hunyuan 3.6 image-to-3D. The bake uses the Category 1.2 head-scan path:

  1. the scan is aligned to the variant's nearer base head (Daniel for t >= 0.5, otherwise Okafor):
     MediaPipe landmarks on front renders of both, a similarity transform, then an RBF warp
     (tools/blender/human/headscan.py helpers)
  2. Cycles selected-to-active bakes (diffuse colour, normal, roughness; tight and wide cage) onto the shared
     head UV layout
  3. composite with detail.compose_head: lid linings, mouth, inpainted misses, pores and fine wrinkles
  4. scalp clean-up (smooth_scalp): the scans' hair bakes into stripes; behind the hairline and the ears the
     colour is smoothed and the normal map flattened (no hair cards on the street infected)

The head geometry, UVs and rig are unchanged; only the head maps change.
Input:  content/_cache/3dai/c2/street_<id>_head.glb (git-ignored cache)
Output: content/_cache/human_tex/street_<id>_skin_head_d03.png (+ _nrm_, _orm_), read by street_infected.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_human as BH  # noqa: E402
import detail as DT  # noqa: E402
import headscan as HS  # noqa: E402

ROOT = BH.ROOT
TEX = BH.TEX_DIR
SCANS = ROOT / "content" / "_cache" / "3dai" / "c2"
WORK = ROOT / "content" / "_cache" / "street_infected" / "heads"
SIZE = 2048                       # bake resolution; the game textures are 1024
VARIANTS = {"s1": "daniel", "s2": "okafor", "s3": "daniel", "s4": "okafor"}
# compose_head settings: wet faces (constant weeping), no lead-specific fixes
COMPOSE = {"s1": dict(skin_age=0.55, sweat=0.35, nape_clean=0.035),
           "s2": dict(skin_age=0.45, sweat=0.35, nape_clean=0.035),
           "s3": dict(skin_age=0.8, sweat=0.3, nape_clean=0.035),
           "s4": dict(skin_age=0.25, sweat=0.35, nape_clean=0.035)}
T0 = time.time()


def log(*a):
    print(f"[street-heads {time.time() - T0:6.1f}s]", *a, flush=True)


def bake_variant(vid, base):
    name = f"street_{vid}"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cfg = BH.CFG[base]
    M = BH.MHChar(cfg)
    fit = {k: v for k, v in BH.load_fit(base).items()}
    fit.pop("scan_sim", None)                       # that similarity belongs to the lead's own scan
    scan = HS.import_scan(SCANS / f"{name}_head.glb")
    HS.scan_material_setup(scan)
    S = HS.verts(scan)
    rep = {"variant": vid, "base_head": base, "scan": f"content/_cache/3dai/c2/{name}_head.glb",
           "scan_vertices": int(len(S))}
    body, _, _ = HS.textured_body(base, M, fit)
    c_head = np.array(fit["center"], float)
    Pb, Ps, keep, s, R, t = HS.landmark_pairs(name, body, scan, c_head, "bake")
    Ps2 = HS.apply_similarity(Ps, s, R, t)
    S2 = HS.apply_similarity(S, s, R, t)
    res = np.linalg.norm(Ps2[keep] - Pb[keep], axis=1)
    rep.update(landmarks=int(len(keep)), similarity_scale=round(float(s), 5),
               landmark_residual_mm_mean=round(float(res.mean() * 1000), 2))
    log(name, f"similarity scale {s:.4f}, {len(keep)} landmarks, residual {res.mean() * 1000:.2f} mm")
    HS.set_verts(scan, S2 + HS.rbf_warp(S2, Ps2[keep], Pb[keep] - Ps2[keep], radius=0.06))
    bpy.data.objects.remove(body, do_unlink=True)
    body, head_face, headw = BH.build_fitted_body(M, fit)
    out = {}
    for kind, key in (("DIFFUSE", "c"), ("NORMAL", "n"), ("ROUGHNESS", "r")):
        out[f"tight_{key}"] = HS.bake_pass(body, scan, kind, 0.004, 0.012, "tight", size=SIZE)
        out[f"wide_{key}"] = HS.bake_pass(body, scan, kind, 0.035, 0.10, "wide", size=SIZE)
    np.savez_compressed(TEX / f"{name}_d03_bakes.npz",
                        tight_c=(np.clip(out["tight_c"], 0, 1) * 255).astype(np.uint8),
                        wide_c=(np.clip(out["wide_c"], 0, 1) * 255).astype(np.uint8),
                        tight_n=(np.clip(out["tight_n"], 0, 1) * 65535).astype(np.uint16),
                        wide_n=(np.clip(out["wide_n"], 0, 1) * 65535).astype(np.uint16),
                        tight_r=(np.clip(out["tight_r"], 0, 1) * 255).astype(np.uint8),
                        wide_r=(np.clip(out["wide_r"], 0, 1) * 255).astype(np.uint8))
    uv = np.empty(len(body.data.loops) * 2, np.float32)
    body.data.uv_layers.active.data.foreach_get("uv", uv)
    np.savez_compressed(TEX / f"{name}_d03_uvgeom.npz", uv=uv.reshape(-1, 2), G=fit["G3"][:13380],
                        head_face=head_face, headw=headw, lm_body=Pb, lm_keep=keep)
    ccfg = dict(COMPOSE[vid])
    fit["lm3d"] = Pb              # this scan's landmarks, on the base head (regional maps: nose, brows, lips...)
    tone = DT.compose_head(name, ccfg, M, fit, rep)
    for suf in ("_skin_head_d03_raw.png", "_skin_head_nrm_d03_raw.png"):      # new composite: new raw copy
        (TEX / f"{name}{suf}").unlink(missing_ok=True)
    rep["skin_tone_rgb"] = [round(float(x), 1) for x in tone]
    return rep


def smooth_scalp(vid, base, rep):
    """The scans' hair bakes into high-frequency stripes on the scalp (the street infected have no hair cards to
    cover it).  Behind the hairline and behind the ears, colour is smoothed inside the head island (normalised
    convolution, so nothing bleeds in from outside the island) with a little strand noise added back, and the
    normal map is flattened.  The face itself is left untouched."""
    import cv2
    name = f"street_{vid}"
    M = BH.MHChar(BH.CFG[base])
    fit = BH.load_fit(base)
    g = np.load(TEX / f"{name}_d03_uvgeom.npz")
    faces = M.body_faces
    starts = DT.loop_starts(faces)
    sel = np.where(g["head_face"])[0]
    ap = TEX / f"{name}_skin_head_d03.png"
    npth = TEX / f"{name}_skin_head_nrm_d03.png"
    raw_a, raw_n = TEX / f"{name}_skin_head_d03_raw.png", TEX / f"{name}_skin_head_nrm_d03_raw.png"
    if not raw_a.exists():                        # keep the composite once, so a re-run never smooths twice
        raw_a.write_bytes(ap.read_bytes())
        raw_n.write_bytes(npth.read_bytes())
    alb = cv2.cvtColor(cv2.imread(str(raw_a)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    nrm = cv2.cvtColor(cv2.imread(str(raw_n)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    size = alb.shape[0]
    P, cov = DT.raster(faces, g["uv"], starts, fit["G3"][:13380], 1024, sel)
    P = cv2.resize(P, (size, size), interpolation=cv2.INTER_LINEAR)
    isl = cv2.resize(cov.astype(np.uint8), (size, size), interpolation=cv2.INTER_NEAREST).astype(np.float32)
    lm = g["lm_body"]
    ok = lambda i: i < len(lm) and not np.isnan(lm[i]).any()
    ear_y = float(np.mean([lm[i][1] for i in (234, 454) if ok(i)]))
    hair_z = float(lm[10][2]) if ok(10) else float(np.nanmax(P[..., 2])) - 0.06
    ss = lambda a, b, x: np.clip((x - a) / (b - a), 0, 1) ** 2 * (3 - 2 * np.clip((x - a) / (b - a), 0, 1))
    # head frame: +Y is the face direction, Z up.  Hair zone = behind the face contour at ear level, above the
    # top-of-forehead landmark, and the temples (lateral, above the ear, behind the brow)
    brow_y = float(lm[105][1]) if ok(105) else ear_y + 0.05
    ear_z = float(np.mean([lm[i][2] for i in (234, 454) if ok(i)]))
    back = 1.0 - ss(ear_y - 0.012, ear_y + 0.004, P[..., 1])
    top = ss(hair_z - 0.008, hair_z + 0.008, P[..., 2])
    temple = ss(0.046, 0.058, np.abs(P[..., 0])) * ss(ear_z + 0.006, ear_z + 0.022, P[..., 2]) * \
        (1.0 - ss(brow_y - 0.03, brow_y - 0.012, P[..., 1]))
    w = np.maximum(np.maximum(back, top), temple) * isl
    w = cv2.GaussianBlur(w, (0, 0), 3.0)[..., None]
    sig = size / 2048 * 6.0
    num = cv2.GaussianBlur(alb * isl[..., None], (0, 0), sig)
    den = cv2.GaussianBlur(isl, (0, 0), sig)[..., None]
    smooth = num / np.maximum(den, 1e-4)
    rng = np.random.default_rng(int(vid[1:]))
    strands = cv2.GaussianBlur(rng.random((size, size)).astype(np.float32), (0, 0), 0.8)
    strands = cv2.resize(cv2.resize(strands, (size, size // 6)), (size, size))          # short streaks
    smooth = smooth * (1.0 + 0.16 * (strands[..., None] - 0.5))
    out = np.clip(alb * (1 - w) + smooth * w, 0, 1)
    flat = np.array([0.5, 0.5, 1.0], np.float32)
    nrm = nrm * (1 - 0.85 * w) + flat * 0.85 * w
    cv2.imwrite(str(ap), cv2.cvtColor((out * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR))
    cv2.imwrite(str(npth), cv2.cvtColor((np.clip(nrm, 0, 1) * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR))
    cv2.imwrite(str(WORK / f"{name}_scalp_mask.png"), (np.clip(w[..., 0], 0, 1) * 255).astype(np.uint8))
    rep["scalp_smoothed_fraction"] = round(float((w[..., 0] > 0.5).sum() / max(isl.sum(), 1)), 3)
    log(name, "scalp smoothed", rep["scalp_smoothed_fraction"])


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    only = argv[argv.index("--only") + 1].split(",") if "--only" in argv else None
    WORK.mkdir(parents=True, exist_ok=True)
    HS.SHOTS = WORK                                   # landmark renders stay in the cache, not in media/
    rp = WORK / "street_heads_report.json"
    report = json.loads(rp.read_text()) if rp.exists() else {}
    for vid, base in VARIANTS.items():
        if only and vid not in only:
            continue
        if not (SCANS / f"street_{vid}_head.glb").exists():
            log(f"no scan for {vid}, skipped")
            continue
        if "--scalp-only" not in argv:
            report[vid] = bake_variant(vid, base)
        smooth_scalp(vid, base, report.setdefault(vid, {}))
        rp.write_text(json.dumps(report, indent=1))
        log(vid, "done")


if __name__ == "__main__":
    main()
