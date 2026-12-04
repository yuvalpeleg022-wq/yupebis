# AFTER HUMANITY - Advanced game development toolchain report

Date: 2026-12-04. Baseline: commit `9949c10`, plus the paused C2-1 commits, which are untouched. This task changed
no gameplay, characters, narrative, levels, tests or NIGHT SHIFT. Category 2 was not resumed.

Every result below was produced in this environment and is reproducible with the commands given. Anything not
tested is marked **not verified**.

## 1. Environment (verified)

| Component | Version | How verified |
|---|---|---|
| Blender | **bpy 5.1.2** Python module, Python 3.13.18, run as `python3 -I`; no `blender` binary or GUI; engines EEVEE, Workbench and Cycles; GPU backend NONE | `blender-core/scripts/env_report.py` |
| Panda3D | 1.10.16, with panda3d-gltf 1.3.0, simplepbr 0.13.1 and Bullet | sandbox imports and runs |
| Renderer | llvmpipe (Mesa 25.2.8, LLVM 20.1.2), 4 vCPU, no GPU | Panda3D `gsg` report |
| Claude Code CLI | 2.1.336 | `claude --version` |
| Tools | ffmpeg / ffprobe, xvfb-run | used by the audits and the regression run |

Blender was not upgraded and Panda3D was not migrated.

## 2. Summary

| Result | Number |
|---|---|
| Project skills written, validated, discovered and invoked | **14 / 14** |
| Third-party skills vendored unmodified (MIT) and tested | **5** |
| Skills listed by Claude Code at session start in `after-humanity/` | **19 / 19** |
| Sandbox integration steps | First run: **34 / 34 PASS**, with Poly Haven reachable. Re-verification in a fresh container: **35 / 37 PASS**. The 2 failures are the Poly Haven downloads, which that container's network policy blocks; the PBR path passed offline. See section 12 |
| Regression suite | **91 passed, 0 failed, 0 skipped** in 202.9 s. This is the **78 baseline tests** (files byte-identical to `9949c10`) plus the 13 C2-1 tests in `tests/test_chapter2.py`. Log: `docs/reports/tc_test_run.txt` |
| Paid tools or assets bought | **0** |

## 3. Claude Code discovery and invocation (verified)

- **Discovery:** a session started in `after-humanity/` lists all 19 skills in its `system/init` event. Checked with
  `claude -p ... --output-format stream-json --verbose` and read from the event's `skills` field: 19/19, none
  missing.
- **Invocation:** the same headless session was asked to invoke `survival-combat`. It emitted
  `Skill {"skill": "survival-combat"}` and answered with the first line of that skill's *Reusable scripts* section
  (`scripts/combat_tables.py [--json out] [--check] ...`). Result: `success`.
- **From the repository root:**
  - The project skills are not listed at start. They become available once a file under `after-humanity/` is
    touched (nested-directory loading), and are invoked by bare name.
  - The prefixed form `after-humanity:<name>` fails.
  - Recommendation: start Claude Code in `after-humanity/` for game work.
- **Name collision:** the repository root has a general film skill also named `cinematic-director`.
  - Inside `after-humanity/` the project one is loaded, because the nearest directory wins.
  - This is documented in the skill and reported by `validate_skills.py`.
- **Static validation:** `automated-game-qa/scripts/validate_skills.py` reports 19/19 valid. It checks:
  - front matter, and that the name equals the directory;
  - that the description says when to use the skill;
  - the required sections;
  - stub detection;
  - that the scripts the body references exist, compile and have a docstring.
- Note: the CLI's default model needs usage credits, so the headless checks used `--model haiku`. This affects only
  the test harness, not the skills.

## 4. Project skills (`after-humanity/.claude/skills/`)

Every skill has these sections: front matter, Activation, project facts (real file paths, constants and numbers),
guidance, official documentation links, Reusable scripts with verified results, Performance requirements,
Validation procedure, Common failure modes, Project constraints and Acceptance criteria.

