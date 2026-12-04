"""Street infected for Chapter 2 (Blender 5.x, headless).

    xvfb-run -a python3 -I tools/blender/human/street_infected.py [--only s1,s2]

The two Category 1 characters are both fitted on the CC0 MakeHuman hm08 base: same 13,380-vertex body topology,
same UV layout, same 114-bone rig.  That makes new, anonymous people cheap to derive:

  shape    body, eyes and rest skeleton are blended between the female (Okafor) and male (Daniel) fits with
           weight t, so every variant has its own face, height and build and resembles neither source
  dress    the body albedo is re-dressed: clothing pixels (anything that is not skin) are recoloured per
           variant (top / bottom colour, shading kept), then grime, blood and wear are layered on
  skin     infected pallor (desaturated, grey-cold).  Each variant has its own face: a 3D AI Studio head scan
           baked onto the shared head UVs by street_heads.py (albedo, normal, ORM); the body skin is re-toned
           to that face.  Without the baked head it falls back to the t-blend of both leads' heads
  budget   face parts (teeth, tongue, gums, lashes, brows, tear line) and hair cards are dropped; the body is
           decimated to ~6.5k triangles, eyes to ~300; textures 1024 / 512 px
  clips    the infected clip set (walk, run, attack, stagger, idle, search, turn, kneel_weep, kneel_rise, clutch_head)

Output: content/characters/street_infected/street_<id>.glb, a distance LOD street_<id>_lo.glb (~1.4k
triangles, same skeleton and clips) and street_report.json.  Source characters unchanged.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[3]
CH = ROOT / "content" / "characters"
SRC_F = CH / "infected_nurse" / "source" / "infected_nurse_rig.blend"
SRC_M = CH / "daniel_kane" / "source" / "daniel_kane_rig.blend"
TEXC = ROOT / "content" / "_cache" / "human_tex"
WORK = ROOT / "content" / "_cache" / "street_infected"
OUT = CH / "street_infected"

# t: 0 = female fit, 1 = male fit.  top / bottom: linear-ish sRGB clothing colours.
VARIANTS = [
    dict(id="s1", t=0.80, base="daniel", top=(0.15, 0.165, 0.21), bottom=(0.11, 0.11, 0.12), grime=0.55, blood=0.45, seed=1),
    dict(id="s2", t=0.28, base="okafor", top=(0.31, 0.12, 0.11), bottom=(0.24, 0.24, 0.25), grime=0.50, blood=0.30, seed=2),
    dict(id="s3", t=0.62, base="daniel", top=(0.24, 0.245, 0.18), bottom=(0.10, 0.10, 0.105), grime=0.60, blood=0.25, seed=3),
    dict(id="s4", t=0.42, base="okafor", top=(0.40, 0.37, 0.31), bottom=(0.20, 0.16, 0.13), grime=0.55, blood=0.55, seed=4),
]
KEEP_CLIPS = {"idle", "walk", "run", "attack", "stagger", "search", "turn", "kneel_weep", "kneel_rise", "clutch_head"}
DROP = ["brows", "gums_lower", "gums_upper", "hair", "hair_cards", "hair_cards_lod", "lashes", "tearline",
        "teeth_lower", "teeth_upper", "tongue", "fp_arms"]
BODY_TRIS = 6500
EYE_TRIS = 300
LO_TRIS = 1400
TEX_BODY, TEX_HEAD, TEX_AUX = 1024, 1024, 512
T0 = time.time()


def log(*a):
    print(f"[street {time.time() - T0:5.1f}s]", *a, flush=True)


# ------------------------------------------------------------------ source data
def grab_male():
    bpy.ops.wm.open_mainfile(filepath=str(SRC_M))
    out = {}
    for n in ("body", "eye_l", "eye_r"):
        o = bpy.data.objects[n]
        co = np.zeros(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", co)
        out[n] = co.reshape(-1, 3)
    out["bones"] = {b.name: (np.array(b.head_local), np.array(b.tail_local)) for b in bpy.data.objects["rig"].data.bones}
    return out


# ------------------------------------------------------------------ textures
def load_rgb(name, size):
    im = Image.open(TEXC / name).convert("RGB")
    if im.size[0] != size:
        im = im.resize((size, size), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def noise(size, rng, scale, octaves=4):
    """Value noise (sum of upsampled random grids), 0..1."""
    acc = np.zeros((size, size), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        n = max(2, int(size / scale * (2 ** o)))
        g = Image.fromarray((rng.random((n, n)) * 255).astype(np.uint8)).resize((size, size), Image.BICUBIC)
        acc += np.asarray(g).astype(np.float32) / 255.0 * amp
        tot += amp
        amp *= 0.5
    return acc / tot


def splats(size, rng, count, rmin, rmax):
    """Blood: clustered droplets and smears, 0..1 mask."""
    im = Image.new("L", (size, size), 0)
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    for _ in range(count):
        cx, cy = rng.uniform(0.1, 0.9) * size, rng.uniform(0.04, 0.62) * size
        for _k in range(int(rng.integers(4, 18))):
            r = rng.uniform(rmin, rmax) * size
            x, y = cx + rng.normal(0, 0.03) * size, cy + rng.normal(0, 0.03) * size
            d.ellipse([x - r, y - r * rng.uniform(0.6, 2.4), x + r, y + r], fill=int(rng.uniform(150, 255)))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32) / 255.0


def lum(c):
    return c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114


def skin_mask(c, base):
    """1 on skin, 0 on clothing.  Okafor's scrubs are blue (r < b); Daniel's clothes are grey (r ~ b);
    skin is warm (r clearly above b)."""
    L = lum(c) + 1e-4
    warm = (c[..., 0] - c[..., 2]) / L
    lo, hi = (0.06, 0.16) if base == "okafor" else (0.10, 0.22)
    return smoothstep(lo, hi, warm)


def pallor(c, amount=0.6):
    L = lum(c)[..., None]
    grey = np.concatenate([L * 0.96, L * 0.97, L * 1.0], axis=-1)
    out = c * (1 - amount) + grey * amount
    return out * 0.92


def make_body_tex(v, rng):
    size = TEX_BODY
    c = load_rgb(f"{v['base']}_skin_body_d03.png", size)
    sk = skin_mask(c, v["base"])[..., None]
    cloth = 1.0 - sk
    L = lum(c)[..., None]
    Lc = float((L[..., 0] * cloth[..., 0]).sum() / max(cloth.sum(), 1.0))
    shade = np.clip(L / max(Lc, 1e-3), 0.3, 1.35)
    yy = np.linspace(0, 1, size)[:, None, None]
    top_w = 1.0 - smoothstep(0.585, 0.615, yy)                   # MakeHuman layout: torso above, legs below
    col = np.array(v["top"])[None, None] * top_w + np.array(v["bottom"])[None, None] * (1 - top_w)
    dressed = col * shade
    dl = lum(dressed)[..., None]
    dressed = dressed * 0.75 + dl * 0.25                                # worn, sun-faded fabric
    # shoes over the feet islands (bottom-left of the MakeHuman layout)
    xx = np.linspace(0, 1, size)[None, :, None]
    shoe = smoothstep(0.80, 0.83, yy) * (1.0 - smoothstep(0.36, 0.39, xx))
    dressed = dressed * (1 - shoe) + np.array([0.05, 0.045, 0.04]) * np.clip(shade, 0.5, 1.3) * shoe
    cloth = np.maximum(cloth, shoe)
    sk = 1.0 - cloth
    # wear: dirt patches, darker hems, a little fading
    g = noise(size, rng, 90.0)[..., None]
    dirt = smoothstep(0.45, 0.85, g) * v["grime"]
    dressed = dressed * (1 - 0.55 * dirt) + np.array([0.09, 0.075, 0.06]) * 0.55 * dirt
    if own_head(v):                   # re-tone the body skin to the variant's own face, same pallor as the head
        tone = np.asarray(head_tone(v), np.float32) / 255.0
        w = sk[..., 0] > 0.9
        ratio = np.clip(tone / np.maximum(np.median(c[w], 0), 1e-3), 0.6, 1.6) if w.any() else np.ones(3)
        skin = pallor(np.clip(c * ratio[None, None], 0, 1), 0.38)
    else:
        skin = pallor(c, 0.62)
    skin_dirt = smoothstep(0.55, 0.9, noise(size, rng, 60.0))[..., None] * v["grime"] * 0.6
    skin = skin * (1 - 0.5 * skin_dirt) + np.array([0.12, 0.1, 0.09]) * 0.5 * skin_dirt
    out = skin * sk + dressed * cloth
    b = splats(size, rng, int(10 + 30 * v["blood"]), 0.0015, 0.007)[..., None] * v["blood"]
    out = out * (1 - b) + np.array([0.16, 0.015, 0.012]) * b
    return np.clip(out, 0, 1)


def own_head(v):
    """The variant's own baked face (tools/blender/human/street_heads.py), if it has been built."""
    p = TEXC / f"street_{v['id']}_skin_head_d03.png"
    return p if p.exists() else None


