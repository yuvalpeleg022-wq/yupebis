# Vendored third-party skill

- Source: EL4CTEO/AI_SKILL-blender-skills, `skills/blender-game-optimization` at commit 9e7e04a603c125a0d17447ab97112fa70a865067 (2026-11-17)
- Licence: MIT (copy in LICENSE). Unmodified - do not edit here; re-vendor from upstream instead.
- Upstream targets Blender 5.2 LTS+ (verified 5.3). This project runs the **bpy 5.1.2** module; the scripts listed
  in docs/tech/ADVANCED_TOOLCHAIN_REPORT.md section "Third-party Blender skills" were executed on 5.1.2 in the
  sandbox (sandbox/toolchain/run_all.py) - only those are verified here.
- There is no `blender` binary in this environment: use import mode with the bpy module
  (`python3 -I -c "import bpy, sys; sys.path.insert(0, '<scripts dir>'); import <mod>; print(<mod>.run(...))"`),
  not `blender -b -P` / run_in_blender.py.
- Project rules still apply: never write into content/ or a production .blend from these scripts; work on copies
  in sandbox/, and follow the AFTER HUMANITY skills (human-biomechanics, facial-performance,
  game-performance-audit) for this project's budgets (90-joint hero rig, joint face units, Panda3D export flags).
