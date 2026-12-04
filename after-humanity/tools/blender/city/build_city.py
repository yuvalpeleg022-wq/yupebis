"""AFTER HUMANITY — Northgate city builder (Blender 5.x as a Python module, headless).

    xvfb-run -a python3 -I tools/blender/city/build_city.py

Reads the master plan content/levels/northgate/plan.json (written by tools/city/northgate_plan.py) and
builds the district from it.  Nothing is placed by hand in Blender: every building, street, curb, decal
and collider comes from the plan, so the district can be extended by editing the plan.

Writes, in content/levels/northgate/:
  city.glb        opaque geometry, one node per 50 m cell and kind:
                    arch_<ix>_<iy>     buildings (hero facades with real window geometry; mid / far
                                       buildings with window-atlas facades), roofs, rooftop units
                    street_<ix>_<iy>   asphalt, raised sidewalks and lots, curbs
                    furn_<ix>_<iy>     lamp posts, traffic lights, bollards, dead trees, bus shelter
                    podium, kiosk, kiosk_interior, kiosk_door (pivot on the hinge), checkpoint,
                    outer (low-detail blocks beyond the district), ground_outer, skyline
                    radio_handheld     the guard's radio (instanced by the runtime, built at the origin)
  city_alpha.glb  alpha-tested / blended surfaces: decal_<ix>_<iy> (road markings, cracks, puddles,
                  leaves, blood, soot), cutout_<ix>_<iy> (signs, posters, graffiti, chain-link fences)
  layout.json     colliders, prop / vehicle placements, ground model, nav area, spawns, triggers,
                  cinematic camera marks, lights, smoke and fire positions

Textures: CC0 Poly Haven PBR sets (content/_cache/polyhaven, real-world sizes in texture_dims.json)
and the generated city atlases in content/textures/city (tools/city/city_textures.py).
Vertex colours carry per-building tint, ground grime, soot and road wear (simplepbr multiplies them
into the base colour).
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import bpy  # noqa: I001  (bpy before bmesh)
import bmesh
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[3]
LV = ROOT / "content" / "levels" / "northgate"
CTEX = ROOT / "content" / "textures" / "city"
PHT = ROOT / "content" / "_cache" / "polyhaven" / "textures"
PLAN = json.loads((LV / "plan.json").read_text())
ATLAS = json.loads((CTEX / "atlas.json").read_text())
DIMS = json.loads((ROOT / "content" / "_cache" / "polyhaven" / "texture_dims.json").read_text())
CELL = PLAN["cell"]
BX0, BY0, BX1, BY1 = PLAN["bounds"]
NCX = int((BX1 - BX0) // CELL)
NCY = int((BY1 - BY0) // CELL)
WALK_H = 0.15                      # raised sidewalks and lots
TERR = PLAN["terrace"]
TZ = TERR["z"]
PODIUM = TERR.get("podium", [-40.0, 112.0, 40.0, 146.0])
STEPS = TERR["steps"]["rect"]
KIOSK = TERR["exit_kiosk"]
GEN = LV / "_gen"                  # small generated textures (kiosk sign, chain-link)


def log(*a):
    print("[city]", *a, flush=True)


def cell_of(x, y):
    ix = min(max(int((x - BX0) // CELL), 0), NCX - 1)
    iy = min(max(int((y - BY0) // CELL), 0), NCY - 1)
    return ix, iy


def hash01(*v):
    s = math.sin(sum(c * k for c, k in zip(v, (12.9898, 78.233, 37.719, 4.581)))) * 43758.5453
    return s - math.floor(s)


def inside(r, x, y, m=0.0):
    return r[0] - m <= x <= r[2] + m and r[1] - m <= y <= r[3] + m


# ==================================================================== materials
_mats: dict[str, bpy.types.Material] = {}
TILE: dict[str, float] = {}


def _img(path: Path, non_color=False, max_px=None):
    img = bpy.data.images.load(str(path), check_existing=True)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    if max_px and img.size[0] > max_px:
        img.scale(max_px, max(1, int(max_px * img.size[1] / img.size[0])))
    return img


HIRES_NOR = {"road_damaged", "square_concrete_pavers", "stone_block_wall", "concrete_floor_02"}


def pbr(key, tex, tile=None, rough_px=512, nor=True):
    """World-UV PBR material from a Poly Haven set; `tile` = metres per texture repeat."""
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    d = PHT / tex
    diff = next(d.glob(f"{tex}_diff_*"), None)
    nrm = next(d.glob(f"{tex}_nor_*"), None)
    rgh = next(d.glob(f"{tex}_rough_*"), None)
    if diff is None:
        raise FileNotFoundError(f"Poly Haven texture {tex} missing in {d}")
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = _img(diff)
    nt.links.new(n.outputs["Color"], b.inputs["Base Color"])
    if rgh:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(rgh, True, rough_px)
        nt.links.new(n.outputs["Color"], b.inputs["Roughness"])
    b.inputs["Metallic"].default_value = 0.0
    if nrm and nor:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _img(nrm, True, None if tex in HIRES_NOR else 512)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    _mats[key] = m
    TILE[key] = tile or DIMS.get(tex, [2000])[0] / 1000.0
    return m


def flat(key, rgb, rough=0.6, metal=0.0, emit=None, emit_strength=1.0):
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
    _mats[key] = m
    TILE[key] = 1.0
    return m


def atlas(key, path, rough=0.8, alpha=False, metal=0.0):
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = _img(Path(path))
    nt.links.new(n.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if alpha:
        nt.links.new(n.outputs["Alpha"], b.inputs["Alpha"])
        m.surface_render_method = "BLENDED"
    _mats[key] = m
    TILE[key] = 0.0
    return m


STYLE_WALL = {"brick_red": ("red_brick", None), "brick_dark": ("dark_brick_wall", None),
              "factory_brick": ("factory_brick", None), "painted_brick": ("painted_worn_brick", None),
              "plaster_grey": ("grey_plaster_02", 2.4), "plaster_beige": ("beige_wall_001", None),
              "concrete_tile": ("concrete_tile_facade", None), "precast": ("precast_concrete_wall", None),
              "stone_block": ("stone_block_wall", None), "stone_base_brick": ("red_brick", None),
              "cladding": ("exterior_wall_cladding", None), "institute": ("rectangular_facade_tiles", None),
              "station": ("concrete_tile_facade", None)}
BRICKY = {"brick_red", "brick_dark", "factory_brick", "painted_brick", "stone_base_brick"}


def wall_mat(style):
    tex, tile = STYLE_WALL[style]
    return pbr(f"wall_{tex}", tex, tile)


def facade_mat(style):
    return atlas(f"facade_{style}", CTEX / f"facade_{style}.jpg", rough=0.86)


class M:                                   # shared materials, created in build()
    pass


def make_materials():
    M.trim = pbr("trim_concrete", "concrete_floor_02", 1.6)
    M.stone = pbr("stone_block", "stone_block_wall")
    M.roof = pbr("roof_gravel", "tarred_gravel", 3.0, nor=False)
    M.road = pbr("road_damaged", "road_damaged", 4.4)
    M.asphalt = pbr("asphalt_worn", "worn_asphalt", 4.0)
    M.pavers = pbr("sidewalk_pavers", "square_concrete_pavers", 2.2)
    M.pavement = pbr("sidewalk_pavement", "pavement_03")
    M.curb = pbr("curb_concrete", "concrete_floor_02", 1.2)
    M.lot = pbr("lot_cracked", "cracked_concrete")
    M.shutter = pbr("shutter_rusty", "rusty_metal_shutter")
    M.shutter2 = pbr("shutter_painted", "painted_metal_shutter")
    M.metal = pbr("metal_rusty", "rusty_metal_02", 1.0)
    M.corrugated = pbr("corrugated", "corrugated_iron")
    M.debris = pbr("debris", "concrete_debris", 2.5)
    M.burnt = pbr("burnt_ground", "burned_ground_01", 2.0)
    M.precast = pbr("wall_precast_concrete_wall", "precast_concrete_wall")
    M.glass = atlas("glass", CTEX / "glass.jpg", rough=0.12)
    M.tower = atlas("tower", CTEX / "tower.jpg", rough=0.7)
    M.frame_w = flat("frame_white", (0.62, 0.61, 0.58), 0.55)
    M.frame_d = flat("frame_dark", (0.05, 0.05, 0.055), 0.45, 0.4)
    M.pole = flat("pole_metal", (0.13, 0.15, 0.14), 0.5, 0.6)
    M.lens = flat("lamp_lens", (0.55, 0.55, 0.5), 0.2)
    M.fascia = [flat("fascia_green", (0.05, 0.11, 0.085), 0.5), flat("fascia_maroon", (0.16, 0.035, 0.03), 0.5),
                flat("fascia_navy", (0.03, 0.045, 0.09), 0.5), flat("fascia_black", (0.03, 0.03, 0.03), 0.45)]
    M.bark = flat("bark", (0.11, 0.095, 0.08), 0.9)
    M.rubber = flat("rubber", (0.025, 0.025, 0.027), 0.8)
    M.olive = flat("military_olive", (0.13, 0.14, 0.085), 0.75)
    M.tarp_flat = flat("tarp_olive", (0.17, 0.18, 0.13), 0.9)
    M.white = flat("painted_white", (0.6, 0.6, 0.58), 0.6)
    M.yellow = flat("paint_yellow", (0.55, 0.38, 0.04), 0.6)
    M.red = flat("paint_red", (0.4, 0.04, 0.03), 0.55)
    M.blue_lamp = flat("blue_lamp", (0.05, 0.12, 0.45), 0.3)
    M.dark = flat("void", (0.0, 0.0, 0.0), 1.0)
    M.ground_far = flat("ground_far", (0.09, 0.09, 0.095), 0.9)
    # alpha atlases
    M.signs = atlas("signs", CTEX / "signs.png", rough=0.6, alpha=True)
    M.notices = atlas("notices", CTEX / "notices.png", rough=0.75, alpha=True)
    M.decal = atlas("decals", CTEX / "decals.png", rough=0.85, alpha=True)
    M.decal_wet = atlas("decals_wet", CTEX / "decals.png", rough=0.06, alpha=True)
    M.markings = atlas("markings", CTEX / "markings.png", rough=0.7, alpha=True)
    M.chain = atlas("chainlink", GEN / "chainlink.png", rough=0.5, alpha=True, metal=0.7)
    M.kiosk_sign = atlas("kiosk_sign", GEN / "kiosk_sign.png", rough=0.5, alpha=True)


def gen_textures():
    from PIL import Image, ImageDraw, ImageFont
    GEN.mkdir(parents=True, exist_ok=True)
    # chain-link: diamond wire mesh, 1 m per repeat, tileable
    S = 256
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    step = S // 16
    col = (150, 152, 150, 255)
    for k in range(-S, 2 * S, step):
        d.line([(k, 0), (k + S, S)], fill=col, width=3)
        d.line([(k, S), (k + S, 0)], fill=col, width=3)
    im.save(GEN / "chainlink.png")
    # kiosk sign
    im = Image.new("RGBA", (1024, 256), (236, 234, 226, 255))
    d = ImageDraw.Draw(im)
    fb = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf", 74)
    fs = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", 40)
    d.rectangle([0, 0, 1024, 70], fill=(18, 120, 58, 255))
    d.text((512, 36), "EMERGENCY EXIT", font=fs, fill=(240, 250, 240), anchor="mm")
    d.text((512, 132), "SERVICE STAIR B-4", font=fb, fill=(30, 32, 34), anchor="mm")
    d.text((512, 210), "CALDER INSTITUTE  -  SITE B", font=fs, fill=(70, 72, 74), anchor="mm")
    im.save(GEN / "kiosk_sign.png")


# ================================================================ mesh builder
class MB:
    """Accumulates quads / boxes / tubes into one bmesh with per-face materials, UVs and vertex colours."""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.col = self.bm.loops.layers.float_color.new("Col")
        self.mats: list = []
        self.shade = None          # (x, y, z) -> (r, g, b) multiplier
        self.nfaces = 0

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def _color(self, co):
        if self.shade is None:
            return (1.0, 1.0, 1.0, 1.0)
        r, g, b = self.shade(co.x, co.y, co.z)
        return (min(r, 1.0), min(g, 1.0), min(b, 1.0), 1.0)

    def face(self, pts, uvs, mat, smooth=False):
        vs = [self.bm.verts.new(p) for p in pts]
        try:
            f = self.bm.faces.new(vs)
        except ValueError:
            return None
        f.material_index = self._mi(mat)
        f.smooth = smooth
        for loop, uv in zip(f.loops, uvs):
            loop[self.uv].uv = uv
            loop[self.col] = self._color(loop.vert.co)
        self.nfaces += 1
        return f

    def box(self, x0, y0, z0, x1, y1, z1, mat, faces="all", tile=None, uvr=None):
        """Axis-aligned box. World-space UVs (tile metres) unless `uvr` = (u0, v0, u1, v1) per face."""
        if x1 - x0 < 1e-5 or y1 - y0 < 1e-5 or z1 - z0 < 1e-5:
            return
        P = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        quads = {"-z": (0, 3, 2, 1), "+z": (4, 5, 6, 7), "-y": (0, 1, 5, 4),
                 "+y": (2, 3, 7, 6), "-x": (3, 0, 4, 7), "+x": (1, 2, 6, 5)}
        t = tile if tile is not None else (TILE.get(mat.name, 1.0) or 1.0)
        for k, q in quads.items():
            if faces != "all" and k not in faces:
                continue
            pts = [P[i] for i in q]
            if uvr is not None:
                u0, v0, u1, v1 = uvr
                uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            elif k in ("-z", "+z"):
                uvs = [(p[0] / t, p[1] / t) for p in pts]
            elif k in ("-y", "+y"):
                uvs = [(p[0] / t, p[2] / t) for p in pts]
            else:
                uvs = [(p[1] / t, p[2] / t) for p in pts]
            self.face(pts, uvs, mat)

    def tube(self, p0, p1, r0, r1, mat, seg=8, caps=True, tile=1.0):
        p0, p1 = Vector(p0), Vector(p1)
        ax = p1 - p0
        if ax.length < 1e-5:
            return
        a = ax.normalized()
        ref = Vector((0, 0, 1)) if abs(a.z) < 0.9 else Vector((1, 0, 0))
        u = a.cross(ref).normalized()
        v = a.cross(u)
        ring0 = [p0 + (u * math.cos(2 * math.pi * i / seg) + v * math.sin(2 * math.pi * i / seg)) * r0 for i in range(seg)]
        ring1 = [p1 + (u * math.cos(2 * math.pi * i / seg) + v * math.sin(2 * math.pi * i / seg)) * r1 for i in range(seg)]
        L = ax.length / tile
        for i in range(seg):
            j = (i + 1) % seg
            self.face([ring0[i], ring1[i], ring1[j], ring0[j]],
                      [(i / seg, 0), (i / seg, L), ((i + 1) / seg, L), ((i + 1) / seg, 0)], mat, smooth=True)
        if caps:
            self.face(list(reversed(ring0)), [(0.5, 0.5)] * seg, mat)
            self.face(ring1, [(0.5, 0.5)] * seg, mat)

    def to_object(self, coll, origin=None):
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(self.name, me)
        coll.objects.link(ob)
        if origin is not None:
            me.transform(Matrix.Translation(-Vector(origin)))
            ob.location = origin
        return ob


class Builders:
    def __init__(self):
        self.b: dict[str, MB] = {}

    def get(self, kind, x=None, y=None):
        key = kind if x is None else "%s_%d_%d" % ((kind,) + cell_of(x, y))
        if key not in self.b:
            self.b[key] = MB(key)
        return self.b[key]


B = Builders()            # opaque
A = Builders()            # alpha (decals, cutouts)
COLLIDERS: list[dict] = []
PROPS: list[dict] = []


def col_box(x0, y0, z0, x1, y1, z1, tag):
    COLLIDERS.append(dict(min=[round(x0, 3), round(y0, 3), round(z0, 3)],
                          max=[round(x1, 3), round(y1, 3), round(z1, 3)], tag=tag))


def col_obb(cx, cy, cz, hx, hy, hz, h=0.0, p=0.0, tag="prop"):
    COLLIDERS.append(dict(center=[round(cx, 3), round(cy, 3), round(cz, 3)],
                          half=[round(hx, 3), round(hy, 3), round(hz, 3)], h=round(h, 2), p=round(p, 3), tag=tag))


def prop(model, x, y, z=None, h=0.0, scale=1.0, solid=True, tint=None, kind="prop", **kw):
    if z is None:
        z = ground_z(x, y)
    e = dict(model=model, src=kind, pos=[round(x, 3), round(y, 3), round(z, 3)], h=round(h, 1),
             scale=scale, solid=solid)
    if tint:
        e["tint"] = tint
    e.update(kw)
    PROPS.append(e)
    return e


# ================================================================ facade frames
class Side:
    """A building side: u runs left -> right as seen from outside, d > 0 is outwards."""
    OUT = {"S": "-y", "N": "+y", "E": "+x", "W": "-x"}
    IN = {"S": "+y", "N": "-y", "E": "-x", "W": "+x"}
    LEFT = {"S": "-x", "N": "+x", "E": "-y", "W": "+y"}
    RIGHT = {"S": "+x", "N": "-x", "E": "+y", "W": "-y"}

    def __init__(self, rect, s):
        x0, y0, x1, y1 = rect
        self.s = s
        if s == "S":
            self.o, self.a, self.n, self.L = (x0, y0), (1, 0), (0, -1), x1 - x0
        elif s == "N":
            self.o, self.a, self.n, self.L = (x1, y1), (-1, 0), (0, 1), x1 - x0
        elif s == "E":
            self.o, self.a, self.n, self.L = (x1, y0), (0, 1), (1, 0), y1 - y0
        else:
            self.o, self.a, self.n, self.L = (x0, y1), (0, -1), (-1, 0), y1 - y0

    def xy(self, u, d):
        return (self.o[0] + self.a[0] * u + self.n[0] * d, self.o[1] + self.a[1] * u + self.n[1] * d)

    def p(self, u, z, d):
        x, y = self.xy(u, d)
        return (x, y, z)

    def facemap(self, faces):
        m = {"out": self.OUT[self.s], "in": self.IN[self.s], "l": self.LEFT[self.s], "r": self.RIGHT[self.s],
             "top": "+z", "bot": "-z"}
        return "all" if faces == "all" else tuple(m[f] for f in faces)

    def box(self, mb, u0, u1, z0, z1, d0, d1, mat, faces="all", tile=None):
        xa, ya = self.xy(u0, d0)
        xb, yb = self.xy(u1, d1)
        mb.box(min(xa, xb), min(ya, yb), z0, max(xa, xb), max(ya, yb), z1, mat, self.facemap(faces), tile)

    def quad(self, mb, u0, u1, z0, z1, d, mat, uvr):
        a0, b0, a1, b1 = uvr
        mb.face([self.p(u0, z0, d), self.p(u1, z0, d), self.p(u1, z1, d), self.p(u0, z1, d)],
                [(a0, b0), (a1, b0), (a1, b1), (a0, b1)], mat)


def cell_uv(cols, rows, c, r, inset=1.5, px=(1024, 1024)):
    """UV rect of atlas cell (column c, row r counted from the top)."""
    du, dv = inset / px[0], inset / px[1]
    return (c / cols + du, 1 - (r + 1) / rows + dv, (c + 1) / cols - du, 1 - r / rows - dv)


GLASS_KINDS = ATLAS["glass"]
FACADE_KINDS = ATLAS["facade_kinds"]
SIGN_CELLS = ATLAS["signs"]["cells"]


def glass_uv(kind, rng):
    idx = [i for i, k in enumerate(GLASS_KINDS) if k == kind] or [0]
    i = rng.choice(idx)
    return cell_uv(8, 4, i % 8, i // 8, 1.0)


def facade_uv(kind, rng):
    idx = [i for i, k in enumerate(FACADE_KINDS) if k == kind] or [0]
    i = rng.choice(idx)
    return cell_uv(4, 4, i % 4, i // 4, 2.0)


def sign_uv(name):
    c, r = SIGN_CELLS.get(name, SIGN_CELLS["OFFICE TO LET"])
    return cell_uv(4, 8, c, r, 2.0, (2048, 1024))


NOTICE = {"quarantine": 0, "checkpoint": 1, "decon": 2, "curfew": 3, "missing_margo": 4, "missing_tomas": 5,
          "missing_ruth": 6, "g_no_evac": 7, "g_cry": 8, "g_underground": 9, "g_12inside": 10, "g_who_signed": 11,
          "x_mark": 12, "red_cross": 13, "hazard": 14, "pharmacy_cross": 15}
DECAL = {"crack": (0, 1), "oil": (2, 3), "puddle": (4, 5), "leaves": (6, 7), "paper": (8,), "blood": (9,),
         "soot": (10,), "tyre": (11,), "manhole": (12,), "drain": (13,), "sandbag": (14,), "tarp": (15,)}


def notice_uv(name):
    i = NOTICE[name]
    return cell_uv(4, 4, i % 4, i // 4, 2.0, (2048, 2048))


def decal_uv(kind, rng):
    i = rng.choice(DECAL[kind])
    return cell_uv(4, 4, i % 4, i // 4, 2.0, (2048, 2048))


def pick_glass(rng, broken_p, burnt=False, low=False):
    if burnt:
        return "burnt" if rng.random() < 0.75 else "broken"
    r = rng.random()
    if r < broken_p:
        return "broken"
    if low and r < broken_p + 0.06:
        return "boarded"
    return rng.choices(["dark", "reflect", "curtain", "blinds"], [0.3, 0.22, 0.3, 0.18])[0]


# ================================================================ ground model
STREETS = PLAN["streets"]


def road_hit(x, y):
    for s in STREETS:
        a0, a1 = s["span"]
        if s["axis"] == "ns":
            if abs(x - s["c"]) < s["road"] / 2 and a0 <= y <= a1:
                return s
        else:
            if abs(y - s["c"]) < s["road"] / 2 and a0 <= x <= a1:
                return s
    return None


def walk_hit(x, y):
    for s in STREETS:
        if s["walk"] <= 0:
            continue
        a0, a1 = s["span"]
        half = s["road"] / 2 + s["walk"]
        if s["axis"] == "ns":
            if abs(x - s["c"]) < half and a0 - half <= y <= a1 + half:
                return s
        else:
            if abs(y - s["c"]) < half and a0 - half <= x <= a1 + half:
                return s
    return None


def in_steps(x, y):
    return inside(STEPS, x, y)


def in_podium(x, y):
    return inside(PODIUM, x, y)


def ground_z(x, y):
    if in_podium(x, y):
        return TZ
    if in_steps(x, y):
        return TZ * min(max((y - STEPS[1]) / (STEPS[3] - STEPS[1]), 0.0), 1.0)
    if road_hit(x, y):
        return 0.0
    return WALK_H


def street_side(x, y):
    """True when the point lies in a street corridor or on the podium (a side seen from public space)."""
    if in_podium(x, y) or in_steps(x, y):
        return True
    for s in STREETS:
        a0, a1 = s["span"]
        half = s["road"] / 2 + s["walk"]
        if s["axis"] == "ns":
            if abs(x - s["c"]) <= half + 0.01 and a0 - half <= y <= a1 + half:
                return True
        else:
            if abs(y - s["c"]) <= half + 0.01 and a0 - half <= x <= a1 + half:
                return True
    return False


def build_ground():
    """Classify a breakpoint grid into road / sidewalk / lot cells, merge and emit geometry + colliders."""
    xs = {BX0, BX1}
    ys = {BY0, BY1}
    for s in STREETS:
        hw, hc = s["road"] / 2, s["road"] / 2 + s["walk"]
        a0, a1 = s["span"]
        if s["axis"] == "ns":
            xs |= {s["c"] - hw, s["c"] + hw, s["c"] - hc, s["c"] + hc}
            ys |= {a0, a1, a0 - hc, a1 + hc}
        else:
            ys |= {s["c"] - hw, s["c"] + hw, s["c"] - hc, s["c"] + hc}
            xs |= {a0, a1, a0 - hc, a1 + hc}
    for r in (PODIUM, STEPS):
        xs |= {r[0], r[2]}
        ys |= {r[1], r[3]}
    for k in range(NCX + 1):
        xs.add(BX0 + k * CELL)
    for k in range(NCY + 1):
        ys.add(BY0 + k * CELL)
    xs = sorted(v for v in xs if BX0 <= v <= BX1)
    ys = sorted(v for v in ys if BY0 <= v <= BY1)
    cls = {}
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if in_podium(cx, cy) or in_steps(cx, cy):
                c = "x"
            elif road_hit(cx, cy):
                s = road_hit(cx, cy)
                c = "rk" if s["id"] == "kessler" else ("ra" if s["kind"] == "alley" else "r")
            elif walk_hit(cx, cy):
                c = "w"
            else:
                c = "l"
            cls[(i, j)] = c
    nroad = nraised = 0
    raised_rects = []
    # greedy: merge runs along y inside one column and one 50 m cell
    for i in range(len(xs) - 1):
        j = 0
        while j < len(ys) - 1:
            c = cls[(i, j)]
            k = j
            cc = cell_of((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)
            while k + 1 < len(ys) - 1 and cls[(i, k + 1)] == c and \
                    cell_of((xs[i] + xs[i + 1]) / 2, (ys[k + 1] + ys[k + 2]) / 2) == cc:
                k += 1
            x0, x1, y0, y1 = xs[i], xs[i + 1], ys[j], ys[k + 1]
            if c in ("r", "rk", "ra"):
                road_rect(x0, y0, x1, y1, c)
                nroad += 1
            elif c in ("w", "l"):
                raised_rect(x0, y0, x1, y1, c)
                raised_rects.append([round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)])
                nraised += 1
            j = k + 1
    # curbs: raised grid cells next to road cells
    def is_road(i, j):
        return cls.get((i, j), "x") in ("r", "rk", "ra")

    ncurb = 0
    for (i, j), c in cls.items():
        if c not in ("w", "l"):
            continue
        x0, x1, y0, y1 = xs[i], xs[i + 1], ys[j], ys[j + 1]
        for (ni, nj, edge) in ((i - 1, j, "W"), (i + 1, j, "E"), (i, j - 1, "S"), (i, j + 1, "N")):
            if is_road(ni, nj):
                alley = cls.get((ni, nj)) == "ra"
                curb(x0, y0, x1, y1, edge, alley)
                ncurb += 1
    col_box(BX0 - 600, BY0 - 600, -1.0, BX1 + 600, BY1 + 600, 0.0, "ground")
    log("ground: road rects", nroad, "raised rects", nraised, "curb edges", ncurb)
    return raised_rects


def road_shade(kind):
    def f(x, y, z):
        n = hash01(round(x / 4), round(y / 4))
        w = 0.86 + 0.14 * n
        if kind == "rk":                                     # darker wheel tracks in the lanes
            lane = (abs(x) % 3.5) / 3.5
            w *= 0.92 + 0.08 * abs(lane - 0.5) * 2
        return (w, w * 0.995, w * 0.99)
    return f


def road_rect(x0, y0, x1, y1, kind):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    mb = B.get("street", cx, cy)
    mb.shade = road_shade(kind)
    mat = M.road if kind == "rk" else M.asphalt
    step = 4.0
    nx, ny = max(1, round((x1 - x0) / step)), max(1, round((y1 - y0) / step))
    for a in range(nx):
        for b in range(ny):
            xa, xb = x0 + (x1 - x0) * a / nx, x0 + (x1 - x0) * (a + 1) / nx
            ya, yb = y0 + (y1 - y0) * b / ny, y0 + (y1 - y0) * (b + 1) / ny
            mb.box(xa, ya, -0.2, xb, yb, 0.0, mat, faces=("+z",))
    mb.shade = None


def raised_rect(x0, y0, x1, y1, kind):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    mb = B.get("street", cx, cy)
    near = abs(cx) < 30 and -70 < cy < 112
    mat = (M.pavers if near else M.pavement) if kind == "w" else M.lot

    def shade(x, y, z):
        n = hash01(round(x / 3), round(y / 3), 7)
        w = 0.84 + 0.16 * n
        return (w, w, w * 0.98)
    mb.shade = shade
    step = 4.0
    nx, ny = max(1, round((x1 - x0) / step)), max(1, round((y1 - y0) / step))
    for a in range(nx):
        for b in range(ny):
            xa, xb = x0 + (x1 - x0) * a / nx, x0 + (x1 - x0) * (a + 1) / nx
            ya, yb = y0 + (y1 - y0) * b / ny, y0 + (y1 - y0) * (b + 1) / ny
            mb.box(xa, ya, -0.2, xb, yb, WALK_H, mat, faces=("+z",))
    mb.shade = None
    col_box(x0, y0, -1.0, x1, y1, WALK_H, "walk")


def curb(x0, y0, x1, y1, edge, alley):
    """Curb stone along one edge of a raised cell (vertical face + 0.3 m top strip)."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    mb = B.get("street", cx, cy)

    def shade(x, y, z):
        w = 0.78 + 0.18 * hash01(round(x), round(y), 3) - (0.2 if z < 0.05 else 0.0)
        return (w, w, w)
    mb.shade = shade
    t = 0.3
    zc = WALK_H + 0.005
    if edge == "W":
        mb.box(x0 - 0.0, y0, -0.2, x0 + t, y1, zc, M.curb, faces=("-x", "+z"))
    elif edge == "E":
        mb.box(x1 - t, y0, -0.2, x1, y1, zc, M.curb, faces=("+x", "+z"))
    elif edge == "S":
        mb.box(x0, y0, -0.2, x1, y0 + t, zc, M.curb, faces=("-y", "+z"))
    else:
        mb.box(x0, y1 - t, -0.2, x1, y1, zc, M.curb, faces=("+y", "+z"))
    mb.shade = None


