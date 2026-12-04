#!/usr/bin/env python3
"""Morph-target (shape key) compatibility asset: Blender bpy 5.1 -> glTF morph targets -> Panda3D sliders.

    python3 -I morph_head.py --out DIR [--names JawOpen,LipsKiss,...] [--subdiv 4]

AFTER HUMANITY's in-game faces are JOINT-driven (35 MakeHuman face bones, "face units" - see
docs/pipeline/FACIAL_ANIMATION.md) because Panda3D morphs are skinned on the CPU (measured cost in
docs/reports/PERFORMANCE.md).  Morph targets are still the path for offline/hero work and for third-party
heads (ARKit-52 style), so this script produces a test head whose shape keys carry the project's own unit
names, each moving a known region by a known amount, for scripts/morph_audit.py to verify after import.

Writes DIR/morph_head.glb and DIR/morph_head_report.json (vertices, keys, expected max displacement).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import bpy  # noqa: I001
import bmesh
from mathutils import Vector

# unit name -> (region predicate on the rest position, displacement vector in metres)
UNITS = {
    "JawDrop": (lambda c: c.z < -0.02 and c.y < -0.03, Vector((0, 0, -0.018))),
    "LipsKiss": (lambda c: abs(c.z + 0.035) < 0.02 and c.y < -0.07 and abs(c.x) < 0.035, Vector((0, -0.012, 0))),
    "MouthLeftPullSide": (lambda c: abs(c.z + 0.035) < 0.02 and c.y < -0.06 and c.x > 0.015, Vector((0.009, 0.003, 0.002))),
    "MouthRightPullSide": (lambda c: abs(c.z + 0.035) < 0.02 and c.y < -0.06 and c.x < -0.015, Vector((-0.009, 0.003, 0.002))),
    "LeftUpperLidClosed": (lambda c: abs(c.z - 0.03) < 0.012 and c.y < -0.07 and 0.015 < c.x < 0.05, Vector((0, 0, -0.008))),
    "RightUpperLidClosed": (lambda c: abs(c.z - 0.03) < 0.012 and c.y < -0.07 and -0.05 < c.x < -0.015, Vector((0, 0, -0.008))),
    "LeftInnerBrowUp": (lambda c: abs(c.z - 0.055) < 0.012 and c.y < -0.065 and 0.0 < c.x < 0.03, Vector((0, 0, 0.007))),
    "RightInnerBrowUp": (lambda c: abs(c.z - 0.055) < 0.012 and c.y < -0.065 and -0.03 < c.x < 0.0, Vector((0, 0, 0.007))),
}


def build(out, names=None, subdiv=4):
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=0.1)
    for v in bm.verts:                       # head-ish proportions: taller, narrower, face toward -Y
        v.co = Vector((v.co.x * 0.78, v.co.y * 0.95, v.co.z * 1.18))
    me = bpy.data.meshes.new("head")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("morph_head", me)
    bpy.context.collection.objects.link(ob)
    basis = ob.shape_key_add(name="Basis")
    use = {k: v for k, v in UNITS.items() if not names or k in names}
    expect = {}
    for name, (pred, d) in use.items():
        sk = ob.shape_key_add(name=name, from_mix=False)
        n = 0
        for i, v in enumerate(me.vertices):
            if pred(v.co):
                sk.data[i].co = basis.data[i].co + d
                n += 1
        expect[name] = {"vertices": n, "max_disp_m": round(d.length, 5)}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=str(out / "morph_head.glb"), export_format="GLB", use_selection=True,
                              export_morph=True, export_morph_normal=True,
                              # panda3d-gltf 1.3.0 cannot read sparse accessors (KeyError 'bufferView')
                              export_try_sparse_sk=False, export_try_omit_sparse_sk=False)
    rep = {"vertices": len(me.vertices), "keys": expect, "empty_keys": [k for k, v in expect.items() if not v["vertices"]],
           "seconds": round(time.time() - t0, 2)}
    (out / "morph_head_report.json").write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--names", default="")
    ap.add_argument("--subdiv", type=int, default=4)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    r = build(a.out, [n for n in a.names.split(",") if n], a.subdiv)
    print("@@JSON@@" + json.dumps(r))
