"""First-person camera rig: mouse look, head bob, crouch/step smoothing, landing dip, trauma shake."""
from __future__ import annotations

import math
import random

from panda3d.core import NodePath, Point3, Vec3

from .. import config as C


class FPCamera:
    def __init__(self, base, settings):
        self.base = base
        self.settings = settings
        self.root = base.render.attach_new_node("cam_root")     # at feet, yaw only
        self.head = self.root.attach_new_node("cam_head")       # eye height, pitch/roll/bob
        self.yaw = 0.0
        self.pitch = 0.0
        self.eye = C.EYE_STAND
        self._step_offset = 0.0
        self._bob_phase = 0.0
        self._bob_amount = 0.0
        self._land = 0.0
        self._land_v = 0.0
        self.trauma = 0.0
        self._t = 0.0
        self._roll = 0.0
        self.fov_bonus = 0.0
        self.locked = False          # cinematic control
        self.near_far = (0.05, 120.0)    # Chapter 2 (outdoors) widens the far plane
        base.camera.reparent_to(self.head)
        base.camera.set_pos(0, 0, 0)
        base.camera.set_hpr(0, 0, 0)
        self.apply_fov()

    def apply_fov(self):
        self.base.camLens.set_fov(self.settings.fov + self.fov_bonus)
        self.base.camLens.set_near_far(*self.near_far)

    def add_trauma(self, amount: float) -> None:
        self.trauma = min(1.0, self.trauma + amount)

    def set_view(self, yaw: float, pitch: float) -> None:
        self.yaw, self.pitch = yaw, pitch

    def forward(self) -> Vec3:
        return self.base.camera.get_quat(self.base.render).get_forward()

    def eye_pos(self) -> Point3:
        return self.base.camera.get_pos(self.base.render)

    def update(self, dt, feet: Point3, look, speed: float, on_ground: bool, crouching: bool,
               step_up: float, landed: float, strafe: float, sprinting: bool) -> None:
        self._t += dt
        if not self.locked:
            self.yaw += look[0]
            self.pitch = max(-86.0, min(86.0, self.pitch + look[1]))
        # crouch height + step smoothing (absorb the instant controller step)
        target_eye = C.EYE_CROUCH if crouching else C.EYE_STAND
        self.eye += (target_eye - self.eye) * min(1.0, dt * 9.0)
        if abs(step_up) > 1e-4:
            self._step_offset -= step_up
        self._step_offset *= math.exp(-dt * 14.0)
        # head bob driven by ground speed
        hb = self.settings.head_bob
        moving = on_ground and speed > 0.25
        self._bob_amount += ((min(speed / C.SPRINT_SPEED, 1.0) if moving else 0.0) - self._bob_amount) * min(1.0, dt * 6.0)
        freq = 1.75 + 0.55 * min(speed / C.SPRINT_SPEED, 1.0)
        self._bob_phase += dt * freq * 2 * math.pi * (1 if moving else 0.4)
        amp = self._bob_amount * hb * (0.6 if crouching else 1.0)
        bob_z = math.sin(self._bob_phase * 2) * 0.032 * amp
        bob_x = math.sin(self._bob_phase) * 0.022 * amp
        bob_roll = math.sin(self._bob_phase) * 0.5 * amp
        # idle breathing sway
        breath = math.sin(self._t * 1.4) * 0.006 * (1.0 - self._bob_amount)
        # landing dip (critically damped spring)
        if landed > 1.5:
            self._land_v -= min(landed, 9.0) * 0.045
        acc = -self._land * 90.0 - self._land_v * 18.0
        self._land_v += acc * dt
        self._land += self._land_v * dt
        # strafe lean
        self._roll += ((-strafe * 1.2 * hb) - self._roll) * min(1.0, dt * 6.0)
        # trauma shake (squared falloff)
        sh = self.trauma * self.trauma
        self.trauma = max(0.0, self.trauma - dt * 0.9)
        n = lambda s: math.sin(self._t * s) * math.cos(self._t * s * 0.73)  # noqa: E731
        shake_h, shake_p, shake_r = 4.0 * sh * n(31.0), 3.0 * sh * n(27.0), 3.0 * sh * n(23.0)
        # sprint fov
        tgt = 4.0 if sprinting and speed > C.WALK_SPEED + 0.3 else 0.0
        if abs(tgt - self.fov_bonus) > 0.01:
            self.fov_bonus += (tgt - self.fov_bonus) * min(1.0, dt * 4.0)
            self.apply_fov()
        if self.locked:
            return
        self.root.set_pos(feet)
        self.root.set_h(self.yaw)
        self.head.set_pos(bob_x, 0, self.eye + self._step_offset + bob_z + breath + self._land)
        self.head.set_hpr(shake_h, self.pitch + shake_p, self._roll + bob_roll + shake_r)
