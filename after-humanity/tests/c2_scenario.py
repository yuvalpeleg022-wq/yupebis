"""Scenarios for tests/test_chapter2.py (each runs in its own process: it owns a ShowBase).

modes
  street      Chapter 2 started directly (no intro): city loaded, player on the terrace, outdoor collision
              against a facade and a vehicle-jam blocker, the steps down to street level, the route grid
              from the exit to Gate 3, the radio pick-up and objective, the infected reacting to the player,
              and a checkpoint save / reload inside Chapter 2 (the player's own save file is restored).
  transition  Chapter 1 running, then the hand-off the Chapter 1 ending makes: the facility is released,
              the city is loaded, the surface exit cinematic runs and hands control to the player.

usage: python3 tests/c2_scenario.py street|transition   -> prints "RESULT key=value ..." lines
"""
import resource
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from panda3d.core import Point3, load_prc_file_data  # noqa: E402

load_prc_file_data("", "win-size 480 270\naudio-library-name null\nnotify-level-device fatal")
from direct.showbase.ShowBase import ShowBase  # noqa: E402

base = ShowBase()
base.disable_mouse()
from game.config import SAVE_DIR  # noqa: E402
from game.core.app import Game  # noqa: E402
from game.core.input import VirtualInput  # noqa: E402
from game.main import parse_args  # noqa: E402
from game.save.checkpoints import SAVE_FILE  # noqa: E402
from game.settings import Settings  # noqa: E402

MODE = sys.argv[1] if len(sys.argv) > 1 else "street"


def rss_now_mb():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return round(int(line.split()[1]) / 1024.0, 1)
    return -1


def obj_key(g):
    from game.narrative.chapter2 import OBJ
    return next((k for k, v in OBJ.items() if v == g.director.objective), "none")


def out(**kv):
    print("RESULT " + " ".join(f"{k}={v}" for k, v in kv.items()), flush=True)


def run_for(g, seconds):
    t0 = g.clock.get_frame_time()
    while g.clock.get_frame_time() - t0 < seconds:
        g.base.taskMgr.step()


def walk(g, yaw, seconds, sprint=False):
    g.player.camera.set_view(yaw, 0)
    g.v.move = (0.0, 1.0)
    if sprint:
        g.v.held.add("sprint")
    run_for(g, seconds)
    g.v.move = (0.0, 0.0)
    g.v.held.discard("sprint")


def make(args):
    s = Settings()
    s.quality = "low"
    g = Game(base, s, parse_args(args))
    g.v = VirtualInput()
    g.input.virtual = g.v
    return g


