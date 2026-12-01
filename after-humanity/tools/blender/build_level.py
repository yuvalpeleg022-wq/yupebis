"""AFTER HUMANITY — level builder (Blender 5.x, headless).

    python3 -I tools/blender/build_level.py [--level awakening]

Reads tools/blender/levels/<level>.py and produces, in content/levels/<level>/:
  architecture.glb   room shells (one node per room: room_R1 ...), stairs, door frames
  custom_props.glb   procedurally modelled props, one root node per prop name
  layout.json        everything the runtime needs: colliders, doors, props,
                     lights, interactables, triggers, documents, nav bounds
  architecture.blend the editable Blender scene (git-ignored cache copy)

Textures: CC0 Poly Haven materials from content/_cache/polyhaven (see
tools/assets/fetch_polyhaven.py).  Signage/document textures are rendered with
PIL from redistributable fonts.
"""
from __future__ import annotations

import argparse
import importlib
import json
import math
import sys
from pathlib import Path

import bpy  # noqa: I001  (bpy must be imported before bmesh)
import bmesh
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent / "levels"))
CACHE_TEX = ROOT / "content" / "_cache" / "polyhaven" / "textures"
GEN_TEX = ROOT / "content" / "textures" / "generated"
FONT_SANS = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
FONT_BOLD = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_HAND = "/usr/share/fonts/truetype/freefont/FreeSansOblique.ttf"


def log(*a):
    print("[level]", *a, flush=True)


# =================================================================== materials
_mats: dict[str, bpy.types.Material] = {}
_tiles: dict[str, float] = {}


