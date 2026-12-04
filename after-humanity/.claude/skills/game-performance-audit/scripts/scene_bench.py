#!/usr/bin/env python3
"""Render-path micro-benchmarks for Panda3D 1.10 on this machine (run under xvfb-run; llvmpipe = CPU GL).

  instancing:  python3 scene_bench.py instancing MODEL.glb [--count 400] [--frames 60] [--res 1280x720]
      Draws COUNT copies of MODEL in a grid four ways and times full frames (cull + draw + swap):
        copies     separate NodePaths (copy_to)                     - one cull + one batch per copy per geom
        instance   instance_to under N placeholders                 - what CityLevel._load_props does
        flatten    copies, then flatten_strong() on the parent      - fewest batches, most memory
        hardware   ONE copy, NodePath.set_instance_count(COUNT) + a GLSL shader offsetting by gl_InstanceID
                   (unlit; shows the ceiling for far crowds / debris - simplepbr's shader has no instancing)
  lod:         python3 scene_bench.py lod L0.glb L1.glb L2.glb --switch 0,20,60,150 [--res 640x360]
      Builds an LODNode, renders the model at distances inside each band and identifies which level was
      drawn by comparing against renders with force_switch(i) - verifies switching in the real cull path.

Prints one JSON line; --json writes it.  Numbers are only meaningful relative to each other on the same
machine; always state the renderer string (recorded) when quoting them.
"""
import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path

VERT = """#version 330
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform vec4 offsets[512];
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
out float shade;
void main() {
    vec4 v = p3d_Vertex + vec4(offsets[gl_InstanceID].xyz, 0.0);
    gl_Position = p3d_ModelViewProjectionMatrix * v;
    shade = 0.35 + 0.65 * max(dot(normalize(p3d_Normal), normalize(vec3(0.4, -0.6, 0.7))), 0.0);
}
"""
FRAG = """#version 330
in float shade;
out vec4 col;
void main() { col = vec4(vec3(shade), 1.0); }
"""


def setup(res):
    from panda3d.core import load_prc_file_data
    w, h = res.split("x")
    load_prc_file_data("", f"win-size {w} {h}\naudio-library-name null\nmodel-cache-dir\nsync-video 0\n"
                           "notify-level fatal\nnotify-level-gltf error\ntexture-anisotropic-degree 1")
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase(windowType="offscreen")
    base.disable_mouse()
    return base


def time_frames(base, frames):
    for _ in range(5):
        base.graphics_engine.render_frame()
    ft = []
    for _ in range(frames):
        t0 = time.perf_counter()
        base.graphics_engine.render_frame()
        base.graphics_engine.sync_frame()
        ft.append((time.perf_counter() - t0) * 1000)
    ft.sort()
    return {"mean_ms": round(statistics.mean(ft), 2), "p95_ms": round(ft[int(0.95 * (len(ft) - 1))], 2)}


def count_geoms(np_):
    return sum(g.node().get_num_geoms() for g in np_.find_all_matches("**/+GeomNode"))


