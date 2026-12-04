#!/usr/bin/env python3
"""Streaming / draw-distance budget for a city level from its layout.json alone (no window, no glTF load).

    python3 layout_budget.py [--level northgate] [--step 4] [--json out.json]

The city (game/world/city.py) is built in 50 m cells (layout "cell", names "i_j"); architecture is merged per
cell ("arch_i_j" in stats.faces_by_object), street furniture / decals / cut-outs are hidden per cell beyond the
preset draw distance (CityLevel.update_visibility: cell centre distance minus 35 m vs DRAW[preset]), props
and vehicles have their own LOD ranges (vehicles up to DRAW[...][3]).
Walking the playable rects (layout "playable") on a --step m grid, this reports per quality preset:
  - cells whose furniture is shown, architecture faces in range, props / vehicles inside their draw distance
  - worst position (max load) and the mean - the number a streaming system must hold resident
  - the whole-level totals (what is resident today: everything is loaded at level start)
and a streaming estimate: if only cells within the furniture radius + one ring were resident, the share of the
level's architecture faces that could be unloaded at the worst position.
DRAW values are read from game/world/city.py so they cannot drift from the game.
"""
import argparse
import ast
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def draw_table():
    src = (ROOT / "game/world/city.py").read_text()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "DRAW":
            return ast.literal_eval(node.value)
    raise SystemExit("DRAW not found in game/world/city.py")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", default="northgate")
    ap.add_argument("--step", type=float, default=4.0)
    ap.add_argument("--json")
    a = ap.parse_args()
    L = json.loads((ROOT / "content/levels" / a.level / "layout.json").read_text())
    DRAW = draw_table()
    cs, b = L["cell"], L["bounds"]
    faces = L["stats"]["faces_by_object"]
    arch = {}
    for k, v in faces.items():
        if k.startswith("arch_"):
            i, j = map(int, k.split("_")[1:3])
            arch[(i, j)] = ((b[0] + (i + 0.5) * cs), (b[1] + (j + 0.5) * cs), v)
    props = [(p["pos"][0], p["pos"][1], p["src"]) for p in L["props"]]
    pts = []
    for r in L["playable"]["rects"]:
        x = r[0]
        while x <= r[2]:
            y = r[1]
            while y <= r[3]:
                pts.append((x, y))
                y += a.step
            x += a.step
    total_arch = sum(v for _, _, v in arch.values())
    out = {"level": a.level, "cell_m": cs, "cells_with_arch": len(arch), "samples": len(pts),
           "level_totals": {"triangles": L["stats"]["triangles"], "colliders": L["stats"]["colliders"],
                            "props": sum(1 for p in props if p[2] == "prop"),
                            "vehicles": sum(1 for p in props if p[2] == "vehicle"),
                            "arch_faces": total_arch, "other_faces": sum(v for k, v in faces.items()
                                                                         if not k.startswith("arch_"))},
           "presets": {}}
    for preset, (d_dec, d_cut, d_furn, d_veh) in DRAW.items():
        rows = []
        for x, y in pts:
            furn_cells = [c for c in arch.values() if max(0.0, math.hypot(c[0] - x, c[1] - y) - 35.0) <= d_furn]
            ring = [c for c in arch.values() if max(0.0, math.hypot(c[0] - x, c[1] - y) - 35.0) <= d_furn + cs]
            n_prop = sum(1 for px, py, s in props if s == "prop" and math.hypot(px - x, py - y) <= 90.0)
            n_veh = sum(1 for px, py, s in props if s == "vehicle" and math.hypot(px - x, py - y) <= d_veh)
            rows.append({"pos": (x, y), "furn_cells": len(furn_cells), "arch_faces_resident": sum(c[2] for c in ring),
                         "props": n_prop, "vehicles": n_veh})
        worst = max(rows, key=lambda r: r["arch_faces_resident"])
        out["presets"][preset] = {
            "draw": {"decal": d_dec, "cutout": d_cut, "furniture": d_furn, "vehicle": d_veh},
            "mean_furn_cells": round(sum(r["furn_cells"] for r in rows) / len(rows), 1),
            "max_props_in_range": max(r["props"] for r in rows),
            "max_vehicles_in_range": max(r["vehicles"] for r in rows),
            "worst_pos": worst["pos"], "worst_resident_arch_faces": worst["arch_faces_resident"],
            "unloadable_share_at_worst": round(1 - worst["arch_faces_resident"] / max(total_arch, 1), 3)}
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
