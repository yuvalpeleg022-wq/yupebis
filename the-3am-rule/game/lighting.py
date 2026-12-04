"""Lighting rigs for night (rain) and neutral daylight inspection.

Units: scene-linear, inverse-square falloff (attenuation 0,0,1); simplepbr applies exposure + tonemapping.
Night: overcast moonlight is mostly blocked by cloud -> a weak, broad, slightly cool directional key with soft
shadows; the street is really lit by 3000 K streetlights (spots, ~110 deg cone, falling off to the next pole)
and 2400 K porch bulbs. Colour temperatures are converted, not picked by eye.
"""
import math

from panda3d import core as p3d


def kelvin(t):
    """Approximate blackbody sRGB->linear colour of temperature t (Tanner Helland fit), normalised to max 1."""
    t = t / 100.0
    r = 255 if t <= 66 else 329.698727446 * ((t - 60) ** -0.1332047592)
    g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * ((t - 60) ** -0.0755148492)
    b = 255 if t >= 66 else (0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307)
    c = [max(0, min(255, v)) / 255.0 for v in (r, g, b)]
    c = [v ** 2.2 for v in c]
    m = max(c)
    return p3d.LColor(c[0] / m, c[1] / m, c[2] / m, 1)


def night(base, street, preset, cam_pos=None):
    rnd_lights = []
    render = base.render
    # moon through cloud
    moon = p3d.DirectionalLight("moon")
    moon.set_color(kelvin(6500) * 0.035)
    mnp = render.attach_new_node(moon)
    mnp.look_at(p3d.LVector3(-0.36, 0.67, -0.51))            # from az 220, el 31 deg (see make_skies)
    if preset.shadows:
        moon.set_shadow_caster(True, preset.moon_shadow_size, preset.moon_shadow_size)
        lens = moon.get_lens()
        lens.set_film_size(220, 120)
        lens.set_near_far(-200, 200)
        mnp.set_pos(90, 0, 0)
    render.set_light(mnp)
    rnd_lights.append(mnp)
    # streetlights + porch lights, nearest first if the preset limits the count
    ls = list(street.lights)
    if cam_pos is not None:
        ls.sort(key=lambda L: (L["pos"] - cam_pos).length())
    budget = preset.max_lights - 1
    nshadow = preset.spot_shadows
    for L in ls[:budget]:
        if L["kind"] == "street":
            s = p3d.Spotlight(f"street{L['id']}")
            s.set_color(kelvin(3000) * 95.0)
            s.set_attenuation((0, 0, 1))
            s.get_lens().set_fov(118)
            s.get_lens().set_near_far(0.2, 60)
            s.set_exponent(1.6)
            np_ = render.attach_new_node(s)
            np_.set_pos(L["pos"])
            np_.look_at(L["pos"] + p3d.LVector3(0, 0, -1), p3d.LVector3(0, 1, 0))
            if preset.shadows and nshadow > 0:
                s.set_shadow_caster(True, preset.spot_shadow_size, preset.spot_shadow_size)
                nshadow -= 1
        else:
            s = p3d.PointLight(f"porch{L['id']}")
            s.set_color(kelvin(2400) * 6.0)
            s.set_attenuation((0, 0, 1))
            np_ = render.attach_new_node(s)
            np_.set_pos(L["pos"])
        render.set_light(np_)
        rnd_lights.append(np_)
    return rnd_lights


def day(base, preset, sun_dir):
    sun = p3d.DirectionalLight("sun")
    sun.set_color(kelvin(5600) * 3.2)
    np_ = base.render.attach_new_node(sun)
    np_.look_at(-p3d.LVector3(*sun_dir))
    if preset.shadows:
        sun.set_shadow_caster(True, max(2048, preset.moon_shadow_size), max(2048, preset.moon_shadow_size))
        lens = sun.get_lens()
        lens.set_film_size(230, 140)
        lens.set_near_far(-250, 250)
        np_.set_pos(90, 0, 0)
    base.render.set_light(np_)
    return [np_]


