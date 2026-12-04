"""Chapter 2: infected in the open city (street Mourners) and the crowd manager.

C2-1 scope: initial infected presence on the first street, with the behaviours the later horde work
(Category 3) will build on.  Not the full horde AI.

Agents (StreetInfected), one per spawn in layout.json "infected":
  vista / street  on the playable avenue: IDLE, WANDER (around home), DORMANT (kneeling, weeping);
                  INVESTIGATE noises, CHASE on sight, ATTACK, STAGGER (shoved), SEARCH the last sighting,
                  then go back to wandering
  pen / beyond    contained behind the Gate 3 fence or the Marlow Street blockers: they never path into the
                  playable area; they turn toward and press against their barrier when they notice the player
  far             static, posed distance figures down the avenue beyond the checkpoint (LOD crowd)

Perception is the Chapter 1 model (game/ai/perception.py) with daylight: the target always counts as lit,
crouching shortens the range, vehicles and buildings block line of sight.  Hearing uses the same noise radii.

Scalability (StreetCrowd):
  - distance tiers: near (< NEAR m) every frame, mid (< MID m) at 5 Hz, far at 1 Hz; agents beyond
    HIDE m are not drawn
  - Actor LOD: full model (6.5k triangles) within LOD_SWITCH m, a 1.4k-triangle copy beyond, both driven
    by the same clips (one bundle per LOD); joint animation is throttled with distance (setLODAnimation)
  - path finding (A* on the nav grid) is budgeted to one request per frame; open-street pursuit steers
    directly when the grid line is clear
  - at most LOOP_VOICES positional groan loops play at once (the nearest agents)
"""
from __future__ import annotations

import math
import random

from direct.actor.Actor import Actor
from panda3d.core import BitMask32, BoundingSphere, Point3, Vec3

from .. import config as C
from ..config import CHARACTERS, path_str
from . import perception as P

IDLE, WANDER, DORMANT, FENCE, RISE, INVESTIGATE, CHASE, ATTACK, STAGGER, SEARCH, RETURN = (
    "idle", "wander", "dormant", "fence", "rise", "investigate", "chase", "attack", "stagger", "search", "return")
HOSTILE = (CHASE, ATTACK)
VARIANTS = ("s1", "s2", "s3", "s4")
SPEED = {WANDER: 0.7, INVESTIGATE: 1.25, CHASE: 2.75, SEARCH: 0.95, RETURN: 0.8, FENCE: 0.5}
RUNNER_CHASE = 3.5            # one in four is a runner: faster than walking pace, slower than a sprint
CLIP_SPEED = {"walk": 0.95, "run": 3.6}
ATTACK_RANGE = 1.3
HIT_RANGE = 1.75
HIT_TIME = 0.52
DAMAGE = 20.0
SIGHT = P.SightParams(fov_deg=115.0, dark_range=3.2, lit_range=12.0, beam_range=17.0, beam_glow_range=8.5,
                      crouch_factor=0.6)
NEAR, MID, HIDE = 40.0, 95.0, 170.0
LOD_SWITCH = 22.0
LOOP_VOICES = 3


