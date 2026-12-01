"""Scene lights: fixtures, power groups, flicker patterns and relevance-based light selection.

The forward PBR shader evaluates a fixed number of lights per pixel, so every
0.2 s we pick the most relevant ones (energy / distance², visible rooms only)
and bind just those.  Flicker is evaluated every frame.
"""
from __future__ import annotations

import math
import random

from panda3d.core import CardMaker, NodePath, Point3, PointLight, Vec3

FIXTURE_MODELS = {"mounted_fluorescent_lights", "industrial_caged_sconce", "caged_hanging_light"}


class SceneLight:
    def __init__(self, base, level, d):
        self.d = d
        self.id = d["id"]
        self.room = d["room"]
        self.group = d["group"]
        self.pattern = d["flicker"]
        self.color = Vec3(*d["color"])
        self.energy = d["energy"]
        self.radius = d["radius"]
        self.pos = Point3(*d["pos"])
        self.powered = self.group in ("battery", "both")
        self.level_mult = 1.0
        self.override = None            # scripted override 0..1
        self.light = PointLight(self.id)
        r = self.radius
        self.light.set_attenuation((1.0, 0.0, 1.0 / max(0.5, (r * 0.32) ** 2)))
        self.np = level.root.attach_new_node(self.light)
        self.np.set_pos(self.pos)
        self.bound = False
        self.phase = random.random() * 10
        self._dying_t = 0.0
        self._dying_v = 1.0
        # visible fixture + glowing emitter card (unlit, HDR colour)
        self.glow = None
        fx = d.get("fixture")
        room_node = level.rooms[self.room].node
        if fx:
            if fx in FIXTURE_MODELS:
                src = base.loader.load_model(level_prop_path(fx)) if level_prop_path(fx) else None
                if src is not None:
                    holder = room_node.attach_new_node(f"fixture_{self.id}")
                    src.instance_to(holder)
                    lo, hi = src.get_tight_bounds()
                    # ceiling fixtures hang from the slab; wall sconces sit just above the bulb
                    drop = 0.15 if fx == "industrial_caged_sconce" else hi.z - 0.02
                    holder.set_pos(self.pos.x, self.pos.y, self.pos.z - drop)
            else:
                src = level.custom_prop(fx)
                if src is not None:
                    holder = room_node.attach_new_node(f"fixture_{self.id}")
                    src.copy_to(holder)
                    holder.set_pos(self.pos)
                    holder.set_h(_wall_heading(level, self.pos))
        cm = CardMaker("glow")
        size = 0.55 if fx == "mounted_fluorescent_lights" else 0.12
        cm.set_frame(-size, size, -0.05, 0.05) if fx == "mounted_fluorescent_lights" else cm.set_frame(-size, size, -size * 0.5, size * 0.5)
        self.glow = room_node.attach_new_node(cm.generate())
        self.glow.set_pos(self.pos.x, self.pos.y, self.pos.z - 0.04)
        if fx == "mounted_fluorescent_lights":
            self.glow.set_p(-90)
        else:
            self.glow.set_billboard_point_eye()
        self.glow.set_light_off(1)
        self.glow.set_shader_off(1)
        self.glow.set_fog_off(1)
        self.glow.set_depth_offset(1)
        self._update_glow(0.0)

    def _update_glow(self, k):
        c = self.color * (0.4 + 3.0 * k) * (1.0 if k > 0.01 else 0.0)
        self.glow.set_color(c.x, c.y, c.z, 1)
        if k <= 0.01:
            self.glow.set_color(0.02, 0.02, 0.02, 1)

    def flicker(self, t, dt) -> float:
        p = self.pattern
        if p == "pulse":
            return 0.75 + 0.25 * math.sin(t * 2.1 + self.phase)
        if p == "buzz":
            return 0.92 + 0.08 * random.random()
        if p == "heartbeat":
            ph = (t + self.phase) % 1.15
            beat = math.exp(-((ph - 0.08) / 0.05) ** 2) + 0.7 * math.exp(-((ph - 0.32) / 0.05) ** 2)
            return 0.35 + 0.75 * min(1.0, beat) if random.random() > 0.01 else 0.05
        if p == "dying":
            self._dying_t -= dt
            if self._dying_t <= 0:
                r = random.random()
                if r < 0.55:
                    self._dying_v, self._dying_t = 1.0, random.uniform(0.3, 2.4)
                elif r < 0.85:
                    self._dying_v, self._dying_t = 0.0, random.uniform(0.04, 0.9)
                else:
                    self._dying_v, self._dying_t = random.uniform(0.2, 0.5), random.uniform(0.03, 0.12)
            return self._dying_v
        return 1.0

    def current(self, t, dt) -> float:
        if not self.powered:
            return 0.0
        k = self.flicker(t, dt) * self.level_mult
        if self.override is not None:
            k *= self.override
        return max(0.0, k)


