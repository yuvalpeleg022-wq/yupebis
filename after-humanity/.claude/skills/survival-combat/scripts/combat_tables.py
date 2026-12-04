#!/usr/bin/env python3
"""Derive the survival-combat balance tables from the shipped constants (no window, no hand-copied numbers).

    python3 combat_tables.py [--json out.json] [--check]

Reads the values straight from the game modules - Stats (game/player/stats.py), Player.SHOVE_* (player.py),
movement speeds (config.py) and both enemy types (game/ai/infected.py = Chapter 1 Okafor-type infected,
game/ai/street.py = Chapter 2 street Mourners) - and simulates with the shipped rules:
  - hits to kill and time to kill from full health when an enemy attacks continuously
    (attack state length + cooldown, damage lands at HIT_TIME, i-frames INVULN_AFTER_HIT)
  - two / three attackers: i-frames swallow hits that land inside 0.6 s, so groups are LESS than additive
  - escape: sprint duration from full stamina (MAX / SPRINT_COST), gap opened on each enemy speed,
    whether the enemy catches up after exhaustion while the player walks
  - shoves available from full stamina and stamina left for sprinting after one shove
--check exits 1 when a design invariant from docs/narrative/HORROR_DIRECTION.md / CANON breaks:
  sprint must out-run every chaser, walking must NOT out-run a chaser (fleeing must cost stamina),
  no single enemy may kill from full health in fewer than 3 hits.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from panda3d.core import load_prc_file_data  # noqa: E402

load_prc_file_data("", "window-type none\naudio-library-name null\nnotify-level fatal")

from game import config as C                  # noqa: E402
from game.ai import infected as CH1           # noqa: E402
from game.ai import street as ST              # noqa: E402
from game.player.player import Player         # noqa: E402
from game.player.stats import Stats           # noqa: E402

ENEMIES = {
    # name: (damage, chase speed, attack range, hit time, attack state length, cooldown after attack)
    "ch1_infected": (CH1.DAMAGE, CH1.SPEED[CH1.CHASE], CH1.ATTACK_RANGE, 0.52, 1.25, 0.6),
    "street_walker": (ST.DAMAGE, ST.SPEED[ST.CHASE], ST.ATTACK_RANGE, ST.HIT_TIME, 1.2, 0.5),
    "street_runner": (ST.DAMAGE, ST.RUNNER_CHASE, ST.ATTACK_RANGE, ST.HIT_TIME, 1.2, 0.5),
}
# attack state length / cooldown are literals in infected.py (state_t >= 1.25, cooldown 0.6) and street.py
# (state_t > 1.2, cooldown 0.5); re-read them if those functions change.


def time_to_kill(attackers, horizon=60.0, dt=0.01):
    """attackers: list of (damage, hit_time, cycle, phase).  Returns (hits landed, hits swallowed, seconds)."""
    s = Stats()
    t, landed, swallowed = 0.0, 0, 0
    nxt = [ph + ht for (_, ht, _, ph) in attackers]
    while t < horizon and not s.dead:
        for k, (dmg, ht, cyc, _) in enumerate(attackers):
            if t >= nxt[k]:
                if s.damage(dmg):
                    landed += 1
                else:
                    swallowed += 1
                nxt[k] += cyc
        s.update(dt, False)
        t += dt
    return landed, swallowed, round(t, 2) if s.dead else None


def escape(enemy_speed, start_gap=1.5):
    sprint_s = Stats.MAX_STAMINA / Stats.SPRINT_COST
    gap = start_gap + (C.SPRINT_SPEED - enemy_speed) * sprint_s
    walk_delta = C.WALK_SPEED - enemy_speed
    recover_s = Stats.REGEN_DELAY + Stats.EXHAUST_RECOVER / Stats.REGEN
    caught_after = gap / -walk_delta if walk_delta < 0 else None
    return {"sprint_seconds": round(sprint_s, 2), "gap_after_sprint_m": round(gap, 1),
            "walk_minus_enemy_mps": round(walk_delta, 2),
            "seconds_until_caught_walking": round(caught_after, 1) if caught_after else None,
            "seconds_until_can_sprint_again": round(recover_s, 2),
            "survives_recovery": caught_after is None or caught_after > recover_s}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    out = {"player": {"health": Stats.MAX_HEALTH, "stamina": Stats.MAX_STAMINA, "sprint_cost": Stats.SPRINT_COST,
                      "regen": Stats.REGEN, "regen_delay": Stats.REGEN_DELAY, "invuln": Stats.INVULN_AFTER_HIT,
                      "walk": C.WALK_SPEED, "sprint": C.SPRINT_SPEED, "crouch": C.CROUCH_SPEED,
                      "shove_cost": Player.SHOVE_COST, "shove_cooldown": Player.SHOVE_COOLDOWN,
                      "shoves_from_full": int(Stats.MAX_STAMINA // Player.SHOVE_COST),
                      "sprint_s_after_one_shove": round((Stats.MAX_STAMINA - Player.SHOVE_COST) / Stats.SPRINT_COST, 2)},
           "enemies": {}, "groups": {}, "violations": []}
    for name, (dmg, spd, rng, ht, length, cd) in ENEMIES.items():
        cyc = length + cd
        landed, _, ttk = time_to_kill([(dmg, ht, cyc, 0.0)])
        e = {"damage": dmg, "chase_speed": spd, "attack_range": rng, "attack_cycle_s": round(cyc, 2),
             "hits_to_kill": landed, "time_to_kill_s": ttk, "dps": round(dmg / cyc, 1),
             "sprint_margin_mps": round(C.SPRINT_SPEED - spd, 2), "escape": escape(spd)}
        out["enemies"][name] = e
        if spd >= C.SPRINT_SPEED:
            out["violations"].append(f"{name}: chase {spd} >= sprint {C.SPRINT_SPEED}")
        if spd <= C.WALK_SPEED:
            out["violations"].append(f"{name}: chase {spd} <= walk {C.WALK_SPEED} (fleeing costs nothing)")
        if landed < 3:
            out["violations"].append(f"{name}: kills in {landed} hits")
    for name in ("street_walker", "ch1_infected"):
        dmg, _, _, ht, length, cd = ENEMIES[name]
        for n in (2, 3):
            # attackers arrive 0.25 s apart: the i-frame window (0.6 s) swallows overlapping hits
            landed, swallowed, ttk = time_to_kill([(dmg, ht, length + cd, 0.25 * k) for k in range(n)])
            out["groups"][f"{name}_x{n}"] = {"hits_landed": landed, "hits_swallowed_by_iframes": swallowed,
                                             "time_to_kill_s": ttk}
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))
    sys.exit(1 if a.check and out["violations"] else 0)


if __name__ == "__main__":
    main()
