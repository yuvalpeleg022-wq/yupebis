---
name: psychological-audio
description: Horror sound for AFTER HUMANITY - ambience layers, ducking and silence, positional infected voices, stingers, voice lines, loudness (EBU R128) and clipping checks, loop seams and code-to-asset consistency. Use when adding or replacing sounds, mixing a scene, scheduling audio in the horror director or cinematics, or when a sound clicks, clips, is missing or is too loud/quiet.
---

# Psychological audio (AFTER HUMANITY)

## Activation
Use this skill when you:
- add files to `content/audio/{ambience,sfx,voice}` or regenerate them (`tools/audio/build_audio.py`, sources logged
  in `tools/audio/audio_sources.tsv`);
- touch `game/audio/audio.py` (AudioManager) or call `play` / `layer` / `say` / `duck_ambience` from game code;
- mix a scare, a cinematic or a street scene; or hear clicks, distortion or level jumps.

## Audio system facts
- Panda3D OpenAL via `AudioManager`: 2D/3D sounds (Audio3DManager on the camera, distance factor 1, drop-off 1),
  categories voice / sfx / ambience, named loop **layers** with fades, global ambience ducking, a sound log for tests.
- Street: at most 3 positional groan loops (`LOOP_VOICES`), a crowd loop for the Gate 3 pen, PA broadcast every
  55-80 s. Chapter 1: tension layer `amb_tension_loop`, ambient sound events, heartbeat in the opening.
- 83 files at audit time: 5 ambience, 42 sfx, 36 voice (Ogg Vorbis).

## Mixing guidance
1. **Quiet first** (CANON §13.4): the bed is low and the scare is earned by a drop. Duck ambience
   (`duck_ambience(0.0, 0.6)`) 0.5-3 s before a hit; restore slowly (3 s).
2. **Targets** (integrated loudness): voice -20..-14 LUFS; ambience beds -38..-22 LUFS; one-shot sfx -34..-10 LUFS
   depending on role; true peak <= -1 dBTP on every file. Measured medians now: ambience -30.2, sfx -19.2,
   voice -17.8 LUFS.
3. **No overs in the files.** Decoded samples above full scale clip at playback (OpenAL clamps) and click.
4. **Loops** must start and end at matching levels/phase; a seam jump > 0.1 FS is an audible click.
5. **Positional voices**: nearest-N rule (3) - never let every agent groan; the pen uses one crowd emitter.
6. **Dialogue over danger**: duck ambience under lines; never place a line under a stinger.
7. **Signal before threat** - footsteps above, distant impacts, groans: the player hears danger before seeing it.

## Official documentation
- EBU R128 loudness: https://tech.ebu.ch/publications/r128
- ffmpeg ebur128 filter: https://ffmpeg.org/ffmpeg-filters.html#ebur128
- Panda3D audio (3D positional): https://docs.panda3d.org/1.10/python/programming/audio/index
- OpenAL Soft: https://openal-soft.org/

## Reusable scripts
- `scripts/audio_audit.py [--dir content/audio] [--json out] [--check]` - per file: integrated loudness, LRA, true
  peak (ffmpeg ebur128), duration/rate/channels, decoded samples above full scale (with time of the first), loop seam
  jump and head/tail RMS for `*_loop`; cross-checks every sound literal in `game/` (including f-string prefixes such
  as `sfx_step_{surface}_{n}` and excluding layer keys) and every dialogue id against the files.
  Verified result (current content, report only - assets were not modified):
  - 0 missing referenced sounds, 0 dialogue lines without audio; 1 unreferenced file (`sfx_fluorescent_loop`).
  - **`rec_01.ogg` (the opening recorder line, the first voice the player hears) decodes with 249 samples up to
    5,391x full scale in its first milliseconds** - a corrupt or badly clipped encode that will click/blast at
    playback; top priority to re-encode from source.
  - 24 more files have decoded overs (1.06-1.89 FS; e.g. `sfx_steam_burst`, `sfx_door_impact`, `sfx_monitor_loop`,
    `amb_tension_loop`) and true peaks above -1 dBTP; `sfx_monitor_loop` also has a loop seam jump of 0.156.
  - 21 files outside the loudness targets above (listed in the JSON).

```bash
python3 .claude/skills/psychological-audio/scripts/audio_audit.py --json sandbox/toolchain/out/results/audio_audit.json
```

## Performance requirements
- Cache sounds (AudioManager `_cache`); no file loads during play. Loops <= 3 positional voices + 1 crowd emitter +
  ambience layers. Voice files mono 44.1/48 kHz; ambience may be stereo (non-positional).

## Validation procedure
1. `audio_audit.py --check` -> exit 0 for new or replaced files (existing debt is listed above).
2. Listen in context: bot route recording with audio (`tools/record_footage.sh`), headphones, check ducking.
3. `cinematic-director/scripts/cinematic_beats.py` when audio is scheduled in a cinematic.
4. Regression suite (78) - audio log events are asserted in some tests.

## Common failure modes
- Normalising each file to 0 dBFS -> inter-sample overs and clicks after Vorbis encoding; normalise to -1 dBTP.
- Loop not cut at a zero crossing / matching phase -> click every loop.
- Layer key reused -> the earlier loop silently stops.
- Sound referenced by a typo -> silent at runtime (audit catches missing literals).
- Too many simultaneous groans -> mush, and CPU cost in OpenAL.

## Project constraints
- Do not modify existing audio during toolchain work - fixes (rec_01 first) are proposed for owner approval.
- Original or properly licensed audio only; generated voices recorded in `tools/audio/audio_sources.tsv`.

## Acceptance criteria
- New audio passes `--check`, is heard in context, and the mix keeps the quiet-first grammar.
