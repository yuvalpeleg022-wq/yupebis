"""Chapter 1 — THE AWAKENING: narrative/gameplay director.

Owns objectives, story flags, interaction rules, the power puzzle, the
Okafor encounter beats, triggers, the ambient horror director and checkpoint
state.  Pure scripting on top of the engine systems.
"""
from __future__ import annotations

import math
import random

from panda3d.core import CardMaker, Point3, Vec3

from ..ai.perception import NOISE

OBJ = {
    "start": "Find a way out.",
    "explore": "Explore the facility. Find a way to the surface.",
    "power": "Restore emergency power.",
    "keycard": "Use the keycard to enter the generator room.",
    "exit": "Find the emergency exit.",
    "escape": "Escape.",
    "surface": "Get to the surface.",
}

PICKUP_PROP = {"flashlight": "vintage_flashlight", "battery": "battery", "bandage": "bandage", "keycard": "keycard"}


class Director:
    def __init__(self, game):
        self.game = game
        self.flags: dict = {}
        self.objective = OBJ["start"]
        self.breakers = [True, False, False, False]          # MAIN, A, B, C
        self.triggers = {t["id"]: dict(t, fired=False, inside=False) for t in game.level.data["triggers"]}
        self.docs = game.level.data["documents"]
        self.rng = random.Random(11)
        self.ambient_t = 40.0
        self.recorder_node = None
        self.recorder_led = None
        self.levers = []
        self.tv_snd = None
        self._setup_props()

    # ------------------------------------------------------------------ setup
    def _setup_props(self):
        lv = self.game.level
        rec = lv.named_props.get("portable_cassette_player", [])
        if rec:
            self.recorder_node = rec[0].attach_new_node("rec_src")
            self.recorder_node.set_z(0.05)
            cm = CardMaker("led")
            cm.set_frame(-0.006, 0.006, -0.006, 0.006)
            led = rec[0].attach_new_node(cm.generate())
            led.set_pos(0.04, -0.05, 0.08)
            led.set_billboard_point_eye()
            led.set_color(6, 0.2, 0.1, 1)
            led.set_light_off(1)
            led.set_shader_off(1)
            led.hide()
            self.recorder_led = led
        # breaker levers on the panel face
        panel = lv.named_props.get("breaker_panel", [])
        src = lv.custom_prop("lever")
        if panel and src is not None:
            for i in range(4):
                n = panel[0].attach_new_node(f"lever_{i}")
                src.copy_to(n)
                n.set_pos(-0.45 + i * 0.3, 0.13, 0.6)
                self.levers.append(n)
        self._update_levers()

    def _update_levers(self):
        for i, n in enumerate(self.levers):
            n.set_p(55 if self.breakers[i] else -55)

    # ------------------------------------------------------------------ helpers
    def set_objective(self, key):
        self.objective = OBJ[key]
        self.flags["objective_key"] = key
        self.game.hud.set_objective(self.objective)
        self.game.events.emit("objective", key=key, text=self.objective)

    def later(self, seconds, fn, name="director"):
        def _run(task):
            fn()
            return None          # tasks must not return values (would be read as a status)
        self.game.base.taskMgr.do_method_later(seconds, _run, name)

    def bark(self, line, delay=0.0):
        if delay:
            self.later(delay, lambda: self.game.dialogue.say(line))
        else:
            self.game.dialogue.say(line)

    def _hide_prop_near(self, model, pos, maxd=1.2):
        best, bd = None, maxd
        for n in self.game.level.named_props.get(model, []):
            d = (n.get_pos(self.game.base.render) - Point3(*pos)).length()
            if d < bd:
                best, bd = n, d
        if best is not None:
            best.hide()

    # ------------------------------------------------------------------ prompts
    def prompt_for(self, it: dict):
        if it.get("used") and it["kind"] in ("pickup", "examine_once"):
            return None
        k = it["kind"]
        if k == "breaker":
            return "Use breaker panel"
        if k == "generator":
            return "Generator running" if self.flags.get("generator_running") else "Pull start lever"
        return it["prompt"]

    def door_prompt(self, door):
        L = door.lock
        if L == "jammed":
            return "Try door", 0.0
        if L == "power" and not door.unlocked:
            return "Door — magnetic lock", 0.0
        if L == "card" and not door.unlocked:
            return ("Swipe keycard" if self.game.inventory.has("keycard") else "Card reader"), 0.0
        if L == "exit" and not door.unlocked:
            if not self.flags.get("power_on"):
                return "Emergency exit — no power", 0.0
            if not self.game.inventory.has("keycard"):
                return "Emergency exit — card reader", 0.0
            return "Force the jammed push bar", 2.5
        if L == "exit" and self.flags.get("exit_sealed"):
            return None, 0.0
        if L == "surface":
            return "Push the hatch open", 1.2
        return ("Close" if abs(door.target) >= door.OPEN_ANGLE - 1 else "Open"), 0.0

    # ------------------------------------------------------------------ interaction
    def on_hold_start(self, target):
        if target.kind == "door" and target.data["door"].lock == "exit":
            g = self.game
            g.audio.play("sfx_door_locked", 1.0, pos=target.pos, rate=0.7)
            g.player.emit_noise("exit_bar", pos=target.pos)
            self.flags["exit_attempted"] = True

    def on_hold_cancel(self, target):
        pass

    def on_interact(self, target):
        g = self.game
        if target.kind == "door":
            return self._door(target.data["door"])
        it = target.data
        k = it["kind"]
        it_state = g.interaction.items[it["id"]]
        first = not it_state["used"]
        it_state["used"] = True
        if k == "pickup":
            item = it["item"]
            if not g.inventory.can_add(item):
                g.hud.notify("No room.")
                it_state["used"] = False
                return
            g.inventory.add(item)
            g.audio.play("sfx_pickup", 0.8)
            g.player.emit_noise("pickup")
            if item in PICKUP_PROP:
                self._hide_prop_near(PICKUP_PROP[item], it["pos"])
            name = {"flashlight": "Flashlight", "battery": "Batteries", "bandage": "Bandage",
                    "keycard": "Keycard — M. Okafor"}[item]
            g.hud.notify(f"Picked up: {name}")
            if item == "flashlight":
                g.player.flashlight.owned = True
                if it.get("bark"):
                    self.bark(it["bark"])
                self.later(1.6, lambda: (g.player.flashlight.toggle() if not g.player.flashlight.on else None,
                                         g.audio.play("sfx_flashlight", 0.8)))
                g.hud.show_hint("Flashlight: F        Inventory: Tab", 6)
                if self.flags.get("objective_key") == "start":
                    self.later(3.0, lambda: self.set_objective("explore"))
            elif item == "keycard":
                if it.get("bark"):
                    self.bark(it["bark"])
                self.flags["okafor_named"] = True
                self.later(2.5, lambda: self.set_objective("keycard") if self.flags.get("objective_key") in ("power", "explore", "start") else None)
            elif item == "battery":
                g.hud.show_hint("Batteries restore the flashlight (use from inventory)", 4)
            if it.get("anchor") == "moth_drawing":
                for n in g.level.named_props.get("moth_drawing", []):
                    n.show()
                g.audio.duck_ambience(0.2, 0.5)
                self.later(2.5, lambda: g.audio.duck_ambience(1.0, 2.0))
                g.events.emit("memory_anchor", id="moth_drawing")
        elif k == "document":
            doc = it["doc"]
            g.inventory.add_document(doc)
            g.read_document(doc)
            if it.get("bark") and first:
                self.later(0.4, lambda: self.bark(it["bark"]))
        elif k == "audiolog":
            g.inventory.add_document(it["doc"])
            if first or not self.flags.get("reyes_playing"):
                self.flags["reyes_playing"] = True
                g.audio.play("sfx_tape_play", 0.7, pos=it["pos"])
                self.later(0.8, lambda: g.dialogue.say(it["audio"], source=self._node_at(it["pos"]), speaker="reyes"))
                self.later(30.0, lambda: self.flags.__setitem__("reyes_playing", False))
        elif k == "examine":
            if it.get("bark"):
                self.bark(it["bark"])
        elif k == "recorder":
            n = self.flags.get("recorder_plays", 0)
            self.flags["recorder_plays"] = n + 1
            if self.recorder_led is not None:
                self.recorder_led.show()
            g.audio.play("sfx_tape_play", 0.8, pos=it["pos"])
            self.later(1.0, lambda: g.dialogue.say("rec_01", source=self.recorder_node, speaker="recorder"))
            self.later(11.0, lambda: self.recorder_led.hide() if self.recorder_led else None)
            if n == 0:
                g.inventory.add("recorder")
                self.later(11.5, lambda: self.bark("d_you_wanted"))
        elif k == "breaker":
            g.open_breaker_panel()
        elif k == "generator":
            self.start_generator()

    def _node_at(self, pos):
        n = self.game.base.render.attach_new_node("src")
        n.set_pos(*pos)
        return n

    def _door(self, door):
        g = self.game
        L = door.lock
        if L == "jammed":
            g.audio.play("sfx_door_locked", 0.9, pos=door.center)
            if not self.flags.get("said_jammed"):
                self.flags["said_jammed"] = True
                self.bark("d_jammed", 0.5)
            return
        if L == "power" and not door.unlocked:
            g.audio.play("sfx_door_locked", 0.6, pos=door.center)
            self.bark("d_maglock")
            return
        if L == "card" and not door.unlocked:
            if g.inventory.has("keycard"):
                g.audio.play("sfx_card_accept", 0.9, pos=door.center)
                door.unlocked = True
                g.nav.set_door(door.id, True)
                self.later(0.5, lambda: door.open(from_pos=g.player.controller.pos))
                if self.flags.get("objective_key") == "keycard":
                    self.later(2.0, lambda: self.set_objective("power"))
            else:
                g.audio.play("sfx_door_locked", 0.6, pos=door.center)
                self.bark("d_card_reader" if not self.flags.get("said_reader") else "d_locked")
                self.flags["said_reader"] = True
            return
        if L == "exit" and not door.unlocked:
            if not self.flags.get("power_on"):
                self.bark("d_no_power")
                return
            if not g.inventory.has("keycard"):
                self.bark("d_locked")
                return
            g.audio.play("sfx_card_accept", 0.9, pos=door.center)
            g.audio.play("sfx_door_close", 1.0, pos=door.center, rate=0.8)
            door.unlocked = True
            door.open(fast=True, from_pos=g.player.controller.pos)
            g.nav.set_door(door.id, True)
            g.player.emit_noise("door_slam", pos=door.center)
            self.flags["exit_open"] = True
            g.events.emit("exit_opened")
            return
        if L == "surface":
            g.start_ending(door)
            return
        # ordinary door
        opening = abs(door.target) < door.OPEN_ANGLE - 1
        door.toggle(from_pos=g.player.controller.pos)
        g.audio.play("sfx_door_open" if opening else "sfx_door_close", 0.75, pos=door.center)
        g.player.emit_noise("door" if opening else "door", pos=door.center)

    # ------------------------------------------------------------------ power puzzle
    def toggle_breaker(self, i):
        g = self.game
        self.breakers[i] = not self.breakers[i]
        g.audio.play("sfx_breaker", 0.9, pos=(23.1, 2.6, 1.4))
        g.player.emit_noise("breaker", pos=Point3(23.1, 2.6, 1.0))
        running = self.flags.get("generator_running")
        main, a, b, c = self.breakers
        if running and main and b:
            self._trip("Bus B feeds the flooded sublevel. The panel trips.")
        elif running and main and a and c and not b and not self.flags.get("power_on"):
            self.power_restored()
        elif running and main and not (a and c):
            self._trip("Nothing. The buses aren't live.")
        self._update_levers()

    def _trip(self, msg):
        g = self.game
        g.audio.play("sfx_sparks", 1.0, pos=(23.1, 2.6, 1.6))
        g.particles.dust_fall(Point3(23.2, 2.6, 0), 12, 0.3, 1.9)
        g.player.camera.add_trauma(0.3)
        self.breakers = [False, False, False, False]
        g.hud.show_hint(msg, 4)
        self._update_levers()

    def start_generator(self):
        g = self.game
        if self.flags.get("generator_running"):
            return
        main, a, b, c = self.breakers
        if not main and a and c and not b:
            self.flags["generator_running"] = True
            g.audio.play("sfx_generator_start", 1.0, pos=(27.6, 1.6, 1.0), min_dist=3.0)
            self.later(7.0, lambda: g.audio.layer("generator", "sfx_generator_loop", 0.9, fade=1.0,
                                                  pos=(27.6, 1.6, 1.0), min_dist=3.0))
            g.player.emit_noise("generator", pos=Point3(27.6, 1.6, 0))
            g.player.camera.add_trauma(0.2)
            self.later(4.0, lambda: g.hud.show_hint("Generator running. Main breaker next.", 4))
        else:
            g.audio.play("sfx_generator_start", 0.8, pos=(27.6, 1.6, 1.0), rate=1.35)
            self.later(1.2, lambda: g.hud.show_hint("It coughs and dies. The breakers aren't set.", 4))

    def power_restored(self, from_checkpoint=False):
        g = self.game
        self.flags["power_on"] = True
        self.flags["generator_running"] = True
        self.breakers = [True, True, False, True]
        self._update_levers()
        g.lights.set_power(True, stagger=not from_checkpoint)
        d5 = g.doors.get("D5_reception_quarantine")
        d5.unlocked = True
        g.nav.set_door(d5.id, True)
        tv = g.level.named_props.get("Television_01", [])
        if not from_checkpoint:
            g.audio.play("sfx_maglocks", 0.9)
            self.later(1.2, lambda: g.save_checkpoint("power_restored"))
            self.later(4.5, lambda: g.audio.layer("okafor_cry", "sfx_sobbing_loop", 0.75, fade=4.0,
                                                  node=g.enemies[0].cry_node, min_dist=1.5))
            self.later(6.5, lambda: self.bark("d_someone_alive"))
            self.later(8.0, lambda: self.set_objective("exit"))
        else:
            g.audio.layer("generator", "sfx_generator_loop", 0.9, fade=1.0, pos=(27.6, 1.6, 1.0), min_dist=3.0)
            g.audio.layer("okafor_cry", "sfx_sobbing_loop", 0.75, fade=2.0, node=g.enemies[0].cry_node, min_dist=1.5)
        if tv:
            self.later(3.0, lambda: g.audio.layer("tv", "bc_loop", 0.6, fade=1.0, node=tv[0], min_dist=2.0))
        g.events.emit("power_restored")

    # ------------------------------------------------------------------ triggers
    def _fire(self, ev):
        g = self.game
        g.events.emit("trigger", event=ev)
        if ev == "enter_reception":
            if self.flags.get("objective_key") in ("start", "explore"):
                self.later(6.0, lambda: self.set_objective("power") if not g.inventory.has("keycard") else None)
        elif ev == "see_debris":
            self.bark("d_that_was", 1.0)
        elif ev == "footsteps_above":
            p = g.player.controller.pos
            g.audio.play("sfx_footsteps_above", 0.8, pos=(p.x + 2.0, p.y, 3.4), min_dist=3.0)
        elif ev == "steam_burst":
            pos = Point3(23.7, 5.72, 1.45)
            g.audio.play("sfx_steam_burst", 1.0, pos=pos, min_dist=2.5)
            g.particles.steam(pos, Vec3(0, 1, 0.1))
            g.player.camera.add_trauma(0.55)
            self.bark("d_pipes", 1.6)
        elif ev == "see_card_reader":
            if not g.inventory.has("keycard"):
                self.bark("d_card_reader", 0.3)
                self.flags["said_reader"] = True
        elif ev == "enter_quarantine":
            if self.flags.get("power_on"):
                g.audio.layer("amb_tension", "amb_tension_loop", 0.35, fade=4.0)
        elif ev == "enter_stairwell":
            self._sealed_behind()

    def _sealed_behind(self):
        g = self.game
        d8 = g.doors.get("D8_quarantine_exit")
        if not d8.unlocked:
            return
        self.flags["exit_sealed"] = True
        self.later(0.6, lambda: (d8.close(slam=True), g.audio.play("sfx_door_close", 1.0, pos=d8.center),
                                 g.nav.set_door(d8.id, False)))
        d8_lock = lambda: setattr(d8, "unlocked", False)  # noqa: E731
        self.later(1.0, d8_lock)
        ok = g.enemies[0] if g.enemies else None
        if ok is not None and ok.state in ("chase", "attack", "search", "investigate"):
            self.later(1.6, lambda: (g.audio.play("sfx_door_impact", 1.0, pos=d8.center), g.player.camera.add_trauma(0.4)))
        self.later(2.6, lambda: self.bark("d_sorry"))
        self.later(4.0, lambda: self.set_objective("surface"))
        g.audio.layer_stop("amb_tension", 4.0)
        g.save_checkpoint("stairwell", silent=True)

    # ------------------------------------------------------------------ per frame
    def update(self, dt):
        g = self.game
        p = g.player.controller.pos
        for t in self.triggers.values():
            x0, y0, z0, x1, y1, z1 = t["box"]
            inside = x0 <= p.x <= x1 and y0 <= p.y <= y1 and z0 - 0.5 <= p.z <= z1
            if inside and not t["inside"] and not (t["once"] and t["fired"]):
                if t["event"] == "hallucination_girl":
                    pass                      # handled with a view condition below
                elif t["event"] == "okafor_near":
                    pass
                else:
                    t["fired"] = True
                    self._fire(t["event"])
            t["inside"] = inside
        # hallucination: peripheral glimpse when entering the waiting area
        hg = self.triggers.get("t_hallucination_girl")
        if hg and hg["inside"] and not hg["fired"] and g.player.enabled:
            girl = Point3(0.95, 13.1, 0.7)
            to = girl - g.player.camera.eye_pos()
            dist = to.length()
            to.normalize()
            ang = math.degrees(math.acos(max(-1.0, min(1.0, g.player.camera.forward().dot(to)))))
            if 22.0 < ang < 55.0 and dist > 5.0:
                hg["fired"] = True
                g.halluc.girl_at_end_of_room()
        # encounter: she speaks when you come close in the quarantine chamber
        if self.flags.get("power_on") and g.enemies:
            ok = g.enemies[0]
            d = (ok.pos - p).length()
            if ok.state == "dormant" and d < 7.0 and not self.flags.get("okafor_spoke") and self.triggers["t_okafor_near"]["inside"]:
                self.flags["okafor_spoke"] = True
                ok.say("ok_please")
                g.audio.duck_ambience(0.4, 1.5)
        # ambient horror director: unexplained sounds during quiet stretches
        self.ambient_t -= dt
        chasing = any(e.state in ("chase", "attack") for e in g.enemies)
        if chasing:
            g.audio.layer("amb_tension", "amb_tension_loop", 0.6, fade=1.0)
        if self.ambient_t <= 0 and not chasing and g.player.enabled:
            self.ambient_t = self.rng.uniform(35, 75)
            ang = self.rng.uniform(0, 2 * math.pi)
            r = self.rng.uniform(7, 14)
            pos = (p.x + math.cos(ang) * r, p.y + math.sin(ang) * r, self.rng.uniform(1.0, 3.5))
            name = self.rng.choice(["sfx_distant_impacts", "sfx_footsteps_above", "sfx_door_locked"])
            g.audio.play(name, self.rng.uniform(0.25, 0.45), pos=pos, min_dist=4.0, rate=self.rng.uniform(0.8, 1.0))
            g.events.emit("ambient_sound", sound=name)

    # ------------------------------------------------------------------ checkpoints
    def get_state(self) -> dict:
        return dict(flags=dict(self.flags), breakers=list(self.breakers), objective=self.objective,
                    used=[k for k, v in self.game.interaction.items.items() if v["used"]],
                    triggers=[k for k, v in self.triggers.items() if v["fired"]],
                    doors={d.id: dict(unlocked=d.unlocked, angle=d.angle) for d in self.game.doors.doors.values()})

    def set_state(self, st: dict):
        g = self.game
        self.flags = dict(st.get("flags", {}))
        self.breakers = list(st.get("breakers", self.breakers))
        self.objective = st.get("objective", self.objective)
        for k in st.get("used", []):
            if k in g.interaction.items:
                g.interaction.items[k]["used"] = True
                it = g.interaction.items[k]
                if it["kind"] == "pickup" and it.get("item") in PICKUP_PROP:
                    self._hide_prop_near(PICKUP_PROP[it["item"]], it["pos"])
        for k in st.get("triggers", []):
            if k in self.triggers:
                self.triggers[k]["fired"] = True
        for did, ds in st.get("doors", {}).items():
            if did in g.doors.doors:
                d = g.doors.doors[did]
                d.unlocked = ds["unlocked"]
                d.angle = d.target = ds["angle"]
                d._apply()
                g.nav.set_door(did, d.unlocked)
        self._update_levers()
        if self.flags.get("power_on"):
            self.power_restored(from_checkpoint=True)
        if g.inventory.has("flashlight"):
            g.player.flashlight.owned = True
        g.hud.set_objective(self.objective)