def head_tone(v):
    """Median face skin tone (sRGB 0-255) measured by detail.compose_head for the variant's own head."""
    rp = WORK / "heads" / "street_heads_report.json"
    rep = json.loads(rp.read_text()).get(v["id"], {}) if rp.exists() else {}
    return rep.get("skin_tone_rgb", [180.0, 140.0, 120.0])


def make_head_tex(v, rng):
    size = TEX_HEAD
    if own_head(v):                                  # its own scanned face: lighter pallor keeps the identity
        c = load_rgb(own_head(v).name, size)
        c = pallor(c, 0.38)
    else:                                            # fallback: the t-blend of both leads' heads
        a = load_rgb("okafor_skin_head_d04.png" if (TEXC / "okafor_skin_head_d04.png").exists() else "okafor_skin_head_d03.png", size)
        b = load_rgb("daniel_skin_head_d03.png", size)
        c = a * (1 - v["t"]) + b * v["t"]
        c = pallor(c, 0.55)
    d = smoothstep(0.5, 0.9, noise(size, rng, 50.0))[..., None] * v["grime"] * 0.7
    c = c * (1 - 0.45 * d) + np.array([0.1, 0.085, 0.075]) * 0.45 * d
    return np.clip(c, 0, 1)


def save(arr, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)).save(path)
    return path


