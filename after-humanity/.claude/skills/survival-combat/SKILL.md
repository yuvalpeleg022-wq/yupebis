---
name: survival-combat
description: Survival-horror combat balance for AFTER HUMANITY - health, stamina, sprint and shove economy, enemy damage and attack cycles, i-frames, escape margins and group threat, derived from the shipped constants. Use when tuning player stats, enemy damage or speed, adding a weapon or defensive action, or judging whether an encounter is fair, too easy or a death trap.
---

# Survival combat (AFTER HUMANITY)

## Activation
Use this skill when you:
- change `game/player/stats.py`, `game/player/player.py` (shove), `game/config.py` speeds, or enemy constants in
  `game/ai/infected.py` / `game/ai/street.py`;
- design an encounter and need to know if the player can escape or survive it;
- plan new combat (melee weapon, items, healing) for later categories - `game/combat/` is an empty package today.

## Current combat model (verified from code)
| Player | Value |
|---|---|
| Health / stamina | 100 / 100 |
| Sprint cost / regen / regen delay | 17 per s / 15 per s (x0.6 below 35 health) / 1.0 s |
| Exhaustion | cannot sprint again until stamina >= 35 |
| I-frames after a hit | 0.6 s |
| Walk / sprint / crouch | 2.3 / 4.4 / 1.15 m/s |
| Shove | 32 stamina, 1.1 s cooldown, staggers the target, emits a `shove` noise (6 m) |

| Enemy | Damage | Chase m/s | Attack cycle | Hits to kill | Time to kill |
|---|---|---|---|---|---|
| Chapter 1 infected | 34 | 3.45 | 1.25 s + 0.6 s cooldown | 3 | 4.24 s |
| Street walker (Ch2) | 20 | 2.75 | 1.2 s + 0.5 s | 5 | 7.34 s |
| Street runner (1 in 4) | 20 | 3.5 | 1.2 s + 0.5 s | 5 | 7.34 s |

Escape (from 1.5 m, full stamina): sprint lasts 5.88 s; gap opened 7.1 m (Ch1), 11.2 m (walker), 6.8 m (runner);
after exhaustion a walking player is caught after 6.2 s / 24.9 s / 5.7 s, while sprint returns after 3.33 s - every
current enemy is escapable by a player who manages stamina. Full stamina buys 3 shoves, or 1 shove + 4.0 s of sprint.

**Group finding:** with 0.6 s i-frames and attackers arriving 0.25 s apart, two or three attackers kill **no faster
than one** (street x3: 5 hits land, 8 are swallowed by i-frames; same 7.34 s). Groups are dangerous only through
blocking and surrounding, not damage. Any horde design must decide whether that is intended.

## Design guidance
1. Fleeing must cost stamina: chase speed strictly between walk (2.3) and sprint (4.4).
2. Survival-horror lethality: no enemy kills from full health in fewer than 3 hits; the player always sees or hears
   the attack wind-up (HIT_TIME 0.52 s).
3. Shove is a resource decision (32 of 100 stamina) - do not make it free, do not make it a kill.
4. New weapons: express them in the same table (damage per swing, stamina, cooldown, stagger) and re-run the script;
   keep weapon noise in `perception.NOISE` so combat attracts more Mourners.
5. Healing items: compare heal amount with one enemy hit (20 / 34); a heal smaller than a hit is noise.
6. Difficulty presets (future) should scale damage and chase speed, never perception ranges (those are canon).

## Official / reference documentation
- Game feel and difficulty tuning (GDC Vault talks on survival-horror pacing): https://gdcvault.com/
- Panda3D task timing (dt): https://docs.panda3d.org/1.10/python/programming/tasks-and-events/tasks
- Project: `docs/narrative/HORROR_DIRECTION.md`, `docs/narrative/CANON.md` §1.1 (Mourner behaviour).

## Reusable scripts
- `scripts/combat_tables.py [--json out] [--check]` - imports the real constants (Stats, Player.SHOVE_*, config speeds,
  infected.py and street.py) and simulates time-to-kill with the shipped i-frame rule, groups of 2-3 attackers,
  escape margins and shove budget. `--check` exits 1 if: an enemy chases >= sprint speed, <= walk speed, or kills in
  fewer than 3 hits. Verified: all three enemy types pass, 0 violations (numbers above come from this script).
  Note: attack-state length and post-attack cooldown are literals inside the AI update functions (1.25/0.6 and
  1.2/0.5) - update the table in the script if those change.

```bash
python3 .claude/skills/survival-combat/scripts/combat_tables.py --check
```

## Performance requirements
- Combat logic stays O(agents near the player); damage checks run only in the ATTACK state at HIT_TIME.
- No per-frame allocations in hit detection; reuse vectors (as `infected.py` does with Vec3 math).

## Validation procedure
1. `combat_tables.py --check` before and after any tuning; attach both JSONs.
2. `python3 -m pytest tests/test_logic.py -q` (stats rules) and the full suite (78).
3. Bot `encounter` route and a manual note of deaths; `aaa-horror-design/scripts/pacing_audit.py` for death gaps.

## Common failure modes
- Runner speed tuned up past sprint speed -> unescapable chase (script catches).
- Damage raised so two hits kill -> reads as unfair in the dark (script catches < 3).
- Ignoring i-frames when reasoning about hordes (groups not more lethal - see finding).
- Stamina regen while sprinting due to update order - Stats.update handles sprint before regen; keep it.

## Project constraints
- No gameplay changes during toolchain work; tuning proposals go in a report for owner approval.
- Violence is grounded, not gory; Mourners were people (CANON §13.5).

## Acceptance criteria
- `--check` passes; tables in the design note come from the script output; regression suite 78/78.