# ---------------------------------------------------------------------------------------------- FX shaders
FX_VERT = """#version 330
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelMatrix;
in vec4 p3d_Vertex; in vec3 p3d_Normal; in vec2 p3d_MultiTexCoord0;
out vec2 uv; out vec3 wpos; out vec3 wnrm;
void main(){ gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex; uv = p3d_MultiTexCoord0;
  wpos = (p3d_ModelMatrix * p3d_Vertex).xyz; wnrm = normalize(mat3(p3d_ModelMatrix) * p3d_Normal); }
"""
GLOW_FRAG = """#version 330
in vec2 uv; uniform vec4 tint; out vec4 o;
void main(){ float r = length(uv - 0.5) * 2.0; float a = (exp(-r * r * 14.0) + 0.12 * exp(-r * 4.0)) * smoothstep(1.0, 0.55, r);
  o = vec4(tint.rgb * a * tint.a, 1.0); }
"""
CONE_FRAG = """#version 330
in vec2 uv; in vec3 wpos; in vec3 wnrm; uniform vec3 cam; uniform vec4 tint; out vec4 o;
void main(){ vec3 v = normalize(cam - wpos); float edge = pow(abs(dot(v, wnrm)), 2.5);
  float h = uv.y;                       // 1 at the lamp, 0 at the ground
  float a = edge * pow(h, 1.4) * (1.0 - exp(-length(cam - wpos) * 0.25));
  o = vec4(tint.rgb * a * tint.a, 1.0); }
"""
RAIN_VERT = """#version 330
uniform mat4 p3d_ModelViewProjectionMatrix; uniform float t; uniform vec3 cam; uniform vec3 wind;
in vec4 p3d_Vertex; in vec2 p3d_MultiTexCoord0; out float fade;
void main(){ vec3 p = p3d_Vertex.xyz; float speed = 7.5 + 3.0 * fract(p.x * 13.7);
  vec3 q = p + wind * t; q.z = p.z - speed * t;
  vec3 box = vec3(24.0, 24.0, 14.0);
  q = mod(q - cam + box * 0.5, box) - box * 0.5 + cam;       // wrap around the camera
  float tail = p3d_MultiTexCoord0.x;                           // 0 = head, 1 = tail of the streak
  q -= normalize(vec3(wind.xy, -speed)) * tail * 0.30;
  fade = (1.0 - tail) * smoothstep(12.0, 2.0, length(q.xy - cam.xy));
  gl_Position = p3d_ModelViewProjectionMatrix * vec4(q, 1.0); }
"""
RAIN_FRAG = """#version 330
in float fade; uniform vec4 tint; out vec4 o; void main(){ o = vec4(tint.rgb * fade * tint.a, 1.0); }
"""


def _card(name, size):
    cm = p3d.CardMaker(name)
    cm.set_frame(-size / 2, size / 2, -size / 2, size / 2)
    return p3d.NodePath(cm.generate())


def _cone(h, r_top, r_bot, segs=28):
    fmt = p3d.GeomVertexFormat.get_v3n3t2()
    vd = p3d.GeomVertexData("cone", fmt, p3d.Geom.UH_static)
    vw, nw, tw = (p3d.GeomVertexWriter(vd, c) for c in ("vertex", "normal", "texcoord"))
    for i in range(segs + 1):
        a = 2 * math.pi * i / segs
        c, s = math.cos(a), math.sin(a)
        slope = (r_bot - r_top) / h
        n = p3d.LVector3(c, s, slope)
        n.normalize()
        vw.add_data3(c * r_top, s * r_top, 0)
        nw.add_data3(n)
        tw.add_data2(i / segs, 1)
        vw.add_data3(c * r_bot, s * r_bot, -h)
        nw.add_data3(n)
        tw.add_data2(i / segs, 0)
    tr = p3d.GeomTriangles(p3d.Geom.UH_static)
    for i in range(segs):
        a = 2 * i
        tr.add_vertices(a, a + 1, a + 2)
        tr.add_vertices(a + 1, a + 3, a + 2)
    g = p3d.Geom(vd)
    g.add_primitive(tr)
    gn = p3d.GeomNode("cone")
    gn.add_geom(g)
    return p3d.NodePath(gn)


