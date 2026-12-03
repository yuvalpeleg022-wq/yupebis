"""Runtime character materials (Category 1.2).

The glTF assets carry albedo, tangent-space normal and roughness maps (see
tools/blender/human/detail.py).  This module switches on the character terms of
the patched PBR shader (game/render/shader_patches.py) per part:

  body (skin + clothing)  u_sss: wrapped / normal-blurred diffuse (subsurface approximation);
                          the metal-roughness map's red channel masks it to skin
  hair cards, brows, lashes  alpha test, two-sided, Kajiya-Kay strand highlights
  teeth / gums / tongue   vertex-colour cavity occlusion also darkens specular, reduced sky / ground
                          ambient (MOUTH_AMBIENT) inside the lip opening
  eyes                    standard GGX (wet cornea comes from the low roughness)

Every node keeps working when the shader patch is unavailable: the inputs are then unused.
"""
from __future__ import annotations

import os

from panda3d.core import TransparencyAttrib


def legacy_look() -> bool:
    """AH_LOOK=d02 renders exactly as Category 1.1 did (BEFORE captures): no new character shading terms,
    original ambient / shadow filtering, no secondary face motion."""
    return os.environ.get("AH_LOOK", "") == "d02"

# part name (glTF mesh name) -> shader inputs
PARTS = {
    "body": {"u_sss": 1.0, "u_spec_occl": 1.0},
    "fp_arms": {"u_sss": 1.0, "u_spec_occl": 1.0},
    "tongue": {"u_sss": 0.6, "u_spec_occl": 1.0},
    "gums_upper": {"u_sss": 0.6, "u_spec_occl": 1.0},
    "gums_lower": {"u_sss": 0.6, "u_spec_occl": 1.0},
    "teeth_upper": {"u_sss": 0.25, "u_spec_occl": 1.0},
    "teeth_lower": {"u_sss": 0.25, "u_spec_occl": 1.0},
}
# Ambient that still reaches the inside of the mouth through the lip opening.  The vertex colour already darkens
# the parts by depth behind the incisors; this scales the scene's sky / ground ambient on top of it, so the
# front teeth are lit mostly by the scene's direct lights instead of reading as a flat grey plate.
MOUTH_AMBIENT = 0.45
MOUTH_PARTS = {"tongue", "gums_upper", "gums_lower", "teeth_upper", "teeth_lower"}
CARD_PARTS = {           # alpha-tested strand cards: cutoff, strand shading
    "hair_cards": (0.38, 1.0),
    "hair_cards_lod": (0.38, 1.0),
    "brows": (0.40, 1.0),
    "lashes": (0.30, 0.0),
}
WET = {"tearline": {"u_spec_occl": 0.0}}
SOFT_PASS = {"hair_cards", "hair_cards_lod", "brows", "lashes"}
# strand highlight (primary, secondary, jitter) per part; brows are short, dense and seen at grazing angles in
# close-ups, where the full hair highlight turns them into grey sticks
CARD_SPEC = {"brows": (0.008, 0.012, 0.3)}


def apply_character_materials(actor, preset=None, cinematic: bool = False) -> dict:
    """Configure the character's parts; returns {part: inputs} for tests and reports.
    `preset` is a quality preset dict (game.settings.QUALITY_PRESETS) or an int detail tier."""
    if legacy_look():
        return {}
    detail = preset.get("char_detail", 1) if isinstance(preset, dict) else int(1 if preset is None else preset)
    out = {}
    for np_ in actor.find_all_matches("**/+GeomNode"):
        name = np_.get_name()
        if name in PARTS and detail > 0:
            for k, v in PARTS[name].items():
                np_.set_shader_input(k, v)
            out[name] = dict(PARTS[name])
            if name in MOUTH_PARTS:
                hemi = preset.get("hemi", (1.0, 1.0)) if isinstance(preset, dict) else (1.0, 1.0)
                mh = (hemi[0] * MOUTH_AMBIENT, hemi[1] * MOUTH_AMBIENT)
                np_.set_shader_input("u_hemi", mh)
                out[name]["u_hemi"] = mh
        elif name in CARD_PARTS:
            cutoff, strand = CARD_PARTS[name]
            np_.set_shader_input("u_alpha_cutoff", cutoff)
            np_.set_shader_input("u_hair", strand)
            np_.set_shader_input("u_spec_occl", 1.0)      # root AO (vertex colour) also dims the highlights
            if name in CARD_SPEC:
                np_.set_shader_input("u_hair_spec", CARD_SPEC[name])
            np_.set_two_sided(True)
            np_.set_transparency(TransparencyAttrib.M_none, 1)
            np_.set_depth_write(True)
            out[name] = {"u_alpha_cutoff": cutoff, "u_hair": strand}
            if detail > 0 and name in SOFT_PASS and np_.find(name + "_soft").is_empty():
                # second pass: the strand edges below the cutoff, alpha-blended over the opaque core
                # (depth-tested, no depth write) -> soft hair silhouettes instead of hard cut-out blades
                soft = np_.copy_to(np_)
                soft.clear_transform()
                soft.set_name(name + "_soft")
                soft.set_shader_input("u_alpha_cutoff", 0.05, 10)
                soft.set_shader_input("u_alpha_max", cutoff, 10)
                soft.set_transparency(TransparencyAttrib.M_alpha, 10)
                soft.set_depth_write(False, 10)
                soft.set_bin("transparent", 0, 10)
                out[name]["soft_pass"] = True
    lod = actor.find("**/hair_cards_lod")
    if not lod.is_empty():
        lod.hide()                        # swapped in by set_hair_lod() at distance
    return out


def set_hair_lod(actor, far: bool) -> None:
    near_n, far_n = actor.find("**/hair_cards"), actor.find("**/hair_cards_lod")
    if near_n.is_empty() or far_n.is_empty():
        return
    if far:
        near_n.hide()
        far_n.show()
    else:
        far_n.hide()
        near_n.show()
