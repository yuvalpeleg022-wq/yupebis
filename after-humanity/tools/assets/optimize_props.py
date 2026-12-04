"""Optimise downloaded Poly Haven models into compact game-ready GLBs (Blender 5.x).

    python3 -I tools/assets/optimize_props.py [--only model_a,model_b]

For every Poly Haven model referenced by content/levels/*/layout.json:
  - import the glTF, apply transforms, keep the original pivot (base centre)
  - decimate to a triangle budget (small hand props get less)
  - downscale textures (512 px small props, 1024 px furniture)
  - export content/props/<id>.glb with JPEG textures
--only processes just the named models (used for the Chapter 2 city props, so the Chapter 1 props are
not re-exported) and merges their entries into the existing report.
Writes content/props/props_report.json with before/after triangle counts.
"""
import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "content" / "_cache" / "polyhaven" / "models"
OUT = ROOT / "content" / "props"

SMALL = {"clipboard", "medical_box", "medical_tape", "office_notepads", "binder_notebook", "keycard",
         "portable_cassette_player", "vintage_flashlight", "rubber_duck_toy", "mousetrap", "wall_clock",
         "fire_alarm", "desk_lamp_arm_01", "classic_laptop", "industrial_microscope", "old_gas_mask",
         "standing_picture_frame_01", "metal_jerrycan", "security_camera_01", "korean_fire_extinguisher_01"}
# modular kits: several pieces laid out side by side (not authored at 10x scale); never rescaled
KITS = {"modular_chainlink_fence", "modular_electricity_poles", "modular_street_seating"}
# items the player examines up close keep more detail
HERO = {"portable_cassette_player", "vintage_flashlight", "clipboard"}


def tris(objs):
    n = 0
    for o in objs:
        if o.type == "MESH":
            n += sum(len(p.vertices) - 2 for p in o.data.polygons)
    return n


def process(model: str) -> dict:
    gl = next((SRC / model).glob("*.gltf"), None)
    if gl is None:
        return {"error": "missing"}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(gl))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    before = tris(meshes)
    budget = 5000 if model in HERO else (2500 if model in SMALL else 7000)
    if before > budget:
        for o in meshes:
            mt = tris([o])
            if mt < 60:
                continue
            ratio = max(0.05, budget / before)
            if o.data.users > 1:                       # instanced kit pieces share mesh data
                o.data = o.data.copy()
            mod = o.modifiers.new("dec", "DECIMATE")
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            bpy.context.view_layer.objects.active = o
            with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
                bpy.ops.object.modifier_apply(modifier=mod.name)
    # normalise broken source units / pivots: furniture authored at 10x scale, pivots far above the base
    import mathutils
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
    if pts:
        dims = [max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)]
        zmin = min(p[2] for p in pts)
        fix = mathutils.Matrix.Identity(4)
        if max(dims) > 6.0 and model not in KITS:
            fix = mathutils.Matrix.Scale(0.1, 4) @ fix
            zmin *= 0.1
        if zmin < -0.3:
            fix = mathutils.Matrix.Translation((0, 0, -zmin)) @ fix
        if fix != mathutils.Matrix.Identity(4):
            for o in objs:
                if o.parent is None:
                    o.matrix_world = fix @ o.matrix_world
            print("[props] normalised", model, dims, zmin, flush=True)
    # 1K only for hero items seen up close and large furniture the player brushes past
    LARGE = {"old_bed_frame", "wheelchair_01", "metal_office_desk", "drawer_cabinet", "steel_frame_shelves_02"}
    size = 1024 if (model in HERO or model in LARGE) else 512
    for img in bpy.data.images:
        if img.size[0] > size:
            img.scale(size, max(1, int(size * img.size[1] / img.size[0])))
    after = tris([o for o in bpy.context.scene.objects if o.type == "MESH"])
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / f"{model}.glb"), export_format="GLB",
                              export_image_format="JPEG", export_jpeg_quality=85, export_yup=True)
    return {"tris_before": before, "tris_after": after, "texture_px": size}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    rp = OUT / "props_report.json"
    if "--only" in argv:
        used = set(argv[argv.index("--only") + 1].split(","))
        report = json.loads(rp.read_text()) if rp.exists() else {}
    else:
        used = set()
        for lay in (ROOT / "content" / "levels").glob("*/layout.json"):
            for p in json.loads(lay.read_text())["props"]:
                if p["src"] == "polyhaven":
                    used.add(p["model"])
        report = {}
    for m in sorted(used):
        report[m] = process(m)
        print("[props]", m, report[m], flush=True)
    rp.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
