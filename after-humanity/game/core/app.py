"""AFTER HUMANITY — application core.

Builds the engine systems, owns the game-state machine and the main loop:
TITLE -> CINEMATIC -> PLAY <-> (PAUSE | INVENTORY | DOCUMENT | BREAKER) -> DEAD / ENDING
"""
from __future__ import annotations

import json
import sys
import time

from direct.showbase.ShowBase import ShowBase
from panda3d.bullet import BulletWorld
from panda3d.core import ClockObject, Point3, Vec3, WindowProperties

from .. import config as C
from ..ai.infected import Infected
from ..ai.navgrid import NavGrid
from ..audio.audio import AudioManager
from ..debug.profiler import FrameProfiler
from ..inventory.inventory import Inventory
from ..narrative.cinematic import EndingCinematic, OpeningCinematic
from ..narrative.dialogue import DialogueManager
from ..narrative.director import Director
from ..narrative.effects import Particles
from ..narrative.hallucination import Hallucinations
from ..player.player import Player
from ..render.pipeline import RenderPipeline
from ..save.checkpoints import load_checkpoint, save_checkpoint
from ..ui.hud import HUD
from ..ui.menus import (BreakerPanelUI, DeathScreen, DocumentReader, InventoryScreen, PauseMenu,
                        SettingsMenu, TitleScreen)
from ..world.doors import DoorSystem
from ..world.interaction import InteractionSystem
from ..world.level import Level
from ..world.lights import LightManager
from .events import EventBus
from .input import InputManager

TITLE, CINEMATIC, PLAY, PAUSE, INVENTORY, DOCUMENT, BREAKER, DEAD, ENDING, DONE = (
    "title", "cinematic", "play", "pause", "inventory", "document", "breaker", "dead", "ending", "done")
SHOWCASE = "showcase"


