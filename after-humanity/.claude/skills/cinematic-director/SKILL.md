---
name: cinematic-director
description: In-engine cinematics for AFTER HUMANITY - keyed Timeline cutscenes in Panda3D, camera paths, voice-line timing, silence beats, hand-off to gameplay without a cut, and static beat-sheet analysis of the cinematic code. Use when writing or editing game/narrative/cinematic.py or chapter2.py cutscenes, timing dialogue inside a cinematic, or reviewing a cinematic for overlaps, missing audio or dead air. (Project-scoped; distinct from any general-purpose cinematic-director skill installed at user level.)
---

# Cinematic director (AFTER HUMANITY, in-engine)

> Name note (verified with Claude Code 2.1.336): the repository root `/.claude/skills/` also contains a general
> film/AI-video skill named `cinematic-director`. A session started in `after-humanity/` lists one
> `cinematic-director` and invoking it loads **this** file (nearest directory wins). From the repository root the
> project skills appear only after a file under `after-humanity/` is touched, under bare names - start Claude Code
> in `after-humanity/` for game work so this skill, not the film one, is the one loaded.

## Activation
Use this skill when you:
- add or change a cutscene: `game/narrative/cinematic.py` (OpeningCinematic "Waking", ending "Up"),
  `game/narrative/chapter2.py` (SurfaceExitCinematic), `game/narrative/showcase.py` (character showcase timeline);
- time voice lines, sound layers or camera moves against each other;
- review a cinematic for overlapping lines, missing assets, dead air or a cut at the gameplay hand-off.

## How cinematics work here
- `Timeline.at(t, fn)` schedules callables in seconds; `update(dt)` fires them in order (`cinematic.py`).
- Camera motion is a function of time (`_camera(t)` with `smooth`/`lerp`), plus breathing and sway layers.
- Audio: `AudioManager.play` (one-shot), `.layer(key, file, vol, fade, pos)` (loops with fades), `.layer_stop`,
  `.duck_ambience(level, seconds)`; dialogue: `game.dialogue.say(line_id, source, speaker, queue)` with audio in
  `content/audio/voice/<id>.ogg` and text in `content/dialogue/chapter<N>.json`.
- **Hand-off rule**: the opening ends exactly on the player's starting camera pose - no cut. Chapter 2's exit
  cinematic hands off from the exact camera pose too. Preserve this in every new cinematic.
- Canon: the recorder voice in the opening is Daniel's own; the player must not learn this before Chapter 6.

## Direction guidance
1. **Silence is a beat.** The opening drops heartbeat + monitor layers and ducks ambience at 33.4 s, impact at
   36.4 s, ambience back at 37.0 s. Plan silences explicitly; never leave accidental dead air longer than ~6 s
   without a visual event.
2. **Lines never collide** unless it is an intentional interruption (`queue=False`). Schedule the next line at
   `start + duration + 0.3 s` minimum.
3. **Camera grammar** for first-person: motivated moves only (breath, head turn toward a sound), no orbiting,
   no cuts inside a continuous awakening. Third-person shots belong to the showcase only.
4. **Faces**: performance comes from joint face units and visemes (`facial-performance`); give a line 0.2 s of
   anticipation before audio so the mouth leads correctly.
5. **Skippable**: every cinematic implements `skip()` that lands in the same end state as `finish()`.
6. **Performance**: cinematics are profiled under the tag `cinematic` - spawn hands/props before they are
   needed (the opening spawns at 13.0 s, removes at 19.8 s), never load files at the moment of the beat.

## Official documentation
- Panda3D intervals and sequences (alternative to Timeline): https://docs.panda3d.org/1.10/python/programming/intervals/index
- Panda3D audio: https://docs.panda3d.org/1.10/python/programming/audio/index
- ffprobe (durations): https://ffmpeg.org/ffprobe.html

## Reusable scripts
- `scripts/cinematic_beats.py [FILES...] [--json out]` - parses the cinematic classes with `ast`, extracts every
  `.at(<time>, <callable>)` with a literal time (or `self.LENGTH`), resolves what each callable does (line / sfx /
  layer / layer_stop / duck_ambience / method), looks up voice-line durations with ffprobe, and reports overlaps,
  missing audio or dialogue entries, beats after LENGTH and the longest silence (no beat and no line playing).
  Exit 1 on errors. Verified on `game/narrative/cinematic.py`: OpeningCinematic LENGTH 38.5 s, 19 beats,
  `rec_01` 8.26 s at 20.8 s, `d_who_are_you` 3.28 s at 31.8 s, no overlaps, no missing assets, longest silence
  6.6 s at 13.0 s (hands spawn -> recorder LED). Limitation: timelines whose times are computed at runtime
  (showcase.py, chapter2.py) are not parsed - review them with recorded footage.

```bash
python3 .claude/skills/cinematic-director/scripts/cinematic_beats.py game/narrative/cinematic.py
```

## Performance requirements
- No hitch seconds in the `cinematic` tag of a profiler session (`game-performance-audit/scripts/summarize_session.py`);
  current medium-preset Chapter 2 session shows 4 hitch seconds inside its cinematic - a known item to investigate.
- Cinematic start (first second) may read low fps because the tag switches mid-second; ignore only that sample.

## Validation procedure
1. `cinematic_beats.py` -> exit 0.
2. Record the cinematic with the game's footage tool (`tools/record_footage.sh`) and watch the hand-off frame.
3. `narrative-continuity/scripts/canon_lint.py` for any new line; `psychological-audio/scripts/audio_audit.py`
   for new audio (loudness, clipping).
4. Regression suite (78) under `xvfb-run -a`.

## Common failure modes
- A line queued while another plays shifts every later beat - use explicit times and check durations.
- Visible cut at hand-off: end camera pose not equal to the player's start pose/heading.
- Layer key reused for two files (`layer("amb_base", ...)`) silently replaces the earlier loop.
- Skip leaves layers playing: `skip()` must stop the same layers `finish()` stops.
- Recorder line text revealing whose voice it is (canon R5).

## Project constraints
- Do not modify existing cinematics or narrative during toolchain work; Category 2 cinematics beyond C2-1 need approval.
- Original assets only; voice lines generated through the project's 3D AI Studio speech workflow are logged in
  `tools/audio/audio_sources.tsv`.

## Acceptance criteria
- Beat sheet with no errors, intended silences listed, footage of the hand-off without a cut, canon lint clean.
