"""Kinematic first-person character controller built on Bullet sweep tests.

- capsule collide-and-slide (3 iterations) against static geometry and doors
- step-up / step-down for stairs (STEP_HEIGHT), slope limit
- gravity, jumping, coyote time
- crouch with headroom check
- a door panel never ends up inside the player: doors stop short of the capsule (world/doors.py), and if the
  player is ever inside a panel anyway (e.g. a checkpoint restores a door angle) the controller steps out,
  with a sweep against the walls so it can never be pushed through one
Positions are the *feet* position (capsule bottom) in world space.
"""
from __future__ import annotations

from panda3d.bullet import BulletCapsuleShape, BulletGhostNode, ZUp
from panda3d.core import BitMask32, TransformState, Vec3, Point3

from .. import config as C

SKIN = 0.012
MAX_SLOPE_Z = 0.68          # min ground normal z (≈47°)


class CharacterController:
    def __init__(self, world, render, radius=C.PLAYER_RADIUS):
        self.world = world
        self.radius = radius
        self.height = C.PLAYER_HEIGHT_STAND
        self.crouching = False
        self.pos = Point3(0, 0, 0)
        self.vel = Vec3(0, 0, 0)
        self.on_ground = False
        self._coyote = 0.0
        self.mask = BitMask32.bit(C.BIT_WORLD) | BitMask32.bit(C.BIT_DOOR)
        self.world_mask = BitMask32.bit(C.BIT_WORLD)
        self.doors = None           # DoorSystem, set by the game once the level is loaded
        self._shapes = {h: BulletCapsuleShape(radius, h - 2 * radius, ZUp)
                        for h in (C.PLAYER_HEIGHT_STAND, C.PLAYER_HEIGHT_CROUCH)}
        self.ghost = BulletGhostNode("player_ghost")
        self.ghost.add_shape(self._shapes[C.PLAYER_HEIGHT_STAND])
        self.ghost.set_into_collide_mask(BitMask32.bit(C.BIT_PLAYER))
        self.ghost_np = render.attach_new_node(self.ghost)
        world.attach_ghost(self.ghost)
        self.last_step_up = 0.0     # for camera smoothing
        self.landed_speed = 0.0     # impact speed of the last landing
        self.distance_walked = 0.0

    # ------------------------------------------------------------ helpers
    @property
    def shape(self):
        return self._shapes[self.height]

    def _center(self, feet: Point3) -> Point3:
        return Point3(feet.x, feet.y, feet.z + self.height * 0.5)

    def _sweep(self, a: Point3, b: Point3, mask=None):
        if (b - a).length_squared() < 1e-12:
            return None
        r = self.world.sweep_test_closest(self.shape, TransformState.make_pos(self._center(a)),
                                          TransformState.make_pos(self._center(b)),
                                          self.mask if mask is None else mask, 0.0)
        return r if r.has_hit() else None

    def teleport(self, feet: Point3) -> None:
        self.pos = Point3(feet)
        self.vel = Vec3(0, 0, 0)
        self.ghost_np.set_pos(self._center(self.pos))

    # ------------------------------------------------------------ movement
    def _slide(self, start: Point3, delta: Vec3, horizontal: bool, mask=None) -> Point3:
        pos = Point3(start)
        for _ in range(4):
            if delta.length_squared() < 1e-10:
                break
            hit = self._sweep(pos, pos + delta, mask)
            if hit is None:
                pos += delta
                break
            f = hit.get_hit_fraction()
            dist = delta.length()
            move = max(0.0, f * dist - SKIN)
            d = Vec3(delta)
            d.normalize()
            pos += d * move
            n = Vec3(hit.get_hit_normal())
            if horizontal and n.z < MAX_SLOPE_Z:
                n.z = 0.0                    # walls never push us up
                if n.length_squared() < 1e-8:
                    break
                n.normalize()
            rem = delta * (1.0 - f)
            delta = rem - n * rem.dot(n)
            if horizontal:
                delta.z = 0.0
        return pos

    def _is_ground(self, hit, pos: Point3) -> bool:
        """Walkable normal, or an edge contact directly under the capsule (standing on a lip)."""
        n = hit.get_hit_normal()
        if n.z >= MAX_SLOPE_Z:
            return True
        hp = hit.get_hit_pos()
        horiz = Vec3(hp.x - pos.x, hp.y - pos.y, 0).length()
        return n.z > 0.2 and horiz < self.radius * 0.85 and hp.z < pos.z + self.radius * 0.6

    def _ground_probe(self, pos: Point3, depth: float):
        hit = self._sweep(pos + Vec3(0, 0, SKIN * 2), pos - Vec3(0, 0, depth))
        if hit is not None and self._is_ground(hit, pos - Vec3(0, 0, depth * hit.get_hit_fraction())):
            return hit
        return None

    def set_crouch(self, want: bool) -> None:
        if want == self.crouching:
            return
        if not want:
            # standing up needs headroom: sweep the crouched capsule up to standing height
            top = Point3(self.pos.x, self.pos.y,
                         self.pos.z + C.PLAYER_HEIGHT_STAND - C.PLAYER_HEIGHT_CROUCH * 0.5)
            hit = self.world.sweep_test_closest(
                self._shapes[C.PLAYER_HEIGHT_CROUCH], TransformState.make_pos(self._center(self.pos)),
                TransformState.make_pos(top), self.mask, 0.0)
            if hit.has_hit():
                return
        self.crouching = want
        self.height = C.PLAYER_HEIGHT_CROUCH if want else C.PLAYER_HEIGHT_STAND

    def update(self, dt: float, wish: Vec3, speed: float, jump: bool) -> None:
        """wish: desired horizontal direction (world, length <= 1)."""
        dt = min(dt, 0.05)
        target = Vec3(wish.x, wish.y, 0) * speed
        cur = Vec3(self.vel.x, self.vel.y, 0)
        accel = (C.GROUND_ACCEL if target.length_squared() > 1e-4 else C.GROUND_DECEL) if self.on_ground else C.AIR_ACCEL
        diff = target - cur
        step = accel * dt
        if diff.length() <= step:
            cur = target
        else:
            diff.normalize()
            cur += diff * step
        self.vel.x, self.vel.y = cur.x, cur.y

        # jump / gravity
        jumped = False
        if jump and (self.on_ground or self._coyote > 0.0) and not self.crouching:
            self.vel.z = C.JUMP_SPEED
            self.on_ground = False
            self._coyote = 0.0
            jumped = True
        if not self.on_ground:
            self.vel.z = max(self.vel.z - C.GRAVITY * dt, -25.0)

        start = Point3(self.pos)
        horiz = Vec3(self.vel.x * dt, self.vel.y * dt, 0)
        self.last_step_up = 0.0
        if horiz.length_squared() > 1e-10:
            plain = self._slide(start, horiz, True)
            if self.on_ground:
                # step: up, across, down
                up_hit = self._sweep(start, start + Vec3(0, 0, C.STEP_HEIGHT))
                up_amt = C.STEP_HEIGHT if up_hit is None else max(0.0, up_hit.get_hit_fraction() * C.STEP_HEIGHT - SKIN)
                raised = start + Vec3(0, 0, up_amt)
                across = self._slide(raised, horiz, True)
                down = self._sweep(across, across - Vec3(0, 0, up_amt + 0.05))
                stepped = None
                if down is not None and self._is_ground(down, across - Vec3(0, 0, (up_amt + 0.05) * down.get_hit_fraction())):
                    stepped = Point3(across.x, across.y,
                                     across.z - max(0.0, down.get_hit_fraction() * (up_amt + 0.05) - SKIN))
                d_plain = (Vec3(plain - start)).length()
                if stepped is not None and (Vec3(stepped.x - start.x, stepped.y - start.y, 0).length() > d_plain + 0.002):
                    self.last_step_up = stepped.z - start.z
                    self.pos = stepped
                else:
                    self.pos = plain
            else:
                self.pos = plain
        moved = Vec3(self.pos.x - start.x, self.pos.y - start.y, 0).length()
        if self.on_ground:
            self.distance_walked += moved
        # re-derive horizontal velocity from actual motion (stops pushing into walls)
        if dt > 0 and horiz.length_squared() > 1e-10:
            actual = Vec3(self.pos.x - start.x, self.pos.y - start.y, 0) / dt
            if actual.length() < cur.length():
                self.vel.x, self.vel.y = actual.x, actual.y

        # vertical
        was_ground = self.on_ground
        if not self.on_ground or jumped:
            vz = Vec3(0, 0, self.vel.z * dt)
            hit = self._sweep(self.pos, self.pos + vz)
            if hit is None:
                self.pos += vz
            else:
                f = hit.get_hit_fraction()
                self.pos += vz * max(0.0, f - SKIN / max(abs(vz.z), 1e-6))
                if self.vel.z < 0 and self._is_ground(hit, self.pos):
                    self.landed_speed = -self.vel.z
                    self.on_ground = True
                    self.vel.z = 0.0
                elif self.vel.z > 0:
                    self.vel.z = 0.0          # bumped head
                elif hit.get_hit_normal().z > 0.05:
                    self.vel.z = 0.0          # resting on a steep edge: don't accumulate gravity
        else:
            # stick to the ground when walking down steps / slopes
            g = self._ground_probe(self.pos, C.STEP_HEIGHT + 0.05)
            if g is not None:
                drop = max(0.0, g.get_hit_fraction() * (C.STEP_HEIGHT + 0.05 + SKIN * 2) - SKIN * 3)
                if drop > 0.002:
                    self.last_step_up = -drop
                self.pos.z -= drop
                self.vel.z = 0.0
            else:
                self.on_ground = False
                self._coyote = 0.12
        if not self.on_ground:
            self._coyote = max(0.0, self._coyote - dt)
            if self.vel.z <= 0 and self._ground_probe(self.pos, 0.04) is not None:
                if not was_ground:
                    self.landed_speed = -self.vel.z
                self.on_ground = True
                self.vel.z = 0.0
        self._depenetrate()
        self.ghost_np.set_pos(self._center(self.pos))

    def _depenetrate(self) -> None:
        """Step out of any door panel the capsule is inside.  The move is a slide against the walls only (the
        panel itself is excluded, we are inside it), so it stops at a wall instead of passing through it.
        (The earlier version ran a filtered Bullet contact test whose masks never matched, so it never acted.)"""
        # keep the ghost (what enemies see and hit) at the current stance height, as before
        self.ghost_np.set_pos(self._center(self.pos))
        self.ghost.remove_shape(self.ghost.get_shape(0))
        self.ghost.add_shape(self.shape)
        if self.doors is None:
            return
        push = self.doors.push_out(self.pos, self.radius + SKIN, self.height)
        if push.length_squared() < 1e-10:
            return
        if push.length() > 0.25:
            push.normalize()
            push *= 0.25
        self.pos = self._slide(self.pos, push, True, self.world_mask)