# ================================================================ buildings
BUILDINGS = PLAN["buildings"]
BRECT = {b["id"]: b["rect"] for b in BUILDINGS}


def b_height(b):
    return b["ground_h"] + (b["floors"] - 1) * b["floor_h"]


def side_cover(b, s):
    """Fraction of the side covered by neighbours / podium and the lowest covering height."""
    sd = Side(b["rect"], s)
    n = max(4, int(sd.L))
    hits, hmin, pod = 0, 1e9, 0
    for k in range(n):
        u = (k + 0.5) / n * sd.L
        x, y = sd.xy(u, 0.6)
        h = None
        for o in BUILDINGS:
            if o is b:
                continue
            if inside(o["rect"], x, y):
                h = b_height(o) + 1.0
                break
        if h is None and in_podium(x, y):
            h = TZ
            pod += 1
        if h is not None:
            hits += 1
            hmin = min(hmin, h)
    return hits / n, (hmin if hits else 0.0), pod / n


def parse_damage(b):
    out = dict(broken=0.15, soot=set(), burning=set(), looted=False, bullets=False)
    for d in b["damage"]:
        k, _, v = d.partition(":")
        if k == "broken_windows":
            out["broken"] = float(v)
        elif k == "soot":
            out["soot"].add(int(v))
        elif k == "burning":
            out["burning"].add(int(v))
            out["soot"].add(int(v))
        elif k == "looted":
            out["looted"] = True
        elif k == "bullet_marks":
            out["bullets"] = True
    return out


FIRES: list[dict] = []