def _img(path: Path, non_color=False):
    img = bpy.data.images.load(str(path), check_existing=True)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def pbr_material(key: str, MATERIALS: dict) -> bpy.types.Material:
    if key in _mats:
        return _mats[key]
    tex, tile, tint, _ = MATERIALS[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    d = CACHE_TEX / tex
    diff = next(d.glob(f"{tex}_diff_*"), None)
    nor = next(d.glob(f"{tex}_nor_*"), None)
    rough = next(d.glob(f"{tex}_rough_*"), None)
    metal = next(d.glob(f"{tex}_metal_*"), None)
    if diff:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(diff)
        nt.links.new(n.outputs["Color"], bsdf.inputs["Base Color"])
    if rough:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(rough, True)
        nt.links.new(n.outputs["Color"], bsdf.inputs["Roughness"])
    if metal:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(metal, True)
        nt.links.new(n.outputs["Color"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Metallic"].default_value = 0.0
    if nor:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(nor, True)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    _mats[key] = m
    _tiles[key] = tile
    return m


def color_material(key, rgb, rough=0.6, metal=0.0, emit=None, emit_strength=1.0, alpha=1.0):
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_strength
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = "BLENDED"
    _mats[key] = m
    _tiles[key] = 1.0
    return m


def image_material(key, image_path, rough=0.7, emit_strength=0.0, alpha=False):
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = _img(Path(image_path))
    nt.links.new(n.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    if alpha:
        nt.links.new(n.outputs["Alpha"], b.inputs["Alpha"])
        m.surface_render_method = "BLENDED"
    if emit_strength > 0:
        nt.links.new(n.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit_strength
    _mats[key] = m
    _tiles[key] = 0.0          # 0 = keep 0..1 UVs (decal / label)
    return m


# ================================================================ mesh builder
class MeshBuilder:
    """Accumulates boxes/quads into one bmesh with per-face materials and world UVs."""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.mats: list[bpy.types.Material] = []

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def box(self, x0, y0, z0, x1, y1, z1, mat, faces="all", tile=None, uv01=False):
        if x1 - x0 < 1e-5 or y1 - y0 < 1e-5 or z1 - z0 < 1e-5:
            return
        bm = self.bm
        v = [bm.verts.new(p) for p in (
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))]
        quads = {
            "-z": (0, 3, 2, 1), "+z": (4, 5, 6, 7), "-y": (0, 1, 5, 4),
            "+y": (2, 3, 7, 6), "-x": (3, 0, 4, 7), "+x": (1, 2, 6, 5)}
        mi = self._mi(mat)
        t = tile if tile is not None else _tiles.get(mat.name, 1.0)
        for k, q in quads.items():
            if faces != "all" and k not in faces:
                continue
            f = bm.faces.new([v[i] for i in q])
            f.material_index = mi
            f.smooth = False
            self._uv(f, k, t, uv01, (x0, y0, z0, x1, y1, z1))

    def _uv(self, f, k, t, uv01, bounds):
        x0, y0, z0, x1, y1, z1 = bounds
        for loop in f.loops:
            x, y, z = loop.vert.co
            if uv01:
                if k in ("-y", "+y"):
                    u, w = (x - x0) / max(x1 - x0, 1e-6), (z - z0) / max(z1 - z0, 1e-6)
                    if k == "+y":
                        u = 1 - u
                elif k in ("-x", "+x"):
                    u, w = (y - y0) / max(y1 - y0, 1e-6), (z - z0) / max(z1 - z0, 1e-6)
                    if k == "-x":
                        u = 1 - u
                else:
                    u, w = (x - x0) / max(x1 - x0, 1e-6), (y - y0) / max(y1 - y0, 1e-6)
                loop[self.uv].uv = (u, w)
                continue
            t = t or 1.0
            if k in ("-z", "+z"):
                loop[self.uv].uv = (x / t, y / t)
            elif k in ("-y", "+y"):
                loop[self.uv].uv = (x / t, z / t)
            else:
                loop[self.uv].uv = (y / t, z / t)

    def cylinder(self, cx, cy, z0, z1, r, mat, seg=12, axis="z", tile=0.5):
        bm = self.bm
        mi = self._mi(mat)
        ring0, ring1 = [], []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            ca, sa = math.cos(a) * r, math.sin(a) * r
            if axis == "z":
                ring0.append(bm.verts.new((cx + ca, cy + sa, z0)))
                ring1.append(bm.verts.new((cx + ca, cy + sa, z1)))
            elif axis == "x":
                ring0.append(bm.verts.new((z0, cx + ca, cy + sa)))
                ring1.append(bm.verts.new((z1, cx + ca, cy + sa)))
            else:
                ring0.append(bm.verts.new((cx + ca, z0, cy + sa)))
                ring1.append(bm.verts.new((cx + ca, z1, cy + sa)))
        for i in range(seg):
            j = (i + 1) % seg
            f = bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
            f.material_index = mi
            f.smooth = True
            for li, loop in enumerate(f.loops):
                uu = (i + (1 if li in (1, 2) else 0)) / seg
                vv = 0 if li in (0, 1) else (z1 - z0) / tile
                loop[self.uv].uv = (uu, vv)
        for ring, rev in ((ring0, True), (ring1, False)):
            f = bm.faces.new(list(reversed(ring)) if rev else ring)
            f.material_index = mi
            for loop in f.loops:
                loop[self.uv].uv = (0.5, 0.5)

    def to_object(self, collection, origin=(0, 0, 0)):
        me = bpy.data.meshes.new(self.name)
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(self.name, me)
        collection.objects.link(ob)
        if origin != (0, 0, 0):
            me.transform(Matrix.Translation(Vector(origin) * -1))
            ob.location = origin
        return ob


# ============================================================ texture helpers
def gen_textures():
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    import random
    GEN_TEX.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(41)

    def font(p, s):
        return ImageFont.truetype(p, s)

    out = {}
    # institute sign
    im = Image.new("RGB", (1024, 256), (28, 34, 38))
    d = ImageDraw.Draw(im)
    d.text((40, 30), "CALDER INSTITUTE", font=font(FONT_BOLD, 92), fill=(205, 210, 205))
    d.text((44, 150), "SUBLEVEL B  —  CLINICAL RECOVERY", font=font(FONT_SANS, 44), fill=(150, 170, 160))
    im = im.filter(ImageFilter.GaussianBlur(0.6))
    for _ in range(900):
        x, y = rnd.randrange(1024), rnd.randrange(256)
        d.point((x, y), fill=(20, 22, 24))
    out["sign_calder"] = GEN_TEX / "sign_calder.png"
    im.save(out["sign_calder"])
    # exit sign
    im = Image.new("RGB", (512, 192), (12, 140, 52))
    d = ImageDraw.Draw(im)
    d.text((88, 30), "EXIT", font=font(FONT_BOLD, 120), fill=(235, 255, 240))
    out["exit_sign"] = GEN_TEX / "exit_sign.png"
    im.save(out["exit_sign"])
    # diagram poster
    im = Image.new("RGB", (768, 1024), (226, 222, 205))
    d = ImageDraw.Draw(im)
    d.rectangle((20, 20, 748, 140), fill=(180, 30, 30))
    d.text((40, 45), "EMERGENCY POWER", font=font(FONT_BOLD, 64), fill=(250, 240, 230))
    lines = ["SUBLEVEL B  -  RESTORE PROCEDURE", "", "1.  MAIN breaker  ->  OFF", "",
             "2.  BUS A  ->  ON", "     BUS C  ->  ON", "", "     BUS B feeds Sublevel C", "     FLOODED  -  KEEP OFF", "",
             "3.  Generator START  ->  PULL", "", "4.  MAIN breaker  ->  ON"]
    for i, ln in enumerate(lines):
        d.text((50, 190 + i * 58), ln, font=font(FONT_MONO, 38), fill=(30, 30, 30))
    im = im.filter(ImageFilter.GaussianBlur(0.4))
    out["diagram_poster"] = GEN_TEX / "diagram_poster.png"
    im.save(out["diagram_poster"])
    # generic paper with typed lines
    im = Image.new("RGB", (512, 700), (232, 228, 214))
    d = ImageDraw.Draw(im)
    for i in range(22):
        w = rnd.randint(200, 430)
        d.rectangle((40, 60 + i * 27, 40 + w, 66 + i * 27), fill=(90, 90, 95))
    im = im.filter(ImageFilter.GaussianBlur(1.0))
    out["paper"] = GEN_TEX / "paper.png"
    im.save(out["paper"])
    # notice board (several papers)
    im = Image.new("RGB", (1024, 640), (120, 92, 60))
    d = ImageDraw.Draw(im)
    for (x, y, w, h, c) in [(40, 40, 260, 340, (235, 232, 220)), (330, 60, 300, 230, (240, 220, 120)),
                            (660, 30, 320, 380, (230, 230, 230)), (360, 320, 260, 280, (225, 235, 240)),
                            (60, 410, 250, 200, (240, 200, 200))]:
        d.rectangle((x, y, x + w, y + h), fill=c)
        for i in range(8):
            d.rectangle((x + 16, y + 30 + i * 24, x + w - rnd.randint(20, 90), y + 36 + i * 24), fill=(70, 70, 70))
    d.text((680, 50), "DIRECTORATE", font=font(FONT_BOLD, 34), fill=(150, 20, 20))
    d.text((680, 92), "SHELTER IN PLACE", font=font(FONT_BOLD, 30), fill=(30, 30, 30))
    d.text((345, 75), "PHASE II HOTLINE", font=font(FONT_BOLD, 26), fill=(40, 40, 40))
    out["notice_board"] = GEN_TEX / "notice_board.png"
    im.save(out["notice_board"])
    # child's crayon moth drawing (memory anchor)
    im = Image.new("RGB", (512, 512), (244, 240, 228))
    d = ImageDraw.Draw(im)
    cx, cy = 256, 250
    for side in (-1, 1):
        d.ellipse((cx + side * 20 - (130 if side < 0 else 0), cy - 120, cx + side * 20 + (0 if side < 0 else 130), cy + 20),
                  outline=(120, 90, 160), width=9, fill=(200, 180, 225))
        d.ellipse((cx + side * 20 - (100 if side < 0 else 0), cy + 10, cx + side * 20 + (0 if side < 0 else 100), cy + 120),
                  outline=(120, 90, 160), width=9, fill=(225, 200, 150))
    d.ellipse((cx - 22, cy - 110, cx + 22, cy + 130), fill=(90, 70, 60))
    d.line((cx - 8, cy - 110, cx - 50, cy - 170), fill=(60, 50, 40), width=6)
    d.line((cx + 8, cy - 110, cx + 50, cy - 170), fill=(60, 50, 40), width=6)
    d.ellipse((380, 40, 470, 130), fill=(250, 210, 60))
    d.text((60, 430), "for daddy", font=font(FONT_HAND, 54), fill=(220, 80, 80))
    out["moth_drawing"] = GEN_TEX / "moth_drawing.png"
    im.save(out["moth_drawing"])
    # bloody handprints / smears (RGBA)
    im = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for hx, hy, ang in [(170, 140, -10), (330, 180, 15), (240, 260, 5)]:
        col = (70, 8, 6, 235)
        d.ellipse((hx - 38, hy - 30, hx + 38, hy + 46), fill=col)
        for i in range(4):
            fx = hx - 33 + i * 22
            d.rounded_rectangle((fx, hy - 95 + abs(i - 1.5) * 12, fx + 15, hy - 20), 7, fill=col)
        d.rounded_rectangle((hx + 32, hy - 20, hx + 50, hy + 20), 8, fill=col)
        for k in range(6):  # downward smear
            x = hx - 30 + k * 12
            d.line((x, hy + 40, x + rnd.randint(-4, 4), hy + 40 + rnd.randint(80, 220)), fill=(60, 6, 5, 160), width=rnd.randint(4, 9))
    im = im.filter(ImageFilter.GaussianBlur(1.2))
    out["handprints"] = GEN_TEX / "handprints.png"
    im.save(out["handprints"])
    # blood trail / stain decal
    im = Image.new("RGBA", (512, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i in range(40):
        x = 20 + i * 12 + rnd.randint(-5, 5)
        y = 128 + int(25 * math.sin(i * 0.3)) + rnd.randint(-6, 6)
        r = rnd.randint(6, 22)
        d.ellipse((x - r, y - r // 2, x + r, y + r // 2), fill=(55, 8, 6, rnd.randint(120, 210)))
    im = im.filter(ImageFilter.GaussianBlur(2.0))
    out["blood_trail"] = GEN_TEX / "blood_trail.png"
    im.save(out["blood_trail"])
    # puddle (dark glossy, alpha)
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i in range(14):
        x, y, r = 128 + rnd.randint(-60, 60), 128 + rnd.randint(-40, 40), rnd.randint(25, 60)
        d.ellipse((x - r, y - r * 0.6, x + r, y + r * 0.6), fill=(18, 20, 22, 170))
    im = im.filter(ImageFilter.GaussianBlur(5))
    out["puddle"] = GEN_TEX / "puddle.png"
    im.save(out["puddle"])
    # tally marks (two deep scratches)
    im = Image.new("RGBA", (256, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for x in (100, 140):
        d.line((x, 18, x + 6, 110), fill=(205, 200, 190, 255), width=7)
        d.line((x + 2, 18, x + 8, 110), fill=(60, 55, 50, 255), width=2)
    out["tally_marks"] = GEN_TEX / "tally_marks.png"
    im.save(out["tally_marks"])
    # keycard
    im = Image.new("RGB", (512, 320), (235, 235, 230))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 512, 70), fill=(30, 70, 120))
    d.text((20, 12), "CALDER INSTITUTE", font=font(FONT_BOLD, 40), fill=(240, 240, 240))
    d.rectangle((24, 100, 170, 280), fill=(170, 160, 150))
    d.text((190, 110), "OKAFOR, M.", font=font(FONT_BOLD, 40), fill=(20, 20, 20))
    d.text((190, 165), "CLINICAL STAFF", font=font(FONT_SANS, 30), fill=(60, 60, 60))
    d.text((190, 215), "LEVEL 2 ACCESS", font=font(FONT_SANS, 30), fill=(150, 30, 30))
    out["keycard"] = GEN_TEX / "keycard.png"
    im.save(out["keycard"])
    # x-ray / brain scan light box
    im = Image.new("RGB", (512, 384), (20, 24, 28))
    d = ImageDraw.Draw(im)
    for k, cx in enumerate((130, 380)):
        d.ellipse((cx - 100, 60, cx + 100, 320), fill=(150, 165, 175))
        d.ellipse((cx - 85, 75, cx + 85, 305), fill=(95, 110, 120))
        for j in range(5):  # precise lesion pattern
            d.ellipse((cx - 20 + j * 9, 140 + j * 18, cx - 10 + j * 9, 150 + j * 18), fill=(15, 18, 20))
    im = im.filter(ImageFilter.GaussianBlur(2.0))
    out["xray"] = GEN_TEX / "xray.png"
    im.save(out["xray"])
    # patient monitor screen (dead with a red flat line)
    im = Image.new("RGB", (256, 192), (6, 14, 10))
    d = ImageDraw.Draw(im)
    d.line((10, 120, 246, 120), fill=(40, 200, 90), width=3)
    d.text((14, 12), "---", font=font(FONT_MONO, 40), fill=(200, 40, 40))
    out["monitor"] = GEN_TEX / "monitor.png"
    im.save(out["monitor"])
    return out


# ============================================================== custom props
def build_custom_props(coll, T, M):
    """Procedural props.  Each returns an object at the origin (base centre, facing +Y)."""
    built = {}
    white_metal = color_material("p_white_enamel", (0.78, 0.8, 0.78), 0.45, 0.2)
    steel = color_material("p_steel", (0.55, 0.56, 0.58), 0.35, 0.9)
    dark_steel = color_material("p_dark_steel", (0.12, 0.12, 0.13), 0.5, 0.8)
    rubber = color_material("p_rubber", (0.05, 0.05, 0.05), 0.8)
    vinyl = color_material("p_vinyl_mattress", (0.32, 0.42, 0.45), 0.55)
    sheet = color_material("p_sheet", (0.72, 0.74, 0.7), 0.85)
    wood = color_material("p_wood_laminate", (0.42, 0.33, 0.24), 0.55)
    plastic_y = color_material("p_bio_yellow", (0.85, 0.65, 0.06), 0.5)
    plastic_r = color_material("p_red", (0.6, 0.08, 0.06), 0.5)
    locker_paint = color_material("p_locker", (0.26, 0.33, 0.36), 0.5, 0.6)
    gen_green = M("green_metal")
    rust = M("rust_metal")
    debris = M("debris")
    ceiling = M("ceiling")
    door_paint = color_material("p_door_paint", (0.55, 0.6, 0.58), 0.5, 0.3)
    door_metal = color_material("p_door_metal", (0.35, 0.38, 0.4), 0.45, 0.7)
    q_door = color_material("p_door_quar", (0.75, 0.78, 0.74), 0.4, 0.4)
    glass = color_material("p_glass", (0.6, 0.7, 0.72), 0.05, 0.0, alpha=0.3)
    curtain = color_material("p_curtain", (0.55, 0.62, 0.6), 0.2, 0.0, alpha=0.28)
    lens_red = color_material("p_lens_red", (1, 0.1, 0.05), 0.3, emit=(1, 0.12, 0.06), emit_strength=6)
    lens_amber = color_material("p_lens_amber", (1, 0.5, 0.15), 0.3, emit=(1, 0.5, 0.15), emit_strength=5)
    lens_green = color_material("p_lens_green", (0.2, 1, 0.4), 0.3, emit=(0.2, 1, 0.4), emit_strength=5)
    raincoat = color_material("p_raincoat", (0.85, 0.65, 0.05), 0.35)
    beige = color_material("p_beige", (0.66, 0.62, 0.52), 0.6)
    concrete_dark = color_material("p_conc_dark", (0.28, 0.28, 0.27), 0.9)

    def tex_mat(key, img, emit=0.0, alpha=False, rough=0.7):
        return image_material(key, T[img], rough, emit, alpha)

    def mk(name):
        return MeshBuilder(name)

    def done(b):
        ob = b.to_object(coll)
        built[b.name] = ob
        return ob

    # hospital mattress + pillow + sheet (sits on old_bed_frame)
    b = mk("hospital_mattress")
    b.box(-0.45, -1.0, 0.0, 0.45, 1.0, 0.14, vinyl)
    b.box(-0.47, -0.95, 0.12, 0.47, 0.35, 0.155, sheet)
    b.box(-0.3, 0.62, 0.14, 0.3, 0.92, 0.25, sheet)
    done(b)
    # examination table
    b = mk("exam_table")
    b.box(-0.35, -0.95, 0.0, 0.35, 0.95, 0.62, white_metal)
    b.box(-0.37, -0.97, 0.62, 0.37, 0.97, 0.72, vinyl)
    b.box(-0.37, 0.45, 0.72, 0.37, 0.97, 0.80, vinyl)
    b.box(-0.30, -0.97, 0.80, 0.30, 0.97, 0.802, sheet)
    done(b)
    # IV stand
    b = mk("iv_stand")
    b.cylinder(0, 0, 0.0, 0.06, 0.28, dark_steel, 5)
    b.cylinder(0, 0, 0.06, 1.95, 0.012, steel, 8)
    b.box(-0.18, -0.01, 1.9, 0.18, 0.01, 1.92, steel)
    b.box(0.08, -0.04, 1.62, 0.20, 0.0, 1.86, glass)
    done(b)
    # patient monitor on a rolling stand
    b = mk("patient_monitor")
    b.cylinder(0, 0, 0.0, 0.05, 0.26, dark_steel, 5)
    b.cylinder(0, 0, 0.05, 1.1, 0.02, steel, 8)
    b.box(-0.2, -0.1, 1.1, 0.2, 0.08, 1.42, color_material("p_monitor_case", (0.75, 0.76, 0.72), 0.5))
    b.box(-0.17, -0.105, 1.14, 0.17, -0.1, 1.38, tex_mat("t_monitor", "monitor", 1.5), uv01=True)
    done(b)
    # bed tray / bedside table
    b = mk("bed_tray")
    b.box(-0.22, -0.2, 0.0, 0.22, 0.2, 0.06, dark_steel)
    b.box(-0.03, -0.03, 0.06, 0.03, 0.03, 0.74, steel)
    b.box(-0.3, -0.22, 0.74, 0.3, 0.22, 0.78, white_metal)
    done(b)
    # reception desk (L-shaped counter)
    b = mk("reception_desk")
    b.box(-2.0, -0.4, 0.0, 2.0, 0.4, 1.02, wood)
    b.box(-2.05, -0.45, 1.02, 2.05, 0.45, 1.06, white_metal)
    b.box(1.6, -1.8, 0.0, 2.0, -0.4, 1.02, wood)
    b.box(1.55, -1.85, 1.02, 2.05, -0.4, 1.06, white_metal)
    b.box(-2.0, -0.42, 0.0, 2.0, -0.4, 0.08, rubber)
    done(b)
    # lockers (4 doors)
    b = mk("lockers")
    b.box(-0.8, -0.25, 0.0, 0.8, 0.25, 1.85, locker_paint)
    for i in range(4):
        x = -0.78 + i * 0.4
        b.box(x + 0.02, 0.25, 0.05, x + 0.37, 0.262, 1.8, locker_paint)
        for k in range(5):
            b.box(x + 0.1, 0.262, 1.5 + k * 0.04, x + 0.28, 0.264, 1.515 + k * 0.04, dark_steel)
        b.box(x + 0.32, 0.262, 0.9, x + 0.34, 0.28, 1.0, steel)
    done(b)
    # cot
    b = mk("cot")
    b.box(-0.4, -0.95, 0.0, 0.4, 0.95, 0.06, dark_steel, faces=("+z",))
    for x in (-0.38, 0.36):
        for y in (-0.93, 0.91):
            b.box(x, y, 0.0, x + 0.02, y + 0.02, 0.36, dark_steel)
    b.box(-0.4, -0.95, 0.32, 0.4, 0.95, 0.38, color_material("p_canvas", (0.25, 0.28, 0.2), 0.9))
    b.box(-0.25, -0.5, 0.38, 0.25, 0.1, 0.42, color_material("p_jacket", (0.08, 0.1, 0.14), 0.8))
    done(b)
    # CCTV monitor bank
    b = mk("cctv_bank")
    b.box(-1.2, -0.3, 0.0, 1.2, 0.3, 0.8, dark_steel)
    scr = color_material("p_dead_screen", (0.02, 0.025, 0.03), 0.15)
    for row in range(2):
        for col in range(4):
            x = -1.15 + col * 0.58
            z = 0.85 + row * 0.42
            b.box(x, -0.2, z, x + 0.55, 0.2, z + 0.4, color_material("p_crt_case", (0.18, 0.18, 0.17), 0.6))
            b.box(x + 0.04, 0.2, z + 0.04, x + 0.51, 0.205, z + 0.36, scr)
    done(b)
    # breaker panel with four lever slots (levers are separate "lever" props)
    b = mk("breaker_panel")
    b.box(-0.6, -0.12, 0.0, 0.6, 0.12, 1.1, color_material("p_panel_grey", (0.45, 0.47, 0.45), 0.5, 0.6))
    for i in range(4):
        x = -0.45 + i * 0.3
        b.box(x - 0.06, 0.12, 0.35, x + 0.06, 0.13, 0.85, dark_steel)
    b.box(-0.55, 0.12, 0.95, 0.55, 0.125, 1.05, tex_mat("t_paper", "paper"), uv01=True)
    done(b)
    b = mk("lever")
    b.box(-0.03, -0.02, -0.02, 0.03, 0.04, 0.02, dark_steel)
    b.box(-0.015, 0.02, -0.015, 0.015, 0.24, 0.015, steel)
    b.box(-0.04, 0.22, -0.03, 0.04, 0.27, 0.03, plastic_r)
    done(b)
    # diesel generator
    b = mk("generator")
    b.box(-1.6, -0.8, 0.0, 1.6, 0.8, 0.25, dark_steel)
    b.box(-1.5, -0.7, 0.25, 1.1, 0.7, 1.55, gen_green)
    b.box(1.1, -0.6, 0.25, 1.55, 0.6, 1.25, gen_green)
    b.cylinder(-0.9, 0.0, 1.55, 2.6, 0.09, rust, 10)
    b.box(-1.52, -0.72, 1.0, -1.0, -0.69, 1.4, dark_steel)
    b.box(-1.0, 0.7, 0.4, 0.8, 0.72, 1.3, grate_mat := M("grate"))
    b.box(1.56, -0.25, 0.7, 1.6, 0.25, 1.1, color_material("p_gen_panel", (0.12, 0.12, 0.12), 0.4))
    done(b)
    # gurney
    b = mk("gurney")
    b.box(-0.33, -0.95, 0.78, 0.33, 0.95, 0.86, vinyl)
    b.box(-0.35, -0.97, 0.72, 0.35, 0.97, 0.78, steel)
    for x in (-0.3, 0.27):
        for y in (-0.9, 0.87):
            b.box(x, y, 0.08, x + 0.03, y + 0.03, 0.72, steel)
            b.cylinder(x + 0.015, y + 0.015, 0.0, 0.08, 0.04, rubber, 8)
    b.box(-0.35, -0.4, 0.86, 0.35, 0.3, 0.87, sheet)
    done(b)
    # biohazard bin
    b = mk("biohazard_bin")
    b.box(-0.25, -0.25, 0.0, 0.25, 0.25, 0.68, plastic_y)
    b.box(-0.27, -0.27, 0.68, 0.27, 0.27, 0.73, plastic_y)
    b.box(-0.12, 0.25, 0.3, 0.12, 0.252, 0.5, color_material("p_black_label", (0.02, 0.02, 0.02), 0.5))
    done(b)
    # decontamination shower (frame + shower heads)
    b = mk("decon_shower")
    for x in (-0.9, 0.86):
        for y in (-0.9, 0.86):
            b.box(x, y, 0.0, x + 0.04, y + 0.04, 2.6, steel)
    b.box(-0.9, -0.9, 2.56, 0.9, 0.9, 2.6, steel)
    for (x, y) in ((-0.4, -0.4), (0.4, 0.4), (-0.4, 0.4), (0.4, -0.4)):
        b.cylinder(x, y, 2.35, 2.56, 0.01, steel, 6)
        b.cylinder(x, y, 2.3, 2.35, 0.07, steel, 10)
    b.box(-0.9, -0.9, 0.0, 0.9, 0.9, 0.02, M("grate"))
    done(b)
    # strip curtain: hanging translucent PVC strips across a doorway gap
    b = mk("strip_curtain")
    b.box(-1.6, -0.03, 2.62, 1.6, 0.03, 2.7, steel)
    for i in range(14):
        x = -1.55 + i * 0.225
        b.box(x, -0.004, 0.06, x + 0.2, 0.004, 2.62, curtain)
    done(b)
    # coat stand + child's raincoat (hallucination anchor)
    b = mk("coat_stand")
    b.cylinder(0, 0, 0.0, 0.04, 0.22, dark_steel, 8)
    b.cylinder(0, 0, 0.04, 1.8, 0.018, dark_steel, 8)
    for a in range(4):
        ang = a * math.pi / 2
        b.box(math.cos(ang) * 0.02, math.sin(ang) * 0.02, 1.7, math.cos(ang) * 0.14 + 0.01, math.sin(ang) * 0.14 + 0.01, 1.72, dark_steel)
    done(b)
    b = mk("raincoat")
    b.box(-0.17, -0.08, -0.62, 0.17, 0.08, 0.1, raincoat)
    b.box(-0.24, -0.05, -0.3, -0.17, 0.05, 0.05, raincoat)
    b.box(0.17, -0.05, -0.3, 0.24, 0.05, 0.05, raincoat)
    b.box(-0.09, -0.1, 0.05, 0.09, 0.07, 0.2, raincoat)
    done(b)
    # x-ray light box (wall mounted, faint glow)
    b = mk("xray_lightbox")
    b.box(-0.55, -0.06, -0.3, 0.55, 0.0, 0.3, white_metal)
    b.box(-0.5, 0.0, -0.26, 0.5, 0.004, 0.26, tex_mat("t_xray", "xray", 0.6), uv01=True)
    done(b)
    # sink
    b = mk("sink")
    b.box(-0.35, -0.25, 0.0, 0.35, 0.25, 0.82, white_metal)
    b.box(-0.38, -0.28, 0.82, 0.38, 0.28, 0.9, color_material("p_porcelain", (0.85, 0.86, 0.84), 0.2))
    b.cylinder(0, -0.2, 0.9, 1.15, 0.015, steel, 8)
    b.box(-0.015, -0.2, 1.12, 0.015, -0.05, 1.15, steel)
    done(b)
    # elevator doors (in north wall of reception)
    b = mk("elevator_doors")
    b.box(-1.0, -0.06, 0.0, 1.0, 0.0, 2.5, steel)
    b.box(-0.8, -0.075, 0.0, -0.005, -0.06, 2.2, color_material("p_brushed", (0.6, 0.6, 0.6), 0.25, 1.0))
    b.box(0.005, -0.075, 0.0, 0.8, -0.06, 2.2, color_material("p_brushed", (0.6, 0.6, 0.6), 0.25, 1.0))
    b.box(1.05, -0.08, 1.05, 1.17, -0.06, 1.3, dark_steel)
    done(b)
    # doors: panels with origin on the hinge, extend along +X, thickness along Y
    def door_panel(name, mat, w, window=False, push_bar=False):
        b = mk(name)
        b.box(0.0, -0.022, 0.0, w, 0.022, 2.08, mat)
        if window:
            b.box(w * 0.3, -0.025, 1.3, w * 0.7, 0.025, 1.8, glass)
        b.box(w - 0.12, 0.022, 0.95, w - 0.08, 0.06, 1.1, steel)
        b.box(w - 0.12, -0.06, 0.95, w - 0.08, -0.022, 1.1, steel)
        b.box(0.0, -0.023, 0.0, w, 0.023, 0.15, steel)
        if push_bar:
            b.box(0.1, -0.09, 1.0, w - 0.08, -0.05, 1.06, steel)
            b.box(0.1, 0.05, 1.0, w - 0.08, 0.09, 1.06, steel)
        done(b)
    door_panel("door_standard", door_paint, 1.0, window=True)
    door_panel("door_metal", door_metal, 1.0)
    door_panel("door_quarantine", q_door, 1.0, window=True)
    door_panel("door_heavy", door_metal, 1.0, push_bar=True)
    # small items
    b = mk("keycard")
    b.box(-0.043, -0.027, 0.0, 0.043, 0.027, 0.002, tex_mat("t_keycard", "keycard"), faces=("+z",), uv01=True)
    b.box(-0.043, -0.027, -0.0005, 0.043, 0.027, 0.0, white_metal)
    done(b)
    b = mk("bandage")
    b.cylinder(0, 0, 0.0, 0.05, 0.04, color_material("p_gauze", (0.9, 0.88, 0.82), 0.9), 10)
    done(b)
    b = mk("battery")
    for i in range(2):
        b.cylinder(i * 0.03, 0, 0.0, 0.05, 0.007, color_material("p_battery", (0.1, 0.1, 0.1), 0.4, 0.3), 8, axis="x")
    done(b)
    b = mk("notice_board")
    b.box(-0.8, -0.03, -0.5, 0.8, 0.0, 0.5, tex_mat("t_notice", "notice_board"), uv01=True)
    done(b)
    b = mk("paper_sheet")
    b.box(-0.105, -0.148, 0.0, 0.105, 0.148, 0.001, tex_mat("t_paper", "paper"), faces=("+z",), uv01=True)
    done(b)
    b = mk("diagram_poster")
    b.box(-0.3, -0.01, -0.4, 0.3, 0.0, 0.4, tex_mat("t_diagram", "diagram_poster"), uv01=True)
    done(b)
    b = mk("sign_calder")
    b.box(-1.2, -0.03, -0.3, 1.2, 0.0, 0.3, tex_mat("t_sign", "sign_calder", 0.15), uv01=True)
    done(b)
    b = mk("moth_drawing")
    b.box(-0.14, -0.002, -0.14, 0.14, 0.0, 0.14, tex_mat("t_moth", "moth_drawing"), uv01=True)
    done(b)
    # decals (alpha)
    for name, img, w, h in (("handprints", "handprints", 0.9, 0.9), ("blood_trail", "blood_trail", 2.2, 1.1),
                            ("puddle", "puddle", 1.4, 1.4), ("tally_marks", "tally_marks", 0.12, 0.06)):
        b = mk(name)
        mat = image_material("d_" + name, T[img], 0.15 if name == "puddle" else 0.6, 0.0, alpha=True)
        if name in ("handprints", "tally_marks"):
            b.box(-w / 2, -0.001, -h / 2, w / 2, 0.0, h / 2, mat, faces=("+y",), uv01=True)
        else:
            b.box(-w / 2, -h / 2, 0.0, w / 2, h / 2, 0.001, mat, faces=("+z",), uv01=True)
        done(b)
    # collapsed ceiling: debris pile, fallen beam, loose tiles
    b = mk("debris_pile")
    import random
    r = random.Random(3)
    for i in range(26):
        x, y = r.uniform(-0.9, 0.9), r.uniform(-0.75, 0.75)
        s = r.uniform(0.12, 0.38)
        z = r.uniform(0.0, 0.5) * (1 - abs(x) / 1.1)
        b.box(x - s, y - s * 0.8, z, x + s, y + s * 0.8, z + s * r.uniform(0.5, 1.1), debris if i % 3 else ceiling)
    b.box(-0.9, -0.1, 0.0, 0.9, 0.85, 0.35, debris)
    done(b)
    b = mk("fallen_beam")
    b.box(-1.6, -0.08, -0.12, 1.6, 0.08, 0.12, rust)
    done(b)
    b = mk("ceiling_tile")
    b.box(-0.3, -0.3, 0.0, 0.3, 0.3, 0.018, ceiling)
    done(b)
    # steam pipe with pressure valve (scripted burst)
    b = mk("steam_pipe")
    b.cylinder(0, 0.0, -1.2, 1.2, 0.07, rust, 12, axis="x")
    b.cylinder(0.0, 0.0, 0.0, 1.6, 0.08, rust, 12, axis="x")
    done(b)
    # exit sign (emissive)
    b = mk("exit_sign")
    b.box(-0.2, -0.04, -0.08, 0.2, 0.0, 0.08, dark_steel)
    b.box(-0.18, 0.0, -0.065, 0.18, 0.004, 0.065, tex_mat("t_exit", "exit_sign", 3.0), uv01=True)
    done(b)
    # card reader / maglock
    b = mk("card_reader")
    b.box(-0.05, -0.02, -0.08, 0.05, 0.0, 0.08, dark_steel)
    b.box(-0.015, 0.0, 0.03, 0.015, 0.004, 0.05, lens_amber)
    done(b)
    b = mk("maglock")
    b.box(-0.2, -0.05, -0.04, 0.2, 0.0, 0.04, steel)
    b.box(0.12, 0.0, -0.01, 0.16, 0.003, 0.01, lens_red)
    done(b)
    # cable tray
    b = mk("cable_tray")
    b.box(-7.8, -0.15, 0.0, 7.8, 0.15, 0.01, M("grate"))
    b.box(-7.8, -0.15, 0.0, 7.8, -0.14, 0.08, steel)
    b.box(-7.8, 0.14, 0.0, 7.8, 0.15, 0.08, steel)
    for i in range(5):
        b.cylinder(-0.08 + i * 0.04, 0.02, -7.8, 7.8, 0.012, rubber, 6, axis="x")
    done(b)
    # fuel tank
    b = mk("fuel_tank")
    b.cylinder(0, 0, 0.3, 1.5, 0.45, color_material("p_tank_red", (0.45, 0.1, 0.07), 0.55, 0.5), 16, axis="z")
    b.box(-0.4, -0.4, 0.0, 0.4, 0.4, 0.3, dark_steel)
    done(b)
    # simple chair
    b = mk("chair_simple")
    b.box(-0.22, -0.22, 0.43, 0.22, 0.22, 0.47, color_material("p_chair_seat", (0.15, 0.25, 0.3), 0.6))
    b.box(-0.22, 0.18, 0.47, 0.22, 0.22, 0.88, color_material("p_chair_seat", (0.15, 0.25, 0.3), 0.6))
    for x in (-0.2, 0.18):
        for y in (-0.2, 0.18):
            b.box(x, y, 0.0, x + 0.02, y + 0.02, 0.43, steel)
    done(b)
    # stair railing (pipe)
    b = mk("railing")
    b.cylinder(0.0, 1.05, -1.6, 1.6, 0.025, color_material("p_rail_yellow", (0.75, 0.55, 0.05), 0.5, 0.4), 10, axis="y")
    for yy in (-1.55, -0.5, 0.5, 1.55):
        b.box(-0.02, yy - 0.02, 0.0, 0.02, yy + 0.02, 1.05, steel)
    b.cylinder(0.0, 0.5, -1.6, 1.6, 0.015, steel, 8, axis="y")
    done(b)
    # emergency light fixtures
    for name, lens in (("emergency_red", lens_red), ("emergency_amber", lens_amber), ("emergency_green", lens_green)):
        b = mk(name)
        b.box(-0.15, -0.06, -0.07, 0.15, 0.0, 0.07, color_material("p_fixture", (0.8, 0.8, 0.78), 0.5))
        b.box(-0.12, 0.0, -0.05, 0.12, 0.02, 0.05, lens)
        done(b)
    return built


# ================================================================== the level
def build(level_name: str):
    D = importlib.import_module(level_name)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    arch = bpy.data.collections.new("architecture")
    sc.collection.children.link(arch)
    props_coll = bpy.data.collections.new("custom_props")
    sc.collection.children.link(props_coll)
    M = lambda k: pbr_material(k, D.MATERIALS)  # noqa: E731
    T = gen_textures()
    trim_mat = color_material("p_cove_base", (0.07, 0.075, 0.08), 0.7)
    frame_mat = color_material("p_door_frame", (0.42, 0.45, 0.45), 0.45, 0.6)
    concrete = M("concrete_fl")
    nosing = color_material("p_stair_nosing", (0.7, 0.55, 0.06), 0.6)
    colliders = []

    def col(x0, y0, z0, x1, y1, z1, tag="wall"):
        colliders.append(dict(min=[round(x0, 4), round(y0, 4), round(z0, 4)],
                              max=[round(x1, 4), round(y1, 4), round(z1, 4)], tag=tag))

    h2 = D.WALL_T / 2
    for rid, R in D.ROOMS.items():
        x0, y0, x1, y1 = R["rect"]
        h = R["h"]
        mb = MeshBuilder(f"room_{rid}")
        fm, wm, cm = M(R["floor"]), M(R["wall"]), M(R["ceil"])
        mb.box(x0 - h2, y0 - h2, -0.2, x1 + h2, y1 + h2, 0.0, fm, faces=("+z",))
        col(x0 - h2, y0 - h2, -0.4, x1 + h2, y1 + h2, 0.0, "floor")
        mb.box(x0 - h2, y0 - h2, h, x1 + h2, y1 + h2, h + 0.2, cm, faces=("-z",))
        col(x0 - h2, y0 - h2, h, x1 + h2, y1 + h2, h + 0.3, "ceiling")
        # four half walls: (axis, fixed coord, wall box range, inner face)
        sides = [("x", y1, (y1, y1 + h2), "-y", x0 - h2, x1 + h2),
                 ("x", y0, (y0 - h2, y0), "+y", x0 - h2, x1 + h2),
                 ("y", x1, (x1, x1 + h2), "-x", y0 - h2, y1 + h2),
                 ("y", x0, (x0 - h2, x0), "+x", y0 - h2, y1 + h2)]
        for axis, fixed, (t0, t1), face, a0, a1 in sides:
            ops = []
            for dd in D.DOORS:
                if dd["wall"] != axis or rid not in dd["rooms"]:
                    continue
                dx, dy = dd["pos"]
                c, fcoord = (dx, dy) if axis == "x" else (dy, dx)
                if abs(fcoord - (fixed + (h2 if face in ("-y", "-x") else -h2))) > 0.2:
                    continue
                ops.append((c - dd["width"] / 2, c + dd["width"] / 2, dd.get("base_z", 0.0)))
            ops.sort()
            cur = a0
            segs = []
            for (o0, o1, bz) in ops:
                segs.append((cur, o0, 0.0, h))
                if bz > 0:
                    segs.append((o0, o1, 0.0, bz))
                segs.append((o0, o1, bz + D.DOOR_H, h))
                cur = o1
            segs.append((cur, a1, 0.0, h))
            for (s0, s1, z0, z1) in segs:
                if s1 - s0 < 1e-4 or z1 - z0 < 1e-4:
                    continue
                if axis == "x":
                    box = (s0, t0, z0, s1, t1, z1)
                else:
                    box = (t0, s0, z0, t1, s1, z1)
                mb.box(*box, wm, faces=(face,))
                col(*box, "wall")
                # cove base trim on the inner face
                if R.get("trim") and z0 == 0.0:
                    if axis == "x":
                        yy = t0 if face == "-y" else t1
                        dy = -0.012 if face == "-y" else 0.012
                        mb.box(s0, min(yy, yy + dy), 0.0, s1, max(yy, yy + dy), 0.1, trim_mat)
                    else:
                        xx = t0 if face == "-x" else t1
                        dxx = -0.012 if face == "-x" else 0.012
                        mb.box(min(xx, xx + dxx), s0, 0.0, max(xx, xx + dxx), s1, 0.1, trim_mat)
            # door frames (only built once, by the first room of the pair)
        mb.to_object(arch)
    # door frames
    fb = MeshBuilder("door_frames")
    for dd in D.DOORS:
        x, y = dd["pos"]
        w, bz = dd["width"], dd.get("base_z", 0.0)
        ft, fw = 0.05, D.WALL_T + 0.04
        if dd["wall"] == "x":
            fb.box(x - w / 2 - ft, y - fw / 2, bz, x - w / 2, y + fw / 2, bz + D.DOOR_H, frame_mat)
            fb.box(x + w / 2, y - fw / 2, bz, x + w / 2 + ft, y + fw / 2, bz + D.DOOR_H, frame_mat)
            fb.box(x - w / 2 - ft, y - fw / 2, bz + D.DOOR_H, x + w / 2 + ft, y + fw / 2, bz + D.DOOR_H + ft, frame_mat)
        else:
            fb.box(x - fw / 2, y - w / 2 - ft, bz, x + fw / 2, y - w / 2, bz + D.DOOR_H, frame_mat)
            fb.box(x - fw / 2, y + w / 2, bz, x + fw / 2, y + w / 2 + ft, bz + D.DOOR_H, frame_mat)
            fb.box(x - fw / 2, y - w / 2 - ft, bz + D.DOOR_H, x + fw / 2, y + w / 2 + ft, bz + D.DOOR_H + ft, frame_mat)
    fb.to_object(arch)
    # stairs (R8)
    S = D.STAIRS
    sb = MeshBuilder("stairs")
    for key in ("flight1", "flight2"):
        f = S[key]
        xa, xb = f["x"]
        for i in range(D.STAIR_STEPS):
            ya = f["y0"] + f["dir"] * i * D.STAIR_RUN
            yb = f["y0"] + f["dir"] * (i + 1) * D.STAIR_RUN
            ylo, yhi = min(ya, yb), max(ya, yb)
            top = f["z0"] + (i + 1) * D.STAIR_RISE
            sb.box(xa, ylo, 0.0, xb, yhi, top, concrete)
            ny = (ylo, ylo + 0.05) if f["dir"] > 0 else (yhi - 0.05, yhi)
            sb.box(xa, ny[0], top, xb, ny[1], top + 0.004, nosing)
    # collision: one invisible ramp per flight (industry-standard stair collision; the visual
    # steps stay). Ramp top runs through the inner step corners: floor -> landing height.
    for key in ("flight1", "flight2"):
        f = S[key]
        xa, xb = f["x"]
        run_total = D.STAIR_STEPS * D.STAIR_RUN
        rise_total = D.STAIR_STEPS * D.STAIR_RISE
        length = math.hypot(run_total, rise_total)
        pitch = math.degrees(math.atan2(rise_total, run_total)) * f["dir"]
        thick = 0.3
        cy = f["y0"] + f["dir"] * run_total / 2
        cz = f["z0"] + rise_total / 2
        # push the box centre down along the ramp normal by half its thickness
        ang = math.atan2(rise_total, run_total)
        ny, nz = -f["dir"] * math.sin(ang), math.cos(ang)
        colliders.append(dict(center=[round((xa + xb) / 2, 4), round(cy - ny * thick / 2, 4), round(cz - nz * thick / 2, 4)],
                              half=[round((xb - xa) / 2, 4), round(length / 2 + 0.05, 4), thick / 2],
                              h=0.0, p=round(pitch, 3), tag="stair_ramp"))
    l1 = S["landing1"]
    sb.box(*l1["rect"][:2], 0.0, *l1["rect"][2:], l1["z"], concrete)
    col(*l1["rect"][:2], 0.0, *l1["rect"][2:], l1["z"], "stairs")
    c = S["core"]
    sb.box(c["rect"][0], c["rect"][1], 0.0, c["rect"][2], c["rect"][3], c["z"], M("paint_conc"))
    col(c["rect"][0], c["rect"][1], 0.0, c["rect"][2], c["rect"][3], c["z"], "wall")
    l2 = S["landing2"]
    sb.box(l2["rect"][0], l2["rect"][1], l2["z"] - l2["thick"], l2["rect"][2], l2["rect"][3], l2["z"], concrete)
    col(l2["rect"][0], l2["rect"][1], l2["z"] - l2["thick"], l2["rect"][2], l2["rect"][3], l2["z"], "stairs")
    rl = S["railing"]
    col(rl["x"] - 0.04, rl["y"][0], rl["z"], rl["x"] + 0.04, rl["y"][1], rl["z"] + rl["h"], "railing")
    sb.to_object(arch)

    custom = build_custom_props(props_coll, T, M)
    # ---- export architecture (custom props hidden), then custom props
    out_dir = ROOT / "content" / "levels" / level_name
    out_dir.mkdir(parents=True, exist_ok=True)

    def export(coll_name, path):
        for c in sc.collection.children:
            c.hide_render = c.name != coll_name
            for o in c.objects:
                o.hide_set(c.name != coll_name)
                o.select_set(c.name == coll_name)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                                  export_image_format="JPEG", export_jpeg_quality=86,
                                  export_apply=True, export_yup=True, export_materials="EXPORT")
    export("architecture", out_dir / "architecture.glb")
    # custom props: PNG kept for alpha decals -> use AUTO so alpha survives
    for c in sc.collection.children:
        for o in c.objects:
            o.hide_set(c.name != "custom_props")
            o.select_set(c.name == "custom_props")
    bpy.ops.export_scene.gltf(filepath=str(out_dir / "custom_props.glb"), export_format="GLB",
                              use_selection=True, export_image_format="AUTO",
                              export_apply=True, export_yup=True)
    (ROOT / "content" / "_cache").mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "content" / "_cache" / f"{level_name}_architecture.blend"))

    # ---- runtime layout
    props = []
    for (model, pos, hdg, scale, flags) in D.PROPS:
        entry = dict(model=model, src="custom" if model in custom else "polyhaven",
                     pos=list(pos), h=hdg, scale=scale, solid="s" in flags.split(","),
                     hidden="hidden" in flags)
        for fl in flags.split(","):
            if fl.startswith("top:"):
                entry["on_top_of"] = fl[4:]
        props.append(entry)
    layout = dict(
        level=level_name, wall_t=D.WALL_T, door_h=D.DOOR_H,
        rooms={k: dict(name=v["name"], rect=list(v["rect"]), h=v["h"], visible=v["visible"])
               for k, v in D.ROOMS.items()},
        doors=D.DOORS, props=props, lights=D.LIGHTS, colliders=colliders,
        interactables=D.INTERACTABLES, triggers=D.TRIGGERS,
        player_start=D.PLAYER_START, bed_view=D.BED_VIEW, infected_start=D.INFECTED_START,
        checkpoints=D.CHECKPOINTS, documents={k: dict(title=t, body=b) for k, (t, b) in D.DOCUMENTS.items()},
        stairs=dict(rise=D.STAIR_RISE, run=D.STAIR_RUN, steps=D.STAIR_STEPS, **D.STAIRS),
        custom_props=sorted(custom.keys()),
        nav=dict(bounds=[-0.8, -0.8, 33.0, 16.2], cell=0.25),
    )
    (out_dir / "layout.json").write_text(json.dumps(layout, indent=1))
    log("rooms", len(D.ROOMS), "colliders", len(colliders), "custom props", len(custom))
    log("written", out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", default="awakening")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    build(a.level)
