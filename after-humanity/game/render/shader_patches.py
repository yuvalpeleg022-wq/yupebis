"""Source patches applied to simplepbr's PBR fragment shader before it is compiled.

1. Spotlight falloff: simplepbr uses a 0.001-wide smoothstep at the cone edge,
   which draws the flashlight as a hard disc.  Real torches have a soft penumbra
   and a brighter hot-spot; we replace the edge term accordingly.
2. Image-based lighting: there is no environment map underground, but the
   shader still samples a BRDF LUT and a cube map per pixel.  On software GL
   those fetches are expensive, so the IBL block is removed (indirect light
   comes from the dim ambient fill instead).
"""
from __future__ import annotations

_APPLIED = [False]

OLD_SPOT = ("float shadowSpot = (spotcutoff > SPOTSMOOTH) ? smoothstep(spotcutoff-SPOTSMOOTH, "
            "spotcutoff+SPOTSMOOTH, spotcos) : 1.0;")
NEW_SPOT = ("float spot_inner = spotcutoff + (1.0 - spotcutoff) * 0.55;\n"
            "        float shadowSpot = (spotcutoff > SPOTSMOOTH) ? smoothstep(spotcutoff, spot_inner, spotcos)"
            " * (0.62 + 0.38 * smoothstep(spot_inner, 1.0, spotcos)) : 1.0;")


def apply() -> list[str]:
    import simplepbr.shaders as S
    if _APPLIED[0]:
        return []
    done = []
    src = S.shaders["simplepbr.frag"]
    if OLD_SPOT in src:
        src = src.replace(OLD_SPOT, NEW_SPOT)
        done.append("soft_spotlight")
    start = src.find("    // Indirect diffuse + specular (IBL)")
    end = src.find("    // Indirect diffuse (ambient light)")
    if 0 < start < end:
        src = src[:start] + "    // IBL removed (no environment map underground; see shader_patches.py)\n" + src[end:]
        done.append("no_ibl")
    S.shaders["simplepbr.frag"] = src
    _APPLIED[0] = True
    return done
