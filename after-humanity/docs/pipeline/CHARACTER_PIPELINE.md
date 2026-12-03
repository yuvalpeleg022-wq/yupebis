# Character production pipeline

## Category 1.2 (current): 8K head scans, detail maps, hair cards, look-at joints

Category 1.2 keeps the Category 1.1 anatomy, rig, face units, clips and lip-sync tracks (below) and adds a
higher-resolution identity source for the heads plus the realism layers. Rebuild (after the 1.1 stages):

```
python3 -I tools/blender/human/headscan.py --char daniel        # scan -> head refit + 4K bakes (once per scan)
python3 -I tools/blender/human/detail.py --char daniel          # 4K head albedo/normal + ORM, body maps
python3 -I tools/blender/human/build_human.py --char daniel --stage assemble   # D03 parts, look bones, export
python3 tools/showcase/extract_face_units.py                    # face pose units as seen by Panda3D
```
(Blender scripts run as `xvfb-run -a python3 -I ...` with `bpy` installed as a module.)

1. **headscan** — 3D AI Studio head scan of the same identity (prompts below) → 478 MediaPipe landmarks on
   front renders of the head and the scan, unprojected by ray casts → Umeyama similarity + compact RBF →
   constrained refit of the MakeHuman head to the scan (mean landmark offset 3.1 / 3.5 mm) → Cycles
   selected-to-active bakes at 4096 (diffuse colour, tangent-space normal, roughness), tight + wide cage.
2. **detail** — composites the bakes: misses inpainted, eyeball colour removed from the lid linings, mouth
   interior repainted, scan hair strands removed from the forehead, nape filled with skin tone; face-only scan
   normals + procedural pores and age-scaled wrinkles; ORM (R = SSS mask, G = roughness); body: skin re-toned to
   the new face, fingernails, cloth weave / folds / hem seams, roughness. Settings per character in
   `characters.json` (`skin_age`, `nose_desat`, `nape_clean`, ...).
3. **assemble (D03 parts)** — strand atlas (`strands.py`); hair cards grown from scalp roots inside the
   scan's hair volume in layers (dense / mid / wisp / fly) with root AO, plus a ~30 % LOD set; textured scalp
   cap; brow cards on the scan's brow landmarks; lid-margin lash ribbons skinned to the lids; tear line; eye
   albedo + normal maps; ray-cast vertex AO; unweighted `neck_look` / `head_look` joints for the runtime
   head tracker; tangents and vertex colours exported. **Every exported mesh must carry tangents**:
   simplepbr normalises the tangent attribute, and a mesh without one gets a NaN shading normal (no direct
   light, flat ambient grey). Parts without UVs (teeth, gums, tongue, tear line) therefore get a box
   projection before export (`d03.ensure_box_uvs`); `tests/test_head_tracking.py` checks every part.

Runtime: `game/characters/materials.py` (per-part shader inputs, soft hair pass, hair LOD),
`game/render/shader_patches.py` (SSS, hair, alpha test, specular occlusion, hemispheric ambient, PCF),
`game/characters/head.py` (HeadTracker), `game/characters/face.py` (`_secondary`: emotional motion).
`AH_LOOK=d02` renders exactly as Category 1.1 (used for BEFORE captures).

**3D AI Studio prompts (Category 1.2 head portraits, Nano Banana 2.1 image edit of each concept image, 3:4, 2K):**

Daniel:
> Use the man in this reference image as the identity. Create a photorealistic studio head-and-shoulders portrait photograph of this exact same man: same face shape, same nose, same eyes and eyebrows, same short slightly messy dark brown hair, same three-day stubble, age 38. He is exhausted and frightened: dark circles and slight puffiness under the eyes, pale tired skin, a small healing surgical scar near his left temple. Strict straight-on front view, head perfectly level and centered, looking directly into the camera, neutral relaxed expression, mouth closed, eyes open. The whole head including the top of the hair, both ears and the neck down to the collarbones is visible; he wears a worn pale-green hospital gown with a simple round neckline. Soft, even, flat diffuse lighting from all sides, no harsh shadows, no rim light, no specular hotspots, plain neutral mid-grey background. 85mm lens, f/8, tack-sharp focus, very high resolution natural skin detail with visible pores, fine wrinkles, natural skin colour variation and redness, individual stubble hairs and individual eyebrow hairs, no makeup, no retouching, no stylisation.

