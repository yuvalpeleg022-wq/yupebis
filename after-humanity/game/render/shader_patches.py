"""Source patches applied to simplepbr's PBR fragment shader before it is compiled.

Category 1 / 1.1
1. Spotlight falloff: simplepbr uses a 0.001-wide smoothstep at the cone edge,
   which draws the flashlight as a hard disc.  Real torches have a soft penumbra
   and a brighter hot-spot; we replace the edge term accordingly.
2. Image-based lighting: there is no environment map underground, but the
   shader still samples a BRDF LUT and a cube map per pixel.  On software GL
   those fetches are expensive, so the IBL block is removed (indirect light
   comes from the dim ambient fill instead).

Category 1.2 (character realism).  Every new term is driven by a uniform whose
default (installed on the scene root by ``install_defaults``) reproduces the
original shading exactly, so level geometry renders as before:

3. ``u_sss``  skin (masked per texel by the metal-roughness map's unused red channel): diffuse lighting uses a per-channel wrapped N.L (red light
   scatters furthest past the terminator) and a normal blended towards the
   smooth vertex normal (light diffuses under the skin, pores only show in the
   specular).  An approximation of subsurface scattering, not a diffusion model.
4. ``u_hair`` hair cards: Kajiya-Kay strand shading with two shifted highlight
   lobes (white primary, tinted secondary) around the strand direction (the
   card's bitangent = texture V axis) and wrapped diffuse.
5. ``u_alpha_cutoff`` alpha test (discard) for hair cards, eyebrows, eyelashes.
6. ``u_spec_occl`` vertex-colour cavity term also occludes specular (mouth
   interior, nostrils, eye sockets), not only diffuse.
7. ``u_hemi`` hemispheric ambient (ground, sky) multiplier by world normal z.
8. ``u_pcf`` percentage-closer filtering of the shadow map: 8 rotated Poisson
   taps + centre, radius in texels.  Lights without a real shadow map (Panda3D
   binds a 1x1 dummy) keep the single tap.
"""
from __future__ import annotations

_APPLIED = [False]
DONE: list[str] = []

OLD_SPOT = ("float shadowSpot = (spotcutoff > SPOTSMOOTH) ? smoothstep(spotcutoff-SPOTSMOOTH, "
            "spotcutoff+SPOTSMOOTH, spotcos) : 1.0;")
NEW_SPOT = ("float spot_inner = spotcutoff + (1.0 - spotcutoff) * 0.55;\n"
            "        float shadowSpot = (spotcutoff > SPOTSMOOTH) ? smoothstep(spotcutoff, spot_inner, spotcos)"
            " * (0.62 + 0.38 * smoothstep(spot_inner, 1.0, spotcos)) : 1.0;")

UNIFORMS_ANCHOR = "uniform vec3 camera_world_position;"
UNIFORMS = """uniform vec3 camera_world_position;
uniform float u_sss;
uniform float u_hair;
uniform vec4 u_hair_lobes;
uniform float u_alpha_cutoff;
uniform float u_spec_occl;
uniform float u_alpha_max;
uniform vec3 u_hair_spec;
uniform vec2 u_hemi;
uniform float u_pcf;
"""

OLD_SHADOW = """    light_space_coords.z -= global_shadow_bias;
#ifdef USE_330
    float shadow = texture(shadowmap, light_space_coords);
#else"""
NEW_SHADOW = """    light_space_coords.z -= global_shadow_bias;
#ifdef USE_330
    float shadow = texture(shadowmap, light_space_coords);
    vec2 sm_size = vec2(textureSize(shadowmap, 0));
    if (u_pcf > 0.0 && sm_size.x > 4.0) {
        float ang = 6.2831853 * fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
        float ca = cos(ang), sa = sin(ang);
        mat2 rot = mat2(ca, sa, -sa, ca);
        vec2 px = vec2(u_pcf) / sm_size;
        vec2 taps[8] = vec2[8](vec2(-0.942, -0.399), vec2(0.946, -0.769), vec2(-0.094, -0.929), vec2(0.345, 0.294),
                               vec2(-0.916, 0.458), vec2(-0.815, -0.879), vec2(-0.383, 0.277), vec2(0.975, 0.756));
        for (int k = 0; k < 8; ++k) {
            shadow += texture(shadowmap, vec3(light_space_coords.xy + rot * taps[k] * px, light_space_coords.z));
        }
        shadow /= 9.0;
    }
#else"""

OLD_BASE = ("    vec4 base_color = p3d_Material.baseColor * v_color * p3d_ColorScale * "
            "(texture2D(p3d_TextureBaseColor, v_texcoord) + p3d_TexAlphaOnly);")
NEW_BASE = OLD_BASE + """
    if (base_color.a < u_alpha_cutoff || base_color.a >= u_alpha_max) {
        discard;
    }
    float spec_occ = mix(1.0, clamp(dot(v_color.rgb, vec3(0.3333)), 0.0, 1.0), u_spec_occl);"""

