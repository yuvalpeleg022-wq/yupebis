# Horror direction — how Chapter 1 builds fear (implementation notes)

Principle (directive §8): fear from anticipation, uncertainty, vulnerability and sound — never from
unmotivated noise. Every loud moment in this slice has a cause the player can find.

| Beat | Implementation | Justification |
|---|---|---|
| Opening darkness, irregular heartbeat, distant metal | `narrative/cinematic.py` timeline | Daniel's body waking; Mourners on Sublevel A (later established by footsteps) |
| Silence before the impact | ambience ducked to 0 for 3 s (`audio.duck_ambience`) | "silence before dangerous encounters" |
| Impact on the B-07 door | positional SFX at the door + dust falling + camera trauma | ceiling collapse in Reception — the debris and the handprints are visible later |
| Flickering fluorescent (Exam) | `world/lights.py` "dying" pattern + ballast buzz | failing tube; the light the player first sees by |
| The girl at the end of the room | `narrative/hallucination.py`, peripheral-only, vanishes when looked at; moths | LETHE bleed-through; anchored to the child's raincoat (true detail) |
| Footsteps above | positional SFX above the player in the maintenance corridor | Mourners on Sublevel A (canon) |
| Steam burst | positional bang + hiss, steam particles, camera trauma, Daniel: "Just the pipes." | corroded valve; gauge in the red; the steam is visible afterwards |
| Moth drawing in the locker | ambience dips for 2.5 s, no hallucination | memory anchor: unexplained silence inside Daniel |
| Power restored | generator roar → maglocks clack through the walls → crying starts | the encounter is announced by sound minutes before it happens |
| The crying woman | dormant Mourner, facing away, hands over face; sob loop; "Please... don't let me hurt anyone." at 7 m | humanity first; the threat is her, not a monster |
| The turn | "Please..." → rises, turns, "...Run." (lucid) → chase; stinger | her last human act is a warning |
| Ambient director | every 35–75 s of calm: a distant impact/footsteps/door rattle at 7–14 m | the player never feels completely safe |
| Tension drone | layer fades in while hunted, out when safe | pacing: quiet periods are real |

## Mourner behaviour that reads as human
- She weeps constantly (positional sob loop) — the player can locate her by ear.
- She apologises mid-chase ("I'm sorry, I'm sorry...") and stops, clutching her head (lucid flicker,
  random, 16 s cooldown) — a real gameplay window.
- When she loses you she searches, calls "Where... where did you go...", then walks back to the
  quarantine chamber and kneels again — where she locked herself in so she couldn't hurt anyone.
- Light draws her (flashlight beam on her face wakes her faster; beam visibility range 17 m vs 3.2 m
  in darkness).
