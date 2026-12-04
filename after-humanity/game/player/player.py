"""Player aggregate: controller + camera + stats + flashlight + noise + combat actions."""
from __future__ import annotations

import math
import random

from panda3d.core import Point3, Vec3

from .. import config as C
from ..ai.perception import NOISE
from .camera import FPCamera
from .controller import CharacterController
from .flashlight import Flashlight
from .stats import Stats


class Player:
    SHOVE_COST = 32.0
    SHOVE_COOLDOWN = 1.1

    def __init__(self, game):
        self.game = game
        base = game.base
        self.controller = CharacterController(game.world, base.render)
        self.camera = FPCamera(base, game.settings)
        self.stats = Stats()
        self.flashlight = Flashlight(base, base.camera, game.settings.preset)
        self.enabled = False          # input locked during cinematics/menus
        self.sprinting = False
        self._step_acc = 0.0
        self._shove_cd = 0.0
        self.noise_listeners = []
        self.low_health_barked = False
        self.battery_barked = False
        self.speed = 0.0
        self.step_sound = "sfx_step_bare"      # Chapter 2 (streets): sfx_step_asphalt

    # ------------------------------------------------------------------ noise
    def emit_noise(self, kind: str, pos=None, loudness=None):
        p = Point3(pos) if pos is not None else Point3(self.controller.pos)
        self.game.emit_noise(p, loudness or NOISE.get(kind, 5.0), kind)

    # ------------------------------------------------------------------ combat
    def take_hit(self, dmg: float, from_pos: Point3):
        if self.stats.damage(dmg):
            self.game.interaction.cancel_hold()        # a hit breaks any hold-interaction
            self.camera.add_trauma(0.75)
            self.game.render.post.damage = 1.0
            self.game.audio.play("sfx_player_hit", 1.0)
            # knockback
            d = self.controller.pos - from_pos
            d.z = 0
            if d.length_squared() > 1e-6:
                d.normalize()
                self.controller.vel += Vec3(d.x, d.y, 0) * 3.2
            self.game.events.emit("player_hit", health=self.stats.health)
            if self.stats.dead:
                self.game.events.emit("player_died")

    def try_shove(self):
        if self._shove_cd > 0 or not self.stats.drain(self.SHOVE_COST):
            return False
        self._shove_cd = self.SHOVE_COOLDOWN
        self.camera.add_trauma(0.25)
        self.game.audio.play("sfx_shove", 0.9)
        self.emit_noise("shove")
        hit = False
        for enemy in self.game.enemies:
            to = enemy.pos - self.controller.pos
            to.z = 0
            if to.length() < 1.9:
                fwd = self.camera.forward()
                fwd.z = 0
                fwd.normalize()
                if fwd.dot(to.normalized()) > 0.55:
                    hit = enemy.shoved(self.controller.pos) or hit
        self.game.events.emit("player_shove", hit=hit)
        return hit

    def heal_with_bandage(self) -> bool:
        inv = self.game.inventory
        if not inv.has("bandage") or self.stats.health >= self.stats.MAX_HEALTH:
            return False
        inv.remove("bandage")
        self.stats.heal(40)
        self.game.audio.play("sfx_pickup", 0.7)
        self.game.hud.notify("Used bandage  (+40)")
        return True

    # ------------------------------------------------------------------ update
    def update(self, dt):
        inp = self.game.input
        ctl = self.controller
        self._shove_cd = max(0.0, self._shove_cd - dt)
        look = inp.look_delta() if self.enabled else (0.0, 0.0)
        mx, my = inp.move_axes() if self.enabled else (0.0, 0.0)
        wants_crouch = self.enabled and inp.held("crouch")
        ctl.set_crouch(wants_crouch)
        mag = math.hypot(mx, my)
        if mag > 1.0:
            mx, my = mx / mag, my / mag
        yaw = math.radians(self.camera.yaw)
        fwd = Vec3(-math.sin(yaw), math.cos(yaw), 0)
        right = Vec3(math.cos(yaw), math.sin(yaw), 0)
        wish = fwd * my + right * mx
        self.sprinting = (self.enabled and inp.held("sprint") and my > 0.3 and not ctl.crouching
                          and self.stats.can_sprint())
        if ctl.crouching:
            speed = C.CROUCH_SPEED
        elif self.sprinting:
            speed = C.SPRINT_SPEED
        else:
            speed = C.WALK_SPEED
        if my < -0.1:
            speed *= C.BACKPEDAL_FACTOR
        if self.stats.health < 30:
            speed *= 0.88                           # injured
        jump = self.enabled and inp.pressed("jump") and self.stats.stamina > 10
        if jump and ctl.on_ground and not ctl.crouching:
            self.stats.drain(10)
        ctl.landed_speed = 0.0
        ctl.update(dt, wish, speed, jump)
        hspeed = math.hypot(ctl.vel.x, ctl.vel.y)
        self.speed = hspeed
        self.stats.update(dt, self.sprinting and hspeed > C.WALK_SPEED * 0.8)
        if ctl.landed_speed > 3.0:
            self.emit_noise("land")
            self.game.audio.play("sfx_step_bare_2", 0.9, rate=0.8)
        self.camera.update(dt, ctl.pos, look, hspeed, ctl.on_ground, ctl.crouching, ctl.last_step_up,
                           ctl.landed_speed, mx, self.sprinting)
        # footsteps + noise
        if ctl.on_ground and hspeed > 0.3:
            stride = 0.55 if ctl.crouching else (0.95 if self.sprinting else 0.72)
            self._step_acc += hspeed * dt
            if self._step_acc >= stride:
                self._step_acc = 0.0
                vol = 0.25 if ctl.crouching else (0.95 if self.sprinting else 0.55)
                self.game.audio.play(f"{self.step_sound}_{random.randint(1, 4)}", vol,
                                     rate=random.uniform(0.92, 1.08))
                self.emit_noise("crouch" if ctl.crouching else ("sprint" if self.sprinting else "walk"))
        self.flashlight.update(dt)
        if self.enabled:
            if inp.pressed("flashlight") and self.flashlight.owned:
                if self.flashlight.toggle():
                    self.game.audio.play("sfx_flashlight", 0.8)
            if inp.pressed("shove"):
                self.try_shove()
            if inp.pressed("heal"):
                self.heal_with_bandage()
        # diegetic health feedback
        hp = self.stats.health
        low = max(0.0, min(1.0, (45.0 - hp) / 35.0))
        self.game.render.post.low_health = low
        if low > 0.3:
            self.game.audio.layer("heartbeat_low", "sfx_heartbeat", 0.4 + 0.5 * low, fade=1.0)
            if not self.low_health_barked:
                self.low_health_barked = True
                self.game.dialogue.say("d_breathe")
        else:
            self.game.audio.layer_stop("heartbeat_low", 2.0)
        if self.flashlight.on and self.flashlight.battery < 12 and not self.battery_barked:
            self.battery_barked = True
            self.game.dialogue.say("d_battery")
