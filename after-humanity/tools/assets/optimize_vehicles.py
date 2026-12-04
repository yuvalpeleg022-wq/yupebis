"""Turn the 3D AI Studio vehicle generations into game-ready props (Blender 5.x, headless).

    xvfb-run -a python3 -I tools/assets/optimize_vehicles.py [--preview] [--only sedan,van]

Source: content/_cache/3dai/vehicles/<name>.glb (Prism 3.1 text-to-3D, generated for this project;
3D AI Studio outputs are cleared for commercial use, see docs/tech/ASSET_LICENSES.md).
For every vehicle:
  - import, join, apply transforms
  - rotate so the vehicle's length runs along +Y with the front at +Y (FRONT_FLIP table, checked on
    the side-view previews), wheels on z = 0, centred on x / y
  - scale to a real-world length (LENGTH table)
  - decimate to a triangle budget, downscale textures to 1024 px
  - export content/props/veh_<name>.glb (JPEG textures)
--preview renders a side view of each result to content/_cache/3dai/vehicles/preview_<name>.png.
Writes content/props/vehicles_report.json.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import mathutils

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "content" / "_cache" / "3dai" / "vehicles"
OUT = ROOT / "content" / "props"

LENGTH = {"sedan": 4.75, "hatchback": 4.05, "van": 5.4, "police_car": 4.9, "ambulance": 6.6,
          "military_truck": 8.2, "bus": 10.0}
# real-world width (incl. mirrors) and height.  The generations come out too wide / tall for their length,
# so width and height are scaled separately; the vertical factor is clamped to >= 0.8 so wheels stay round.
SIZE = {"sedan": (1.95, 1.45), "hatchback": (1.9, 1.5), "van": (2.2, 2.5), "police_car": (2.05, 1.75),
        "ambulance": (2.5, 2.9), "military_truck": (2.6, 3.4), "bus": (2.85, 3.4)}
BUDGET = {"sedan": 9000, "hatchback": 9000, "van": 9000, "police_car": 10000, "ambulance": 10000,
          "military_truck": 12000, "bus": 14000}
# after aligning the long axis to Y: True when the generated front pointed to -Y (set from the previews)
FRONT_FLIP = {}
TEX = 1024


def tris(objs):
    return sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs if o.type == "MESH")


def process(name, preview=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(SRC / f"{name}.glb"))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for o in bpy.context.scene.objects:
        o.select_set(o.type == "MESH")
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.parent = None
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    before = tris([ob])
    # long axis -> Y
    me = ob.data
    xs = [v.co.x for v in me.vertices]
    ys = [v.co.y for v in me.vertices]
    if max(xs) - min(xs) > max(ys) - min(ys):
        me.transform(mathutils.Matrix.Rotation(math.radians(90), 4, "Z"))
    if FRONT_FLIP.get(name):
        me.transform(mathutils.Matrix.Rotation(math.radians(180), 4, "Z"))
    co = [v.co for v in me.vertices]
    lo = mathutils.Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
    hi = mathutils.Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
    s = LENGTH[name] / (hi.y - lo.y)
    me.transform(mathutils.Matrix.Translation((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)))
    me.transform(mathutils.Matrix.Scale(s, 4))
    w_now, h_now = (hi.x - lo.x) * s, (hi.z - lo.z) * s
    tw, th = SIZE[name]
    fx = tw / w_now
    fz = max(0.8, min(1.0, th / h_now))
    me.transform(mathutils.Matrix.Diagonal((fx, 1.0, fz, 1.0)))
    me.update()
    if before > BUDGET[name]:
        mod = ob.modifiers.new("dec", "DECIMATE")
        mod.ratio = BUDGET[name] / before
        mod.use_collapse_triangulate = True
        with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
            bpy.ops.object.modifier_apply(modifier=mod.name)
    for img in bpy.data.images:
        if img.size[0] > TEX:
            img.scale(TEX, max(1, int(TEX * img.size[1] / img.size[0])))
    ob.name = f"veh_{name}"
    after = tris([ob])
    dims = [round(d, 2) for d in ob.dimensions]
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / f"veh_{name}.glb"), export_format="GLB",
                              export_image_format="JPEG", export_jpeg_quality=85, export_yup=True)
    if preview:
        sc = bpy.context.scene
        cam_d = bpy.data.cameras.new("cam")
        cam_d.type = "ORTHO"
        cam_d.ortho_scale = LENGTH[name] * 1.15
        cam = bpy.data.objects.new("cam", cam_d)
        sc.collection.objects.link(cam)
        cam.location = (12, 0, dims[2] / 2)
        cam.rotation_euler = (math.radians(90), 0, math.radians(90))     # looks along -X: +Y is screen right
        sc.camera = cam
        sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
        sun.rotation_euler = (math.radians(50), 0, math.radians(60))
        sc.collection.objects.link(sun)
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.light = "STUDIO"
        sc.display.shading.color_type = "TEXTURE"
        sc.render.resolution_x, sc.render.resolution_y = 640, 300
        sc.render.filepath = str(SRC / f"preview_{name}.png")
        bpy.ops.render.render(write_still=True)
    return {"tris_before": before, "tris_after": after, "dims_m": dims, "texture_px": TEX,
            "front_flipped": bool(FRONT_FLIP.get(name))}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    preview = "--preview" in argv
    only = None
    if "--only" in argv:
        only = argv[argv.index("--only") + 1].split(",")
    rp = OUT / "vehicles_report.json"
    report = json.loads(rp.read_text()) if rp.exists() else {}
    for name in LENGTH:
        if only and name not in only:
            continue
        report[name] = process(name, preview)
        print("[vehicles]", name, report[name], flush=True)
    rp.write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
