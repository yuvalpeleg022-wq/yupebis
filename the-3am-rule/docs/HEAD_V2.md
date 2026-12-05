# Protagonist head v2 (DIRECTIVE 01.2, item 3)

Built by `tools/protagonist/head_v2.py` (after `garments_v2.py`). The hair atlas comes from `tools/protagonist/make_hair_atlas.py`, which is original and procedural.

## What changed

| Area | v1 (reviewed) | v2 |
|---|---|---|
| Hair | Sculpted clay "helmet" with horn-like clumps up to 4.3 cm proud | Clumps low-passed to a scalp, bounded by the skull. There are 3,000 alpha-tested strand cards (30k tris) with a swept-back groom and glTF alphaMode MASK. The cards are rigid to the head bone. |
| Eyes: corneal reflection | Painted on skin at skin roughness, so there was never a specular highlight | The roughness channel inside both eye openings is set to 0.06 (247 faces, 11k texels, feathered). The eyes now catch a sharp light reflection. |
| Eyes: iris colour | Left iris reddish-brown, right iris olive (texture defect that read as heterochromia) | The left iris colour is transferred from the right one (1,897 texels, per-channel gain 0.99 / 1.20 / 1.06) |

## Remaining head defects (honest list)

- The temple hairline still carries the generated texture's painted, saw-toothed hair paint where the cards stop.
- Eyes are not separate eyeball meshes, so there is no parallax, refraction or eye rotation. They are the painted
  surface of the scanned head with a wet specular.
- Lashes and brows are texture only; there are no lash or brow cards.
- Skin: no subsurface scattering in the engine (simplepbr has none), and no added pore detail normal yet.
- The beard is texture only (stubble paint), with no geometry.