Okafor:
> Use the woman in this reference image as the identity. Create a photorealistic studio head-and-shoulders portrait photograph of this exact same woman: same gaunt face shape, same nose, same eyes and eyebrows, same short tangled dark hair, early forties. She is a real human hospital nurse who is sick with an infection, not a monster: sickly pale ashen skin with a faint grey undertone, subtle dark bluish veins faintly visible under the skin of the neck and temples, bloodshot watery eyes, reddened eyelids, dried tear stains on the cheeks, cracked dry lips, sweat sheen. Strict straight-on front view, head perfectly level and centered, looking directly into the camera, neutral exhausted expression, mouth closed, eyes open. The whole head including the top of the hair, both ears and the neck down to the collarbones is visible; she wears stained light-blue medical scrubs with a V-neck. Soft, even, flat diffuse lighting from all sides, no harsh shadows, no rim light, no specular hotspots, plain neutral mid-grey background. 85mm lens, f/8, tack-sharp focus, very high resolution natural skin detail with visible pores, fine wrinkles, natural skin colour variation, individual eyebrow hairs and individual strands of hair, no makeup, no retouching, no stylisation.

Then **Hunyuan 3.6** image-to-3D on the chosen portrait with default settings (8K PBR; the scans have
1.21 M / 1.34 M vertices). Results are in the 3D AI Studio dashboard as `AH_d03_daniel_head_8k` and
`AH_d03_okafor_head_8k`.

## Category 1.1: AI identity on CC0 MakeHuman anatomy

The Category 1 meshes were single fused AI scans: painted eyes, sealed mouth, mitten hands, torn hair
blades. They are kept as the **identity source** only; anatomy, topology and rig now come from the CC0
MakeHuman base mesh. One command per character rebuilds everything (≈ 1 min):

```
python3 tools/assets/fetch_makehuman.py                         # CC0 MakeHuman asset data -> content/_cache/makehuman
python3 -I tools/blender/human/build_human.py --char okafor --stage all
python3 -I tools/blender/human/build_human.py --char daniel --stage all
python3 tools/showcase/extract_face_units.py                    # face pose units as seen by Panda3D
python3 tools/lipsync/lipsync.py --all                          # viseme tracks (fine set + legacy channels)
```

Stages (`tools/blender/human/build_human.py`, settings in `characters.json`):

1. **align** — orthographic albedo/solid renders of the AI mesh and the shaped MakeHuman base; 13 face
   landmarks (iris centres, eye corners, subnasale, mouth corners, lips, nose tip, chin) measured on a
   5 mm grid (`media/screenshots/d02_build/*_grid*`) and stored in `characters.json`.
2. **fit** — macro shape targets (gender/age/muscle/weight/proportions, plus an eye-opening target);
   skeleton-driven fit (torso: translation along the AI torso centre line; limbs: rotation + clamped
   stretch onto the AI landmarks); head: least-squares affine on the 13 landmarks + Wendland-RBF residual
   (bounded, no extrapolation); surface fit: rays along normals to the AI surface, hair/skin classified from
   the AI albedo (scalp snaps to the hair surface minus hair thickness), eyelids / lips / nose wings / mouth
   interior / hands / ears excluded and filled harmonically by a constrained Laplacian solve
   (`min Σ w|F−D|² + λ Σ|Fi−Fj|²`); folded faces are relaxed (and, if stubborn, reverted) until < 12 remain.
3. **bake** — AI albedo baked onto the MakeHuman UVs with Cycles (selected-to-active, tight + wide pass);
   a dedicated 2048² head texture (head UV islands repacked) + 2048² body texture; misses inpainted;
   eyelid islands repainted with the periorbital tone, mouth interior dark red, hands from forearm skin,
   push-pull padding so mip levels never bleed black into small islands.
