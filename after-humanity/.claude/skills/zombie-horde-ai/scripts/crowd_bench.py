#!/usr/bin/env python3
"""Scaling benchmark for the street-infected AI on the REAL Northgate nav grid, pure Python (no window).

    python3 crowd_bench.py [--counts 22,50,100,200,400] [--ticks 120] [--json out.json]

Builds the nav grid the way game/world/city_runtime.build_city_nav does - layout.json nav rects as floors, minus
every collider footprint at body height (0.3-1.8 m above ground) - using the shipped NavGrid class, then for N
agents scattered on walkable cells measures, per simulated 60 Hz tick:
  perception   game/ai/perception.py in_fov + sight_range + can_hear against one player (what every near agent
               does every frame; mid agents at 5 Hz, far at 1 Hz - the StreetCrowd tier rule is applied)
  paths        A* requests (NavGrid.find_path) under the shipped budget of 1 request/frame vs. an unbudgeted
               "everyone repaths on alert" burst - the reason StreetCrowd.path_budget exists
Prints one JSON object: grid size, walkable ratio, per-count ms/tick for each part, the tier split and the
worst single A* time.  Numbers are CPU-only Python costs on this machine; compare relative, quote the host.
Solid props and vehicles get colliders at runtime from their model bounds (CityLevel._obb) and are NOT in
layout.json, so this grid is more open than the shipped one around parked cars - treat paths as optimistic.
The ground model is approximated by the walkway height (layout ground.walk_h) - raised podium/steps are
floors in the game too, so the obstacle set matches except for colliders sitting on the podium.
"""
import argparse
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from game.ai import perception as P          # noqa: E402  (pure logic)
from game.ai.navgrid import NavGrid          # noqa: E402

FLOOR_TAGS = ("ground", "walk", "podium", "stair_ramp", "floor")
NEAR, MID, HIDE = 40.0, 95.0, 170.0          # game/ai/street.py (importing it pulls in Panda3D Actor)
SIGHT = P.SightParams(fov_deg=115.0, dark_range=3.2, lit_range=12.0, beam_range=17.0, beam_glow_range=8.5,
                      crouch_factor=0.6)


def build_nav(layout):
    nv = layout["nav"]
    nav = NavGrid(nv["bounds"], nv["cell"], agent_radius=0.35)
    for r in nv["rects"]:
        nav.add_floor(r)
    gz = float(layout["ground"].get("walk_h", 0.15))
    b = nv["bounds"]
    blocked = 0
    for c in layout["colliders"]:
        if c["tag"] in FLOOR_TAGS:
            continue
        if "min" in c:                                   # axis-aligned box
            lo, hi = c["min"], c["max"]
            ctr = [(lo[i] + hi[i]) / 2 for i in range(3)]
            half = [(hi[i] - lo[i]) / 2 for i in range(3)]
        else:                                            # oriented box (scaffold, fences, ...)
            ctr, half = c["center"], c["half"]
        cx, cy = ctr[0], ctr[1]
        if not (b[0] - 2 <= cx <= b[2] + 2 and b[1] - 2 <= cy <= b[3] + 2):
            continue
        if ctr[2] + half[2] > gz + 0.3 and ctr[2] - half[2] < gz + 1.8:
            nav.block_box(cx, cy, half[0], half[1], c.get("h", 0.0))
            blocked += 1
    nav.rebuild()
    return nav, blocked


def bench(nav, n, ticks, player, rng):
    agents = []
    while len(agents) < n:
        p = nav.random_walkable(rng)
        if p:
            a = rng.uniform(0, 2 * math.pi)
            agents.append((p, (math.cos(a), math.sin(a))))
    tiers = {"near": 0, "mid": 0, "far": 0, "hidden": 0}
    for p, _ in agents:
        d = math.dist(p, player)
        tiers["near" if d < NEAR else "mid" if d < MID else "far" if d < HIDE else "hidden"] += 1
    # perception, tiered like StreetCrowd.update (near every tick, mid 5 Hz, far 1 Hz, hidden never)
    per = []
    for t in range(ticks):
        t0 = time.perf_counter()
        for k, (p, f) in enumerate(agents):
            d = math.dist(p, player)
            if d >= HIDE or (d >= MID and (t + k) % 60) or (d >= NEAR and (t + k) % 12):
                continue
            rng_ = P.sight_range(SIGHT, 1.0, 0.0, 0.0, False)
            _ = d <= rng_ and P.in_fov(p, f, player, SIGHT.fov_deg)
            _ = P.can_hear(p, player, P.NOISE["sprint"], False)
        per.append((time.perf_counter() - t0) * 1000)
    # paths: budget 1/frame (what ships) vs burst (all near+mid agents repath the same frame)
    path_ms = []
    for p, _ in agents[:min(len(agents), 60)]:
        t0 = time.perf_counter()
        nav.find_path(p, player)
        path_ms.append((time.perf_counter() - t0) * 1000)
    hostile = tiers["near"] + tiers["mid"]
    mean_path = statistics.mean(path_ms) if path_ms else 0.0
    return {"agents": n, "tiers": tiers,
            "perception_ms_per_tick": round(statistics.mean(per), 3),
            "perception_p95_ms": round(sorted(per)[int(0.95 * (len(per) - 1))], 3),
            "astar_mean_ms": round(mean_path, 2), "astar_max_ms": round(max(path_ms, default=0), 2),
            "budgeted_path_ms_per_frame": round(mean_path, 2),
            "burst_path_ms_one_frame": round(mean_path * hostile, 1),
            "frames_to_serve_burst_at_budget": hostile}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", default=str(ROOT / "content/levels/northgate/layout.json"))
    ap.add_argument("--counts", default="22,50,100,200,400")
    ap.add_argument("--ticks", type=int, default=120)
    ap.add_argument("--json")
    a = ap.parse_args()
    layout = json.loads(Path(a.layout).read_text())
    t0 = time.perf_counter()
    nav, blocked = build_nav(layout)
    build_ms = (time.perf_counter() - t0) * 1000
    player = tuple(layout["player_start"]["pos"][:2])
    if not nav.walkable(*player):
        ij = nav.nearest_walkable(*player)
        player = nav.center(*ij)
    out = {"layout": a.layout, "grid": [nav.w, nav.h], "cell": nav.cell,
           "walkable_ratio": round(float(nav.walk.mean()), 3), "obstacles_blocked": blocked,
           "nav_build_ms": round(build_ms, 1), "player": player, "runs": []}
    for n in [int(x) for x in a.counts.split(",")]:
        out["runs"].append(bench(nav, n, a.ticks, player, random.Random(n)))
    print(json.dumps(out))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
