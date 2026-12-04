#!/usr/bin/env python3
"""Summarise / compare FrameProfiler sessions (profiling/<label>_<stamp>.json written by game/debug/profiler.py).

    python3 summarize_session.py SESSION.json [BASELINE.json] [--budget-ms 33.3] [--json out.json]

Per session: renderer + quality + resolution from "context" (a number without its renderer string is not
quotable), the whole-run summary, and a per-tag breakdown from "per_second" (tags: play / cinematic / document /
dead / ending / breaker ...): seconds, mean fps, worst-second fps, mean and worst max_ms, RSS growth.
Flags:
  hitch      seconds whose max_ms > 4x the tag's median frame (stalls: loading, shader compile, A* bursts)
  leak       RSS growth > 150 MB over the run excluding the first 20 s
  budget     share of play seconds whose avg_ms exceeds --budget-ms (33.3 = 30 fps)
With BASELINE: per-tag delta of mean fps and p95 frame and a REGRESSION verdict when play mean fps drops
> 10 % or play hitch count doubles - only valid when both sessions share renderer, quality and resolution
(the script refuses to compare otherwise).
"""
import argparse
import json
import statistics
import sys
from pathlib import Path


def load(p):
    d = json.loads(Path(p).read_text())
    ctx = d.get("context", {})
    per = d.get("per_second", [])
    tags = {}
    for s in per:
        tags.setdefault(s["tag"] or "untagged", []).append(s)
    out = {"file": str(p), "renderer": ctx.get("renderer"), "quality": ctx.get("quality"),
           "resolution": ctx.get("resolution"), "load_seconds": ctx.get("load_seconds"),
           "level_stats": ctx.get("level_stats"), "summary": d.get("summary"),
           "wall_seconds": d.get("wall_seconds"), "tags": {}, "flags": []}
    for tag, ss in tags.items():
        fps = [s["fps"] for s in ss if s["fps"] > 0.5]           # first second of a phase can read ~0.1
        avg = [s["avg_ms"] for s in ss]
        med = statistics.median(avg) if avg else 0
        hitches = [s for s in ss if s["max_ms"] > 4 * max(med, 1)]
        out["tags"][tag] = {"seconds": len(ss), "mean_fps": round(statistics.mean(fps), 1) if fps else None,
                            "worst_second_fps": min(fps) if fps else None,
                            "median_avg_ms": round(med, 2), "worst_max_ms": max(s["max_ms"] for s in ss),
                            "hitch_seconds": len(hitches),
                            "hitch_at": [s["t"] for s in hitches][:10]}
    rss = [s["rss_mb"] for s in per if s["t"] > 20]
    if len(rss) > 2:
        out["rss_growth_mb"] = round(rss[-1] - rss[0], 1)
        if out["rss_growth_mb"] > 150:
            out["flags"].append(f"leak? RSS +{out['rss_growth_mb']} MB after warm-up")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("baseline", nargs="?")
    ap.add_argument("--budget-ms", type=float, default=33.3)
    ap.add_argument("--json")
    a = ap.parse_args()
    s = load(a.session)
    play = [x for x in json.loads(Path(a.session).read_text())["per_second"] if x["tag"] == "play"]
    if play:
        over = sum(x["avg_ms"] > a.budget_ms for x in play)
        s["budget"] = {"budget_ms": a.budget_ms, "play_seconds_over": over,
                       "share_over": round(over / len(play), 3)}
    for tag, t in s["tags"].items():
        if t["hitch_seconds"]:
            s["flags"].append(f"{tag}: {t['hitch_seconds']} hitch seconds (first at t={t['hitch_at'][:3]})")
    res = {"session": s}
    if a.baseline:
        b = load(a.baseline)
        same = all(s[k] == b[k] for k in ("renderer", "quality", "resolution"))
        if not same:
            print(json.dumps({"error": "not comparable: renderer/quality/resolution differ",
                              "session": {k: s[k] for k in ("renderer", "quality", "resolution")},
                              "baseline": {k: b[k] for k in ("renderer", "quality", "resolution")}}, indent=1))
            sys.exit(2)
        delta = {}
        for tag in set(s["tags"]) & set(b["tags"]):
            x, y = s["tags"][tag], b["tags"][tag]
            if x["mean_fps"] and y["mean_fps"]:
                delta[tag] = {"mean_fps": round(x["mean_fps"] - y["mean_fps"], 1),
                              "pct": round(100 * (x["mean_fps"] - y["mean_fps"]) / y["mean_fps"], 1),
                              "hitch_seconds": x["hitch_seconds"] - y["hitch_seconds"]}
        p = delta.get("play")
        verdict = "REGRESSION" if p and (p["pct"] < -10 or (s["tags"]["play"]["hitch_seconds"] >
                                                             2 * max(1, b["tags"]["play"]["hitch_seconds"]))) else "OK"
        res.update({"baseline": b["file"], "delta": delta, "verdict": verdict})
    print(json.dumps(res, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))
    sys.exit(1 if res.get("verdict") == "REGRESSION" else 0)


if __name__ == "__main__":
    main()
