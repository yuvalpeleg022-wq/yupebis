"""Hinged doors with locks, kinematic collision and AI interaction."""
from __future__ import annotations

import math

from panda3d.bullet import BulletBoxShape, BulletRigidBodyNode
from panda3d.core import BitMask32, Point3, Vec3

from .. import config as C

PANEL = {"standard": "door_standard", "metal": "door_metal", "quarantine": "door_quarantine",
         "heavy": "door_heavy"}


class Door:
    OPEN_ANGLE = 100.0

    def __init__(self, level, world, d: dict):
        self.data = d
        self.id = d["id"]
        self.lock = d["lock"]                 # none | jammed | power | card | exit | surface
        self.unlocked = self.lock == "none"
        self.rooms = d["rooms"]
        x, y = d["pos"]
        self.width = d["width"]
        self.base_z = d.get("base_z", 0.0)
        self.wall = d["wall"]
        self.swing = d.get("swing", 1)
        self.angle = float(d.get("open_deg", 0))
        self.target = self.angle
        self.speed = 140.0                    # deg/s
        self.center = Point3(x, y, self.base_z + 1.05)
        self.world = world
        root = level.shared.attach_new_node(f"door_{self.id}")
        # hinge on the low-coordinate side of the opening
        if self.wall == "x":
            root.set_pos(x - self.width / 2, y, self.base_z)
            self.base_h = 0.0
        else:
            root.set_pos(x, y - self.width / 2, self.base_z)
            self.base_h = 90.0
        self.root = root
        self.hinge = root.attach_new_node("hinge")
        src = level.custom_prop(PANEL.get(d["kind"], "door_standard"))
        if src is not None:
            panel = src.copy_to(self.hinge)
            panel.set_pos(0, 0, 0)
            panel.set_hpr(0, 0, 0)
            panel.set_sx(self.width / 1.0 - 0.01)
        # kinematic collision box (follows the panel)
        self.body = BulletRigidBodyNode(f"doorbody_{self.id}")
        self.body.add_shape(BulletBoxShape(Vec3(self.width / 2, 0.04, 1.05)))
        self.body.set_kinematic(True)
        self.body.set_into_collide_mask(BitMask32.bit(C.BIT_DOOR))
        self.body_np = self.hinge.attach_new_node(self.body)
        self.body_np.set_pos(self.width / 2, 0, 1.05)
        world.attach_rigid_body(self.body)
        self.slam = False
        self.ai_pushing = 0.0
        self._apply()

    @property
    def is_open(self) -> bool:
        return abs(self.angle) > 35.0

    @property
    def passable_for_ai(self) -> bool:
        return self.unlocked

    def handle_pos(self) -> Point3:
        return Point3(self.center)

    def open(self, fast=False, from_pos=None):
        """Doors are pushed open away from whoever opens them."""
        sign = self.swing
        if from_pos is not None:
            if self.wall == "x":      # wall runs along X; +angle swings the panel toward +Y
                sign = 1 if from_pos.y < self.center.y else -1
            else:                     # wall runs along Y; +angle swings the panel toward -X
                sign = 1 if from_pos.x > self.center.x else -1
        self.target = self.OPEN_ANGLE * sign
        self.speed = 260.0 if fast else 140.0

    def close(self, slam=False):
        self.target = 0.0
        self.speed = 320.0 if slam else 150.0
        self.slam = slam

    def toggle(self, from_pos=None):
        if abs(self.target) >= self.OPEN_ANGLE - 1.0:
            self.close()
        else:
            self.open(from_pos=from_pos)      # closed or ajar -> fully open, away from the user

    def _apply(self):
        self.hinge.set_h(self.base_h + self.angle)

    def update(self, dt) -> str | None:
        """Returns an event string ('opened'/'closed') when motion finishes."""
        if self.angle == self.target:
            return None
        step = self.speed * dt
        if abs(self.target - self.angle) <= step:
            self.angle = self.target
            self._apply()
            return "closed" if self.angle == 0.0 else "opened"
        self.angle += step if self.target > self.angle else -step
        self._apply()
        return None


class DoorSystem:
    def __init__(self, level, world):
        self.doors = {d["id"]: Door(level, world, d) for d in level.data["doors"]}

    def get(self, did) -> Door:
        return self.doors[did]

    def nearest(self, p: Point3, maxd=2.0):
        best, bd = None, maxd
        for d in self.doors.values():
            dist = (d.center - p).length()
            if dist < bd:
                best, bd = d, dist
        return best

    def update(self, dt):
        events = []
        for d in self.doors.values():
            ev = d.update(dt)
            if ev:
                events.append((d, ev))
        return events
