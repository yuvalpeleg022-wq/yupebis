#!/usr/bin/env python3
"""Run every toolchain integration test in the isolated sandbox and record the results.

    python3 sandbox/toolchain/run_all.py [--only name,name] [--skip-network]

Writes all generated assets to sandbox/toolchain/out/ (git-ignored) and the summary to
sandbox/toolchain/results.json + results.md (committed).  Nothing under content/, game/ or tests/ is written:
production assets are only READ (inspect / audit).  Each step records command, exit code, expected exit code,
duration and the last JSON object the step printed.  A step passes when its exit code equals the expected one
(the canon-lint fixture step expects 1: it must catch the planted violations).
Requires: bpy 5.1.2 module (python3 -I), Panda3D 1.10.16 stack, ffmpeg/ffprobe, xvfb-run.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]            # after-humanity/
SB = ROOT / "sandbox/toolchain"
OUT = SB / "out"
SK = ".claude/skills"
EL4 = f"{SK}"
PY = sys.executable
XV = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24"] if shutil.which("xvfb-run") else []
O = "sandbox/toolchain/out"
NURSE = "content/characters/infected_nurse/infected_nurse_game.glb"
SESSION_C2 = "profiling/session_20261204_015759.json"
SESSION_C1 = "profiling/session_20261204_021654.json"


def el4(mod_dir, mod, call, blend=None):
    """Run a vendored EL4CTEO script in import mode on the bpy module (no blender binary here)."""
    pre = f"bpy.ops.wm.open_mainfile(filepath={blend!r})" if blend else "bpy.ops.wm.read_factory_settings(use_empty=True)"
    code = (f"import bpy, sys, json; {pre}; sys.path.insert(0, {f'{SK}/{mod_dir}/scripts'!r}); import {mod}; "
            f"r = {call}; print(json.dumps(r, default=str)); sys.exit(0 if r.get('ok', True) else 1)")
    return [PY, "-I", "-c", code]


STEPS = [
    # name, area, command, expected exit, network
    ("polyhaven_red_brick", "PBR materials", [PY, "-I", f"{SK}/procedural-apocalypse/scripts/polyhaven_pbr.py", "red_brick_03", f"{O}/tex"], 0, True),
    ("polyhaven_asphalt", "PBR materials", [PY, "-I", f"{SK}/procedural-apocalypse/scripts/polyhaven_pbr.py", "asphalt_02", f"{O}/tex"], 0, True),
    ("procedural_block", "Procedural urban geometry + game-ready export", [PY, "-I", f"{SK}/procedural-apocalypse/scripts/procedural_block.py", "--out", f"{O}/urban", "--tex", f"{O}/tex", "--blend"], 0, False),
    # Offline PBR path (no network): synthetic maps in Poly Haven naming -> Blender material -> glb -> Panda3D.
    ("pbr_synth_maps", "PBR materials (offline maps)", [PY, "-I", "sandbox/toolchain/make_synth_pbr.py", f"{O}/tex_synth"], 0, False),
    ("pbr_offline_block", "PBR materials (offline) + game-ready export", [PY, "-I", f"{SK}/procedural-apocalypse/scripts/procedural_block.py", "--out", f"{O}/urban_synth", "--tex", f"{O}/tex_synth", "--wall", "synth_brick"], 0, False),
    ("pbr_offline_import", "PBR materials (offline) in Panda3D", ["sh", "-c", f"{PY} {SK}/panda3d-engine-expert/scripts/inspect_model.py {O}/urban_synth/block.glb --json {O}/results/pbr_offline.json >/dev/null && {PY} -I -c \"import json, sys; m = json.load(open('{O}/results/pbr_offline.json'))[0]; t = m['textures']; ok = len(t) >= 3 and 'tangent' in m['columns'] and not m['warnings'] and any(v['mode'] == '9' for v in t.values()); print(json.dumps({{'ok': ok, 'textures': sorted(t), 'tangents': 'tangent' in m['columns'], 'warnings': m['warnings']}})); sys.exit(0 if ok else 1)\""], 0, False),
    ("voronoi_fracture", "Blender automation (fracture)", [PY, "-I", f"{SK}/dynamic-destruction/scripts/voronoi_fracture.py", "--out", f"{O}/fracture"], 0, False),
    ("rigify_game_rig", "Rig compatibility (Rigify)", [PY, "-I", f"{SK}/human-biomechanics/scripts/rigify_game_rig.py", "--out", f"{O}/rig"], 0, False),
    ("morph_head", "Facial morphs (export)", [PY, "-I", f"{SK}/facial-performance/scripts/morph_head.py", "--out", f"{O}/morph"], 0, False),
    ("inspect_sandbox", "Panda3D import", [PY, f"{SK}/panda3d-engine-expert/scripts/inspect_model.py", f"{O}/urban/block.glb", f"{O}/urban/block_col.glb", f"{O}/fracture/fracture.glb", f"{O}/rig/rigify_mannequin.glb", f"{O}/morph/morph_head.glb", "--json", f"{O}/results/inspect_sandbox.json"], 0, False),
    ("inspect_production", "Panda3D import (read-only production asset)", [PY, f"{SK}/panda3d-engine-expert/scripts/inspect_model.py", NURSE, "content/props/lod/fire_hydrant_l1.glb"], 0, False),
    ("rig_audit_rigify", "Animation playback", [PY, f"{SK}/human-biomechanics/scripts/rig_audit.py", f"{O}/rig/rigify_mannequin.glb", "--json", f"{O}/results/rig_audit_rigify.json"], 0, False),
    ("rig_audit_nurse", "Animation playback (production, read-only)", [PY, f"{SK}/human-biomechanics/scripts/rig_audit.py", NURSE, "--clips", "walk,idle,attack"], 0, False),
    ("face_units_daniel", "Facial rig (joint units)", [PY, f"{SK}/facial-performance/scripts/morph_audit.py", "--face-json", "content/characters/daniel_kane/daniel_kane_face.json"], 0, False),
    ("morph_audit", "Facial morphs (render-verified)", XV + [PY, f"{SK}/facial-performance/scripts/morph_audit.py", "--morph", f"{O}/morph/morph_head.glb", "--expect", f"{O}/morph/morph_head_report.json"], 0, False),
    ("lod_switch", "LOD", XV + [PY, f"{SK}/game-performance-audit/scripts/scene_bench.py", "lod", f"{O}/urban/block.glb", f"{O}/urban/block_l1.glb", f"{O}/urban/block_l2.glb", "--switch", "0,40,90,200", "--res", "640x360", "--json", f"{O}/results/lod.json"], 0, False),
    ("instancing", "Instancing + profiling", XV + [PY, f"{SK}/game-performance-audit/scripts/scene_bench.py", "instancing", "content/props/lod/fire_hydrant_l1.glb", "--count", "400", "--json", f"{O}/results/instancing.json"], 0, False),
    ("bullet_physics", "Collision + debris", [PY, f"{SK}/dynamic-destruction/scripts/bullet_physics_test.py", "--col", f"{O}/urban/block_col.glb", "--debris", f"{O}/fracture/fracture.glb", "--json", f"{O}/results/bullet_physics.json"], 0, False),
    ("crowd_bench", "AI scaling (profiling)", [PY, f"{SK}/zombie-horde-ai/scripts/crowd_bench.py", "--json", f"{O}/results/crowd_bench.json"], 0, False),
    ("combat_tables", "Combat invariants", [PY, f"{SK}/survival-combat/scripts/combat_tables.py", "--check", "--json", f"{O}/results/combat_tables.json"], 0, False),
    ("audio_audit", "Audio audit (report only)", [PY, f"{SK}/psychological-audio/scripts/audio_audit.py", "--json", f"{O}/results/audio_audit.json"], 0, False),
    ("canon_lint", "Narrative canon", [PY, f"{SK}/narrative-continuity/scripts/canon_lint.py"], 0, False),
    ("canon_lint_fixture", "Narrative canon (must catch planted errors)", [PY, f"{SK}/narrative-continuity/scripts/canon_lint.py", "--extra", "sandbox/toolchain/fixtures/canon_bad.json"], 1, False),
    ("cinematic_beats", "Cinematic timing", [PY, f"{SK}/cinematic-director/scripts/cinematic_beats.py", "--json", f"{O}/results/cinematic_beats.json"], 0, False),
    ("layout_budget", "Streaming budget", [PY, f"{SK}/open-world-streaming/scripts/layout_budget.py", "--json", f"{O}/results/layout_budget.json"], 0, False),
    ("session_summary", "Profiling (session)", [PY, f"{SK}/game-performance-audit/scripts/summarize_session.py", SESSION_C2, "--json", f"{O}/results/session_c2.json"], 0, False),
    ("session_compare_refused", "Profiling (incomparable sessions refused)", [PY, f"{SK}/game-performance-audit/scripts/summarize_session.py", SESSION_C2, SESSION_C1], 2, False),
    ("pacing_audit", "Horror pacing", [PY, f"{SK}/aaa-horror-design/scripts/pacing_audit.py", SESSION_C1, "--json", f"{O}/results/pacing_ch1.json"], 0, False),
    ("image_diff_same", "Screenshot QA", [PY, f"{SK}/automated-game-qa/scripts/image_diff.py", "media/screenshots/d03_after/still_004.0s.png", "media/screenshots/d03_after/still_004.0s.png"], 0, False),
    ("image_diff_changed", "Screenshot QA (change detected)", [PY, f"{SK}/automated-game-qa/scripts/image_diff.py", "media/screenshots/d03_build/daniel_refit_old_front.png", "media/screenshots/d03_build/daniel_refit_new_front.png", "--out", f"{O}/results/diff_refit.png"], 1, False),
    ("validate_skills", "Skill definitions", [PY, f"{SK}/automated-game-qa/scripts/validate_skills.py", "--json", f"{O}/results/validate_skills.json"], 0, False),
    ("el4_env_report", "Third-party: blender-core", el4("blender-core", "env_report", "env_report.run()"), 0, False),
    ("el4_mesh_stats", "Third-party: blender-game-optimization", el4("blender-game-optimization", "mesh_stats", "mesh_stats.run(budget='pc')", f"{O}/urban/block.blend"), 0, False),
    ("el4_make_lods", "Third-party: blender-game-optimization", el4("blender-game-optimization", "make_lods", "make_lods.run()", f"{O}/urban/block.blend"), 0, False),
    ("el4_qa_check", "Third-party: blender-asset-qa", el4("blender-asset-qa", "qa_check", "qa_check.run()", f"{O}/urban/block.blend"), 0, False),
    ("el4_rigify_build", "Third-party: blender-character-rigging", el4("blender-character-rigging", "rigify_build", "rigify_build.run(add='basic_human', generate=True, game_skel=True)"), 0, False),
    ("el4_shapekeys", "Third-party: blender-facial-shapekeys", ["sh", "-c", f"{PY} -I -c \"import bpy, sys, json; bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.mesh.primitive_uv_sphere_add(); bpy.context.object.name='Head'; sys.path.insert(0, '{SK}/blender-facial-shapekeys/scripts'); import shapekeys; a=shapekeys.run(mesh='Head', create='visemes'); b=shapekeys.run(mesh='Head', create='arkit'); print(json.dumps({{'ok': a['ok'] and b['ok'], 'visemes': a.get('created'), 'arkit': b.get('created')}}))\""], 0, False),
]


def last_json(txt):
    for line in reversed(txt.strip().splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    # multi-line JSON document at the end
    i = txt.rfind("\n{")
    if i >= 0:
        try:
            return json.loads(txt[i:])
        except ValueError:
            pass
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--skip-network", action="store_true")
    a = ap.parse_args()
    (OUT / "results").mkdir(parents=True, exist_ok=True)
    only = set(a.only.split(",")) if a.only else None
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    rows = []
    for name, area, cmd, expect, net in STEPS:
        if only and name not in only:
            continue
        if net and a.skip_network:
            rows.append({"step": name, "area": area, "status": "SKIPPED (network)"})
            continue
        t0 = time.time()
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=1200, env=env)
            code, txt = r.returncode, r.stdout
            err = r.stderr[-600:] if r.returncode != expect else ""
        except subprocess.TimeoutExpired:
            code, txt, err = -9, "", "timeout"
        row = {"step": name, "area": area, "exit": code, "expected": expect,
               "status": "PASS" if code == expect else "FAIL", "seconds": round(time.time() - t0, 1),
               "result": last_json(txt)}
        if err:
            row["stderr_tail"] = err
        rows.append(row)
        print(f"{row['status']:<5} {name:<26} {row['seconds']:>6}s  exit {code} (expected {expect})", flush=True)
    passed = sum(r["status"] == "PASS" for r in rows)
    summary = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "passed": passed, "total": len(rows), "steps": rows}
    if only is None:
        (SB / "results.json").write_text(json.dumps(summary, indent=1, default=str))
        md = ["# Toolchain sandbox results", "", f"Run {summary['when']} - **{passed}/{len(rows)} steps passed**.", "",
              "| Step | Area | Status | Exit (expected) | Seconds |", "|---|---|---|---|---|"]
        for r in rows:
            md.append(f"| {r['step']} | {r['area']} | {r['status']} | {r.get('exit', '-')} ({r.get('expected', '-')}) | {r.get('seconds', '-')} |")
        md += ["", "Full per-step output: `results.json`. Generated assets: `out/` (git-ignored, re-created by this runner)."]
        (SB / "results.md").write_text("\n".join(md) + "\n")
    print(f"{passed}/{len(rows)} passed")
    sys.exit(0 if passed == len(rows) else 1)


if __name__ == "__main__":
    main()
