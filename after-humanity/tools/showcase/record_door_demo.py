#!/usr/bin/env python3
"""D04 verification clip: the door collision fix, recorded in the game.

Short scenes rendered by the game at a fixed 30 fps (each video frame is one 1/30 s game step, whatever this
machine's render speed) and piped to ffmpeg:
  close_fp     first person: a closing door meets the player, holds short of them, and finishes closing once
               the player steps out of its swing (D3, exam room -> reception)
  close_obs    observer view of the same door (debug camera; the player's collision capsule drawn in cyan)
  slam_obs     observer view: the scripted slam of the quarantine exit (D8) with the player in its swing
  push_obs     observer view: a door pushed open fast from the far side (the way Okafor opens doors, D6)
  locked_obs   observer view: a locked door (D7) does not open, and walking into it does not get the player
               through (locked_fp: the same in first person)
The overlay shows the door angle, whether the door is holding for the player, and the panel / capsule overlap
measured from the hinge position and door angle (independently of the collision code).

usage:
  xvfb-run -a -s "-screen 0 1280x720x24" python3 tools/showcase/record_door_demo.py OUT.mp4 \
      [--scenes close_fp,close_obs,slam_obs,push_obs,locked_obs] [--tag TEXT] [--stills DIR]
"""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--scenes", default="close_fp,close_obs,slam_obs,push_obs,locked_obs")
ap.add_argument("--size", default="960x540")
ap.add_argument("--tag", default="", help="text shown in the top-right corner (e.g. BEFORE FIX)")
ap.add_argument("--stills", default="", help="also write a PNG of the last frame of each scene here")
args = ap.parse_args()
W, H = (int(v) for v in args.size.split("x"))

from panda3d.core import load_prc_file_data  # noqa: E402

load_prc_file_data("", f"win-size {W} {H}\naudio-library-name null\nnotify-level-device fatal\nsync-video 0")
from direct.showbase.ShowBase import ShowBase  # noqa: E402

base = ShowBase()
base.disable_mouse()
from direct.gui.OnscreenText import OnscreenText  # noqa: E402
from panda3d.core import (AmbientLight, ClockObject, Filename, Geom, GeomLines, GeomNode, GeomVertexData,  # noqa: E402
                          GeomVertexFormat, GeomVertexWriter, Material, Point3, TextNode)

from game.core.app import Game  # noqa: E402
from game.core.input import VirtualInput  # noqa: E402
from game.main import parse_args  # noqa: E402
from game.settings import Settings  # noqa: E402

g = Game(base, Settings(), parse_args(["--skip-menu", "--skip-intro", "--no-audio", "--bot"]))
g.v = VirtualInput()
g.input.virtual = g.v
ctl = g.player.controller
cam = g.player.camera
for e in g.enemies:                       # Okafor stays out of these shots: they are about doors
    e.root.set_pos(40.0, 40.0, -20.0)
    e.update = lambda dt: None
fl = g.player.flashlight
fl.owned = True
fl.battery = 100.0
if not fl.on:
    fl.toggle()
fl.camera_np = cam.head                    # the beam stays with the player when the debug camera is used
g.clock.set_mode(ClockObject.M_non_real_time)
g.clock.set_frame_rate(30)

PANEL_HALF_T, PANEL_HEIGHT = 0.04, 2.1


# ---------------------------------------------------------------- measurement (same as tests/door_scenarios.py)
def panel_rect(d, angle=None):
    h = math.radians(d.base_h + (d.angle if angle is None else angle))
    ux, uy = math.cos(h), math.sin(h)
    hx, hy = d.root.get_x(), d.root.get_y()
    return hx + ux * d.width / 2, hy + uy * d.width / 2, ux, uy, d.width / 2, PANEL_HALF_T


def overlap(d, p, radius, height):
    if p.z >= d.base_z + PANEL_HEIGHT or p.z + height <= d.base_z:
        return 0.0
    cx, cy, ux, uy, hx, hy = panel_rect(d)
    dx, dy = p.x - cx, p.y - cy
    a, b = dx * ux + dy * uy, -dx * uy + dy * ux
    la, lb = a - max(-hx, min(hx, a)), b - max(-hy, min(hy, b))
    return max(0.0, radius - math.hypot(la, lb))


