"""Interaction targeting: picks the best interactable/door in view, shows prompts, handles holds."""
from __future__ import annotations

from panda3d.core import BitMask32, Point3, Vec3

from .. import config as C


class Target:
    def __init__(self, kind, ident, pos, prompt, hold=0.0, data=None):
        self.kind, self.id, self.pos, self.prompt, self.hold, self.data = kind, ident, pos, prompt, hold, data or {}


class InteractionSystem:
    MAX_DIST = 2.1

    def __init__(self, game):
        self.game = game
        self.items = {d["id"]: dict(d, used=False, enabled=True) for d in game.level.data["interactables"]}
        self.current: Target | None = None
        self.hold_t = 0.0
        self.mask = BitMask32.bit(C.BIT_WORLD) | BitMask32.bit(C.BIT_DOOR)

    def disable(self, iid):
        if iid in self.items:
            self.items[iid]["enabled"] = False

    def _visible(self, eye: Point3, p: Point3, mask=None) -> bool:
        """Line of sight to an interactable.  Objects often sit on/inside a coarse furniture
        collider, so anything blocking within the last 0.6 m before the target is ignored."""
        r = self.game.world.ray_test_closest(eye, p, mask if mask is not None else self.mask)
        if not r.has_hit():
            return True
        dist = (p - eye).length()
        return r.get_hit_fraction() * dist >= dist - 0.6

    def candidates(self):
        g = self.game
        for d in self.items.values():
            if d["enabled"]:
                prompt = g.director.prompt_for(d)
                if prompt:
                    yield Target("item", d["id"], Point3(*d["pos"]), prompt, d.get("hold", 0.0), d)
        for door in g.doors.doors.values():
            prompt, hold = g.director.door_prompt(door)
            if prompt:
                yield Target("door", door.id, door.handle_pos(), prompt, hold, {"door": door})

    def update(self, dt):
        g = self.game
        cam = g.player.camera
        eye = cam.eye_pos()
        fwd = cam.forward()
        best, best_score = None, -1.0
        for t in self.candidates():
            to = t.pos - eye
            dist = to.length()
            maxd = t.data.get("radius", self.MAX_DIST) if t.kind == "item" else 1.9
            if dist > max(maxd, 0.6):
                continue
            to.normalize()
            dot = fwd.dot(to)
            if dot < 0.80:
                continue
            score = dot * 2.0 - dist * 0.35
            vis_mask = BitMask32.bit(C.BIT_WORLD) if t.kind == "door" else None
            if score > best_score and self._visible(eye, t.pos, vis_mask):
                best, best_score = t, score
        if best is None or self.current is None or best.id != self.current.id:
            self.hold_t = 0.0
        self.current = best
        inp = g.input
        if best is None or not g.player.enabled:
            g.hud.set_prompt(None)
            return
        self._hold_block = max(0.0, getattr(self, "_hold_block", 0.0) - dt)
        if best.hold > 0:
            if inp.held("interact") and self._hold_block <= 0.0:
                if self.hold_t == 0.0:
                    g.director.on_hold_start(best)
                self.hold_t += dt
                g.hud.set_prompt(best.prompt, progress=min(1.0, self.hold_t / best.hold))
                if self.hold_t >= best.hold:
                    self.hold_t = 0.0
                    g.director.on_interact(best)
            else:
                if self.hold_t > 0:
                    g.director.on_hold_cancel(best)
                self.hold_t = 0.0
                g.hud.set_prompt(f"[Hold E]  {best.prompt}")
        else:
            g.hud.set_prompt(f"[E]  {best.prompt}")
            if inp.pressed("interact"):
                g.director.on_interact(best)

    def cancel_hold(self):
        if self.hold_t > 0 and self.current is not None:
            self.game.director.on_hold_cancel(self.current)
        self.hold_t = 0.0
        self._hold_block = 0.4          # must re-press after an interruption
