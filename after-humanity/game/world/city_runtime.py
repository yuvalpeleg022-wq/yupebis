"""Chapter 2 world services around CityLevel: lights, smoke and fire, the navigation grid, and the
door-system stand-in (the C2-1 street has no swinging doors; the exit kiosk door is a cinematic prop).

Everything here exposes the same small interfaces the game loop already uses for Chapter 1
(lights.update / set_power / light_level_at, doors.doors / update / get / push_out, NavGrid).
"""
from __future__ import annotations

import math
import random

import numpy as np
from panda3d.core import (CardMaker, Fog, NodePath, Point3, PointLight, Texture, TransparencyAttrib, Vec3,
                          Vec4)

from ..ai.navgrid import NavGrid


class NullDoors:
    """Stand-in for world.doors.DoorSystem: no doors on the C2-1 street."""

    def __init__(self):
        self.doors: dict = {}

    def update(self, dt, blocker=None):
        return []

    def get(self, did):
        return None

    def nearest(self, p, maxd=2.0):
        return None

    def push_out(self, feet, radius, height):
        return Vec3(0, 0, 0)


def build_city_nav(level) -> NavGrid:
    """Walkable = the C2-1 playable rects, minus every collider footprint that stands at body height above
    the local ground (buildings, vehicles, barriers, fences, furniture).  Ground slabs, kerbs, the podium
    deck and the stair ramp are floors, not obstacles."""
    nv = level.data["nav"]
    nav = NavGrid(nv["bounds"], nv["cell"], agent_radius=0.35)
    for r in nv["rects"]:
        nav.add_floor(r)
    for c in level.colliders:
        if c["tag"] in ("ground", "walk", "podium", "stair_ramp", "floor"):
            continue
        ctr, half = c["center"], c["half"]
        if not (nv["bounds"][0] - 2 <= ctr.x <= nv["bounds"][2] + 2 and nv["bounds"][1] - 2 <= ctr.y <= nv["bounds"][3] + 2):
            continue
        gz = level.ground_z(ctr.x, ctr.y)
        lo, hi = ctr.z - half.z, ctr.z + half.z
        if hi > gz + 0.3 and lo < gz + 1.8:
            nav.block_box(ctr.x, ctr.y, half.x, half.y, c.get("h", 0.0))
    nav.rebuild()
    return nav