4. **assemble** — eyeballs (seated against the lids by ray casting), 32 individual teeth on a dental arch,
   gums, tongue (MakeHuman helper), hair shell (AI hair cards thickened → voxel remesh → smoothed → hair
   albedo baked); game rig = Category 1 body bone names (so the animation library and game code are
   unchanged) + 35 MakeHuman face bones (88 deforming joints ≤ simplepbr's 100); CC0 skin weights, 4
   influences; finger rolls from each finger's flexion plane; IK/FK animator controls in the source
   `.blend` (`content/characters/<c>/source/<c>_rig.blend`, IK constraints at influence 0); body clips from
   `tools/blender/anim_library.py`; single-sided materials; export `<c>.glb` / `<c>_game.glb` (identical,
   no morph targets → GPU skinning) + offline `_faceunits.glb` (one 2-frame clip per pose unit).

Result: 39.2k triangles per character (body 26.8k; hair ≤ 5k; eyes, teeth, gums and tongue the rest),
90 joints in Panda3D, 2 × 2048² skin textures + eye and hair textures.
QA renders: `media/screenshots/d02_build/`, `media/screenshots/d02_blender_validation.jpg`.

The Category 1 pipeline below is kept for history.

---

## Category 1 (superseded)

Status: **working and used for both Chapter 1 characters** (Miriam Okafor — infected nurse; Dr. Daniel Kane).
Every step is scripted and reproducible; every automatic step is reported so an artist can inspect and correct it.

```
concept image (3D AI Studio, Nano Banana 2.1, A-pose turnaround prompt)
   -> image-to-3D (3D AI Studio, Hunyuan 3.6, 80k faces, 2K PBR)
   -> tools/blender/rig_character.py   (Blender 5.1, headless)
        normalise (single mesh, +Y forward, feet z=0, real height)
        decimate to a real-time budget (24-26k tris)
        landmarks from dense surface sampling (front/side silhouettes)
        humanoid armature: root, pelvis, spine x3, neck, head, jaw, eyes,
                           clavicles, arms, 5 x 3-bone finger chains per hand,
                           thigh/calf/foot/ball per leg; consistent bone rolls
        skinning: bone heat on a voxel-remeshed watertight proxy, transferred
                  to the render mesh, 8 smoothing passes, max 4 influences
        facial shape keys (12): mouth_open/wide/round, lips_press, lip_lower_tuck,
                  mouth_frown, blink_l/r, brow_inner_up_l/r, brow_down_l/r
        animation clips (tools/blender/anim_library.py), analytic 2-bone IK
        export: <name>.glb (with morphs) + <name>_game.glb (no morphs, GPU skinning)
   -> tools/blender/render_pose_sheet.py  (visual QA contact sheet)
   -> game: game/ai/infected.py (Actor, crossfades, speed-synced playback, jaw lip-sync)
```

## 3D AI Studio generation (actual prompts used)

**Okafor (infected nurse) — concept image** (Nano Banana 2.1, 3:4, 1K):
> Full-body character turnaround reference, front view, single person standing in a relaxed A-pose with arms angled 30 degrees away from the body, palms facing inward, feet shoulder-width apart, centered, entire body visible from head to bare feet. A woman in her early forties, a hospital nurse who has been infected by a disease: pale grey-ashen skin with dark branching veins on the neck and forearms, bloodshot eyes, dark tear stains, short tangled dark hair, gaunt realistic face, realistic human proportions. She wears torn, stained light-blue medical scrubs with dried blood and grime, an ID badge clip on the chest, barefoot. Photorealistic, neutral flat grey studio background, soft even diffuse lighting, no shadows on background, no text, no props, game character reference sheet style, sharp focus.

**Daniel Kane — concept image**:
> Full-body character turnaround reference, front view, single man standing in a relaxed A-pose … Dr. Daniel Kane, a 38-year-old male scientist recovering in a hospital: lean athletic build, realistic human proportions, short dark brown hair slightly messy, three-day stubble, tired intelligent face with dark circles under the eyes, a healing surgical scar near the left temple, a hospital ID wristband. He wears a worn pale-green hospital patient gown over grey drawstring hospital trousers, bare feet. Photorealistic, neutral flat grey studio background …

**Image-to-3D:** Hunyuan 3.6, `face_count=80000`, `texture_resolution=2k`, `pbr=true` (strongest model for realistic people). Results are in the "AFTER HUMANITY" project of the 3D AI Studio dashboard.

### Prompt template for future characters
```
Full-body character turnaround reference, front view, single <person> standing in a relaxed A-pose with
arms angled 30 degrees away from the body, palms facing inward, feet shoulder-width apart, centered,
entire body visible from head to feet. <age, build, face, hair, distinguishing marks>. <clothing, wear,
dirt>. Photorealistic, neutral flat grey studio background, soft even diffuse lighting, no shadows on
background, no text, no props, game character reference sheet style, sharp focus.
```
Rules: A-pose with a visible gap between arms and torso (landmark detection needs it); bare or simple feet;
no held props; separated fingers if the hands matter (see limitations).

## Import requirements / asset specification

| Spec | Value |
|---|---|
| Format | glTF 2.0 binary, Y-up on disk (Z-up in Blender/Panda3D), metres |
| Orientation | facing +Y in the game (the tool rotates generated meshes that face −Y) |
| Triangles | 20–26k for hero characters (llvmpipe target); 40–60k is fine on a real GPU |
| Textures | base colour 1–2K sRGB, normal (OpenGL), metallic-roughness; JPEG in GLB |
| Skeleton | names as above (UE-like), max 4 weights/vertex |
| Clips | in-place; locomotion clips carry `speed` metadata so the game syncs play-rate to velocity |

## Animation (tools/blender/anim_library.py)

Clips are authored from **pose parameters** evaluated per frame: pelvis offset/rotation, spine/neck/head bends,
leg IK targets (ankle position, foot pitch, knee pole), arm IK targets (wrist in chest space, elbow pole,
hand aim) and finger curl. Legs and arms are solved with an analytic two-bone IK and keyed as FK.

- **Locomotion** (`gait()`): stance/swing phases per foot, heel-strike → flat → heel-rise pivoting on the ball,
  swing arc with lift, pelvis bob/sway/yaw, spine counter-rotation, arms swinging opposite to legs, elbows
  flexing more on the forward swing. Alternating legs (left/right phase offset 0.5).
- **Foot planting:** stance feet travel backwards at exactly the clip's locomotion speed; the game moves the
  root at that speed and scales play-rate by actual/clip speed → feet stay planted in world space.
- **Root motion:** clips are in place by design (AI-driven velocity). The attack lunge displaces the pelvis
  inside the clip and the AI adds the matching forward slide during the lunge window.
- **Okafor clips:** idle (breathing, involuntary twitch), walk (shamble, limp), run (lurching), attack (wind-up →
  lunge-claw, hit frame 0.52 s), stagger, kneel_weep (hands over face, sob shudders, rocking), kneel_rise
  (hands drop → half-kneel → stand), turn (stepping in place), clutch_head (lucid flicker), search.
- **Daniel clips:** idle, walk, fp_examine_hands (first-person hands rise, palms turn, tremor).

## Inspection results (honest)

- Bone heat fails on the decimated AI meshes directly (non-manifold); the voxel-proxy transfer fixes it
  (Okafor: 16 proxy vertices unweighted, 63 render vertices on the nearest-bone fallback). If heat still
  fails on the proxy, the tool retries with coarser voxels (Daniel: 1st proxy failed completely, 2nd at
  14.3 mm succeeded with 0 unweighted; 3 render vertices on fallback). All attempts are in `rig_report.json`.
- glTF import splits vertices at UV seams; left split, seam duplicates received different smoothed weights
  and cracked open around the eyes/forehead when the head moved (seen in the first facial test render).
  Fixed by welding duplicates before skinning (Okafor 4,164, Daniel 4,276 welded); verified in the re-render.
- Extreme arm raises (hands to face) initially tore the armpit; fixed by multi-ring weight smoothing.
  Verified on contact sheets: `media/screenshots/rig_qa_okafor_*.png`.
- **Fingers:** five 3-bone chains exist per hand, but the generated hands are fused mitten-like meshes, so
  independent finger articulation deforms as a group, and curling fingers independently tore the mesh at
  first-person distance (detached fingertip fragments in the opening cinematic). Mitigation in this build:
  first-person clips keep fingers together with small curl values. Production fix: retopologise hands (3D AI Studio
  *Smart Low Poly* quad mode or manual) and re-skin.
- **Faces:** generated meshes have no eyeballs, eyelid loops, teeth or tongue. Blinks and visemes are
  surface shape keys; eye direction cannot rotate independently. Production fix: a facial template mesh
  (separate eyes/teeth/tongue, lid loops) wrapped to the generated head.
- These assets are **development-quality**, not final. They are not primitive placeholders, but they need an
  artist pass before shipping.
