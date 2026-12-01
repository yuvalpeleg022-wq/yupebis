"""LETHE bleed-through hallucinations (CANON §10).

Grammar: ambient dip + ringing + cold colour shift + chromatic fringe + moths.
Chapter 1 allows peripheral-only hallucinations: the figure vanishes when looked at.
"""
from __future__ import annotations

import math

from panda3d.core import CardMaker, PNMImage, Point3, Texture, TransparencyAttrib, Vec3


def _silhouette_tex():
    """A small child's silhouette (soft-edged alpha), drawn procedurally."""
    W, H = 128, 256
    img = PNMImage(W, H, 4)
    for y in range(H):
        for x in range(W):
            u, v = (x - W / 2) / (W / 2), 1.0 - y / H       # v: 0 feet .. 1 head
            a = 0.0
            head = math.hypot(u / 0.26, (v - 0.86) / 0.13)
            if head < 1:
                a = 1
            body_w = 0.30 + 0.12 * max(0.0, 0.62 - v) / 0.62     # raincoat flares
            if 0.08 < v < 0.75 and abs(u) < body_w:
                a = 1
            if v <= 0.12 and (abs(u - 0.1) < 0.08 or abs(u + 0.1) < 0.08):
                a = 1
            img.set_xel_a(x, y, 0.01, 0.01, 0.012, a * 0.92)
    t = Texture("girl")
    t.load(img)
    return t


class Hallucinations:
    def __init__(self, game):
        self.game = game
        self.active = None
        self.intensity = 0.0
        self.target = 0.0
        self.log: list[str] = []

    def girl_at_end_of_room(self, pos=(0.95, 13.1, 0.0), facing_h=-140):
        if self.active is not None:
            return
        cm = CardMaker("girl")
        cm.set_frame(-0.28, 0.28, 0, 1.18)
        n = self.game.level.rooms["R3"].node.attach_new_node(cm.generate())
        n.set_texture(_silhouette_tex())
        n.set_transparency(TransparencyAttrib.M_alpha)
        n.set_pos(*pos)
        n.set_billboard_axis()
        n.set_light_off(1)
        n.set_shader_off(1)
        self.active = dict(node=n, t=0.0, looked=0.0, pos=Point3(pos[0], pos[1], 0.7))
        self.target = 1.0
        g = self.game
        g.audio.duck_ambience(0.25, 0.8)
        g.audio.play("sfx_hallucination", 0.55)
        self.log.append("girl_start")

    def _end(self):
        a = self.active
        if a is None:
            return
        self.game.particles.moths(Point3(0.5, 13.3, 1.5), 9)
        a["node"].remove_node()
        self.active = None
        self.target = 0.0
        self.game.audio.duck_ambience(1.0, 0.25)
        self.log.append("girl_end")

    def update(self, dt):
        self.intensity += (self.target - self.intensity) * min(1.0, dt * 3.0)
        self.game.render.post.hallucination = self.intensity
        a = self.active
        if a is None:
            return
        a["t"] += dt
        cam = self.game.player.camera
        to = a["pos"] - cam.eye_pos()
        dist = to.length()
        to.normalize()
        direct = cam.forward().dot(to) > math.cos(math.radians(14))
        if direct:
            a["looked"] += dt
        if a["looked"] > 0.12 or a["t"] > 7.0 or dist < 3.0:
            self._end()
