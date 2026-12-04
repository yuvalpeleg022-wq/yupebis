#!/usr/bin/env python3
"""THE 3:00 RULE - street runtime.

    python3 -m game.app --mode shots --preset cinematic --tod night --rain --shots wide,fp_street,...
    python3 -m game.app --mode walk  --preset high --tod night --rain --seconds 95 --out build/walk
    python3 -m game.app --mode bench --preset medium --frames 300
    python3 -m game.app --mode play  --preset medium              (needs a display; xvfb-run works)

Screenshots and recordings are frames rendered by this engine from the assembled scene. 'walk' renders at a fixed
timestep (offline, 30 fps output) because this machine has no GPU; 'bench' measures what it achieves in real time.
"""
import argparse
import json
import math
import os
import resource
import sys
import time
from pathlib import Path

from panda3d import core as p3d

ROOT = Path(__file__).resolve().parents[1]


def configure(preset, offscreen):
    p3d.load_prc_file_data("", f"""
win-size {preset.width} {preset.height}
window-title THE 3:00 RULE
model-cache-dir
audio-library-name null
sync-video false
framebuffer-srgb false
textures-power-2 none
gl-coordinate-system default
{"window-type offscreen" if offscreen else ""}
""")


def build(args):
    from game.settings import PRESETS
    preset = PRESETS[args.preset]
    configure(preset, args.mode in ("shots", "walk") or args.offscreen)
    from direct.showbase.ShowBase import ShowBase
    import simplepbr
    from game import sky, street as street_mod, lighting

    base = ShowBase()
    base.disable_mouse()
    t0 = time.time()
    tod = args.tod
    bright = 0.19 if tod == "night" else 1.0 / 18.0 * 1.6   # day: clear-sky diffuse ~1/4-1/5 of the sun, not equal to it
    cube, info = sky.load(base, tod, bright, preset.env_size * 2)
    env = simplepbr.EnvMap(cube, prefiltered_size=preset.env_size, prefiltered_samples=16, blocking_prepare=True)
    pipe = simplepbr.init(msaa_samples=preset.msaa, max_lights=preset.max_lights, use_normal_maps=True,
                          use_occlusion_maps=True, use_emission_maps=True, enable_shadows=preset.shadows,
                          exposure=args.exposure if args.exposure is not None else (2.6 if tod == "night" else 0.9),
                          env_map=env, enable_fog=True, shadow_bias=0.004)
    from simplepbr.utils import make_skybox
    sb = make_skybox(cube)
    sb.reparent_to(base.render)
    st = street_mod.Street(base, preset, tod=tod, rain=args.rain).build()
    fog = p3d.Fog("haze")
    if tod == "night":
        fog.set_color(0.0045, 0.0042, 0.0040)
        fog.set_exp_density(0.009 if args.rain else 0.005)
    else:
        fog.set_color(0.42, 0.47, 0.55)
        fog.set_exp_density(0.0008)
    base.render.set_fog(fog)
    base.cam.node().get_lens().set_near_far(0.05, 900)
    rig = lighting.night(base, st, preset) if tod == "night" else lighting.day(base, preset, info["sun_dir"])
    fx = lighting.atmosphere(base, st, preset, rain=args.rain and tod == "night") if tod == "night" else None
    stats = {"build_s": round(time.time() - t0, 1), "lights": len(rig), **st.stats,
             "renderer": base.win.get_gsg().get_driver_renderer()}
    return base, preset, st, stats


def look(base, pos, at, fov):
    base.camera.set_pos(*pos)
    base.camera.look_at(p3d.LPoint3(*at))
    base.cam.node().get_lens().set_fov(fov)


def lot_by_number(st, n):
    return next(l for l in st.L["lots"] if l["number"] == n)


