#!/usr/bin/env python3
"""Extract per-joint face pose-unit deltas from an exported character (runs in Panda3D, offscreen).

The character .glb carries a 'face_units' clip: frame i = MakeHuman face pose unit i (CC0).  Reading the
clip back through Panda3D gives each face joint's *local* transform exactly as the game will see it
(after the glTF exporter dropped non-deforming helper bones).  We store, per unit and joint, the
rotation (rotation vector, radians, relative to the rest local rotation) and the translation delta.

    python3 tools/showcase/extract_face_units.py   -> content/characters/<folder>/<folder>_face.json
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from panda3d.core import Filename, LQuaternionf, load_prc_file_data  # noqa: E402

FACE_PREFIX = ("eye.", "jaw", "levator", "oculi", "orbicularis", "oris", "risorius", "special", "temporalis", "tongue")


def quat_log(q: LQuaternionf):
    q = LQuaternionf(q)
    if q.get_r() < 0:
        q = -q
    w = max(-1.0, min(1.0, q.get_r()))
    ang = 2 * math.acos(w)
    s = math.sqrt(max(1e-12, 1 - w * w))
    if ang < 1e-6:
        return [0.0, 0.0, 0.0]
    return [q.get_i() / s * ang, q.get_j() / s * ang, q.get_k() / s * ang]


def main():
    load_prc_file_data("", "window-type offscreen\nwin-size 64 64\naudio-library-name null\nmodel-cache-dir\n"
                           "notify-level-display fatal\nnotify-level-device fatal")
    from direct.actor.Actor import Actor
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase()
    meta = json.loads((ROOT / "content" / "_cache" / "makehuman" / "face-poseunits.json").read_text())
    unit_names = meta["framemapping"]
    for folder in ("infected_nurse", "daniel_kane"):
        path = ROOT / "content" / "_cache" / f"{folder}_faceunits.glb"
        act = Actor(Filename.from_os_specific(str(path)))
        bundle = act.get_part_bundle("modelRoot")
        names, stack = [], [bundle]
        while stack:
            n = stack.pop()
            for i in range(n.get_num_children()):
                c = n.get_child(i)
                names.append(c.get_name())
                stack.append(c)
        face = sorted(n for n in names if n.startswith(FACE_PREFIX))
        nodes = {n: act.expose_joint(None, "modelRoot", n, localTransform=True) for n in face}

        def sample(anim):
            for _ in range(3):              # exposed-joint nodes lag one update behind the pose
                act.pose(anim, 0)
                act.update(force=True)
            return {n: (LQuaternionf(nodes[n].get_quat()), nodes[n].get_pos()) for n in face}
        rest = sample("fu_Rest")
        units = {}
        amp = {}
        for un in unit_names[1:]:
            if "fu_" + un not in act.get_anim_names():
                continue
            cur = sample("fu_" + un)
            d = {}
            mx = 0.0
            for n in face:
                q0, p0 = rest[n]
                q1, p1 = cur[n]
                inv0 = LQuaternionf(q0)
                inv0.invert_in_place()
                # pose == rest * delta  (Panda quaternion order); runtime: q = rest * exp(sum_k w_k * r_k)
                r = quat_log(inv0 * q1)
                dp = [p1[k] - p0[k] for k in range(3)]
                a = math.sqrt(sum(x * x for x in r))
                if a > 1e-4 or max(abs(x) for x in dp) > 1e-6:
                    d[n] = {"r": [round(x, 6) for x in r], "p": [round(x, 7) for x in dp]}
                    mx = max(mx, a)
            units[un] = d
            amp[un] = round(math.degrees(mx), 2)
        cfg = json.loads((ROOT / "tools" / "blender" / "human" / "characters.json").read_text())
        bias = next((v.get("face_rest_bias", {}) for k, v in cfg.items()
                     if isinstance(v, dict) and v.get("folder") == folder), {})
        out = {"source": "MakeHuman face-poseunits (CC0) baked through tools/blender/human/build_human.py",
               "rest_bias": bias,
               "joints": face,
               "rest": {n: {"q": [rest[n][0].get_r(), rest[n][0].get_i(), rest[n][0].get_j(), rest[n][0].get_k()],
                            "p": list(rest[n][1])} for n in face},
               "units": units, "max_angle_deg": amp}
        dst = ROOT / "content" / "characters" / folder / f"{folder}_face.json"
        dst.write_text(json.dumps(out))
        print(folder, len(face), "joints,", len(units), "units ->", dst.relative_to(ROOT))
    base.destroy()


if __name__ == "__main__":
    main()
