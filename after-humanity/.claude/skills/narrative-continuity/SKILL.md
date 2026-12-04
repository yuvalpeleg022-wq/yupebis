---
name: narrative-continuity
description: Story and canon continuity for AFTER HUMANITY - the CANON.md rules (120-word documents in Chapters 1-2, no outbreak reveal before Chapter 6, the recorder voice secret, no real brands/people/places), clue ledger, character knowledge, dialogue and document review with an automatic lint. Use when writing or reviewing any player-facing text (documents, dialogue, radio, PA, signage, objectives, subtitles) or planning what a chapter may reveal.
---

# Narrative continuity (AFTER HUMANITY)

## Activation
Use this skill when you:
- write or edit `documents` in a level `layout.json`, lines in `content/dialogue/chapter<N>.json`, objectives
  (`OBJ` in `director.py` / `chapter2.py`), PA/broadcast text, signage textures or subtitles;
- plan a chapter's reveals or a new character's knowledge;
- review generated text (from any AI tool) before it enters the game.

## Canon you must hold (docs/narrative/CANON.md)
- §9 Clue ledger rule: **No document before Chapter 6 may state that Daniel caused the outbreak.** Every clue needs
  at least one innocent reading (e.g. the distorted recorder voice = "a colleague or captor"; the two tally marks =
  "some previous patient's count").
- The opening recording's voice is **Daniel's own**; the player is never told this until Chapter 6.
- §13 Tone: no exposition dumps, **max 120 words per document in Chapters 1-2**; people under stress speak
  interrupted and specific; Daniel never comments on clues with knowing irony; horror quiet first; the infected
  are never comic - every Mourner was someone; **no real brands, people, places or existing fictional universes**.
- Character goals/secrets table (§8): Daniel (doesn't know), Emily (alive, a Penitent), Sarah (found the empty coffin),
  Hale (needs Daniel's mind for the cure), Okafor (read Daniel's file; stayed anyway). Write lines consistent with
  what each character knows *at that point*.
- Chapter 2 line database note: "No line reveals Daniel's part in the outbreak." Chapter2Director: "Daniel's guilt is
  not touched."
- Setting names are fictional (Port Calder, Northgate, Marlow Street, Tanner's Lane, Cooper's Row, QZ Gate 3).

## Writing guidance
1. Count words for every document (title excluded) - 120 is a hard cap in Chapters 1-2.
2. For each clue, write its innocent reading next to it in the design note before it ships.
3. Avoid sentence shapes that assign the outbreak to Daniel/Kane/"you"/"he", "your fault", "you did this",
   "patient zero" near Daniel - even as rumours, before Chapter 6.
4. Use invented organisations (the Directorate, LIGHTHOUSE archive, LETHE procedure) - never real agencies or
   companies (CDC, WHO, FEMA, Red Cross, Pfizer ...) or real cities.
5. Mourner-facing text: grief, not jokes; never the word "zombie" in-world.
6. Generated text (3D AI Studio speech scripts, any LLM output) is reviewed by the lint and by a human read.

## Reference documentation
- `docs/narrative/CANON.md`, `docs/narrative/CHAPTER1_SCREENPLAY.md`, `docs/narrative/HORROR_DIRECTION.md`.
- Claude Code skills format (for maintaining this skill): https://code.claude.com/docs/en/skills

## Reusable scripts
- `scripts/canon_lint.py [--extra FILE.json ...] [--json out]` - scans all level documents (awakening = Ch1,
  northgate = Ch2) and dialogue files, plus optional drafts (`{"_chapter": N, id: {title, body} | {text}}`), with rules:
  R1 > 120 words (Ch1-2 documents), R2 outbreak-reveal patterns before Ch6, R3 real-world name deny-list (case-aware
  for acronyms), R4 comic/genre words (warning), R5 recorder voice attributed before Ch6. Exit 1 on errors.
  Verified: current content - 41 items (7 documents, 34 lines), 0 errors, 0 warnings; the fixture
  `sandbox/toolchain/fixtures/canon_bad.json` triggers R1 (130 words), R2 ("Daniel Kane released the virus"),
  R3 ("Starbucks", "London") and R5 ("your own voice") and exits 1.
  Limits: pattern matching finds leads, not meaning - an implied reveal can pass; extend the deny-list when new
  real-world names appear (never shrink it).

```bash
python3 .claude/skills/narrative-continuity/scripts/canon_lint.py
python3 .claude/skills/narrative-continuity/scripts/canon_lint.py --extra drafts/chapter3_documents.json
```

## Performance requirements
- Not runtime code; the lint runs in < 1 s and belongs in the QA gate (`automated-game-qa/scripts/qa_suite.py`).

## Validation procedure
1. `canon_lint.py` exit 0 (including drafts via `--extra`).
2. Human read for implied reveals, tone and character knowledge; clue table updated in CANON §9 when a clue is added.
3. In-game check: document overlay fits (word cap), subtitles match audio.

## Common failure modes
- A "harmless" rumour that states the reveal; a real city in a radio line; a brand on a generated texture; a document
  that grows past 120 words after edits; Okafor or Sarah saying something they cannot know yet.

## Project constraints
- Do not modify narrative files during toolchain work. Never modify NIGHT SHIFT. Do not restart the project or
  rewrite canon without the owner.

## Acceptance criteria
- Lint clean, innocent readings documented, human review done, and the text reads in-game within the cap.
