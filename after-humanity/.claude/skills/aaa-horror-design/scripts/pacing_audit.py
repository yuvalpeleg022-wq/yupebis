#!/usr/bin/env python3
"""Horror pacing audit from a real play session (profiling/<label>_<stamp>.json).  Pure Python.

    python3 pacing_audit.py SESSION.json [--json out.json]

The FrameProfiler records one sample per second tagged with the game mode (play / cinematic / document / dead /
ending / breaker ...) and, at the end, the EventBus event names (names only, last 400).  From that this reports
the shape of the experience, which is what docs/narrative/HORROR_DIRECTION.md designs for:
  - time share per mode; number and length of interactive stretches ("play" runs between interruptions)
  - longest uninterrupted play stretch (> 180 s with no cinematic/document/threat = flat pacing)
  - deaths (entries into "dead"), and the gap between consecutive deaths (< 60 s = frustration loop)
  - threat density from events: player_hit, player_shove, chase/alert style events per play minute
  - noise events per play minute (the player's own footprint; sprint-heavy play shows up here)
It is an analysis of one run - the bot (game/bot/autoplay.py) plays differently from a person, so treat the
numbers as a regression baseline for pacing changes, not as a player study.
"""
import argparse
import collections
import json
from pathlib import Path

INTERRUPT = {"cinematic", "document", "dead", "ending"}
THREAT_EVENTS = ("player_hit", "player_shove", "alert", "chase", "infected_alert", "scare", "stinger")


def runs(tags):
    out, cur, start = [], None, 0
    for i, t in enumerate(tags + [None]):
        if t != cur:
            if cur is not None:
                out.append((cur, start, i - start))
            cur, start = t, i
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--json")
    a = ap.parse_args()
    d = json.loads(Path(a.session).read_text())
    tags = [s["tag"] or "untagged" for s in d["per_second"]]
    n = len(tags)
    share = {k: round(v / n, 3) for k, v in collections.Counter(tags).items()} if n else {}
    rs = runs(tags)
    play_runs = [L for t, _, L in rs if t == "play"]
    deaths = [s for t, s, _ in rs if t == "dead"]
    death_gaps = [b - a for a, b in zip(deaths, deaths[1:])]
    ev = collections.Counter(d.get("events", []))
    play_min = max(tags.count("play") / 60.0, 1e-6)
    threat = sum(v for k, v in ev.items() if any(k.startswith(t) for t in THREAT_EVENTS))
    out = {"file": a.session, "seconds_sampled": n, "wall_seconds": d.get("wall_seconds"),
           "final_state": d.get("final_state"), "mode_share": share,
           "sequence": [(t, s, L) for t, s, L in rs][:60],
           "play_stretches": len(play_runs), "longest_play_s": max(play_runs, default=0),
           "median_play_s": sorted(play_runs)[len(play_runs) // 2] if play_runs else 0,
           "deaths": len(deaths), "death_gaps_s": death_gaps,
           "threat_events": threat, "threat_per_play_min": round(threat / play_min, 2),
           "noise_per_play_min": round(ev.get("noise", 0) / play_min, 1),
           "events_truncated": len(d.get("events", [])) >= 400, "flags": []}
    if out["longest_play_s"] > 180:
        out["flags"].append(f"flat stretch: {out['longest_play_s']} s of play with no cinematic/document/death")
    if any(g < 60 for g in death_gaps):
        out["flags"].append(f"death loop: deaths {death_gaps} s apart")
    if out["events_truncated"]:
        out["flags"].append("event list is the last 400 only: threat density is a lower bound for long runs")
    print(json.dumps(out, indent=1, default=str))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