OLD_N = "    vec3 v = normalize(-v_view_position);\n"
NEW_N = """    vec3 v = normalize(-v_view_position);
    float sss_k = u_sss * metal_rough.r;          // red channel of the roughness map = skin mask
    vec3 n_geo = normalize(v_view_tbn[2]);
    vec3 n_diff = normalize(mix(n, n_geo, 0.65 * sss_k));
    vec3 sss_wrap = vec3(0.30, 0.15, 0.09) * sss_k;   // subtle warm terminator (stronger red reads as a red glow)
"""

OLD_ACC = "        color.rgb += func_params.n_dot_l * lightcol * (diffuse_contrib + spec_contrib) * shadow;"
NEW_ACC = """        if (u_hair > 0.5) {
            // Kajiya-Kay: highlight where the half vector is perpendicular to the strand
            vec3 strand = normalize(v_view_tbn[1]);
            // per-strand highlight shift (strands in the atlas differ slightly in colour) breaks the
            // single uniform band that flat cards would otherwise produce
            float jit = (fract(base_color.g * 197.0 + base_color.r * 61.0) - 0.5) * u_hair_spec.z;
            vec3 t1 = normalize(strand + n * (u_hair_lobes.x + 0.22 * jit));
            vec3 t2 = normalize(strand + n * (u_hair_lobes.y + 0.30 * jit));
            float th1 = dot(t1, h);
            float th2 = dot(t2, h);
            float s1 = pow(sqrt(max(0.0, 1.0 - th1 * th1)), u_hair_lobes.z);
            float s2 = pow(sqrt(max(0.0, 1.0 - th2 * th2)), u_hair_lobes.w);
            float lit = smoothstep(-0.15, 0.35, dot(n, l));
            vec3 hspec = (u_hair_spec.x * s1 + u_hair_spec.y * s2 * clamp(base_color.rgb * 3.0, 0.0, 1.0)) * lit * spec_occ;
            float hdiff = clamp(0.3 + 0.7 * dot(n, l), 0.0, 1.0);
            // plus a share of the regular GGX lobe (broad sheen that ties neighbouring cards together)
            color.rgb += lightcol * (hdiff * diffuse_contrib + hspec
                                     + 0.35 * func_params.n_dot_l * spec_contrib * spec_occ) * shadow;
        } else {
            vec3 ndl_d = clamp((vec3(dot(n_diff, l)) + sss_wrap) / (vec3(1.0) + sss_wrap), 0.0, 1.0);
            color.rgb += lightcol * (ndl_d * diffuse_contrib + func_params.n_dot_l * spec_contrib * spec_occ) * shadow;
        }"""

OLD_AMB = "    color.rgb += (diffuse_color + spec_color) * p3d_LightModel.ambient.rgb * ambient_occlusion;"
NEW_AMB = """    float hemi = mix(u_hemi.x, u_hemi.y, clamp(world_normal.z * 0.5 + 0.5, 0.0, 1.0));
    color.rgb += (diffuse_color + spec_color * spec_occ) * p3d_LightModel.ambient.rgb * ambient_occlusion * hemi;"""

# uniform name -> default value reproducing the original shading
DEFAULTS = {
    "u_sss": 0.0,
    "u_hair": 0.0,
    "u_hair_lobes": (0.10, -0.12, 90.0, 14.0),
    "u_alpha_cutoff": -1.0,
    "u_spec_occl": 0.0,
    "u_alpha_max": 2.0,
    "u_hair_spec": (0.02, 0.03, 0.3),
    "u_hemi": (1.0, 1.0),
    "u_pcf": 0.0,
}


def apply() -> list[str]:
    import simplepbr.shaders as S
    if _APPLIED[0]:
        return list(DONE)
    src = S.shaders["simplepbr.frag"]
    if OLD_SPOT in src:
        src = src.replace(OLD_SPOT, NEW_SPOT)
        DONE.append("soft_spotlight")
    start = src.find("    // Indirect diffuse + specular (IBL)")
    end = src.find("    // Indirect diffuse (ambient light)")
    if 0 < start < end:
        src = src[:start] + "    // IBL removed (no environment map underground; see shader_patches.py)\n" + src[end:]
        DONE.append("no_ibl")
    pieces = [(UNIFORMS_ANCHOR, UNIFORMS, "uniforms"), (OLD_SHADOW, NEW_SHADOW, "pcf"), (OLD_BASE, NEW_BASE, "alpha_test"),
              (OLD_N, NEW_N, "sss_normal"), (OLD_ACC, NEW_ACC, "sss_hair_lighting"), (OLD_AMB, NEW_AMB, "hemi_ambient")]
    if all(src.count(old) == 1 for old, _, _ in pieces):
        for old, new, tag in pieces:
            src = src.replace(old, new)
            DONE.append(tag)
    S.shaders["simplepbr.frag"] = src
    _APPLIED[0] = True
    return list(DONE)


def character_patches_active() -> bool:
    return "sss_hair_lighting" in DONE


def install_defaults(root, preset: dict | None = None) -> None:
    """Shader inputs for the new uniforms on a scene root (missing inputs would stop nodes from drawing)."""
    for k, v in DEFAULTS.items():
        root.set_shader_input(k, v)
    if preset:
        root.set_shader_input("u_pcf", float(preset.get("pcf", 0.0)))
        root.set_shader_input("u_hemi", tuple(preset.get("hemi", (1.0, 1.0))))
