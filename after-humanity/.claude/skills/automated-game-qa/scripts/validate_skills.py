#!/usr/bin/env python3
"""Validate the project's Claude Code skills (.claude/skills/<name>/SKILL.md).  Pure Python.

    python3 validate_skills.py [--root after-humanity/.claude/skills] [--json out.json]   (exit 1 on errors)

Checks, per skill directory:
  - SKILL.md exists and starts with a YAML front-matter block (--- ... ---)
  - front matter has `name` (lowercase letters, digits, hyphens; <= 64 chars; equals the directory name) and
    `description` (non-empty, <= 1024 chars, says WHEN to use it - must contain "use" or "when")
  - every `scripts/<file>` the body mentions exists, and every script in scripts/ is mentioned in the body
  - every scripts/*.py compiles (compile()) and has a module docstring (usage lives there)
  - body has the sections this project requires: activation, constraints, validation / acceptance,
    failure modes (case-insensitive heading match)
  - the body is not a stub (< 40 lines or < 500 words is an error; < 600 words a warning)
It also lists skill names that collide with skills installed elsewhere (~/.claude/skills or the repo root
.claude/skills) so an ambiguous name is spotted before it confuses discovery.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
REQ = {"activation": r"activat|when to use", "constraints": r"constraint",
       "validation": r"validat|acceptance", "failure modes": r"failure|pitfall"}
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def front_matter(text):
    if not text.startswith("---"):
        return None, text
    end = text.find("\n---", 3)
    if end < 0:
        return None, text
    fm = {}
    block = text[3:end].strip("\n")
    key = None
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m:
            key = m.group(1)
            fm[key] = m.group(2).strip().strip('"').strip("'")
        elif key and line.startswith((" ", "\t")):
            fm[key] = (fm[key] + " " + line.strip()).strip()
    return fm, text[end + 4:]


def check(d):
    errs, warns = [], []
    f = d / "SKILL.md"
    if not f.exists():
        return {"skill": d.name, "errors": ["SKILL.md missing"], "warnings": []}
    text = f.read_text()
    fm, body = front_matter(text)
    if fm is None:
        errs.append("no YAML front matter")
        fm = {}
    name, desc = fm.get("name", ""), fm.get("description", "")
    if not NAME.match(name):
        errs.append(f"bad name '{name}'")
    if name != d.name:
        errs.append(f"name '{name}' != directory '{d.name}'")
    if not desc or len(desc) > 1024:
        errs.append(f"description length {len(desc)} (1..1024)")
    elif not re.search(r"\b(use|when)\b", desc, re.I):
        warns.append("description does not say when to use the skill")
    vendored = (d / "VENDORED.md").exists()
    if vendored:                                   # third-party skill: front matter + scripts only, keep upstream text
        if not (d / "LICENSE").exists():
            errs.append("vendored skill without LICENSE")
        present = {p.name for p in (d / "scripts").glob("*") if p.suffix in (".py", ".sh")}
        for p in sorted((d / "scripts").glob("*.py")):
            try:
                compile(p.read_text(), str(p), "exec")
            except SyntaxError as e:
                errs.append(f"{p.name}: does not compile: {e}")
        return {"skill": d.name, "vendored": True, "lines": len(body.strip().splitlines()),
                "scripts": sorted(present), "errors": errs, "warnings": warns, "description_chars": len(desc)}
    heads = "\n".join(re.findall(r"^#+\s*(.+)$", body, re.M)).lower()
    for k, rx in REQ.items():
        if not re.search(rx, heads):
            errs.append(f"missing section: {k}")
    n = len(body.strip().splitlines())
    words = len(body.split())
    if n < 40 or words < 500:
        errs.append(f"body only {n} lines / {words} words (stub)")
    elif words < 600:
        warns.append(f"body {words} words")
    mentioned = set(re.findall(r"(?<![\w/-])scripts/([A-Za-z0-9_.-]+\.(?:py|sh))", body))  # own scripts only
    present = {p.name for p in (d / "scripts").glob("*") if p.suffix in (".py", ".sh")}
    for m in sorted(mentioned - present):
        errs.append(f"body references missing scripts/{m}")
    for p in sorted(present - mentioned):
        warns.append(f"scripts/{p} not documented in SKILL.md")
    for p in sorted((d / "scripts").glob("*.py")):
        try:
            compile(p.read_text(), str(p), "exec")
        except SyntaxError as e:
            errs.append(f"{p.name}: does not compile: {e}")
        if not re.match(r'^(#![^\n]*\n)?\s*("""|\'\'\')', p.read_text()):
            warns.append(f"{p.name}: no module docstring")
    return {"skill": d.name, "lines": n, "scripts": sorted(present), "errors": errs, "warnings": warns,
            "description_chars": len(desc)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT / ".claude/skills"))
    ap.add_argument("--json")
    a = ap.parse_args()
    dirs = sorted(p for p in Path(a.root).iterdir() if p.is_dir())
    res = [check(d) for d in dirs]
    others = set()
    for base in (Path.home() / ".claude/skills", ROOT.parent / ".claude/skills"):
        if base.exists() and base.resolve() != Path(a.root).resolve():
            others |= {p.name for p in base.iterdir() if p.is_dir()}
    out = {"root": a.root, "skills": len(res), "ok": sum(not r["errors"] for r in res),
           "collisions_with_other_skill_dirs": sorted({r["skill"] for r in res} & others), "results": res}
    for r in res:
        flag = "OK " if not r["errors"] else "ERR"
        print(f"{flag} {r['skill']:<24} lines={r.get('lines', 0):<4} scripts={len(r.get('scripts', []))} "
              f"{'; '.join(r['errors'])} {'(warn: ' + '; '.join(r['warnings']) + ')' if r['warnings'] else ''}")
    print(f"{out['ok']}/{out['skills']} valid; name collisions: {out['collisions_with_other_skill_dirs']}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))
    sys.exit(0 if out["ok"] == out["skills"] else 1)


if __name__ == "__main__":
    main()