def shot_list(st):
    S = st.L["section"]
    me = lot_by_number(st, 1104)
    hx, hy, hz = me["house_pos"]
    fy = abs(me["front_y"])
    shots = {
        "wide": ((-14.0, -9.0, 7.5), (60.0, 2.0, 1.0), 58),
        "fp_street": ((40.0, -(S["strip"] + 0.7), 1.86), (90.0, -2.0, 1.4), 70),
        "fp_arrival": ((hx - 9.0, -(S["walk"] - 0.8), 1.86), (hx + 1.0, hy, 2.2), 66),
        "entrance": ((me["door_x"] + 1.6, -(fy - 4.5), 1.75), (me["door_x"], -(fy + 0.5), 1.3 + hz), 50),
        "north_row": ((70.0, -3.0, 1.8), (85.0, 25.0, 4.0), 66),
        "south_row": ((115.0, 3.0, 1.8), (100.0, -25.0, 4.0), 66),
        "aerial": ((91.0, -70.0, 55.0), (91.0, 0.0, 0.0), 55),
    }
    for lot in st.L["lots"]:                  # one close-up per house, from the opposite sidewalk
        hx, hy, hz = lot["house_pos"]
        sg = 1 if lot["side"] == "N" else -1
        at = (hx, hy, hz + lot["house_dims"][2] * 0.38)
        for off in (3.0, -3.0, 6.0, -6.0, 0.0, 9.0, -9.0):   # stand where no pole, tree or parked car blocks the view
            cam = (hx + off, -sg * (S["walk"] - 1.0), 1.7)
            w = lot["house_dims"][0] / 2               # the whole facade, not just its centre, must be unobstructed
            if all(clear(st, cam, (at[0] + dx, at[1], at[2] + dz)) for dx, dz in
                   ((0, 0), (-w, -1.2), (w, -1.2), (-w, 1.5), (w, 1.5), (0, 3.0))):
                break
        shots[f"house_{lot['number']}"] = (cam, at, 62)
    return shots


def clear(st, a, b):
    """True if the segment a->b (stopping 4 m short of b) hits none of the street props."""
    a, b = p3d.LPoint3(*a), p3d.LPoint3(*b)
    d = b - a
    b2 = a + d * max(0.0, 1.0 - 4.0 / d.length())
    seg = p3d.CollisionSegment(a, b2)
    cn = p3d.CollisionNode("los")
    cn.add_solid(seg)
    cn.set_from_collide_mask(p3d.GeomNode.get_default_collide_mask())
    cn.set_into_collide_mask(0)
    np_ = st.root.attach_new_node(cn)
    q = p3d.CollisionHandlerQueue()
    tr = p3d.CollisionTraverser()
    tr.add_collider(np_, q)
    tr.traverse(st.root.find("props"))
    np_.remove_node()
    return q.get_num_entries() == 0


def do_shots(base, st, args, stats):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    shots = shot_list(st)
    names = args.shots.split(",") if args.shots else list(shots)
    done = {}
    for n in names:
        pos, at, fov = shots[n]
        look(base, pos, at, fov)
        for _ in range(3):                    # shadows / env settle; fx task gets the camera
            base.task_mgr.step()
        t = time.time()
        base.graphicsEngine.render_frame()
        p = out / f"{args.tod}{'_rain' if args.rain else ''}_{args.preset}_{n}.png"
        base.win.save_screenshot(p3d.Filename.from_os_specific(str(p)))
        done[n] = {"file": str(p.relative_to(ROOT)), "render_s": round(time.time() - t, 2)}
        print(n, done[n], flush=True)
    stats["shots"] = done
    return stats


def path_points(st):
    """Arrival walk: from the west end along the south sidewalk to the protagonist's front door."""
    S = st.L["section"]
    me = lot_by_number(st, 1104)
    hx, hy, hz = me["house_pos"]
    fy = abs(me["front_y"])
    y = -(S["strip"] + S["walk"]) / 2
    dx = me["door_x"]
    return [(-12.0, y), (10.0, y), (30.0, y + 0.1), (52.0, y - 0.05), (dx - 6.0, y), (dx - 0.6, y - 0.6),
            (dx - 0.3, -(S["walk"] + 2.5)), (dx, -(fy - 1.5))]


