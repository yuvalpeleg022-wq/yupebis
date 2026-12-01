# AFTER HUMANITY — Chapter 1: THE AWAKENING

**Screenplay, dialogue and cinematic script — vertical slice v1.0**
Runtime target: 5–10 minutes of play. All lines in this document are implemented in `content/dialogue/chapter1.json`.

Format notes: `[CINE]` = in-engine cinematic (player input locked). `[PLAY]` = gameplay. `[SFX]`, `[VO]`, `[SUB]` (subtitle), `[OBJ]` (objective text), `[HAL]` (hallucination, see CANON §10).

---

## SCENE 1 — B-07 RECOVERY ROOM — [CINE] "Waking"

**FADE IN FROM BLACK.** Nothing. For four full seconds, nothing.

`[SFX]` A heartbeat — irregular, too slow, then a double beat.
`[SFX]` Far away, through concrete: metal striking metal. Three impacts. A pause. One more.
`[SFX]` Close by: a broken patient monitor, its alarm reduced to a strangled two-tone chirp. An infusion pump clicking on an empty line.

**EYES OPEN.** The screen opens like an eyelid — blurred slit, then closes. Opens again, longer.

A ceiling. Stained acoustic tiles. One tile missing; black space above. A red emergency lamp on the wall paints everything the colour of the inside of an eyelid.

`[SFX]` Daniel's breathing — shallow, catching.

**DANIEL tries to sit up.** The camera lifts, fails, falls back. Lifts again, slower, with a groan, and makes it — swinging round to the edge of the bed. The room tilts and steadies.

He looks down at **his hands**. Raises them into the red light. Turns them over. An IV cannula taped into the back of the left hand; a hospital wristband with the name scratched off.

`[SFX]` His breathing: faster. Irregular.

He looks around: a metal bed frame; a stand with an empty IV bag; a clipboard; a steel tray beside the bed. On the tray, **a small portable cassette recorder**. Its red LED is blinking.

`[SFX]` CLICK. Tape hiss.

`[VO — RECORDER, heavily distorted, male, impossible to identify]`
> Daniel... if you're hearing this, don't try to remember. There is a reason you wanted to forget.

`[SFX]` CLICK. The tape stops.

**DANIEL** *(hoarse; first words in a long time)*
> Who are you?

**Silence.** The monitor chirp has stopped. The heartbeat is gone from the mix. Three seconds of room tone, nothing more.

`[SFX]` **BOOM.** A heavy impact against the locked door to the north — metal and concrete, close, enormous. Dust sifts from the ceiling.

Daniel's head snaps toward the door. The camera holds there, breathing.

*(No cut. The camera's final position is the player's starting view. Input unlocks.)*

`[OBJ]` **Find a way out.**
`[SUB/hint, 3 s]` *Move: W A S D · Look: Mouse · Interact: E*

---

## SCENE 2 — B-07 — [PLAY] "The Room"

Interactables:

| Object | Prompt | Result |
|---|---|---|
| North door | Try door | `[SFX]` handle rattles; something heavy shifts on the other side. **DANIEL:** *"It's jammed. Something's piled against it."* |
| Recorder | Play | Replays the line. On second use: **DANIEL** *(quietly)*: *"...'You wanted.' Not 'he wanted'. You."* Adds item **Cassette Recorder** (key item). |
| Clipboard (chart) | Read | Document **Patient Chart** (see Documents). **DANIEL:** *"Patient K. Procedure L. Day one hundred and seventeen."* |
| Bed rail | Examine | Two short lines scratched into the paint, deep, with something hard. **DANIEL:** *"Someone was counting."* |
| East door (ajar) | Open | Leads to Examination Room. |

---

## SCENE 3 — EXAMINATION ROOM — [PLAY] "Light"

Dim. A single fluorescent tube stutters on and off; when it is off the room is nearly black.

`[SFX]` The tube's ballast buzzes and ticks with each flicker. A tap drips.