def arc_point(d, angle, r):
    h = math.radians(d.base_h + angle)
    return Point3(d.root.get_x() + math.cos(h) * r, d.root.get_y() + math.sin(h) * r, d.base_z)


def settle(d, angle):
    d.angle = d.target = angle
    d._apply()


def face(x, y, z=None):
    p, e = ctl.pos, cam.eye_pos()
    yaw = math.degrees(math.atan2(-(x - p.x), y - p.y))
    pitch = math.degrees(math.atan2(z - e.z, math.hypot(x - e.x, y - e.y))) if z is not None else 0.0
    cam.set_view(yaw, pitch)


def walk_toward(x, y, speed=1.0):
    """Virtual stick input that walks the player toward (x, y) while keeping the current view."""
    p = ctl.pos
    wx, wy = x - p.x, y - p.y
    n = math.hypot(wx, wy)
    if n < 0.05:
        g.v.move = (0.0, 0.0)
        return
    wx, wy = wx / n, wy / n
    yaw = math.radians(cam.yaw)
    fx, fy = -math.sin(yaw), math.cos(yaw)
    rx, ry = math.cos(yaw), math.sin(yaw)
    g.v.move = ((wx * rx + wy * ry) * speed, (wx * fx + wy * fy) * speed)


# ---------------------------------------------------------------- overlay, capsule marker, debug camera
def _text(pos, scale, align, parent, fg=(1, 1, 1, 1)):
    return OnscreenText(text="", pos=pos, scale=scale, align=align, parent=parent, fg=fg,
                        shadow=(0, 0, 0, 0.9), mayChange=True)


title = _text((0.05, -0.25), 0.058, TextNode.A_left, base.a2dTopLeft)          # below the game's objective line
sub = _text((0.05, -0.32), 0.042, TextNode.A_left, base.a2dTopLeft, fg=(0.85, 0.85, 0.85, 1))
info = _text((0.05, 0.07), 0.05, TextNode.A_left, base.a2dBottomLeft, fg=(0.65, 1.0, 1.0, 1))
tag = _text((-0.05, -0.09), 0.062, TextNode.A_right, base.a2dTopRight, fg=(1.0, 0.75, 0.3, 1))
tag.setText(args.tag)


def capsule_marker(radius, height, n=28):
    vd = GeomVertexData("capsule", GeomVertexFormat.get_v3c4(), Geom.UH_static)
    vw, cw = GeomVertexWriter(vd, "vertex"), GeomVertexWriter(vd, "color")
    prim = GeomLines(Geom.UH_static)
    zs = [0.03, height * 0.35, height * 0.7, height - 0.03]
    for ri, z in enumerate(zs):
        for k in range(n):
            a = 2 * math.pi * k / n
            vw.add_data3(radius * math.cos(a), radius * math.sin(a), z)
            cw.add_data4(0.2, 0.95, 1.0, 1.0)
        for k in range(n):
            prim.add_vertices(ri * n + k, ri * n + (k + 1) % n)
    for k in range(0, n, 4):
        prim.add_vertices(k, (len(zs) - 1) * n + k)
    geom = Geom(vd)
    geom.add_primitive(prim)
    node = GeomNode("capsule_marker")
    node.add_geom(geom)
    np_ = base.render.attach_new_node(node)
    np_.set_render_mode_thickness(2.0)
    m = Material()
    m.set_base_color((0.2, 0.95, 1.0, 1.0))
    m.set_emission((0.2, 0.95, 1.0, 1.0))
    np_.set_material(m, 1)
    np_.hide()
    return np_


marker = capsule_marker(ctl.radius, ctl.height)
state = {"door": None, "obs": None, "locked": False}


def overlay_task(task):
    d = state["door"]
    if state["obs"] is not None:
        marker.show()
        marker.set_pos(ctl.pos)
        pos, look = state["obs"]
        base.camera.set_pos(pos)
        base.camera.look_at(look)
    else:
        marker.hide()
    if d is not None:
        held = getattr(d, "blocked", False)
        ov = overlap(d, ctl.pos, ctl.radius, ctl.height)
        line2 = f"panel / player-capsule overlap {ov * 100:4.1f} cm"
        if state["locked"]:
            gap = abs((ctl.pos.y - d.center.y) if d.wall == "x" else (ctl.pos.x - d.center.x)) - ctl.radius
            line2 += f"   capsule to door plane {gap * 100:5.1f} cm"
        info.setText(f"door angle {d.angle:6.1f} deg   target {d.target:6.1f}   "
                     f"{'HOLDING FOR PLAYER' if held else 'moving' if d.angle != d.target else 'at rest'}\n" + line2)
    return task.cont


