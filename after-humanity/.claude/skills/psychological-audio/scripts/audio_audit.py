#!/usr/bin/env python3
"""Audit the game's audio set: loudness, peaks, loop seams and code references.  Needs ffmpeg (no window).

    python3 audio_audit.py [--dir content/audio] [--json out.json] [--check]

Per .ogg file (content/audio/{ambience,sfx,voice}):
  integrated loudness (LUFS) and loudness range (LU) via ffmpeg's ebur128 filter, true peak (dBTP)
  duration, sample rate, channels
  for *_loop files: seam jump = |last sample - first sample| and the RMS of the first/last 20 ms -
  a click at the loop point is the most common audible defect in looping ambience
Cross-checks the code: every literal sound name passed to audio.play / layer / say (and voice line ids
in content/dialogue/*.json) must exist as a file; files never referenced are listed (dead weight).
--check exits 1 on: decoded samples above full scale (corrupt/clipping encode), a missing referenced sound, a true peak above -1.0 dBTP, a loop seam jump > 0.1 FS.
Targets (docs/narrative/HORROR_DIRECTION.md "quiet first"): voice -20..-14 LUFS, ambience beds well
under voice (-38..-22 LUFS) so ducking (AudioManager.duck_ambience) has headroom.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
TARGET = {"voice": (-20.0, -14.0), "ambience": (-38.0, -22.0), "sfx": (-34.0, -10.0)}
# any string literal shaped like a sound name, and f-string prefixes such as f"sfx_step_{surface}_{n}"
REF = re.compile(r"""(?<![A-Za-z0-9_])["']((?:sfx|amb)_[A-Za-z0-9_]+)["']""")
LAYER_KEY = re.compile(r"""\.layer(?:_stop)?\(\s*["']([A-Za-z0-9_]+)["']""")   # first arg = layer name, not a file
PREFIX = re.compile(r"""f["']((?:sfx|amb)_[A-Za-z0-9_]*)\{""")


def loudness(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True)
    txt = r.stderr
    summ = txt[txt.rfind("Summary:"):]
    def grab(key):
        m = re.search(key + r":\s+(-?[\d.]+|-inf)", summ)
        return float(m.group(1)) if m and m.group(1) != "-inf" else None
    return grab(r"I"), grab(r"LRA"), grab(r"Peak")


def pcm(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-"],
                       capture_output=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels:format=duration",
                        "-of", "json", str(path)], capture_output=True, text=True)
    d = json.loads(r.stdout)
    s = d["streams"][0]
    return float(d["format"]["duration"]), int(s["sample_rate"]), int(s["channels"])


def code_refs():
    refs, keys = {}, set()
    for f in (ROOT / "game").rglob("*.py"):
        txt = f.read_text()
        for m in REF.finditer(txt):
            refs.setdefault(m.group(1), set()).add(str(f.relative_to(ROOT)))
        keys.update(LAYER_KEY.findall(txt))
        for m in PREFIX.finditer(txt):
            refs.setdefault(m.group(1) + "*", set()).add(str(f.relative_to(ROOT)))
    for f in (ROOT / "content/dialogue").glob("*.json"):
        for k in json.loads(f.read_text()):
            if not k.startswith("_"):
                refs.setdefault(k, set()).add(str(f.relative_to(ROOT)))
    return refs, keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "content/audio"))
    ap.add_argument("--json")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = sorted(Path(a.dir).rglob("*.ogg"))
    out = {"files": {}, "missing_refs": [], "unreferenced": [], "violations": [], "out_of_target": []}
    for f in files:
        cat = f.parent.name
        lufs, lra, tp = loudness(f)
        dur, sr, ch = probe(f)
        e = {"category": cat, "lufs": lufs, "lra": lra, "true_peak_dbtp": tp, "seconds": round(dur, 2),
             "rate": sr, "channels": ch}
        x = pcm(f)
        overs = int((np.abs(x) > 1.0).sum())
        e["sample_peak_fs"] = round(float(np.abs(x).max()), 3) if len(x) else None
        e["samples_over_full_scale"] = overs
        if overs:
            first = int(np.argmax(np.abs(x) > 1.0))
            e["first_over_s"] = round(first / sr, 4)
            out["violations"].append(f"{f.name}: {overs} decoded samples above full scale (max "
                                     f"{e['sample_peak_fs']} FS at {e['first_over_s']} s) - clips at playback")
        if "_loop" in f.stem:
            n = int(0.02 * sr)
            if len(x) > 2 * n:
                e["seam_jump"] = round(float(abs(x[-1] - x[0])), 4)
                e["seam_rms_head_tail"] = [round(float(np.sqrt(np.mean(x[:n] ** 2))), 4),
                                           round(float(np.sqrt(np.mean(x[-n:] ** 2))), 4)]
                if e["seam_jump"] > 0.1:
                    out["violations"].append(f"{f.name}: loop seam jump {e['seam_jump']}")
        if tp is not None and tp > -1.0:
            out["violations"].append(f"{f.name}: true peak {tp} dBTP > -1.0")
        lo, hi = TARGET.get(cat, (-99, 0))
        if lufs is not None and not (lo <= lufs <= hi):
            out["out_of_target"].append(f"{f.name}: {lufs} LUFS (target {lo}..{hi} for {cat})")
        out["files"][f.stem] = e
    refs, layer_keys = code_refs()
    have = set(out["files"])
    # a literal that is only a layer key, or the stem of numbered variants (sfx_step_asphalt -> _1.._4), is not missing
    refs = {k: v for k, v in refs.items()
            if k in have or k.endswith("*") or not (k in layer_keys or any(h.startswith(k + "_") for h in have))}
    stems = {k for k in set(code_refs()[0]) if any(h.startswith(k + "_") for h in have)}
    voice_ids = {k for k, v in refs.items() if any("dialogue" in s for s in v)}
    for name, where in sorted(refs.items()):
        if name not in have and name not in voice_ids:
            out["missing_refs"].append({"name": name, "used_in": sorted(where)})
            out["violations"].append(f"missing sound {name} (used in {sorted(where)[0]})")
    out["dialogue_lines_without_audio"] = sorted(voice_ids - have)
    prefixes = [k[:-1] for k in refs if k.endswith("*")] + [k + "_" for k in stems]
    out["unreferenced"] = sorted(h for h in have - set(refs) if not any(h.startswith(p) for p in prefixes))
    out["missing_refs"] = [m for m in out["missing_refs"] if not m["name"].endswith("*")]
    out["violations"] = [v for v in out["violations"] if not (v.startswith("missing sound") and "*" in v)]
    cats = {}
    for e in out["files"].values():
        if e["lufs"] is not None:
            cats.setdefault(e["category"], []).append(e["lufs"])
    out["category_lufs"] = {k: {"min": min(v), "max": max(v), "median": float(np.median(v)), "n": len(v)}
                            for k, v in cats.items()}
    print(json.dumps({k: out[k] for k in ("category_lufs", "violations", "missing_refs", "unreferenced",
                                           "dialogue_lines_without_audio")}, indent=1))
    print(f"out_of_target: {len(out['out_of_target'])}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))
    sys.exit(1 if a.check and out["violations"] else 0)


if __name__ == "__main__":
    main()
