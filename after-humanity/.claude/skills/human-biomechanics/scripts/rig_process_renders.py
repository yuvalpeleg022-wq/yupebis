#!/usr/bin/env python3
"""Rigging-process stills (Blender bpy 5.1 Workbench, headless).  Never saves any .blend.

    python3 -I rig_process_renders.py rigify OUT_DIR             # Rigify: meta-rig -> control rig -> deform
                                                                  # skeleton -> skinning -> walk poses
    python3 -I rig_process_renders.py production RIG.blend OUT_DIR [--walk walk]
                                                                  # a shipped character rig, opened read-only:
                                                                  # skeleton over body, dominant-bone skin
                                                                  # weights, face joints, clip poses

Armatures do not render, so every bone is turned into an octahedron mesh at its posed head/tail and drawn in
a separate transparent pass that is composited over the (faded) body with Pillow.  Front orthographic camera
framed on the body.  Output PNGs are numbered in process order.
"""
import colorsys
import math
import sys
from pathlib import Path

import bpy  # noqa: I001
import bmesh
from mathutils import Matrix, Vector

RES = (900, 1200)


def prefix_color(name):
    n = name.upper()
    if n.startswith("DEF"):
        return (0.95, 0.35, 0.2)
    if n.startswith("MCH"):
        return (0.55, 0.55, 0.6)
    if n.startswith("ORG"):
        return (0.95, 0.8, 0.25)
    return (0.25, 0.65, 0.95)


def hue(i, n):
    return colorsys.hsv_to_rgb((i * 0.61803) % 1.0, 0.65, 0.95)


def bone_mesh(arm, names, color_of, posed=True, radius=0.07, name="bones"):
    bm = bmesh.new()
    col = bm.loops.layers.color.new("col")
    for b in names:
        if posed:
            pb = arm.pose.bones[b]
            h, t = arm.matrix_world @ pb.head, arm.matrix_world @ pb.tail
        else:
            db = arm.data.bones[b]
            h, t = arm.matrix_world @ db.head_local, arm.matrix_world @ db.tail_local
        L = (t - h).length
        if L < 1e-5:
            continue
        r = L * radius
        ax = (t - h).normalized()
        q = Vector((0, 0, 1)).rotation_difference(ax)
        mid = h + (t - h) * 0.2
        ring = [mid + q @ Vector((math.cos(a) * r, math.sin(a) * r, 0)) for a in (0, math.pi / 2, math.pi, 1.5 * math.pi)]
        vh, vt = bm.verts.new(h), bm.verts.new(t)
        vr = [bm.verts.new(p) for p in ring]
        c = (*color_of(b), 1.0)
        for k in range(4):
            for tri in ((vh, vr[k], vr[(k + 1) % 4]), (vt, vr[(k + 1) % 4], vr[k])):
                f = bm.faces.new(tri)
                for lp in f.loops:
                    lp[col] = c
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.color_attributes.active_color = me.color_attributes["col"]
    me.color_attributes.render_color_index = me.color_attributes.active_color_index
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def font(size=26):
    from PIL import ImageFont
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def caption(d, text, width):
    """Wrap a caption into the black title band (returns band height)."""
    f = font(24)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > width - 28:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    h = 16 + 30 * len(lines)
    d.rectangle((0, 0, width, h), fill=(0, 0, 0))
    for i, ln in enumerate(lines):
        d.text((14, 10 + 30 * i), ln, fill=(240, 240, 240), font=f)
    return h


def setup_render(scene):
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x, scene.render.resolution_y = RES
    scene.render.film_transparent = True
    sh = scene.display.shading
    sh.light = "STUDIO"
    sh.color_type = "VERTEX"
    sh.show_cavity = True
    sh.cavity_type = "WORLD"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"


def camera_for(scene, objs, margin=1.12, side=False, front=-1):
    """front=-1: camera on -Y (Rigify faces -Y); front=+1: camera on +Y (the MakeHuman game rigs face +Y)."""
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    c = (lo + hi) / 2
    cam = bpy.data.objects.get("procam")
    if cam is None:
        cam = bpy.data.objects.new("procam", bpy.data.cameras.new("procam"))
        scene.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    w, h = (hi.y - lo.y) if side else (hi.x - lo.x), hi.z - lo.z
    cam.data.ortho_scale = max(w * RES[1] / RES[0], h) * margin
    if side:
        cam.location = (c.x + 10, c.y, c.z)
        cam.rotation_euler = (math.radians(90), 0, math.radians(90))
    else:
        cam.location = (c.x, c.y + 10 * front, c.z)
        cam.rotation_euler = (math.radians(90), 0, 0 if front < 0 else math.radians(180))
    cam.data.clip_end = 100
    scene.camera = cam