| Skill | Scripts | Verified functional result (this environment) |
|---|---|---|
| panda3d-engine-expert | `inspect_model.py` | Production `fire_hydrant_l1.glb`: 10 geoms, 886 tris, 6 textures, 2 materials. Sandbox morph head: 1280 tris, 8 sliders |
| aaa-horror-design | `pacing_audit.py` | Chapter 1 session: 80 % play, longest uninterrupted stretch 171 s, 2 deaths 288 s apart, 47 noise events/min |
| zombie-horde-ai | `crowd_bench.py` | See the A* table below |
| procedural-apocalypse | `polyhaven_pbr.py`, `procedural_block.py` | Poly Haven red_brick and asphalt 1k PBR sets downloaded. Procedural block with 3 LODs and collision exported to glb and loaded in Panda3D |
| cinematic-director | `cinematic_beats.py` | OpeningCinematic LENGTH 38.5 s, 19 beats; `rec_01` 8.26 s, `d_who_are_you` 3.28 s; 0 overlaps, 0 missing assets; longest silence 6.6 s at 13.0 s |
| human-biomechanics | `rigify_game_rig.py`, `rig_audit.py`, `rig_process_renders.py` | Rigify mannequin: 35 deform joints, walk clip, 35 moving joints, foot never below ground. Production infected nurse: 90 joints, walk and idle animate, no rest-pose clips |
| facial-performance | `morph_head.py`, `morph_audit.py` | 8 morph sliders exported from Blender and rendered in Panda3D; every slider changes pixels (JawDrop 4710 px … LeftUpperLidClosed 30 px); 0 dead sliders. Daniel face units: 59 defined, 37 used, 0 missing |
| dynamic-destruction | `voronoi_fracture.py`, `bullet_physics_test.py` | Voronoi fracture to 14 convex hulls (3745 kg). Bullet: 0.127 ms/step mean, 0 pieces fell through, 13/14 at rest after 240 steps. Collision: 85 % ray hit share, capsule sweep stops at the building face |
| survival-combat | `combat_tables.py` | Uses the real game constants. Chapter 1 infected: 3 hits / 4.24 s. Street enemies: 5 hits / 7.34 s. `--check`: 0 violations |
| psychological-audio | `audio_audit.py` | 83 files, 0 missing references, 1 unreferenced file. Defects found: see section 9 |
| open-world-streaming | `layout_budget.py` | Northgate draw-distance budget: share that can be unloaded is 0.0 at every preset |
| game-performance-audit | `summarize_session.py`, `scene_bench.py` | Per-tag hitch analysis. Refuses to compare incomparable sessions (exit 2, tested) |
| narrative-continuity | `canon_lint.py` | Rules R1–R5. Live content: 41 items, 0 errors. Planted fixture: exit 1, R1/R2/R3/R5 caught |
| automated-game-qa | `qa_suite.py`, `image_diff.py`, `validate_skills.py` | Identical stills: diff 0, SSIM 1.0, pass. Daniel refit: 9.5 % changed, SSIM 0.935, exit 1 with heatmap. Skills: 19/19 valid |

A* measurements from `crowd_bench.py`, run on the real Northgate layout (grid 160×392 at 0.5 m, 33 % walkable,
95 obstacles):

| Agents | Perception (ms/tick) | A* mean / max (ms) | Burst of one path per agent (ms) | Frames to serve the burst at budget |
|---|---|---|---|---|
| 22 | 0.009 | 5.1 / 28.9 | 77 | 15 |
| 100 | 0.044 | 4.0 / 21.7 | 281 | 71 |
| 400 | 0.118 | 2.8 / 16.9 | 781 | 278 |

Performance figures are llvmpipe CPU numbers from this container. They are not GPU or console figures, and no FPS
target is claimed.

## 5. Third-party skills installed: EL4CTEO `AI_SKILL-blender-skills`

