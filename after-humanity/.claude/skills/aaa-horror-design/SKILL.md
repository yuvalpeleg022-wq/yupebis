---
name: aaa-horror-design
description: Horror experience design for AFTER HUMANITY - pacing of tension and release, the horror director, scares, darkness and flashlight play, silence beats, Mourner behaviour as fear source, and measuring pacing from real play sessions. Use when designing or reviewing an encounter, a level beat, an ambient scare, a chapter's flow, or when asked whether a section is too flat, too busy or unfair.
---

# Horror design (AFTER HUMANITY)

## Activation
Use this skill when you:
- plan or review an encounter, scripted scare or ambient event (Chapter 1 `game/narrative/director.py`,
  Chapter 2 `game/narrative/chapter2.py` Chapter2Director);
- change darkness/light rules, flashlight behaviour or the infected's perception of light;
- need evidence that a play section is paced well (or is not) - use the pacing audit on a real session;
- write a design note for a new milestone (always check `docs/narrative/HORROR_DIRECTION.md` and `CANON.md` first).

## Project context (read before designing)
- Canon tone rules (`docs/narrative/CANON.md` §13): horror is quiet first, loud second - every loud moment is
  earned by silence; the infected (Mourners) are never comic and never purely monstrous - every Mourner was someone.
- Mourner perception (`game/ai/perception.py`, CANON §1.1): near-blind in darkness (dark_range 3.2 m), lit target
  11-12 m, a flashlight pointed at them 17 m, a lit torch not pointed at them 8.5 m, crouch x0.6-0.65. Hearing radii
  in `NOISE`: walk 4.5, sprint 12, crouch 1.4, door_slam 14, generator 25. **Light is a risk the player chooses.**
- Chapter 1 horror director: ambient tension layer `amb_tension_loop`, ambient sound events (`ambient_sound`
  EventBus events), hallucinations (`game/narrative/hallucination.py`, CANON §10: peripheral only in Chapter 1 -
  the figure vanishes when looked at).
- Chapter 2 (C2-1 slice): daylight street, infected visible at distance, PA broadcast every 55-80 s
  (`layout.json` `pa_speaker.interval`), ambient events with cooldowns, pen of infected behind Gate 3.
- Combat is deliberately weak (shove only): fear comes from being outnumbered and out-paced, see `survival-combat`.

## Design guidance
1. **Tension curve.** Alternate: explore (quiet, low threat) -> signal (sound, light change, document) -> threat
   (sighting, chase) -> release (safe room, cinematic, document). A play stretch longer than ~3 minutes with no
   signal or release reads as flat; deaths closer than 60 s apart read as a frustration loop.
2. **Signal before threat.** Every chase should be telegraphed by audio first (groan loop, crowd loop, footsteps
   above) - the street AI already caps positional groan loops at 3 (`LOOP_VOICES`), use them as the signal budget.
3. **Darkness is the mechanic.** Design spaces where the flashlight is needed to navigate but draws Mourners
   (beam_range 17 m). Never place a mandatory flashlight puzzle within sight of an active chaser without an
   escape route - that removes the choice.
4. **Silence beats.** Use `AudioManager.duck_ambience` before a scare; the opening cinematic drops all layers at
   33.4 s and hits the impact at 36.4 s - a 3 s silence. Keep that grammar.
5. **Mourners are people.** Behaviour shows grief (DORMANT kneeling and weeping, LUCID moments in Chapter 1) - a
   scare can be a Mourner *not* attacking. Never play them for laughs; no gore for its own sake.
6. **Fairness.** The player must be able to see or hear every death coming. Check sightlines with the
   perception ranges above; check escape with `survival-combat/scripts/combat_tables.py`.
7. **Bot ≠ player.** `game/bot/autoplay.py` plays fast and loud (sprint-heavy). Its sessions are a pacing
   regression baseline, not a player study.

## Reusable scripts
- `scripts/pacing_audit.py SESSION.json [--json out]` - from a FrameProfiler session (`profiling/*.json`) reports
  mode share (play / cinematic / document / dead / ending), play stretches, longest uninterrupted play, deaths and
  the gaps between them, threat events (player_hit, player_shove, alert/chase) and noise events per play minute;
  flags flat stretches (> 180 s), death loops (< 60 s) and truncated event lists.
  Verified on `profiling/session_20261204_021654.json` (full Chapter 1 bot run, low preset, 583 sampled seconds):
  80 % play, 15 % cinematic, 3 % documents, 12 play stretches, longest 171 s, median 27 s, 2 deaths 288 s apart,
  47 noise events per play minute; no flags except the 400-event truncation.
- Related: `psychological-audio/scripts/audio_audit.py` (loudness of scare sounds),
  `cinematic-director/scripts/cinematic_beats.py` (silence inside cinematics).

```bash
python3 .claude/skills/aaa-horror-design/scripts/pacing_audit.py profiling/session_20261204_021654.json
```

## Performance requirements
- Scares and ambient events must not hitch: no asset loads during play (preload in level setup), audio is cached
  by `AudioManager._cache`. Confirm with `game-performance-audit/scripts/summarize_session.py` (no hitch seconds
  at the event's timestamp).
- Ambient events are event-driven with cooldowns; never poll per frame for distant agents (see street tiers).

## Validation procedure
1. Run the bot route that covers the change (`--route full`, `encounter`, or `c2_street` with `--chapter 2`) and keep
   the session JSON.
2. `pacing_audit.py` before and after - compare longest play stretch, deaths, threat density.
3. Watch the recorded footage around each new beat; a scare must be audible and readable.
4. `narrative-continuity/scripts/canon_lint.py` for any new text; `combat_tables.py --check` for any tuning.

## Common failure modes
- A threat with no prior signal (unfair death) - add an audio cue 2-5 s ahead.
- Continuous ambient noise: the tension bed never stops, so the scare has no contrast - duck it first.
- Flashlight made useless (Mourners see it everywhere) or riskless (they ignore it) - keep the four sight ranges.
- Scripted scare that fires while the player looks away - gate on view direction like `hallucination.py`.
- Comic beats from animation glitches (sliding, T/A-pose, popping LODs) - these break horror more than any design
  flaw; check with `human-biomechanics` and `game-performance-audit`.

## Project constraints
- Do not change gameplay, narrative or level files during toolchain tasks; design notes go in `docs/`.
- Category 2 beyond C2-1 needs owner approval before any implementation.
- No real brands/places; Daniel's role in the outbreak is not revealed before Chapter 6.

## Acceptance criteria
- Every new beat lists its signal, threat and release, and the escape route.
- Pacing audit of the bot run shows no flat stretch > 180 s and no deaths < 60 s apart (or the exception is argued).
- Footage review confirms the beat reads as intended; regression tests stay 78/78.
