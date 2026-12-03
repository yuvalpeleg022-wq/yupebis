"""Door collision checks for tests/test_doors.py (run in its own process: it owns a ShowBase).

One game instance runs every check in turn and prints one line per check:
    CHECK <name> ok=<0|1> <details>

Checks
  normal_open_close   interaction opens a door away from the player and closes it again
  close_into_player   a door closing onto a player standing in its swing stops short of the capsule and finishes
                      closing once the player steps away
  slam_into_player    the same for the scripted slam of the quarantine exit (D8)
  ai_open_into_player a door pushed open fast from the other side (as Okafor does) stops short of the player
  embedded_pushout    a player inside an open panel (as after a bad restore) is moved out of it
  squeezed_not_through_wall
                      a player inside a panel in the narrow corner by the hinge is never pushed into or through
                      the wall
  locked_door         a locked door does not open on interaction and the player cannot walk through it
  checkpoint_restore  after a checkpoint restore with doors open, the player is inside no panel and no wall and
                      the doors keep their restored angles
usage: python3 tests/door_scenarios.py
"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from panda3d.core import Point3, load_prc_file_data  # noqa: E402

load_prc_file_data("", "win-size 480 270\naudio-library-name null\nnotify-level-device fatal")
from direct.showbase.ShowBase import ShowBase  # noqa: E402

base = ShowBase()
base.disable_mouse()
from game.core.app import Game  # noqa: E402
from game.core.input import VirtualInput  # noqa: E402
from game.main import parse_args  # noqa: E402
from game.settings import Settings  # noqa: E402

s = Settings()
s.quality = "low"
g = Game(base, s, parse_args(["--skip-menu", "--skip-intro", "--no-audio", "--bot"]))
g.v = VirtualInput()
g.input.virtual = g.v
ctl = g.player.controller
for e in g.enemies:                       # keep Okafor out of the way: these checks are about doors
    e.root.set_pos(40.0, 40.0, -20.0)
    e.update = lambda dt: None


PANEL_HALF_T, PANEL_HEIGHT = 0.04, 2.1                 # the door collision box (game/world/doors.py)


def _rect_offset(px, py, cx, cy, ux, uy, hx, hy):
    """Offset from the nearest point of a rectangle (centre, unit axis u, half extents) to a point."""
    dx, dy = px - cx, py - cy
    a, b = dx * ux + dy * uy, -dx * uy + dy * ux
    la, lb = a - max(-hx, min(hx, a)), b - max(-hy, min(hy, b))
    return la * ux - lb * uy, la * uy + lb * ux, a, b


def panel_rect(d, angle=None):
    """Measured independently of the code under test: from the door's hinge node and angle."""
    h = math.radians(d.base_h + (d.angle if angle is None else angle))
    ux, uy = math.cos(h), math.sin(h)
    hx, hy = d.root.get_x(), d.root.get_y()
    return hx + ux * d.width / 2, hy + uy * d.width / 2, ux, uy, d.width / 2, PANEL_HALF_T


def overlap(d, p, radius, height, angle=None) -> float:
    if p.z >= d.base_z + PANEL_HEIGHT or p.z + height <= d.base_z:
        return 0.0
    dx, dy, _, _ = _rect_offset(p.x, p.y, *panel_rect(d, angle))
    return max(0.0, radius - math.hypot(dx, dy))


def run_for(seconds, each=None):
    t0 = g.clock.get_frame_time()
    while g.clock.get_frame_time() - t0 < seconds:
        base.taskMgr.step()
        if each is not None:
            each()


def face(x, y, z=None):
    p = ctl.pos
    e = g.player.camera.eye_pos()
    yaw = math.degrees(math.atan2(-(x - p.x), y - p.y))
    pitch = math.degrees(math.atan2(z - e.z, math.hypot(x - e.x, y - e.y))) if z is not None else 0.0
    g.player.camera.set_view(yaw, pitch)


def wall_overlap(p) -> float:
    """Deepest overlap (m) of the capsule with any wall collider (0 = clear)."""
    worst = 0.0
    for c in g.level.data["colliders"]:
        if c.get("tag") != "wall" or "min" not in c or c["max"][2] < p.z + 0.1 or c["min"][2] > p.z + 1.6:
            continue
        (x0, y0, _), (x1, y1, _) = c["min"], c["max"]
        dx, dy, _, _ = _rect_offset(p.x, p.y, (x0 + x1) / 2, (y0 + y1) / 2, 1.0, 0.0, (x1 - x0) / 2, (y1 - y0) / 2)
        worst = max(worst, ctl.radius - math.hypot(dx, dy))
    return worst


def wall_side(door, p) -> float:
    """Signed distance of p from the door's wall line (the sign says which side of the wall it is on)."""
    return (p.y - door.center.y) if door.wall == "x" else (p.x - door.center.x)