def building(b):
    rng = random.Random(b["id"])
    x0, y0, x1, y1 = b["rect"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    H = b_height(b)
    style = b["style"]
    dmg = parse_damage(b)
    mb = B.get("arch", cx, cy)
    tint = (0.9 + 0.1 * rng.random(),) * 3
    hue = rng.uniform(-0.03, 0.03)
    tint = (tint[0] * (1 + hue), tint[1], tint[2] * (1 - hue))
    soot_z = [(b["ground_h"] + (f - 1) * b["floor_h"], b["ground_h"] + f * b["floor_h"] + 2.0) for f in dmg["soot"]]

    def shade(x, y, z):
        g = 1.0 - 0.28 * math.exp(-max(z, 0.0) / 1.4)                  # ground grime / splash
        g *= 0.93 + 0.07 * hash01(round(x / 2.0), round(y / 2.0), round(z / 3.0))
        if z > H - 1.0:
            g *= 0.9                                                       # rain runoff under the parapet
        for (za, zb) in soot_z:
            if za - 0.5 <= z <= zb:
                g *= 0.35 + 0.4 * (z - za + 0.5) / (zb - za + 0.5)
        return (tint[0] * g, tint[1] * g, tint[2] * g)
    mb.shade = shade
    wall = wall_mat(style)
    detail = b["detail"]
    for s in "NESW":
        frac, hc, pod = side_cover(b, s)
        if frac > 0.85 and hc >= H:
            continue
        sd = Side(b["rect"], s)
        z_start = hc if frac > 0.85 else 0.0
        if frac > 0.85 and pod < 0.5:                    # blank party wall above a lower neighbour
            sd.box(mb, 0, sd.L, z_start, H, -0.25, 0, wall, ("out",))
            continue
        cxo, cyo = sd.xy(sd.L / 2, 3.0)
        public = street_side(cxo, cyo)
        if detail == "hero" and public:
            hero_facade(mb, b, sd, rng, dmg, wall, H, front=(s == b["front"]), z_start=max(z_start, 0.0))
        else:
            atlas_facade(mb, b, sd, rng, dmg, H, shopfront=(detail != "far" and public and s == b["front"]))
    roof(mb, b, rng, H, wall)
    mb.shade = None
    col_box(x0, y0, -1.0, x1, y1, H + 1.2, "building")
    for f in dmg["burning"]:
        z = b["ground_h"] + (f - 1) * b["floor_h"] + 1.2
        sd = Side(b["rect"], b["front"])
        for k in range(2):
            u = sd.L * (0.3 + 0.35 * k)
            x, y = sd.xy(u, -0.6)
            FIRES.append(dict(pos=[round(x, 2), round(y, 2), round(z, 2)], building=b["id"]))


def bay_layout(L, target):
    n = max(1, round(L / target))
    return n, L / n


def hero_facade(mb, b, sd, rng, dmg, wall, H, front, z_start):
    style = b["style"]
    gh, fh, floors = b["ground_h"], b["floor_h"], b["floors"]
    office = style in ("precast", "concrete_tile", "cladding", "institute", "stone_block") or b["ground"] in ("bank", "clinic", "police")
    n, bw = bay_layout(sd.L, 3.3 if not office else 3.0)
    ww = min(max(bw * (0.62 if office else 0.46), 1.0), 2.2)
    D = 0.25
    trim = M.trim
    frame = M.frame_d if office else M.frame_w
    wa = A.get("cutout", *sd.xy(sd.L / 2, 0))
    # ground floor
    if z_start < gh - 0.5:
        if front and b["ground"] not in ("residential_lobby",):
            storefront(mb, wa, b, sd, rng, dmg, n, bw, gh)
        else:
            ground_windows(mb, wa, b, sd, rng, dmg, n, bw, ww, gh, front)
        if "string_course" in b["features"] or style == "stone_base_brick":
            sd.box(mb, -0.08, sd.L + 0.08, gh - 0.05, gh + 0.22, 0, 0.09, trim, ("out", "top", "bot", "l", "r"))
    # upper floors
    for f in range(1, floors):
        zf = gh + (f - 1) * fh
        if zf + fh <= z_start + 0.2:
            continue
        zs = zf + 0.85
        zt = zf + fh - 0.5
        burnt = f in dmg["soot"]
        sd.box(mb, 0, sd.L, zf, zs, -D, 0, wall, ("out", "top"))
        sd.box(mb, 0, sd.L, zt, zf + fh, -D, 0, wall, ("out", "bot"))
        prev = 0.0
        for i in range(n):
            c = (i + 0.5) * bw
            a0, a1 = c - ww / 2, c + ww / 2
            faces = ("out", "r") if i == 0 else ("out", "l", "r")
            sd.box(mb, prev, a0, zs, zt, -D, 0, wall, faces if i > 0 else ("out", "r"))
            prev = a1
            kind = pick_glass(rng, dmg["broken"], burnt)
            sd.quad(mb, a0, a1, zs, zt, -D, M.glass, glass_uv(kind, rng))
            # sill and lintel
            sd.box(mb, a0 - 0.07, a1 + 0.07, zs - 0.07, zs, -0.02, 0.07, trim, ("out", "top", "bot", "l", "r"))
            if style in BRICKY:
                sd.box(mb, a0 - 0.1, a1 + 0.1, zt, zt + 0.22, 0, 0.025, trim, ("out", "bot", "top", "l", "r"))
            # frame: mullion and transom (not on broken / boarded panes)
            if kind not in ("broken", "boarded", "burnt"):
                if ww > 1.15:
                    sd.box(mb, c - 0.03, c + 0.03, zs, zt, -D + 0.01, -D + 0.07, frame, ("out", "l", "r"))
                tz = zs + (zt - zs) * 0.72
                sd.box(mb, a0, a1, tz - 0.03, tz + 0.03, -D + 0.01, -D + 0.07, frame, ("out", "top", "bot"))
            if kind == "boarded":
                for k in range(3):
                    zz = zs + 0.25 + k * 0.55
                    sd.box(mb, a0 - 0.05, a1 + 0.05, zz, zz + 0.22, 0.0, 0.03, M.debris, ("out", "top", "bot"))
            if burnt:
                soot_decal(sd, c, zt, rng)
            # balconies on some bays
            if "balconies" in b["features"] and i % 2 == 1 and f >= 1:
                balcony(mb, sd, c, zf, bw, rng)
            if "ac_units" in b["features"] and rng.random() < 0.35:
                sd.box(mb, c - 0.35, c + 0.35, zs - 0.62, zs - 0.12, 0, 0.45, M.white, ("out", "top", "bot", "l", "r"))
        sd.box(mb, prev, sd.L, zs, zt, -D, 0, wall, ("out", "l"))
    # cornice
    if "cornice" in b["features"]:
        sd.box(mb, -0.3, sd.L + 0.3, H - 0.5, H - 0.25, 0, 0.18, trim, ("out", "bot", "top", "l", "r"))
        sd.box(mb, -0.4, sd.L + 0.4, H - 0.25, H + 0.05, 0, 0.36, trim, ("out", "bot", "top", "l", "r"))
    if "pilasters" in b["features"]:
        for i in range(n + 1):
            u = i * bw
            sd.box(mb, u - 0.3, u + 0.3, gh, H - 0.5, 0, 0.16, M.stone, ("out", "l", "r"))
    if sd.s == b["front"]:
        if "scaffold" in b["features"]:
            scaffold(mb, sd, gh, H, rng)
        if "canopy" in b["features"]:
            c = sd.L / 2
            sd.box(mb, c - 3.0, c + 3.0, gh - 0.9, gh - 0.55, 0, 3.4, M.frame_d, "all")
            for k in (-2.8, 2.8):
                sd.box(mb, c + k - 0.06, c + k + 0.06, 0.0, gh - 0.9, 3.2, 3.32, M.pole, ("out", "in", "l", "r"))
                col_obb(*sd.xy(c + k, 3.26), 1.6, 0.1, 0.1, 1.6, tag="post")
        if "green_cross" in b["features"]:
            u = 1.2
            sd.box(mb, u - 0.05, u + 0.05, gh + 0.4, gh + 1.6, 0, 0.6, M.pole, "all")
            pharmacy_cross(sd, u, gh + 0.4)
        if "blue_lamp" in b["features"]:
            for k in (-1.4, 1.4):
                u = sd.L / 2 + k
                sd.box(mb, u - 0.18, u + 0.18, 2.6, 3.0, 0, 0.36, M.blue_lamp, "all")
                sd.box(mb, u - 0.04, u + 0.04, 2.3, 2.6, 0, 0.12, M.pole, "all")
        if "entrance_steps" in b["features"]:
            c = sd.L / 2
            for k in range(3):
                sd.box(mb, c - 2.6 + k * 0.3, c + 2.6 - k * 0.3, 0.0, 0.33 + k * 0.17, 0, 1.2 - k * 0.35, M.stone,
                       ("out", "top", "l", "r"))
        if "parapet_sign" in b["features"] and b.get("sign"):
            c = sd.L / 2
            sd.box(mb, c - 6.2, c + 6.2, H + 0.2, H + 2.4, -0.2, 0.0, M.frame_d, "all")
            sd.quad(wa, c - 6.0, c + 6.0, H + 0.3, H + 2.3, 0.02, M.signs, sign_uv(b["sign"]))
        if "trolley_bay" in b["features"]:
            u = sd.L - 4.0
            sd.box(mb, u - 2.0, u + 2.0, 0.0, 2.3, 1.0, 1.06, M.pole, ("out", "in", "l", "r"))
            sd.box(mb, u - 2.0, u + 2.0, 2.3, 2.4, 1.0, 3.0, M.corrugated, "all")
    if "fire_escape_e" in b["features"] and sd.s == "E" or "fire_escape_s" in b["features"] and sd.s == "S":
        fire_escape(mb, sd, b, rng)
    # street-level dressing on public sides: posters, graffiti, search marks
    if z_start < 1.0:
        dress_wall(wa, sd, b, rng, gh)


def storefront(mb, wa, b, sd, rng, dmg, n, bw, gh):
    sealed = b["access"] == "sealed"
    fascia = M.fascia[rng.randrange(len(M.fascia))]
    if b["ground"] in ("bank", "hotel", "police", "clinic"):
        fascia = M.stone
    zf = gh - 1.05
    sd.box(mb, -0.05, sd.L + 0.05, zf, gh, -0.3, 0.14, fascia, ("out", "bot", "top", "l", "r"))
    sd.box(mb, 0, sd.L, gh - 0.02, gh + 0.02, -0.3, 0, M.trim, ("out",))
    door_bay = n // 2 if n > 1 else 0
    for i in range(n + 1):
        u = i * bw
        w = 0.24 if 0 < i < n else 0.3
        sd.box(mb, u - w, u + w, 0.0, zf, -0.3, 0.1, M.stone if b["style"] in BRICKY else wall_mat(b["style"]),
               ("out", "l", "r") if 0 < i < n else ("out", "r" if i == 0 else "l"))
    for i in range(n):
        a0, a1 = i * bw + 0.24, (i + 1) * bw - 0.24
        xc, yc = sd.xy((a0 + a1) / 2, 2.0)
        if in_steps(xc, yc):                                     # bays beside the Institute Steps: blank stone
            sd.box(mb, a0, a1, 0, zf, -0.3, -0.02, M.stone, ("out",))
            continue
        if i == door_bay:
            # recessed door with transom
            sd.box(mb, a0, a1, 2.5, zf, -0.3, -0.05, fascia, ("out", "bot"))
            sd.quad(mb, a0, a1, 0.0, 2.5, -0.9, M.glass, glass_uv("dark" if not dmg["looted"] else "broken", rng))
            sd.box(mb, a0, a1, 0.0, 2.5, -0.9, -0.3, M.dark, ("top",))
            for uu in (a0, a1):
                sd.box(mb, uu - 0.01, uu + 0.01, 0.0, 2.5, -0.9, -0.3, M.frame_d, ("l", "r"))
            sd.box(mb, a0 - 0.01, a1 + 0.01, -0.2, 0.02, -0.9, -0.3, M.stone, ("top",))
            if sealed and rng.random() < 0.8:
                sd.box(mb, a0, a1, 0.0, 2.5, -0.06, 0.0, M.shutter2 if rng.random() < 0.5 else M.shutter, ("out",))
            mark_door(wa, sd, (a0 + a1) / 2, rng)
            continue
        sd.box(mb, a0, a1, 0.0, 0.6, -0.3, -0.04, M.stone, ("out", "top"))
        kind = "broken" if (dmg["looted"] and rng.random() < 0.7) else pick_glass(rng, dmg["broken"] * 0.7, low=True)
        if kind in ("curtain", "blinds"):
            kind = "dark"
        sd.quad(mb, a0, a1, 0.6, zf, -0.2, M.glass, glass_uv(kind, rng))
        sd.box(mb, a0, a1, zf - 0.06, zf, -0.2, -0.1, M.frame_d, ("bot", "out"))
        if (sealed and rng.random() < 0.75) or (not sealed and rng.random() < 0.25):
            down = 0.0 if rng.random() < 0.6 else rng.uniform(0.6, 1.6)
            sd.box(mb, a0, a1, down, zf, -0.08, -0.02, M.shutter if rng.random() < 0.55 else M.shutter2, ("out", "bot"))
            sd.box(mb, a0, a1, zf - 0.3, zf, -0.02, 0.22, M.metal, ("out", "bot"))
            if rng.random() < 0.35:
                graffiti(wa, sd, (a0 + a1) / 2, 1.0, min(2.2, a1 - a0), rng, d=-0.0)
    if b.get("sign"):
        c = sd.L / 2
        sw = min(sd.L - 1.2, 4.4)
        sd.quad(wa, c - sw / 2, c + sw / 2, zf + 0.12, gh - 0.1, 0.15, M.signs, sign_uv(b["sign"]))


def ground_windows(mb, wa, b, sd, rng, dmg, n, bw, ww, gh, front):
    wall = wall_mat(b["style"])
    base = M.stone if b["style"] == "stone_base_brick" else wall
    D = 0.25
    zs, zt = 1.0, gh - 0.6
    door_bay = n // 2 if front else -1
    sd.box(mb, 0, sd.L, 0.0, zs, -D, 0, base, ("out", "top"))
    sd.box(mb, 0, sd.L, zt, gh, -D, 0, base, ("out", "bot"))
    prev = 0.0
    for i in range(n):
        c = (i + 0.5) * bw
        w = ww if i != door_bay else 1.6
        a0, a1 = c - w / 2, c + w / 2
        sd.box(mb, prev, a0, zs, zt, -D, 0, base, ("out", "r") if i == 0 else ("out", "l", "r"))
        prev = a1
        xc, yc = sd.xy(c, 2.0)
        if in_steps(xc, yc):
            sd.box(mb, a0, a1, zs, zt, -D, -0.02, base, ("out",))
            continue
        if i == door_bay:
            sd.box(mb, a0, a1, 0.0, zs, -D, 0, base, ("top",))
            sd.quad(mb, a0, a1, 0.15, zt, -0.7, M.glass, glass_uv("dark", rng))
            sd.box(mb, a0, a1, 0.15, zt, -0.7, -D, M.dark, ("top", "l", "r"))
            sd.box(mb, a0 - 0.6, a1 + 0.6, zt + 0.05, zt + 0.3, 0, 1.4, M.frame_d, "all")       # entrance canopy
            mark_door(wa, sd, c, rng)
            continue
        kind = pick_glass(rng, dmg["broken"], low=True)
        sd.quad(mb, a0, a1, zs, zt, -D, M.glass, glass_uv(kind, rng))
        sd.box(mb, a0 - 0.07, a1 + 0.07, zs - 0.07, zs, -0.02, 0.07, M.trim, ("out", "top", "bot", "l", "r"))
        if rng.random() < 0.3:                                    # security grille
            for k in range(5):
                uu = a0 + (k + 0.5) * (a1 - a0) / 5
                sd.box(mb, uu - 0.012, uu + 0.012, zs, zt, 0.0, 0.03, M.pole, ("out", "l", "r"))
    sd.box(mb, prev, sd.L, zs, zt, -D, 0, base, ("out", "l"))


def balcony(mb, sd, c, zf, bw, rng):
    w = min(bw * 0.8, 2.8)
    sd.box(mb, c - w / 2, c + w / 2, zf - 0.05, zf + 0.12, 0, 1.15, M.trim, "all")
    sd.box(mb, c - w / 2, c + w / 2, zf + 0.12, zf + 1.05, 1.08, 1.15, M.trim, ("out", "in", "top", "l", "r"))
    for side in (-1, 1):
        u = c + side * (w / 2 - 0.035)
        sd.box(mb, u - 0.035, u + 0.035, zf + 0.12, zf + 1.05, 0, 1.08, M.trim, ("l", "r", "top"))
    if rng.random() < 0.3:                                       # junk on the balcony
        sd.box(mb, c - 0.5, c - 0.1, zf + 0.12, zf + 0.5, 0.3, 0.7, M.corrugated, "all")


def fire_escape(mb, sd, b, rng):
    gh, fh, floors = b["ground_h"], b["floor_h"], b["floors"]
    u0 = sd.L * 0.18
    u1 = u0 + 5.0
    dep = 1.25
    for f in range(1, floors):
        zf = gh + (f - 1) * fh
        sd.box(mb, u0, u1, zf - 0.08, zf, 0.02, dep, M.metal, "all")
        sd.box(mb, u0, u1, zf + 0.95, zf + 1.0, dep - 0.04, dep, M.metal, ("out", "top", "bot"))
        for k in range(6):
            uu = u0 + k * (u1 - u0) / 5
            sd.box(mb, uu - 0.02, uu + 0.02, zf, zf + 1.0, dep - 0.04, dep, M.metal, ("out", "l", "r"))
        if f < floors - 1:                                       # flight to the next landing
            steps = 12
            for k in range(steps):
                uu = u0 + 0.6 + k * (u1 - u0 - 1.4) / steps
                zz = zf + (k + 1) * fh / steps
                sd.box(mb, uu, uu + 0.32, zz - 0.04, zz, 0.15, 0.85, M.metal, ("top", "bot", "out"))
    # drop ladder (raised)
    sd.box(mb, u1 - 0.7, u1 - 0.66, gh - 2.0, gh, dep - 0.3, dep - 0.26, M.metal, ("out", "l", "r"))
    sd.box(mb, u1 - 0.24, u1 - 0.2, gh - 2.0, gh, dep - 0.3, dep - 0.26, M.metal, ("out", "l", "r"))


def scaffold(mb, sd, gh, H, rng):
    top = min(H, gh + 9.0)
    n = max(2, int(sd.L / 2.5))
    for i in range(n + 1):
        u = 0.4 + i * (sd.L - 0.8) / n
        for d in (0.35, 1.45):
            sd.box(mb, u - 0.03, u + 0.03, 0.0, top, d - 0.03, d + 0.03, M.pole, ("out", "in", "l", "r"))
        x, y = sd.xy(u, 0.9)
        col_obb(x, y, 1.2, 0.08 if sd.s in "NS" else 0.6, 0.6 if sd.s in "NS" else 0.08, 1.2, tag="scaffold")
    z = 2.2
    while z < top:
        sd.box(mb, 0.3, sd.L - 0.3, z - 0.05, z, 0.3, 1.5, M.debris, "all")
        sd.box(mb, 0.3, sd.L - 0.3, z + 0.95, z + 1.0, 1.45, 1.5, M.pole, ("out", "top"))
        z += 2.2
    wa = A.get("cutout", *sd.xy(sd.L / 2, 0))
    sd.quad(wa, 0.4, sd.L * 0.6, 2.3, min(top, 8.0), 1.55, M.decal, decal_uv("tarp", rng))


def roof(mb, b, rng, H, wall):
    x0, y0, x1, y1 = b["rect"]
    mb.box(x0, y0, H - 0.3, x1, y1, H, M.roof, faces=("+z",))
    ph = 0.9 if b["detail"] != "far" else 0.6
    t = 0.25
    for (a0, b0, a1, b1) in ((x0, y0, x1, y0 + t), (x0, y1 - t, x1, y1), (x0, y0, x0 + t, y1), (x1 - t, y0, x1, y1)):
        mb.box(a0, b0, H, a1, b1, H + ph, wall, faces=("+x", "-x", "+y", "-y"))
    mb.box(x0 - 0.04, y0 - 0.04, H + ph, x1 + 0.04, y1 + 0.04, H + ph + 0.08, M.trim, faces=("+z", "+x", "-x", "+y", "-y"))
    if b["detail"] == "far":
        return
    w, d = x1 - x0, y1 - y0
    for _ in range(rng.randint(1, 4)):
        kx, ky = rng.uniform(x0 + 2, x1 - 3), rng.uniform(y0 + 2, y1 - 3)
        kind = rng.random()
        if kind < 0.5:
            mb.box(kx, ky, H, kx + 1.6, ky + 1.1, H + 1.1, M.white, "all")
        elif kind < 0.75 and w > 8 and d > 8:
            mb.box(kx, ky, H, kx + 2.6, ky + 3.2, H + 2.7, wall, "all")
            mb.box(kx - 0.1, ky - 0.1, H + 2.7, kx + 2.7, ky + 3.3, H + 2.85, M.trim, "all")
        else:
            for lx, ly in ((0.2, 0.2), (1.8, 0.2), (0.2, 1.8), (1.8, 1.8)):
                mb.box(kx + lx, ky + ly, H, kx + lx + 0.1, ky + ly + 0.1, H + 1.5, M.metal, "all")
            mb.tube((kx + 1.0, ky + 1.0, H + 1.5), (kx + 1.0, ky + 1.0, H + 3.6), 1.15, 1.15, M.metal, seg=10)
    if "roof_stair" in b["features"]:
        mb.box(x0 + 2, y0 + 2, H, x0 + 5, y0 + 6, H + 2.8, wall, "all")


def atlas_facade(mb, b, sd, rng, dmg, H, shopfront):
    fm = facade_mat(b["style"])
    gh, fh, floors = b["ground_h"], b["floor_h"], b["floors"]
    n, bw = bay_layout(sd.L, 3.2)
    wa = A.get("cutout", *sd.xy(sd.L / 2, 0))
    z = 0.0
    rows = [(0.0, gh, 0)] + [(gh + (f - 1) * fh, gh + f * fh, f) for f in range(1, floors)]
    for (za, zb, f) in rows:
        if f == 0 and shopfront:
            simple_shop(mb, wa, b, sd, rng, dmg, n, bw, gh)
            continue
        burnt = f in dmg["soot"]
        for i in range(n):
            if burnt:
                kind = "burnt" if rng.random() < 0.7 else "broken"
            elif rng.random() < dmg["broken"]:
                kind = "broken"
            elif f == 0 and rng.random() < 0.2:
                kind = "boarded"
            else:
                kind = rng.choice(["dark", "curtain", "reflect", "blinds", "dark", "curtain"])
            sd.quad(mb, i * bw, (i + 1) * bw, za, zb, 0.0, fm, facade_uv(kind, rng))
    if b["detail"] == "mid":
        sd.box(mb, -0.2, sd.L + 0.2, H - 0.45, H, 0, 0.25, M.trim, ("out", "bot", "top", "l", "r"))
        sd.box(mb, -0.05, sd.L + 0.05, gh - 0.1, gh + 0.12, 0, 0.08, M.trim, ("out", "bot", "top"))


def simple_shop(mb, wa, b, sd, rng, dmg, n, bw, gh):
    fascia = M.fascia[rng.randrange(len(M.fascia))]
    zf = gh - 0.95
    sd.box(mb, 0, sd.L, zf, gh, -0.2, 0.1, fascia, ("out", "bot", "top"))
    for i in range(n):
        a0, a1 = i * bw + 0.2, (i + 1) * bw - 0.2
        sd.box(mb, i * bw - 0.2, i * bw + 0.2, 0, zf, -0.2, 0.05, M.trim, ("out", "l", "r"))
        if rng.random() < 0.55:
            sd.box(mb, a0, a1, 0.0, zf, -0.2, -0.05, M.shutter if rng.random() < 0.5 else M.shutter2, ("out",))
        else:
            sd.quad(mb, a0, a1, 0.0, zf, -0.2, M.glass, glass_uv("broken" if rng.random() < 0.5 else "dark", rng))
    sd.box(mb, sd.L - 0.2, sd.L, 0, zf, -0.2, 0.05, M.trim, ("out", "l"))
    names = ["DRY CLEANING", "NEWS & TOBACCO", "QUICK PRINT", "DENTAL CARE", "KEY CUTTING", "TAILOR",
             "HAIR STUDIO", "PAWN & LOAN", "NOODLE BAR", "OFFICE TO LET"]
    if b["ground"] == "shop" or b.get("sign"):
        name = b.get("sign") or rng.choice(names)
        c = sd.L / 2
        sw = min(sd.L - 1.0, 3.8)
        sd.quad(wa, c - sw / 2, c + sw / 2, zf + 0.1, gh - 0.08, 0.11, M.signs, sign_uv(name))


# ---------------------------------------------------------------- wall dressing (alpha)
def mark_door(wa, sd, u, rng):
    if rng.random() < 0.55:
        sd.quad(wa, u - 0.45, u + 0.45, 1.3, 2.2, 0.03, M.notices, notice_uv("x_mark"))


def graffiti(wa, sd, u, z, w, rng, d=0.02, name=None):
    name = name or rng.choice(["g_no_evac", "g_cry", "g_12inside"])
    sd.quad(wa, u - w / 2, u + w / 2, z, z + w * 0.5, d + 0.03, M.notices, notice_uv(name))


def dress_wall(wa, sd, b, rng, gh):
    for _ in range(rng.randint(0, 3)):
        u = rng.uniform(0.6, sd.L - 0.6)
        name = rng.choice(["missing_margo", "missing_tomas", "missing_ruth", "curfew"])
        w = 0.45 if name != "curfew" else 0.6
        z = rng.uniform(1.2, 1.7)
        sd.quad(wa, u - w / 2, u + w / 2, z, z + w * 1.25, 0.12, M.notices, notice_uv(name))


def soot_decal(sd, u, zt, rng):
    wa = A.get("decal", *sd.xy(u, 0))
    sd.quad(wa, u - 1.2, u + 1.2, zt - 0.3, zt + 2.6, 0.04, M.decal, decal_uv("soot", rng))


def pharmacy_cross(sd, u, z):
    wa = A.get("cutout", *sd.xy(u, 0))
    # double-sided projecting sign: two quads facing left and right along the facade
    x0, y0 = sd.xy(u, 0.12)
    x1, y1 = sd.xy(u, 1.1)
    uvr = notice_uv("pharmacy_cross")
    for flip in (False, True):
        pa, pb = ((x0, y0), (x1, y1)) if not flip else ((x1, y1), (x0, y0))
        wa.face([(pa[0], pa[1], z), (pb[0], pb[1], z), (pb[0], pb[1], z + 1.0), (pa[0], pa[1], z + 1.0)],
                [(uvr[0], uvr[1]), (uvr[2], uvr[1]), (uvr[2], uvr[3]), (uvr[0], uvr[3])], M.notices)


# ================================================================ decals on the ground
def ground_decal(x, y, w, h, kind, rng, rot=None, wet=None, z=None):
    mb = A.get("decal", x, y)
    if z is None:
        z = ground_z(x, y) + (0.014 if kind not in ("manhole", "drain") else 0.01)
    a = rng.uniform(0, 2 * math.pi) if rot is None else rot
    ca, sa = math.cos(a), math.sin(a)
    pts = []
    for (dx, dy) in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        pts.append((x + dx * ca - dy * sa, y + dx * sa + dy * ca, z))
    u0, v0, u1, v1 = decal_uv(kind, rng)
    wet = kind in ("puddle", "oil", "blood") if wet is None else wet
    mb.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], M.decal_wet if wet else M.decal)