- **Source:** github.com/quanpan302/AI_SKILL-blender-skills, commit `9e7e04a` (2026-11-17).
- **Licence:** MIT; the licence file is copied into each skill.
- **Installed:** 5 of the 28 upstream skills. They are unmodified, and each has a `VENDORED.md` (source, licence,
  upstream target Blender 5.2+, project rules take precedence).
- **Security review:** no network calls, telemetry, subprocess or eval patterns in the vendored scripts. The scripts
  run inside bpy only.

| Skill | Blender 5.1.2 | Panda3D | Functional test |
|---|---|---|---|
| blender-core | Works | n/a | `env_report.py`: version, engines, add-ons, Rigify available, units, colour management |
| blender-game-optimization | Works | Output imports | `mesh_stats.py`: tris, verts, draw calls, textures. `make_lods.py`: LOD0–3 (12/6/2/2 tris on boxes) |
| blender-asset-qa | Works | n/a | `qa_check.py` correctly failed the sandbox block. It found 3 missing relative texture paths, 100 % UV overlap and back-to-back faces |
| blender-character-rigging | Works | Game skeleton exports | `rigify_build.py`: metarig → 222-bone rig, 35 deform bones, `GAME_rig` with 36 bones. `rig_check` passes with 1 constraint warning. A face metarig reaches 706 bones / 160 deform, which is over the project budget |
| blender-facial-shapekeys | Works | Morphs load (see facial-performance) | `shapekeys.py`: 15 visemes and 52 ARKit keys created |

**Limitation:** upstream targets Blender 5.2+. Only the paths above were tested on 5.1.2; other options are
**not verified**.

## 6. External tools reviewed

| Tool | Licence / cost | Decision | Evidence and reason |
|---|---|---|---|
| **Rigify** | GPL, bundled with Blender, free | **In use** | Builds, generates and exports a 35-deform-joint game skeleton that plays in Panda3D (sandbox `rigify_game_rig`, `rig_audit_rigify`) |
| **Poly Haven** | CC0, free | **In use** | `api.polyhaven.com` and `dl.polyhaven.org` reachable. Two 1k PBR sets (diffuse, normal, rough, AO) downloaded and applied (sandbox) |
| **3D AI Studio MCP** | Paid credits (owner account) | **Connected, already in use** | `list_available_models` answers (Prism, P1/P2, Hunyuan, Meshy, image, sound and speech tools). It produced the earlier head scans, street-infected faces and voice lines. No new generations were made for this task |
| **Cell Fracture** | GPL, free | **Not installable here; replaced** | Not among the add-ons bundled with bpy 5.1.2, and `extensions.blender.org` is blocked by the network policy. Replaced by the project's own `voronoi_fracture.py` (bmesh bisect, convex pieces), tested |
| **blender-mcp** (ahujasid) | GPL-3 / MIT, free | **Reviewed, not installed** | Its add-on registers and unregisters cleanly in bpy 5.1.2 (bl_info 2.1). Rejected for this environment: it needs a GUI Blender socket server; it runs unauthenticated arbitrary Python from the socket; it has telemetry needing consent; it makes `requests` network calls. Useful only on a desktop machine with the owner's consent |
| **higgsfield_bridge MCP** | Account-based | **Not usable here** | `get_host_status` reports every host disconnected. It needs desktop Blender with its plugin |
| **BlenderGIS** | GPL-3, free | **Reviewed, not adopted** | Enables in 5.1.2 via `addon_utils` (8 import operators). Not adopted: it imports real-world geodata, which conflicts with the canon (no real places); its data hosts are blocked; its FreeImage download fails |
| **city3d-skill** | MIT code; OSM data under ODbL | **Reviewed, not adopted** | It builds *real* cities from OpenStreetMap, which conflicts with the canon (no real places) and adds ODbL share-alike duties. `procedural-apocalypse` covers the fictional city instead |
| **cc-blender-skill** (RobLe3) | MIT, free | **Reviewed, not adopted** | It is designed around a live MCP backend (Blender GUI plus socket). Its image-to-mesh skills target product and mascot modelling. Nothing it offers is missing for headless game assets; the useful patterns are covered by the vendored EL4CTEO scripts |
| **awesome-gamedev-agent-skills** | Apache-2.0, free | **Reviewed, not adopted** | A catalogue for Godot, Unity, Unreal, Ebitengine and web engines, plus genre notes. No Panda3D content. The project skills are grounded in the real engine instead |
| **HumGen3D** | Paid add-on | **Not verified** | humgen3d.com refused by the network policy. Not bought |
| **Cascadeur** | Freemium desktop app | **Not verified** | cascadeur.com refused by the network policy. It is a GUI app, not usable headless here |
| **Faceit** | Paid add-on | **Not installed** | Paid, and its documentation and store hosts are blocked. The free equivalent in use is `blender-facial-shapekeys` (52 ARKit keys) plus the project's joint face units |