def hinge(door):
    return door.root.get_x(), door.root.get_y()


def arc_point(door, angle, r=0.75):
    """A point at distance r from the hinge, in the direction the panel points at `angle`."""
    hx, hy = hinge(door)
    h = math.radians(door.base_h + angle)
    return Point3(hx + math.cos(h) * r, hy + math.sin(h) * r, door.base_z)


def opener_pos(door, side):
    """A standing point 1.2 m in front of the opening on `side` (+1 / -1 of the wall line)."""
    c = door.center
    return Point3(c.x, c.y + 1.2 * side, door.base_z) if door.wall == "x" else Point3(c.x + 1.2 * side, c.y, door.base_z)


def settle(door, angle):
    door.angle = door.target = angle
    door._apply()


def report(name, ok, **kw):
    detail = " ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in kw.items())
    print(f"CHECK {name} ok={int(bool(ok))} {detail}", flush=True)


def watch_overlap(door, box):
    def f():
        box[0] = max(box[0], overlap(door, ctl.pos, ctl.radius, ctl.height))
        box[1] = box[1] or getattr(door, "blocked", False)
    return f


# ---------------------------------------------------------------- checks
def normal_open_close():
    d = g.doors.get("D3_exam_reception")
    settle(d, 0.0)
    ctl.teleport(opener_pos(d, -1))                      # south of the door
    face(d.center.x, d.center.y, d.center.z)
    run_for(0.2)
    g.v.press("interact")
    run_for(1.5)
    opened = d.angle
    away = opened * wall_side(d, ctl.pos) < 0            # swung to the far side, away from the player
    face(d.center.x, d.center.y, d.center.z)
    run_for(0.2)
    g.v.press("interact")
    run_for(1.5)
    report("normal_open_close", abs(abs(opened) - 100.0) < 0.5 and away and d.angle == 0.0,
           opened=opened, closed=d.angle)


def door_into_player(name, d, start_angle, act):
    settle(d, start_angle)
    p = arc_point(d, start_angle / 2)                    # in the swing, halfway between closed and open
    ctl.teleport(p)
    run_for(0.2)
    side0, wall0 = wall_side(d, ctl.pos), wall_overlap(ctl.pos)
    box = [0.0, False]
    act(d)
    run_for(2.0, watch_overlap(d, box))
    stopped = d.angle
    moved = (ctl.pos - p).length()
    # step out of the swing: the door must carry on to its target
    hx, hy = hinge(d)
    h = math.radians(d.base_h + start_angle / 2)
    ctl.teleport(Point3(hx + math.cos(h) * 2.2, hy + math.sin(h) * 2.2, d.base_z))
    run_for(2.0)
    ok = (box[1] and box[0] < 0.002 and abs(stopped) > 5.0 and moved < 0.05 and wall0 <= 0.0
          and wall_side(d, p) * side0 > 0 and d.angle == d.target)
    report(name, ok, max_overlap=box[0], blocked=int(box[1]), stopped_at=stopped, player_moved=moved,
           final=d.angle, target=d.target)


def close_into_player():
    door_into_player("close_into_player", g.doors.get("D3_exam_reception"), 100.0, lambda d: d.close())


def slam_into_player():
    d = g.doors.get("D8_quarantine_exit")
    was = d.unlocked
    d.unlocked = True
    door_into_player("slam_into_player", d, 100.0, lambda d: d.close(slam=True))
    d.unlocked = was
    settle(d, 0.0)


def ai_open_into_player():
    d = g.doors.get("D6_maint_security")
    settle(d, 0.0)
    p = arc_point(d, -50.0)                              # in the swing on the office side (y < 5.3)
    ctl.teleport(p)
    run_for(0.2)
    box = [0.0, False]
    d.open(fast=True, from_pos=opener_pos(d, +1))        # pushed open from the corridor, toward the player
    run_for(1.5, watch_overlap(d, box))
    moved = (ctl.pos - p).length()
    report("ai_open_into_player", box[1] and box[0] < 0.002 and d.angle < -5.0 and moved < 0.05,
           max_overlap=box[0], blocked=int(box[1]), stopped_at=d.angle, player_moved=moved)
    settle(d, 0.0)


