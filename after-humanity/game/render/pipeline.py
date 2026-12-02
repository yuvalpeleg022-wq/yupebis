"""Rendering: simplepbr PBR lighting + a custom cinematic post-process pass.

simplepbr renders the scene into a float HDR buffer and draws it to the window
through a full-screen quad.  We replace that quad's shader with our own
(post.frag) which does filmic tonemapping, colour grading, vignette, film grain,
chromatic fringing (hallucinations), damage tint, eyelid blink and fades.
"""
from __future__ import annotations

import math
import random

import simplepbr
from panda3d.core import Fog, Shader, Vec3, Vec4

from ..config import ROOT

SHADER_DIR = ROOT / "game" / "render" / "shaders"


class PostFX:
    """Animated uniforms of the post-process pass."""

    def __init__(self, quad, preset):
        self.quad = quad
        self.preset = preset
        self.time = 0.0
        self.exposure = 1.25
        self.vignette = 0.55
        self.grain = preset["grain"]
        self.chroma_scale = preset["chroma"]
        self.damage = 0.0          # 0..1 red pulse after a hit
        self.low_health = 0.0      # 0..1 persistent desaturation / vignette
        self.hallucination = 0.0   # 0..1 cold shift + fringing
        self.eyelid = 1.0          # 0 closed .. 1 open
        self.fade = 0.0            # 0 none .. 1 black
        self.fade_color = Vec3(0, 0, 0)
        self.blur = 0.0            # 0..1 radial blur (waking / concussion)
        self.brightness = 0.0

    def update(self, dt: float) -> None:
        self.time += dt
        q = self.quad
        q.set_shader_input("u_time", self.time)
        q.set_shader_input("u_exposure", self.exposure * (2 ** self.brightness))
        q.set_shader_input("u_vignette", self.vignette + 0.35 * self.low_health)
        q.set_shader_input("u_grain", self.grain)
        q.set_shader_input("u_chroma", (0.0015 + 0.006 * self.hallucination + 0.003 * self.damage) * self.chroma_scale)
        q.set_shader_input("u_damage", self.damage)
        q.set_shader_input("u_lowhp", self.low_health)
        q.set_shader_input("u_halluc", self.hallucination)
        q.set_shader_input("u_eyelid", self.eyelid)
        q.set_shader_input("u_fade", Vec4(self.fade_color, self.fade))
        q.set_shader_input("u_blur", self.blur)
        self.damage = max(0.0, self.damage - dt * 1.6)


_RENDER_SCALE = [1.0]


def _install_render_scale():
    """Make FilterManager size its scene buffer by a render-scale factor (dynamic resolution)."""
    from direct.filter import FilterManager as FM
    if getattr(FM.FilterManager, "_ah_scaled", False):
        return
    orig = FM.FilterManager.getScaledSize

    def scaled(self, mul, div, align):
        x, y = orig(self, mul, div, align)
        s = _RENDER_SCALE[0]
        return max(16, int(x * s)), max(16, int(y * s))
    FM.FilterManager.getScaledSize = scaled
    FM.FilterManager._ah_scaled = True


class RenderPipeline:
    def __init__(self, base, settings):
        self.base = base
        self.settings = settings
        pre = settings.preset
        _RENDER_SCALE[0] = pre.get("render_scale", 1.0)
        _install_render_scale()
        from .shader_patches import apply as patch_shaders
        self.patches = patch_shaders()
        self.pbr = simplepbr.init(
            render_node=base.render, window=base.win, camera_node=base.cam,
            max_lights=pre["max_lights"], use_normal_maps=True, use_emission_maps=True,
            use_occlusion_maps=False, enable_shadows=pre["shadows"], enable_fog=pre["fog"],
            msaa_samples=pre["msaa"], exposure=0.0, use_330=True, shadow_bias=0.004,
        )
        from .shader_patches import install_defaults
        from ..characters.materials import legacy_look
        install_defaults(base.render, None if legacy_look() else pre)
        quad = self.pbr._post_process_quad
        shader = Shader.load(Shader.SL_GLSL, vertex=str(SHADER_DIR / "post.vert"),
                             fragment=str(SHADER_DIR / "post.frag"))
        quad.set_shader(shader)
        self.post = PostFX(quad, pre)
        self.post.brightness = settings.brightness
        self.post.update(0.0)
        if pre["fog"]:
            self.fog = Fog("haze")
            self.fog.set_color(0.010, 0.011, 0.013)
            self.fog.set_exp_density(0.055)
            base.render.set_fog(self.fog)
        base.win.set_clear_color((0, 0, 0, 1))
        # dim, cold ambient fill so unlit spaces stay readable (never pure black)
        from panda3d.core import AmbientLight
        amb = AmbientLight("ambient_fill")
        amb.set_color((0.018, 0.020, 0.024, 1))
        self.ambient = base.render.attach_new_node(amb)
        base.render.set_light(self.ambient)

    def set_fog(self, density: float, color=(0.010, 0.011, 0.013)) -> None:
        if getattr(self, "fog", None):
            self.fog.set_exp_density(density)
            self.fog.set_color(*color)

    def update(self, dt: float) -> None:
        self.post.update(dt)
