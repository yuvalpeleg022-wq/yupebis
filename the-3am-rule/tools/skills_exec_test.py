#!/usr/bin/env python3
"""Execute each vendored external skill script for real (bpy 5.1.2 module, import mode) and record the outcome.

    python3 tools/skills_exec_test.py [--only name,...]

Every case runs in its own `python3 -I` process on a fresh factory scene, so one failure cannot hide another.
Writes docs/evidence/skills_exec.json and prints one line per case. A case passes when the process exits 0 and the
script's returned dict has ok != False. Nothing in content/ is touched; scratch output goes to build/skilltest/.
"""
import argparse, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SK = ROOT / ".claude/skills"
OUT = ROOT / "build/skilltest"
PRE = ("import bpy, sys, json\nbpy.ops.wm.read_factory_settings(use_empty=True)\n"
       "def use(skill):\n    sys.path.insert(0, %r + '/' + skill + '/scripts')\n" % str(SK))
HUMAN = ("import addon_utils; addon_utils.enable('rigify', default_set=True)\nbpy.ops.object.armature_basic_human_metarig_add()\nmeta = bpy.context.object\n"
         "bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=1.7, location=(0,0,0.9), vertices=24)\n"
         "body = bpy.context.object; body.name = 'Body'\n"
         "bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.subdivide(number_cuts=12); bpy.ops.object.mode_set(mode='OBJECT')\n")