- **Cabinet (drawer):** **Flashlight** pickup. **DANIEL:** *"Please work."* `[SFX]` click — it works. `[OBJ]` updates: **Explore the facility. Find a way to the surface.** Hint: *Flashlight: F*
- **Desk:** Document **Shift Log — M. Okafor**.
- **Medical cabinet:** **Bandage** ×1.
- **X-ray light box (wall):** dead. On examine with flashlight: a brain scan with a dark, precise lesion pattern — **DANIEL:** *"That's not damage. That's surgical. Someone did that on purpose."*
- **North door:** to Reception.

---

## SCENE 4 — RECEPTION — [PLAY] "Sublevel B"

The waiting area of a clinic forty metres underground. Ceiling panels have collapsed in the north-west corner onto the door to B-07: a slope of tiles, insulation and a fallen steel beam. On *this* side of B-07's door: **bloody handprints**, smeared downward. Someone was trying to get *in*.

**DANIEL** *(seeing the debris, then the handprints)*
> That was what I heard. ...That's not.

- Wall sign: **CALDER INSTITUTE — SUBLEVEL B — CLINICAL RECOVERY**. **DANIEL:** *"Calder Institute... Why do I know that name?"*
- **Reception desk:** Document **Visitor Log** ("MORGAN, S. — DENIED", repeated across four weeks).
- **Notice board:** Document **Shelter-in-Place Directive** (Directorate notice, dated 2040-08-11).
- **Elevator:** dead. Call button unlit. **DANIEL:** *"No power."*
- **East door (to Quarantine):** red maglock light. *"Magnetic lock. Locked down — needs power."*
- **East door (to Maintenance):** opens.
- `[OBJ]` **Restore emergency power.**

`[HAL #1 — "The Girl at the End of the Room"]` *(trigger: first time the player looks toward the waiting area with the flashlight off for 2 s)*
Grammar: ambient sound dips, a faint ringing, slight cold shift. At the far end of the waiting chairs, for less than a second, **the small silhouette of a child** standing very still. When the player looks directly at it, it is a coat hanging on a stand. Moths lift off the coat and scatter into the light. The four-note motif plays once, very quietly, buried in the ventilation hum.
*(True detail: the coat is a child's yellow raincoat on the coat stand. In Chapter 2 the same raincoat is in Emily's room.)*

---

## SCENE 5 — MAINTENANCE CORRIDOR — [PLAY] "Dark"

Narrow, low, long. Cable trays, pipes, condensation. Caged bulbs, most dead. Without the flashlight this space is nearly black. Puddles echo footsteps.

`[SFX]` Ventilation moan. Water. Somewhere above, slow footsteps cross the ceiling and stop. *(Real: there are Mourners on Sublevel A. They are never seen in this chapter.)*

**Scripted scare — justified:** halfway along, a pressure valve on a corroded pipe **vents** with a violent hiss and a metallic BANG as the player passes, blasting steam across the corridor. *(Cause visible: the pipe gauge is in the red; the player can see the steam afterwards.)*
**DANIEL** *(breathing hard)*: *"Just the pipes. Just the pipes."*

- South door: **Security Office** (opens).
- South door: **Generator Room** — card reader (battery-powered, amber light). *"Card reader. It's still got battery."*

---

## SCENE 6 — SECURITY OFFICE — [PLAY] "Reyes"

A small office. Two desks, a bank of dead CCTV monitors, lockers, a cot someone slept on for weeks. A dried brown trail runs from the door to the cot. On the cot: a security jacket, folded with care. A wedding ring placed on top.

- **Desk:** **Security Keycard (Level 2)** — *"OKAFOR, M. — CLINICAL STAFF"*. **DANIEL:** *"Okafor. The nurse from the log."*
- **Desk:** Document **Memo — V. Hale**.
- **Voice recorder (on cot):** Audio log **Reyes — Memo 14**.
- **Locker:** **Bandage**; and taped inside the door — **a child's crayon drawing of a moth**. **DANIEL** *(a long beat)*: *"...Hm."* *(The game's first true memory anchor. No hallucination — just a long, unexplained silence in Daniel. Ambient sound dips for two seconds.)*
- **Wall:** Maintenance diagram — *"EMERGENCY POWER RESTORE: 1. Main breaker OFF. 2. Bus A ON, Bus C ON. 3. Start generator. 4. Main breaker ON."* (Puzzle solution, also in document **Restore Procedure**.)
- `[OBJ]` **Use the keycard to enter the Generator Room.**

