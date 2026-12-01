"""Lightweight atmospheric particles: falling dust, venting steam, moths.  CPU-animated cards."""
from __future__ import annotations

import math
import random

from panda3d.core import CardMaker, NodePath, PNMImage, Texture, TransparencyAttrib, Vec3


def _soft_texture(size=64, kind="puff"):
    img = PNMImage(size, size, 4)
    rnd = random.Random(5)
    for y in range(size):
        for x in range(size):
            dx, dy = (x - size / 2) / (size / 2), (y - size / 2) / (size / 2)
            r = math.sqrt(dx * dx + dy * dy)
            if kind == "puff":
                a = max(0.0, 1.0 - r) ** 2 * (0.75 + 0.25 * rnd.random())
                img.set_xel_a(x, y, 0.85, 0.87, 0.88, a)
            else:   # moth: two soft wings
                wing = math.exp(-((abs(dx) - 0.45) ** 2 / 0.06 + dy * dy / 0.12))
                body = math.exp(-(dx * dx / 0.003 + dy * dy / 0.2))
                a = min(1.0, wing * 0.9 + body)
                img.set_xel_a(x, y, 0.55, 0.5, 0.44, a)
    t = Texture(kind)
    t.load(img)
    return t


class Particles:
    def __init__(self, base):
        self.base = base
        self.root = base.render.attach_new_node("particles")
        self.root.set_transparency(TransparencyAttrib.M_alpha)
        self.root.set_depth_write(False)
        self.root.set_bin("fixed", 10)
        self.root.set_light_off(1)
        self.root.set_shader_off(1)
        self.tex = {"puff": _soft_texture(64, "puff"), "moth": _soft_texture(32, "moth")}
        self.items: list[dict] = []
        cm = CardMaker("p")
        cm.set_frame(-0.5, 0.5, -0.5, 0.5)
        self.card = NodePath(cm.generate())

    def _spawn(self, kind, pos, vel, size, life, grow=0.0, color=(1, 1, 1, 1), flutter=0.0):
        n = self.card.copy_to(self.root)
        n.set_texture(self.tex[kind])
        n.set_billboard_point_eye()
        n.set_pos(pos)
        n.set_scale(size)
        n.set_color(*color)
        self.items.append(dict(n=n, v=Vec3(vel), life=life, t=0.0, size=size, grow=grow, color=color,
                               flutter=flutter, phase=random.random() * 6))

    def dust_fall(self, center, count=40, radius=1.2, height=2.7):
        for _ in range(count):
            p = Vec3(center.x + random.uniform(-radius, radius), center.y + random.uniform(-radius, radius),
                     height - random.uniform(0, 0.2))
            self._spawn("puff", p, Vec3(random.uniform(-0.05, 0.05), random.uniform(-0.05, 0.05),
                                         -random.uniform(0.35, 0.9)), random.uniform(0.03, 0.09),
                        random.uniform(2.5, 4.5), 0.02, (0.55, 0.52, 0.48, 0.55))

    def steam(self, pos, direction, seconds=2.6):
        for i in range(70):
            d = Vec3(direction) * random.uniform(2.0, 4.5) + Vec3(random.uniform(-0.5, 0.5),
                                                                  random.uniform(-0.5, 0.5),
                                                                  random.uniform(0.2, 0.9))
            self.base.taskMgr.do_method_later(i * seconds / 70.0, self._steam_one, "steam",
                                              extraArgs=[Vec3(pos), d])

    def _steam_one(self, pos, d):
        self._spawn("puff", pos, d, 0.25, random.uniform(1.4, 2.4), 1.1, (0.85, 0.87, 0.9, 0.42))
        return None

    def moths(self, center, count=7):
        for _ in range(count):
            p = Vec3(center) + Vec3(random.uniform(-0.3, 0.3), random.uniform(-0.3, 0.3), random.uniform(-0.3, 0.3))
            v = Vec3(random.uniform(-0.8, 0.8), random.uniform(-0.8, 0.8), random.uniform(0.2, 0.9))
            self._spawn("moth", p, v, random.uniform(0.04, 0.07), random.uniform(2.5, 4.0), 0.0,
                        (0.6, 0.55, 0.5, 1.0), flutter=1.0)

    def update(self, dt):
        alive = []
        for it in self.items:
            it["t"] += dt
            k = it["t"] / it["life"]
            if k >= 1.0:
                it["n"].remove_node()
                continue
            v = it["v"]
            if it["flutter"]:
                ph = it["phase"] + it["t"] * 14.0
                v = v + Vec3(math.sin(ph) * 0.9, math.cos(ph * 1.3) * 0.9, math.sin(ph * 0.7) * 0.5)
                it["n"].set_scale(it["size"] * (0.6 + 0.4 * abs(math.sin(ph * 2.2))), 1, it["size"])
            else:
                it["v"] = v * (1.0 - dt * 0.9) if it["grow"] > 0.5 else v
                it["n"].set_scale(it["size"] + it["grow"] * it["t"])
            it["n"].set_pos(it["n"].get_pos() + v * dt)
            c = it["color"]
            it["n"].set_alpha_scale(c[3] * (1.0 - k) * min(1.0, it["t"] * 4.0))
            alive.append(it)
        self.items = alive
