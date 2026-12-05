# Protagonist garments: v1 defect root cause and the v2 rebuild

Status: v2 jacket and jeans built and rigged. Awaiting visual review (DIRECTIVE 01.2 gate). v1 is preserved in
`backup/protagonist_v1_reviewed_0112/` and `build/protagonist/outfit_v1.blend`.

## 1. What was wrong with v1 (measured, not guessed)

Visible symptom: jagged, saw-tooth edges at the jacket neck, collar and front opening. The front also looked "chewed",
and the chest looked like a body suit.

Cause, measured with `tools/qa/garment_edges.py` and `/tmp/.../jagcmp.py` (same metric for both versions):

| | v1 jacket | v1 jeans | v2 jacket | v2 jeans |
|---|---|---|---|---|
| open boundary loops | 7 (3 are stray holes) | 3 | 3 | 3 |
| edge jaggedness, p90 of the 2nd difference along each loop (mm) | 15.0 – 17.7 | 6.0 – 12.2 | 3.3 – 6.4 * | 1.3 – 2.3 |

\* The v2 jacket's numbers include the true 90° corners where the collar meets the zipper tape; the curves are smooth.

1. **The garments were the body's 9 mm voxel proxy, cut per vertex.** A region was chosen vertex by vertex from bone
   labels, so every open edge followed the voxel grid. Boundary length was 2.6–4.8× the smoothed curve, with steps up
   to 68 mm. Smoothing the boundary afterwards only moved that ratio from 3.0 to 2.6, because the step is in the topology.
2. **There was no construction.** The "collar" was the cut itself; there was no collar, waistband, band or tape geometry.
3. **An offset shell cannot fold.** The garment was the skin pushed out along its normals, so it printed every muscle
   and nipple and carried no folds.

## 2. v2 method (`tools/protagonist/garments_v2.py`, Blender 5.1.2 built-ins only)

| Step | What | Blender built-in used (verified in `docs/evidence/tools/blender_builtin_tools.json`) |
|---|---|---|
| ease shell | voxel remesh of the body, per-region ease, Taubin low-pass | voxel remesh |
| **level-set cuts** | every opening is the zero set of a smooth analytic field (planes; neck = plane ∩ cylinder via soft-min); edges split at the exact crossing, the removed piece chosen by a seed point | bmesh `edge_split` / `face_split` |
| membrane fit | Laplacian shrink onto a low-pass **collision proxy** (2–3 cm voxel closing + Taubin: spans clefts, ignores nipples/abs) with a per-region minimum clearance; boundary verts re-projected onto their cut curve every round | BVH |
| retopology | all-quad QuadriFlow, boundary preserved; boundary loops then relaxed along themselves and snapped back onto the analytic curve | QuadriFlow |
| **cloth drape** | Blender cloth (gravity, body + shoe collision, self-collision). Pinned where a real garment is held: collar, yoke, rib bands, waistband, hem ring. Cloth "growth" adds real ease to sleeves (7%) and shins (3%), so folds form physically. | Cloth |
| construction | stand collar (6 rows, leaning in at the base); rib hem and cuff bands (gathered 4 mm, 3D AI Studio rib-knit PBR); zipper tape; 256 interlocking metal teeth with slider, bridge and pull; topstitch thread geometry on shoulder, armhole, side, band, collar and zipper seams. Jeans: proud waistband, 5 belt loops, front scoop pockets, coin pocket, J-fly, centre-front and centre-back seams, yoke, back pockets, felled inseam, hem. All double-stitched in copper thread, with 6 rivets and a shank button. | bmesh |
| thickness | Solidify with rim: the shell outside, a lining (jacket) or inside-denim (jeans) material on the inner surface | Solidify |
| weights | data transfer from the skinned body (nearest-face interpolated), smoothed over the garment's own edges, limited to 4 influences and normalised | Data Transfer |
| body mask | skin hidden exactly where the v2 cut fields say it is covered, 2 cm inside every opening (no hole at cuffs and collar, no skin poke-through in motion) | Mask |

The v1 shirt is not visible under the zipped jacket and was the remaining poke-through source, so it was removed from the
zipped build. The v1 shoes and socks are kept.

## 3. Known remaining garment defects (honest list)

- The jeans hem pins a 3 cm ring above the shoe collar. Real jeans "break" on the shoe; ours stops just above it.
- A faint pectoral contour remains visible through the jacket under raking light.
- The folds come from one rest-pose drape (gravity + ease). In motion, the cloth follows the skin weights; it is not
  simulated per frame. No runtime cloth in Panda3D.
- Pocket openings are stitch lines on a continuous surface. There is no actual pocket bag or opening depth.
- Workbench QA shading only. In-engine BEFORE/AFTER images are the reference for the review.

## 4. Frame-by-frame intersection check in motion (`tools/qa/clip_intersections.py`, every frame of every clip)

Two measures, each with a 1.5 mm tolerance:
- **A**: garment outer shell more than 1.5 mm inside *visible* skin (collar into neck, cuff into wrist, hand into hip).
- **B**: jeans more than 1.5 mm outside the jacket, measured above the hem.

Penetration into masked (hidden) skin cannot be seen, so it is not counted.

| Clip | A worst (mm) | A worst, before fixes | B worst (mm) |
|---|---|---|---|
| Idle | 8.9 (fingertips on jeans) | 22.6 | 11.0 |
| Walk | 0.0 | 23.5 | 10.3 |
| Run | 17.1 (left cuff) | 25.3 | 8.5 |
| CrouchIdle | 15.4 (left cuff) | 24.6 | 7.9 |
| CrouchWalk | 3.4 | 18.5 | 11.0 |
| LookBack | 18.0 (right hand into hip during the turn) | 22.2 | 11.2 |
| OpenDoor | 2.0 | 19.8 | 11.3 |
| PickUp | 3.3 | 27.2 | 10.1 |
| CurtainPull | 3.5 | 27.2 | 11.4 |
| HoldPhone | 0.0 | 17.8 | 11.0 |
| FearStartle | 14.0 (left cuff) | 27.2 | 9.0 |

The "before fixes" column is the first correct run of the checker on the v2 garments.

Fixes applied:
- Arm pull-in reduced from 25° to 19.5°. The v1 angle drove the hands into v2's looser garments.
- No inward hand twist.
- Jacket hand and finger weights moved onto the distal forearm, so the cuff follows the forearm.
- Relaxed finger cascade.
- LookBack arm clearance.

Still failing (open defects):
- **Left cuff (Run, CrouchIdle, FearStartle):** the rim pinches into the wrist by 14–17 mm at full elbow flexion. Three vertices on the cuff rim are affected.
- **LookBack:** the right hand meets the hip during the torso twist.
- **B in every clip:** the jeans waistband sits up to 11 mm outside the jacket's gathered rib hem band. It is not visible at the shot angles, but is measurable.