---

## SCENE 7 — GENERATOR ROOM — [PLAY] "Power"

Large, cold, industrial. Diamond-plate floor, a diesel generator the size of a car, fuel lines, a breaker panel with four big levers: **MAIN**, **BUS A**, **BUS B**, **BUS C**.

Puzzle: set MAIN off → A on, C on (B off — Bus B feeds the flooded Sublevel C; switching it on trips the panel with a shower of sparks and resets the board) → pull the generator start lever → MAIN on.

On success:
`[SFX]` The generator coughs, catches, ROARS. Lights stutter on across the facility. Distant maglocks release — clack, clack, clack — through the walls.
`[SFX]` Then the roar settles to a heavy drone. And under it, from somewhere east, faint: **crying.**

**DANIEL** *(listening)*
> ...Someone's alive.

`[OBJ]` **Find the emergency exit.**
*(Checkpoint saved.)*

---

## SCENE 8 — RECEPTION / QUARANTINE APPROACH — [PLAY] "Crying"

Power changes Reception: fluorescent tubes flicker, a ceiling TV wakes up to a looping emergency broadcast — the screen dark, the audio a calm synthetic voice:

`[VO — EMERGENCY BROADCAST]`
> This is the Federal Directorate of Biological Preparedness. Remain indoors. Do not approach individuals who are weeping, disoriented, or repeating speech. They are not able to recognise you. This is the Federal Directorate—

The quarantine maglock is now green.

---

## SCENE 9 — QUARANTINE CHAMBER — [PLAY] "Please"

A decontamination chamber: tiled walls, plastic strip curtains, shower heads on chains, gurneys, yellow biohazard bins. Sickly fluorescent light that flickers in a slow heartbeat rhythm. At the far end, through the strip curtains: the **green EXIT sign** above a heavy steel door.

In the middle of the floor, facing away from the player, **a woman in nurse's scrubs is kneeling**, head bowed, shoulders shaking. Crying.

As the player approaches (≤ 7 m):

**WOMAN** *(between sobs, almost a whisper)*
> Please... don't let me hurt anyone.

If the player keeps approaching (≤ 4 m) or shines the flashlight on her for 2 s:

She stops crying. Silence. The fluorescent tubes buzz.
She repeats it, slower, in a voice that is starting to break apart:

**WOMAN**
> Please...

She **rises and turns**. Her face: grey, veined, wet with tears. Name badge: *M. OKAFOR, RN*.
For one second she looks at Daniel as if she recognises him.

**OKAFOR** *(lucid, terrified, a whisper)*
> ...Run.

Then her breathing changes into a ragged, wet, rhythmic gasp. She lunges.

`[OBJ]` **Escape.**
`[SUB/hint, once]` *Sprint: SHIFT · Shove: Right Mouse (costs stamina)*

**Gameplay:** Okafor is a full AI agent (CANON §1.1): she hears sprinting and door slams, sees the flashlight beam, loses the player in darkness, searches the last known position, and can follow the player out of the chamber through open doors. She cannot open locked doors and is slowed when she has to push a closed door open. She hits hard (3 hits kill). A shove staggers her for ~1.5 s at a heavy stamina cost.

The emergency exit door requires the keycard **and** a 2.5-second hold to release the jammed push-bar — impossible with Okafor on top of you. The player must create distance first (lure her through the curtains, break line of sight, turn off the flashlight in the dark, or shove and run).

Between attacks, Okafor sometimes stops dead and clutches her head, sobbing *"I'm sorry, I'm sorry"* — a lucid flicker that gives the player a window. *(Never on a fixed timer.)*

**On death:** fade to black; heartbeat stops. Reload at the "Power restored" checkpoint.

---

## SCENE 10 — EMERGENCY STAIRWELL — [PLAY → CINE] "Up"

The exit door bangs shut behind the player. Behind it, Okafor hits it once. Then — silence, and then crying again, moving away.

**DANIEL** *(sliding down against the door; breathing)*
> I'm sorry. I'm sorry...