def aux_map(name, size):
    """Normal / ORM maps resized for the street budget (cached)."""
    src = TEXC / name
    dst = WORK / f"{size}_{name}"
    if not dst.exists() and src.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        Image.open(src).convert("RGB").resize((size, size), Image.LANCZOS).save(dst)
    return dst if dst.exists() else None


# ------------------------------------------------------------------ assembly
def set_image(mat, kind, path):
    """kind: base / normal / orm - replace the image of the matching texture node."""
    if path is None:
        return
    img = bpy.data.images.load(str(path), check_existing=False)
    if kind != "base":
        img.colorspace_settings.name = "Non-Color"
    for n in mat.node_tree.nodes:
        if n.type != "TEX_IMAGE" or n.image is None:
            continue
        nm = n.image.name.lower()
        is_nrm, is_orm = "_nrm" in nm, "_orm" in nm
        if (kind == "normal" and is_nrm) or (kind == "orm" and is_orm) or (kind == "base" and not is_nrm and not is_orm):
            n.image = img


def lerp_bones(rig, male_bones, t):
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    for b in eb:
        if b.name not in male_bones:
            continue
        roll = b.roll
        mh, mt = male_bones[b.name]
        b.head = tuple(np.array(b.head) * (1 - t) + mh * t)
        b.tail = tuple(np.array(b.tail) * (1 - t) + mt * t)
        b.roll = roll
    bpy.ops.object.mode_set(mode="OBJECT")


def lerp_mesh(o, male_co, t):
    co = np.zeros(len(o.data.vertices) * 3)
    o.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3) * (1 - t) + male_co * t
    o.data.vertices.foreach_set("co", co.ravel())
    o.data.update()


