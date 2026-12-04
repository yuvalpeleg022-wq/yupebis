"""Elm Hollow Lane: assembles the street from content/game/street/layout.json.

Everything here is placed from the layout's per-lot description; the only randomness is a seeded jitter that
keeps people's things from lining up (a bin turned 7 degrees, a tree a metre off the line).
"""
import json
import math
import random

from panda3d import core as p3d

from . import CONTENT

GAME = CONTENT / "game"


def fn(path):
    return p3d.Filename.from_os_specific(str(path))


WIN_VERT = """#version 330
uniform mat4 p3d_ModelViewProjectionMatrix; in vec4 p3d_Vertex; in vec2 p3d_MultiTexCoord0; out vec2 uv;
void main(){ gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex; uv = p3d_MultiTexCoord0; }
"""
WIN_FRAG = """#version 330
uniform sampler2D p3d_Texture0; uniform vec4 tint; in vec2 uv; out vec4 o;
// scene-linear radiance; simplepbr's post pass applies exposure + filmic tonemap like everything else
void main(){ vec3 c = texture(p3d_Texture0, uv).rgb; o = vec4(c * tint.rgb * 1.6, 1.0); }
"""


def _kelvin_lin(t):
    from .lighting import kelvin
    return kelvin(t)


class AssetCache:
    def __init__(self, loader):
        self.loader = loader
        self.models = {}
        self.dims = {}

    def get(self, name, lod=False):
        key = (name, lod)
        if key not in self.models:
            p = GAME / name / (f"{name}_l1.glb" if lod else f"{name}.glb")
            self.models[key] = self.loader.load_model(fn(p))
            self.models[key].clear_model_nodes()
        return self.models[key]

    def size(self, name):
        if name not in self.dims:
            j = json.loads((GAME / name / f"{name}_refine.json").read_text())
            self.dims[name] = j["post_inspection"]["dims"]
        return self.dims[name]

    def place(self, parent, name, pos, h=0.0, scale=1.0, lod_dist=None, hpr=None):
        if lod_dist is not None and (GAME / name / f"{name}_l1.glb").exists():
            ln = p3d.LODNode(name)
            np_ = parent.attach_new_node(ln)
            self.get(name).instance_to(np_)
            self.get(name, lod=True).instance_to(np_)
            ln.add_switch(lod_dist, 0)
            ln.add_switch(1e6, lod_dist)
        else:
            np_ = parent.attach_new_node(name)
            self.get(name).instance_to(np_)
        np_.set_pos(*pos)
        if hpr is not None:
            np_.set_hpr(*hpr)
        else:
            np_.set_h(h)
        np_.set_scale(scale)
        return np_


def set_wetness(np_, rough_mul, darken, names=None):
    """Wet look: rougher-to-glossier (roughness factor) and darker albedo (water fills the micro-pores)."""
    n = 0
    for gnp in np_.find_all_matches("**/+GeomNode"):
        if names and not any(k in gnp.get_name() for k in names):
            continue
        gn = gnp.node()
        for i in range(gn.get_num_geoms()):
            st = gn.get_geom_state(i)
            if not st.has_attrib(p3d.MaterialAttrib):
                continue
            m = p3d.Material(st.get_attrib(p3d.MaterialAttrib).get_material())
            m.set_roughness(max(0.04, m.get_roughness() * rough_mul))
            bc = m.get_base_color()
            m.set_base_color(p3d.LColor(bc[0] * darken, bc[1] * darken, bc[2] * darken, bc[3]))
            gn.set_geom_state(i, st.set_attrib(p3d.MaterialAttrib.make(m)))
            n += 1
    return n