def marking(x0, y0, x1, y1, strip, z=0.01):
    """Road marking strip (markings.png column `strip`); long axis along the longer side."""
    mb = A.get("decal", (x0 + x1) / 2, (y0 + y1) / 2)
    u0, u1 = strip * 0.25 + 0.025, strip * 0.25 + 0.225
    if (y1 - y0) >= (x1 - x0):
        L = (y1 - y0) / 4.0
        mb.face([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], [(u0, 0), (u1, 0), (u1, L), (u0, L)], M.markings)
    else:
        L = (x1 - x0) / 4.0
        mb.face([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], [(u0, 0), (u0, L), (u1, L), (u1, 0)], M.markings)


def street_markings():
    rng = random.Random(77)
    inter = {}
    for s in STREETS:
        if s["kind"] == "alley":
            continue
        cuts = []
        for o in STREETS:
            if o is s or o["axis"] == s["axis"] or o["kind"] == "alley":
                continue
            if o["span"][0] <= s["c"] <= o["span"][1]:
                half = o["road"] / 2 + o["walk"]
                cuts.append((o["c"] - half, o["c"] + half))
        if s["id"] == "kessler":
            cuts.append((STEPS[1] - 1.0, 1e9))
        inter[s["id"]] = cuts
        a0, a1 = s["span"]
        a0, a1 = max(a0, BY0 if s["axis"] == "ns" else BX0), min(a1, BY1 if s["axis"] == "ns" else BX1)

        def segments():
            pos = a0
            for (c0, c1) in sorted(cuts):
                if c1 < pos or c0 > a1:
                    continue
                if c0 > pos:
                    yield pos, c0
                pos = max(pos, c1)
            if pos < a1:
                yield pos, a1
        c = s["c"]
        for (p0, p1) in segments():
            if s["id"] == "kessler":
                for off in (-0.16, 0.16):                                     # double yellow centre line
                    marking(c + off - 0.06, p0, c + off + 0.06, p1, 2)
                for lane in (-3.5, 3.5):                                      # dashed lane dividers
                    p = p0 + 2.0
                    while p + 3.0 < p1:
                        marking(c + lane - 0.07, p, c + lane + 0.07, p + 3.0, 0)
                        p += 9.0
            else:
                p = p0 + 1.5
                while p + 3.0 < p1:
                    if s["axis"] == "ns":
                        marking(c - 0.06, p, c + 0.06, p + 3.0, 0)
                    else:
                        marking(p, c - 0.06, p + 3.0, c + 0.06, 0)
                    p += 7.5
            # stop lines and zebra crossings at both ends of the segment (where an intersection is)
            for end, sgn in ((p0, 1), (p1, -1)):
                if any(abs(end - cc) < 0.01 for cut in cuts for cc in cut):
                    hw = s["road"] / 2
                    zebra_start = end + sgn * 0.6
                    for k in range(int(s["road"] / 1.1)):
                        q = c - hw + 0.3 + k * 1.1
                        if q + 0.55 > c + hw:
                            break
                        if s["axis"] == "ns":
                            ya, yb = sorted((zebra_start, zebra_start + sgn * 3.0))
                            marking(q, ya, q + 0.55, yb, 3)
                        else:
                            xa, xb = sorted((zebra_start, zebra_start + sgn * 3.0))
                            marking(xa, q, xb, q + 0.55, 3)
                    stop = end + sgn * 4.2
                    if s["axis"] == "ns":
                        lo, hi = (c - hw + 0.2, c - 0.3) if sgn < 0 else (c + 0.3, c + hw - 0.2)
                        ya, yb = sorted((stop, stop + sgn * 0.45))
                        marking(lo, ya, hi, yb, 1)
                    else:
                        lo, hi = (c + 0.3, c + hw - 0.2) if sgn > 0 else (c - hw + 0.2, c - 0.3)
                        xa, xb = sorted((stop, stop + sgn * 0.45))
                        marking(xa, lo, xb, hi, 1)