class StreetInfected:
    def __init__(self, crowd, spawn: dict, group: str, idx: int):
        self.crowd = crowd
        self.game = crowd.game
        self.group = group
        self.idx = idx
        self.rng = random.Random(1000 + idx * 17)
        self.variant = VARIANTS[idx % len(VARIANTS)]
        self.actor = crowd.make_actor(self.variant)
        self.root = crowd.root.attach_new_node(f"inf_{group}_{idx}")
        self.actor.reparent_to(self.root)
        sc = self.rng.uniform(0.96, 1.04)
        self.actor.set_scale(sc)
        x, y = spawn["pos"][0], spawn["pos"][1]
        self.home = Point3(x, y, crowd.level.ground_z(x, y))
        self.home_h = float(spawn.get("h", 0.0))
        self.mode = spawn.get("mode", "idle")
        self.contained = group in ("pen", "beyond")
        self.region = crowd.region_for(group, self.home)
        self.runner = (not self.contained) and idx % 4 == 1
        self.voice = self.root.attach_new_node("voice")
        self.voice.set_z(1.5)
        self.events: list[str] = []
        self.anim = None
        self.blend: dict[str, float] = {}
        self.actor.enable_blend()
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self):
        self.pos = Point3(self.home)
        self.h = self.home_h
        self.path = []
        self.goal = None
        self.last_seen = None
        self.awareness = 0.0
        self.sees = False
        self.noise = None
        self.state_t = 0.0
        self.think_t = self.rng.uniform(0.0, 0.3)
        self.perceive_t = self.rng.uniform(0.0, 0.2)
        self.attack_hit = False
        self.cooldown = 0.0
        self.stun = 0.0
        self.push = Vec3(0, 0, 0)
        self.acc = 0.0
        self.alerted_t = 0.0
        self.stuck_t = 0.0
        start = {"dormant": DORMANT, "fence": FENCE, "wander": WANDER}.get(self.mode, IDLE)
        self.state = None
        self.set_state(start)
        self._apply()

    def set_state(self, s):
        if s == self.state:
            return
        prev = self.state
        self.state = s
        self.state_t = 0.0
        self.path = []
        if s == DORMANT:
            self.play("kneel_weep", blend=0.0 if prev is None else 0.4)
        elif s == RISE:
            self.play("kneel_rise", loop=False, blend=0.2)
        elif s == IDLE:
            self.play("search" if self.rng.random() < 0.4 else "idle", rate=self.rng.uniform(0.8, 1.1))
        elif s == FENCE:
            self.play("search", rate=self.rng.uniform(0.7, 1.0))
        elif s == WANDER:
            self.goal = None
            self.play("walk")
        elif s in (INVESTIGATE, SEARCH, RETURN):
            self.play("walk")
        elif s == CHASE:
            self.play("run" if self._chase_speed() > 2.0 else "walk")
        elif s == ATTACK:
            self.attack_hit = False
            self.play("attack", loop=False, blend=0.12)
        elif s == STAGGER:
            self.play("stagger", loop=False, blend=0.08)
        if prev is not None:
            self.events.append(s)

    def _chase_speed(self):
        if self.contained:
            return SPEED[FENCE]
        return RUNNER_CHASE if self.runner else SPEED[CHASE]

    # ------------------------------------------------------------------ animation
    def play(self, name, loop=True, rate=1.0, blend=0.25):
        a = self.actor
        if loop:
            a.loop(name)
        else:
            a.play(name)
        a.set_play_rate(rate, name)
        if blend <= 0.0 or self.crowd.cheap_blend:
            for k in list(self.blend):
                if k != name:
                    a.set_control_effect(k, 0.0)
                    a.stop(k)
            self.blend = {name: 1.0}
            a.set_control_effect(name, 1.0)
        else:
            self.blend.setdefault(name, 0.0)
            self.blend_time = blend
        self.anim = name

    def _update_blend(self, dt):
        if len(self.blend) <= 1:
            return
        step = dt / max(getattr(self, "blend_time", 0.25), 1e-3)
        done = []
        for k in list(self.blend):
            w = self.blend[k]
            w = min(1.0, w + step) if k == self.anim else max(0.0, w - step)
            self.blend[k] = w
            self.actor.set_control_effect(k, w)
            if w <= 0.0:
                done.append(k)
        for k in done:
            self.actor.stop(k)
            del self.blend[k]

    def _gait(self, speed):
        """Match the locomotion clip and its rate to the ground speed (no foot sliding)."""
        clip = "run" if speed > 2.0 else "walk"
        if self.anim not in ("walk", "run") or (self.anim != clip):
            self.play(clip, blend=0.2)
        self.actor.set_play_rate(max(0.35, speed / CLIP_SPEED[clip]), clip)

    # ------------------------------------------------------------------ senses
    def hear(self, pos, loudness, kind):
        if self.state in (ATTACK, STAGGER) or self.stun > 0:
            return
        if not P.can_hear((self.pos.x, self.pos.y), (pos[0], pos[1]), loudness, False):
            return
        self.noise = Point3(pos[0], pos[1], pos[2])
        if self.state in (IDLE, WANDER, SEARCH, RETURN):
            self.events.append(f"heard_{kind}")
            self.set_state(INVESTIGATE)
            self.goal = Point3(self.noise)
        elif self.state == DORMANT and loudness >= 7.0:
            self.events.append(f"heard_{kind}")
            self.set_state(RISE)
        elif self.state == FENCE:
            self.goal = Point3(self.noise)

    def _perceive(self):
        g = self.game
        pl = g.player
        if pl.stats.dead or not pl.enabled:
            self.sees = False
            return
        ppos = pl.controller.pos
        to = ppos - self.pos
        to.z = 0
        d = to.length()
        if d > 30.0:
            self.sees = False
            return
        fwd = (-math.sin(math.radians(self.h)), math.cos(math.radians(self.h)))
        rng = P.sight_range(SIGHT, 1.0, 0.0, -1.0, pl.controller.crouching)
        if self.state == DORMANT:
            rng *= 0.45                                   # head down, weeping
        seen = d < 1.4 or (d < rng and P.in_fov((self.pos.x, self.pos.y), fwd, (ppos.x, ppos.y), SIGHT.fov_deg))
        if seen and d > 1.4:
            eye = Point3(self.pos.x, self.pos.y, self.pos.z + 1.55)
            tgt = g.player.camera.eye_pos()
            r = g.world.ray_test_closest(eye, tgt, BitMask32.bit(C.BIT_WORLD))
            seen = not r.has_hit()
        self.sees = seen
        if seen:
            self.last_seen = Point3(ppos)

    # ------------------------------------------------------------------ helpers
    def _apply(self):
        self.root.set_pos(self.pos)
        self.root.set_h(self.h)

    def _turn_to(self, x, y, dt, rate=200.0):
        want = math.degrees(math.atan2(-(x - self.pos.x), y - self.pos.y))
        dh = (want - self.h + 180.0) % 360.0 - 180.0
        step = rate * dt
        self.h += max(-step, min(step, dh))
        return abs(dh)

    def _step(self, tx, ty, speed, dt, arrive=0.35):
        """Move toward (tx, ty) along the current facing; returns True when arrived."""
        dx, dy = tx - self.pos.x, ty - self.pos.y
        dist = math.hypot(dx, dy)
        if dist < arrive:
            return True
        off = self._turn_to(tx, ty, dt, 260.0 if self.state in HOSTILE else 150.0)
        k = max(0.0, math.cos(math.radians(min(off, 90.0))))
        v = speed * k
        hr = math.radians(self.h)
        mv = Vec3(-math.sin(hr), math.cos(hr), 0) * min(v * dt, dist) + self.crowd.separation(self) * dt
        self._move(mv)
        self._gait(v)
        return False

    def _move(self, mv):
        nx, ny = self.pos.x + mv.x, self.pos.y + mv.y
        ok = self.crowd.allowed(self, nx, ny)
        if not ok:
            if self.crowd.allowed(self, nx, self.pos.y):
                ny = self.pos.y
            elif self.crowd.allowed(self, self.pos.x, ny):
                nx = self.pos.x
            else:
                self.stuck_t += 0.1
                return
        self.pos = Point3(nx, ny, self.crowd.level.ground_z(nx, ny))

    def _follow(self, goal, speed, dt, arrive=0.45):
        """Direct steering when the grid line is clear, else a budgeted A* path."""
        cr = self.crowd
        if self.contained:
            gx, gy = cr.clamp_region(self, goal.x, goal.y)
            return self._step(gx, gy, speed, dt, arrive)
        if cr.line_clear(self.pos, goal):
            self.path = []
            return self._step(goal.x, goal.y, speed, dt, arrive)
        if not self.path or self.think_t <= 0.0:
            self.think_t = 0.8
            p = cr.request_path(self, goal)
            if p:
                self.path = p
        if self.path:
            wx, wy = self.path[0]
            if math.hypot(wx - self.pos.x, wy - self.pos.y) < 0.5:
                self.path.pop(0)
                if not self.path:
                    return math.hypot(goal.x - self.pos.x, goal.y - self.pos.y) < arrive
                wx, wy = self.path[0]
            self._step(wx, wy, speed, dt, 0.2)
            return False
        self._gait(0.0)
        return False

    def clamp_target(self, p):
        if self.contained:
            return self.crowd.clamp_region(self, p.x, p.y)
        return p.x, p.y

    def shoved(self, from_pos) -> bool:
        if self.state in (DORMANT, RISE) or self.stun > 0:
            return False
        d = self.pos - Point3(from_pos)
        d.z = 0
        if d.length_squared() > 1e-6:
            d.normalize()
        self.push = d * 2.6
        self.stun = 1.05
        self.set_state(STAGGER)
        self.game.audio.play(f"sfx_mourner_male_attack_{self.rng.randint(1, 2)}", 0.55, node=self.voice,
                             rate=self.rng.uniform(0.75, 0.9), min_dist=2.0)
        return True

    def _alert(self, why):
        if self.state in HOSTILE:
            return
        self.events.append(f"alert_{why}")
        self.awareness = 1.0
        if self.contained:
            self.set_state(FENCE)
            self.alerted_t = 12.0
            return
        if self.state == DORMANT:
            self.set_state(RISE)
            return
        self.set_state(CHASE)
        self.game.audio.play(f"sfx_mourner_male_attack_{self.rng.randint(1, 2)}", 0.9, node=self.voice,
                             rate=self.rng.uniform(0.85, 1.05), min_dist=3.0)
        self.crowd.on_alert(self)

    # ------------------------------------------------------------------ per frame
    def update(self, dt, perceive=True):
        self.state_t += dt
        self.think_t -= dt
        self.cooldown = max(0.0, self.cooldown - dt)
        self.alerted_t = max(0.0, self.alerted_t - dt)
        g = self.game
        ppos = g.player.controller.pos
        if perceive:
            self.perceive_t -= dt
            if self.perceive_t <= 0.0:
                self.perceive_t = 0.2
                self._perceive()
                if self.sees and self.state not in HOSTILE + (STAGGER, RISE):
                    d = (ppos - self.pos).length()
                    self.awareness += 0.2 * (2.6 if d < 6.0 else 1.4)
                    if self.awareness >= 1.0:
                        self._alert("sight")
                elif not self.sees:
                    self.awareness = max(0.0, self.awareness - 0.04)
        s = self.state
        if s == DORMANT:
            pass
        elif s == RISE:
            if self.state_t > 2.3:
                self.set_state(CHASE if self.awareness >= 1.0 or self.sees else INVESTIGATE)
                if self.state == INVESTIGATE:
                    self.goal = Point3(self.noise or ppos)
        elif s == IDLE:
            if self.state_t > self.rng.uniform(6.0, 14.0) and self.mode == "wander":
                self.set_state(WANDER)
        elif s == WANDER:
            if self.goal is None:
                self.goal = self.crowd.wander_point(self)
            if self.goal is None or self._follow(self.goal, SPEED[WANDER], dt) or self.state_t > 20.0:
                self.goal = None
                self.set_state(IDLE)
        elif s == FENCE:
            alert = self.alerted_t > 0 or self.sees
            if self.sees:
                self.alerted_t = max(self.alerted_t, 6.0)
            tgt = Point3(ppos) if alert else Point3(self.goal or self.home)
            gx, gy = self.clamp_target(tgt)
            if math.hypot(gx - self.pos.x, gy - self.pos.y) > 0.6:
                self._follow(Point3(gx, gy, 0), SPEED[FENCE] * (1.7 if alert else 1.0), dt, 0.6)
            else:
                if alert:
                    self._turn_to(ppos.x, ppos.y, dt)
                clawing = self.anim == "attack" and self.actor.get_anim_control("attack").is_playing()
                if alert and not clawing and self.rng.random() < dt * 0.5:
                    self.play("attack", loop=False, blend=0.15)       # clawing at the wire
                elif not clawing and self.anim != "search":
                    self.play("search", rate=0.85, blend=0.3)
        elif s == INVESTIGATE:
            if self.goal is None or self._follow(self.goal, SPEED[INVESTIGATE], dt) or self.state_t > 16.0:
                self.set_state(SEARCH)
        elif s == CHASE:
            if g.player.stats.dead:
                self.set_state(SEARCH)
            else:
                target = Point3(ppos) if self.sees or self.state_t < 1.5 else (self.last_seen or Point3(ppos))
                d = (ppos - self.pos).length()
                if d < ATTACK_RANGE and self.cooldown <= 0.0 and abs(ppos.z - self.pos.z) < 1.2:
                    self.set_state(ATTACK)
                else:
                    arrived = self._follow(target, self._chase_speed(), dt, 0.6)
                    if not self.sees and (arrived or self.state_t > 25.0) and \
                            (self.last_seen is None or (self.pos - self.last_seen).length() < 1.2):
                        self.set_state(SEARCH)
        elif s == ATTACK:
            self._turn_to(ppos.x, ppos.y, dt, 220.0)
            if not self.attack_hit and self.state_t >= HIT_TIME:
                self.attack_hit = True
                d = (ppos - self.pos).length()
                if d < HIT_RANGE and not g.player.stats.dead:
                    g.player.take_hit(DAMAGE, self.pos)
                    self.events.append("hit_player")
            if self.state_t > 1.2:
                self.cooldown = 0.5
                self.set_state(CHASE)
        elif s == STAGGER:
            self.stun -= dt
            k = max(0.0, self.stun / 1.05)
            self._move(self.push * dt * k)
            if self.stun <= 0.0:
                self.set_state(CHASE)
        elif s == SEARCH:
            if self.state_t < 4.5:
                if self.anim != "search":
                    self.play("search", blend=0.3)
                self.h += math.sin(self.state_t * 1.3) * 25.0 * dt
            else:
                self.set_state(RETURN)
        elif s == RETURN:
            if self._follow(self.home, SPEED[RETURN], dt, 0.8) or self.state_t > 40.0:
                self.set_state(IDLE if self.mode != "dormant" else DORMANT)
        self._apply()
        self._update_blend(dt)


