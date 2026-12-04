"""Sky: equirect panorama (tools/street/make_skies.py) -> sky sphere -> float cubemap captured in-engine (so the
face orientation is Panda's own) -> simplepbr EnvMap (diffuse SH + prefiltered specular) and skybox."""
import json
import math

from panda3d import core as p3d

from . import CONTENT


SKY_VERT = """#version 330
uniform mat4 p3d_ModelViewProjectionMatrix; in vec4 p3d_Vertex; in vec2 p3d_MultiTexCoord0; out vec2 uv;
void main(){ gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex; uv = p3d_MultiTexCoord0; }
"""
SKY_FRAG = """#version 330
uniform sampler2D p3d_Texture0; uniform float gain; in vec2 uv; out vec4 o;
void main(){ vec3 c = texture(p3d_Texture0, uv).rgb; o = vec4(pow(c, vec3(2.2)) * gain, 1.0); }
"""


def _sphere(rows=48, cols=96, r=500.0):
    fmt = p3d.GeomVertexFormat.get_v3t2()
    vd = p3d.GeomVertexData("sky", fmt, p3d.Geom.UH_static)
    vw, tw = p3d.GeomVertexWriter(vd, "vertex"), p3d.GeomVertexWriter(vd, "texcoord")
    for i in range(rows + 1):
        lat = math.pi / 2 - math.pi * i / rows
        for j in range(cols + 1):
            u = j / cols
            lon = (u - 0.5) * 2 * math.pi                 # 0 = +Y, matches make_skies.dirs()
            vw.add_data3(r * math.cos(lat) * math.sin(lon), r * math.cos(lat) * math.cos(lon), r * math.sin(lat))
            tw.add_data2(u, 0.5 + lat / math.pi)
    tris = p3d.GeomTriangles(p3d.Geom.UH_static)
    for i in range(rows):
        for j in range(cols):
            a, b = i * (cols + 1) + j, (i + 1) * (cols + 1) + j
            tris.add_vertices(a, a + 1, b)                # wound to face inward
            tris.add_vertices(a + 1, b + 1, b)
    g = p3d.Geom(vd)
    g.add_primitive(tris)
    n = p3d.GeomNode("sky")
    n.add_geom(g)
    return p3d.NodePath(n)


def load(base, tod, brightness, size=128):
    """Returns (cubemap Texture, info dict). `brightness` scales the panorama to scene units."""
    info = json.loads((CONTENT / f"game/sky/{tod}.json").read_text())
    tex = base.loader.load_texture(p3d.Filename.from_os_specific(str(CONTENT / f"game/sky/{tod}.png")))
    tex.wrap_u = p3d.SamplerState.WM_repeat
    tex.wrap_v = p3d.SamplerState.WM_clamp
    root = p3d.NodePath("sky_capture_root")
    sph = _sphere()
    sph.reparent_to(root)
    sph.set_texture(tex)
    sph.set_light_off(1)
    sph.set_shader(p3d.Shader.make(p3d.Shader.SL_GLSL, SKY_VERT, SKY_FRAG), 10)
    sph.set_shader_input("gain", float(info["scale"] * brightness))
    sph.set_two_sided(True)
    sph.set_depth_write(False)
    sph.set_bin("background", 0)
    fbp = p3d.FrameBufferProperties()
    fbp.set_rgba_bits(16, 16, 16, 16)
    fbp.set_float_color(True)
    rig = root.attach_new_node("cube_rig")
    buf = base.win.make_cube_map("sky_cube", size, rig, to_ram=True, fbp=fbp)
    buf.set_clear_color(p3d.LColor(0, 0, 0, 1))
    for i in range(buf.get_num_display_regions()):
        dr = buf.get_display_region(i)
        cam = dr.get_camera()
        if not cam.is_empty():
            cam.node().get_lens().set_near_far(1, 2000)
            cam.node().set_scene(root)
    cube = buf.get_texture()
    base.graphicsEngine.render_frame()
    base.graphicsEngine.render_frame()
    base.graphicsEngine.extract_texture_data(cube, base.win.get_gsg())
    base.graphicsEngine.remove_window(buf)
    info["cube_format"] = int(cube.get_format())
    info["cube_component"] = int(cube.get_component_type())
    return cube, info
