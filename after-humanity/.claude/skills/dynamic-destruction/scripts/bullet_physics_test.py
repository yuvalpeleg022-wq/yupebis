#!/usr/bin/env python3
"""Bullet collision + debris test for exported assets, in Panda3D's own Bullet build (no window).

    python3 bullet_physics_test.py --col block_col.glb [--debris fracture.glb] [--seconds 4] [--json out.json]

Collision proxies (procedural_block.py exports `col_*` boxes, materials off):
  - each col_* node -> BulletRigidBodyNode(mass 0) with a BulletBoxShape from its tight bounds (exactly how
    CityLevel turns layout colliders into static bodies), and a BulletTriangleMesh of the same node for
    comparison (the slow path to avoid for buildings)
  - ray tests straight down on a grid: share of rays that hit, hit-height histogram (ground vs. roofs)
  - capsule sweep (the player shape: radius 0.3, height 1.78 - game/player/controller.py) along the street at
    walking height: the first blocking contact must be a building face, never the sidewalk kerb
Debris (voronoi_fracture.py exports one mesh per cell):
  - each piece -> BulletConvexHullShape from its vertices, mass from hull volume x 2400 kg/m3 (concrete)
  - pieces start stacked as exported, get an outward impulse, simulate --seconds at 60 Hz (substeps 4)
  - reports steps/ms, pieces that fell through the ground plane (must be 0), pieces that came to rest
    (linear speed < 0.05 m/s) and the max piece speed - the budget numbers for a debris system
"""
import argparse
import json
import statistics
import time
from pathlib import Path

from panda3d.core import load_prc_file_data

load_prc_file_data("", "window-type none\naudio-library-name null\nmodel-cache-dir\nnotify-level fatal\n"
                       "notify-level-gltf error")

from direct.showbase.ShowBase import ShowBase                          # noqa: E402
from panda3d.bullet import (BulletBoxShape, BulletCapsuleShape, BulletConvexHullShape,  # noqa: E402
                            BulletPlaneShape, BulletRigidBodyNode, BulletTriangleMesh,
                            BulletTriangleMeshShape, BulletWorld, ZUp)
from panda3d.core import GeomVertexReader, NodePath, Point3, TransformState, Vec3  # noqa: E402


STEP = 0.36    # config.STEP_HEIGHT: the controller steps up kerbs (WALK_H 0.15); sweeps start above that, as it does


def verts_of(gnp, rel):
    """Vertices of one GeomNode NodePath, in `rel` space."""
    out = []
    for gn in [gnp]:
        m = gn.get_mat(rel)
        for i in range(gn.node().get_num_geoms()):
            r = GeomVertexReader(gn.node().get_geom(i).get_vertex_data(), "vertex")
            while not r.is_at_end():
                out.append(m.xform_point(r.get_data3()))
    return out


def collision(base, path, world, root):
    m = base.loader.load_model(str(Path(path).resolve()))
    m.reparent_to(root)
    boxes = [n for n in m.find_all_matches("**/col_*") if n.node().is_geom_node()]   # glTF: PandaNode + GeomNode share the name
    t0 = time.perf_counter()
    for n in boxes:
        lo, hi = n.get_tight_bounds(root)
        body = BulletRigidBodyNode(n.get_name())
        body.add_shape(BulletBoxShape((hi - lo) / 2))
        bnp = root.attach_new_node(body)
        bnp.set_pos((lo + hi) / 2)
        world.attach(body)
    box_ms = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    tm = BulletTriangleMesh()
    for gn in m.find_all_matches("**/+GeomNode"):
        for i in range(gn.node().get_num_geoms()):
            tm.add_geom(gn.node().get_geom(i), True, TransformState.make_mat(gn.get_mat(root)))
    tri_ms = (time.perf_counter() - t0) * 1000
    lo, hi = m.get_tight_bounds(root)
    hits, heights = 0, []
    nx = ny = 24
    for i in range(nx):
        for j in range(ny):
            x = lo.x + (hi.x - lo.x) * (i + 0.5) / nx
            y = lo.y + (hi.y - lo.y) * (j + 0.5) / ny
            r = world.ray_test_closest(Point3(x, y, hi.z + 5), Point3(x, y, lo.z - 5))
            if r.has_hit():
                hits += 1
                heights.append(round(r.get_hit_pos().z, 2))
    # capsule sweep along the long axis at mid-depth of the block's front (street side = min y)
    cap = BulletCapsuleShape(0.3, 1.78 - 0.6, ZUp)
    y = lo.y - 1.0
    zc = 0.15 + 0.89 + STEP                      # capsule centre: walkway + half height, lifted by the step-up
    a = TransformState.make_pos(Point3(lo.x - 2, y, zc))
    b = TransformState.make_pos(Point3(hi.x + 2, y, zc))
    sweep_street = world.sweep_test_closest(cap, a, b, penetration=0.0)
    a2 = TransformState.make_pos(Point3((lo.x + hi.x) / 2, lo.y - 3, zc))
    b2 = TransformState.make_pos(Point3((lo.x + hi.x) / 2, hi.y + 3, zc))
    sweep_in = world.sweep_test_closest(cap, a2, b2, penetration=0.0)
    hist = {}
    for h in heights:
        k = round(h)
        hist[k] = hist.get(k, 0) + 1
    return {"col_boxes": len(boxes), "box_build_ms": round(box_ms, 2), "trimesh_triangles": tm.get_num_triangles(),
            "trimesh_build_ms": round(tri_ms, 2), "rays": nx * ny, "ray_hit_share": round(hits / (nx * ny), 3),
            "hit_height_hist_m": dict(sorted(hist.items())),
            "sweep_along_street_blocked": bool(sweep_street.has_hit()),
            "sweep_into_block_hit": bool(sweep_in.has_hit()),
            "sweep_into_block_hit_y": round(sweep_in.get_hit_pos().y, 2) if sweep_in.has_hit() else None,
            "sweep_into_block_hit_z": round(sweep_in.get_hit_pos().z, 2) if sweep_in.has_hit() else None,
            "block_front_y": round(lo.y, 2)}


