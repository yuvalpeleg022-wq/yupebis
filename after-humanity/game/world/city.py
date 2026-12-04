"""Chapter 2 — the city level (Northgate district) at runtime.

Loads the district built by tools/blender/city/build_city.py:
  city.glb        opaque geometry, one node per 50 m cell and kind (arch / street / furn) plus the podium,
                  the exit kiosk, outer massing and the far skyline
  city_alpha.glb  decals (blended, depth-offset) and cut-outs (alpha-tested: signs, posters, fences)
  layout.json     colliders, props / vehicles, ground model, nav area, spawns, triggers, cinematic marks

Performance (software GL is the reference platform):
  - each cell is flattened into a handful of geoms (one per material); Panda3D frustum-culls cells
  - decals, cut-outs and street furniture are distance-culled per cell (preset draw distances)
  - props are instanced (one copy of each model's geometry); vehicles switch to nothing beyond the
    vehicle draw distance and get a blob shadow
  - ground height is an analytic grid (no ray casts for agents)
The class mirrors the Chapter 1 Level interface used by the game loop (data, colliders, rooms,
update_visibility, show_all, stats).
"""
from __future__ import annotations

import json
import math

import numpy as np
from panda3d.bullet import BulletBoxShape, BulletRigidBodyNode
from panda3d.core import (AmbientLight, BitMask32, CardMaker, DirectionalLight, Fog, LODNode, NodePath,
                          PNMImage, Point3, SamplerState, Shader, Texture, TransparencyAttrib, Vec3, Vec4)

from .. import config as C
from ..config import LEVELS, PROPS, path_str

