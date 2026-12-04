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
| **Chapter 2 (Northgate):** district geometry — 182 buildings, streets, kerbs, terrace, exit kiosk and stairwell, checkpoint, fences, street furniture | Built procedurally in Blender by `tools/blender/city/build_city.py` from the master plan (`tools/city/northgate_plan.py`) | Original (project) |
| Chapter 2 PBR surfaces (29: asphalt, pavers, brick, plaster, cladding, shutters, gravel, debris...), 19 street props (road barrier, hydrant, chain-link fence, poles, bins, payphone, flood lights, barrels, crates...), 2 overcast HDRIs (sky) | [Poly Haven](https://polyhaven.com), list in `tools/assets/polyhaven_city_manifest.json`; LOD copies in `content/props/lod/` (`tools/assets/make_lods.py`) | **CC0 1.0** |
| Chapter 2 texture atlases: facade window atlases, window interiors, shop signs, road markings, decals, quarantine notices, posters, graffiti, smoke sprites, skyline tower | Generated with Pillow/numpy by `tools/city/city_textures.py` from the CC0 maps above; all text fictional | Original (project), derived from CC0 |
| Chapter 2 vehicles (sedan, hatchback, van, police car, ambulance, military truck, bus) | **3D AI Studio** Prism 3.1 text-to-3D, generated for this project; decimated and re-scaled by `tools/assets/optimize_vehicles.py` | Generated on the user's 3D AI Studio account; outputs owned by the account holder per 3D AI Studio terms |
| Chapter 2 street infected (4 variants + LOD copies) | Derived from the project's own CC0-MakeHuman-based characters (blended body/rig, re-painted clothing, grime and blood) by `tools/blender/human/street_infected.py` | Original (project), derived from CC0 + the project's own character assets |
| Chapter 2 street infected — **faces** (one identity per variant: albedo, normal, ORM baked onto the shared head UVs) | **3D AI Studio** (Nano Banana 2.1 portraits of fictional infected civilians → Hunyuan 3.6 image-to-3D), aligned and baked by `tools/blender/human/street_heads.py` | Generated on the user's 3D AI Studio account; outputs owned by the account holder per 3D AI Studio terms. Raw scans and portraits cached in `content/_cache/3dai/c2/` (git-ignored) |
| Chapter 2 voice lines (6 + 2 alternates) and sound effects/ambiences (13) | **3D AI Studio** *Voice Expressive* / *Sound Effects*; URLs in `tools/audio/audio_sources.tsv` | 3D AI Studio: "cleared for commercial use" |
| Chapter 2 smoke/fire sprites at runtime | Procedural value noise in `game/world/city_runtime.py` | Original (project) |
| Engine/runtime | Panda3D (BSD-3), panda3d-simplepbr (BSD-3), panda3d-gltf (BSD-3), Bullet (zlib) | permissive |
| Content tools | Blender 5.1 `bpy` (GPL — tool only, not shipped), espeak-ng (GPL — tool only), ffmpeg (LGPL/GPL — tool only), OpenCV / SciPy (BSD — tool only) | used offline in the pipeline |

Raw downloads are cached in `content/_cache/` (git-ignored); only optimised, game-ready files are committed.
Source URLs for every generated audio file are recorded in `tools/audio/audio_sources.tsv`.
