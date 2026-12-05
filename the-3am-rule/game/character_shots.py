#!/usr/bin/env python3
"""In-engine protagonist evidence: the exported glTF as a Panda3D Actor standing in the assembled street.

    python3 -m game.character_shots --tod day|night [--rain]

Shots: full body front / side / back (Idle), walk mid-stride side, face close-up front and 3/4.
Output docs/evidence/character/{tod}_*.png and an @@JSON line with joint/clip counts.
"""
import argparse
import json
import time
from pathlib import Path

from panda3d import core as p3d

from game import app

ROOT = Path(__file__).resolve().parents[1]


def ground_z(base, st, x, y):
    ray = p3d.CollisionRay(x, y, 20, 0, 0, -1)
    cn = p3d.CollisionNode("g")
    cn.add_solid(ray)
    cn.set_from_collide_mask(p3d.GeomNode.get_default_collide_mask())
    cn.set_into_collide_mask(0)
    np_ = base.render.attach_new_node(cn)
    q = p3d.CollisionHandlerQueue()
    tr = p3d.CollisionTraverser()
    tr.add_collider(np_, q)
    tr.traverse(st.ground)
    np_.remove_node()
    if not q.get_num_entries():
        return 0.17
    q.sort_entries()
    return q.get_entry(0).get_surface_point(base.render).z


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tod", default="day")
    ap.add_argument("--rain", action="store_true")
    ap.add_argument("--preset", default="medium")
    ap.add_argument("--glb", default="content/game/protagonist/protagonist.glb")
    ap.add_argument("--tag", default="", help="file-name prefix, e.g. before / after")
    a = ap.parse_args()
    args = argparse.Namespace(mode="shots", preset=a.preset, tod=a.tod, rain=a.rain, shots="", out="",
                              exposure=None, offscreen=True, seconds=1, frames=1)
    base, preset, st, stats = app.build(args)
    from direct.actor.Actor import Actor
    act = Actor(p3d.Filename.from_os_specific(str(ROOT / a.glb)))
    act.reparent_to(base.render)
    me = app.lot_by_number(st, 1104)
    S = st.L["section"]
    x, y = me["door_x"] - 1.5, -(S["walk"] + 2.2)            # on his front walk, facing the street
    gz = ground_z(base, st, x, y)
    act.set_pos(x, y, gz)
    act.set_h(0)                                              # glTF/Rigify faces -Y: toward the street
    out = ROOT / "docs/evidence/character"
    out.mkdir(parents=True, exist_ok=True)
    clips = act.get_anim_names()
    z = lambda h: gz + h                                      # heights above his own feet (H = 1.80 m)
    shots = {
        "full_front": ("Idle", 20, (x, y - 4.2, z(1.0)), (x, y, z(0.92)), 40),
        "full_side": ("Idle", 20, (x + 4.2, y, z(1.0)), (x, y, z(0.92)), 40),
        "full_back": ("Idle", 20, (x, y + 4.2, z(1.0)), (x, y, z(0.92)), 40),
        "walk_side": ("Walk", 7, (x + 4.2, y, z(1.0)), (x, y, z(0.92)), 40),
        "face_front": ("Idle", 20, (x, y - 0.8, z(1.66)), (x, y, z(1.64)), 30),
        "face_34": ("Idle", 20, (x + 0.6, y - 0.6, z(1.66)), (x, y, z(1.64)), 30),
        "hands": ("Idle", 20, (x + 0.2, y - 1.1, z(0.95)), (x, y, z(0.85)), 34),
        "collar": ("Idle", 20, (x + 0.35, y - 0.75, z(1.52)), (x, y, z(1.45)), 30),
        "chest_shoulder": ("Idle", 20, (x - 0.55, y - 1.0, z(1.35)), (x, y, z(1.28)), 34),
        "jeans_shoes": ("Idle", 20, (x + 0.6, y - 1.6, z(0.55)), (x, y, z(0.45)), 38),
    }
    done = {}
    for n, (clip, f, pos, at, fov) in shots.items():
        act.pose(clip, f)
        app.look(base, pos, at, fov)
        for _ in range(3):
            base.task_mgr.step()
        p = out / f"{a.tag + '_' if a.tag else ''}{a.tod}{'_rain' if a.rain else ''}_{n}.png"
        base.graphicsEngine.render_frame()
        base.win.save_screenshot(p3d.Filename.from_os_specific(str(p)))
        done[n] = str(p.relative_to(ROOT))
    print("@@JSON@@" + json.dumps({"ok": True, "clips": clips, "joints": len(act.get_joints()),
                                   "ground_z": round(gz, 3), "shots": done, "build_s": stats["build_s"]}))


if __name__ == "__main__":
    main()
