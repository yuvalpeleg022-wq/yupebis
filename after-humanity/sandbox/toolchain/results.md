# Toolchain sandbox results

Run 2026-12-04 19:05:43 - **35/37 steps passed**.

| Step | Area | Status | Exit (expected) | Seconds |
|---|---|---|---|---|
| polyhaven_red_brick | PBR materials | FAIL | 1 (0) | 0.1 |
| polyhaven_asphalt | PBR materials | FAIL | 1 (0) | 0.1 |
| procedural_block | Procedural urban geometry + game-ready export | PASS | 0 (0) | 0.8 |
| pbr_synth_maps | PBR materials (offline maps) | PASS | 0 (0) | 0.2 |
| pbr_offline_block | PBR materials (offline) + game-ready export | PASS | 0 (0) | 1.0 |
| pbr_offline_import | PBR materials (offline) in Panda3D | PASS | 0 (0) | 0.3 |
| voronoi_fracture | Blender automation (fracture) | PASS | 0 (0) | 0.7 |
| rigify_game_rig | Rig compatibility (Rigify) | PASS | 0 (0) | 1.0 |
| morph_head | Facial morphs (export) | PASS | 0 (0) | 0.6 |
| inspect_sandbox | Panda3D import | PASS | 0 (0) | 0.3 |
| inspect_production | Panda3D import (read-only production asset) | PASS | 0 (0) | 3.3 |
| rig_audit_rigify | Animation playback | PASS | 0 (0) | 0.2 |
| rig_audit_nurse | Animation playback (production, read-only) | PASS | 0 (0) | 3.2 |
| face_units_daniel | Facial rig (joint units) | PASS | 0 (0) | 0.2 |
| morph_audit | Facial morphs (render-verified) | PASS | 0 (0) | 0.8 |
| lod_switch | LOD | PASS | 0 (0) | 0.5 |
| instancing | Instancing + profiling | PASS | 0 (0) | 11.7 |
| bullet_physics | Collision + debris | PASS | 0 (0) | 0.2 |
| crowd_bench | AI scaling (profiling) | PASS | 0 (0) | 1.1 |
| combat_tables | Combat invariants | PASS | 0 (0) | 0.1 |
| audio_audit | Audio audit (report only) | PASS | 0 (0) | 20.7 |
| canon_lint | Narrative canon | PASS | 0 (0) | 0.1 |
| canon_lint_fixture | Narrative canon (must catch planted errors) | PASS | 1 (1) | 0.0 |
| cinematic_beats | Cinematic timing | PASS | 0 (0) | 0.2 |
| layout_budget | Streaming budget | PASS | 0 (0) | 0.1 |
| session_summary | Profiling (session) | PASS | 0 (0) | 0.0 |
| session_compare_refused | Profiling (incomparable sessions refused) | PASS | 2 (2) | 0.0 |
| pacing_audit | Horror pacing | PASS | 0 (0) | 0.0 |
| image_diff_same | Screenshot QA | PASS | 0 (0) | 0.6 |
| image_diff_changed | Screenshot QA (change detected) | PASS | 1 (1) | 0.5 |
| validate_skills | Skill definitions | PASS | 0 (0) | 0.1 |
| el4_env_report | Third-party: blender-core | PASS | 0 (0) | 0.6 |
| el4_mesh_stats | Third-party: blender-game-optimization | PASS | 0 (0) | 0.6 |
| el4_make_lods | Third-party: blender-game-optimization | PASS | 0 (0) | 0.7 |
| el4_qa_check | Third-party: blender-asset-qa | PASS | 0 (0) | 0.6 |
| el4_rigify_build | Third-party: blender-character-rigging | PASS | 0 (0) | 0.9 |
| el4_shapekeys | Third-party: blender-facial-shapekeys | PASS | 0 (0) | 0.6 |

Full per-step output: `results.json`. Generated assets: `out/` (git-ignored, re-created by this runner).