def scatter_ground():
    """Cracks, oil, puddles, leaves, litter, manholes and drains — concentrated on the playable avenue."""
    rng = random.Random(1234)
    # Kessler (playable stretch): dense
    for _ in range(170):
        x, y = rng.uniform(-6.6, 6.6), rng.uniform(-44, 103)
        k = rng.choices(["crack", "oil", "puddle", "paper", "tyre", "leaves"], [0.3, 0.2, 0.17, 0.12, 0.08, 0.13])[0]
        s = {"crack": rng.uniform(1.6, 4.0), "oil": rng.uniform(0.9, 2.2), "puddle": rng.uniform(1.2, 3.4),
             "paper": rng.uniform(0.5, 1.0), "tyre": rng.uniform(2.5, 5.0), "leaves": rng.uniform(1.0, 2.2)}[k]
        rot = rng.uniform(-0.25, 0.25) + (math.pi / 2 if k == "tyre" else 0.0) if k == "tyre" else None
        ground_decal(x, y, s, s if k != "tyre" else s * 0.4, k, rng, rot)
    # gutters: puddles and leaves along both curbs
    for side in (-1, 1):
        y = -43.0
        while y < 103:
            if not (31 < y < 49):
                if rng.random() < 0.45:
                    ground_decal(side * 6.4, y, rng.uniform(1.2, 2.6), rng.uniform(0.9, 1.6), "puddle", rng, rot=0)
                if rng.random() < 0.6:
                    ground_decal(side * 6.7, y + 1.5, rng.uniform(0.8, 1.6), rng.uniform(0.8, 1.6), "leaves", rng)
            y += rng.uniform(4, 8)
        # drains every ~24 m against the curb
        y = -40.0
        while y < 100:
            if not (31 < y < 49):
                ground_decal(side * 6.68, y, 0.6, 0.6, "drain", rng, rot=0, wet=False)
            y += 24.0
    for y in (-30, 2, 58, 88):
        ground_decal(rng.choice([-3.5, 3.5]) + rng.uniform(-1, 1), y, 0.9, 0.9, "manhole", rng, wet=False)
    # sidewalks
    for _ in range(110):
        side = rng.choice([-1, 1])
        x, y = side * rng.uniform(7.4, 11.6), rng.uniform(-43, 103)
        k = rng.choices(["crack", "leaves", "paper", "oil", "puddle"], [0.3, 0.32, 0.2, 0.08, 0.1])[0]
        s = rng.uniform(0.6, 1.8)
        ground_decal(x, y, s, s, k, rng)
    # terrace: drag marks from the guard's post to the steps, papers, leaves
    for k in range(7):
        ground_decal(4.6 - k * 0.15, 115.2 - k * 0.55, 0.9, 1.1, "blood", rng, rot=rng.uniform(-0.3, 0.3))
    for _ in range(40):
        x, y = rng.uniform(-38, 38), rng.uniform(113, 133.5)
        ground_decal(x, y, rng.uniform(0.6, 1.6), rng.uniform(0.6, 1.6),
                     rng.choice(["leaves", "leaves", "paper", "crack"]), rng)
    # rest of the district: a light sprinkle so the cross streets are not clean
    for _ in range(260):
        x, y = rng.uniform(BX0 + 5, BX1 - 5), rng.uniform(BY0 + 5, BY1 - 5)
        if abs(x) < 13 and -45 < y < 112:
            continue
        if in_podium(x, y):
            continue
        if road_hit(x, y) or walk_hit(x, y):
            k = rng.choice(["crack", "oil", "leaves", "paper", "puddle"])
            s = rng.uniform(1.0, 3.0)
            ground_decal(x, y, s, s, k, rng)


# ================================================================ podium, steps, kiosk
def build_podium():
    x0, y0, x1, y1 = PODIUM
    mb = B.get("podium")

    def shade(x, y, z):
        w = 0.82 + 0.18 * hash01(round(x / 3), round(y / 3), 11)
        if z < TZ - 0.1:
            w *= 0.78 + 0.22 * min(z / TZ, 1.0)
        return (w, w, w)
    mb.shade = shade
    kx, ky = KIOSK["pos"][:2]
    kw, kd = KIOSK["size"][0] / 2, KIOSK["size"][1] / 2
    kr = [kx - kw, ky - kd, kx + kw, ky + kd]
    # top surface around the kiosk footprint (the kiosk has its own stairwell)
    for r in ((x0, y0, x1, kr[1]), (x0, kr[3], x1, y1), (x0, kr[1], kr[0], kr[3]), (kr[2], kr[1], x1, kr[3])):
        step = 4.0
        nx, ny = max(1, round((r[2] - r[0]) / step)), max(1, round((r[3] - r[1]) / step))
        for a in range(nx):
            for b in range(ny):
                xa = r[0] + (r[2] - r[0]) * a / nx
                xb = r[0] + (r[2] - r[0]) * (a + 1) / nx
                ya = r[1] + (r[3] - r[1]) * b / ny
                yb = r[1] + (r[3] - r[1]) * (b + 1) / ny
                mb.box(xa, ya, TZ - 0.3, xb, yb, TZ, M.pavers, faces=("+z",))
    # retaining walls (stone) on the exposed faces
    mb.box(x0, y0, -0.2, x1, y1, TZ, M.stone, faces=("-x", "+x"))
    for (a, b_) in ((x0, STEPS[0]), (STEPS[2], x1)):
        mb.box(a, y0, -0.2, b_, y0 + 0.01, TZ, M.stone, faces=("-y",))
    col_box(x0, y0, -1.0, x1, y1, TZ, "podium")
    # coping + balustrade on the open edges (west / east sides, south-west stub)
    def balustrade(a0, b0, a1, b1):
        mb.box(a0, b0, TZ, a1, b1, TZ + 0.95, M.stone, "all")
        mb.box(a0 - 0.05, b0 - 0.05, TZ + 0.95, a1 + 0.05, b1 + 0.05, TZ + 1.05, M.trim, "all")
        col_box(a0, b0, TZ - 0.1, a1, b1, TZ + 1.4, "balustrade")
    balustrade(x0, y0, x0 + 0.35, 134.0)
    balustrade(x1 - 0.35, y0, x1, 134.0)
    # steps (25 x 0.18 rise, 0.32 run) between the building fronts
    sx0, sy0, sx1, sy1 = STEPS
    nst = 25
    run = (sy1 - sy0) / nst
    rise = TZ / nst
    for k in range(nst):
        ya, yb = sy0 + k * run, sy0 + (k + 1) * run
        top = (k + 1) * rise
        mb.box(sx0, ya, top - rise - 0.02, sx1, yb, top, M.stone, faces=("+z", "-y"))
        mb.box(sx0, ya, top - 0.004, sx1, ya + 0.04, top + 0.002, M.trim, faces=("+z", "-y"))
    # handrails down the middle and at the thirds
    for hx in (-6.0, 0.0, 6.0):
        for k in range(0, nst + 1, 5):
            y = sy0 + k * run
            z = k * rise
            mb.box(hx - 0.03, y - 0.03, z, hx + 0.03, y + 0.03, z + 0.95, M.pole, ("-x", "+x", "-y", "+y"))
        mb.tube((hx, sy0 - 0.3, 0.95 + WALK_H), (hx, sy1 + 0.3, TZ + 0.95), 0.025, 0.025, M.pole, seg=6, caps=False)
        col_obb(hx, (sy0 + sy1) / 2, TZ / 2 + 0.5, 0.05, (sy1 - sy0) / 2, 0.6,
                p=math.degrees(math.atan2(TZ, sy1 - sy0)), tag="handrail")
    # stair collision: one ramp through the step nosings (as in Chapter 1)
    length = math.hypot(sy1 - sy0, TZ)
    ang = math.atan2(TZ, sy1 - sy0)
    thick = 0.3
    cy, cz = (sy0 + sy1) / 2, TZ / 2
    ny, nz = -math.sin(ang), math.cos(ang)
    col_obb((sx0 + sx1) / 2, cy - ny * thick / 2, cz - nz * thick / 2, (sx1 - sx0) / 2, length / 2 + 0.05, thick / 2,
            p=math.degrees(ang), tag="stair_ramp")
    mb.shade = None
    # security fence across the campus forecourt (sealed institute) with signs
    fence_line(-40.0, 134.2, 40.0, 134.2, TZ, 3.0, gate=(-3.0, 3.0), tag="campus_fence")
    w = A.get("cutout", 0.0, 134.0)
    for (fx, name) in ((-12.0, "quarantine"), (8.0, "g_who_signed"), (24.0, "quarantine")):
        sign_board(w, fx, 134.1, TZ + 1.0, 1.6, name, facing="S")
    # campus forecourt dressing: floodlight towers and a barrier line in front of the welded doors
    for fx in (-30.0, 30.0):
        prop("flood_lights", fx, 135.5, TZ, h=180, solid=True)


def sign_board(mb, x, y, z, w, name, facing="S"):
    """A notice on a fence / wall, readable from the `facing` side."""
    uvr = notice_uv(name)
    h = w * 0.5 if name.startswith("g_") else w
    o = 0.06
    if facing == "S":
        pts = [(x - w / 2, y - o, z), (x + w / 2, y - o, z), (x + w / 2, y - o, z + h), (x - w / 2, y - o, z + h)]
    elif facing == "N":
        pts = [(x + w / 2, y + o, z), (x - w / 2, y + o, z), (x - w / 2, y + o, z + h), (x + w / 2, y + o, z + h)]
    elif facing == "W":
        pts = [(x - o, y + w / 2, z), (x - o, y - w / 2, z), (x - o, y - w / 2, z + h), (x - o, y + w / 2, z + h)]
    else:
        pts = [(x + o, y - w / 2, z), (x + o, y + w / 2, z), (x + o, y + w / 2, z + h), (x + o, y - w / 2, z + h)]
    mb.face(pts, [(uvr[0], uvr[1]), (uvr[2], uvr[1]), (uvr[2], uvr[3]), (uvr[0], uvr[3])], M.notices)


def fence_line(xa, ya, xb, yb, z0, h, gate=None, tag="fence", posts=2.5):
    """Chain-link fence: steel posts, rails, double-sided mesh (cutout) and a collider."""
    L = math.hypot(xb - xa, yb - ya)
    dx, dy = (xb - xa) / L, (yb - ya) / L
    mb = B.get("furn", (xa + xb) / 2, (ya + yb) / 2)
    n = max(1, round(L / posts))
    for k in range(n + 1):
        px, py = xa + dx * L * k / n, ya + dy * L * k / n
        mb.tube((px, py, z0), (px, py, z0 + h + 0.35), 0.04, 0.04, M.pole, seg=6)
    mb.tube((xa, ya, z0 + h), (xb, yb, z0 + h), 0.025, 0.025, M.pole, seg=6, caps=False)
    mb.tube((xa, ya, z0 + 0.15), (xb, yb, z0 + 0.15), 0.02, 0.02, M.pole, seg=6, caps=False)
    for k in range(3):                                                  # barbed wire strands
        mb.tube((xa, ya, z0 + h + 0.12 + k * 0.1), (xb, yb, z0 + h + 0.12 + k * 0.1), 0.006, 0.006, M.pole, seg=4,
                caps=False)
    w = A.get("cutout", (xa + xb) / 2, (ya + yb) / 2)
    u = L / 1.0
    v = h / 1.0
    p = [(xa, ya, z0 + 0.05), (xb, yb, z0 + 0.05), (xb, yb, z0 + h), (xa, ya, z0 + h)]
    w.face(p, [(0, 0), (u, 0), (u, v), (0, v)], M.chain)
    w.face(list(reversed(p)), [(0, v), (u, v), (u, 0), (0, 0)], M.chain)
    cx, cy = (xa + xb) / 2, (ya + yb) / 2
    col_obb(cx, cy, z0 + h / 2 + 0.2, L / 2, 0.06, h / 2 + 0.2, h=math.degrees(math.atan2(dy, dx)), tag=tag)