def embedded_pushout():
    d = g.doors.get("D3_exam_reception")
    settle(d, 100.0)
    cx, cy, ux, uy, hx, hy = panel_rect(d)
    hxg, hyg = hinge(d)
    # 0.6 m along the open panel, 0.12 m off its face on the side away from the wall: inside the panel only
    side = 1.0 if (math.cos(math.radians(d.base_h + 50.0)) * -uy + math.sin(math.radians(d.base_h + 50.0)) * ux) > 0 else -1.0
    p = Point3(hxg + ux * 0.6 - uy * 0.12 * side, hyg + uy * 0.6 + ux * 0.12 * side, d.base_z)
    ctl.teleport(p)
    start_overlap, start_wall = overlap(d, p, ctl.radius, ctl.height), wall_overlap(p)
    run_for(1.0)
    end_overlap, end_wall = overlap(d, ctl.pos, ctl.radius, ctl.height), wall_overlap(ctl.pos)
    report("embedded_pushout", start_overlap > 0.1 and start_wall <= 0.0 and end_overlap < 0.013 and end_wall < 0.002,
           start_overlap=start_overlap, end_overlap=end_overlap, end_wall_overlap=end_wall, angle=d.angle)
    settle(d, 0.0)


def squeezed_not_through_wall():
    d = g.doors.get("D3_exam_reception")
    settle(d, 100.0)
    _, _, ux, uy, _, _ = panel_rect(d)
    hxg, hyg = hinge(d)
    # 0.45 m along the open panel, pushed toward the corner between the panel and the wall
    toward_wall = arc_point(d, 50.0, 1.0)
    vx, vy = toward_wall.x - (hxg + ux * 0.45), toward_wall.y - (hyg + uy * 0.45)
    best = None
    for off in (0.05, 0.1, 0.15):
        # the side of the panel facing the corner (the half-angle direction)
        nx, ny = -uy, ux
        if nx * vx + ny * vy < 0:
            nx, ny = -nx, -ny
        p = Point3(hxg + ux * 0.45 + nx * off, hyg + uy * 0.45 + ny * off, d.base_z)
        if wall_overlap(p) <= 0.0 and overlap(d, p, ctl.radius, ctl.height) > 0.05:
            best = p
            break
    if best is None:
        report("squeezed_not_through_wall", False, note="no_start_found")
        return
    side0 = wall_side(d, best)
    ctl.teleport(best)
    worst = [0.0]
    run_for(1.5, lambda: worst.__setitem__(0, max(worst[0], wall_overlap(ctl.pos))))
    report("squeezed_not_through_wall", worst[0] < 0.002 and wall_side(d, ctl.pos) * side0 > 0,
           worst_wall_overlap=worst[0], start_side=side0, end_side=wall_side(d, ctl.pos))
    settle(d, 0.0)


def locked_door():
    d = g.doors.get("D7_maint_generator")
    settle(d, 0.0)
    locked = not d.unlocked
    ctl.teleport(opener_pos(d, -1))
    face(d.center.x, d.center.y, d.center.z)
    run_for(0.2)
    g.v.press("interact")
    run_for(1.0)
    angle_after_interact = d.angle
    face(d.center.x, d.center.y)
    side0 = wall_side(d, ctl.pos)
    g.v.move = (0.0, 1.0)
    run_for(2.0)
    g.v.move = (0.0, 0.0)
    report("locked_door", locked and angle_after_interact == 0.0 and d.angle == 0.0 and wall_side(d, ctl.pos) * side0 > 0
           and abs(wall_side(d, ctl.pos)) > ctl.radius,
           locked=int(locked), angle=d.angle, end_dist_from_wall=abs(wall_side(d, ctl.pos)))


def checkpoint_restore():
    st = g.director.get_state()
    for did in st["doors"]:                              # every unlocked door saved wide open
        if st["doors"][did]["unlocked"]:
            st["doors"][did]["angle"] = 100.0 * g.doors.get(did).swing
    results = []
    for cp in ("start", "power_restored"):
        data = dict(checkpoint=cp, inventory=g.inventory.to_dict(), player=g.player.stats.to_dict(),
                    battery=100.0, director=st)
        g.apply_checkpoint(data)
        for e in g.enemies:
            e.root.set_pos(40.0, 40.0, -20.0)
        run_for(0.5)
        inside = max(overlap(d, ctl.pos, ctl.radius, ctl.height) for d in g.doors.doors.values())
        angles_ok = all(abs(g.doors.get(did).angle - v["angle"]) < 0.01 for did, v in st["doors"].items())
        results.append((cp, inside, wall_overlap(ctl.pos), angles_ok))
    ok = all(i < 0.013 and w < 0.002 and a for _, i, w, a in results)
    report("checkpoint_restore", ok, **{f"{cp}_panel": i for cp, i, _, _ in results},
           **{f"{cp}_wall": w for cp, _, w, _ in results}, angles_kept=int(all(a for *_, a in results)))


for check in (normal_open_close, close_into_player, slam_into_player, ai_open_into_player, embedded_pushout,
              squeezed_not_through_wall, locked_door, checkpoint_restore):
    try:
        check()
    except Exception as exc:                             # a crash in one check must not hide the others
        report(check.__name__, False, error=type(exc).__name__ + ":" + str(exc).replace(" ", "_")[:120])
print("DONE", flush=True)