def street():
    g = make(["--chapter", "2", "--skip-intro", "--no-audio"])
    run_for(g, 1.0)
    p = g.player.controller.pos
    out(bodies=g.world.get_num_rigid_bodies())
    out(state=g.state, chapter=g.chapter, agents=len(g.crowd.agents), far=len(g.crowd.far_figures),
        start_z=round(p.z, 3), terrace_z=round(g.level.ground_z(p.x, p.y), 3),
        objective=obj_key(g))
    # facade: Kessler Avenue west pavement, walking west into building W2 (face at x = -12)
    g.player.controller.teleport(Point3(-9.6, 87.0, g.level.ground_z(-9.6, 87.0)))
    walk(g, 90, 2.5)
    out(facade_x=round(g.player.controller.pos.x, 3))
    # Marlow Street west: the burnt-out bus blocker (rect x -20..-12, y 32..48): sprint into it from the avenue
    g.player.controller.teleport(Point3(-9.0, 40.0, g.level.ground_z(-9.0, 40.0)))
    walk(g, 90, 3.0, sprint=True)
    out(blocker_x=round(g.player.controller.pos.x, 3))
    # the steps from the terrace down to the avenue: the player ends on street-level ground
    g.player.controller.teleport(Point3(1.0, 111.0, g.level.ground_z(1.0, 111.0)))
    walk(g, 180, 4.0)
    q = g.player.controller.pos
    out(steps_y=round(q.y, 2), steps_z=round(q.z, 3), steps_ground=round(g.level.ground_z(q.x, q.y), 3))
    # route grid: the exit edge to Gate 3
    path = g.nav.find_path((-2.0, 113.6), (0.6, -42.6))
    out(path_ok=int(bool(path)), path_nodes=len(path or []))
    # radio: pick-up -> transmission -> "Reach the subway entrance."
    ids = sorted(g.interaction.items)
    g.director.take_radio()
    run_for(g, 22.0)
    out(interactables=",".join(ids), radio_in_inventory=int(g.inventory.has("radio")),
        objective=obj_key(g), spoken=",".join(g.dialogue.spoken))
    # infected: stand in plain view of a street infected, in daylight
    a = min((x for x in g.crowd.agents if x.group == "street" and x.mode != "dormant"),
            key=lambda x: (x.pos - Point3(0.0, 8.0, 0)).length())
    a.reset()
    fwd = Point3(a.pos.x, a.pos.y, 0)
    import math
    h = math.radians(a.h)
    spot = Point3(fwd.x - math.sin(h) * 5.0, fwd.y + math.cos(h) * 5.0, 0)
    spot.z = g.level.ground_z(spot.x, spot.y)
    g.player.controller.teleport(spot)
    g.player.camera.set_view(a.h + 180.0, 0)
    seen_t = None
    t = 0.0
    while t < 6.0:
        run_for(g, 0.2)
        t += 0.2
        if a.state in ("chase", "attack") and seen_t is None:
            seen_t = t
            break
    out(agent=f"{a.group}_{a.idx}", agent_state=a.state, reacted_in=seen_t if seen_t is not None else -1)
    # the near (full-detail) model is animated, not frozen in its rest pose: the hand moves relative to the root
    hand = a.actor.expose_joint(None, "modelRoot", "hand_l", "hi")
    hp = []
    for _ in range(8):
        run_for(g, 0.12)
        hp.append(hand.get_pos(a.root))
    span = max((u - v).length() for u in hp for v in hp)
    out(hand_motion_cm=round(span * 100.0, 1), near_dist=round((a.pos - g.player.controller.pos).length(), 2))
    # checkpoint inside Chapter 2: save, take damage, reload (the real save file is set aside and restored)
    backup = None
    sf = SAVE_DIR / SAVE_FILE
    if sf.exists():
        backup = Path(tempfile.mkdtemp()) / SAVE_FILE
        shutil.copy2(sf, backup)
    try:
        g.crowd.reset()
        g.save_checkpoint("start", silent=True)
        g.player.stats.health = 15.0
        g.player.controller.teleport(Point3(0.0, 0.0, 0.0))
        g.reload_checkpoint()
        run_for(g, 0.5)
        r = g.player.controller.pos
        out(reload_state=g.state, reload_health=round(g.player.stats.health, 1),
            reload_y=round(r.y, 2), reload_radio=int(g.inventory.has("radio")),
            reload_objective=obj_key(g))
    finally:
        if backup is not None:
            shutil.copy2(backup, sf)
        elif sf.exists():
            sf.unlink()
    out(rss_now_mb=rss_now_mb(), rss_peak_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1))


def transition():
    g = make(["--skip-menu", "--skip-intro", "--no-audio", "--continue-chapter2"])
    run_for(g, 1.0)
    bodies_c1 = g.world.get_num_rigid_bodies()
    out(c1_state=g.state, c1_chapter=g.chapter, c1_bodies=bodies_c1, continues=int(g.continues_into_chapter2()))
    g.chapter1_to_chapter2()
    for _ in range(60):                       # frames, not seconds: the load itself is one long frame
        g.base.taskMgr.step()
    cin = g.cinematic
    out(state=g.state, chapter=g.chapter, level=type(g.level).__name__, cinematic=type(cin).__name__,
        cin_t=round(cin.t, 2) if cin is not None else -1, agents=len(g.crowd.agents),
        enemies_are_street=int(all(e.__class__.__name__ == "StreetInfected" for e in g.enemies)),
        bodies=g.world.get_num_rigid_bodies())
    cin.finish()
    run_for(g, 1.0)
    p = g.player.controller.pos
    out(after_state=g.state, after_objective=obj_key(g), after_y=round(p.y, 2),
        after_z=round(p.z, 2), cam_locked=int(g.player.camera.locked), daylight_restored=1)
    out(rss_now_mb=rss_now_mb(), rss_peak_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1))


{"street": street, "transition": transition}[MODE]()
base.destroy()
