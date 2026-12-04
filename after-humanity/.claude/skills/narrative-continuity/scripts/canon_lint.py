#!/usr/bin/env python3
"""Lint player-facing text against the canon rules in docs/narrative/CANON.md.  Pure Python.

    python3 canon_lint.py [--extra FILE.json ...] [--json out.json]   (exit 1 on any error)

Sources scanned (chapter is known per source):
  content/levels/<level>/layout.json  "documents"  {id: {title, body}}   awakening = Ch1, northgate = Ch2
  content/dialogue/chapter<N>.json    {id: {speaker, text}}
  --extra FILE.json                   same shapes, chapter from a "_chapter" key (default 2) - drafts
Rules:
  R1  CANON §13.1   max 120 words per document in Chapters 1-2                         (error)
  R2  CANON §9      no text before Chapter 6 may state that Daniel caused the outbreak     (error)
                    - patterns: Daniel/Kane/"you"/"he" + caused|started|released|created|engineered|unleashed
                      ... outbreak|plague|virus|LETHE spread|this|it all; "your fault"; "you did this"
  R3  CANON §13.6   no real brands / people / places (deny-list below; extend it, never shrink it)   (error)
  R4  CANON §13.5   infected never comic: words like zombie/lol/funny in infected-facing lines        (warn)
  R5  the recorder voice is Daniel's own; before Ch6 no line may attribute the recording to Daniel (error)
A match is a lead, not a verdict: every clue needs an innocent reading (CANON §9) - review hits by hand.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
LEVEL_CHAPTER = {"awakening": 1, "northgate": 2}
SUBJ = r"(?:daniel|kane|dr\.?\s*kane|you|he|your\s+husband|your\s+father)"
VERB = r"(?:caused|started|released|created|engineered|unleashed|made|spread|began)"
OBJ = r"(?:the\s+)?(?:outbreak|plague|virus|infection|pandemic|mourning|collapse|this|it\s+all|all\s+of\s+(?:this|it))"
REVEAL = [re.compile(rf"\b{SUBJ}\b[^.!?\n]{{0,40}}\b{VERB}\b[^.!?\n]{{0,25}}\b{OBJ}\b", re.I),
          re.compile(r"\b(?:it\s+was|it's)\s+(?:all\s+)?your\s+fault\b", re.I),
          re.compile(r"\byou\s+did\s+this\b", re.I),
          re.compile(r"\bdaniel\b[^.!?\n]{0,30}\bpatient\s+zero\b", re.I)]
RECORDER = [re.compile(r"\b(?:recording|recorder|tape|voice)\b[^.!?\n]{0,40}\b(?:is|was)\s+(?:daniel|kane|you|your\s+own)\b", re.I),
            re.compile(r"\byour\s+own\s+voice\b", re.I)]
# real brands / companies / places that tend to slip into generated text (CANON §13.6).  Whole words.
DENY = ["coca-cola", "pepsi", "mcdonald", "starbucks", "walmart", "amazon", "google", "apple", "microsoft",
        "facebook", "tesla", "pfizer", "moderna", "johnson & johnson", "nike", "adidas", "toyota", "ford",
        "boeing", "fedex", "ups", "cdc", "who", "fema", "nhs", "red cross", "london", "new york", "paris",
        "berlin", "tokyo", "chicago", "los angeles", "boston", "seattle", "washington", "texas", "california",
        "umbrella corporation", "raccoon city", "resident evil", "the last of us", "walking dead", "silent hill"]
DENY_RE = re.compile(r"\b(" + "|".join(re.escape(d) for d in DENY) + r")\b", re.I)
CASE_SENSITIVE = {"who", "ups", "cdc", "fema", "nhs"}          # acronyms: only flag when written in capitals
COMIC = re.compile(r"\b(zombie|zombies|lol|haha|funny|silly|derp)\b", re.I)


def items():
    for lv in sorted((ROOT / "content/levels").glob("*/layout.json")):
        ch = LEVEL_CHAPTER.get(lv.parent.name, 2)
        for k, d in json.loads(lv.read_text()).get("documents", {}).items():
            yield {"src": str(lv.relative_to(ROOT)), "id": k, "chapter": ch, "kind": "document",
                   "text": f"{d.get('title', '')}\n{d.get('body', '')}", "body": d.get("body", "")}
    for f in sorted((ROOT / "content/dialogue").glob("chapter*.json")):
        ch = int(re.sub(r"\D", "", f.stem) or 0)
        for k, d in json.loads(f.read_text()).items():
            if k.startswith("_") or not isinstance(d, dict):
                continue
            yield {"src": str(f.relative_to(ROOT)), "id": k, "chapter": ch, "kind": "line",
                   "speaker": d.get("speaker", ""), "text": d.get("text", "")}


def extra(path):
    d = json.loads(Path(path).read_text())
    ch = int(d.get("_chapter", 2))
    for k, v in d.items():
        if k.startswith("_"):
            continue
        body = v.get("body", v.get("text", "")) if isinstance(v, dict) else str(v)
        yield {"src": str(path), "id": k, "chapter": ch, "kind": "document" if "body" in (v or {}) else "line",
               "text": (v.get("title", "") + "\n" + body) if isinstance(v, dict) else body, "body": body}


def lint(it):
    errs, warns = [], []
    tag = f"{it['src']}:{it['id']} (Ch{it['chapter']})"
    if it["kind"] == "document" and it["chapter"] <= 2:
        n = len(re.findall(r"\b[\w'’-]+\b", it["body"]))
        if n > 120:
            errs.append(f"R1 {tag}: {n} words > 120")
    if it["chapter"] < 6:
        for rx in REVEAL:
            m = rx.search(it["text"])
            if m:
                errs.append(f"R2 {tag}: possible outbreak reveal: '{m.group(0)}'")
        for rx in RECORDER:
            m = rx.search(it["text"])
            if m:
                errs.append(f"R5 {tag}: recorder voice attributed: '{m.group(0)}'")
    for m in DENY_RE.finditer(it["text"]):
        w = m.group(0)
        if w.lower() in CASE_SENSITIVE and w != w.upper():
            continue
        errs.append(f"R3 {tag}: real-world name '{w}'")
    if COMIC.search(it["text"]):
        warns.append(f"R4 {tag}: comic/genre word '{COMIC.search(it['text']).group(0)}'")
    return errs, warns


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", nargs="*", default=[])
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    allit = list(items())
    for e in a.extra:
        allit += list(extra(e))
    errs, warns = [], []
    for it in allit:
        e, w = lint(it)
        errs += e
        warns += w
    out = {"checked": len(allit), "documents": sum(i["kind"] == "document" for i in allit),
           "lines": sum(i["kind"] == "line" for i in allit), "errors": errs, "warnings": warns}
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
