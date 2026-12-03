# Asset sources and licenses

Everything in this project is either original work created for AFTER HUMANITY or appropriately licensed.
No assets from other games, films or franchises are used.

| Asset group | Source | License / terms |
|---|---|---|
| Level architecture, 51 procedural props (beds, doors, generator, lockers, signage, decals...) | Built procedurally in Blender by `tools/blender/build_level.py` | Original (project) |
| Generated textures (signs, documents, keycard, child's drawing, x-ray, decals) | Rendered with Pillow in `build_level.py` | Original (project) |
| PBR surface textures (linoleum, tiles, plaster, concrete, metal, rust, debris...) | [Poly Haven](https://polyhaven.com) via `tools/assets/fetch_polyhaven.py` | **CC0 1.0** (public domain) |
| 41 furniture/prop models (bed frame, wheelchair, desks, chairs, fluorescent fixtures, pipes...) | Poly Haven, optimised by `tools/assets/optimize_props.py` | **CC0 1.0** |
| Characters: Miriam Okafor, Daniel Kane — **identity** (face shape, silhouette, clothing, albedo) | **3D AI Studio** (Nano Banana 2.1 concept → Hunyuan 3.6 image-to-3D) | Generated on the user's 3D AI Studio account (paid plan); outputs owned by the account holder per 3D AI Studio terms |
| Characters — **anatomy and rig** since Category 1.1: base mesh hm08 (topology, UVs, eyelids, lips, mouth interior, hands), default skeleton + skin weights, 59 face pose units, macro shape targets, high-poly eye proxy (placement only) | **MakeHuman** assets, fetched by `tools/assets/fetch_makehuman.py` from the MakeHuman repository / PyPI wheel (asset data only; no MakeHuman code is run or shipped) | **CC0 1.0** (MakeHuman `LICENSE.md`, section C: assets incl. base mesh, targets, proxies, poses/expressions) |
| Characters — **Category 1.2 head scans** (identity, skin colour, face normals): head-and-shoulders portraits made from each character's own concept image, then image-to-3D (8K PBR), baked onto the MakeHuman heads | **3D AI Studio** (Nano Banana 2.1 image edit → Hunyuan 3.6 image-to-3D) | Generated on the user's 3D AI Studio account; outputs owned by the account holder per 3D AI Studio terms. Raw scans cached in `content/_cache/3dai/d03/` (git-ignored) |
| Category 1.2 hair cards + strand atlas, eyebrow cards, eyelashes, tear line, eye maps (iris/sclera), skin pores/wrinkles, cloth weave/fold/seam maps, nails, vertex AO | Procedural (`tools/blender/human/d03.py`, `strands.py`, `detail.py`) | Original (project) |
| MediaPipe Face Landmarker model (`face_landmarker.task`) — landmark alignment of scan ↔ head | Google MediaPipe | Apache-2.0 — **tool only**, used offline in `headscan.py`, not shipped (`tools/_models/` is git-ignored) |
| Eyeballs + iris/sclera textures, teeth, gums, hair shell, lip-sync/face presets | Procedural (`tools/blender/human/parts.py`, `build_human.py`, `game/characters/face.py`) | Original (project) |
| Voice lines (28) | **3D AI Studio** *Voice Expressive* (built-in voices Liam, Matilda, Chris, River) | 3D AI Studio: "cleared for commercial use" |
| Sound effects & ambiences (22 sets) | **3D AI Studio** *Sound Effects* | 3D AI Studio: "cleared for commercial use" |
| Recorder voice treatment, mixing | ffmpeg filters in `tools/audio/build_audio.py` | Original processing |
| Fonts: Inter | `content/fonts/Inter-*.otf` | SIL Open Font License 1.1 (`LICENSE-Inter.txt`) |
| Fonts: DejaVu Serif / Sans Mono | `content/fonts/DejaVu*.ttf` | Bitstream Vera / DejaVu license (`LICENSE-DejaVu.txt`) |
| Engine/runtime | Panda3D (BSD-3), panda3d-simplepbr (BSD-3), panda3d-gltf (BSD-3), Bullet (zlib) | permissive |
| Content tools | Blender 5.1 `bpy` (GPL — tool only, not shipped), espeak-ng (GPL — tool only), ffmpeg (LGPL/GPL — tool only), OpenCV / SciPy (BSD — tool only) | used offline in the pipeline |

Raw downloads are cached in `content/_cache/` (git-ignored); only optimised, game-ready files are committed.
Source URLs for every generated audio file are recorded in `tools/audio/audio_sources.tsv`.