def do_walk(base, st, args, stats):
    """Fixed-timestep first-person walkthrough at 1.25 m/s with head bob and glances; frames -> mp4."""
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pts = [p3d.LPoint3(x, y, 0) for x, y in path_points(st)]
    seg = [(pts[i + 1] - pts[i]).length() for i in range(len(pts) - 1)]
    total = sum(seg)
    fps = 30
    nframes = int(args.seconds * fps)
    speed = total / (args.seconds - 6.0)               # leaves ~6 s for a final pause at the door
    ray = p3d.CollisionRay(0, 0, 50, 0, 0, -1)
    cn = p3d.CollisionNode("feet")
    cn.add_solid(ray)
    cn.set_from_collide_mask(p3d.GeomNode.get_default_collide_mask())
    cn.set_into_collide_mask(0)
    rnp = base.render.attach_new_node(cn)
    q = p3d.CollisionHandlerQueue()
    trav = p3d.CollisionTraverser()
    trav.add_collider(rnp, q)
    st.ground.set_collide_mask(p3d.GeomNode.get_default_collide_mask())
    timings = []
    yaw_prev = None
    traj, steps, next_step = [], [], 0.35
    for f in range(nframes):
        t = f / fps
        s = min(total, speed * t)
        i, acc = 0, 0.0
        while i < len(seg) - 1 and acc + seg[i] < s:
            acc += seg[i]
            i += 1
        u = (s - acc) / seg[i]
        p = pts[i] + (pts[i + 1] - pts[i]) * u
        rnp.set_pos(p.x, p.y, 0)
        trav.traverse(st.ground)
        gz = 0.16
        if q.get_num_entries():
            q.sort_entries()
            gz = q.get_entry(0).get_surface_point(base.render).z
        moving = s < total
        phase = s / 0.7 * math.pi                       # one bob per step (0.7 m)
        bob = 0.022 * abs(math.sin(phase)) if moving else 0.0
        sway = 0.012 * math.sin(phase * 0.5) if moving else 0.0
        d = pts[min(i + 1, len(pts) - 1)] - pts[i]
        yaw = math.degrees(math.atan2(-d.x, d.y))
        yaw_prev = yaw if yaw_prev is None else yaw_prev + ((yaw - yaw_prev + 180) % 360 - 180) * 0.06
        glance = 0.0
        for (t0, t1, a) in ((14, 19, 32.0), (31, 35, -28.0), (47, 53, 38.0), (63, 66, -22.0), (78, 84, 40.0)):
            if t0 <= t <= t1:
                glance = a * math.sin(math.pi * (t - t0) / (t1 - t0))
        base.camera.set_pos(p.x + sway, p.y, gz + 1.68 + bob - 0.02)
        traj.append(((p.x, p.y, gz + 1.66), yaw_prev + glance))
        if moving and s >= next_step:          # heel strike every 0.7 m (matches the bob phase)
            steps.append(t)
            next_step += 0.7
        base.camera.set_hpr(yaw_prev + glance, -3.0 + (6.0 if not moving else 0.0) * min(1.0, (t - (args.seconds - 6)) / 2), 0)
        base.cam.node().get_lens().set_fov(68)
        base.task_mgr.step()
        t1_ = time.time()
        base.graphicsEngine.render_frame()
        base.win.save_screenshot(p3d.Filename.from_os_specific(str(out / f"f{f:05d}.png")))
        timings.append(time.time() - t1_)
        if f % 150 == 0:
            print(f"frame {f}/{nframes}  {timings[-1]:.2f}s", flush=True)
    stats["walk"] = {"frames": nframes, "fps_out": fps, "path_m": round(total, 1), "speed_mps": round(speed, 2),
                     "offline_render_s_per_frame": round(sum(timings) / len(timings), 3)}
    stats["walk"]["audio"] = walk_audio(base, st, traj, steps, args, out)
    return stats


