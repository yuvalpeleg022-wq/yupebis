# Character-polish backlog (carried forward from Category 1)

Directive 05 closed Category 1 and moved its remaining minor visual limitations here. None of them is being
worked on now. Numbers refer to `docs/reports/CATEGORY1_2_REPORT.md`, section 14 and section 15.7.

| # | Item | Source | Likely approach |
|---|---|---|---|
| P1 | Lid drapes over the top of the iris in extreme side gaze; eyeball corner outside the closed lid when blinking in side gaze | 14.13, 15.2 | Corrective lid shapes driven by eye yaw |
| P2 | Extreme eye close-up: dense lash fringe, lid lining flap | 14.14 | Lash card thinning, corrective lid shape |
| P3 | Skin compresses under the jaw in strong head turns | 14.19, 15.3 | Neck corrective shapes or dual-quaternion skinning |
| P4 | Teeth are box crowns; pink gum visible between crowns in the wide snarl | 14.17, 15.4 | Sculpted crown set, gum mask |
| P5 | Okafor's nose reads long and bulbous at some angles | 14.2 | Refit the nose region against a reference |
| P6 | Okafor's hair clumpy in close-up; stray strand across the forehead | 14.3, 14.16 | Finer card atlas, groom pass |
| P7 | Rim light streaks on Daniel's hair | 14.4 | Tune the Kajiya-Kay primary lobe under back light |
| P8 | Hair sorting per object, not per card | 14.5 | Per-card depth sort or OIT on a GPU build |
| P9 | SSS approximation, no transmission | 14.6 | Screen-space SSS on a GPU build |
| P10 | Clothing is part of the body surface | 14.8 | Separate garment meshes |
| P11 | Uncompressed 4096² character textures (estimate ~300 MB each) | 14.9 | BC7/BC5 compression on a GPU build |
| P12 | Lip sync from espeak phonemes, no forced aligner | 14.12 | Forced alignment |
| P13 | Mild specular sheen on the nasal sidewall | 14.15 | Roughness map edit |
| P14 | Lid recolour applied to Okafor only | 15.7 | Same pass for Daniel if his face is shown in close-up |
| P15 | Face shadow sensitivity at grazing key light | 15.5 | Shadow bias / contact-shadow tuning |
| P16 | Character `.blend` files ~70 MB each, no Git LFS | 14.18 | LFS if the owner approves the repository change |
