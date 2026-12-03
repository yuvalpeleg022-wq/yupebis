"""Hinged doors with locks, kinematic collision and AI interaction.

A moving door never swings into the player: before each step the panel is tested against the player's capsule
and the step is shortened (or skipped) so the panel stops just short of it; it carries on once the player has
moved (Category 1 closure fix).  ``push_out`` gives the controller the way out if the player is ever inside a
panel (for example after a checkpoint restores a door angle)."""
from __future__ import annotations

import math

from panda3d.bullet import BulletBoxShape, BulletRigidBodyNode
from panda3d.core import BitMask32, Point3, Vec3

from .. import config as C

PANEL = {"standard": "door_standard", "metal": "door_metal", "quarantine": "door_quarantine",
         "heavy": "door_heavy"}


PANEL_HALF_T = 0.04          # half thickness of the collision box
PANEL_HEIGHT = 2.1
STOP_MARGIN = 0.024          # gap left between a stopped panel and the player's capsule


def _rect_offset(px, py, cx, cy, ux, uy, hx, hy):
    """Offset (dx, dy) from the nearest point of a rectangle (centre, unit axis u, half extents along u and
    its normal) to a point; (0, 0) when the point is inside, together with the local coordinates."""
    dx, dy = px - cx, py - cy
    a, b = dx * ux + dy * uy, -dx * uy + dy * ux
    ca, cb = max(-hx, min(hx, a)), max(-hy, min(hy, b))
    la, lb = a - ca, b - cb
    return la * ux - lb * uy, la * uy + lb * ux, a, b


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
        self.blocked = False                  # stopped by the player this frame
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

    # ------------------------------------------------------------ panel geometry
    def panel_rect(self, angle: float | None = None):
        """The collision box seen from above at `angle`: centre, unit axis along the panel, half extents."""
        h = math.radians(self.base_h + (self.angle if angle is None else angle))
        ux, uy = math.cos(h), math.sin(h)
        hx, hy = self.root.get_x(), self.root.get_y()
        return (hx + ux * self.width / 2, hy + uy * self.width / 2, ux, uy, self.width / 2, PANEL_HALF_T)

    def overlap(self, feet: Point3, radius: float, height: float, angle: float | None = None) -> float:
        """How deep (m) a vertical capsule standing at `feet` reaches into the panel; 0 when clear."""
        if feet.z >= self.base_z + PANEL_HEIGHT or feet.z + height <= self.base_z:
            return 0.0
        dx, dy, _, _ = _rect_offset(feet.x, feet.y, *self.panel_rect(angle))
        return max(0.0, radius - math.hypot(dx, dy))

    def push_out(self, feet: Point3, radius: float, height: float) -> Vec3:
        """Horizontal move that takes a capsule out of the panel (zero when it is clear)."""
        if feet.z >= self.base_z + PANEL_HEIGHT or feet.z + height <= self.base_z:
            return Vec3(0, 0, 0)
        cx, cy, ux, uy, hx, hy = self.panel_rect()
        dx, dy, a, b = _rect_offset(feet.x, feet.y, cx, cy, ux, uy, hx, hy)
        d = math.hypot(dx, dy)
        if d >= radius:
            return Vec3(0, 0, 0)
        if d > 1e-6:
            return Vec3(dx / d, dy / d, 0) * (radius - d)
        # centre inside the box: leave through the nearer face of the panel
        side = 1.0 if b >= 0 else -1.0
        nx, ny = -uy * side, ux * side
        return Vec3(nx, ny, 0) * (radius + hy - abs(b))

    # ------------------------------------------------------------ motion
    def update(self, dt, blocker=None) -> str | None:
        """Returns an event string ('opened'/'closed') when motion finishes.

        blocker: (feet, radius, height) of the player's capsule.  A step that would push the panel further into
        the capsule is shortened to where the panel just clears it; the door waits there (``blocked``) and moves
        on when the player is out of the way.  A step that moves the panel away from the player is never held."""
        self.blocked = False
        if self.angle == self.target:
            return None
        step = self.speed * dt
        new = self.target if abs(self.target - self.angle) <= step else \
            self.angle + (step if self.target > self.angle else -step)
        if blocker is not None:
            feet, radius, height = blocker
            r = radius + STOP_MARGIN
            now = self.overlap(feet, r, height)
            if self.overlap(feet, r, height, new) > now + 1e-6:
                lo, hi = 0.0, 1.0               # largest fraction of the step that does not reach further in
                for _ in range(8):
                    mid = (lo + hi) / 2
                    if self.overlap(feet, r, height, self.angle + (new - self.angle) * mid) > now + 1e-6:
                        hi = mid
                    else:
                        lo = mid
                self.angle += (new - self.angle) * lo
                self._apply()
                self.blocked = True
                return None
        self.angle = new
        self._apply()
        if self.angle == self.target:
            return "closed" if self.angle == 0.0 else "opened"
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

    def update(self, dt, blocker=None):
        """blocker: (feet, radius, height) of the player's capsule; doors stop short of it."""
        events = []
        for d in self.doors.values():
            ev = d.update(dt, blocker)
            if ev:
                events.append((d, ev))
        return events

    def push_out(self, feet: Point3, radius: float, height: float) -> Vec3:
        """Sum of the moves that take a capsule out of every door panel it is inside."""
        push = Vec3(0, 0, 0)
        for d in self.doors.values():
            push += d.push_out(feet, radius, height)
        return push