SKY_VERT = """#version 330
uniform mat4 p3d_ModelViewProjectionMatrix;
in vec4 p3d_Vertex;
out vec3 v_dir;
void main() {
    v_dir = p3d_Vertex.xyz;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""
SKY_FRAG = """#version 330
uniform sampler2D u_sky;
uniform float u_intensity;
uniform vec3 u_horizon;
uniform float u_band;
in vec3 v_dir;
out vec4 o_color;
void main() {
    vec3 d = normalize(v_dir);
    float u = atan(d.x, d.y) / 6.2831853 + 0.5;
    float v = asin(clamp(d.z, -1.0, 1.0)) / 3.1415927 + 0.5;
    vec3 c = texture(u_sky, vec2(u, v)).rgb;
    c = pow(c, vec3(2.2)) * u_intensity;
    // haze toward the horizon so the fogged skyline melts into the sky
    float h = clamp(d.z / u_band, 0.0, 1.0);
    c = mix(u_horizon, c, smoothstep(0.0, 1.0, h));
    o_color = vec4(c, 1.0);
}
"""

# draw distances (m) per quality preset: decals / cut-outs / street furniture / vehicles
DRAW = {"low": (55, 110, 120, 150), "medium": (80, 160, 170, 220), "high": (110, 220, 240, 320)}


class CityLevel:
    """Northgate district.  Interface-compatible with world.level.Level where the game loop needs it."""

    def __init__(self, base, world, quality="medium", name="northgate"):
        self.base = base
        self.world = world
        self.name = name
        self.dir = LEVELS / name
        self.data = json.loads((self.dir / "layout.json").read_text())
        d = self.data
        # Chapter 1 compatibility (rooms / checkpoints / interactables / doors)
        self.rooms = {}
        self.current_room = None
        sp = d["player_start"]
        d.setdefault("checkpoints", {"start": dict(pos=sp["pos"], heading=sp["h"])})
        d["checkpoints"]["c2_street"] = dict(pos=[3.0, 96.0, 0.15], heading=180.0)
        d.setdefault("interactables", [])
        d.setdefault("documents", {})
        d.setdefault("doors", [])
        self.root = base.render.attach_new_node(f"level_{name}")
        self.colliders: list[dict] = []
        self.prop_nodes: list[NodePath] = []
        self.named_props: dict[str, list[NodePath]] = {}
        self.vehicles: list[NodePath] = []
        self.cells: dict[str, dict] = {}
        self.draw = DRAW.get(quality, DRAW["medium"])
        self.stats = dict(prop_instances=0, unique_models=0, colliders=0, cells=0, geoms=0, triangles=0)
        self._load_geometry()
        self._load_props()
        self._build_static_colliders()
        self._build_height_grid()
        self.sky = self._make_sky()
        self._cull_t = 0.0
        self._last_cull = None

    # ------------------------------------------------------------ geometry
    def _load_geometry(self):
        city = self.base.loader.load_model(path_str(self.dir / "city.glb"))
        alpha = self.base.loader.load_model(path_str(self.dir / "city_alpha.glb"))
        self.static = self.root.attach_new_node("static")
        self.far = self.root.attach_new_node("far")
        self.special: dict[str, NodePath] = {}
        groups: dict[str, dict[str, list[NodePath]]] = {}
        for model in (city, alpha):
            for gn in model.find_all_matches("**/+GeomNode"):
                nm = gn.get_name()
                parts = nm.split("_")
                if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                    groups.setdefault(f"{parts[1]}_{parts[2]}", {}).setdefault(parts[0], []).append(gn)
                else:
                    self.special[nm] = gn
        cs = self.data["cell"]
        x0, y0 = self.data["bounds"][0], self.data["bounds"][1]
        for key, kinds in groups.items():
            ix, iy = (int(v) for v in key.split("_"))
            cx, cy = x0 + (ix + 0.5) * cs, y0 + (iy + 0.5) * cs
            cell = dict(center=Point3(cx, cy, 0), nodes={})
            for kind, gns in kinds.items():
                n = self.static.attach_new_node(f"{kind}_{key}")
                for gn in gns:
                    gn.wrt_reparent_to(n)
                n.flatten_strong()
                if kind == "decal":
                    n.set_transparency(TransparencyAttrib.M_alpha, 20)
                    n.set_depth_write(False, 20)
                    n.set_depth_offset(2, 20)
                    n.set_bin("transparent", 5, 20)
                elif kind == "cutout":
                    n.set_transparency(TransparencyAttrib.M_none, 20)
                    n.set_shader_input("u_alpha_cutoff", 0.42, 20)
                    n.set_two_sided(False)
                cell["nodes"][kind] = n
            self.cells[key] = cell
        # one-off nodes
        for nm, gn in self.special.items():
            if nm in ("kiosk_door", "radio_handheld"):
                continue
            parent = self.far if nm in ("skyline", "outer", "ground_outer") else self.static
            gn.wrt_reparent_to(parent)
            if nm != "kiosk_interior":
                gn.flatten_strong()
        self.kiosk_door = self.special.get("kiosk_door")
        if self.kiosk_door is not None:
            self.kiosk_door.wrt_reparent_to(self.static)
        self.radio_template = self.special.get("radio_handheld")
        if self.radio_template is not None:
            self.radio_template.detach_node()
        # the skyline sits far beyond the street fog: a lighter fog of its own keeps silhouettes readable
        sky_fog = Fog("skyline_haze")
        sky_fog.set_color(0.33, 0.35, 0.38)
        sky_fog.set_exp_density(0.0016)
        for nm in ("skyline", "outer"):
            n = self.special.get(nm)
            if n is not None:
                n.set_fog(sky_fog)
        self.skyline_fog = sky_fog
        city.remove_node()
        alpha.remove_node()
        geoms = tris = 0
        for gn in self.root.find_all_matches("**/+GeomNode"):
            node = gn.node()
            geoms += node.get_num_geoms()
            for i in range(node.get_num_geoms()):
                g = node.get_geom(i)
                for p in range(g.get_num_primitives()):
                    tris += g.get_primitive(p).get_num_faces()
        self.stats.update(cells=len(self.cells), geoms=geoms, triangles=tris)

    # ------------------------------------------------------------ props
    def _model(self, e, cache):
        """Prop template: an LODNode over the full model and its decimated copies (content/props/lod).

        Vehicles: full detail within 16 m, LOD1 to 60 m, LOD2 to the vehicle draw distance.
        Street props: LOD1 (<= 1.2k triangles) within 30 m, LOD2 to 90 m, nothing beyond."""
        key = e["model"]
        if key in cache:
            return cache[key]
        p = PROPS / f"{key}.glb"
        if not p.exists():
            cache[key] = None
            return None
        full = self.base.loader.load_model(path_str(p))
        full.flatten_strong()
        lo, hi = full.get_tight_bounds()
        l1p, l2p = PROPS / "lod" / f"{key}_l1.glb", PROPS / "lod" / f"{key}_l2.glb"
        veh = e["src"] == "vehicle"
        d_veh = self.draw[3]
        if l1p.exists() and l2p.exists():
            l1 = self.base.loader.load_model(path_str(l1p))
            l2 = self.base.loader.load_model(path_str(l2p))
            l1.flatten_strong()
            l2.flatten_strong()
            levels = [(full, 0.0, 16.0), (l1, 16.0, 60.0), (l2, 60.0, d_veh)] if veh else \
                [(l1, 0.0, 30.0), (l2, 30.0, 90.0)]
        else:
            levels = [(full, 0.0, d_veh if veh else 90.0)]
        lod = LODNode(f"lod_{key}")
        np_ = NodePath(lod)
        for (m, near, far) in levels:
            m.reparent_to(np_)
            lod.add_switch(far, near)
        cache[key] = (np_, lo, hi)
        return cache[key]

    def _blob_texture(self):
        img = PNMImage(64, 64, 4)
        for y in range(64):
            for x in range(64):
                dx, dy = (x - 31.5) / 31.5, (y - 31.5) / 31.5
                r = min(1.0, math.sqrt(dx * dx * 1.0 + dy * dy * 1.0))
                a = max(0.0, 1.0 - r) ** 1.6
                img.set_xel_a(x, y, 0, 0, 0, a * 0.75)
        t = Texture("blob")
        t.load(img)
        t.set_wrap_u(SamplerState.WM_clamp)
        t.set_wrap_v(SamplerState.WM_clamp)
        return t

    def _load_props(self):
        cache = {}
        blob = self._blob_texture()
        self.props_root = self.root.attach_new_node("props")
        for e in self.data["props"]:
            t = self._model(e, cache)
            if t is None:
                continue
            m, lo, hi = t
            x, y, z = e["pos"]
            inst = self.props_root.attach_new_node(f"prop_{e['model']}")
            m.instance_to(inst)
            inst.set_pos(x, y, z)
            inst.set_h(e["h"])
            inst.set_scale(e.get("scale", 1.0))
            if e.get("tint"):
                inst.set_color_scale(*e["tint"], 1.0)
            self.prop_nodes.append(inst)
            self.named_props.setdefault(e["model"], []).append(inst)
            if e["src"] == "vehicle":
                self.vehicles.append(inst)
                # blob shadow under the body (contact darkening; the overcast light casts no hard shadow)
                cm = CardMaker("blob")
                w, l = (hi.x - lo.x) * 0.62, (hi.y - lo.y) * 0.56
                cm.set_frame(-w, w, -l, l)
                b = inst.attach_new_node(cm.generate())
                b.set_p(-90)
                b.set_z(0.02)
                b.set_texture(blob)
                b.set_transparency(TransparencyAttrib.M_alpha)
                b.set_depth_write(False)
                b.set_depth_offset(3)
                b.set_bin("transparent", 4)
                b.set_shader_input("u_alpha_cutoff", -1.0)
                b.set_light_off(1)
                b.set_color_scale(0, 0, 0, 1)
            if e.get("solid") and lo is not None:
                self.colliders.append(self._obb(inst, lo, hi, e.get("scale", 1.0), "vehicle" if e["src"] == "vehicle" else "prop"))
        self.stats["prop_instances"] = len(self.prop_nodes)
        self.stats["unique_models"] = len([v for v in cache.values() if v is not None])

    def _obb(self, inst, lo, hi, scale, tag):
        c = (lo + hi) * 0.5
        half = (hi - lo) * 0.5 * scale
        world_c = self.base.render.get_relative_point(inst, c)
        return dict(center=world_c, half=Vec3(max(half.x, 0.05), max(half.y, 0.05), max(half.z, 0.05)),
                    h=inst.get_h(), tag=tag)

    # ------------------------------------------------------------ colliders
    def _build_static_colliders(self):
        self.static_np = self.root.attach_new_node("static_colliders")
        for c in self.data["colliders"]:
            if "center" in c:
                self.colliders.append(dict(center=Point3(*c["center"]), half=Vec3(*c["half"]), h=c.get("h", 0.0),
                                           p=c.get("p", 0.0), tag=c["tag"]))
            else:
                lo, hi = Vec3(*c["min"]), Vec3(*c["max"])
                self.colliders.append(dict(center=Point3((lo + hi) * 0.5), half=(hi - lo) * 0.5, h=0.0, tag=c["tag"]))
        self.bodies = []
        for c in self.colliders:
            node = BulletRigidBodyNode(f"col_{c['tag']}")
            node.add_shape(BulletBoxShape(c["half"]))
            node.set_into_collide_mask(BitMask32.bit(C.BIT_WORLD))
            np_ = self.static_np.attach_new_node(node)
            np_.set_pos(c["center"])
            np_.set_hpr(c["h"], c.get("p", 0.0), 0.0)
            self.world.attach_rigid_body(node)
            self.bodies.append(node)
        self.stats["colliders"] = len(self.colliders)

    # ------------------------------------------------------------ ground height (analytic grid)
    def _build_height_grid(self):
        g = self.data["ground"]
        b = self.data["bounds"]
        self.gcell = 0.5
        self.gx0, self.gy0 = b[0], b[1]
        nx = int((b[2] - b[0]) / self.gcell)
        ny = int((b[3] - b[1]) / self.gcell)
        hz = np.zeros((nx, ny), dtype=np.float32)

        def fill(r, val):
            i0 = max(0, int((r[0] - self.gx0) / self.gcell))
            j0 = max(0, int((r[1] - self.gy0) / self.gcell))
            i1 = min(nx, int(math.ceil((r[2] - self.gx0) / self.gcell)))
            j1 = min(ny, int(math.ceil((r[3] - self.gy0) / self.gcell)))
            hz[i0:i1, j0:j1] = val
        for r in g["raised"]:
            fill(r, g["walk_h"])
        self.hgrid = hz
        self.podium = g["podium"]
        self.steps = g["steps"]

    def ground_z(self, x, y) -> float:
        pr = self.podium["rect"]
        if pr[0] <= x <= pr[2] and pr[1] <= y <= pr[3]:
            return self.podium["z"]
        sr = self.steps["rect"]
        if sr[0] <= x <= sr[2] and sr[1] <= y <= sr[3]:
            return self.steps["rise"] * min(max((y - sr[1]) / (sr[3] - sr[1]), 0.0), 1.0)
        i = int((x - self.gx0) / self.gcell)
        j = int((y - self.gy0) / self.gcell)
        if 0 <= i < self.hgrid.shape[0] and 0 <= j < self.hgrid.shape[1]:
            return float(self.hgrid[i, j])
        return 0.0

    # ------------------------------------------------------------ sky / atmosphere
    def _make_sky(self):
        from panda3d.core import GeomVertexFormat, GeomVertexData, GeomVertexWriter, GeomTriangles, Geom, GeomNode
        fmt = GeomVertexFormat.get_v3()
        vd = GeomVertexData("sky", fmt, Geom.UH_static)
        w = GeomVertexWriter(vd, "vertex")
        R = 2400.0
        nu, nv = 32, 12
        for j in range(nv + 1):
            el = -0.25 + (math.pi / 2 + 0.25) * j / nv
            for i in range(nu + 1):
                az = 2 * math.pi * i / nu
                w.add_data3(R * math.cos(el) * math.sin(az), R * math.cos(el) * math.cos(az), R * math.sin(el))
        tri = GeomTriangles(Geom.UH_static)
        for j in range(nv):
            for i in range(nu):
                a = j * (nu + 1) + i
                b, c, d = a + 1, a + nu + 1, a + nu + 2
                tri.add_vertices(a, c, b)
                tri.add_vertices(b, c, d)
        geom = Geom(vd)
        geom.add_primitive(tri)
        gn = GeomNode("sky_dome")
        gn.add_geom(geom)
        sky = self.base.camera.attach_new_node(gn)
        sky.set_compass()
        sky.set_bin("background", 0)
        sky.set_depth_write(False)
        sky.set_depth_test(False)
        sky.set_light_off(1)
        sky.set_fog_off(1)
        sky.set_two_sided(True)
        tex = self.base.loader.load_texture(path_str(C.CONTENT / "textures" / "city" / "sky.jpg"))
        sky.set_shader(Shader.make(Shader.SL_GLSL, SKY_VERT, SKY_FRAG), 100)
        sky.set_shader_input("u_sky", tex)
        sky.set_shader_input("u_intensity", 1.0)
        sky.set_shader_input("u_horizon", Vec3(0.3, 0.32, 0.35))
        sky.set_shader_input("u_band", 0.22)
        return sky

    # ------------------------------------------------------------ per-frame
    def update_visibility(self, x, y):
        """Distance culling of decals / cut-outs / furniture per cell (frustum culling is automatic)."""
        key = (int(x / 4), int(y / 4))
        if key == self._last_cull:
            return False
        self._last_cull = key
        d_dec, d_cut, d_furn, d_veh = self.draw
        p = Point3(x, y, 0)
        for cell in self.cells.values():
            c = cell["center"]
            dist = max(0.0, math.hypot(c.x - x, c.y - y) - 35.0)
            for kind, n in cell["nodes"].items():
                lim = {"decal": d_dec, "cutout": d_cut, "furn": d_furn}.get(kind)
                if lim is None:
                    continue
                if dist > lim:
                    n.hide()
                else:
                    n.show()
        return False

    def show_all(self):
        for cell in self.cells.values():
            for n in cell["nodes"].values():
                n.show()
        for v in self.vehicles:
            v.show()
        self._last_cull = None

    def room_at(self, x, y, margin=0.0):
        return None

    def custom_prop(self, name):
        return None

    def destroy(self):
        for b in self.bodies:
            self.world.remove_rigid_body(b)
        self.root.remove_node()
        if self.sky is not None:
            self.sky.remove_node()


class CityAtmosphere:
    """Outdoor overcast light rig, fog and ambient for the city (replaces the underground setup)."""

    def __init__(self, base, render_pipeline, quality="medium"):
        self.base = base
        self.rp = render_pipeline
        r = base.render
        self.sun_np = None
        sun = DirectionalLight("overcast_sun")
        sun.set_color(Vec4(1.55, 1.55, 1.62, 1))
        self.sun_np = r.attach_new_node(sun)
        self.sun_np.set_hpr(205, -38, 0)
        r.set_light(self.sun_np)
        if self.rp.ambient is not None:
            self.prev_ambient = self.rp.ambient.node().get_color()
            self.rp.ambient.node().set_color((0.36, 0.38, 0.42, 1))
        self.prev_hemi = None
        r.set_shader_input("u_hemi", (0.55, 1.3))
        self.fog_color = (0.30, 0.32, 0.35)
        self.fog_density = 0.0062
        self.rp.set_fog(self.fog_density, self.fog_color)
        base.win.set_clear_color((0.3, 0.32, 0.35, 1))
        base.camLens.set_near_far(0.08, 3200.0)

    def set_intensity(self, k: float):
        self.sun_np.node().set_color(Vec4(1.55 * k, 1.55 * k, 1.62 * k, 1))

    def set_daylight(self, k: float):
        """Scale sun, ambient and sky/ground fill together (k=1 outdoors; ~0.06 inside the exit stairwell)."""
        self.set_intensity(k)
        a = 0.08 + 0.92 * k
        if self.rp.ambient is not None:
            self.rp.ambient.node().set_color((0.36 * a, 0.38 * a, 0.42 * a, 1))
        self.base.render.set_shader_input("u_hemi", (0.55 * a, 1.3 * a))
