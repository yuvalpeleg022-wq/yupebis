#!/usr/bin/env python3
"""Inspect a model exactly as the game loads it: Panda3D 1.10.16 + panda3d-gltf 1.3.0, no window.

    python3 inspect_model.py MODEL [MODEL...] [--json out.json]

Per file: Geoms, triangles, vertices, vertex columns (tangent present?), textures (size / format / stage
mode), materials, Z-up bounds, and - when the file is skinned or has morphs - the Actor view the game uses
(joints, morph sliders, clips with frame counts and fps).  Warnings cover mistakes this project has hit:
  - normal map without tangents             -> export_tangents=True
  - > 100 skinned joints                    -> GPU skinning budget (hero rigs use 88-90)
  - prop not grounded at z = 0              -> CityLevel places props/vehicles at ground z
  - clip fps not finite / 0 frames          -> loaded by the wrong loader (assimp) or a stale model cache
  - texture > 4096 px
The model cache is disabled (model-cache-dir empty, as in game/main.py): a stale cache entry once made a
fixed asset still load broken (see SKILL.md "Common failure modes").
"""
import argparse
import json
import math
from pathlib import Path

from panda3d.core import load_prc_file_data

load_prc_file_data("", "window-type none\naudio-library-name null\nmodel-cache-dir\nnotify-level fatal\n"
                       "notify-level-gltf error")

JOINT_BUDGET = 100


def inspect(base, path):
    from panda3d.core import MaterialAttrib, NodePath, TextureAttrib
    p = str(Path(path).resolve())
    try:
        model = base.loader.load_model(p)
    except Exception as e:                                       # noqa: BLE001
        return {"file": str(path), "error": f"{type(e).__name__}: {e}"}
    holder = NodePath("holder")
    model.reparent_to(holder)                                     # bounds include the root's Y-up->Z-up xform
    r = {"file": str(path), "geoms": 0, "triangles": 0, "vertices": 0, "columns": set(), "textures": {},
         "materials": set(), "warnings": []}
    for gnp in model.find_all_matches("**/+GeomNode"):
        gn = gnp.node()
        for i in range(gn.get_num_geoms()):
            g = gn.get_geom(i)
            r["geoms"] += 1
            vd = g.get_vertex_data()
            r["vertices"] += vd.get_num_rows()
            fmt = vd.get_format()
            for a in range(fmt.get_num_arrays()):
                arr = fmt.get_array(a)
                for c in range(arr.get_num_columns()):
                    r["columns"].add(arr.get_column(c).get_name().get_name())
            for k in range(g.get_num_primitives()):
                r["triangles"] += g.get_primitive(k).decompose().get_num_primitives()
            st = gn.get_geom_state(i)
            ma = st.get_attrib(MaterialAttrib)
            if ma and ma.get_material():
                r["materials"].add(ma.get_material().get_name() or "unnamed")
            ta = st.get_attrib(TextureAttrib)
            if ta:
                for s in range(ta.get_num_on_stages()):
                    stage = ta.get_on_stage(s)
                    t = ta.get_on_texture(stage)
                    r["textures"][t.get_name()] = {"size": [t.get_x_size(), t.get_y_size()],
                                                   "format": str(t.get_format()), "mode": str(stage.get_mode())}
    b = holder.get_tight_bounds()
    if b:
        lo, hi = b
        r["bounds"] = {"min": [round(v, 3) for v in lo], "max": [round(v, 3) for v in hi]}
    skinned = not model.find("**/+Character").is_empty()
    if skinned:
        from direct.actor.Actor import Actor
        from panda3d.core import CharacterJoint, CharacterSlider
        a = Actor(p)
        joints, sliders = [], []

        def walk(part):
            if isinstance(part, CharacterJoint):
                joints.append(part.get_name())
            elif isinstance(part, CharacterSlider):
                sliders.append(part.get_name())
            for k in range(part.get_num_children()):
                walk(part.get_child(k))
        walk(a.get_part_bundle("modelRoot"))
        r["joints"], r["sliders"] = len(joints), sliders
        r["clips"] = []
        for n in a.get_anim_names():
            c = a.get_anim_control(n)
            fps = c.get_anim().get_base_frame_rate()
            r["clips"].append({"name": n, "frames": c.get_num_frames(), "fps": fps if math.isfinite(fps) else None})
            if not math.isfinite(fps) or c.get_num_frames() < 1:
                r["warnings"].append(f"clip {n}: fps {fps}, {c.get_num_frames()} frames (wrong loader / stale cache?)")
        if len(joints) > JOINT_BUDGET:
            r["warnings"].append(f"{len(joints)} joints > {JOINT_BUDGET} (GPU skinning budget)")
        a.cleanup()
    elif "bounds" in r and abs(r["bounds"]["min"][2]) > 0.05:
        r["warnings"].append(f"not grounded: min z = {r['bounds']['min'][2]} (props are placed at ground z)")
    if any("normal" in t["mode"].lower() for t in r["textures"].values()) and "tangent" not in r["columns"]:
        r["warnings"].append("normal map without tangents: export with export_tangents=True")
    for n, t in r["textures"].items():
        if max(t["size"]) > 4096:
            r["warnings"].append(f"texture {n} is {t['size']} (> 4096)")
    r["columns"], r["materials"] = sorted(r["columns"]), sorted(r["materials"])
    model.remove_node()
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase(windowType="none")
    out = [inspect(base, m) for m in a.models]
    for r in out:
        short = {k: r.get(k) for k in ("file", "error", "geoms", "triangles", "vertices", "joints", "sliders",
                                       "clips", "materials", "warnings", "bounds") if r.get(k) not in (None, [])}
        short["textures"] = len(r.get("textures", {}))
        print(json.dumps(short))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main()