def walk_audio(base, st, traj, steps, args, out):
    """Offline mix of the walk's soundtrack from the same trajectory (game/audio.py)."""
    from game import audio
    sc = audio.AudioScene.street_night(st, rain=args.rain) if args.tod == "night" else audio.AudioScene()
    if args.tod != "night":
        sc.beds.append(audio.Bed("amb/amb_town_distant_loop.wav", "amb", -4.0))
    clips = [f"foley/fs_wet_concrete_0{i}.wav" for i in range(4)]
    sc.shots = [audio.OneShot(t, clips, None, "foley", -6.0) for t in steps]
    seg = p3d.CollisionSegment()
    cn = p3d.CollisionNode("occ")
    cn.add_solid(seg)
    cn.set_from_collide_mask(p3d.GeomNode.get_default_collide_mask())
    cn.set_into_collide_mask(0)
    snp = base.render.attach_new_node(cn)
    q = p3d.CollisionHandlerQueue()
    tr = p3d.CollisionTraverser()
    tr.add_collider(snp, q)
    houses = st.root.find("houses")

    def occluded(a, b):
        seg.set_point_a(*a)
        seg.set_point_b(*b)
        q.clear_entries()
        tr.traverse(houses)
        return q.get_num_entries() > 0
    occ_cache = {}

    def occ_cached(a, b):                     # blocks are 23 ms; positions repeat to the decimetre
        k = (round(a[0], 1), round(a[1], 1), b)
        if k not in occ_cache:
            occ_cache[k] = occluded(a, b)
        return occ_cache[k]
    sc.occluders = occ_cached
    fronts = [(l["house_pos"][0], l["front_y"], l["house_dims"][0]) for l in st.L["lots"]]

    def reflect(p):
        ds = [abs(p[1] - fy) for hx, fy, w in fronts if abs(p[0] - hx) < w / 2 and (p[1] > 0) == (fy > 0)]
        return min(ds) if ds else None
    sc.reflectors = reflect

    def path(t):
        i = min(len(traj) - 1, int(t * 30))
        return traj[i]
    t0 = time.time()
    mix = audio.OfflineMix(sc, args.seconds, path).render()
    wav = out / "walk_audio.wav"
    audio.OfflineMix.write(wav, mix)
    pk = float(abs(mix).max())
    return {"file": str(wav), "seconds": round(len(mix) / audio.SR, 2), "footsteps": len(steps),
            "emitters": len(sc.emitters), "beds": len(sc.beds), "peak_dbfs": round(20 * math.log10(max(pk, 1e-9)), 1),
            "mix_s": round(time.time() - t0, 1)}


def do_bench(base, st, args, stats):
    """Real-time measurement: camera on the arrival path, N frames, wall clock + CPU + RSS."""
    look(base, (40.0, -6.6, 1.86), (90.0, -2.0, 1.4), 70)
    for _ in range(10):
        base.task_mgr.step()
    frame_t = []
    cpu0 = time.process_time()
    w0 = time.time()
    for i in range(args.frames):
        base.camera.set_h(-90 + 25 * math.sin(i * 0.02))
        t = time.time()
        base.task_mgr.step()
        frame_t.append(time.time() - t)
    wall = time.time() - w0
    cpu = time.process_time() - cpu0
    ft = sorted(frame_t)
    stats["bench"] = {"frames": args.frames, "avg_fps": round(args.frames / wall, 2),
                      "p50_ms": round(ft[len(ft) // 2] * 1000, 1), "p95_ms": round(ft[int(len(ft) * 0.95)] * 1000, 1),
                      "cpu_util_cores": round(cpu / wall, 2), "max_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
                      "resolution": [base.win.get_x_size(), base.win.get_y_size()]}
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="shots", choices=["shots", "walk", "bench", "play"])
    ap.add_argument("--preset", default="high")
    ap.add_argument("--tod", default="night", choices=["night", "day"])
    ap.add_argument("--rain", action="store_true")
    ap.add_argument("--shots", default="")
    ap.add_argument("--out", default=str(ROOT / "docs/evidence/street"))
    ap.add_argument("--seconds", type=float, default=95.0)
    ap.add_argument("--frames", type=int, default=200)
    ap.add_argument("--exposure", type=float, default=None)
    ap.add_argument("--offscreen", action="store_true")
    args = ap.parse_args()
    base, preset, st, stats = build(args)
    stats["preset"] = preset.as_dict()
    if args.mode == "shots":
        do_shots(base, st, args, stats)
    elif args.mode == "walk":
        do_walk(base, st, args, stats)
    elif args.mode == "bench":
        do_bench(base, st, args, stats)
    else:
        base.run()
    print("@@JSON@@" + json.dumps(stats, default=str))


if __name__ == "__main__":
    main()