def _additive(np_):
    np_.set_attrib(p3d.ColorBlendAttrib.make(p3d.ColorBlendAttrib.M_add, p3d.ColorBlendAttrib.O_one, p3d.ColorBlendAttrib.O_one))
    np_.set_depth_write(False)
    np_.set_bin("fixed", 10)
    np_.set_light_off(1)
    np_.set_two_sided(True)


def atmosphere(base, street, preset, rain=True):
    fx = base.render.attach_new_node("fx")
    glow = p3d.Shader.make(p3d.Shader.SL_GLSL, FX_VERT, GLOW_FRAG)
    cone = p3d.Shader.make(p3d.Shader.SL_GLSL, FX_VERT, CONE_FRAG)
    warm = kelvin(3000)
    for L in street.lights:
        is_st = L["kind"] == "street"
        c = _card("glow", 1.6 if is_st else 0.5)
        c.reparent_to(fx)
        c.set_pos(L["pos"] + p3d.LVector3(0, 0, -0.12))
        c.set_billboard_point_eye()
        c.set_shader(glow, 100)
        col = warm if is_st else kelvin(2400)
        c.set_shader_input("tint", p3d.LVector4(col[0], col[1], col[2], 1.6 if is_st else 1.0))
        _additive(c)
        if is_st and preset.light_cones:
            k = _cone(L["pos"].z - 0.3, 0.25, 4.6)
            k.reparent_to(fx)
            k.set_pos(L["pos"] + p3d.LVector3(0, 0, -0.15))
            k.set_shader(cone, 100)
            k.set_shader_input("cam", base.camera.get_pos(base.render))
            k.set_shader_input("tint", p3d.LVector4(warm[0], warm[1], warm[2], 0.05 if rain else 0.02))
            _additive(k)
            street.cones = getattr(street, "cones", []) + [k]
    if rain:
        import random
        r = random.Random(4)
        fmt = p3d.GeomVertexFormat.get_v3t2()
        vd = p3d.GeomVertexData("rain", fmt, p3d.Geom.UH_static)
        vw, tw = p3d.GeomVertexWriter(vd, "vertex"), p3d.GeomVertexWriter(vd, "texcoord")
        lines = p3d.GeomLines(p3d.Geom.UH_static)
        for i in range(preset.rain_drops):
            p = (r.uniform(-12, 12), r.uniform(-12, 12), r.uniform(-7, 7))
            for tail in (0.0, 1.0):
                vw.add_data3(*p)
                tw.add_data2(tail, 0)
            lines.add_vertices(2 * i, 2 * i + 1)
        g = p3d.Geom(vd)
        g.add_primitive(lines)
        g.set_bounds(p3d.OmniBoundingVolume())
        gn = p3d.GeomNode("rain")
        gn.add_geom(g)
        gn.set_final(True)
        rn = fx.attach_new_node(gn)
        rn.set_shader(p3d.Shader.make(p3d.Shader.SL_GLSL, RAIN_VERT, RAIN_FRAG), 100)
        rn.set_shader_input("t", 0.0)
        rn.set_shader_input("cam", base.camera.get_pos(base.render))
        rn.set_shader_input("wind", p3d.LVector3(0.6, 0.25, 0))
        rn.set_shader_input("tint", p3d.LVector4(0.55, 0.52, 0.48, 0.035))
        _additive(rn)
        street.rain_np = rn

    def update(task):
        cp = base.camera.get_pos(base.render)
        for k in getattr(street, "cones", []):
            k.set_shader_input("cam", cp)
        if getattr(street, "rain_np", None) is not None:
            street.rain_np.set_shader_input("t", task.time)
            street.rain_np.set_shader_input("cam", cp)
        return task.cont
    base.task_mgr.add(update, "fx_update", sort=40)
    return fx