base.taskMgr.add(overlay_task, "door_demo_overlay", sort=20)   # after the game loop (10), before rendering (50)


def first_person():
    state["obs"] = None
    base.camera.reparent_to(cam.head)
    base.camera.set_pos(0, 0, 0)
    base.camera.set_hpr(0, 0, 0)


def observer(pos, look):
    base.camera.reparent_to(base.render)
    state["obs"] = (pos, look)


# ---------------------------------------------------------------- capture
ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                       "-r", "30", "-i", "-", "-vf", "vflip", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                       "-pix_fmt", "yuv420p", args.out], stdin=subprocess.PIPE)
frames = [0]


def run(seconds, each=None):
    for _ in range(int(round(seconds * 30))):
        if each is not None:
            each()
        base.taskMgr.step()
        tex = base.win.get_screenshot()
        ff.stdin.write(bytes(tex.get_ram_image_as("RGB")))
        frames[0] += 1


def still(name):
    if args.stills:
        Path(args.stills).mkdir(parents=True, exist_ok=True)
        base.win.save_screenshot(Filename.from_os_specific(str(Path(args.stills) / f"{name}.png")))


def scene_text(t, s):
    title.setText(t)
    sub.setText(s)


def warm(seconds=0.4):
    """Settle the controller after a teleport without recording."""
    for _ in range(int(seconds * 30)):
        base.taskMgr.step()


# ---------------------------------------------------------------- scenes
def door_obs_view(d, start_angle):
    """A debug camera on the swing side of the door, high up near the wall beyond the door's free edge, looking
    across the swing: the player walks out of the swing across the view, not toward the camera."""
    eye = arc_point(d, start_angle * 0.12, 2.5)
    eye.z = d.base_z + 2.3
    look = arc_point(d, start_angle * 0.6, 1.05)
    look.z = d.base_z + 0.75
    return eye, look


def behind_view(d, start_angle):
    """A debug camera behind the player along the middle of the swing (for narrow rooms)."""
    eye = arc_point(d, start_angle / 2, 2.6)
    eye.z = d.base_z + 2.3
    look = arc_point(d, start_angle / 2, 0.45)
    look.z = d.base_z + 0.7
    return eye, look


def closing_scene(name, d, act, fp, label, sublabel, through=False):
    """through: after the door has stopped, the player leaves through the doorway (to the far side of the wall)
    instead of stepping back out of the swing, and the camera stays behind the player."""
    state["door"] = d
    settle(d, 100.0)
    p = arc_point(d, 50.0, 0.75)                       # in the swing, half way between closed and open
    ctl.teleport(p)
    out = arc_point(d, -45.0, 1.1) if through else arc_point(d, 50.0, 2.3)
    if fp:
        first_person()
        edge = arc_point(d, 72.0, 1.25)               # toward the panel's free edge, so it is seen arriving
        face(edge.x, edge.y, d.base_z + 0.9)
    else:
        observer(*(behind_view(d, 100.0) if through else door_obs_view(d, 100.0)))
    warm()
    scene_text(label, sublabel)
    run(0.8)
    act(d)
    run(2.6)
    still(f"{name}_held")
    run(0.1, lambda: walk_toward(out.x, out.y, 0.8))
    run(2.4, lambda: walk_toward(out.x, out.y, 0.8))
    g.v.move = (0.0, 0.0)
    run(1.0)
    still(f"{name}_closed")


def close_fp():
    closing_scene("close_fp", g.doors.get("D3_exam_reception"), lambda d: d.close(), True,
                  "Closing door meets the player  (first person)",
                  "D3 exam room / reception: the door is closed while the player stands in its swing, then the player steps out")


def close_obs():
    closing_scene("close_obs", g.doors.get("D3_exam_reception"), lambda d: d.close(), False,
                  "Closing door meets the player  (debug camera)",
                  "D3 again, seen from above; cyan: the player's collision capsule (debug drawing)")


