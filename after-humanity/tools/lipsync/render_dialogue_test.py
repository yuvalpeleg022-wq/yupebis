"""Facial animation / lip-sync test render (Blender 5.x, headless).

    python3 -I tools/lipsync/render_dialogue_test.py RIG.blend LINE_ID OUT.mp4 [--emotion distress] [--res 640]

Drives a rigged character's face from content/dialogue/visemes/<LINE_ID>.json:
  jaw bone rotation + mouth shape keys (visemes), blinks (shape keys, random
  2.5-5 s intervals + one emphasis blink), inner-brow raise for distress,
  breathing (spine), head/neck micro-motion and a slow look toward camera.
Renders a close-up with EEVEE and muxes the voice line with ffmpeg.
"""
import json
import math
import random
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[2]


def main():
    argv = sys.argv[1:]
    blend, line, out = argv[0], argv[1], Path(argv[2])
    emotion = argv[argv.index("--emotion") + 1] if "--emotion" in argv else "neutral"
    res = int(argv[argv.index("--res") + 1]) if "--res" in argv else 640
    track = json.loads((ROOT / "content" / "dialogue" / "visemes" / f"{line}.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str(Path(blend).resolve()))
    sc = bpy.context.scene
    rig = bpy.data.objects["rig"]
    body = bpy.data.objects["body"]
    for o in list(sc.objects):
        if o.name == "fp_arms":
            o.hide_render = True
    # stop the NLA clips from driving the rig
    if rig.animation_data:
        for t in rig.animation_data.nla_tracks:
            t.mute = True
        rig.animation_data.action = None
    fps = track["fps"]
    sc.render.fps = fps
    n = len(track["frames"])
    lead, tail = 12, 18
    sc.frame_start, sc.frame_end = 0, n + lead + tail
    pb = rig.pose.bones
    for p in pb:
        p.rotation_mode = "XYZ"
    keys = body.data.shape_keys.key_blocks
    rnd = random.Random(3)
    blink_frames = set()
    f = lead + 20
    while f < n + lead + tail:
        blink_frames.add(f)
        f += int(fps * rnd.uniform(2.4, 4.8))
    sad = 1.0 if emotion == "distress" else 0.35
    for fr in range(sc.frame_start, sc.frame_end + 1):
        t = fr / fps
        i = fr - lead
        v = track["frames"][i] if 0 <= i < n else {c: 0.0 for c in track["frames"][0]}
        # jaw: negative X rotation opens (bone roll convention in rig_character.py)
        pb["jaw"].rotation_euler = Euler((-math.radians(20.0) * v["jaw"], 0, 0))
        pb["jaw"].keyframe_insert("rotation_euler", frame=fr)
        for k in ("mouth_open", "mouth_wide", "mouth_round", "lips_press", "lip_lower_tuck"):
            if k in keys:
                keys[k].value = min(1.0, v.get(k, 0.0))
                keys[k].keyframe_insert("value", frame=fr)
        # blinks (closing 3 frames, opening 4 frames)
        b = 0.0
        for bf in blink_frames:
            d = fr - bf
            if 0 <= d < 3:
                b = max(b, (d + 1) / 3)
            elif 3 <= d < 7:
                b = max(b, 1 - (d - 2) / 5)
        for side in ("l", "r"):
            keys[f"blink_{side}"].value = b
            keys[f"blink_{side}"].keyframe_insert("value", frame=fr)
            keys[f"brow_inner_up_{side}"].value = sad * (0.55 + 0.25 * math.sin(t * 0.9)) + 0.3 * v["mouth_open"] * sad
            keys[f"brow_inner_up_{side}"].keyframe_insert("value", frame=fr)
        if "mouth_frown" in keys:
            keys["mouth_frown"].value = 0.35 * sad
            keys["mouth_frown"].keyframe_insert("value", frame=fr)
        # breathing + head micro-motion; the head drifts toward camera then away
        br = math.sin(t * 2 * math.pi / 4.2)
        pb["spine_02"].rotation_euler = Euler((math.radians(1.2 * br), 0, 0))
        pb["spine_03"].rotation_euler = Euler((math.radians(1.4 * br), 0, 0))
        look = math.sin(t * 0.55) * 4.0
        nod = 2.0 * v["jaw"] + math.sin(t * 1.7) * 0.8
        pb["neck_01"].rotation_euler = Euler((math.radians(-2 + nod * 0.4), math.radians(look * 0.5), 0))
        pb["head"].rotation_euler = Euler((math.radians(-3 + nod), math.radians(look), math.radians(math.sin(t * 0.8) * 1.5)))
        for bn in ("spine_02", "spine_03", "neck_01", "head"):
            pb[bn].keyframe_insert("rotation_euler", frame=fr)
    # camera: close-up, 85 mm, slightly below eye line
    sc.frame_set(lead)
    bpy.context.view_layer.update()
    head_w = rig.matrix_world @ pb["head"].head
    nose = Vector(json.loads((ROOT / "content" / "characters" / ("daniel_kane" if "daniel" in blend else "infected_nurse") / "rig_report.json").read_text())["landmarks"]["nose_tip"])
    target = Vector((0.0, nose.y - 0.04, nose.z - 0.02))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    cam.data.lens = 85
    cam.location = target + Vector((0.22, 0.95, -0.05))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = (target - cam.location).length
    cam.data.dof.aperture_fstop = 2.8

    def light(name, kind, energy, loc, color, size=0.5):
        L = bpy.data.lights.new(name, kind)
        L.energy = energy
        L.color = color
        if kind == "AREA":
            L.size = size
        o = bpy.data.objects.new(name, L)
        sc.collection.objects.link(o)
        o.location = target + Vector(loc)
        o.rotation_euler = (target - o.location).to_track_quat("-Z", "Y").to_euler()
    light("key", "AREA", 55, (0.9, 0.7, 0.45), (1.0, 0.86, 0.72), 0.6)
    light("fill", "AREA", 8, (-0.9, 0.8, -0.1), (0.6, 0.75, 1.0), 1.0)
    light("rim", "AREA", 40, (-0.4, -0.8, 0.4), (0.7, 0.85, 1.0), 0.4)
    sc.world = bpy.data.worlds.new("w")
    sc.world.color = (0.004, 0.005, 0.006)
    sc.render.engine = "BLENDER_EEVEE"
    sc.eevee.taa_render_samples = 12
    sc.render.resolution_x = sc.render.resolution_y = res
    frames_dir = out.parent / f"{out.stem}_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    sc.render.filepath = str(frames_dir / "f_")
    sc.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(animation=True)
    # mux with the clean voice take (undistorted source if available)
    raw = ROOT / "content" / "_cache" / "audio" / f"{line}.wav"
    audio = raw if raw.exists() else ROOT / "content" / "audio" / "voice" / f"{line}.ogg"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", str(frames_dir / "f_%04d.png"),
                    "-itsoffset", f"{lead / fps:.3f}", "-i", str(audio), "-map", "0:v", "-map", "1:a",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", str(out)], check=True)
    print("[facial] wrote", out, flush=True)


if __name__ == "__main__":
    main()