Network policy was respected: blocked hosts were reported, not worked around.

## 7. Free vs paid

| Category | Tools |
|---|---|
| Free, in use | Blender/bpy 5.1.2, Rigify, Panda3D 1.10.16 (+ gltf, simplepbr, Bullet), Poly Haven (CC0), EL4CTEO skills (MIT), ffmpeg, the 14 project skills |
| Free, reviewed but not adopted | blender-mcp, BlenderGIS, city3d-skill, cc-blender-skill, awesome-gamedev-agent-skills; Cell Fracture (cannot be installed here) |
| Paid or credit-based | 3D AI Studio (owner's existing account, already in use), HumGen3D, Faceit, Cascadeur Pro tiers, higgsfield. Nothing was purchased |

## 8. Sandbox integration tests (`after-humanity/sandbox/toolchain/`)

The sandbox is isolated: generated files go to `sandbox/toolchain/out/` (git-ignored), and production assets are
only read.

To run the suite:

```bash
python3 sandbox/toolchain/run_all.py
```

First full run: 34/34 PASS. Current suite: 37 steps, after the 3 offline PBR steps were added. Last run, in a container with Poly Haven blocked: 35/37 (section 12).

| Required area | Step(s) | Result |
|---|---|---|
| Blender automation | `procedural_block`, `voronoi_fracture`, `el4_*` | PASS |
| Procedural urban geometry | `procedural_block` | PASS: block, facades and kerb with 3 LODs plus collision boxes |
| PBR materials | `polyhaven_red_brick`, `polyhaven_asphalt`; offline: `pbr_synth_maps`, `pbr_offline_block`, `pbr_offline_import` | Poly Haven: PASS in the first run (4 maps each, applied in Blender, rendered by simplepbr). Blocked by the network in the re-verification container. Offline path: PASS. Synthetic maps load in Panda3D as 3 textures (base colour, metal-roughness, normal with tangents), with no warnings |
| Game-ready export | `procedural_block`, `morph_head`, `rigify_game_rig` | PASS. glb export needs these flags for panda3d-gltf: `export_try_sparse_sk=False`, `export_try_omit_sparse_sk=False`, `export_optimize_animation_size=False` with NLA_TRACKS, and the model cache disabled |
| Panda3D import | `inspect_sandbox`, `inspect_production` | PASS |
| Character rig compatibility | `rigify_game_rig`, `rig_audit_nurse` | PASS |
| Animation playback | `rig_audit_rigify`, `rig_audit_nurse` | PASS. Walk loop seam: 14.7 cm on the Rigify test clip, 7.0 cm on the nurse |
| Facial morph compatibility | `morph_head`, `morph_audit`, `face_units_daniel`, `el4_shapekeys` | PASS: 8/8 sliders move in render |
| LOD generation | `lod_switch`, `el4_make_lods` | PASS: 6/6 distance samples draw the expected LOD (switch points 40 / 90 / 200 m). A false-PASS defect was found and fixed in the re-verification (section 12) |
| Mesh instancing | `instancing` | PASS. 400 hydrants at 1280×720 on llvmpipe: copies 53.7 ms (4000 geoms), instance 46.4 ms, flatten 32.8 ms (458 geoms), hardware instancing 33.7 ms (10 geoms) |
| Collision generation | `bullet_physics` | PASS: box and trimesh build, rays, capsule sweep, debris simulation |
| Performance profiling | `instancing`, `crowd_bench`, `session_summary`, `session_compare_refused` | PASS |
| Content audits | `combat_tables`, `audio_audit`, `canon_lint` (+ fixture), `cinematic_beats`, `layout_budget`, `pacing_audit`, `image_diff_*`, `validate_skills` | PASS. Negative tests exit as expected (1 / 2) |

## 9. Findings from the new tools (reported, not fixed: fixing them is outside this task)

1. **`content/audio/voice/rec_01.ogg` has corrupt samples.** 249 decoded samples reach up to 5391× full scale at
   about t=0, so it is unsafe to play at full volume. 24 more files have overs; 21 files are outside the loudness
   target; the `sfx_monitor_loop` seam jumps 0.156.
2. **Periodic hitch about every 30 s** in the Chapter 2 medium-preset session (81.7, 111.7, 141.8 s …). The cause is
   unknown: profile it before C2-1 performance sign-off.
3. **Groups are no more lethal than one infected.** Invulnerability frames serialise hits, so 2–3 attackers kill no
   faster than one. This is a design decision for Category 2.
4. **Streaming gives no benefit at C2-1 scale.** The district fits inside every preset's draw distance.
5. **A\* is the crowd bottleneck.** Bursts reach 781 ms for 400 agents. Recommend flow fields per player cell before
   larger hordes.
6. The OpeningCinematic has a 6.6 s silence at 13.0 s, at the limit of the dead-air guideline. It is acceptable
   because a visual beat covers it.

## 10. Recommended tools per future category

| Future work | Recommended (free and verified unless noted) |
|---|---|
| City expansion (Category 2+) | `procedural-apocalypse` + Poly Haven CC0, `blender-game-optimization` LODs, `open-world-streaming` budget (streaming becomes worthwhile only past the draw distance), hardware instancing for props (measured fastest) |
| Hordes / AI | `zombie-horde-ai` + `crowd_bench.py`; move to flow fields; Bullet for contact |
| Characters | Rigify game skeleton, `human-biomechanics` audits, `blender-character-rigging`. 3D AI Studio (paid credits) only with owner approval |
| Faces / dialogue | `facial-performance`, `blender-facial-shapekeys`, the existing joint face units. Faceit / HumGen3D only if the owner approves a purchase |
| Destruction | `voronoi_fracture.py` + Bullet convex hulls (`dynamic-destruction`) |
| Combat | `survival-combat` tables with `--check` gating before balance changes |
| Audio | `psychological-audio` audit gate; fix `rec_01` first |
| Cinematics | `cinematic-director` beat sheets plus footage review |
| Narrative | `narrative-continuity` canon lint on every new line or document |
| QA / performance | `automated-game-qa/qa_suite.py` before each commit; `game-performance-audit` for sessions |
| Desktop-only (if the owner works locally) | blender-mcp or higgsfield_bridge with a GUI Blender, with explicit consent. Cascadeur free tier for keyframing. **Not verified** here |

## 11. Limitations

- No GPU: every frame time is llvmpipe CPU rendering. Real GPU performance is **not measured**.
- Headless bpy only: GUI add-ons and MCP socket workflows cannot run here.
- Blocked hosts (extensions.blender.org, humgen3d.com, cascadeur.com, faceit-doc.com, superhivemarket.com,
  docs.panda3d.org, overpass-api.de) prevented verifying those tools. The official documentation links in the
  skills are cited, not fetched.
- The vendored EL4CTEO skills target Blender 5.2+; only the paths listed in section 5 were tested on 5.1.2.

## 12. Re-verification in a fresh container (2026-12-04, second session)

The deliverables above were re-checked in a new, empty cloud container. Packages were installed from
`requirements.txt` at the pinned versions: bpy 5.1.2, Panda3D 1.10.16, panda3d-gltf 1.3.0, simplepbr 0.13.1. Nothing
was upgraded or migrated.

| Check | Result |
|---|---|
| Baseline regression (78 tests; test files byte-identical to `9949c10`) | **78 passed**, 0 failed, 0 skipped, in 182.6 s |
| Full suite (78 + 13 C2-1) | **91 passed** in 233.4 s. Log: `docs/reports/tc_verify_run.txt` |
| Gameplay, characters, narrative and level files touched by the toolchain work (diff against `d90e8a8`) | **0**. `game/`, `content/`, `tests/` and `docs/narrative/` are unchanged |
| Claude Code 2.1.336 discovery (`claude -p`, headless, from `after-humanity/`) | All 19 skills present in the `system/init` skill list. With the 2 new ones: 21 skills, all passing `validate_skills.py` |
| Claude Code invocation | `Skill {"skill": "survival-combat"}` was emitted and answered from the skill's *Reusable scripts* section. Result: `success` |
| Sandbox suite (`run_all.py`, now 37 steps) | **35 / 37 PASS**. Failed: `polyhaven_red_brick` and `polyhaven_asphalt`. This container's network policy refuses `api.polyhaven.com` (proxy 403). It was not bypassed |

### Defects found and fixed (toolchain code only)
1. **False PASS in `lod_switch`.** The test identifies the drawn LOD by comparing pixels. Without textures, LOD0 and
   LOD1 rendered identically at 30 m. The sample recorded `ok: false`, but `scene_bench.py` still exited 0, so the
   step showed PASS.
   - Fix: each level gets a distinct colour scale during the comparison, and `scene_bench.py lod` exits 1 when any
     sample fails.
   - Result: 6/6 samples now draw exactly the expected level.
   - A scan of all step results found no other step that reports `ok: false` while passing.
2. **The PBR test depended on the network.** Three offline steps were added:
   - `pbr_synth_maps`: `sandbox/toolchain/make_synth_pbr.py` writes procedural brick maps in Poly Haven naming.
   - `pbr_offline_block`: Blender Principled material → glb export.
   - `pbr_offline_import`: the model loads in Panda3D with 3 textures (base colour, metal-roughness, and the normal
     map in normal mode), the tangent column present and no warnings.
   - Negative check: the untextured block fails `pbr_offline_import` (exit 1).

### Clothing skills added on request
Both were reviewed before installing. They were copied by hand at pinned commits, unmodified, with LICENSE and
`VENDORED.md`. The `npx` installers were not run.

| Skill | Source / licence | Contents | Verified on bpy 5.1.2 |
|---|---|---|---|
| `blender-clothing` | EL4CTEO/blender-skills `71f20f2`, MIT, free | `garment.py`: shell from a body region, weight transfer, body mask, cloth drape, morph transfer, poke check | **Works.** On the sandbox Rigify mannequin, a torso band produced a shell from 888 region verts, 35 weight groups, the rig armature, a body mask and a 20-frame cloth drape. The poke check ran: 26 of 60 covered verts poke through on this crude mannequin, so use a larger offset on real bodies. `--morphs`: **not verified** |
| `cloth-sim` | arjun988/blender-skills `904f095`, MIT, free | Guidance only: pins, collision, presets, bake targets. Written for a live Blender MCP session | Documentation: loads and validates. No scripts to run. Panda3D needs cloth baked to shape keys or bones, not Alembic or USD caches |

Security: no network, subprocess, eval or exec in either skill. Upstream `blender-clothing` targets Blender 5.3; only
the path above was tested on 5.1.2.

### Recommended for future categories (addition)
- Character outfits (Category 2+ survivors, infected variants): `blender-clothing` for the shell, weights and body
  masks. Bake the drape and use shape keys for morphs. Then run `human-biomechanics` stress poses and the
  `blender-asset-qa` checks.