def slam_obs():
    d = g.doors.get("D8_quarantine_exit")
    was = d.unlocked
    d.unlocked = True
    closing_scene("slam_obs", d, lambda d: d.close(slam=True), False,
                  "Scripted slam with the player in the swing  (debug camera)",
                  "D8 quarantine exit, slam speed 320 deg/s; then the player leaves through the doorway",
                  through=True)
    d.unlocked = was
    settle(d, 0.0)


def push_obs():
    d = g.doors.get("D6_maint_security")
    state["door"] = d
    settle(d, 0.0)
    p = arc_point(d, -50.0, 0.75)
    ctl.teleport(p)
    observer(*door_obs_view(d, -100.0))
    warm()
    scene_text("Door pushed open fast from the far side  (debug camera)",
               "D6 maintenance / security: opened at 260 deg/s from the corridor toward the player, the way Okafor opens doors")
    run(0.8)
    c = d.center
    d.open(fast=True, from_pos=Point3(c.x, c.y + 1.2, d.base_z) if d.wall == "x" else Point3(c.x + 1.2, c.y, d.base_z))
    run(2.4)
    still("push_obs_held")
    out = arc_point(d, -50.0, 2.3)
    run(2.4, lambda: walk_toward(out.x, out.y, 0.8))
    g.v.move = (0.0, 0.0)
    run(0.8)
    still("push_obs_open")
    settle(d, 0.0)


def locked_fp():
    d = g.doors.get("D7_maint_generator")
    state["door"] = d
    settle(d, 0.0)
    state["locked"] = True
    c = d.center
    p = Point3(c.x, c.y - 2.0, d.base_z) if d.wall == "x" else Point3(c.x - 2.0, c.y, d.base_z)
    ctl.teleport(p)
    first_person()
    face(c.x, c.y, c.z - 0.1)
    warm()
    scene_text("Locked door  (first person)",
               "D7 generator room (locked): the player presses interact, then walks into the door")
    run(0.8)
    g.v.press("interact")
    run(1.4)
    face(c.x, c.y, c.z - 0.1)
    run(2.6, lambda: walk_toward(c.x, c.y, 1.0))
    g.v.move = (0.0, 0.0)
    run(0.6)
    still("locked_fp")
    state["locked"] = False


def locked_obs():
    d = g.doors.get("D7_maint_generator")
    state["door"] = d
    state["locked"] = True
    settle(d, 0.0)
    c = d.center
    nx, ny = (0.0, -1.0) if d.wall == "x" else (-1.0, 0.0)         # the corridor side
    lx, ly = -ny, nx
    ctl.teleport(Point3(c.x + nx * 2.0, c.y + ny * 2.0, d.base_z))
    face(c.x, c.y, c.z - 0.1)
    observer(Point3(c.x + nx * 3.4 + lx * 1.1, c.y + ny * 3.4 + ly * 1.1, d.base_z + 2.2),
             Point3(c.x + nx * 0.4, c.y + ny * 0.4, d.base_z + 0.8))
    fill = base.render.attach_new_node(AmbientLight("debug_fill"))   # the dark door is unreadable otherwise
    fill.node().set_color((0.45, 0.45, 0.48, 1.0))
    base.render.set_light(fill)
    warm()
    scene_text("Locked door  (debug camera, debug fill light)",
               "D7 generator room (locked): the player presses interact, then walks into the door")
    run(0.8)
    g.v.press("interact")
    run(1.2)
    face(c.x, c.y, c.z - 0.1)
    run(2.8, lambda: walk_toward(c.x, c.y, 1.0))
    g.v.move = (0.0, 0.0)
    run(0.6)
    still("locked_obs")
    state["locked"] = False
    base.render.clear_light(fill)
    fill.remove_node()


SCENES = {"close_fp": close_fp, "close_obs": close_obs, "slam_obs": slam_obs, "push_obs": push_obs,
          "locked_fp": locked_fp, "locked_obs": locked_obs}
marks = {}
for name in args.scenes.split(","):
    t0 = frames[0] / 30
    SCENES[name]()
    marks[name] = [round(t0, 3), round(frames[0] / 30, 3)]
ff.stdin.close()
ff.wait()
Path(args.out).with_suffix(".json").write_text(json.dumps(marks, indent=1))    # scene -> [start, end] s
print(f"door demo: {args.out} ({frames[0]} frames, {frames[0] / 30:.1f} s)", flush=True)
