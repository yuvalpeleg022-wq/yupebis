---
name: automated-game-qa
description: Automated QA for AFTER HUMANITY - the 78-test regression suite under xvfb, bot playthroughs, screenshot regression diffs, static audits (canon, combat invariants, cinematic beats, audio) and validation of the project's Claude Code skills, combined in one QA gate. Use before every commit that touches the game or its content, before writing a milestone report, and whenever a result must be verified rather than assumed.
---

# Automated game QA (AFTER HUMANITY)

## Activation
Use this skill when you:
- finish any change and need proof it did not break the game (always before committing);
- prepare a milestone report (test log, before/after stills, bot runs);
- add or edit a skill under `.claude/skills/` (validate it);
- compare two screenshots of the same shot.

## What exists
- **Regression suite**: `tests/` - `test_logic.py`, `test_doors.py`, `test_characters.py`, `test_head_tracking.py`,
  `test_integration.py`, `test_bot.py`, `test_chapter2.py` (+ scenario helpers). **78 tests** at the 9949c10 baseline.
  Without a display, 18 rendering tests are **skipped** - run under `xvfb-run -a`; skipped is not passed.
- **Bot**: `game/bot/autoplay.py` routes `full`, `encounter`, `c2_street` (with `--chapter 2`) drive the real input
  path; scenario files `tests/bot_door_scenario.py`, `tests/c2_scenario.py`, `tests/door_scenarios.py`.
- **Logs**: previous runs saved as `docs/reports/d0X_test_run.txt` - keep doing that.
- **Capture**: `tools/showcase/*` stills, `tools/record_footage.sh` video.

## Guidance
1. Never edit, skip, xfail or delete a test to get green; fix the code or report the failure with its output.
2. Pass = 78 passed, 0 failed, 0 errors, **0 skipped**.
3. Screenshot diffs need identical camera, preset, resolution and build; llvmpipe is deterministic, so a non-zero
   diff on identical inputs is a real change.
4. Static audits catch content errors the tests do not (missing sounds, canon breaks, unescapable enemies).
5. A skill is only "installed" when Claude Code lists it and it can be invoked - validate the files and check the
   session's skill listing.

## Official documentation
- pytest: https://docs.pytest.org/en/stable/
- xvfb-run: https://manpages.debian.org/stable/xvfb/xvfb-run.1.en.html
- Claude Code skills (discovery, SKILL.md format): https://code.claude.com/docs/en/skills

## Reusable scripts
- `scripts/qa_suite.py [--fast] [--log docs/reports/<name>_test_run.txt] [--json out]` - runs pytest under xvfb
  (when no DISPLAY), then `canon_lint.py`, `combat_tables.py --check`, `validate_skills.py`, `cinematic_beats.py`
  (gates) and `audio_audit.py` (report only, known asset debt). Fails on any gate error or any skipped test.
- `scripts/image_diff.py BEFORE.png AFTER.png [--out heatmap.png] [--max-changed 0.02] [--json out]` - mean absolute
  difference, changed-pixel share, block SSIM, change bounding box, per-quadrant change, luma shift; heatmap output.
  Verified: identical stills -> 0.0 / SSIM 1.0 / pass; Daniel refit old vs new front -> 9.5 % changed, SSIM 0.935,
  exit 1 with heatmap.
- `scripts/validate_skills.py [--root .claude/skills] [--json out]` - front matter (name = directory, description
  1-1024 chars and says when to use), required sections (activation, constraints, validation/acceptance, failure
  modes), body length, scripts referenced vs present, every script compiles and has a docstring; vendored skills
  (with `VENDORED.md` + `LICENSE`) are checked for front matter, licence and compilation only; lists name collisions
  with user-level skill folders.

```bash
python3 .claude/skills/automated-game-qa/scripts/qa_suite.py --log docs/reports/tc_test_run.txt
python3 .claude/skills/automated-game-qa/scripts/validate_skills.py
```

## Performance requirements
- Full gate on this machine: pytest dominates (minutes, bot tests included); audits take seconds. Use `--fast`
  while iterating, the full gate before commit.

## Validation procedure (of a change)
1. `qa_suite.py` -> QA GATE: PASS, log saved.
2. For visual changes: capture the same shots, `image_diff.py` against the previous stills, inspect heatmaps.
3. For gameplay changes: bot route run + profiler session (see `game-performance-audit`).
4. Report numbers exactly as printed; attach logs.

## Common failure modes
- Reporting "78 passed" from a run that skipped 18 (no xvfb).
- Comparing screenshots from different presets or resolutions.
- Flaky bot timing on a loaded machine: rerun once and report both results, never cherry-pick.
- A skill folder that exists but is not discovered (wrong directory level, bad front matter) - validate and check
  the listing.

## Project constraints
- Do not modify the existing tests. Do not modify gameplay, characters, narrative or levels during toolchain work.
  Never touch NIGHT SHIFT. Do not claim success without the printed result.

## Acceptance criteria
- QA gate PASS with the 78 tests passed and 0 skipped, logs saved under `docs/`, diffs and audits attached when relevant.