def _tube_geom(points, radius, segs=5):
    fmt = p3d.GeomVertexFormat.get_v3n3()
    vd = p3d.GeomVertexData("cable", fmt, p3d.Geom.UH_static)
    vw, nw = p3d.GeomVertexWriter(vd, "vertex"), p3d.GeomVertexWriter(vd, "normal")
    tris = p3d.GeomTriangles(p3d.Geom.UH_static)
    for i, p in enumerate(points):
        a = points[min(i + 1, len(points) - 1)] - points[max(i - 1, 0)]
        a.normalize()
        side = a.cross(p3d.LVector3(0, 0, 1))
        if side.length() < 1e-4:
            side = p3d.LVector3(1, 0, 0)
        side.normalize()
        up = side.cross(a)
        for k in range(segs):
            t = 2 * math.pi * k / segs
            d = side * math.cos(t) + up * math.sin(t)
            vw.add_data3(p + d * radius)
            nw.add_data3(d)
    for i in range(len(points) - 1):
        for k in range(segs):
            a, b = i * segs + k, i * segs + (k + 1) % segs
            tris.add_vertices(a, b, a + segs)
            tris.add_vertices(b, b + segs, a + segs)
    g = p3d.Geom(vd)
    g.add_primitive(tris)
    return g


def catenary(a, b, sag, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        p = a + (b - a) * t
        p.z -= sag * 4 * t * (1 - t)
        pts.append(p3d.LPoint3(p))
    return pts


class Street:
    def __init__(self, base, preset, tod="night", rain=True):
        self.base, self.preset, self.tod, self.rain = base, preset, tod, rain
        self.L = json.loads((GAME / "street/layout.json").read_text())
        self.root = base.render.attach_new_node("street")
        self.assets = AssetCache(base.loader)
        self.rnd = random.Random(1987)
        self.lights = []           # (NodePath of light, world position, kind)
        self.stats = {}

    # ------------------------------------------------------------------ build
    def build(self):
        S = self.L["section"]
        g = self.base.loader.load_model(fn(GAME / "street/ground.glb"))
        g.reparent_to(self.root)
        self.ground = g
        if self.tod == "night" and self.rain:
            set_wetness(g, 0.35, 0.72, names=["Road", "Patch", "Sidewalk", "Curb", "Drive", "Walk", "Manhole", "Grate", "Apron"])
            set_wetness(g, 0.75, 0.85, names=["Lawn", "Planting", "Bed", "Gravel", "Strip"])
        houses = self.root.attach_new_node("houses")
        props = self.root.attach_new_node("props")
        self.houses = {}
        for lot in self.L["lots"]:
            hx, hy, hz = lot["house_pos"]
            h = self.assets.place(houses, lot["house"], (hx, hy, hz - 0.05), lot["house_yaw"],
                                  lod_dist=self.preset.house_lod_dist)
            if self.tod == "night" and self.rain:
                set_wetness(h, 0.8, 0.9)
            self.houses[lot["number"]] = (h, lot)
            self._lot_props(props, lot, S)
        self._backdrop(props, S)
        self._poles_and_cables(props, S)
        self._streetlights(props, S)
        if self.tod == "night":
            self._lit_windows()
        self.root.flatten_light()
        self.stats["houses"] = len(self.houses)
        return self

    def _tree(self, r, back=False):
        """Mixed street planting: maples, oaks, and the odd spruce (more spruce in the back belts)."""
        pool = [("tree_maple", 5), ("tree_oak", 3), ("tree_spruce", 3 if back else 1)]
        pool = [(n, w) for n, w in pool if (GAME / n / f"{n}.glb").exists()]
        return r.choices([n for n, _ in pool], [w for _, w in pool])[0]

    def _lot_props(self, parent, lot, S):
        r = self.rnd
        sg = 1 if lot["side"] == "N" else -1
        hx, hy, hz = lot["house_pos"]
        w, d, hh = lot["house_dims"]
        fy = abs(lot["front_y"])
        dx, dw = lot["driveway_x"], lot["driveway_w"]
        toward_house = 1 if hx > dx else -1
        A = self.assets
        # mailbox at the curb beside the driveway, door to the road
        mx = dx + toward_house * (dw / 2 + 0.75)
        A.place(parent, "mailbox", (mx, sg * (S["curb"] + 0.45), 0.14), -90 * sg + r.uniform(-6, 6))
        self._number_plate(parent, lot["number"], (mx, sg * (S["curb"] + 0.45), 1.02), sg)
        # bins out for collection (it is the night before pickup)
        nb = lot.get("bins", 0)
        for i in range(nb):
            name = "garbage_bin" if i == 0 else "recycling_bin"
            if not (GAME / name / f"{name}.glb").exists():
                name = "garbage_bin"
            A.place(parent, name, (dx - toward_house * (dw / 2 + 0.6 + i * 0.85), sg * (S["curb"] + 0.75), 0.14),
                    (180 if sg > 0 else 0) + r.uniform(-12, 12))
        # cars
        car = lot.get("car")
        if car:
            kind, where = car.split("_")
            alts = {"sedan": ["car_sedan", "car_hatchback"], "suv": ["car_suv", "car_pickup"]}[kind]
            alts = [a for a in alts if (GAME / a / f"{a}.glb").exists()]
            name = alts[lot["number"] % len(alts)]                 # stable per house: people keep their car
            if where == "drive":
                A.place(parent, name, (dx + r.uniform(-0.15, 0.15), sg * (S["walk"] + 4.2 + r.uniform(0, 1.5)), hz * 0.4 + 0.18),
                        (180 if sg > 0 else 0) + r.uniform(-2.5, 2.5))
            else:
                A.place(parent, name, (lot["x0"] + (lot["x1"] - lot["x0"]) * r.uniform(0.25, 0.75), sg * (S["road"] - 1.05), 0.0),
                        (-90 if sg > 0 else 90) + r.uniform(-1.5, 1.5))
        # trees: front yard, clear of the drive, the walk and the house
        for i in range(lot.get("trees", 0)):
            for _ in range(30):
                tx = r.uniform(lot["x0"] + 2.5, lot["x1"] - 2.5)
                ty = sg * (S["walk"] + r.uniform(2.5, max(3.0, fy - S["walk"] - 3.0)))
                if abs(tx - dx) > dw / 2 + 2.5 and abs(tx - hx) > 2.0:
                    A.place(parent, self._tree(r), (tx, ty, 0.2), r.uniform(0, 360), r.uniform(0.72, 1.12))
                    break
        # planting along the facade (style dependent)
        style = lot["garden"]
        n = {"formal": int(w / 1.3), "cottage": int(w / 1.0), "lawn": int(w / 2.2), "overgrown": int(w / 0.8),
             "gravel": int(w / 3.0), "neglected": 2}.get(style, 3)
        for i in range(n):
            t = (i + 0.5) / max(1, n)
            sx = hx - w / 2 + 0.4 + (w - 0.8) * t + (0 if style == "formal" else r.uniform(-0.3, 0.3))
            if abs(sx - hx) < 1.0:
                continue
            sy = sg * (fy - 0.75 + (0 if style == "formal" else r.uniform(-0.25, 0.4)))
            sc = (0.85 if style == "formal" else r.uniform(0.55, 1.25)) * (1.3 if style == "overgrown" else 1.0)
            A.place(parent, "shrub", (sx, sy, hz * 0.9), r.uniform(0, 360), sc)
        if style == "overgrown":
            for i in range(6):
                A.place(parent, "shrub", (r.uniform(lot["x0"] + 1, lot["x1"] - 1), sg * (S["walk"] + r.uniform(1, 4)), 0.18),
                        r.uniform(0, 360), r.uniform(0.6, 1.4))
        fence = lot.get("fence")
        if fence == "picket":
            self._fence(parent, lot, sg, S, dx, dw, hx)
        elif fence == "hedge":
            x = lot["x0"] + 0.6
            while x < lot["x1"] - 0.6:
                if abs(x - dx) > dw / 2 + 0.6 and abs(x - hx) > 1.0:
                    # a clipped hedge: overlapping, flattened-top plants of uneven vigour, one dead-ish gap
                    sh = A.place(parent, "shrub", (x + r.uniform(-0.1, 0.1), sg * (S["walk"] + 0.55 + r.uniform(-0.06, 0.06)), 0.17),
                                 r.uniform(0, 360))
                    k = r.uniform(1.0, 1.35)
                    sh.set_scale(k * r.uniform(1.0, 1.25), k * r.uniform(0.9, 1.1), k * r.uniform(0.8, 1.0) * (0.6 if r.random() < 0.07 else 1.0))
                x += r.uniform(0.55, 0.75)
        if lot.get("toys"):
            A.place(parent, "tricycle", (hx + toward_house * r.uniform(1, 3), sg * (S["walk"] + r.uniform(2, 4)), 0.2), r.uniform(0, 360))
            A.place(parent, "bicycle", (dx - toward_house * (dw / 2 + 0.4), sg * (fy + 0.8), hz), 90 + r.uniform(-8, 8),
                    hpr=(90 + r.uniform(-8, 8), 0, 9))
        if lot.get("for_sale"):
            A.place(parent, "realestate_sign", (hx + r.uniform(-4, 4), sg * (S["walk"] + 1.2), 0.17), -90 * sg + 90)
        if lot.get("porch_light") and r.random() < 0.6:
            A.place(parent, "porch_chair", (hx + toward_house * (w / 2 - 1.2), sg * (fy - 0.4), hz + 0.35), (0 if sg > 0 else 180) + 160 + r.uniform(-20, 20))

    def _facade_hit(self, house_np, x, z):
        """Depth (asset-frame y) of the facade surface at (x, z), by a ray cast from in front of the house."""
        if not hasattr(self, "_trav"):
            self._ray = p3d.CollisionRay()
            cn = p3d.CollisionNode("facade_ray")
            cn.add_solid(self._ray)
            cn.set_from_collide_mask(p3d.GeomNode.get_default_collide_mask())
            cn.set_into_collide_mask(0)
            self._ray_np = p3d.NodePath(cn)
            self._q = p3d.CollisionHandlerQueue()
            self._trav = p3d.CollisionTraverser()
            self._trav.add_collider(self._ray_np, self._q)
        self._ray_np.reparent_to(house_np.get_parent())
        self._ray_np.set_transform(house_np.get_transform())
        self._ray.set_origin(x, -20.0, z)
        self._ray.set_direction(0, 1, 0)
        self._q.clear_entries()
        self._trav.traverse(house_np)
        self._ray_np.detach_node()
        if not self._q.get_num_entries():
            return None
        self._q.sort_entries()
        return self._q.get_entry(0).get_surface_point(self._ray_np).y

    def _lit_windows(self):
        """Lived-in houses: a lamp on behind thick lined curtains (2700 K). The card sits 1.5 cm in front of the glass
        found by ray cast, sized to the measured glass; luminance comes from the curtain texture (fold transmission,
        lamp-side gradient, header pocket) so it reads as fabric lit from behind, not a glowing panel."""
        fac = json.loads((GAME / "street/facades.json").read_text())
        tex = {k: self.base.loader.load_texture(fn(GAME / f"street/curtain_{k}.png")) for k in ("closed", "gap")}
        for t in tex.values():
            t.set_format(p3d.Texture.F_srgb)
        sh = p3d.Shader.make(p3d.Shader.SL_GLSL, WIN_VERT, WIN_FRAG)
        warm = _kelvin_lin(2700)
        r = random.Random(2701)
        n, misses = 0, 0
        for num, (h, lot) in self.houses.items():
            want = lot.get("lit") or []
            if not want:
                continue
            wins = [w for w in fac[lot["house"]]["windows"] if w["floor"] in want]
            r.shuffle(wins)
            for k, w in enumerate(wins[: 1 + (len(wins) > 2)]):
                y = self._facade_hit(h, w["x"], w["z"])
                if y is None:
                    misses += 1
                    continue
                cm = p3d.CardMaker("lit_window")
                cm.set_frame(-w["w"] * 0.46, w["w"] * 0.46, -w["h"] * 0.46, w["h"] * 0.46)
                c = h.get_parent().attach_new_node(cm.generate())     # not under the LODNode: an extra child never shows
                c.set_transform(h.get_transform())
                c.set_pos(c, w["x"], y - 0.015, w["z"])
                c.set_texture(tex["gap" if k == 1 or r.random() < 0.3 else "closed"])
                c.set_shader(sh, 100)
                gain = r.uniform(0.55, 1.0)
                c.set_shader_input("tint", p3d.LVector4(warm[0] * gain, warm[1] * gain, warm[2] * gain, 1.0))
                c.set_light_off(1)
                n += 1
        self.stats["lit_windows"] = n
        self.stats["lit_window_misses"] = misses

    def _backdrop(self, parent, S):
        """What lies beyond the playable block: back-lot fences, a belt of trees, the next street's houses
        (far, fogged, LOD1, never the same yaw twice) and continuous ground to the horizon."""
        r, A = self.rnd, self.assets
        cm = p3d.CardMaker("far_ground")
        cm.set_frame(-700, 900, -700, 700)
        g = parent.attach_new_node(cm.generate())
        g.set_p(-90)
        g.set_z(-0.02)
        m = p3d.Material("far_ground")
        m.set_base_color((0.035, 0.04, 0.028, 1))
        m.set_roughness(0.9)
        g.set_material(m, 1)
        names = [l["house"] for l in self.L["lots"] if l["house"] != "house_12_protagonist"]
        for sg in (1, -1):
            x = -60.0
            while x < self.L["length"] + 70:
                A.place(parent, self._tree(r, back=True), (x + r.uniform(-3, 3), sg * r.uniform(52, 66), 0.1), r.uniform(0, 360), r.uniform(0.8, 1.3))
                x += r.uniform(5.5, 11.0)
            x = -40.0
            while x < self.L["length"] + 50:
                nm = r.choice(names)
                A.place(parent, nm, (x, sg * r.uniform(78, 92), r.uniform(0.1, 0.5)), (180 if sg > 0 else 0) + r.uniform(-4, 4),
                        lod_dist=0.0)
                x += r.uniform(22, 32)
        for xe in (-48.0, self.L["length"] + 48.0):        # trees closing both ends of the block
            for k in range(14):
                A.place(parent, self._tree(r, back=True), (xe + r.uniform(-8, 8), r.uniform(-40, 40), 0.1), r.uniform(0, 360), r.uniform(0.8, 1.3))

    def _fence(self, parent, lot, sg, S, dx, dw, hx):
        fl = self.assets.size("picket_fence")
        seg = max(fl[0], fl[1])
        along_x = fl[0] >= fl[1]
        x = lot["x0"] + seg / 2
        while x < lot["x1"] - seg / 2:
            if abs(x - dx) > dw / 2 + seg / 2 + 0.2 and abs(x - hx) > 0.9 + seg / 2:
                self.assets.place(parent, "picket_fence", (x, sg * (S["walk"] + 0.3), 0.16),
                                  (0 if along_x else 90) + self.rnd.uniform(-0.8, 0.8))
            x += seg * 0.995

    def _number_plate(self, parent, number, pos, sg):
        tn = p3d.TextNode(f"no{number}")
        tn.set_text(str(number))
        tn.set_align(p3d.TextNode.A_center)
        tn.set_text_color(0.78, 0.64, 0.33, 1)           # brass-coloured stick-on numbers
        np_ = parent.attach_new_node(tn)
        np_.set_scale(0.075)
        np_.set_pos(pos[0], pos[1] - sg * 0.24, pos[2])
        np_.set_h(0 if sg > 0 else 180)
        np_.set_two_sided(True)

    def _poles_and_cables(self, parent, S):
        A = self.assets
        top = []
        for x, y, jit in self.L["poles"]:
            A.place(parent, "utility_pole", (x, y, 0.14), jit)
            top.append(p3d.LPoint3(x, y, 0.14))
        gn = p3d.GeomNode("cables")
        for i in range(len(top) - 1):
            a, b = top[i], top[i + 1]
            for oy, oz, sag in ((-0.62, 9.45, 0.75), (0.62, 9.45, 0.72), (0.0, 9.9, 0.68), (0.0, 7.25, 0.95), (0.0, 6.9, 1.05)):
                pa, pb = a + p3d.LVector3(0, oy, oz), b + p3d.LVector3(0, oy, oz)
                gn.add_geom(_tube_geom(catenary(pa, pb, sag), 0.009 if oz > 9 else 0.013))
        # service drops: nearest pole -> each house's eave on the pole side
        for lot in self.L["lots"]:
            hx, hy, hz = lot["house_pos"]
            w, d, hh = lot["house_dims"]
            sg = 1 if lot["side"] == "N" else -1
            p = min(top, key=lambda q: abs(q.x - hx))
            end = p3d.LPoint3(hx + (p.x - hx) * 0.0 - w * 0.3 * (1 if p.x < hx else -1), sg * (abs(lot["front_y"]) + 0.8), hz + min(hh * 0.62, 5.6))
            gn.add_geom(_tube_geom(catenary(p + p3d.LVector3(0, 0, 7.0), end, 0.45, 20), 0.008))
        cab = parent.attach_new_node(gn)
        mat = p3d.Material("cable")
        mat.set_base_color((0.02, 0.02, 0.022, 1))
        mat.set_roughness(0.35 if self.rain else 0.6)
        mat.set_metallic(0.0)
        cab.set_material(mat, 1)
        self.stats["cable_spans"] = len(top) - 1

    def _streetlights(self, parent, S):
        """Cobra-head streetlights: real spotlights (warm 3000 K LED retrofit), downward, inverse-square."""
        sl = self.assets.get("streetlight")
        lo, hi = sl.get_tight_bounds()
        head_local = p3d.LVector3(hi.x - 0.45, (lo.y + hi.y) / 2, hi.z - 0.35)
        base_off = p3d.LVector3(lo.x + 0.35, 0, 0)          # pole is at the -X end of the asset
        for k, L in enumerate(self.L["lights"]):
            x, y, _ = L["pos"]
            sg = 1 if y > 0 else -1
            hdg = -90 if sg > 0 else 90                        # arm (+X) toward the road
            q = p3d.LQuaternion()
            q.set_hpr((hdg, 0, 0))
            pos = p3d.LPoint3(x, y, 0.14) - q.xform(base_off)
            if L.get("on_pole"):
                pos.z = 0.14
                pos += p3d.LVector3(0, -sg * 0.25, 0)
            A = self.assets
            A.place(parent, "streetlight", tuple(pos), hdg)
            head = pos + q.xform(head_local)
            self.lights.append({"kind": "street", "pos": head, "id": k})
        fac = json.loads((GAME / "street/facades.json").read_text())
        for lot in self.L["lots"]:
            if lot.get("porch_light"):
                sg = 1 if lot["side"] == "N" else -1
                hx, hy, hz = lot["house_pos"]
                d = fac[lot["house"]]["door"]
                top = (d["z"] + d["h"] / 2 + 0.35) if d else 2.35       # fixture above the door head
                side = (d["w"] / 2 + 0.35) if d else 0.0                # wall lantern beside the door leaf
                self.lights.append({"kind": "porch", "pos": p3d.LPoint3(lot["door_x"] - sg * side, sg * (abs(lot["front_y"]) - 0.45), hz + top),
                                    "id": lot["number"]})