def render_only(scene, show, path):
    for o in scene.objects:
        if o.type in ("MESH", "CURVE"):
            o.hide_render = o not in show
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def compose(body_png, bones_png, out_png, title, fade=0.45):
    from PIL import Image, ImageDraw
    bg = Image.new("RGBA", RES, (24, 26, 30, 255))
    if body_png:
        b = Image.open(body_png).convert("RGBA")
        a = b.split()[3].point(lambda v: int(v * fade))
        b.putalpha(a)
        bg.alpha_composite(b)
    if bones_png:
        bg.alpha_composite(Image.open(bones_png).convert("RGBA"))
    bg = bg.convert("RGB")
    caption(ImageDraw.Draw(bg), title, RES[0])
    bg.save(out_png)
    print("[still]", out_png, flush=True)


def vcol_from_groups(ob, arm, mode="dominant", bone=None):
    """Colour the body by skin weights: dominant deforming bone per vertex, or one bone's weight as heat."""
    me = ob.data
    attr = me.color_attributes.get("col") or me.color_attributes.new("col", "BYTE_COLOR", "POINT")
    gi = {g.index: g.name for g in ob.vertex_groups}
    deform = [b.name for b in arm.data.bones if b.use_deform]
    index = {n: i for i, n in enumerate(deform)}
    for v in me.vertices:
        if mode == "dominant":
            best = max(v.groups, key=lambda g: g.weight, default=None)
            n = gi.get(best.group) if best else None
            c = hue(index.get(n, 0), len(deform)) if n in index else (0.3, 0.3, 0.3)
        else:
            w = next((g.weight for g in v.groups if gi.get(g.group) == bone), 0.0)
            c = (w, 0.15 + 0.6 * w * (1 - w) * 4 * 0.25, 1 - w) if w > 0 else (0.08, 0.08, 0.35)
        attr.data[v.index].color = (*c, 1.0)
    me.color_attributes.active_color = attr


def flat_vcol(ob, rgb):
    me = ob.data
    attr = me.color_attributes.get("col") or me.color_attributes.new("col", "BYTE_COLOR", "POINT")
    for d in attr.data:
        d.color = (*rgb, 1.0)
    me.color_attributes.active_color = attr


