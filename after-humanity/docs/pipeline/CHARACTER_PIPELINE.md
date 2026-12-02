# Character production pipeline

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
