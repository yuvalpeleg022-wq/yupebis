"""Flashlight: shadow-casting spotlight with lag, battery drain and dying flicker."""
from __future__ import annotations

import random

from panda3d.core import PerspectiveLens, Spotlight, Vec3


class Flashlight:
    DRAIN_PER_SEC = 0.42           # % per second  (~4 minutes per full battery)
    LOW = 15.0

    def __init__(self, base, camera_np, preset):
        self.base = base
        self.owned = False
        self.on = False
        self.battery = 100.0
        self.light = Spotlight("flashlight")
        lens = PerspectiveLens()
        lens.set_fov(52)
        lens.set_near_far(0.05, 26.0)
        self.light.set_lens(lens)
        self.light.set_exponent(18.0)
        # gentler than inverse-square so nearby surfaces don't blow out
        self.light.set_attenuation((1.0, 0.35, 0.11))
        self.base_color = Vec3(1.0, 0.95, 0.86) * 4.2
        if preset["shadows"]:
            self.light.set_shadow_caster(True, preset["shadow_size"], preset["shadow_size"])
        # the beam hangs from a pivot that lags behind the view slightly (held in hand)
        self.pivot = base.render.attach_new_node("flash_pivot")
        self.np = self.pivot.attach_new_node(self.light)
        self.np.set_pos(0.18, 0.05, -0.16)
        self.camera_np = camera_np
        self._flicker = 1.0
        self._flicker_t = 0.0
        self.intensity = 0.0

    def toggle(self) -> bool:
        if not self.owned:
            return False
        if not self.on and self.battery <= 0.0:
            return False
        self.on = not self.on
        if self.on:
            self.base.render.set_light(self.np)
        else:
            self.base.render.clear_light(self.np)
        return True

    def recharge(self, amount: float) -> None:
        self.battery = min(100.0, self.battery + amount)

    def beam_strength(self) -> float:
        """0..1 how much light the beam is putting out (used by AI perception)."""
        return self.intensity if self.on else 0.0

    def update(self, dt: float) -> None:
        cam = self.camera_np
        self.pivot.set_pos(cam.get_pos(self.base.render))
        target = cam.get_quat(self.base.render)
        cur = self.pivot.get_quat(self.base.render)
        t = min(1.0, dt * 14.0)
        q = cur + (target - cur) * t if (cur.dot(target) >= 0) else cur + (-target - cur) * t
        q.normalize()
        self.pivot.set_quat(self.base.render, q)
        if not self.on:
            self.intensity = 0.0
            return
        self.battery = max(0.0, self.battery - self.DRAIN_PER_SEC * dt)
        level = 1.0
        if self.battery < self.LOW:
            level = 0.35 + 0.65 * (self.battery / self.LOW)
            self._flicker_t -= dt
            if self._flicker_t <= 0:
                self._flicker = random.choice([1.0, 1.0, 0.6, 0.15, 1.0, 0.0])
                self._flicker_t = random.uniform(0.04, 0.35)
        else:
            self._flicker = 1.0
        if self.battery <= 0.0:
            self.toggle()
            return
        self.intensity = level * self._flicker
        c = self.base_color * self.intensity
        self.light.set_color((c.x, c.y, c.z, 1.0))