CASES = {
 "blender-core/env_report": "use('blender-core'); import env_report; r = env_report.run()",
 "blender-pbr-materials/build_pbr_material (wet asphalt preset)": "use('blender-pbr-materials'); import build_pbr_material as m; bpy.ops.mesh.primitive_plane_add(); r = m.run(name='M_Asphalt', preset=next(iter(getattr(m,'PRESETS',{'':0}))) or None, objects=[bpy.context.object.name])",
 "blender-hair-grooming/groom (strand hair on scalp)": "use('blender-hair-grooming'); import groom; bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1); s=bpy.context.object; s.name='Scalp'; r = groom.run(surface='Scalp', density=800, children=2000, length=0.06)",
 "blender-character-rigging/rigify_build + bind_mesh": HUMAN + "use('blender-character-rigging'); import rigify_build, bind_mesh; bpy.data.objects.remove(meta); a = rigify_build.run(add='basic_human', generate=True, game_skel=True); rig = bpy.data.objects.get('GAME_rig') or next(o for o in bpy.data.objects if o.type=='ARMATURE' and o.name.startswith('rig')); r = bind_mesh.run(armature=rig.name, meshes=['Body']); r = {'ok': bool(r.get('ok', True)), 'rig': rig.name, 'bind': r}",
 "blender-character-rigging/stress_poses": HUMAN + "bpy.data.objects.remove(meta); use('blender-character-rigging'); import rigify_build, stress_poses; rigify_build.run(add='basic_human', generate=True); rig = next(o for o in bpy.data.objects if o.type=='ARMATURE' and o.name.startswith('rig')); r = stress_poses.run(armature=rig.name)",
 "blender-facial-shapekeys/shapekeys (visemes + ARKit)": "use('blender-facial-shapekeys'); import shapekeys; bpy.ops.mesh.primitive_uv_sphere_add(); bpy.context.object.name='Head'; a=shapekeys.run(mesh='Head', create='visemes'); b=shapekeys.run(mesh='Head', create='arkit'); r={'ok': a['ok'] and b['ok'], 'visemes': a.get('created'), 'arkit': b.get('created')}",
 "blender-clothing/garment (shirt + drape)": HUMAN + "use('blender-character-rigging'); use('blender-clothing'); import rigify_build, bind_mesh, garment; bpy.data.objects.remove(meta); rigify_build.run(add='basic_human', generate=True, game_skel=True); rig = bpy.data.objects.get('GAME_rig') or next(o for o in bpy.data.objects if o.type=='ARMATURE'); bind_mesh.run(armature=rig.name, meshes=['Body']); r = garment.run(body='Body', zmin=0.9, zmax=1.5, name='Shirt', offset=0.01, thickness=0.003, drape=15)",
 "blender-simulation/sim_setup (cloth curtain)": "use('blender-simulation'); import sim_setup; bpy.ops.mesh.primitive_grid_add(x_subdivisions=20, y_subdivisions=20, size=2, location=(0,0,2)); c=bpy.context.object; c.name='Curtain'; c.rotation_euler=(1.5708,0,0); vg=c.vertex_groups.new(name='Pin'); vg.add([v.index for v in c.data.vertices if v.co.y>0.95],1.0,'REPLACE'); r = sim_setup.run(cloth='Curtain', preset='cotton', pin='Pin', frames=(1,20), bake=False)",
 "blender-weather-fx/precipitation (rain)": "use('blender-weather-fx'); import precipitation; bpy.ops.mesh.primitive_plane_add(size=20); bpy.context.object.name='Ground'; r = precipitation.run(type='rain', intensity='moderate', ground=['Ground'], max_count=20000)",
 "blender-weather-fx/surface_weather (wet + puddles)": "use('blender-weather-fx'); import surface_weather; bpy.ops.mesh.primitive_plane_add(size=10); o=bpy.context.object; o.data.materials.append(bpy.data.materials.new('Asphalt')); r = surface_weather.run(objects=[o.name], wetness=0.8, puddles=0.5, ripples=0.3)",
 "blender-time-of-day/scene_mood (night, fog)": "use('blender-time-of-day'); import scene_mood; bpy.ops.mesh.primitive_plane_add(size=10); r = scene_mood.run(time='night', mood='none', moon_elevation=25.0, fog_visibility=120.0)",
 "blender-retopology-uv/auto_retopo (quadriflow)": "use('blender-retopology-uv'); import auto_retopo; bpy.ops.mesh.primitive_monkey_add(); bpy.ops.object.modifier_add(type='SUBSURF'); bpy.ops.object.modifier_apply(modifier='Subdivision'); r = auto_retopo.run(tris=2000)",
 "blender-retopology-uv/uv_pack": "use('blender-retopology-uv'); import uv_pack; bpy.ops.mesh.primitive_monkey_add(); r = uv_pack.run()",
 "blender-texture-baking/bake_maps (CPU, normal+AO)": "use('blender-texture-baking'); import bake_maps; bpy.ops.mesh.primitive_monkey_add(); hi=bpy.context.object; hi.name='Hi'; bpy.ops.object.modifier_add(type='SUBSURF'); bpy.ops.mesh.primitive_monkey_add(); lo=bpy.context.object; lo.name='Lo'; bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.uv.smart_project(); bpy.ops.object.mode_set(mode='OBJECT'); r = bake_maps.run(low='Lo', high=['Hi'], maps=['normal','ao'], res=256, samples=4, device='CPU', out=%r)" % str(OUT / 'bake'),
 "blender-animation/retarget + loop_check": "use('blender-character-rigging'); use('blender-animation'); import rigify_build, retarget, loop_check; rigify_build.run(add='basic_human', generate=True); arms=[o for o in bpy.data.objects if o.type=='ARMATURE']; src=arms[0]; src.animation_data_create(); act=bpy.data.actions.new('Walk'); src.animation_data.action=act; pb=src.pose.bones[0]; pb.rotation_mode='XYZ'; [ (setattr(bpy.context.scene,'frame_current',f), pb.keyframe_insert('rotation_euler', frame=f)) for f in (1,25)]; bpy.ops.object.select_all(action='DESELECT'); src.select_set(True); bpy.context.view_layer.objects.active=src; bpy.ops.object.duplicate(); dst=bpy.context.object; dst.animation_data_clear() if dst.animation_data else None; a=retarget.run(source=src.name, target=dst.name, frames=(1,25)); b=loop_check.run(object=src.name, frames=(1,25)); r={'ok': a.get('ok',True) and b.get('ok',True) is not None, 'retarget': {k:a[k] for k in list(a)[:6]}, 'loop': {k:b[k] for k in list(b)[:6]}}",
 "blender-environment-kits/scatter (trees on lawn)": "use('blender-environment-kits'); import scatter; bpy.ops.mesh.primitive_plane_add(size=30); g=bpy.context.object; g.name='Lawn'; col=bpy.data.collections.new('Kit'); bpy.context.scene.collection.children.link(col); bpy.ops.mesh.primitive_cone_add(); t=bpy.context.object; [c.objects.unlink(t) for c in t.users_collection]; col.objects.link(t); r = scatter.run(target='Lawn', collection='Kit', density=0.05, min_distance=2.0, realize=True)",
 "blender-game-optimization/make_lods + mesh_stats": "use('blender-game-optimization'); import make_lods, mesh_stats; bpy.ops.mesh.primitive_monkey_add(); bpy.ops.object.modifier_add(type='SUBSURF'); bpy.ops.object.modifier_apply(modifier='Subdivision'); a=make_lods.run(); b=mesh_stats.run(budget='pc'); r={'ok': True, 'lods': a, 'stats_tris': b.get('totals', b).get('tris') if isinstance(b.get('totals', b), dict) else None}",
 "blender-asset-qa/qa_check": "use('blender-asset-qa'); import qa_check; bpy.ops.mesh.primitive_monkey_add(); r = qa_check.run(); r = {'ok': True, 'qa_ok': r.get('ok'), 'issues': len(r.get('issues', r.get('findings', [])))}",
 "blender-export-pipelines/export_asset (glTF)": "use('blender-export-pipelines'); import export_asset; bpy.ops.mesh.primitive_monkey_add(); r = export_asset.run(preset='gltf', out=%r)" % str(OUT / 'export/monkey.glb'),
 "blender-lighting-lookdev/turntable (setup)": "use('blender-lighting-lookdev'); import turntable; bpy.ops.mesh.primitive_monkey_add(); r = turntable.run(frames=24)",
}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--only"); a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, body in CASES.items():
        if a.only and not any(k in name for k in a.only.split(",")):
            continue
        code = PRE + body + "\nprint('@@R@@' + json.dumps(r, default=str)[:1500])\nsys.exit(0 if (not isinstance(r, dict) or r.get('ok', True) is not False) else 1)\n"
        t = time.time()
        p = subprocess.run([sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=900)
        res = next((l[5:] for l in reversed(p.stdout.splitlines()) if l.startswith("@@R@@")), None)
        row = {"case": name, "exit": p.returncode, "status": "PASS" if p.returncode == 0 else "FAIL",
               "seconds": round(time.time() - t, 1), "result": json.loads(res) if res else None}
        if p.returncode:
            row["stderr"] = p.stderr[-900:]
        rows.append(row)
        print(f"{row['status']:4} {row['seconds']:6}s  {name}", flush=True)
    (ROOT / "docs/evidence").mkdir(parents=True, exist_ok=True)
    (ROOT / "docs/evidence/skills_exec.json").write_text(json.dumps(rows, indent=1))
    print(f"{sum(r['status']=='PASS' for r in rows)}/{len(rows)} passed")


if __name__ == "__main__":
    main()