def build_kiosk():
    kx, ky, kz = KIOSK["pos"]
    sw, sd_, sh = KIOSK["size"]
    x0, x1 = kx - sw / 2, kx + sw / 2
    y0, y1 = ky - sd_ / 2, ky + sd_ / 2
    t = 0.2
    top = kz + sh
    ext = B.get("kiosk")

    def shade(x, y, z):
        g = 1.0 - 0.3 * math.exp(-max(z - kz, 0) / 1.0)
        g *= 0.9 + 0.1 * hash01(round(x), round(y), round(z))
        return (g, g, g * 0.98)
    ext.shade = shade
    wall = M.precast
    door_c, door_w, door_h = kx, 1.1, 2.2
    # exterior walls (south wall has the door opening)
    ext.box(x0, y0, kz - 0.1, door_c - door_w / 2, y0 + t, top, wall, ("-y", "+x"))
    ext.box(door_c + door_w / 2, y0, kz - 0.1, x1, y0 + t, top, wall, ("-y", "-x"))
    ext.box(door_c - door_w / 2, y0, kz + door_h, door_c + door_w / 2, y0 + t, top, wall, ("-y", "-z"))
    ext.box(x0, y1 - t, kz - 0.1, x1, y1, top, wall, ("+y",))
    ext.box(x0, y0, kz - 0.1, x0 + t, y1, top, wall, ("-x",))
    ext.box(x1 - t, y0, kz - 0.1, x1, y1, top, wall, ("+x",))
    # roof slab with overhang + flashing
    ext.box(x0 - 0.3, y0 - 0.45, top, x1 + 0.3, y1 + 0.3, top + 0.25, M.trim, "all")
    ext.box(x0 - 0.32, y0 - 0.47, top + 0.25, x1 + 0.32, y1 + 0.32, top + 0.3, M.metal, ("+z", "-y", "+y", "-x", "+x"))
    ext.box(kx + 1.0, ky + 0.5, top + 0.3, kx + 1.8, ky + 1.3, top + 0.95, M.metal, "all")       # vent
    # door frame
    for (a, b_) in ((door_c - door_w / 2 - 0.07, door_c - door_w / 2), (door_c + door_w / 2, door_c + door_w / 2 + 0.07)):
        ext.box(a, y0 - 0.03, kz, b_, y0 + t + 0.01, kz + door_h + 0.07, M.frame_d, "all")
    ext.box(door_c - door_w / 2 - 0.07, y0 - 0.03, kz + door_h, door_c + door_w / 2 + 0.07, y0 + t + 0.01,
            kz + door_h + 0.07, M.frame_d, "all")
    # exit light box over the door
    ext.box(door_c - 0.25, y0 - 0.12, kz + door_h + 0.15, door_c + 0.25, y0, kz + door_h + 0.35,
            flat("exit_green", (0.05, 0.4, 0.15), 0.3, emit=(0.1, 0.9, 0.3), emit_strength=2.0), "all")
    ext.shade = None
    w = A.get("cutout", kx, y0)
    uv = (0, 0, 1, 1)
    sgn_w = 2.4
    w.face([(door_c - sgn_w / 2, y0 - 0.02, kz + door_h + 0.45), (door_c + sgn_w / 2, y0 - 0.02, kz + door_h + 0.45),
            (door_c + sgn_w / 2, y0 - 0.02, kz + door_h + 1.05), (door_c - sgn_w / 2, y0 - 0.02, kz + door_h + 1.05)],
           [(0, 0), (1, 0), (1, 1), (0, 1)], M.kiosk_sign)
    col_box(x0, y0, kz - 0.1, x1, y1, top + 0.3, "kiosk")
    # interior: top landing, flight A (up, east half), lower landing, flight B (down into the dark, west half)
    it = B.get("kiosk_interior")

    def ishade(x, y, z):
        g = 0.55 + 0.45 * min(max((z - (kz - 3.0)) / 3.5, 0.0), 1.0)
        return (g, g, g)
    it.shade = ishade
    conc = M.trim
    ix0, ix1 = x0 + t, x1 - t
    iy0, iy1 = y0 + t, y1 - t
    land1 = iy0 + 1.2
    nA, rA, runA = 10, 0.18, 0.28
    land2 = land1 + nA * runA
    zl2 = kz - nA * rA
    mid = kx + 0.1
    it.box(ix0, iy0, kz - 0.25, ix1, land1, kz, conc, ("+z", "+y"))
    for k in range(nA):                                     # flight A (east): up toward the door
        ya, yb = land1 + k * runA, land1 + (k + 1) * runA
        ztop = kz - k * rA
        it.box(mid + 0.1, ya, ztop - rA - 0.05, ix1, yb, ztop, conc, ("+z", "+y"))
        it.box(mid + 0.1, ya, ztop - 0.004, ix1, ya + 0.04, ztop + 0.002, flat("nosing_yellow", (0.55, 0.42, 0.05), 0.6),
               ("+z",))
    it.box(ix0, land2, zl2 - 0.25, ix1, iy1, zl2, conc, ("+z",))
    for k in range(9):                                      # flight B (west): down toward Site B
        ya, yb = land2 - (k + 1) * runA, land2 - k * runA
        ztop = zl2 - (k + 1) * rA
        it.box(ix0, ya, ztop - 0.25, mid - 0.1, yb, ztop, conc, ("+z", "-y"))
    it.box(mid - 0.1, land1, zl2 - 2.0, mid + 0.1, land2, kz - 0.25, flat("stair_paint", (0.34, 0.36, 0.33), 0.85),
           ("-x", "+x"))                                                                    # spine wall
    # inner wall faces (walls of the exterior shell seen from inside, down into the stairwell)
    iwall = flat("stair_paint", (0.34, 0.36, 0.33), 0.85)          # painted blockwork inside the stairwell
    it.box(ix0 - 0.01, iy0, kz - 3.2, ix0, iy1, top, iwall, ("+x",))
    it.box(ix1, iy0, kz - 3.2, ix1 + 0.01, iy1, top, iwall, ("-x",))
    it.box(ix0, iy1, kz - 3.2, ix1, iy1 + 0.01, top, iwall, ("-y",))
    it.box(ix0, iy0 - 0.01, kz, door_c - door_w / 2, iy0, top, iwall, ("+y",))
    it.box(door_c + door_w / 2, iy0 - 0.01, kz, ix1, iy0, top, iwall, ("+y",))
    it.box(door_c - door_w / 2, iy0 - 0.01, kz + door_h, door_c + door_w / 2, iy0, top, iwall, ("+y",))
    # dado band and painted stencil arrow toward the exit (reads in the half-dark)
    it.box(ix0, iy0 - 0.012, kz + 0.9, door_c - door_w / 2, iy0 - 0.011, kz + 1.0, flat("dado_green", (0.08, 0.2, 0.12), 0.7), ("+y",))
    it.box(door_c + door_w / 2, iy0 - 0.012, kz + 0.9, ix1, iy0 - 0.011, kz + 1.0, flat("dado_green", (0.08, 0.2, 0.12), 0.7), ("+y",))
    it.box(ix0, iy0, top - 0.01, ix1, iy1, top, conc, ("-z",))
    it.box(door_c - 0.22, iy0, kz + door_h + 0.12, door_c + 0.22, iy0 + 0.09, kz + door_h + 0.3,     # inner exit sign
           flat("exit_green", (0.05, 0.4, 0.15), 0.3, emit=(0.1, 0.9, 0.3), emit_strength=2.0), "all")
    it.box(ix0, iy0, kz - 3.6, ix1, iy1, kz - 3.5, M.dark, ("+z",))
    # handrail on flight A, caged light fitting, pipe
    it.tube((ix1 - 0.06, land1, kz + 0.95), (ix1 - 0.06, land2, zl2 + 0.95), 0.025, 0.025, M.pole, seg=6, caps=False)
    it.box(kx - 0.2, iy1 - 0.12, top - 0.5, kx + 0.2, iy1, top - 0.3, flat("fitting", (0.6, 0.58, 0.5), 0.4,
                                                                         emit=(1.0, 0.85, 0.6), emit_strength=1.5), "all")
    it.tube((ix0 + 0.1, iy1 - 0.1, kz - 3.0), (ix0 + 0.1, iy1 - 0.1, top), 0.05, 0.05, M.metal, seg=8)
    it.shade = None
    # door leaf: separate node, origin on the hinge (west jamb, outer face); opens outward (south)
    dmb = MB("kiosk_door")
    hx, hy = door_c - door_w / 2 + 0.01, y0 + 0.02
    steel = flat("door_steel", (0.15, 0.165, 0.155), 0.55, metal=0.5)            # painted steel fire door
    dmb.box(hx, hy, kz + 0.01, hx + door_w - 0.02, hy + 0.06, kz + door_h - 0.02, steel, "all")
    iy = hy + 0.06                                                    # inner (stairwell) face of the leaf
    bar = flat("panic_bar", (0.62, 0.6, 0.55), 0.35, metal=0.9)
    dmb.box(hx + 0.2, iy + 0.035, kz + 1.0, hx + door_w - 0.2, iy + 0.085, kz + 1.06, bar, "all")      # panic bar
    for a0, a1 in ((hx + 0.08, hx + 0.22), (hx + door_w - 0.24, hx + door_w - 0.08)):              # bar housings
        dmb.box(a0, iy, kz + 0.96, a1, iy + 0.09, kz + 1.1, M.pole, "all")
    dmb.box(hx + 0.03, iy, kz + 0.03, hx + door_w - 0.05, iy + 0.006, kz + 0.3, M.metal, ("+y",))  # kick plate
    dmb.box(hx + 0.06, iy, kz + door_h - 0.24, hx + 0.42, iy + 0.08, kz + door_h - 0.12, M.pole, "all")  # closer
    dmb.box(hx + 0.4, iy + 0.03, kz + door_h - 0.2, hx + 0.75, iy + 0.06, kz + door_h - 0.16, M.pole, "all")
    dmb.box(hx + door_w - 0.16, hy - 0.012, kz + 0.98, hx + door_w - 0.08, hy, kz + 1.1, M.pole, ("-y",))  # blank plate
    dmb.to_object(COLL, origin=(hx, hy, kz))
    return dict(pos=[kx, ky, kz], door=dict(hinge=[round(hx, 3), round(hy, 3), kz], width=door_w, height=door_h),
                interior=dict(land1=round(land1, 3), land2=round(land2, 3), z_lower=round(zl2, 3), mid_x=mid,
                              flight_a_x=round((mid + 0.1 + ix1) / 2, 3)))


# ================================================================ street furniture
def lamp_post(x, y, facing, rng, bent=False):
    """facing: +1 arm toward +x, -1 toward -x."""
    mb = B.get("furn", x, y)
    z0 = ground_z(x, y)
    top = z0 + 7.6
    lean = (rng.uniform(0.25, 0.6) * facing * -1) if bent else 0.0
    tx = x + lean
    mb.tube((x, y, z0), (x, y, z0 + 0.6), 0.16, 0.14, M.pole, seg=8)
    mb.tube((x, y, z0 + 0.6), (tx, y, top), 0.1, 0.065, M.pole, seg=8)
    ax = tx + facing * 1.8
    mb.tube((tx, y, top - 0.1), (ax, y, top + 0.15), 0.045, 0.04, M.pole, seg=6)
    mb.box(min(ax, ax + facing * 0.7), y - 0.16, top + 0.02, max(ax, ax + facing * 0.7), y + 0.16, top + 0.2, M.pole, "all")
    mb.box(min(ax, ax + facing * 0.65) + 0.03, y - 0.13, top - 0.0, max(ax, ax + facing * 0.65) - 0.03, y + 0.13,
           top + 0.02, M.lens, ("-z",))
    col_obb(x, y, z0 + 1.5, 0.14, 0.14, 1.5, tag="pole")


def traffic_light(x, y, facing_h, rng):
    mb = B.get("furn", x, y)
    z0 = ground_z(x, y)
    mb.tube((x, y, z0), (x, y, z0 + 3.4), 0.08, 0.07, M.pole, seg=8)
    a = math.radians(facing_h)
    fx, fy = -math.sin(a), math.cos(a)
    hx, hy = x, y
    mb.box(hx - 0.17, hy - 0.17, z0 + 2.4, hx + 0.17, hy + 0.17, z0 + 3.35, M.frame_d, "all")
    for k, colr in enumerate(((0.25, 0.03, 0.02), (0.25, 0.17, 0.02), (0.03, 0.2, 0.08))):
        zz = z0 + 3.17 - k * 0.3
        mb.box(hx + fx * 0.17 - 0.08, hy + fy * 0.17 - 0.08, zz - 0.08, hx + fx * 0.17 + 0.08, hy + fy * 0.17 + 0.08,
               zz + 0.08, flat(f"signal_{k}", colr, 0.25), "all")
    col_obb(x, y, z0 + 1.5, 0.12, 0.12, 1.5, tag="pole")


def dead_tree(x, y, rng):
    mb = B.get("furn", x, y)
    z0 = ground_z(x, y)
    mb.box(x - 0.7, y - 0.7, z0 - 0.05, x + 0.7, y + 0.7, z0 + 0.06, M.curb, ("+z", "-x", "+x", "-y", "+y"))
    ground_decal(x, y, 1.3, 1.3, "leaves", rng, z=z0 + 0.075)
    h = rng.uniform(3.8, 5.2)
    lean = (rng.uniform(-0.25, 0.25), rng.uniform(-0.25, 0.25))
    top = (x + lean[0], y + lean[1], z0 + h)
    mb.tube((x, y, z0), top, 0.16, 0.06, M.bark, seg=6)

    def branch(p, d, length, r, depth):
        e = (p[0] + d[0] * length, p[1] + d[1] * length, p[2] + d[2] * length)
        mb.tube(p, e, r, r * 0.5, M.bark, seg=5, caps=False)
        if depth > 0:
            for _ in range(2):
                nd = Vector((d[0] + rng.uniform(-0.6, 0.6), d[1] + rng.uniform(-0.6, 0.6), d[2] + rng.uniform(0.0, 0.5))).normalized()
                branch(e, nd, length * 0.6, r * 0.55, depth - 1)
    for k in range(5):
        t = 0.45 + 0.1 * k
        p = (x + lean[0] * t, y + lean[1] * t, z0 + h * t)
        a = rng.uniform(0, 2 * math.pi)
        d = Vector((math.cos(a), math.sin(a), rng.uniform(0.5, 1.2))).normalized()
        branch(p, d, rng.uniform(1.0, 1.8), 0.05, 1)
    col_obb(x, y, z0 + 1.2, 0.18, 0.18, 1.2, tag="tree")


def bus_shelter(x, y, rng):
    """Shelter on the east sidewalk, open to the road (west)."""
    mb = B.get("furn", x, y)
    z0 = WALK_H
    L, D, Hh = 4.2, 1.5, 2.5
    xb = x + D / 2
    for (py, px) in ((y - L / 2, xb), (y + L / 2, xb), (y - L / 2, x - D / 2), (y + L / 2, x - D / 2)):
        mb.box(px - 0.04, py - 0.04, z0, px + 0.04, py + 0.04, z0 + Hh, M.pole, ("-x", "+x", "-y", "+y"))
    mb.box(x - D / 2 - 0.2, y - L / 2 - 0.15, z0 + Hh, xb + 0.15, y + L / 2 + 0.15, z0 + Hh + 0.12, M.pole, "all")
    # back glass (cracked, dark) and an ad panel on the south end
    mb.box(xb - 0.02, y - L / 2, z0 + 0.15, xb + 0.0, y + L / 2, z0 + Hh - 0.1, M.glass, ("-x", "+x"),
           uvr=glass_uv("broken", rng))
    mb.box(x - D / 2, y - L / 2 - 0.06, z0 + 0.1, xb, y - L / 2, z0 + Hh - 0.1, M.frame_d, "all")
    w = A.get("cutout", x, y)
    uvr = notice_uv("missing_ruth")
    yy = y - L / 2 - 0.07
    w.face([(xb - 0.2, yy, z0 + 0.6), (x - D / 2 + 0.2, yy, z0 + 0.6), (x - D / 2 + 0.2, yy, z0 + 1.9),
            (xb - 0.2, yy, z0 + 1.9)], [(uvr[0], uvr[1]), (uvr[2], uvr[1]), (uvr[2], uvr[3]), (uvr[0], uvr[3])], M.notices)
    mb.box(x - 0.1, y - 1.6, z0 + 0.45, xb - 0.1, y + 1.6, z0 + 0.5, M.metal, "all")                    # bench
    col_box(xb - 0.1, y - L / 2, 0, xb + 0.05, y + L / 2, z0 + Hh, "shelter")
    col_box(x - D / 2, y - L / 2 - 0.08, 0, xb, y - L / 2, z0 + Hh, "shelter")


def bollards(y, x0, x1, step):
    x = x0
    while x <= x1 + 1e-6:
        mb = B.get("furn", x, y)
        mb.tube((x, y, 0.0), (x, y, 0.95), 0.11, 0.11, M.stone, seg=8)
        col_obb(x, y, 0.5, 0.12, 0.12, 0.5, tag="bollard")
        x += step


def build_furniture():
    rng = random.Random(55)
    skip = [(31, 49), (70, 78), (4, 12)]
    for side in (-1, 1):
        y = 98.0
        k = 0
        while y > -42:
            if not any(a < y < b for a, b in skip):
                lamp_post(side * 7.55, y, -side, rng, bent=(side == 1 and abs(y - 64) < 4))
            y -= 24.0
            k += 1
        y = 92.0
        while y > -40:
            if not any(a - 2 < y < b + 2 for a, b in skip) and abs(y - 86) > 4:
                dead_tree(side * 10.2, y, rng)
            y -= 17.0
    for (x, y, h) in ((-7.6, 49.5, 180), (7.6, 30.5, 0), (-7.6, 30.5, 0), (7.6, 49.5, 180),
                      (-7.6, -40.5, 0), (7.6, -40.5, 0)):
        traffic_light(x, y, h, rng)
    bus_shelter(9.6, 86.0, rng)
    bollards(103.2, -6.0, 6.0, 1.5)


# ================================================================ checkpoint and blockers
def sandbags(x0, y0, x1, y1, h, rng):
    """A sandbag wall as stacked courses of slightly irregular bags (box courses + fabric decal look)."""
    mb = B.get("furn", (x0 + x1) / 2, (y0 + y1) / 2)
    along_x = (x1 - x0) >= (y1 - y0)
    L = (x1 - x0) if along_x else (y1 - y0)
    courses = int(h / 0.16)
    for c in range(courses):
        off = 0.3 if c % 2 else 0.0
        n = int(L / 0.6)
        for k in range(n):
            a = k * 0.6 + off
            if a + 0.58 > L:
                break
            j = rng.uniform(-0.02, 0.02)
            if along_x:
                mb.box(x0 + a, y0 + j, c * 0.16, x0 + a + 0.58, y1 + j, c * 0.16 + 0.155, M.tarp_flat, "all")
            else:
                mb.box(x0 + j, y0 + a, c * 0.16, x1 + j, y0 + a + 0.58, c * 0.16 + 0.155, M.tarp_flat, "all")
    col_box(x0, y0, 0, x1, y1, h, "sandbags")


