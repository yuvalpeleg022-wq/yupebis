#!/usr/bin/env python3
"""One-command QA gate for AFTER HUMANITY: regression tests + the project's static audits.  No game changes.

    python3 qa_suite.py [--fast] [--log docs/reports/<name>_test_run.txt] [--json out.json]

Steps (each recorded with exit code, duration and a one-line result):
  pytest       the existing suite in tests/ (78 tests at commit 9949c10), run under `xvfb-run -a` when no
               DISPLAY is set - without a display 18 rendering tests SKIP, which is not a pass
  canon        narrative-continuity/scripts/canon_lint.py              (errors fail)
  combat       survival-combat/scripts/combat_tables.py --check        (design invariants fail)
  skills       automated-game-qa/scripts/validate_skills.py            (skill definitions fail)
  cinematic    cinematic-director/scripts/cinematic_beats.py           (missing assets / overlaps fail)
  audio        psychological-audio/scripts/audio_audit.py              (report only: known asset debt)
--fast skips pytest.  The gate passes when every non-report step exits 0 AND pytest shows 0 failed, 0 errors and
0 skipped.  --log tees the pytest output to a file for the milestone report (never edit the tests to pass).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SK = ROOT / ".claude/skills"
STEPS = [
    ("canon", [sys.executable, str(SK / "narrative-continuity/scripts/canon_lint.py")], True),
    ("combat", [sys.executable, str(SK / "survival-combat/scripts/combat_tables.py"), "--check"], True),
    ("skills", [sys.executable, str(SK / "automated-game-qa/scripts/validate_skills.py")], True),
    ("cinematic", [sys.executable, str(SK / "cinematic-director/scripts/cinematic_beats.py")], True),
    ("audio", [sys.executable, str(SK / "psychological-audio/scripts/audio_audit.py")], False),
]


def run(name, cmd, gate, log=None):
    t0 = time.time()
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    txt = r.stdout + r.stderr
    if log:
        Path(log).write_text(txt)
    tail = [l for l in txt.strip().splitlines() if l.strip()][-1:] or [""]
    return {"step": name, "exit": r.returncode, "seconds": round(time.time() - t0, 1), "gate": gate,
            "last_line": tail[0][:200], "output": txt}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--log")
    ap.add_argument("--json")
    a = ap.parse_args()
    res = []
    if not a.fast:
        cmd = [sys.executable, "-m", "pytest", "tests", "-q", "-rs", "-p", "no:cacheprovider"]
        if not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
            cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24"] + cmd
        r = run("pytest", cmd, True, a.log)
        m = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|errors?|xfailed)", r["last_line"])}
        r["counts"] = m
        if m.get("skipped") or m.get("failed") or m.get("error") or m.get("errors"):
            r["exit"] = r["exit"] or 1
        res.append(r)
    for name, cmd, gate in STEPS:
        res.append(run(name, cmd, gate))
    ok = all(r["exit"] == 0 for r in res if r["gate"])
    for r in res:
        print(f"{'PASS' if r['exit'] == 0 else ('FAIL' if r['gate'] else 'INFO')}  {r['step']:<10} "
              f"{r['seconds']:>7}s  {r['last_line']}")
    print("QA GATE:", "PASS" if ok else "FAIL")
    if a.json:
        Path(a.json).write_text(json.dumps({"pass": ok, "steps": [{k: v for k, v in r.items() if k != "output"}
                                                                   for r in res]}, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
