# Category 1 baseline (closed)

Category 1 (Chapter 1 vertical slice, characters, Directives 01–04) is approved and closed by Directive 05.
It is not reopened. Category 2 work starts from this baseline.

| | |
|---|---|
| Baseline commit | `9949c10` (Directive 04: eyelid, jaw/neck and teeth corrections; verification video, tests and report) |
| Branch that holds it | `origin/claude/cool-albattani-rxo88u` (all later Category 2 commits are descendants) |
| Local annotated tag | `category1-baseline` → `9949c10` (pushing tags to the remote is refused in this environment, so the tag is local; the commit itself is on the pushed branch) |
| Older local tag | `ah-category1-baseline` → `c66f427` (end of the first Category 1 pass, before 1.1/1.2) |
| Local archive | `after-humanity/backups/category1_baseline_20261202.tar.gz` (git-ignored, container-local) |
| Tests at baseline | 78 passed (`docs/reports/d04_test_run.txt`) |

## Restore

Look at the baseline without touching the working branch:

```bash
git worktree add ../ah-category1 9949c10
```

Recreate the tag in a fresh clone:

```bash
git tag -a category1-baseline 9949c10 -m "Category 1 approved baseline"
```

Restore only the Chapter 1 files (for example `game/` or `content/levels/awakening/`) from the baseline into the
current branch:

```bash
git checkout 9949c10 -- after-humanity/content/levels/awakening
```

## What Category 2 must keep

- Panda3D and the Blender content pipeline.
- All 78 Category 1 tests (they run unchanged in every Category 2 regression).
- Chapter 1 and its narrative: `--quit-on-complete` and `--bot` still end the run at the Chapter 1 card, so the
  Chapter 1 tests and bot runs behave as before.
- Door collision as fixed in Directive 04 (doors stop short of the player). Infected door forcing belongs to the
  enemy AI category.
- NIGHT SHIFT is a separate project and is never modified.

The remaining minor character limitations are carried forward in `docs/backlog/CHARACTER_POLISH_BACKLOG.md`.
