#!/usr/bin/env python3
"""Static beat sheet for the in-engine cinematics: reads the Timeline code, not a recording.  Needs ffprobe.

    python3 cinematic_beats.py [game/narrative/cinematic.py ...] [--json out.json]   (exit 1 on errors)

The cinematics are keyed timelines (game/narrative/cinematic.py: Timeline.at(t, fn)).  This parses every
`<x>.at(<number>, <callable>)` call with the ast module, resolves what each callable does from its source -
dialogue.say("<line>") / audio.play("<sfx>") / audio.layer(key, "<file>") / duck_ambience / a method name -
and builds the ordered beat list.  With the voice-line durations (ffprobe on content/audio/voice/<id>.ogg) it
reports:
  overlap     a line starting before the previous line ends (unless the later call has queue=False, which
              the dialogue system treats as an interruption on purpose)
  missing     a line id with no audio file / no entry in content/dialogue/*.json, or an sfx with no file
  silence     the longest stretch with no beat at all (CANON §13.4 "quiet first": a long silence must be a
              decision - it is reported, not failed)
  length      the class LENGTH constant vs. the last beat
"""
import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
AUDIO = ROOT / "content/audio"


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def find_audio(name):
    for d in ("voice", "sfx", "ambience"):
        p = AUDIO / d / f"{name}.ogg"
        if p.exists():
            return p
    return None


def describe(node, src):
    """What a callable passed to .at() does: a list of (kind, name, kwargs)."""
    acts = []
    for c in ast.walk(node):
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute):
            attr = c.func.attr
            strs = [a.value for a in c.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            kw = {k.arg: (k.value.value if isinstance(k.value, ast.Constant) else ast.get_source_segment(src, k.value))
                  for k in c.keywords}
            if attr == "say" and strs:
                acts.append(("line", strs[0], kw))
            elif attr == "play" and strs:
                acts.append(("sfx", strs[0], kw))
            elif attr == "layer" and len(strs) >= 2:
                acts.append(("layer", strs[1], {"key": strs[0], **kw}))
            elif attr in ("layer_stop", "duck_ambience"):
                acts.append((attr, strs[0] if strs else "", kw))
    if not acts:
        acts.append(("call", ast.get_source_segment(src, node)[:60], {}))
    return acts


def beats_of(path):
    src = Path(path).read_text()
    tree = ast.parse(src)
    out = []
    for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
        length = None
        for st in cls.body:
            if isinstance(st, ast.Assign) and any(getattr(t, "id", "") == "LENGTH" for t in st.targets):
                if isinstance(st.value, ast.Constant):
                    length = float(st.value.value)
        beats = []
        for c in ast.walk(cls):
            if (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "at"
                    and len(c.args) == 2):
                t = c.args[0]
                if isinstance(t, ast.Constant) and isinstance(t.value, (int, float)):
                    tv = float(t.value)
                elif ast.get_source_segment(src, t) == "self.LENGTH" and length is not None:
                    tv = length
                else:
                    continue                           # computed times (showcase) are runtime-only
                for kind, name, kw in describe(c.args[1], src):
                    beats.append({"t": tv, "kind": kind, "name": name, "kw": kw})
        if beats:
            beats.sort(key=lambda b: b["t"])
            out.append({"file": str(Path(path).resolve().relative_to(ROOT)), "class": cls.name,
                        "LENGTH": length, "beats": beats})
    return out


def analyse(tl, lines_db):
    errs, notes = [], []
    prev_end, prev = None, None
    for b in tl["beats"]:
        if b["kind"] in ("line", "sfx", "layer"):
            p = find_audio(b["name"])
            b["audio"] = str(p.relative_to(ROOT)) if p else None
            if p is None:
                errs.append(f"{tl['class']} t={b['t']}: {b['kind']} '{b['name']}' has no audio file")
            if b["kind"] == "line":
                if b["name"] not in lines_db:
                    errs.append(f"{tl['class']} t={b['t']}: line '{b['name']}' not in content/dialogue")
                d = dur(p) if p else None
                b["seconds"] = round(d, 2) if d else None
                if prev_end is not None and b["t"] < prev_end and b["kw"].get("queue") is not False:
                    errs.append(f"{tl['class']}: line '{b['name']}' at {b['t']} s overlaps '{prev}' "
                                f"(ends {prev_end:.2f} s)")
                elif prev_end is not None and b["t"] < prev_end:
                    notes.append(f"{tl['class']}: '{b['name']}' interrupts '{prev}' at {b['t']} s (queue=False)")
                if d:
                    prev_end, prev = b["t"] + d, b["name"]
    ts = [b["t"] for b in tl["beats"]]
    # silence = no new beat AND no voice line still playing (one-shot sfx/layers are not timed here)
    busy_until, g = None, (0.0, 0.0)
    for b in tl["beats"]:
        start = b["t"] if busy_until is None else max(busy_until, prev_t)
        if busy_until is not None and b["t"] - start > g[0]:
            g = (b["t"] - start, start)
        prev_t = b["t"]
        busy_until = max(busy_until or 0.0, b["t"] + (b.get("seconds") or 0.0))
    tl["longest_silence_s"] = round(g[0], 2)
    tl["longest_silence_at"] = g[1]
    if tl["LENGTH"] is not None and ts and ts[-1] > tl["LENGTH"]:
        errs.append(f"{tl['class']}: beat at {ts[-1]} s after LENGTH {tl['LENGTH']}")
    return errs, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", default=[str(ROOT / "game/narrative/cinematic.py"),
                                                   str(ROOT / "game/narrative/chapter2.py")])
    ap.add_argument("--json")
    a = ap.parse_args()
    lines_db = {}
    for f in (ROOT / "content/dialogue").glob("*.json"):
        lines_db.update(json.loads(f.read_text()))
    report = {"timelines": [], "errors": [], "notes": []}
    for f in a.files:
        for tl in beats_of(f):
            e, n = analyse(tl, lines_db)
            report["errors"] += e
            report["notes"] += n
            report["timelines"].append(tl)
    for tl in report["timelines"]:
        print(f"== {tl['class']} ({tl['file']}) LENGTH={tl['LENGTH']}  longest silence "
              f"{tl['longest_silence_s']} s at {tl['longest_silence_at']} s")
        for b in tl["beats"]:
            extra = f" [{b['seconds']} s]" if b.get("seconds") else ""
            print(f"  {b['t']:6.2f}  {b['kind']:<13} {b['name']}{extra}")
    print(json.dumps({"errors": report["errors"], "notes": report["notes"]}, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=1, default=str))
    sys.exit(1 if report["errors"] else 0)


if __name__ == "__main__":
    main()