*(He doesn't know why he says it.)*

Concrete stairs climb in two flights under green emergency lights. The air smells different — wet, cold, outside. At the top: a steel hatch-door with a push bar and a stencil: **SURFACE ACCESS — EMERGENCY ONLY**.

**[CINE] Final shot:** the door opens onto grey daylight and rain. White noise of a dead city. Daniel steps forward, a silhouette against the light.

**TITLE CARD:** **AFTER HUMANITY**
**Chapter One — THE AWAKENING**
*To be continued.*

---

## DOCUMENTS (in-game text, ≤ 120 words each)

**Patient Chart — B-07**
> PATIENT: K. (ID REDACTED BY ORDER OF PROG. DIR.)
> PROCEDURE: L (protocol 2) — DAY 117 POST-OP
> Induced coma maintained. Neural integration within expected range.
> Propofol infusion — pump on battery backup.
> DO NOT WAKE WITHOUT DR. HALE PRESENT.
> DO NOT DISCUSS PATIENT HISTORY WITH PATIENT.
> Next of kin: — NONE ON FILE —
> *(Handwritten, different pen:)* He moves his lips in his sleep. Same word. Can't make it out. — M.O.

**Shift Log — M. Okafor (pages torn out between entries)**
> **Day 64.** Reyes found more food on A. He says the noises upstairs are getting closer. I told him we aren't leaving the patient.
> **Day 79.** He woke up today. He asked me his name, then he asked what he did. I told him I didn't know. I lied. He asked me to make him sleep again. Same words as last time.
> **Day 117.** I don't think he would want to remember. I've read what's in his file. I keep thinking I should hate him. I sit with him anyway. Somebody should.
> *(Below, shaky:)* Reyes's scratch got me. If I start crying and can't stop, I'll lock myself in Quarantine. Card's in the office.

**Visitor Log — Sublevel B Reception (Aug–Sep 2040)**
> 08/14 — MORGAN, S. — Reason: "family" — DENIED (no clearance)
> 08/16 — MORGAN, S. — DENIED
> 08/21 — MORGAN, S. — DENIED — security escorted
> 09/02 — MORGAN, S. — DENIED — *"tell him I know about the coffin"* — not delivered per Dr. H.

**Shelter-in-Place Directive (Directorate notice, 2040-08-11)**
> All residents of Port Calder must remain indoors until further notice. Individuals exhibiting persistent weeping, disorientation or repetitive speech must not be approached. Report locations to Directorate field teams on Channel 9. Do not attempt to restrain affected family members. They are not able to recognise you.

**Memo — V. Hale (taped to monitor)**
> Reyes, Okafor —
> Procedure complete. No one enters B-07 except Okafor. No exceptions, not the Directorate, not anyone.
> If he wakes, he must not be told who he is or what he worked on. He asked for this. Respect it.
> The batteries will hold until spring. I'll come back before then.
> — V.H.

**Restore Procedure (laminated)**
> EMERGENCY POWER — SUBLEVEL B
> 1. MAIN breaker → OFF
> 2. BUS A → ON. BUS C → ON. **Bus B feeds Sublevel C — FLOODED. KEEP OFF.**
> 3. Generator START lever → PULL
> 4. MAIN breaker → ON

**Audio log — Reyes, Memo 14** *(voice: tired male, 30s)*
> Memo fourteen. Okafor's asleep. The noises on A stopped for a couple days, which is worse. Doc Hale said the guy in B-07 is important. More important than us, I guess. I asked Okafor who he is. She just looked at me. ...My arm's bad. If it goes the way it goes with them — Miriam, don't you sit with me like you sit with him. Promise. ...End memo.

---

## BARKS (contextual one-liners)

| Trigger | Line |
|---|---|
| Low health (first time) | *"Breathe. Breathe. You're okay."* |
| Flashlight battery low | *"Come on, don't die on me."* |
| Locked door (generic) | *"Locked."* |
| Okafor loses track of player | *(Okafor, distant)* *"Where... where did you go... I'm sorry..."* |
| Okafor searching | *(Okafor)* *"Please... please..."* |
| Okafor lucid flicker | *(Okafor)* *"I'm sorry, I'm sorry..."* |
| Player hides in dark near her | *(whispered breathing only; no line)* |
