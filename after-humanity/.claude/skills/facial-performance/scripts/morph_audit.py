#!/usr/bin/env python3
"""Facial rig audit for both face systems in AFTER HUMANITY, headless.

  A. Joint face units (the in-game system, game/characters/face.py):
       python3 morph_audit.py --face-json content/characters/daniel_kane/daniel_kane_face.json
     Checks every unit used by face.py EXPRESSIONS and VISEMES exists in the character's <name>_face.json
     (units baked from MakeHuman pose units), that every unit drives at least one joint, and reports units
     defined but never used.  A missing unit is silently ignored at runtime - this catches it.

  B. Morph targets (glTF shape keys -> Panda3D CharacterSliders, CPU-animated):
       python3 morph_audit.py --morph MODEL.glb [--expect report.json] [--frames 120]
     For every slider: drives it to 1.0 and diffs lit renders from three views against the rest pose
     (a slider that changes nothing = broken export, e.g. a renamed key); --expect checks every key written by
     morph_head.py arrived as a slider; then times --frames frames with all sliders
     animating to give the CPU cost per frame (this is why the game meshes ship without morphs).
     Needs a display (xvfb-run) for the offscreen cost frames.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def audit_face_json(path):
    sys.path.insert(0, str(ROOT))
    from game.characters import face as F                        # pure data tables; no window needed
    d = json.loads(Path(path).read_text())
    units = d.get("units", {})
    used = set()
    for table in (F.EXPRESSIONS, F.VISEMES):
        for w in table.values():
            used.update(w)
    missing = sorted(u for u in used if u not in units)
    empty = sorted(u for u, v in units.items() if not v)
    return {"file": str(path), "units_defined": len(units), "units_used_by_face_py": len(used),
            "missing": missing, "empty": empty, "unused": sorted(set(units) - used)[:30],
            "joints": len(d.get("joints", [])), "ok": not missing and not (set(empty) & used)}


def audit_morph(path, expect=None, frames=120, size=360):
    """Render-path morph audit (needs a display: run under xvfb-run).

    Each slider is driven to 1.0 through Actor.control_joint (X = slider value) and the lit frame is compared
    with the rest frame from three views (front, both three-quarters): changed pixels > 0 means the morph reaches the
    screen.  Offline Geom.animate_vertices() was tried first and is NOT reliable for this - slider values set
    outside a render traversal did not reach the CPU-animated vertices (documented in SKILL.md).  Then
    --frames frames are rendered with all sliders animating vs. static to give the CPU morph cost."""
    from panda3d.core import load_prc_file_data
    load_prc_file_data("", f"audio-library-name null\nmodel-cache-dir\nnotify-level fatal\nwin-size {size} {size}\n"
                           "hardware-animated-vertices false\nnotify-level-gltf error")
    from direct.actor.Actor import Actor
    from direct.showbase.ShowBase import ShowBase
    from panda3d.core import AmbientLight, CharacterSlider, DirectionalLight, PNMImage
    base = ShowBase(windowType="offscreen")
    a = Actor(str(Path(path).resolve()))
    a.reparent_to(base.render)
    sliders = []

    def walk(part):
        if isinstance(part, CharacterSlider):
            sliders.append(part.get_name())
        for k in range(part.get_num_children()):
            walk(part.get_child(k))
    walk(a.get_part_bundle("modelRoot"))
    lo, hi = a.get_tight_bounds()
    c, r = (lo + hi) / 2, (hi - lo).length() / 2
    base.camLens.set_near(r * 0.05)
    base.camLens.set_fov(40)
    base.set_background_color(0, 0, 0, 1)
    sun = base.cam.attach_new_node(DirectionalLight("headlight"))    # lit side always faces the camera
    sun.set_hpr(8, -12, 0)
    amb = base.render.attach_new_node(AmbientLight("fill"))
    amb.node().set_color((0.25, 0.25, 0.25, 1))
    base.render.set_light(sun)
    base.render.set_light(amb)
    views = [(0.0, -1.0, 0.1), (0.75, -0.75, 0.05), (-0.75, -0.75, 0.05)]
    ctl = {s: a.control_joint(None, "modelRoot", s) for s in sliders}

    def shot(view):
        d = r * 2.9
        base.cam.set_pos(c.x + view[0] * d, c.y + view[1] * d, c.z + view[2] * d)
        base.cam.look_at(c)
        for _ in range(2):
            base.graphics_engine.render_frame()
        im = PNMImage()
        base.win.get_screenshot(im)
        return im

    def diff(i0, i1):
        return sum(1 for x in range(0, size, 2) for y in range(0, size, 2)
                   if abs(i0.get_gray(x, y) - i1.get_gray(x, y)) > 0.01)
    rest = [shot(v) for v in views]
    res = {}
    for s, cj in ctl.items():
        cj.set_x(1.0)
        px = sum(diff(rest[k], shot(v)) for k, v in enumerate(views))
        cj.set_x(0.0)
        res[s] = {"changed_px": px, "moves": px > 0}
    exp = json.loads(Path(expect).read_text())["keys"] if expect else {}

    def run(animate):
        for _ in range(5):
            base.graphics_engine.render_frame()
        t0 = time.perf_counter()
        for f in range(frames):
            if animate:
                for k, cj in enumerate(ctl.values()):
                    cj.set_x(0.5 + 0.5 * math.sin(f * 0.2 + k))
            base.graphics_engine.render_frame()
        return (time.perf_counter() - t0) * 1000 / max(1, frames)
    static_ms, anim_ms = run(False), run(True)
    nverts = sum(gn.node().get_geom(i).get_vertex_data().get_num_rows()
                 for gn in a.find_all_matches("**/+GeomNode") for i in range(gn.node().get_num_geoms()))
    base.destroy()
    return {"file": str(path), "sliders": len(sliders), "vertices": nverts, "per_slider": res,
            "dead_sliders": [s for s, v in res.items() if not v["moves"]],
            "missing_expected": sorted(set(exp) - set(sliders)),
            "frame_ms_static": round(static_ms, 3), "frame_ms_morphing": round(anim_ms, 3),
            "cpu_morph_ms_per_frame": round(anim_ms - static_ms, 3),
            "ok": bool(sliders) and all(v["moves"] for v in res.values()) and not (set(exp) - set(sliders))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--face-json")
    ap.add_argument("--morph")
    ap.add_argument("--expect")
    ap.add_argument("--frames", type=int, default=120)
    x = ap.parse_args()
    ok = True
    if x.face_json:
        r = audit_face_json(x.face_json)
        print(json.dumps(r))
        ok &= r["ok"]
    if x.morph:
        r = audit_morph(x.morph, x.expect, x.frames)
        print(json.dumps(r))
        ok &= r["ok"]
    sys.exit(0 if ok else 1)
