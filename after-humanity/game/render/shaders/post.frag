#version 330
// AFTER HUMANITY — cinematic post-process (replaces simplepbr's tonemap pass)
uniform sampler2D tex;
uniform float u_time;
uniform float u_exposure;
uniform float u_vignette;
uniform float u_grain;
uniform float u_chroma;
uniform float u_damage;
uniform float u_lowhp;
uniform float u_halluc;
uniform float u_eyelid;
uniform vec4 u_fade;
uniform float u_blur;

in vec2 v_texcoord;
out vec4 o_color;

float hash(vec2 p) {
    p = fract(p * vec2(443.897, 441.423));
    p += dot(p, p.yx + 19.19);
    return fract((p.x + p.y) * p.x);
}

vec3 aces(vec3 x) {
    // ACES fitted (Narkowicz) — filmic shoulder, deep toe for horror blacks
    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}

vec3 sample_scene(vec2 uv) {
    vec2 c = uv - 0.5;
    float r2 = dot(c, c);
    vec2 off = c * u_chroma * (1.0 + 4.0 * r2);
    vec3 col;
    col.r = texture(tex, uv + off).r;
    col.g = texture(tex, uv).g;
    col.b = texture(tex, uv - off).b;
    if (u_blur > 0.001) {
        vec3 acc = col;
        for (int i = 1; i <= 6; ++i) {
            float k = float(i) * 0.006 * u_blur;
            acc += texture(tex, uv - c * k).rgb;
        }
        col = acc / 7.0;
    }
    return col;
}

void main() {
    vec2 uv = v_texcoord;
    vec3 col = sample_scene(uv) * u_exposure;

    // grade (in linear): cold shadows, slightly warm mids, crushed but readable blacks
    float lum = dot(col, vec3(0.2126, 0.7152, 0.0722));
    vec3 shadow_tint = vec3(0.86, 0.95, 1.10);
    vec3 mid_tint = vec3(1.04, 1.0, 0.94);
    col *= mix(shadow_tint, mid_tint, smoothstep(0.02, 0.5, lum));
    // hallucination: cold desaturated shift
    vec3 grey = vec3(lum);
    col = mix(col, grey * vec3(0.75, 0.9, 1.25), u_halluc * 0.55);
    // low health: drain colour
    col = mix(col, grey, u_lowhp * 0.55);

    col = aces(col);
    // gentle lift so darkness stays navigable
    col = col + vec3(0.006, 0.007, 0.009) * (1.0 - col);
    col = pow(col, vec3(1.0 / 2.2));

    // damage: red bloom from the edges
    vec2 c = uv - 0.5;
    float r = length(c * vec2(1.6, 1.0));
    col = mix(col, vec3(0.45, 0.02, 0.02), clamp(u_damage * smoothstep(0.25, 0.9, r), 0.0, 0.8));

    // vignette
    col *= 1.0 - u_vignette * smoothstep(0.35, 1.05, r);

    // film grain (luma-weighted, animated)
    float n = hash(uv * vec2(1920.0, 1080.0) + fract(u_time * 23.17) * 100.0) - 0.5;
    col += n * u_grain * (0.6 + 0.8 * (1.0 - lum));

    // eyelids: soft horizontal lids closing from top and bottom
    float lid = 0.5 * u_eyelid;
    float d = abs(uv.y - 0.5);
    float lidmask = 1.0 - smoothstep(lid - 0.08, lid + 0.02, d + 0.06 * c.x * c.x);
    col *= mix(lidmask, 1.0, step(0.999, u_eyelid));

    // fade
    col = mix(col, u_fade.rgb, clamp(u_fade.a, 0.0, 1.0));
    o_color = vec4(clamp(col, 0.0, 1.0), 1.0);
}
