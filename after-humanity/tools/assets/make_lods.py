"""Level-of-detail copies of props for the open city (Blender 5.x, headless).

    xvfb-run -a python3 -I tools/assets/make_lods.py [--only a,b]

The Chapter 1 props were budgeted for interiors (up to 7k triangles, seen at arm's length).  On an open
street dozens are visible at once, so the city uses decimated copies; the source props are not changed.
For each model in LODS: content/props/lod/<model>_l1.glb and _l2.glb (triangle targets below, textures
512 / 256 px).  Writes content/props/lod/lods_report.json.
"""
import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "content" / "props"
OUT = SRC / "lod"

VEH = (2600, 700)
SMALL = (900, 220)
LODS = {
    "veh_sedan": VEH, "veh_hatchback": VEH, "veh_van": VEH, "veh_police_car": VEH, "veh_ambulance": VEH,
    "veh_military_truck": (3200, 900), "veh_bus": (3600, 1000),
    "metal_trash_can": SMALL, "trashbag": (500, 140), "cardboard_box_01": (300, 60), "plastic_crate_01": SMALL,
    "fire_hydrant": SMALL, "korean_public_payphone_01": (1200, 300), "modular_street_seating": (1200, 300),
    "concrete_road_barrier": (600, 120), "flood_lights": (1200, 300), "barrel_stove": SMALL, "Barrel_01": SMALL,
    "old_tyre": (500, 150), "plastic_jerrycan": (500, 140), "old_military_crate": (700, 160),
    "Megaphone_01": (500, 120), "planter_box_01": (700, 160),
}
TEX = (512, 256)


def tris(objs):
    return sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs if o.type == "MESH")


def make(model, level):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(SRC / f"{model}.glb"))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    before = tris(meshes)
    target = LODS[model][level - 1]
    if before > target:
        ratio = max(0.01, target / before)
        for o in meshes:
            if tris([o]) < 24:
                continue
            if o.data.users > 1:
                o.data = o.data.copy()
            mod = o.modifiers.new("dec", "DECIMATE")
            mod.ratio = ratio
            mod.use_collapse_triangulate = True
            with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
                bpy.ops.object.modifier_apply(modifier=mod.name)
    px = TEX[level - 1]
    for img in bpy.data.images:
        if img.size[0] > px:
            img.scale(px, max(1, int(px * img.size[1] / img.size[0])))
    after = tris([o for o in bpy.context.scene.objects if o.type == "MESH"])
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / f"{model}_l{level}.glb"), export_format="GLB",
                              export_image_format="JPEG", export_jpeg_quality=80, export_yup=True)
    return before, after


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    only = argv[argv.index("--only") + 1].split(",") if "--only" in argv else None
    rp = OUT / "lods_report.json"
    report = json.loads(rp.read_text()) if rp.exists() else {}
    for m in LODS:
        if only and m not in only:
            continue
        if not (SRC / f"{m}.glb").exists():
            print("[lods] missing", m, flush=True)
            continue
        r = {}
        for lvl in (1, 2):
            b, a = make(m, lvl)
            r[f"l{lvl}"] = a
            r["l0"] = b
        report[m] = r
        print("[lods]", m, r, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
