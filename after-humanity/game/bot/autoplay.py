"""Automated playthrough bot (testing + footage capture).

The bot plays through the *same* input path as a human (game.input.virtual):
it can only move, look, crouch, sprint, toggle the flashlight and press keys.
It navigates with the level's nav grid (or explicit waypoints on stairs) and
reads the game state the way a test harness would (e.g. waiting for the
encounter to settle), but never moves the player or the enemy directly.

Routes:
  full       complete Chapter 1 from the opening cinematic to the surface
  encounter  from the 'power restored' checkpoint: encounter + escape + stairs
  c2_street  Chapter 2 (run with --chapter 2): exit cinematic, radio, the avenue to Gate 3
"""
from __future__ import annotations

import math
import time

from panda3d.core import Point3, Vec3

from ..core.input import VirtualInput

TURN_RATE = 260.0      # deg/s the bot is allowed to turn the view (a fast human flick)


def wrap(a):
    return (a + 180.0) % 360.0 - 180.0


class AutoPlayer:
    def __init__(self, game, route="full"):
        self.g = game
        self.v = VirtualInput()
        game.input.virtual = self.v
        self.route = route
        self.log: list[str] = []
        self.t0 = time.time()
        self.script = {"full": self.full, "encounter": self.encounter_route, "walk": self.walk_route,
                       "witness": self.witness_route, "c2_street": self.c2_street_route}[route]()
        self.done = False
        game.base.taskMgr.add(self._tick, "autoplay", sort=5)
        game.events.on("chapter_complete", lambda **k: self.note("CHAPTER COMPLETE"))
        game.events.on("player_died", lambda **k: self.note("player died"))

    def note(self, msg):
        line = f"[bot {time.time() - self.t0:6.1f}s] {msg}"
        self.log.append(line)
        print(line, flush=True)

    def _tick(self, task):
        if self.done:
            return task.done
        self.dt = min(self.g.clock.get_dt(), 0.1)
        if self.g.state == "dead":
            self._dead_t = getattr(self, "_dead_t", 0.0) + self.dt
            if self._dead_t > 2.5:
                self._dead_t = 0.0
                self.note("death screen -> reload checkpoint")
                self.v.press("interact")
            return task.cont
        self._status_t = getattr(self, "_status_t", 0.0) + self.dt
        if self._status_t > 3.0:
            self._status_t = 0.0
            cam = self.g.player.camera
            cur = self.g.interaction.current
            self.note(f"status pos=({self.pos.x:.2f},{self.pos.y:.2f},{self.pos.z:.2f}) yaw={cam.yaw:.0f} "
                      f"pitch={cam.pitch:.0f} state={self.g.state} goal={getattr(self, 'goal_xy', None)} "
                      f"target={cur.id if cur else None}")
        try:
            next(self.script)
        except StopIteration:
            self.done = True
            self.note("route finished")
        return task.cont

    # ------------------------------------------------------------------ primitives
    @property
    def pos(self) -> Point3:
        return self.g.player.controller.pos

    def wait(self, seconds):
        t = 0.0
        while t < seconds:
            t += self.dt
            yield

    def until(self, pred, timeout=60.0, label=""):
        t = 0.0
        while not pred():
            t += self.dt
            if t > timeout:
                self.note(f"timeout waiting: {label}")
                return
            yield

    def _steer_to(self, tx, ty, speed_scale=1.0):
        dx, dy = tx - self.pos.x, ty - self.pos.y
        target = math.degrees(math.atan2(-dx, dy))
        cam = self.g.player.camera
        d = wrap(target - cam.yaw)
        step = TURN_RATE * self.dt
        yaw = max(-step, min(step, d))
        pitch = max(-step, min(step, -cam.pitch * 0.5))
        self.v.look = (yaw, pitch)
        fwd = 1.0 if abs(d) < 30 else (0.35 if abs(d) < 70 else 0.0)
        self.v.move = (0.0, fwd * speed_scale)

    def look_at(self, x, y, z, tol=3.0, timeout=3.0):
        t = 0.0
        while t < timeout:
            t += self.dt
            cam = self.g.player.camera
            e = cam.eye_pos()
            dx, dy, dz = x - e.x, y - e.y, z - e.z
            yaw_t = math.degrees(math.atan2(-dx, dy))
            pitch_t = math.degrees(math.atan2(dz, math.hypot(dx, dy)))
            dyaw, dpitch = wrap(yaw_t - cam.yaw), pitch_t - cam.pitch
            if abs(dyaw) < tol and abs(dpitch) < tol:
                self.v.look = (0.0, 0.0)
                return
            step = TURN_RATE * self.dt
            self.v.look = (max(-step, min(step, dyaw)), max(-step, min(step, dpitch)))
            self.v.move = (0.0, 0.0)
            yield

    def stop(self):
        self.v.move = (0.0, 0.0)
        self.v.look = (0.0, 0.0)

    def set_held(self, action, on):
        (self.v.held.add if on else self.v.held.discard)(action)

    def goto(self, x, y, tol=0.4, run=False, crouch=False, nav=True, timeout=40.0, open_doors=True):
        self.goal_xy = (round(x, 1), round(y, 1))
        self.set_held("sprint", run)
        self.set_held("crouch", crouch)
        path = None
        if nav and not self.g.nav.walkable(x, y):
            c = self.g.nav.nearest_walkable(x, y, 6)
            if c is not None:
                x, y = self.g.nav.center(*c)            # goal inside furniture clearance: stand beside it
        if nav:
            path = self.g.nav.find_path((self.pos.x, self.pos.y), (x, y))
        if not path:
            path = [(x, y)]
        else:
            path[-1] = (x, y)
        t = 0.0
        last_p, stuck_t = Point3(self.pos), 0.0
        stalls = 0
        while path:
            t += self.dt
            if t > timeout:
                self.note(f"goto timeout -> ({x:.1f},{y:.1f}) at ({self.pos.x:.1f},{self.pos.y:.1f})")
                break
            if self.g.state != "play":
                self.stop()
                yield
                continue
            wx, wy = path[0]
            if math.hypot(wx - self.pos.x, wy - self.pos.y) < (tol if len(path) == 1 else 0.45):
                path.pop(0)
                continue
            if open_doors:
                door = self._blocking_door(wx, wy)
                if door is not None:
                    yield from self.open_door(door)
                    continue
            self._steer_to(wx, wy)
            stuck_t += self.dt
            if stuck_t > 1.2:
                if (self.pos - last_p).length() < 0.15:
                    stalls += 1
                    if stalls >= 4 and math.hypot(x - self.pos.x, y - self.pos.y) < 1.2:
                        self.note("close enough; giving up on exact stand point")
                        break
                    leaf = self._leaf_on_our_side() if stalls >= 2 else None
                    if leaf is not None:
                        yield from self._swing_leaf_away(leaf)
                        last_p, stuck_t = Point3(self.pos), 0.0
                        continue
                    self._nudge = -getattr(self, "_nudge", -1.0)
                    self.note(f"stuck near ({self.pos.x:.1f},{self.pos.y:.1f}); backing off")
                    self.v.move = (0.0, -1.0)
                    yield from self.wait(0.35)
                    self.v.move = (self._nudge, 0.0)
                    yield from self.wait(0.4)
                    if nav:
                        p2 = self.g.nav.find_path((self.pos.x, self.pos.y), (x, y))
                        if p2:
                            path = p2
                            path[-1] = (x, y)
                last_p, stuck_t = Point3(self.pos), 0.0
            yield
        self.stop()
        self.set_held("sprint", False)

    def _swing_leaf_away(self, leaf):
        """Pinned behind an open door leaf (the route grid does not know door panels): do what a player does --
        close it, then push it open again, which swings it away from us."""
        self.note(f"door {leaf.id} swung toward us; closing it and reopening it away")
        for _ in range(2):
            yield from self.look_at(leaf.center.x, leaf.center.y, leaf.center.z - 0.1, tol=6)
            self.v.press("interact")
            yield
            yield from self.wait(1.0)

    def _leaf_on_our_side(self):
        """An open door within reach whose panel has swung toward our side of the wall."""
        for d in self.g.doors.doors.values():
            if not d.is_open:
                continue
            c = d.center
            if math.hypot(c.x - self.pos.x, c.y - self.pos.y) > 1.6:
                continue
            # wall "x": +angle swings the panel toward +Y; wall "y": +angle swings it toward -X
            side = (self.pos.y - c.y) if d.wall == "x" else (c.x - self.pos.x)
            if side * d.angle > 0:
                return d
        return None

    def _blocking_door(self, wx, wy):
        for d in self.g.doors.doors.values():
            if d.is_open or not d.unlocked or d.lock in ("surface",):
                continue
            c = d.center
            if math.hypot(c.x - self.pos.x, c.y - self.pos.y) < 1.5:
                # door lies between us and the waypoint?
                a = Vec3(c.x - self.pos.x, c.y - self.pos.y, 0)
                b = Vec3(wx - self.pos.x, wy - self.pos.y, 0)
                if b.length() > 0.1 and a.dot(b) > 0:
                    return d
        return None

    def open_door(self, door):
        yield from self.look_at(door.center.x, door.center.y, door.center.z - 0.1, tol=6)
        self.v.press("interact")
        yield
        yield from self.wait(0.9)

    def interact(self, x, y, z, hold=0.0, close_doc=True):
        yield from self.look_at(x, y, z, tol=4)
        cur = self.g.interaction.current
        if hold > 0:
            self.set_held("interact", True)
            yield from self.wait(hold + 0.25)
            self.set_held("interact", False)
        else:
            self.v.press("interact")
            yield
        yield from self.wait(0.4)
        if close_doc and self.g.state == "document":
            yield from self.wait(2.2)          # time to read (and for footage)
            self.v.press("interact")
            yield
            yield from self.wait(0.3)
        if cur is not None:
            self.note(f"interacted: {cur.id} ({cur.prompt})")

    def stand_point(self, x, y, z, reach):
        """Walkable point nearest the target whose eye distance is within reach."""
        nav = self.g.nav
        best, bd = None, 1e9
        i0, j0 = nav.cell_of(x, y)
        R = int(2.0 / nav.cell)
        for i in range(max(0, i0 - R), min(nav.w, i0 + R + 1)):
            for j in range(max(0, j0 - R), min(nav.h, j0 + R + 1)):
                if not nav.walk[i, j]:
                    continue
                cx, cy = nav.center(i, j)
                d = math.sqrt((cx - x) ** 2 + (cy - y) ** 2 + (1.64 - z) ** 2)
                if d < bd:
                    best, bd = (cx, cy), d
        return best, bd

    def use(self, iid, hold=0.0, wait_after=0.0):
        it = self.g.interaction.items.get(iid)
        if it is None:
            self.note(f"unknown interactable {iid}")
            return
        x, y, z = it["pos"]
        sp, d = self.stand_point(x, y, z, it.get("radius", 2.0))
        if sp is None:
            self.note(f"no stand point for {iid}")
            return
        yield from self.goto(sp[0], sp[1], tol=0.2)
        yield from self.interact(x, y, z, hold=hold)
        if wait_after:
            yield from self.wait(wait_after)

    def flashlight(self, on):
        if self.g.player.flashlight.on != on and self.g.player.flashlight.owned:
            self.v.press("flashlight")
            yield
            yield from self.wait(0.1)

    # ------------------------------------------------------------------ routes
    def walk_route(self):
        yield from self.until(lambda: self.g.state == "play", 90, "play state")
        yield from self.goto(4.0, 2.0)
        yield from self.goto(1.5, 1.0)
        self.note("walk route done")
        self.g.quit()

    def full(self):
        g = self.g
        self.note("waiting for the opening cinematic")
        yield from self.until(lambda: g.state == "play", 120, "play state")
        self.note("control handed to player")
        yield from self.wait(1.0)
        # --- B-07
        yield from self.interact(2.2, 4.85, 1.05)                  # jammed door
        yield from self.wait(2.5)
        yield from self.use("i_tally", wait_after=1.8)
        yield from self.use("i_chart", wait_after=3.0)
        yield from self.use("i_recorder", wait_after=4.0)
        # --- examination room
        yield from self.use("i_flashlight", wait_after=2.5)
        yield from self.use("i_bandage_r2")
        yield from self.use("i_okafor_log")
        yield from self.use("i_xray", wait_after=4.0)
        # --- reception
        yield from self.goto(9.2, 5.9)
        yield from self.look_at(2.2, 5.6, 1.0)                     # the debris / handprints
        yield from self.wait(2.0)
        yield from self.goto(6.5, 7.6)
        yield from self.look_at(5.0, 12.0, 1.2)
        yield from self.wait(1.0)
        yield from self.use("i_battery_r3")
        yield from self.use("i_visitor_log")
        yield from self.use("i_sign", wait_after=3.0)
        yield from self.use("i_notice")
        yield from self.goto(14.6, 11.6)
        yield from self.interact(15.7, 11.6, 1.05)                 # maglocked door
        yield from self.wait(2.0)
        # --- maintenance corridor (darkness, footsteps above, steam)
        yield from self.goto(14.8, 6.4)
        yield from self.goto(17.5, 6.4)
        yield from self.goto(22.0, 6.4)
        yield from self.goto(25.0, 6.4)
        yield from self.wait(2.0)
        yield from self.goto(27.0, 6.3)
        yield from self.interact(27.0, 5.3, 1.05)                  # card reader (no card yet)
        yield from self.wait(2.0)
        # --- security office
        yield from self.goto(18.0, 6.3)
        yield from self.use("i_keycard", wait_after=2.0)
        yield from self.use("i_hale_memo")
        yield from self.use("i_reyes_memo", wait_after=6.0)
        yield from self.use("i_locker", wait_after=2.5)
        yield from self.use("i_diagram")
        if not g.inventory.has("keycard"):
            self.note("NO KEYCARD — cannot continue")
        # --- generator room
        yield from self.goto(18.0, 6.3)
        yield from self.goto(27.0, 6.3)
        yield from self.interact(27.0, 5.3, 1.05)                  # swipe keycard
        yield from self.wait(1.5)
        yield from self.goto(27.0, 4.2)
        yield from self.puzzle()
        self.note("power restored" if g.director.flags.get("power_on") else "POWER NOT RESTORED")
        yield from self.wait(8.0)
        yield from self.encounter_route(from_checkpoint=False)

    def puzzle(self):
        g = self.g
        yield from self.use("i_breaker")                           # open the breaker panel
        yield from self.until(lambda: g.state == "breaker", 3, "breaker UI")
        for lever in ("lever1", "lever2", "lever4"):               # MAIN off, A on, C on
            self.v.press(lever)
            yield
            yield from self.wait(0.6)
        self.v.press("pause")
        yield
        yield from self.wait(0.5)
        yield from self.use("i_gen_start", wait_after=5.0)         # pull the start lever
        yield from self.use("i_breaker")
        yield from self.until(lambda: g.state == "breaker", 3, "breaker UI")
        self.v.press("lever1")                                     # MAIN on
        yield
        yield from self.wait(0.8)
        self.v.press("pause")
        yield

    def encounter_route(self, from_checkpoint=True):
        """Attempt 1: approach her like a curious player, then flee to the exit.
        If she kills us, the checkpoint reloads and attempt 2 uses stealth."""
        g = self.g
        if from_checkpoint:
            yield from self.until(lambda: g.state == "play", 60, "play state")
            yield from self.wait(1.0)
        ok = g.enemies[0]
        self.deaths_before = getattr(self, "deaths_before", 0)
        g.events.on("death_screen", lambda **k: setattr(self, "deaths_before", self.deaths_before + 1))
        yield from self.flashlight(True)
        yield from self.goto(27.0, 4.4)
        yield from self.goto(27.0, 6.3)
        yield from self.goto(16.5, 6.4)
        yield from self.goto(14.6, 7.5)
        yield from self.goto(14.6, 11.6)
        yield from self.goto(17.0, 11.6)                           # into the quarantine chamber
        self.note("approaching the crying woman")
        yield from self.look_at(ok.pos.x, ok.pos.y, 0.9)
        yield from self.goto(18.4, 11.4, tol=0.3)
        yield from self.look_at(ok.pos.x, ok.pos.y, 0.9)
        yield from self.until(lambda: ok.state != "dormant", 10, "awakening")
        self.note(f"okafor: {ok.state} (she turns)")
        yield from self.look_at(ok.pos.x, ok.pos.y, 1.4)
        yield from self.until(lambda: ok.state == "chase", 7, "chase")
        self.note("attempt 1: RUN for the exit")
        deaths = self.deaths_before
        yield from self.flee_to_exit()
        if self.deaths_before > deaths or g.state != "play" or not g.doors.get("D8_quarantine_exit").is_open:
            self.note("attempt 1 failed; waiting for checkpoint reload")
            yield from self.until(lambda: g.state == "play" and ok.state == "dormant", 30, "reload")
            yield from self.wait(1.0)
            self.note("attempt 2: stealth (crouched, light off)")
            yield from self.sneak_to_exit(from_generator=True)
        yield from self.climb_stairs()

    def witness_route(self):
        """Category 1.1 evidence: walk up to Okafor (through the strip curtain), keep the flashlight and the
        camera on her through the whole awakening (plea, rise, '...Run.', transformation) and her attack."""
        g = self.g
        yield from self.until(lambda: g.state == "play", 60, "play state")
        yield from self.wait(1.0)
        ok = g.enemies[0]
        yield from self.flashlight(True)
        yield from self.goto(27.0, 4.4)
        yield from self.goto(27.0, 6.3)
        yield from self.goto(16.5, 6.4)
        yield from self.goto(14.6, 7.5)
        yield from self.goto(14.6, 11.6)
        yield from self.goto(17.0, 11.6)
        yield from self.flashlight(False)                 # sneak through the curtain without waking her
        yield from self.goto(20.75, 10.75, tol=0.25, crouch=True)
        self.set_held("crouch", False)
        yield from self.flashlight(True)
        self.note("witness: watching her")
        yield from self.look_at(ok.pos.x, ok.pos.y, 0.85)
        t = 0.0
        while ok.state != "chase" and t < 14.0:
            t += self.dt
            head_z = 0.85 if ok.state == "dormant" else min(1.5, 0.85 + ok.state_t * 0.25)
            yield from self.look_at(ok.pos.x, ok.pos.y, head_z, tol=2.0, timeout=self.dt)
            self.stop()
            yield
        self.note(f"witness: okafor {ok.state}")
        t = 0.0
        while t < 6.0:                     # keep looking while she comes at us
            t += self.dt
            yield from self.look_at(ok.pos.x, ok.pos.y, 1.45, tol=2.0, timeout=self.dt)
            self.v.move = (0.0, -0.5)      # back away slowly
            yield
        self.stop()
        self.note("witness route done")

    def _shove_if_close(self):
        ok = self.g.enemies[0]
        st = self.g.player.stats
        now = self.g.clock.get_frame_time()
        if (ok.pos - self.pos).length() < 1.7 and ok.state in ("chase", "attack") and st.stamina >= 33 \
                and now - getattr(self, "_last_shove", -9) > 1.3:
            self._last_shove = now
            yield from self.look_at(ok.pos.x, ok.pos.y, 1.2, tol=12, timeout=0.3)
            self.v.press("shove")
            yield
            self.note(f"shove (stamina {st.stamina:.0f}, okafor {ok.state})")

    def flee_to_exit(self):
        g = self.g
        ok = g.enemies[0]
        for wp in ((22.5, 14.6), (26.2, 14.4), (27.0, 14.0)):
            gen = self.goto(*wp, run=True, timeout=10)
            for _ in gen:
                if g.state != "play":
                    return
                yield from self._shove_if_close()
                yield
        # try to force the bar; shove her off when she closes in
        t = 0.0
        while t < 20 and g.state == "play" and not g.doors.get("D8_quarantine_exit").is_open:
            yield from self.look_at(27.7, 14.0, 1.05, tol=5, timeout=0.5)
            self.set_held("interact", True)
            hold = 0.0
            while hold < 2.8 and g.state == "play":
                hold += self.dt
                t += self.dt
                if (ok.pos - self.pos).length() < 1.6 and ok.state in ("chase", "attack"):
                    break
                yield
            self.set_held("interact", False)
            if g.doors.get("D8_quarantine_exit").is_open:
                break
            yield from self._shove_if_close()
            yield
        if g.doors.get("D8_quarantine_exit").is_open and g.state == "play":
            yield from self.goto(29.2, 14.0, run=True, nav=False)
            yield from self.goto(30.6, 13.6, run=True, nav=False)
            self.note(f"through the exit (health {g.player.stats.health:.0f}); okafor {ok.state}")

    def sneak_to_exit(self, from_generator=False):
        g = self.g
        ok = g.enemies[0]
        yield from self.flashlight(False)
        if from_generator:
            yield from self.goto(27.0, 4.4)
            yield from self.goto(27.0, 6.3)
            yield from self.goto(16.5, 6.4)
            yield from self.goto(14.6, 7.5)
        yield from self.goto(14.6, 11.6, crouch=True)
        yield from self.goto(16.6, 11.8, crouch=True)
        yield from self.goto(17.6, 15.0, crouch=True)
        yield from self.goto(26.2, 15.0, crouch=True, timeout=60)
        yield from self.goto(27.0, 14.0, crouch=True)
        self.set_held("crouch", False)
        self.note(f"forcing the exit bar (okafor {ok.state}, {(ok.pos - self.pos).length():.1f} m away)")
        yield from self.interact(27.7, 14.0, 1.05, hold=2.5)
        yield from self.until(lambda: g.doors.get("D8_quarantine_exit").is_open, 4, "exit open")
        yield from self.flashlight(True)
        yield from self.goto(29.2, 14.0, run=True, nav=False)
        yield from self.goto(30.6, 13.6, run=True, nav=False)
        self.note(f"through the exit; okafor {ok.state}")

    def climb_stairs(self):
        g = self.g
        yield from self.wait(3.0)
        for (x, y) in ((31.7, 12.9), (31.7, 9.0), (30.0, 8.8), (28.5, 9.0), (28.5, 13.0), (28.6, 14.9)):
            yield from self.goto(x, y, nav=False, tol=0.4, timeout=20)
        self.note(f"top landing z={self.pos.z:.2f}")
        yield from self.interact(28.6, 15.7, 4.65, hold=1.2)
        yield from self.until(lambda: g.state in ("ending", "done"), 6, "ending")
        self.note(f"state {g.state}")
        if g.continues_into_chapter2():
            yield from self.until(lambda: g.chapter == 2, 30, "chapter 2 hand-off")
            self.note(f"chapter {g.chapter}: state {g.state}")
            yield from self.c2_street_route()
            return
        yield from self.until(lambda: g.state == "done", 30, "chapter complete")

    # ------------------------------------------------------------------ Chapter 2 (C2-1 street)
    def _hostiles_near(self, r):
        crowd = getattr(self.g, "crowd", None)
        if crowd is None:
            return []
        out = []
        for a in crowd.agents:
            if a.state in ("chase", "attack") and (a.pos - self.pos).length() < r:
                out.append(a)
        return out

    def street_goto(self, x, y, run=False, crouch=False, timeout=45.0, shove=True):
        """goto() for the street: same input path, plus the reflex a player has when something grabs at
        them — turn and shove it away, then carry on."""
        self.goal_xy = (round(x, 1), round(y, 1))
        path = self.g.nav.find_path((self.pos.x, self.pos.y), (x, y)) or [(x, y)]
        path[-1] = (x, y)
        t = 0.0
        last_p, stuck_t = Point3(self.pos), 0.0
        while path and t < timeout:
            t += self.dt
            if self.g.state != "play":
                self.stop()
                yield
                continue
            close = self._hostiles_near(1.6) if shove else []
            if close and self.g.player.stats.stamina > 35:
                a = close[0]
                self.note(f"shoving {a.group}_{a.idx}")
                self.set_held("sprint", False)
                yield from self.look_at(a.pos.x, a.pos.y, a.pos.z + 1.3, tol=12, timeout=0.8)
                self.v.press("shove")
                yield
                yield from self.wait(0.25)
                continue
            chased = bool(self._hostiles_near(9.0))
            # sneak while unseen; once something is after him, run (loud, but a walker cannot outpace them)
            self.set_held("sprint", run or (chased and self.g.player.stats.stamina > 8))
            self.set_held("crouch", crouch and not chased)
            wx, wy = path[0]
            if math.hypot(wx - self.pos.x, wy - self.pos.y) < (0.5 if len(path) == 1 else 0.6):
                path.pop(0)
                continue
            self._steer_to(wx, wy)
            stuck_t += self.dt
            if stuck_t > 1.5:
                if (self.pos - last_p).length() < 0.2:
                    self.note(f"stuck near ({self.pos.x:.1f},{self.pos.y:.1f}); re-planning")
                    self.v.move = (0.0, -1.0)
                    yield from self.wait(0.3)
                    p2 = self.g.nav.find_path((self.pos.x, self.pos.y), (x, y))
                    if p2:
                        path = p2
                        path[-1] = (x, y)
                last_p, stuck_t = Point3(self.pos), 0.0
            yield
        self.stop()
        self.set_held("sprint", False)
        self.set_held("crouch", False)

    def c2_street_route(self):
        """Chapter 2, C2-1: the surface exit cinematic, the radio, the steps, Kessler Avenue to Gate 3."""
        g = self.g
        self.note("chapter 2: waiting for the surface exit cinematic")
        yield from self.until(lambda: g.state == "play", 150, "play state")
        self.note("control handed to player")
        yield from self.wait(1.5)
        yield from self.use("c2_radio", wait_after=1.0)
        yield from self.look_at(0.0, 60.0, 2.0, tol=4, timeout=3.0)
        yield from self.until(lambda: g.director.flags.get("objective_key") == "subway", 45, "subway objective")
        self.note(f"objective: {g.director.objective}")
        yield from self.wait(1.0)
        # down the steps, then the east pavement, crouched past the ones by the steps
        yield from self.street_goto(1.0, 110.5)
        yield from self.street_goto(1.0, 101.5)
        yield from self.street_goto(9.4, 92.0, crouch=True)
        yield from self.street_goto(9.6, 66.0, crouch=True)
        yield from self.look_at(-3.0, 60.0, 1.4, tol=5, timeout=2.0)
        yield from self.wait(0.8)
        yield from self.street_goto(9.4, 44.0, crouch=True)
        yield from self.street_goto(9.0, 30.0, crouch=True)
        # through the evacuation jam, keeping to the east pavement
        yield from self.street_goto(9.4, 12.0, crouch=True)
        yield from self.street_goto(9.4, -8.0, crouch=True)
        yield from self.street_goto(4.0, -24.0, crouch=True)
        yield from self.look_at(0.0, -52.0, 1.6, tol=5, timeout=2.5)
        yield from self.wait(2.0)
        yield from self.street_goto(0.6, -42.6, crouch=True)
        yield from self.use("c2_gate3", wait_after=2.0)
        if self._hostiles_near(14.0):
            yield from self.street_goto(9.4, -10.0, timeout=25.0)     # the gate is a dead end: break away north
        else:
            yield from self.look_at(-4.0, -52.0, 1.5, tol=5, timeout=2.0)
            yield from self.wait(3.0)
        self.note(f"route end: health={g.player.stats.health:.0f} hostile={g.crowd.hostile_count()} "
                  f"spoken={g.dialogue.spoken}")
        if g.args.quit_on_complete:
            g.quit()