class StreetCrowd:
    """Owns the street infected: spawning, distance tiers, path budget, separation, voices, far crowd."""

    def __init__(self, game, level, nav):
        self.game = game
        self.level = level
        self.nav = nav
        self.root = level.root.attach_new_node("infected")
        self.cheap_blend = game.settings.quality == "low"
        self.agents: list[StreetInfected] = []
        self.path_budget = 1
        self.path_requests = 0
        self.alerts = 0
        self.tier_counts = {"near": 0, "mid": 0, "far": 0, "hidden": 0}
        inf = level.data["infected"]
        i = 0
        for group in ("vista", "street", "pen", "beyond"):
            for sp in inf.get(group, []):
                self.agents.append(StreetInfected(self, sp, group, i))
                i += 1
        self.far_figures = self._far_crowd(inf.get("far", []))
        self._acc = {}
        self.voices: dict[int, str] = {}
        self._voice_t = 0.0
        pen = [a for a in self.agents if a.group == "pen"]
        self.pen_center = None
        if pen:
            cx = sum(a.home.x for a in pen) / len(pen)
            cy = sum(a.home.y for a in pen) / len(pen)
            self.pen_center = self.root.attach_new_node("pen_voice")
            self.pen_center.set_pos(cx, cy, 1.5)

    # ------------------------------------------------------------------ assets
    def make_actor(self, variant):
        d = CHARACTERS / "street_infected"
        hi, lo = d / f"street_{variant}.glb", d / f"street_{variant}_lo.glb"
        # One bundle per LOD: with merged LOD bundles the near model kept its rest pose under GPU skinning (the
        # animation drove only the far copy's joints).  Only the LOD being drawn is animated, so this costs nothing.
        a = Actor(mergeLODBundles=False)
        a.set_lod_node()
        a.add_lod("hi", LOD_SWITCH, 0.0)
        a.add_lod("lo", 1000.0, LOD_SWITCH)
        a.load_model(path_str(hi), lodName="hi")
        a.load_model(path_str(lo), lodName="lo")
        a.set_center(Point3(0, 0, 1.0))
        a.set_lod_animation(60.0, 18.0, 0.15)
        for gn in a.find_all_matches("**/+GeomNode"):
            gn.node().set_bounds(BoundingSphere(Point3(0, 0, 0.95), 1.6))
            gn.node().set_final(True)
        try:
            from ..characters.materials import apply_character_materials
            apply_character_materials(a, self.game.settings.preset)
        except ImportError:
            pass
        a.set_two_sided(False)
        return a

    def _far_crowd(self, spots):
        """Static, posed LOD figures far down the avenue (no animation, no AI)."""
        out = []
        rng = random.Random(77)
        d = CHARACTERS / "street_infected"
        for k, (x, y) in enumerate(spots):
            v = VARIANTS[k % len(VARIANTS)]
            a = Actor(path_str(d / f"street_{v}_lo.glb"))
            a.reparent_to(self.root)
            a.set_pos(x, y, self.level.ground_z(x, y))
            a.set_h(rng.uniform(0, 360))
            a.pose(rng.choice(["idle", "search", "walk"]), rng.randint(0, 30))
            for gn in a.find_all_matches("**/+GeomNode"):
                gn.node().set_bounds(BoundingSphere(Point3(0, 0, 0.95), 1.6))
                gn.node().set_final(True)
            out.append(a)
        return out

    # ------------------------------------------------------------------ movement rules
    def region_for(self, group, home):
        if group == "pen":
            return (-11.5, -57.0, 11.5, -45.3)          # between the Gate 3 fence and the cargo truck
        if group == "beyond":
            return (home.x - 5.0, home.y - 5.0, home.x + 5.0, home.y + 5.0)
        return None

    def clamp_region(self, a, x, y):
        r = a.region
        return min(max(x, r[0]), r[2]), min(max(y, r[1]), r[3])

    def allowed(self, a, x, y):
        if a.contained:
            r = a.region
            return r[0] <= x <= r[2] and r[1] <= y <= r[3]
        return self.nav.walkable(x, y)

    def line_clear(self, p, goal):
        nav = self.nav
        a = nav.cell_of(p.x, p.y)
        b = nav.cell_of(goal.x, goal.y)
        if not (0 <= a[0] < nav.w and 0 <= a[1] < nav.h and 0 <= b[0] < nav.w and 0 <= b[1] < nav.h):
            return False
        if not nav.walk[b[0], b[1]]:
            return False
        try:
            return nav.line_clear(a, b)
        except IndexError:
            return False

    def request_path(self, a, goal):
        if self.path_budget <= 0:
            return None
        self.path_budget -= 1
        self.path_requests += 1
        return self.nav.find_path((a.pos.x, a.pos.y), (goal.x, goal.y), max_nodes=6000)

    def wander_point(self, a):
        if a.contained:
            r = a.region
            return Point3(a.rng.uniform(r[0], r[2]), a.rng.uniform(r[1], r[3]), 0)
        p = self.nav.random_walkable(a.rng, near=(a.home.x, a.home.y), radius=6.0)
        return Point3(p[0], p[1], 0) if p else None

    def separation(self, a):
        v = Vec3(0, 0, 0)
        for b in self.agents:
            if b is a:
                continue
            dx, dy = a.pos.x - b.pos.x, a.pos.y - b.pos.y
            d2 = dx * dx + dy * dy
            if 1e-6 < d2 < 0.64:
                d = math.sqrt(d2)
                v += Vec3(dx / d, dy / d, 0) * (0.8 - d) * 2.5
        return v

    def on_alert(self, src):
        """Group alerting: agents within 9 m that are not already hunting come to look."""
        self.alerts += 1
        for b in self.agents:
            if b is src or b.contained or b.state in HOSTILE + (STAGGER,):
                continue
            if (b.pos - src.pos).length() < 9.0:
                if b.state == DORMANT:
                    b.set_state(RISE)
                elif b.state in (IDLE, WANDER, SEARCH, RETURN):
                    b.goal = Point3(src.pos)
                    b.set_state(INVESTIGATE)

    # ------------------------------------------------------------------ per frame
    def update(self, dt, perceive=True):
        cam = self.game.base.camera.get_pos(self.game.base.render)
        self.path_budget = 1
        counts = {"near": 0, "mid": 0, "far": 0, "hidden": 0}
        for a in self.agents:
            d = math.hypot(a.pos.x - cam.x, a.pos.y - cam.y)
            hostile = a.state in HOSTILE + (STAGGER, RISE)
            if d < NEAR or hostile:
                tier, period = "near", 0.0
            elif d < MID:
                tier, period = "mid", 0.2
            else:
                tier, period = "far", 1.0
            if d > HIDE and not hostile:
                if not a.root.is_hidden():
                    a.root.hide()
                counts["hidden"] += 1
            elif a.root.is_hidden():
                a.root.show()
            counts[tier] += 1
            if period <= 0.0:
                a.update(dt, perceive)
            else:
                acc = self._acc.get(a.idx, 0.0) + dt
                if acc >= period:
                    a.update(acc, perceive)
                    acc = 0.0
                self._acc[a.idx] = acc
        self.tier_counts = counts
        self._voices(dt, cam)

    def _voices(self, dt, cam):
        au = self.game.audio
        self._voice_t -= dt
        if self._voice_t > 0:
            return
        self._voice_t = 0.5
        live = [a for a in self.agents if a.group != "pen" and not a.root.is_hidden()]
        live.sort(key=lambda a: (a.pos - cam).length())
        want = {a.idx for a in live[:LOOP_VOICES] if (a.pos - cam).length() < 28.0}
        for idx in list(self.voices):
            if idx not in want:
                au.layer_stop(self.voices.pop(idx), 1.5)
        for a in live[:LOOP_VOICES]:
            if a.idx in want and a.idx not in self.voices:
                key = f"inf_voice_{a.idx}"
                au.layer(key, "sfx_mourner_male_loop", 0.55, fade=1.5, node=a.voice, min_dist=2.0)
                self.voices[a.idx] = key
        if self.pen_center is not None and "pen" not in self.voices.values():
            au.layer("pen", "sfx_mourners_crowd_loop", 0.9, fade=3.0, node=self.pen_center, min_dist=6.0)
            self.voices[-1] = "pen"

    def reset(self):
        for a in self.agents:
            a.reset()

    def hostile_count(self):
        return sum(1 for a in self.agents if a.state in HOSTILE)

    def stats(self):
        return dict(agents=len(self.agents), far_figures=len(self.far_figures), tiers=dict(self.tier_counts),
                    path_requests=self.path_requests, alerts=self.alerts)

    def destroy(self):
        for k in list(self.voices.values()):
            self.game.audio.layer_stop(k, 0.5)
        for a in self.agents:
            a.actor.cleanup()
        for f in self.far_figures:
            f.cleanup()
        self.root.remove_node()