def _wall_heading(level, pos):
    room = level.room_at(pos.x, pos.y, 0.3)
    if room is None:
        return 0.0
    x0, y0, x1, y1 = room.rect
    d = {180.0: abs(pos.y - y1), 0.0: abs(pos.y - y0), 90.0: abs(pos.x - x1), -90.0: abs(pos.x - x0)}
    return min(d, key=d.get)


def level_prop_path(model):
    from ..config import PROPS, path_str
    p = PROPS / f"{model}.glb"
    return path_str(p) if p.exists() else None


class LightManager:
    def __init__(self, base, level, max_lights: int):
        self.base = base
        self.level = level
        self.max_dynamic = max(1, max_lights - 1)     # one slot reserved for the flashlight
        self.lights = [SceneLight(base, level, d) for d in level.data["lights"]]
        self.by_id = {l.id: l for l in self.lights}
        self._sel_timer = 0.0
        self.t = 0.0
        self.selected: list[SceneLight] = []
        self.power_on = False

    def set_power(self, on: bool, stagger=True):
        self.power_on = on
        for i, l in enumerate(self.lights):
            if l.group in ("mains", "both"):
                if on and stagger:
                    self.base.taskMgr.do_method_later(0.25 + i * 0.18 + random.random() * 0.4,
                                                      self._power_one, f"pw_{l.id}", extraArgs=[l, True])
                else:
                    l.powered = on

    def _power_one(self, l, on):
        l.powered = on
        return None

    def light_level_at(self, p: Point3) -> float:
        """Approximate scene illumination at a point (for AI visibility)."""
        tot = 0.0
        for l in self.lights:
            k = l.current(self.t, 0.0) if l.powered else 0.0
            if k <= 0:
                continue
            d2 = max(0.25, (l.pos - p).length_squared())
            tot += l.energy * k / d2
        return tot

    def update(self, dt, cam_pos: Point3, visible_rooms: set):
        self.t += dt
        self._sel_timer -= dt
        if self._sel_timer <= 0:
            self._sel_timer = 0.2
            scored = []
            for l in self.lights:
                if not l.powered or (visible_rooms and l.room not in visible_rooms):
                    continue
                d2 = max(1.0, (l.pos - cam_pos).length_squared())
                if d2 > (l.radius * 2.2) ** 2:
                    continue
                scored.append((l.energy / d2, l))
            scored.sort(key=lambda s: -s[0])
            new = [l for _, l in scored[:self.max_dynamic]]
            for l in self.selected:
                if l not in new and l.bound:
                    self.base.render.clear_light(l.np)
                    l.bound = False
            for l in new:
                if not l.bound:
                    self.base.render.set_light(l.np)
                    l.bound = True
            self.selected = new
        for l in self.lights:
            k = l.current(self.t, dt)
            c = l.color * l.energy * k
            l.light.set_color((c.x, c.y, c.z, 1.0))
            l._update_glow(k)