def tent(x, y, w, d, h, rng, cross=False, heading_x=True):
    mb = B.get("furn", x, y)
    z0 = ground_z(x, y)
    x0, x1, y0, y1 = x - w / 2, x + w / 2, y - d / 2, y + d / 2
    for (px, py) in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
        mb.tube((px, py, z0), (px, py, z0 + h * 0.75), 0.03, 0.03, M.pole, seg=5)
    wa = A.get("cutout", x, y)
    uvr = decal_uv("tarp", rng)
    zr, zt = z0 + h * 0.75, z0 + h
    # pitched roof (two slopes along x) + three walls, front open (south)
    for pts in (((x0, y0, zr), (x1, y0, zr), (x1, y, zt), (x0, y, zt)),
                ((x1, y1, zr), (x0, y1, zr), (x0, y, zt), (x1, y, zt)),
                ((x0, y1, z0), (x0, y0, z0), (x0, y0, zr), (x0, y1, zr)),
                ((x1, y0, z0), (x1, y1, z0), (x1, y1, zr), (x1, y0, zr)),
                ((x1, y1, z0), (x0, y1, z0), (x0, y1, zr), (x1, y1, zr))):
        wa.face(list(pts), [(uvr[0], uvr[1]), (uvr[2], uvr[1]), (uvr[2], uvr[3]), (uvr[0], uvr[3])], M.decal)
        wa.face(list(reversed(pts)), [(uvr[0], uvr[3]), (uvr[2], uvr[3]), (uvr[2], uvr[1]), (uvr[0], uvr[1])], M.decal)
    if cross:
        u = notice_uv("red_cross")
        p = ((x0 + 0.6, y0 + 0.4, zr + 0.05), (x1 - 0.6, y0 + 0.4, zr + 0.05), (x1 - 0.6, y - 0.3, zt - 0.05),
             (x0 + 0.6, y - 0.3, zt - 0.05))
        s = (x1 - x0 - 1.2)
        cx = x
        p = ((cx - 0.7, y0 + 0.5, zr + 0.06), (cx + 0.7, y0 + 0.5, zr + 0.06), (cx + 0.7, y0 + 1.3, zr + 0.06 + (zt - zr) * 0.8 / (d / 2)),
             (cx - 0.7, y0 + 1.3, zr + 0.06 + (zt - zr) * 0.8 / (d / 2)))
        wa.face(list(p), [(u[0], u[1]), (u[2], u[1]), (u[2], u[3]), (u[0], u[3])], M.notices)
    col_box(x0, y1 - 0.1, 0, x1, y1, zr, "tent")
    col_box(x0, y0, 0, x0 + 0.1, y1, zr, "tent")
    col_box(x1 - 0.1, y0, 0, x1, y1, zr, "tent")


def stretcher(x, y, h, rng, bag=True):
    mb = B.get("furn", x, y)
    z0 = ground_z(x, y)
    a = math.radians(h)
    ca, sa = math.cos(a), math.sin(a)

    def P(dx, dy, dz):
        return (x + dx * ca - dy * sa, y + dx * sa + dy * ca, z0 + dz)
    for (dx, dy) in ((-0.28, -0.95), (0.28, -0.95), (-0.28, 0.95), (0.28, 0.95)):
        mb.tube(P(dx, dy, 0), P(dx, dy, 0.6), 0.015, 0.015, M.pole, seg=4)
    mb.tube(P(-0.3, -1.05, 0.6), P(-0.3, 1.05, 0.6), 0.018, 0.018, M.pole, seg=5)
    mb.tube(P(0.3, -1.05, 0.6), P(0.3, 1.05, 0.6), 0.018, 0.018, M.pole, seg=5)
    if bag:
        mb.tube(P(0, -0.9, 0.72), P(0, 0.9, 0.72), 0.2, 0.17, flat("bodybag", (0.02, 0.025, 0.03), 0.35), seg=8)
    col_obb(x, y, z0 + 0.35, 0.32, 1.0, 0.35, h=h, tag="stretcher")


def build_checkpoint():
    rng = random.Random(9)
    cp = PLAN["checkpoint"]["rect"]
    fy = cp[3] - 0.6                                         # fence line just inside the playable edge (-44.6)
    # fence with the vehicle gate (chained) in the middle
    fence_line(-12.0, fy, -4.2, fy, 0.0, 3.0, tag="gate3")
    fence_line(4.2, fy, 12.0, fy, 0.0, 3.0, tag="gate3")
    fence_line(-4.2, fy - 0.08, 0.0, fy - 0.08, 0.0, 2.8, tag="gate3", posts=4.2)
    fence_line(0.0, fy - 0.08, 4.2, fy - 0.08, 0.0, 2.8, tag="gate3", posts=4.2)
    mb = B.get("furn", 0.0, fy)
    for k in range(9):                                       # chain wrapped around the two gate leaves
        mb.tube((-0.12 + k * 0.03, fy - 0.2, 1.1 + k * 0.05), (0.12 + k * 0.03, fy + 0.05, 1.12 + k * 0.05),
                0.012, 0.012, M.pole, seg=4)
    mb.box(-0.08, fy - 0.25, 0.95, 0.08, fy - 0.15, 1.12, M.yellow, "all")                       # padlock
    # concrete barrier line (staggered) on the far side of the fence
    for k, x in enumerate((-10.0, -6.2, -2.4, 1.4, 5.2, 9.0)):
        prop("concrete_road_barrier", x, fy - 2.4 - (k % 2) * 1.2, h=0 + rng.uniform(-6, 6))
    # signs on the fence (facing north, toward the player)
    w = A.get("cutout", 0.0, fy)
    for (sx, name, z, sw) in ((-8.3, "quarantine", 1.0, 1.7), (-1.9, "checkpoint", 1.1, 1.3),
                              (6.5, "decon", 1.0, 1.3), (10.4, "curfew", 1.1, 0.9)):
        uvr = notice_uv(name)
        yy = fy + 0.05
        w.face([(sx + sw / 2, yy, z), (sx - sw / 2, yy, z), (sx - sw / 2, yy, z + sw), (sx + sw / 2, yy, z + sw)],
               [(uvr[0], uvr[1]), (uvr[2], uvr[1]), (uvr[2], uvr[3]), (uvr[0], uvr[3])], M.notices)
    # sandbag bunker (west) and guard booth (east), behind the fence
    sandbags(-11.0, -52.5, -6.5, -51.9, 1.3, rng)
    sandbags(-11.0, -52.5, -10.4, -48.5, 1.3, rng)
    booth = B.get("arch", 8.5, -52.0)
    booth.box(7.0, -54.0, 0.0, 10.0, -50.8, 2.7, M.corrugated, ("-x", "+x", "-y"))
    booth.box(7.0, -50.9, 0.0, 10.0, -50.8, 1.0, M.corrugated, ("+y",))
    booth.box(7.0, -50.9, 2.2, 10.0, -50.8, 2.7, M.corrugated, ("+y",))
    booth.box(7.0, -50.86, 1.0, 10.0, -50.84, 2.2, M.glass, ("+y",), uvr=glass_uv("broken", rng))
    booth.box(6.8, -54.2, 2.7, 10.2, -50.6, 2.85, M.metal, "all")
    col_box(7.0, -54.0, 0.0, 10.0, -50.8, 2.85, "booth")
    # floodlights at the fence ends, aimed up the avenue (dead), PA loudspeaker pole
    prop("flood_lights", -11.2, fy - 1.0, h=0)
    prop("flood_lights", 11.2, fy - 1.0, h=0)
    pa = B.get("furn", 5.6, fy - 1.6)
    pa.tube((5.6, fy - 1.6, 0.0), (5.6, fy - 1.6, 6.2), 0.08, 0.06, M.pole, seg=8)
    for k, a in enumerate((20, -40)):
        r = math.radians(a)
        dx, dy = math.sin(r) * 0.5, math.cos(r) * 0.5
        pa.tube((5.6, fy - 1.6, 5.7 - k * 0.5), (5.6 + dx, fy - 1.6 + dy, 5.8 - k * 0.5), 0.07, 0.24, M.white, seg=8)
    col_obb(5.6, fy - 1.6, 1.5, 0.1, 0.1, 1.5, tag="pole")
    # truck, decon tent, crates
    prop("veh_military_truck", -3.0, -55.5, h=165, kind="vehicle")
    tent(5.0, -58.0, 5.0, 4.0, 3.0, rng)
    prop("old_military_crate", -8.0, -49.5, h=10)
    prop("old_military_crate", -8.4, -48.6, h=-20)
    prop("Megaphone_01", 2.1, -43.6, h=70, solid=False)
    prop("barrel_stove", 10.6, -48.0, h=0)
    for k in range(5):
        ground_decal(rng.uniform(-10, 10), rng.uniform(-60, -46), rng.uniform(1.0, 2.0), rng.uniform(1.0, 2.0),
                     rng.choice(["blood", "paper", "crack"]), rng)


def build_blockers():
    rng = random.Random(21)
    # Marlow west: burnt bus across the road + wreck pile
    prop("veh_bus", -17.0, 40.5, h=78, kind="vehicle", tint=[0.22, 0.2, 0.19])
    prop("veh_hatchback", -14.2, 35.2, h=20, kind="vehicle", tint=[0.25, 0.22, 0.2])
    prop("old_tyre", -13.2, 46.5, h=30)
    prop("old_tyre", -13.6, 45.9, h=80, z=0.25)
    prop("Barrel_01", -13.0, 44.2, h=0, tint=[0.4, 0.35, 0.3])
    for k in range(6):
        ground_decal(-15.5 + rng.uniform(-3, 3), 40 + rng.uniform(-6, 6), rng.uniform(2, 4), rng.uniform(2, 4),
                     "soot", rng)
    col_box(-21.0, 32.0, 0.0, -12.4, 48.0, 3.2, "blocker")
    # Marlow east: military barrier line + fence
    for k, y in enumerate((33.4, 36.6, 39.8, 43.0, 46.2)):
        prop("concrete_road_barrier", 13.6, y, h=90 + rng.uniform(-5, 5))
    fence_line(15.2, 32.2, 15.2, 47.8, 0.0, 3.0, tag="marlow_fence")
    sign_board(A.get("cutout", 15.0, 40.0), 15.12, 40.0, 1.2, 1.6, "quarantine", facing="W")
    col_box(12.4, 32.0, 0.0, 15.4, 48.0, 3.2, "blocker")
    # Tanner's Lane: locked chain-link gate between the Marrow Building and the market
    fence_line(12.3, 72.0, 12.3, 76.0, 0.0, 2.6, tag="tanners_gate", posts=2.0)
    mb = B.get("furn", 12.3, 74.0)
    mb.box(12.2, 73.9, 0.9, 12.4, 74.1, 1.1, M.yellow, "all")
    col_box(12.1, 72.0, 0.0, 12.6, 76.0, 3.0, "blocker")
    # Cooper's Row: a skip and a collapsed fire escape
    sk = B.get("furn", -13.5, 8.0)
    sk.box(-15.6, 6.3, 0.15, -12.4, 9.7, 1.5, M.yellow, ("-x", "+x", "-y", "+y"))
    sk.box(-15.5, 6.4, 0.15, -12.5, 9.6, 1.3, M.debris, ("+z",))
    for k in range(4):
        z = 0.5 + k * 0.8
        sk.box(-15.0 + k * 0.2, 6.2, z, -13.0 + k * 0.3, 9.8, z + 0.08, M.metal, "all")
    col_box(-15.8, 6.0, 0.0, -12.2, 10.0, 3.5, "blocker")
    # gaps along the building fronts (x = +-12) that are not closed by a building or blocker
    blk = [bb["rect"] for bb in PLAN["playable"]["C2-1"]["blockers"]]
    for side in (-1, 1):
        y = -44.0
        run = None
        while y <= 104.0:
            x = side * 12.6
            covered = any(inside(r, x, y) for r in BRECT.values()) or any(inside(r, x, y, 0.3) for r in blk)
            if not covered and run is None:
                run = y
            if (covered or y >= 104.0) and run is not None:
                if y - run > 0.6:
                    fence_line(side * 12.2, run, side * 12.2, y, WALK_H, 2.6, tag="gap_fence")
                    col_box(side * 12.2 - 0.3, run, 0.0, side * 12.2 + 0.3, y, 3.0, "blocker")
                    log("closed gap", side, round(run, 1), round(y, 1))
                run = None
            y += 0.5


# ================================================================ vehicles & props on the avenue
def build_vehicles_and_props():
    rng = random.Random(404)
    V = "vehicle"
    # evacuation jam in the southbound lanes, queued toward Gate 3
    jam = []
    y = -38.0
    models = ["veh_sedan", "veh_hatchback", "veh_van", "veh_sedan", "veh_hatchback", "veh_sedan", "veh_van",
              "veh_sedan", "veh_hatchback", "veh_sedan", "veh_sedan", "veh_hatchback"]
    lane_x = (-5.2, -1.8)
    k = 0
    while y < 26 and k < len(models):
        for lx in lane_x:
            if k >= len(models) or rng.random() < 0.22:
                continue
            m = models[k]
            L = {"veh_sedan": 4.75, "veh_hatchback": 4.05, "veh_van": 5.4}[m]
            tint = None
            if rng.random() < 0.15:
                tint = [0.3, 0.27, 0.25]
            prop(m, lx + rng.uniform(-0.4, 0.4), y + L / 2, h=180 + rng.uniform(-9, 9), kind=V, tint=tint)
            jam.append((lx, y + L / 2))
            k += 1
        y += rng.uniform(6.2, 8.5)
    # a car that tried to get out over the sidewalk
    prop("veh_sedan", -8.6, -6.0, h=160, kind=V, z=WALK_H)
    # police car angled across the northbound lanes, ambulance at the triage station
    prop("veh_police_car", 3.2, -21.0, h=125, kind=V)
    prop("veh_ambulance", 4.6, 26.5, h=12, kind=V)
    # north part: parked cars along the curbs, a crash into the bent lamp post
    for (x, y, h, m) in ((-5.8, 92.0, 182, "veh_hatchback"), (5.7, 80.0, 2, "veh_sedan"), (-5.9, 72.0, 177, "veh_van"),
                         (5.6, 58.0, 358, "veh_hatchback"), (-5.7, 55.0, 183, "veh_sedan")):
        prop(m, x, y, h=h, kind=V)
    prop("veh_sedan", 6.2, 64.2, h=28, kind=V, tint=[0.55, 0.5, 0.48])
    for _ in range(3):
        ground_decal(5.6 + rng.uniform(-1, 1), 62 + rng.uniform(-3, 2), 1.2, 0.5, "tyre", rng)
    # beyond the checkpoint fence and on Halden Street (seen through the fence)
    for (x, y, h, m) in ((-6.0, -66.0, 175, "veh_sedan"), (4.0, -72.0, 20, "veh_van"), (-20.0, -50.0, 95, "veh_hatchback"),
                         (24.0, -54.0, 268, "veh_sedan"), (-2.0, -84.0, 190, "veh_bus"), (34.0, -49.5, 85, "veh_police_car")):
        prop(m, x, y, h=h, kind=V)
    # Marlow street beyond the blockers
    for (x, y, h, m) in ((32.0, 37.5, 92, "veh_sedan"), (46.0, 42.0, 260, "veh_van"), (-34.0, 38.0, 88, "veh_sedan")):
        prop(m, x, y, h=h, kind=V)
    # triage station at the Marlow corner
    tent(6.0, 36.5, 4.0, 3.2, 2.9, rng, cross=True)
    stretcher(3.4, 35.0, 80, rng)
    stretcher(3.6, 37.6, 95, rng)
    stretcher(9.6, 40.6, 10, rng, bag=False)
    prop("plastic_crate_01", 8.2, 33.6, h=12)
    prop("plastic_crate_01", 8.4, 33.6, h=40, z=0.45 + WALK_H, solid=False)
    prop("cardboard_box_01", 9.0, 34.4, h=-20)
    prop("old_military_crate", 4.8, 39.7, h=5)
    for _ in range(5):
        ground_decal(5.0 + rng.uniform(-2.5, 2.5), 36 + rng.uniform(-3, 3), rng.uniform(0.7, 1.5), rng.uniform(0.7, 1.5),
                     "blood", rng)
    # terrace: the guard's post at the head of the steps (radio, crate, barriers, floodlight)
    prop("old_military_crate", 4.6, 115.6, TZ, h=12)
    prop("concrete_road_barrier", -8.5, 113.4, TZ, h=4)
    prop("concrete_road_barrier", 9.5, 113.2, TZ, h=-6)
    prop("flood_lights", 7.4, 116.5, TZ, h=200)
    prop("Barrel_01", -18.0, 120.0, TZ, h=0)
    prop("barrel_stove", -16.6, 121.4, TZ, h=0)
    prop("plastic_jerrycan", -15.8, 120.2, TZ, h=40, solid=False)
    prop("trashbag", -22.0, 131.8, TZ, h=20, solid=False)
    prop("trashbag", -21.2, 132.4, TZ, h=120, solid=False)
    prop("cardboard_box_01", 20.0, 126.0, TZ, h=30)
    stretcher(14.0, 128.0, 70, rng, bag=False)
    sandbags(12.0, 114.0, 15.5, 114.6, 1.1, rng)
    # avenue clutter
    pts = [(-9.8, 99.0), (9.4, 96.5), (-10.6, 76.0), (10.8, 70.5), (-10.0, 52.5), (10.9, 50.5), (-11.0, 18.0),
           (10.6, 12.0), (-10.3, -2.5), (11.0, -10.0), (-10.8, -30.0), (10.2, -34.0)]
    for (x, y) in pts:
        prop("metal_trash_can", x, y, h=rng.uniform(0, 360))
        for _ in range(rng.randint(1, 3)):
            prop("trashbag", x + rng.uniform(-0.9, 0.9), y + rng.uniform(-0.9, 0.9), h=rng.uniform(0, 360), solid=False)
    for (x, y) in ((-7.4, 84.0), (7.5, 44.6), (-7.5, 20.0), (7.45, -28.0)):
        prop("fire_hydrant", x, y, h=rng.uniform(0, 360))
    prop("korean_public_payphone_01", 11.6, 60.0, h=270)
    prop("modular_street_seating", 10.3, 88.5, h=90, solid=True)
    for (x, y) in ((-11.0, 66.0), (-11.2, 64.4), (-10.5, 49.0), (11.2, 24.0), (-11.4, -12.0), (11.3, 3.0),
                   (-11.5, -22.0), (10.8, -26.0)):
        prop(rng.choice(["cardboard_box_01", "cardboard_box_01", "plastic_crate_01", "trashbag"]), x, y,
             h=rng.uniform(0, 360), solid=False)
    for (x, y) in ((-1.0, 12.0), (2.8, 10.5), (-0.4, -16.0), (1.4, 47.0)):
        prop(rng.choice(["plastic_jerrycan", "old_tyre", "cardboard_box_01"]), x, y, h=rng.uniform(0, 360), solid=False)
    prop("planter_box_01", 9.4, 101.0, h=0)
    prop("planter_box_01", -9.4, 101.0, h=0)
    return jam