class Game:
    def __init__(self, base: ShowBase, settings, args):
        self.base = base
        self.settings = settings
        self.args = args
        self.events = EventBus()
        self.clock = ClockObject.get_global_clock()
        self.events.clock = lambda: self.clock.get_frame_time()
        self.state = None
        self.base_fps = 0.0
        self.frame_ms = 0.0
        self.profiler = FrameProfiler(args.profile_label or "session")
        self.started = time.time()
        t0 = time.perf_counter()
        # engine systems
        self.render = RenderPipeline(base, settings)
        self.world = BulletWorld()
        self.world.set_gravity(Vec3(0, 0, -9.81))
        self.audio = AudioManager(base, settings)
        self.input = InputManager(base, settings)
        self.hud = HUD(self)
        self.chapter = 2 if getattr(args, "chapter", 1) == 2 else 1
        self.crowd = None                 # Chapter 2 street infected (game.ai.street.StreetCrowd)
        self.city_fx = None
        self.atmosphere = None
        if self.chapter == 1:
            self.level = Level(base, self.world)
            self.doors = DoorSystem(self.level, self.world)
            self.lights = LightManager(base, self.level, settings.preset["max_lights"])
            self.nav = self._build_nav()
        else:
            self._build_city_world()
        self.inventory = Inventory()
        self.player = Player(self)
        self.player.controller.doors = self.doors     # doors stop short of the player; push-out if inside
        self.particles = Particles(base)
        self.dialogue = DialogueManager(self)
        if self.chapter == 1:
            self.enemies = [Infected(self, self.level.data["infected_start"])]
            self.director = Director(self)
        else:
            self._build_city_actors()
        self.interaction = InteractionSystem(self)
        self.halluc = Hallucinations(self)
        # screens
        self.pause_menu = PauseMenu(self)
        self.settings_menu = SettingsMenu(self)
        self.inventory_ui = InventoryScreen(self)
        self.reader = DocumentReader(self)
        self.breaker_ui = BreakerPanelUI(self)
        self.death = DeathScreen(self)
        self.title = None
        self.cinematic = None
        self.ending = None
        # upload every texture / vertex buffer / shader of the level and characters now, instead of
        # hitching on the first frames that see them (also keeps the first seconds of play deterministic)
        try:
            gsg = base.win.get_gsg()
            base.render.prepare_scene(gsg)
            base.render2d.prepare_scene(gsg)
            for _ in range(2):
                base.graphics_engine.render_frame()
        except Exception:
            pass
        self.load_seconds = round(time.perf_counter() - t0, 2)
        self.profiler.context.update(dict(load_seconds=self.load_seconds, quality=settings.quality,
                                          resolution=settings.resolution, level_stats=self.level.stats,
                                          renderer=base.win.get_gsg().get_driver_renderer(),
                                          gl_version=base.win.get_gsg().get_driver_version()))
        self.events.on("player_died", lambda **k: self.base.taskMgr.do_method_later(0.8, lambda t: self.on_death(), "die"))
        base.taskMgr.add(self._loop, "game_loop", sort=10)
        self.player.teleport_start = self._teleport_start
        self._teleport_start()
        self.showcase = None
        if getattr(args, "showcase", False):
            from ..narrative.showcase import Showcase
            self.set_state(SHOWCASE)
            self.showcase = Showcase(self, capture=getattr(args, "capture", "") or "")
        elif args.checkpoint:
            self.continue_game()
        elif self.chapter == 2:
            self.start_chapter2(intro=not args.skip_intro)
        elif args.skip_menu:
            self.new_game(skip_intro=args.skip_intro)
        else:
            self.show_title()

    # ---------------------------------------------------------------- setup
    def _build_nav(self) -> NavGrid:
        d = self.level.data
        nav = NavGrid(d["nav"]["bounds"], d["nav"]["cell"], agent_radius=0.35)   # capsule 0.3 + 5 cm clearance
        for r in d["rooms"].values():
            nav.add_floor(r["rect"])
        for c in self.level.colliders:
            lo_z = c["center"].z - c["half"].z
            hi_z = c["center"].z + c["half"].z
            if c["tag"] in ("floor", "ceiling", "stair_ramp"):
                continue
            if hi_z > 0.25 and lo_z < 1.8:
                nav.block_box(c["center"].x, c["center"].y, c["half"].x, c["half"].y, c.get("h", 0.0))
        for dd in d["doors"]:
            nav.add_door(dd["id"], dd["pos"][0], dd["pos"][1], dd["wall"], dd["width"])
        for door in self.doors.doors.values():
            nav.door_open[door.id] = door.unlocked
        nav.rebuild()
        return nav

    def _teleport_start(self, cp="start"):
        c = self.level.data["checkpoints"][cp]
        self.player.controller.teleport(Point3(*c["pos"]))
        self.player.camera.set_view(c["heading"], 0.0)
        self.level.update_visibility(c["pos"][0], c["pos"][1])

    # ---------------------------------------------------------------- Chapter 2 (city)
    def _build_city_world(self):
        """CityLevel + outdoor light rig + street services (Chapter 2)."""
        from ..world.city import CityAtmosphere, CityLevel
        from ..world.city_runtime import CityFX, CityLights, NullDoors, build_city_nav
        q = self.settings.quality
        self.level = CityLevel(self.base, self.world, q)
        self.atmosphere = CityAtmosphere(self.base, self.render, q)
        self.doors = NullDoors()
        self.lights = CityLights(self.base, self.level, self.settings.preset["max_lights"])
        self.nav = build_city_nav(self.level)
        self.city_fx = CityFX(self.base, self.level, q)
        edge = self.level.data["cinematic"]["edge"]
        # the cinematic hands over at the terrace edge: that is where Chapter 2 starts and restarts
        self.level.data["checkpoints"]["start"] = dict(pos=[edge["pos"][0], edge["pos"][1], 4.5], heading=182.0)

    def _build_city_actors(self):
        from ..ai.street import StreetCrowd
        from ..narrative.chapter2 import Chapter2Director
        self.crowd = StreetCrowd(self, self.level, self.nav)
        self.enemies = self.crowd.agents
        self.director = Chapter2Director(self)
        self.player.camera.near_far = (0.08, 3200.0)
        self.player.camera.apply_fov()
        self.player.step_sound = "sfx_step_asphalt"
        if self.player.flashlight.on:
            self.player.flashlight.toggle()

    def _teardown_chapter1(self):
        """Release the facility: physics bodies, lights, Okafor, scripted tasks, loops."""
        b = self.base
        b.taskMgr.remove("director")
        self.audio.stop_layers(0.5)
        for l in getattr(self.lights, "lights", []):
            if l.bound:
                b.render.clear_light(l.np)
        for body in list(self.world.get_rigid_bodies()):
            self.world.remove_rigid_body(body)
        for e in self.enemies:
            if hasattr(e, "actor"):
                e.actor.cleanup()
            if hasattr(e, "root"):
                e.root.remove_node()
        self.enemies = []
        self.level.root.remove_node()
        # drop every system that still points into the facility so its geometry can actually be freed
        from ..world.city_runtime import NullDoors
        self.doors = NullDoors()
        self.player.controller.doors = self.doors
        self.lights = self.director = self.interaction = self.halluc = self.nav = None
        self.level = None
        # let the facility's models and textures go before the city loads (keeps the hand-off's peak down)
        import gc
        from panda3d.core import ModelPool, RenderState, TexturePool, TransformState
        gc.collect()
        ModelPool.garbage_collect()
        TexturePool.garbage_collect()
        RenderState.garbage_collect()
        TransformState.garbage_collect()

    def start_chapter2(self, intro=True, from_chapter1=False, checkpoint=None):
        """Enter Chapter 2.  From a running Chapter 1 the facility is released first and the city loaded
        behind the white hand-off frame; the surface exit cinematic then continues the same moment."""
        from ..narrative.chapter2 import SurfaceExitCinematic
        if self.chapter == 1:
            self._teardown_chapter1()
            self.chapter = 2
            self._build_city_world()
            self.player.controller.doors = self.doors
            self._build_city_actors()
            self.interaction = InteractionSystem(self)
            self.halluc = Hallucinations(self)
            try:
                gsg = self.base.win.get_gsg()
                self.base.render.prepare_scene(gsg)
            except Exception:
                pass
        self.profiler.context["chapter"] = 2
        self.profiler.context["city_stats"] = self.level.stats
        if self.title:
            self.title.hide()
        if checkpoint is not None:
            return self.apply_checkpoint(checkpoint)
        self._teleport_start()
        if intro:
            self.cinematic = SurfaceExitCinematic(self, from_chapter1=from_chapter1)
            self.set_state(CINEMATIC)
            self.hud.set_visible(True)
        else:
            self.audio.layer("amb_wind", "amb_city_wind_loop", 0.85, fade=1.0)
            self.audio.layer("amb_city", "amb_city_distant_loop", 0.35, fade=1.0)
            self.on_c2_opening_finished(None, None)

    def on_c2_opening_finished(self, yaw, pitch):
        self.cinematic = None
        cam = self.player.camera
        cam.locked = False
        if yaw is not None:
            edge = self.level.data["checkpoints"]["start"]
            self.player.controller.teleport(Point3(*edge["pos"]))
            cam.set_view(yaw, pitch)
        self.director.set_objective("look")
        self.hud.show_hint("Move: W A S D    Sprint: Shift    Crouch: Ctrl    Shove: Mouse 1", 6)
        self.save_checkpoint("start", silent=True)
        self.set_state(PLAY)

    def emit_noise(self, pos, loudness, kind):
        for e in self.enemies:
            e.hear(pos, loudness, kind)
        self.events.emit("noise", kind=kind, loudness=loudness)

    # ---------------------------------------------------------------- states
    def set_state(self, s):
        self.state = s
        playing = s == PLAY
        self.player.enabled = playing
        self.input.capture_mouse(playing and not self.args.bot)
        self.hud.set_visible(s in (PLAY, CINEMATIC, DEAD, ENDING, DONE))   # ending draws the title card
        if s != PLAY:
            self.interaction.cancel_hold()
            self.hud.set_prompt(None)
        self.events.emit("state", state=s)

    def show_title(self):
        from ..save.checkpoints import load_checkpoint as lc
        self.title = TitleScreen(self, lc() is not None)
        self.title.show()
        self.set_state(TITLE)
        self.player.camera.locked = True
        self.base.camera.set_pos(self.base.render, 3.0, 1.0, 1.4)
        self.base.camera.look_at(1.6, 3.3, 0.8)
        self.audio.layer("amb_base", "amb_underground_loop", 0.5, fade=3.0)

    def new_game(self, skip_intro=False):
        if self.title:
            self.title.hide()
        self.inventory = Inventory()
        self._teleport_start()
        if skip_intro:
            self.audio.layer("amb_base", "amb_underground_loop", 0.55, fade=1.0)
            self.on_opening_finished()
            return
        self.cinematic = OpeningCinematic(self)
        self.set_state(CINEMATIC)

    def on_opening_finished(self):
        self.cinematic = None
        self.player.camera.locked = False
        self.director.set_objective("start")
        self.hud.show_hint("Move: W A S D    Look: Mouse    Interact: E", 6)
        self.save_checkpoint("start", silent=True)
        self.set_state(PLAY)

    def continue_game(self):
        data = load_checkpoint()
        if self.title:
            self.title.hide()
        if not data:
            return self.new_game()
        if data.get("chapter") == 2 and self.chapter == 1:
            return self.start_chapter2(intro=False, checkpoint=data)
        self.apply_checkpoint(data)

    def apply_checkpoint(self, data):
        if self.chapter == 2:
            return self._apply_checkpoint_c2(data)
        self.inventory.from_dict(data.get("inventory", {}))
        self.player.stats.from_dict(data.get("player", {}))
        self.player.stats.health = max(self.player.stats.health, 60.0)
        self.player.flashlight.battery = data.get("battery", 100.0)
        self.director.set_state(data.get("director", {}))
        cp = data.get("checkpoint", "start")
        self._teleport_start(cp if cp in self.level.data["checkpoints"] else "start")
        for e in self.enemies:
            e.pos = Point3(e.home)
            e.h = e.home_h
            e.awakened = False
            e.awareness = 0.0
            e.set_state("dormant")
            e.play_anim("kneel_weep", loop=True, blend=0.0)
        self.director.flags["okafor_spoke"] = False
        self.render.post.fade = 0.0
        self.audio.layer("amb_base", "amb_underground_loop", 0.55, fade=1.0)
        self.player.camera.locked = False
        self.set_state(PLAY)
        if self.player.flashlight.owned and not self.player.flashlight.on:
            self.player.flashlight.toggle()

    def _apply_checkpoint_c2(self, data):
        self.inventory.from_dict(data.get("inventory", {}))
        self.player.stats.from_dict(data.get("player", {}))
        self.player.stats.health = max(self.player.stats.health, 60.0)
        self.player.stats.dead = False
        self.player.flashlight.battery = data.get("battery", 100.0)
        if self.player.flashlight.on:
            self.player.flashlight.toggle()
        self.director.set_state(data.get("director", {}))
        cp = data.get("checkpoint", "start")
        self._teleport_start(cp if cp in self.level.data["checkpoints"] else "start")
        if self.crowd is not None:
            self.crowd.reset()
        self.render.post.fade = 0.0
        self.render.post.exposure = 1.25
        self.audio.layer("amb_wind", "amb_city_wind_loop", 0.85, fade=1.0)
        self.audio.layer("amb_city", "amb_city_distant_loop", 0.35, fade=1.0)
        self.player.camera.locked = False
        self.set_state(PLAY)

    def save_checkpoint(self, cp, silent=False):
        data = dict(checkpoint=cp, inventory=self.inventory.to_dict(), player=self.player.stats.to_dict(),
                    battery=self.player.flashlight.battery, director=self.director.get_state())
        if self.chapter == 2:
            data["chapter"] = 2
        if cp == "stairwell":
            data["checkpoint"] = "power_restored"     # resume point before the encounter
            return
        save_checkpoint(data)
        self.events.emit("checkpoint", id=cp)
        if not silent:
            self.hud.notify("Checkpoint")

    def reload_checkpoint(self):
        self.pause_menu.hide()
        self.death.hide()
        data = load_checkpoint()
        if data:
            self.player.stats.dead = False
            self.apply_checkpoint(data)
        else:
            self.resume()

    def on_death(self):
        if self.state == DEAD:
            return
        self.set_state(DEAD)
        self.render.post.fade = 0.85
        self.audio.layer_stop("heartbeat_low", 0.2)
        self.audio.layer_stop("okafor_breath", 1.0)
        self.death.show()
        self.events.emit("death_screen")

    def start_ending(self, door):
        self.ending = EndingCinematic(self, door)
        self.set_state(ENDING)

    def on_chapter_complete(self):
        self.events.emit("chapter_complete")
        self.set_state(DONE)
        self.profiler.context["chapter_complete"] = True
        if self.args.bot or self.args.quit_on_complete:
            self.base.taskMgr.do_method_later(1.5, lambda t: self.quit(), "quit_after")

    def continues_into_chapter2(self) -> bool:
        """Normal play flows straight from the Chapter 1 ending into Chapter 2.  Automated runs keep the
        Chapter 1 end-of-run behaviour unless --continue-chapter2 is given."""
        if getattr(self.args, "continue_chapter2", False):
            return True
        return not (self.args.bot or self.args.quit_on_complete)

    def chapter1_to_chapter2(self):
        self.events.emit("chapter_complete")
        self.profiler.context["chapter_complete"] = True
        self.ending = None
        self.start_chapter2(intro=True, from_chapter1=True)

    # menus
    def pause(self):
        self.set_state(PAUSE)
        self.pause_menu.show()

    def resume(self):
        for s in (self.pause_menu, self.settings_menu, self.inventory_ui, self.reader, self.breaker_ui):
            s.hide()
        self.set_state(PLAY)

    def open_settings(self, came_from=None):
        if came_from is not None:
            came_from.hide()
        self.settings_menu.came_from = came_from
        self.settings_menu.show()

    def open_inventory(self):
        self.pause_menu.hide()
        self.inventory_ui.show()
        self.set_state(INVENTORY)

    def close_inventory(self):
        self.inventory_ui.hide()
        self.set_state(PLAY)

    def read_document(self, doc_id, from_inventory=False):
        d = self.level.data["documents"].get(doc_id)
        if not d:
            return
        self.inventory.add_document(doc_id)
        if from_inventory:
            self.inventory_ui.hide()
        self.reader.open(d["title"], d["body"])
        self._reader_return = INVENTORY if from_inventory else PLAY
        self.audio.play("sfx_pickup", 0.4, rate=1.3)
        self.set_state(DOCUMENT)
        self.events.emit("document_read", doc=doc_id)

    def open_breaker_panel(self):
        self.breaker_ui.show()
        self.set_state(BREAKER)

    def use_item(self, item_id):
        if item_id == "bandage":
            self.player.heal_with_bandage()
        elif item_id == "battery" and self.inventory.has("battery"):
            self.inventory.remove("battery")
            self.player.flashlight.recharge(50)
            self.hud.notify("Flashlight recharged")

    def apply_settings(self, quality_changed=False, resolution_changed=False):
        s = self.settings
        self.player.camera.apply_fov()
        self.render.post.brightness = s.brightness
        if resolution_changed and self.base.win is not None:
            wp = WindowProperties()
            wp.set_size(*s.resolution)
            self.base.win.request_properties(wp)
        if quality_changed:
            pre = s.preset
            self.lights.max_dynamic = max(1, pre["max_lights"] - 1)
            self.render.post.grain = pre["grain"]
            self.render.post.chroma_scale = pre["chroma"]
            self.player.flashlight.light.set_shadow_caster(pre["shadows"], pre["shadow_size"], pre["shadow_size"])

    def quit(self):
        self.settings.save()
        p = self.profiler.write(dict(events=[e[1] for e in self.events.history[-400:]],
                                     wall_seconds=round(time.time() - self.started, 1),
                                     final_state=self.state))
        print(f"[after-humanity] profile written: {p}", flush=True)
        if self.args.summary_out:
            with open(self.args.summary_out, "w") as f:
                json.dump(dict(profile=str(p), summary=self.profiler.summary(), state=self.state,
                               objective=self.director.objective, flags=self.director.flags,
                               okafor=[e.events for e in self.enemies] if self.chapter == 1 else [],
                               chapter=self.chapter,
                               crowd=(dict(self.crowd.stats(), events={f"{a.group}_{a.idx}": a.events for a in self.crowd.agents})
                                      if self.crowd is not None else None),
                               player_pos=[round(v, 2) for v in self.player.controller.pos],
                               spoken=self.dialogue.spoken, health=self.player.stats.health,
                               inventory=self.inventory.to_dict()), f, indent=1, default=str)
        self.base.userExit()

    # ---------------------------------------------------------------- loop
    def _loop(self, task):
        dt = min(self.clock.get_dt(), 0.066)
        self.profiler.tick(self.state or "")
        self.frame_ms = self.clock.get_dt() * 1000.0
        self.base_fps = self.clock.get_average_frame_rate()
        inp = self.input
        inp.begin_frame()
        s = self.state
        if inp.pressed("screenshot"):
            self.base.screenshot(namePrefix=str(C.MEDIA_DIR / "screenshots" / "shot"))
        if inp.pressed("debug"):
            self.settings.show_fps = not self.settings.show_fps
        if s == PLAY:
            if inp.pressed("pause"):
                self.pause()
            elif inp.pressed("inventory"):
                self.open_inventory()
            elif inp.pressed("objective"):
                self.hud.show_objective()
        elif s == PAUSE and inp.pressed("pause"):
            self.resume()
        elif s == INVENTORY and (inp.pressed("inventory") or inp.pressed("pause")):
            self.close_inventory()
        elif s == DOCUMENT and (inp.pressed("interact") or inp.pressed("pause")):
            self.reader.hide()
            if getattr(self, "_reader_return", PLAY) == INVENTORY:
                self.inventory_ui.show()
                self.set_state(INVENTORY)
            else:
                self.set_state(PLAY)
        elif s == BREAKER:
            for i in range(4):
                if inp.pressed(f"lever{i + 1}"):
                    self.breaker_ui.toggle(i)
            if inp.pressed("pause") or inp.pressed("interact"):
                self.breaker_ui.hide()
                self.set_state(PLAY)
        elif s == DEAD and inp.pressed("interact"):
            self.reload_checkpoint()

        # simulation
        sim = s in (PLAY, CINEMATIC, DEAD, ENDING, DOCUMENT, BREAKER) and s not in (PAUSE, INVENTORY)
        if s == CINEMATIC and self.cinematic:
            self.cinematic.update(dt)
        if s == SHOWCASE and self.showcase:
            self.showcase.update(dt)
            self.particles.update(dt)
        if s == ENDING and self.ending:
            self.ending.update(dt)
        if sim:
            self.world.do_physics(dt, 1, dt)
            if s in (PLAY, DEAD, DOCUMENT, BREAKER):
                self.player.update(dt)
            else:
                self.player.flashlight.update(dt)
            c = self.player.controller
            for ev_door, ev in self.doors.update(dt, (c.pos, c.radius, c.height)):
                pass
            if self.crowd is not None:
                self.crowd.update(dt, perceive=s in (PLAY, DEAD, DOCUMENT))
            elif s in (PLAY, DEAD, DOCUMENT, BREAKER, ENDING):
                for e in self.enemies:
                    e.update(dt)
            else:
                for e in self.enemies:
                    e._update_blend(dt)
            if s == PLAY:
                self.interaction.update(dt)
                self.director.update(dt)
            self.halluc.update(dt)
            self.dialogue.update(dt)
            self.particles.update(dt)
        cam_pos = self.base.camera.get_pos(self.base.render)
        if self.level.update_visibility(cam_pos.x, cam_pos.y):
            self.events.emit("room", room=self.level.current_room.id)
        rooms = {self.level.current_room.id, *self.level.current_room.visible} if self.level.current_room else set()
        if s != SHOWCASE:
            self.lights.update(dt, cam_pos, rooms)
        if self.city_fx is not None:
            self.city_fx.update(dt, cam_pos)
        self.audio.update(dt)
        self.hud.update(dt)
        self.render.update(dt)
        return task.cont