def instancing(model, count, frames, res):
    from panda3d.core import NodePath, PTA_LVecBase4f, Shader, OmniBoundingVolume
    base = setup(res)
    src = base.loader.load_model(str(Path(model).resolve()))
    src.clear_model_nodes()
    lo, hi = src.get_tight_bounds()
    step = max(hi.x - lo.x, hi.y - lo.y) * 1.4
    side = math.ceil(math.sqrt(count))
    pos = [((i % side - side / 2) * step, (i // side) * step, 0.0) for i in range(count)]
    base.cam.set_pos(0, -side * step * 0.35, side * step * 0.55)
    base.cam.look_at(0, side * step * 0.45, 0)
    base.camLens.set_far(side * step * 4)
    out = {"model": str(model), "count": count, "res": res, "src_geoms": count_geoms(src),
           "renderer": base.win.get_gsg().get_driver_renderer(), "modes": {}}
    for mode in ("copies", "instance", "flatten", "hardware"):
        root = base.render.attach_new_node(mode)
        if mode == "copies" or mode == "flatten":
            for p in pos:
                c = src.copy_to(root)
                c.set_pos(*p)
            if mode == "flatten":
                root.flatten_strong()
        elif mode == "instance":
            for p in pos:
                ph = root.attach_new_node("ph")
                ph.set_pos(*p)
                src.instance_to(ph)
        else:
            n = min(count, 512)
            one = src.copy_to(root)
            one.set_shader(Shader.make(Shader.SL_GLSL, VERT, FRAG))
            arr = PTA_LVecBase4f.empty_array(512)
            for i, p in enumerate(pos[:n]):
                arr[i] = (p[0], p[1], p[2], 0)
            one.set_shader_input("offsets", arr)
            one.set_instance_count(n)
            for g in one.find_all_matches("**/+GeomNode"):
                g.node().set_bounds(OmniBoundingVolume())
                g.node().set_final(True)
        r = time_frames(base, frames)
        r["scene_geoms"] = count_geoms(root)
        out["modes"][mode] = r
        root.remove_node()
    base.destroy()
    return out


TINTS = [(1, 1, 1, 1), (1, 0.55, 0.55, 1), (0.55, 0.55, 1, 1), (0.55, 1, 0.55, 1)]


def lod(levels, switch, res):
    from panda3d.core import LODNode, NodePath, PNMImage
    base = setup(res)
    node = LODNode("lod")
    lp = NodePath(node)
    for i, f in enumerate(levels):
        m = base.loader.load_model(str(Path(f).resolve()))
        m.reparent_to(lp)
        # Distinct tint per level: decimated levels can be pixel-identical at range (flat untextured materials),
        # which made the image match ambiguous.  The tint makes every level identifiable on screen.
        m.set_color_scale(*TINTS[i % len(TINTS)])
        node.add_switch(switch[i + 1], switch[i])
    lp.reparent_to(base.render)
    lo, hi = lp.get_tight_bounds()
    c = (lo + hi) / 2
    base.camLens.set_far(switch[-1] * 3)

    def shot():
        base.graphics_engine.render_frame()
        base.graphics_engine.render_frame()
        im = PNMImage()
        base.win.get_screenshot(im)
        return im

    def same(a, b):
        return sum(1 for x in range(0, a.get_x_size(), 3) for y in range(0, a.get_y_size(), 3)
                   if abs(a.get_gray(x, y) - b.get_gray(x, y)) > 0.004) == 0

    res_ = []
    for i in range(len(levels)):
        for frac in (0.25, 0.75):
            d = switch[i] + (switch[i + 1] - switch[i]) * frac
            base.cam.set_pos(c.x, c.y - d, c.z + 2.0)
            base.cam.look_at(c)
            node.clear_force_switch()
            auto = shot()
            hit = []
            for k in range(len(levels)):
                node.force_switch(k)
                if same(auto, shot()):
                    hit.append(k)
            node.clear_force_switch()
            res_.append({"distance": round(d, 1), "expected": i, "drawn": hit, "ok": hit == [i] or (i in hit and len(hit) == 1)})
    base.destroy()
    return {"levels": [str(x) for x in levels], "switch": switch, "samples": res_,
            "ok": all(s["ok"] for s in res_)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["instancing", "lod"])
    ap.add_argument("models", nargs="+")
    ap.add_argument("--count", type=int, default=400)
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--res", default="1280x720")
    ap.add_argument("--switch", default="0,20,60,150")
    ap.add_argument("--json")
    a = ap.parse_args()
    if a.cmd == "instancing":
        r = instancing(a.models[0], a.count, a.frames, a.res)
    else:
        r = lod(a.models, [float(v) for v in a.switch.split(",")], a.res)
    print(json.dumps(r))
    if a.json:
        Path(a.json).write_text(json.dumps(r, indent=1))
    sys.exit(0 if r.get("ok", True) else 1)       # a failed LOD sample must fail the step, not only the JSON