def decimate(o, target):
    tris = sum(len(p.vertices) - 2 for p in o.data.polygons)
    if tris <= target:
        return tris
    mod = o.modifiers.new("dec", "DECIMATE")
    mod.ratio = target / tris
    mod.use_collapse_triangulate = True
    with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
        bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
        bpy.ops.object.modifier_apply(modifier=mod.name)
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def build(v, male):
    rng = np.random.default_rng(v["seed"])
    bpy.ops.wm.open_mainfile(filepath=str(SRC_F))
    for n in DROP:
        o = bpy.data.objects.get(n)
        if o is not None:
            bpy.data.objects.remove(o, do_unlink=True)
    rig = bpy.data.objects["rig"]
    body = bpy.data.objects["body"]
    t = v["t"]
    lerp_bones(rig, male["bones"], t)
    for n in ("body", "eye_l", "eye_r"):
        lerp_mesh(bpy.data.objects[n], male[n], t)
    # textures
    bt = save(make_body_tex(v, rng), WORK / f"street_{v['id']}_body.png")
    ht = save(make_head_tex(v, rng), WORK / f"street_{v['id']}_head.png")
    near = "daniel" if t >= 0.5 else "okafor"
    for mat in body.data.materials:
        if mat.name == "skin_body":
            set_image(mat, "base", bt)
            set_image(mat, "normal", aux_map(f"{v['base']}_skin_body_nrm_d03.png", TEX_AUX))
            set_image(mat, "orm", aux_map(f"{v['base']}_skin_body_orm_d03.png", TEX_AUX))
        elif mat.name == "skin_head":
            hn = f"street_{v['id']}" if own_head(v) else near
            set_image(mat, "base", ht)
            set_image(mat, "normal", aux_map(f"{hn}_skin_head_nrm_d03.png", TEX_AUX))
            set_image(mat, "orm", aux_map(f"{hn}_skin_head_orm_d03.png", TEX_AUX))
    for img in bpy.data.images:
        if img.users and img.size[0] > TEX_BODY:
            img.scale(TEX_BODY, TEX_BODY)
    # budget
    rep = dict(t=t, base=v["base"], body_tris=decimate(body, BODY_TRIS),
               eye_tris=[decimate(bpy.data.objects[n], EYE_TRIS) for n in ("eye_l", "eye_r")])
    # clips
    ad = rig.animation_data
    if ad is not None:
        for tr in list(ad.nla_tracks):
            names = {s.action.name for s in tr.strips if s.action}
            if names and not (names & KEEP_CLIPS):
                ad.nla_tracks.remove(tr)
    for a in list(bpy.data.actions):
        if a.name not in KEEP_CLIPS:
            bpy.data.actions.remove(a)
    rep["clips"] = sorted(a.name for a in bpy.data.actions)
    zs = [rig.matrix_world @ b.head_local for b in rig.data.bones]
    rep["height_m"] = round(max(v_.z for v_ in (body.matrix_world @ vv.co for vv in body.data.vertices)), 3)
    rep["bones"] = len(zs)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"street_{v['id']}.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB",
        export_animations=True, export_animation_mode="NLA_TRACKS",
        export_skins=True, export_morph=False, export_tangents=True,
        export_vertex_color="ACTIVE", export_all_vertex_colors=False,
        export_image_format="JPEG", export_jpeg_quality=84,
        export_def_bones=True, export_force_sampling=True, export_frame_step=2,
        export_all_influences=False, export_yup=True, export_apply=False)
    rep["bytes"] = path.stat().st_size
    # distance LOD: ~1.4k-triangle body, no eyes (sub-pixel beyond ~25 m), 256 px textures
    for n in ("eye_l", "eye_r"):
        bpy.data.objects.remove(bpy.data.objects[n], do_unlink=True)
    rep["lo_body_tris"] = decimate(body, LO_TRIS)
    for img in bpy.data.images:
        if img.users and img.size[0] > 256:
            img.scale(256, 256)
    lo = OUT / f"street_{v['id']}_lo.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(lo), export_format="GLB",
        export_animations=True, export_animation_mode="NLA_TRACKS",
        export_skins=True, export_morph=False, export_tangents=False,
        export_vertex_color="ACTIVE", export_all_vertex_colors=False,
        export_image_format="JPEG", export_jpeg_quality=80,
        export_def_bones=True, export_force_sampling=True, export_frame_step=2,
        export_all_influences=False, export_yup=True, export_apply=False)
    rep["lo_bytes"] = lo.stat().st_size
    return rep


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    only = argv[argv.index("--only") + 1].split(",") if "--only" in argv else None
    male = grab_male()
    rp = OUT / "street_report.json"
    report = json.loads(rp.read_text()) if rp.exists() else {}
    for v in VARIANTS:
        if only and v["id"] not in only:
            continue
        report[v["id"]] = build(v, male)
        log(v["id"], report[v["id"]])
    report["_source"] = ("Derived from the project's own CC0 MakeHuman-based characters (tools/blender/human); "
                         "see tools/blender/human/street_infected.py")
    OUT.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