# ---------------------------------------------------------------------------------------------- textures
def _smoke_texture(size=128, seed=3):
    """Soft, lumpy smoke puff (alpha), built from value noise."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), np.float32)
    amp = 1.0
    for o in range(4):
        n = 4 * (2 ** o)
        g = rng.random((n + 1, n + 1)).astype(np.float32)
        xs = np.linspace(0, n, size)
        i = np.minimum(xs.astype(int), n - 1)
        f = xs - i
        f = f * f * (3 - 2 * f)
        row = g[i][:, i] * (1 - f)[None, :] + g[i][:, i + 1] * f[None, :]
        row2 = g[i + 1][:, i] * (1 - f)[None, :] + g[i + 1][:, i + 1] * f[None, :]
        acc += (row * (1 - f)[:, None] + row2 * f[:, None]) * amp
        amp *= 0.5
    acc /= acc.max()
    yy, xx = np.mgrid[0:size, 0:size]
    r = np.hypot((xx - size / 2) / (size / 2), (yy - size / 2) / (size / 2))
    a = np.clip(1.0 - r, 0, 1) ** 1.4 * np.clip(acc * 1.5 - 0.25, 0, 1)
    img = np.zeros((size, size, 4), np.uint8)
    img[..., 0:3] = 255
    img[..., 3] = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    t = Texture("smoke_puff")
    t.setup_2d_texture(size, size, Texture.T_unsigned_byte, Texture.F_rgba8)
    t.set_ram_image(img[::-1, :, [2, 1, 0, 3]].tobytes())     # Panda stores BGRA, bottom row first
    return t


def _fire_texture(size=64):
    yy, xx = np.mgrid[0:size, 0:size]
    u = (xx - size / 2) / (size / 2)
    v = yy / size                                              # 0 top .. 1 bottom
    a = np.clip(1.0 - np.abs(u) / (0.25 + 0.55 * v), 0, 1) * np.clip(v * 1.6, 0, 1) * np.clip((1.05 - v) * 6, 0, 1)
    img = np.zeros((size, size, 4), np.uint8)
    img[..., 0] = 255
    img[..., 1] = (np.clip(0.45 + 0.5 * v, 0, 1) * 200).astype(np.uint8)
    img[..., 2] = (np.clip(v - 0.5, 0, 1) * 120).astype(np.uint8)
    img[..., 3] = (a * 255).astype(np.uint8)
    t = Texture("fire")
    t.setup_2d_texture(size, size, Texture.T_unsigned_byte, Texture.F_rgba8)
    t.set_ram_image(img[::-1, :, [2, 1, 0, 3]].tobytes())
    return t


class CityFX:
    """Smoke columns over the burning districts (plan 'smoke'), burning windows in E6 (plan 'fires').

    Billboard cards, CPU-animated at a low rate: each column is a loop of puffs rising, growing and fading.
    Cheap on the software renderer (13 columns x 6 cards, alpha-blended, no lighting)."""

    def __init__(self, base, level, quality="medium"):
        self.base = base
        self.root = level.root.attach_new_node("city_fx")
        self.root.set_transparency(TransparencyAttrib.M_alpha)
        self.root.set_depth_write(False)
        self.root.set_bin("transparent", 30)
        self.root.set_light_off(1)
        self.root.set_shader_off(1)
        fog = Fog("smoke_haze")
        fog.set_color(0.33, 0.35, 0.38)
        fog.set_exp_density(0.0007)
        self.root.set_fog(fog)
        self.tex = _smoke_texture()
        self.fire_tex = _fire_texture()
        cm = CardMaker("puff")
        cm.set_frame(-0.5, 0.5, -0.5, 0.5)
        self.card = NodePath(cm.generate())
        rng = random.Random(9)
        self.columns = []
        per = {"low": 4, "medium": 6, "high": 8}.get(quality, 6)
        for s in level.data.get("smoke", []):
            x, y, z = s["pos"]
            sc = s["scale"]
            col = dict(base=Point3(x, y, z), scale=sc, puffs=[], rate=rng.uniform(0.018, 0.03))
            for k in range(per):
                n = self.card.copy_to(self.root)
                n.set_texture(self.tex)
                n.set_billboard_point_eye()
                col["puffs"].append(dict(n=n, phase=k / per, spin=rng.uniform(-8, 8), drift=rng.uniform(0.6, 1.4)))
            self.columns.append(col)
        # burning windows: flame tongues + a plume each, and one shared flickering light
        self.fires = []
        for f in level.data.get("fires", []):
            x, y, z = f["pos"]
            holder = self.root.attach_new_node("fire")
            holder.set_pos(x, y, z)
            flames = []
            for k in range(3):
                n = self.card.copy_to(holder)
                n.set_texture(self.fire_tex)
                n.set_billboard_axis()
                n.set_pos(rng.uniform(-0.6, 0.6), -0.3, rng.uniform(-0.4, 0.2))
                n.set_scale(rng.uniform(1.0, 1.6), 1, rng.uniform(1.6, 2.4))
                n.set_color_scale(3.2, 2.0, 1.2, 0.9)
                flames.append(n)
            plume = dict(base=Point3(x - 1.0, y, z + 1.5), scale=9.0, puffs=[], rate=0.06)
            for k in range(4):
                n = self.card.copy_to(self.root)
                n.set_texture(self.tex)
                n.set_billboard_point_eye()
                plume["puffs"].append(dict(n=n, phase=k / 4, spin=rng.uniform(-20, 20), drift=1.0))
            self.columns.append(plume)
            self.fires.append(dict(holder=holder, flames=flames, phase=rng.random() * 10, pos=Point3(x, y, z)))
        self._acc = 0.0
        self.t = 0.0

    def update(self, dt, cam):
        self.t += dt
        self._acc += dt
        if self._acc < 1 / 15:                    # 15 Hz is plenty for slow smoke
            return
        step = self._acc
        self._acc = 0.0
        for col in self.columns:
            b, S = col["base"], col["scale"]
            for p in col["puffs"]:
                p["phase"] = (p["phase"] + step * col["rate"]) % 1.0
                k = p["phase"]
                h = k * S * 2.6
                wind = k * k * S * 1.4 * p["drift"]
                n = p["n"]
                n.set_pos(b.x + wind, b.y + wind * 0.35, b.z + h)
                n.set_scale(S * (0.55 + 1.3 * k))
                n.set_r(p["spin"] * self.t)
                fade = min(1.0, k * 6.0) * (1.0 - k) ** 1.1
                c = 0.07 + 0.2 * k
                n.set_color(c, c * 0.98, c * 0.97, 0.9 * fade)
        for f in self.fires:
            ph = f["phase"] + self.t
            for i, n in enumerate(f["flames"]):
                w = 0.75 + 0.25 * math.sin(ph * (7.1 + i * 2.3)) * math.sin(ph * 3.7 + i)
                n.set_sz(1.6 + 0.7 * w)
                n.set_alpha_scale(0.6 + 0.4 * w)


class CityLights:
    """Point lights for the street: the exit kiosk's failing fitting, its exit sign, and the fires.

    The overcast sun and the ambient term are owned by CityAtmosphere; these are local accents, bound only
    when the camera is near them (the shader evaluates a fixed number of lights)."""

    def __init__(self, base, level, max_lights: int):
        self.base = base
        self.max_dynamic = max(1, max_lights - 1)
        self.items = []
        self.t = 0.0
        self.power_on = True
        rng = random.Random(4)
        for d in level.data.get("lights", []):
            self.items.append(self._make(level, d["tag"], Point3(*d["pos"]), Vec3(*d["color"]), d["energy"],
                                         d["radius"], d.get("flicker", False), rng))
        for i, f in enumerate(level.data.get("fires", [])):
            x, y, z = f["pos"]
            self.items.append(self._make(level, f"fire_{i}", Point3(x - 1.2, y, z), Vec3(1.0, 0.55, 0.22), 6.0,
                                         14.0, "fire", rng))
        self.selected = []
        self._sel = 0.0

    def _make(self, level, tag, pos, color, energy, radius, flicker, rng):
        lt = PointLight(f"city_{tag}")
        lt.set_attenuation((1.0, 0.0, 1.0 / max(0.5, (radius * 0.32) ** 2)))
        np_ = level.root.attach_new_node(lt)
        np_.set_pos(pos)
        return dict(tag=tag, np=np_, light=lt, pos=pos, color=color, energy=energy, radius=radius,
                    flicker=flicker, phase=rng.random() * 10, bound=False, k=1.0)

    def set_power(self, on, stagger=True):
        self.power_on = on

    def light_level_at(self, p):
        return 1.0                                  # daylight

    def update(self, dt, cam_pos, visible_rooms=None):
        self.t += dt
        self._sel -= dt
        if self._sel <= 0.0:
            self._sel = 0.25
            scored = []
            for it in self.items:
                d2 = max(1.0, (it["pos"] - cam_pos).length_squared())
                if d2 < (it["radius"] * 2.4) ** 2:
                    scored.append((it["energy"] / d2, it))
            scored.sort(key=lambda s: -s[0])
            new = [it for _, it in scored[:self.max_dynamic]]
            for it in self.items:
                if it["bound"] and it not in new:
                    self.base.render.clear_light(it["np"])
                    it["bound"] = False
            for it in new:
                if not it["bound"]:
                    self.base.render.set_light(it["np"])
                    it["bound"] = True
            self.selected = new
        for it in self.items:
            if not it["bound"]:
                continue
            ph = it["phase"] + self.t
            fl = it["flicker"]
            if fl == "fire":
                k = 0.75 + 0.18 * math.sin(ph * 9.0) + 0.1 * math.sin(ph * 23.0 + 1.3)
            elif fl:
                # failing fluorescent: steady with occasional stutters
                s = math.sin(ph * 0.7) + math.sin(ph * 2.3 + 0.4)
                k = 0.15 if (s > 1.55 and math.sin(ph * 40.0) > 0.0) else 1.0
            else:
                k = 1.0
            it["k"] = k
            c = it["color"] * it["energy"] * k
            it["light"].set_color(Vec4(c.x, c.y, c.z, 1.0))

    def destroy(self):
        for it in self.items:
            if it["bound"]:
                self.base.render.clear_light(it["np"])
            it["np"].remove_node()
        self.items = []
