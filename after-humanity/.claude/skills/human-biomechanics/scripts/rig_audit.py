#!/usr/bin/env python3
"""Audit a skinned character's rig and clips in Panda3D (the runtime the game uses), headless.

    python3 rig_audit.py MODEL.glb [--clips walk,run] [--samples 12] [--ref other_game.glb] [--json out]

For each clip: steps the clip with Actor.pose() at --samples frames, forces a joint update and records every
joint's model-space position.  Reports
  - joints that move (span > 1 mm) and the largest spans          -> a clip that moves nothing = rest pose
  - "rest_pose_suspect" when no joint moves                       (the Category 2 street-infected bug: LOD
    bundles merged + GPU skinning left the near model in A-pose; fix was Actor(mergeLODBundles=False))
  - foot joints going below the ground plane (z < -3 cm)          -> clip root offset / scale error
  - loop seam: distance between first and last sampled pose       -> for looping clips (walk/run/idle)
  - joint-name compatibility with a reference rig (--ref)         -> clips from the shared animation library
                                                                     (tools/blender/anim_library.py) bind by name
Exit code 1 if any clip is a rest-pose suspect.
"""
import argparse
import json
import sys
from pathlib import Path

from panda3d.core import load_prc_file_data

load_prc_file_data("", "window-type none\naudio-library-name null\nmodel-cache-dir\nnotify-level fatal\n"
                       "notify-level-gltf error")

FOOT_HINTS = ("foot", "toe", "ankle")
LOOPING = ("walk", "run", "idle", "wander", "loop")


def joint_names(actor):
    from panda3d.core import CharacterJoint
    out = []

    def walk(p):
        if isinstance(p, CharacterJoint):
            out.append(p.get_name())
        for k in range(p.get_num_children()):
            walk(p.get_child(k))
    walk(actor.get_part_bundle("modelRoot"))
    return out


def audit(path, clips=None, samples=12, ref=None):
    from direct.actor.Actor import Actor
    a = Actor(str(Path(path).resolve()))
    names = joint_names(a)
    nodes = {n: a.expose_joint(None, "modelRoot", n) for n in names}
    nodes = {k: v for k, v in nodes.items() if v is not None}
    rep = {"file": str(path), "joints": len(names), "clips": {}, "ok": True}
    for clip in (clips or a.get_anim_names()):
        if clip not in a.get_anim_names():
            rep["clips"][clip] = {"error": "missing"}
            rep["ok"] = False
            continue
        nf = a.get_num_frames(clip)
        frames = sorted({int(round(i * (nf - 1) / max(1, samples - 1))) for i in range(samples)})
        track = {n: [] for n in nodes}
        for f in frames:
            a.pose(clip, f)
            a.update(force=True)
            for n, np_ in nodes.items():
                track[n].append(np_.get_pos(a))
        span = {n: max((p - q).length() for p in ps for q in ps) for n, ps in track.items()}
        moving = [n for n, s in span.items() if s > 0.001]
        feet = [n for n in nodes if any(h in n.lower() for h in FOOT_HINTS)]
        min_foot = min((p.z for n in feet for p in track[n]), default=None)
        seam = max(((ps[0] - ps[-1]).length() for ps in track.values()), default=0.0)
        c = {"frames": nf, "sampled": len(frames), "moving_joints": len(moving),
             "max_span_cm": round(max(span.values(), default=0) * 100, 1),
             "top": sorted(((round(s * 100, 1), n) for n, s in span.items()), reverse=True)[:5],
             "rest_pose_suspect": not moving}
        if min_foot is not None:
            c["min_foot_z_cm"] = round(min_foot * 100, 1)
            c["foot_below_ground"] = min_foot < -0.03
        if any(k in clip.lower() for k in LOOPING):
            c["loop_seam_cm"] = round(seam * 100, 1)
        rep["clips"][clip] = c
        if c["rest_pose_suspect"]:
            rep["ok"] = False
    if ref:
        r = Actor(str(Path(ref).resolve()))
        rn = set(joint_names(r))
        mine = set(names)
        rep["ref"] = {"file": str(ref), "shared": len(rn & mine), "only_here": sorted(mine - rn)[:20],
                      "only_ref": sorted(rn - mine)[:20]}
        r.cleanup()
    a.cleanup()
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--clips", default="")
    ap.add_argument("--samples", type=int, default=12)
    ap.add_argument("--ref")
    ap.add_argument("--json")
    x = ap.parse_args()
    from direct.showbase.ShowBase import ShowBase
    ShowBase(windowType="none")
    r = audit(x.model, [c for c in x.clips.split(",") if c], x.samples, x.ref)
    print(json.dumps(r, default=str))
    if x.json:
        Path(x.json).write_text(json.dumps(r, indent=1, default=str))
    sys.exit(0 if r["ok"] else 1)