def debris(base, path, world, root, seconds):
    ground = BulletRigidBodyNode("ground")
    ground.add_shape(BulletPlaneShape(Vec3(0, 0, 1), 0))
    world.attach(ground)
    root.attach_new_node(ground)
    m = base.loader.load_model(str(Path(path).resolve()))
    pieces = []
    lo_all, hi_all = m.get_tight_bounds()
    ctr = (lo_all + hi_all) / 2
    lift = max(0.0, -lo_all.z) + 0.01
    for gn in m.find_all_matches("**/+GeomNode"):
        if not gn.get_name().startswith("frag_"):          # skip the intact source mesh
            continue
        vs = verts_of(gn, m)
        if len(vs) < 4:
            continue
        c = sum(vs, Point3(0)) / len(vs)
        hull = BulletConvexHullShape()
        for v in vs:
            hull.add_point(v - c)
        lo, hi = gn.get_tight_bounds(m)
        vol = max((hi - lo).x * (hi - lo).y * (hi - lo).z * 0.5, 1e-4)   # ~half the AABB for a convex cell
        body = BulletRigidBodyNode(gn.get_name())
        body.set_mass(vol * 2400.0)
        body.add_shape(hull)
        body.set_deactivation_enabled(True)
        np_ = root.attach_new_node(body)
        np_.set_pos(c + Vec3(0, 0, lift))
        world.attach(body)
        d = (c - ctr)
        d.z = abs(d.z) + 0.2
        body.apply_central_impulse(d.normalized() * body.get_mass() * 3.0)
        pieces.append((np_, body))
    steps, ms = int(seconds * 60), []
    for _ in range(steps):
        t0 = time.perf_counter()
        world.do_physics(1 / 60.0, 4, 1 / 240.0)
        ms.append((time.perf_counter() - t0) * 1000)
    fell = sum(1 for np_, _ in pieces if np_.get_z() < -0.5)
    rest = sum(1 for _, b in pieces if b.get_linear_velocity().length() < 0.05)
    return {"pieces": len(pieces), "total_mass_kg": round(sum(b.get_mass() for _, b in pieces), 1),
            "steps": steps, "step_ms_mean": round(statistics.mean(ms), 3),
            "step_ms_max": round(max(ms), 3), "fell_through_ground": fell, "at_rest_after": rest,
            "max_speed_end": round(max(b.get_linear_velocity().length() for _, b in pieces), 3),
            "spread_m": round(max((np_.get_pos() - ctr).length() for np_, _ in pieces), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--col")
    ap.add_argument("--debris")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--json")
    a = ap.parse_args()
    base = ShowBase(windowType="none")
    out = {}
    if a.col:
        w = BulletWorld()
        w.set_gravity(Vec3(0, 0, -9.81))
        out["collision"] = collision(base, a.col, w, NodePath("col_root"))
    if a.debris:
        w = BulletWorld()
        w.set_gravity(Vec3(0, 0, -9.81))
        out["debris"] = debris(base, a.debris, w, NodePath("debris_root"), a.seconds)
    ok = True
    if "collision" in out:
        c = out["collision"]
        ok &= c["col_boxes"] > 0 and c["ray_hit_share"] > 0.5 and c["sweep_into_block_hit"]
    if "debris" in out:
        ok &= out["debris"]["fell_through_ground"] == 0 and out["debris"]["pieces"] > 1
    out["ok"] = bool(ok)
    print(json.dumps(out, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