def rigify(out):
    import addon_utils
    sys.path.insert(0, str(Path(__file__).parent))
    import rigify_game_rig as R
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "_tmp"
    tmp.mkdir(exist_ok=True)
    R.build(tmp)                                            # same build as the sandbox test
    scene = bpy.context.scene
    setup_render(scene)
    meta = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o.name.startswith("metarig"))
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not meta)
    body = bpy.data.objects["mannequin"]
    scene.frame_set(1)
    camera_for(scene, [body])
    steps = []
    m = bone_mesh(meta, [b.name for b in meta.data.bones], lambda n: (0.95, 0.75, 0.3), posed=False, name="m_bones")
    render_only(scene, [m], tmp / "a.png")
    compose(None, tmp / "a.png", out / "rig_01_rigify_metarig.png",
            f"1  Rigify meta-rig (Blender 5.1 bundled add-on): {len(meta.data.bones)} guide bones")
    c = bone_mesh(rig, [b.name for b in rig.data.bones if not b.name.startswith("ORG")], prefix_color, name="c_bones",
                  radius=0.05)
    render_only(scene, [c], tmp / "b.png")
    compose(None, tmp / "b.png", out / "rig_02_rigify_generated.png",
            f"2  Generated control rig: {len(rig.data.bones)} bones  (blue controls / grey MCH / orange DEF)")
    deform = [b.name for b in rig.data.bones if b.use_deform]
    d = bone_mesh(rig, deform, lambda n: hue(deform.index(n), len(deform)), name="d_bones")
    render_only(scene, [d], tmp / "c.png")
    compose(None, tmp / "c.png", out / "rig_03_deform_skeleton.png",
            f"3  Game skeleton = deform bones only: {len(deform)} joints (export_def_bones, budget 100)")
    vcol_from_groups(body, rig)
    render_only(scene, [body], tmp / "d.png")
    render_only(scene, [d], tmp / "d2.png")
    compose(tmp / "d.png", tmp / "d2.png", out / "rig_04_skinning.png",
            "4  Skinning: each segment weighted to its deform bone (colour = bone)", fade=1.0)
    for o in (m, c, d):
        bpy.data.objects.remove(o, do_unlink=True)
    from PIL import Image
    tiles = []
    camera_for(scene, [body], margin=1.5, side=True)
    for k, f in enumerate((1, 9, 17, 25)):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        bb = bone_mesh(rig, deform, lambda n: hue(deform.index(n), len(deform)), name=f"w{f}")
        render_only(scene, [body], tmp / f"w{f}.png")
        render_only(scene, [bb], tmp / f"wb{f}.png")
        compose(tmp / f"w{f}.png", tmp / f"wb{f}.png", tmp / f"wc{f}.png", f"frame {f}", fade=0.8)
        tiles.append(Image.open(tmp / f"wc{f}.png"))
        bpy.data.objects.remove(bb, do_unlink=True)
    strip = Image.new("RGB", (RES[0] * 2, RES[1] * 2))
    for k, t in enumerate(tiles):
        strip.paste(t, ((k % 2) * RES[0], (k // 2) * RES[1]))
    strip = strip.resize((RES[0], RES[1]))
    from PIL import ImageDraw
    caption(ImageDraw.Draw(strip), "5  Walk cycle keyed on IK controls (foot_ik, torso); deform bones follow (side view)", RES[0])
    strip.save(out / "rig_05_walk_cycle.png")
    print("[still]", out / "rig_05_walk_cycle.png")


def production(blend, out, walk="walk"):
    bpy.ops.wm.open_mainfile(filepath=str(Path(blend).resolve()), load_ui=False)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "_tmp"
    tmp.mkdir(exist_ok=True)
    scene = bpy.context.scene
    setup_render(scene)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = bpy.data.objects["body"]
    for o in bpy.data.objects:
        if o.type == "MESH" and o is not body:
            o.hide_render = True
    if rig.animation_data:
        rig.animation_data.action = None
        for tr in rig.animation_data.nla_tracks:
            tr.mute = True
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix()
    scene.frame_set(scene.frame_start)
    bpy.context.view_layer.update()
    deform = [b.name for b in rig.data.bones if b.use_deform]
    face = [n for n in deform if any(k in n for k in ("oris", "oculi", "levator", "risorius", "orbicularis",
                                                       "special", "jaw", "eye", "tongue", "temporalis", "mandible"))]
    body_bones = [n for n in deform if n not in face]
    camera_for(scene, [body], front=1)
    name = Path(blend).stem.replace("_rig", "")
    flat_vcol(body, (0.78, 0.72, 0.68))
    sk = bone_mesh(rig, body_bones, lambda n: hue(body_bones.index(n), len(body_bones)), name="sk")
    render_only(scene, [body], tmp / "p1.png")
    render_only(scene, [sk], tmp / "p1b.png")
    compose(tmp / "p1.png", tmp / "p1b.png", out / f"{name}_rig_01_skeleton.png",
            f"{name}: game skeleton over the CC0 MakeHuman body - {len(deform)} deforming joints "
            f"({len(body_bones)} body + {len(face)} face)", fade=0.35)
    vcol_from_groups(body, rig)
    render_only(scene, [body], tmp / "p2.png")
    compose(tmp / "p2.png", None, out / f"{name}_rig_02_skin_weights.png",
            f"{name}: skin weights - colour = dominant joint per vertex (CC0 weights, 4 influences)", fade=1.0)
    bpy.data.objects.remove(sk, do_unlink=True)
    head = rig.pose.bones.get("head") or rig.pose.bones[face[0]]
    hpos = rig.matrix_world @ head.head
    hb = bone_mesh(rig, face, lambda n: hue(face.index(n), len(face)), radius=0.12, name="hb")
    flat_vcol(body, (0.8, 0.74, 0.7))
    cam = scene.camera
    cam.data.ortho_scale = 0.36
    cam.location = (hpos.x, hpos.y + 10, hpos.z + 0.08)
    render_only(scene, [body], tmp / "p3.png")
    render_only(scene, [hb], tmp / "p3b.png")
    compose(tmp / "p3.png", tmp / "p3b.png", out / f"{name}_rig_03_face_joints.png",
            f"{name}: {len(face)} face joints driven by MakeHuman pose units (face.py expressions + visemes)",
            fade=0.5)
    bpy.data.objects.remove(hb, do_unlink=True)
    act = bpy.data.actions.get(walk)
    from PIL import Image, ImageDraw
    if act:
        rig.animation_data_create()
        rig.animation_data.action = act
        f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
        camera_for(scene, [body], margin=1.35, side=True)
        tiles = []
        for k in range(4):
            f = f0 + (f1 - f0) * k // 4
            scene.frame_set(f)
            bpy.context.view_layer.update()
            bb = bone_mesh(rig, body_bones, lambda n: hue(body_bones.index(n), len(body_bones)), name=f"wb{k}")
            flat_vcol(body, (0.78, 0.72, 0.68))
            render_only(scene, [body], tmp / f"pw{k}.png")
            render_only(scene, [bb], tmp / f"pwb{k}.png")
            compose(tmp / f"pw{k}.png", tmp / f"pwb{k}.png", tmp / f"pwc{k}.png", f"frame {f}", fade=0.55)
            tiles.append(Image.open(tmp / f"pwc{k}.png"))
            bpy.data.objects.remove(bb, do_unlink=True)
        strip = Image.new("RGB", (RES[0] * 2, RES[1] * 2))
        for k, t in enumerate(tiles):
            strip.paste(t, ((k % 2) * RES[0], (k // 2) * RES[1]))
        strip = strip.resize(RES)
        caption(ImageDraw.Draw(strip), f"{name}: '{walk}' clip from the shared animation library ({f1 - f0} frames, side view)", RES[0])
        strip.save(out / f"{name}_rig_04_{walk}_cycle.png")
        print("[still]", out / f"{name}_rig_04_{walk}_cycle.png")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[0] == "rigify":
        rigify(args[1])
    else:
        w = args[args.index("--walk") + 1] if "--walk" in args else "walk"
        production(args[1], args[2], w)