# ================================================================ outside the district
def build_outer():
    """Low-detail city blocks between the district edge and the far skyline (fogged massing)."""
    rng = random.Random(3)
    mb = B.get("outer")
    lines_x = [-230.0, -170.0, -110.0, -55.0, 0.0, 55.0, 105.0, 160.0, 220.0]
    for gx in range(-12, 13):
        for gy in range(-12, 7):
            x0 = gx * 64.0 - 28
            y0 = gy * 64.0 - 28
            cx, cy = x0 + 28, y0 + 28
            if BX0 - 40 < cx < BX1 + 40 and BY0 - 40 < cy < BY1 + 40:
                continue
            r = math.hypot(cx, cy)
            if r > 760:
                continue
            if abs(cx) < 40:                                     # keep Kessler's line open to the south
                continue
            for k in range(rng.randint(1, 3)):
                w = rng.uniform(16, 40)
                d = rng.uniform(16, 40)
                bx = x0 + rng.uniform(0, 56 - w)
                by = y0 + rng.uniform(0, 56 - d)
                south = max(0.0, -cy) / 700
                h = rng.uniform(10, 26) + south * rng.uniform(10, 60)
                outer_box(mb, bx, by, bx + w, by + d, h, rng)
    # avenue continuation to the south: rows of mid-rise blocks lining the vista
    for side in (-1, 1):
        y = -220.0
        while y > -620:
            w = rng.uniform(22, 36)
            d = rng.uniform(18, 30)
            h = rng.uniform(16, 34) + (-y - 200) / 400 * rng.uniform(5, 30)
            x0 = side * 12.5 if side > 0 else -12.5 - d
            outer_box(mb, min(x0, x0 + side * d), y - w, max(x0, x0 + side * d), y, h, rng)
            y -= w + rng.uniform(0.0, 8.0)
    # ground beyond the district (4 slabs around it)
    g = B.get("ground_outer")
    for (a, b_, c, d) in ((-3000, -3000, 3000, BY0), (-3000, BY1, 3000, 3000), (-3000, BY0, BX0, BY1), (BX1, BY0, 3000, BY1)):
        g.box(a, b_, -0.3, c, d, -0.02, M.ground_far, faces=("+z",))


def outer_box(mb, x0, y0, x1, y1, h, rng):
    fl = 3.6
    bay = 3.5
    v1 = h / (16 * fl)
    off_u = rng.random()
    off_v = rng.randrange(16) / 16

    def shade(x, y, z):
        g = 0.55 + 0.25 * hash01(round(x0), round(y0))
        return (g, g, g * 1.02)
    mb.shade = shade
    for (pa, pb, n) in ((((x0, y0), (x1, y0)), None, "S"), (((x1, y1), (x0, y1)), None, "N"),
                        (((x1, y0), (x1, y1)), None, "E"), (((x0, y1), (x0, y0)), None, "W")):
        (ax, ay), (bx, by) = pa
        L = math.hypot(bx - ax, by - ay)
        u1 = L / (8 * bay)
        mb.face([(ax, ay, 0.0), (bx, by, 0.0), (bx, by, h), (ax, ay, h)],
                [(off_u, off_v), (off_u + u1, off_v), (off_u + u1, off_v + v1), (off_u, off_v + v1)], M.tower)
    mb.box(x0, y0, h - 0.01, x1, y1, h, M.roof, faces=("+z",))
    mb.shade = None


def build_skyline():
    mb = B.get("skyline")
    for t in PLAN["skyline"]:
        rng = random.Random(t["id"])
        x, y = t["pos"]
        w, d = t["size"]
        h = t["h"]
        x0, x1, y0, y1 = x - w / 2, x + w / 2, y - d / 2, y + d / 2

        def shade(px, py, pz):
            g = 0.62 + 0.2 * hash01(round(x), round(y))
            return (g, g, g * 1.03)
        mb.shade = shade
        hs = [h, h, h, h]
        if t.get("broken"):
            hs = [h, h * rng.uniform(0.75, 0.9), h * rng.uniform(0.6, 0.85), h * rng.uniform(0.85, 1.0)]
        fl, bay = 3.8, 3.6
        lean = t.get("lean", 0.0)
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        tops = [(cx_ + lean * hh * 0.01, cy_, hh) for (cx_, cy_), hh in zip(corners, hs)]
        for i in range(4):
            j = (i + 1) % 4
            (ax, ay), (bx, by) = corners[i], corners[j]
            L = math.hypot(bx - ax, by - ay)
            u1 = L / (8 * bay)
            ta, tb = tops[i], tops[j]
            mb.face([(ax, ay, 0.0), (bx, by, 0.0), (tb[0], tb[1], tb[2]), (ta[0], ta[1], ta[2])],
                    [(0, 0), (u1, 0), (u1, tb[2] / (16 * fl)), (0, ta[2] / (16 * fl))], M.tower)
        mb.face([tops[0], tops[1], tops[2], tops[3]], [(0, 0), (1, 0), (1, 1), (0, 1)], M.roof)
        if not t.get("broken") and rng.random() < 0.5:
            mb.box(x - 1.5, y - 1.5, h, x + 1.5, y + 1.5, h + rng.uniform(6, 18), M.pole, "all")
    mb.shade = None


def build_radio():
    """The guard's handheld radio (interactable, built at the origin, instanced by the runtime)."""
    mb = MB("radio_handheld")
    body = flat("radio_body", (0.03, 0.035, 0.03), 0.5)
    mb.box(-0.035, -0.02, 0.0, 0.035, 0.02, 0.15, body, "all")
    mb.box(-0.03, -0.022, 0.06, 0.03, -0.019, 0.13, flat("radio_grille", (0.08, 0.08, 0.08), 0.8), "all")
    mb.box(-0.02, -0.023, 0.02, 0.02, -0.02, 0.05, flat("radio_screen", (0.15, 0.3, 0.12), 0.2,
                                                         emit=(0.2, 0.5, 0.15), emit_strength=0.6), "all")
    mb.tube((0.022, 0.0, 0.15), (0.022, 0.0, 0.31), 0.006, 0.004, M.rubber, seg=6)
    mb.tube((-0.018, 0.0, 0.15), (-0.018, 0.0, 0.17), 0.009, 0.009, M.rubber, seg=8)
    mb.to_object(COLL_PROPS)


# ================================================================ build + export
COLL = None
COLL_PROPS = None


def build():
    global COLL, COLL_PROPS
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    COLL = bpy.data.collections.new("city")
    sc.collection.children.link(COLL)
    COLL_PROPS = bpy.data.collections.new("props")
    sc.collection.children.link(COLL_PROPS)
    gen_textures()
    make_materials()
    raised = build_ground()
    street_markings()
    scatter_ground()
    for b in BUILDINGS:
        building(b)
    log("buildings", len(BUILDINGS))
    build_podium()
    kiosk = build_kiosk()
    build_furniture()
    build_checkpoint()
    build_blockers()
    jam = build_vehicles_and_props()
    build_outer()
    build_skyline()
    build_radio()
    stats = {}
    alpha_coll = bpy.data.collections.new("city_alpha")
    sc.collection.children.link(alpha_coll)
    for key, mb in B.b.items():
        stats[key] = mb.nfaces
        mb.to_object(COLL)
    for key, mb in A.b.items():
        stats[key] = mb.nfaces
        mb.to_object(alpha_coll)
    tris = 0
    for o in list(COLL.objects) + list(alpha_coll.objects) + list(COLL_PROPS.objects):
        tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
    log("objects", len(COLL.objects), "alpha objects", len(alpha_coll.objects), "triangles", tris)
    # active colour attribute (exported as COLOR_0)
    for o in list(COLL.objects) + list(alpha_coll.objects) + list(COLL_PROPS.objects):
        if o.data.color_attributes:
            o.data.color_attributes.active_color = o.data.color_attributes[0]
    LV.mkdir(parents=True, exist_ok=True)

    def export(colls, path, fmt):
        for c in sc.collection.children:
            on = c in colls
            for o in c.objects:
                o.hide_set(False)
                o.select_set(on)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                                  export_image_format=fmt, export_jpeg_quality=82, export_apply=True,
                                  export_yup=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False,
                                  export_materials="EXPORT")
    export([COLL, COLL_PROPS], LV / "city.glb", "JPEG")
    export([alpha_coll], LV / "city_alpha.glb", "AUTO")
    (ROOT / "content" / "_cache").mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "content" / "_cache" / "northgate_city.blend"))
    write_layout(raised, kiosk, jam, tris, stats)


def write_layout(raised, kiosk, jam, tris, stats):
    pl = PLAN["playable"]["C2-1"]
    kx, ky, kz = KIOSK["pos"]
    layout = dict(
        level="northgate", chapter=2, district=PLAN["district"],
        cell=CELL, bounds=PLAN["bounds"],
        cells=sorted({k.split("_", 1)[1] for k in list(B.b) + list(A.b) if k.count("_") == 2}),
        ground=dict(walk_h=WALK_H, raised=raised, podium=dict(rect=PODIUM, z=TZ),
                    steps=dict(rect=STEPS, rise=TZ), roads=[s for s in STREETS]),
        colliders=COLLIDERS, props=PROPS,
        kiosk=kiosk,
        playable=pl,
        nav=dict(bounds=[-40.0, -62.0, 40.0, 134.0], cell=0.5, rects=pl["rects"]),
        player_start=dict(pos=[kx + 0.4, ky - 4.4, kz], h=184.0),
        cinematic=dict(
            stair_bottom=dict(pos=[kiosk["interior"]["flight_a_x"], kiosk["interior"]["land2"] + 0.5,
                                   kiosk["interior"]["z_lower"] + 1.62], hpr=[180, 18, 0]),
            stair_top=dict(pos=[kiosk["interior"]["flight_a_x"] - 0.3, kiosk["interior"]["land1"] - 0.15, kz + 1.66],
                           hpr=[178, 0, 0]),
            at_door=dict(pos=[kx + 0.05, ky - KIOSK["size"][1] / 2 + 1.05, kz + 1.66], hpr=[180, -22, 0]),
            outside=dict(pos=[kx + 0.2, ky - KIOSK["size"][1] / 2 - 1.6, kz + 1.66], hpr=[182, 2, 0]),
            edge=dict(pos=[-2.0, 113.6, kz + 1.66], hpr=[182, -6, 0]),
            vista_targets=[[-1.5, 74.0, 1.2], [2.0, 30.0, 1.5], [0.0, -45.0, 3.0], [0.0, -600.0, 60.0]],
        ),
        radio=dict(pos=[4.55, 115.5, None], h=35.0, prop_on="old_military_crate"),
        triggers=[
            dict(id="checkpoint_seen", rect=[-12.0, -40.0, 12.0, -28.0], once=True),
            dict(id="crowd_seen", rect=[-12.0, -28.0, 12.0, -16.0], once=True),
            dict(id="marlow", rect=[-12.0, 30.0, 12.0, 50.0], once=True),
        ],
        pa_speaker=dict(pos=[5.6, -46.2, 5.5], interval=[55.0, 80.0]),
        lights=[
            dict(kind="point", pos=[kx, ky + KIOSK["size"][1] / 2 - 0.45, kz + 3.0], color=[1.0, 0.82, 0.58], energy=1.3,
                 radius=6.5, flicker=True, tag="kiosk"),
            dict(kind="point", pos=[kx, ky - KIOSK["size"][1] / 2 + 0.45, kz + 2.4], color=[0.2, 0.9, 0.4],
                 energy=0.3, radius=3.0, tag="exit_sign_in"),
            dict(kind="point", pos=[kx, ky - KIOSK["size"][1] / 2 - 0.3, kz + 2.45], color=[0.15, 0.9, 0.35],
                 energy=0.25, radius=3.0, tag="exit_sign"),
        ],
        fires=FIRES,
        smoke=PLAN["smoke"],
        infected=dict(
            vista=[dict(pos=[-3.0, 70.5], h=150, mode="wander"), dict(pos=[0.8, 77.0], h=200, mode="idle"),
                   dict(pos=[-7.8, 62.0], h=90, mode="wander"), dict(pos=[3.0, 52.0], h=20, mode="wander")],
            street=[dict(pos=[-3.6, 18.0], h=40, mode="wander"), dict(pos=[0.6, 8.0], h=200, mode="idle"),
                    dict(pos=[-0.5, -4.0], h=170, mode="wander"), dict(pos=[3.6, 33.0], h=260, mode="dormant"),
                    dict(pos=[2.5, 38.2], h=300, mode="dormant"), dict(pos=[9.0, -14.0], h=110, mode="wander"),
                    dict(pos=[-8.0, -24.0], h=60, mode="idle"), dict(pos=[0.0, -33.0], h=0, mode="wander")],
            pen=[dict(pos=[-6.0 + 2.4 * k, -50.0 - (k % 3) * 2.2], h=0, mode="fence") for k in range(7)],
            beyond=[dict(pos=[28.0, 40.0], h=270, mode="idle"), dict(pos=[36.0, 44.0], h=250, mode="wander"),
                    dict(pos=[-30.0, 42.0], h=90, mode="wander")],
            far=[[x, y] for (x, y) in ((-6, -96), (4, -104), (8, -118), (-9, -126), (2, -138), (-4, -152), (6, -166),
                                       (-30, -54), (40, -50), (60, -53), (-60, -50), (-2, -178), (9, -190), (-8, -196),
                                       (20, -140))],
        ),
        jam=[[round(a, 2), round(b, 2)] for a, b in jam],
        stats=dict(triangles=tris, colliders=len(COLLIDERS), props=len(PROPS),
                   faces_by_object=dict(sorted(stats.items(), key=lambda kv: -kv[1])[:20])),
    )
    (LV / "layout.json").write_text(json.dumps(layout, indent=1))
    log("layout: colliders", len(COLLIDERS), "props", len(PROPS), "fires", len(FIRES))


if __name__ == "__main__":
    build()
