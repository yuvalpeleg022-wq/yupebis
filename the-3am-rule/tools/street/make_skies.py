#!/usr/bin/env python3
"""Sky panoramas (equirectangular, linear-light EXR-free 16-bit PNG + scale) for the engine's IBL/skybox.

    python3 -I tools/street/make_skies.py

day   : Blender's physical Nishita sky (sun 38 deg, air/dust/ozone defaults), rendered with Cycles through a
        panoramic equirectangular camera -> content/game/sky/day.png (+ day.json with the sun direction)
night : overcast rain night, built from physical reasoning rather than painted: a low cloud deck lit from
        below by the town (warm ~2700 K sodium/LED mix, brightest at the horizon), the moon (waning gibbous,
        az 220 deg, el 31 deg) only as a broad glow through the cloud, cloud structure from fBm noise.
        Luminances are in cd/m2-like relative units; the engine's exposure maps them.
"""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "content/game/sky"
OUT.mkdir(parents=True, exist_ok=True)
W, H = 2048, 1024


def dirs():
    u = (np.arange(W) + 0.5) / W
    v = (np.arange(H) + 0.5) / H
    lon = (u - 0.5) * 2 * np.pi                  # -pi..pi, 0 = +Y (north/forward)
    lat = (0.5 - v) * np.pi
    lon, lat = np.meshgrid(lon, lat)
    x = np.cos(lat) * np.sin(lon)
    y = np.cos(lat) * np.cos(lon)
    z = np.sin(lat)
    return x, y, z


def fbm(x, y, z, octaves=6, seed=0):
    rng = np.random.default_rng(seed)
    out = np.zeros_like(x)
    amp, freq = 0.5, 1.0
    for _ in range(octaves):
        ph = rng.uniform(0, 100, 3)
        out += amp * (np.sin(x * freq * 3.1 + ph[0] + np.sin(y * freq * 2.3 + ph[1])) *
                      np.cos(y * freq * 2.7 + ph[2] + np.cos(z * freq * 3.7 + ph[0])))
        amp *= 0.5
        freq *= 2.03
    return out


def night():
    x, y, z = dirs()
    up = np.clip(z, -1, 1)
    # cloud deck: projected onto a plane 1.2 km up so structure foreshortens toward the horizon like a real deck
    t = 1.0 / np.maximum(up, 0.02)
    px, py = x * t * 0.25, y * t * 0.25
    clouds = fbm(px, py, np.zeros_like(px), 7, 3)
    clouds = 0.5 + 0.5 * np.tanh(clouds * 2.2)
    # town glow on the cloud base: strongest near the horizon (longer path through the lit layer)
    horizon = np.exp(-np.maximum(up, 0) * 4.0)
    warm = np.array([1.0, 0.62, 0.34])                     # ~2700 K
    glow = (0.020 + 0.055 * horizon) * (0.65 + 0.35 * clouds)
    # moon behind cloud: broad forward-scatter glow, faintly cool
    maz, mel = math.radians(220), math.radians(31)
    md = np.array([math.cos(mel) * math.sin(maz), math.cos(mel) * math.cos(maz), math.sin(mel)])
    cosg = x * md[0] + y * md[1] + z * md[2]
    moon = 0.06 * np.exp((cosg - 1) * 18) + 0.012 * np.exp((cosg - 1) * 3)
    moon *= (1.15 - 0.5 * clouds)                          # thinner cloud lets more through
    cool = np.array([0.78, 0.84, 1.0])
    rgb = glow[..., None] * warm + moon[..., None] * cool
    # below the horizon: dark ground/tree line, a little town light
    below = up < 0
    rgb[below] = (0.004 + 0.01 * np.exp(up[below] * 8))[..., None] * warm
    return rgb, md


def _save16(img, path):
    """8-bit gamma PNG with blue-noise-ish dither (16-bit RGB PNG is not writable with the installed libs)."""
    a = img.astype(np.float64) / 257.0 + np.random.default_rng(5).uniform(-0.5, 0.5, img.shape)
    Image.fromarray(np.clip(np.round(a), 0, 255).astype(np.uint8)).save(path)


def day():
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 16
    sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = W, H
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.image_settings.color_depth = "32"
    w = bpy.data.worlds.new("Sky")
    sc.world = w
    nt = w.node_tree
    bg = nt.nodes["Background"]
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"       # Blender 5.x name of the Nishita physical model
    sky.sun_elevation = math.radians(38)
    sky.sun_rotation = math.radians(150)
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "PANO"
    cam.data.panorama_type = "EQUIRECTANGULAR"
    cam.rotation_euler = (math.radians(90), 0, 0)          # looking along +Y, equator at the horizon
    p = OUT / "day.exr"
    sc.render.filepath = str(p)
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(str(p))
    px = np.empty(W * H * 4, np.float32)
    im.pixels.foreach_get(px)
    rgb = px.reshape(H, W, 4)[::-1, :, :3]                 # Blender stores bottom row first
    sun_az = math.radians(150)
    sd = [math.cos(math.radians(38)) * math.sin(sun_az), math.cos(math.radians(38)) * math.cos(sun_az), math.sin(math.radians(38))]
    return np.asarray(rgb), sd, sky.sky_type


if __name__ == "__main__":
    rep = {}
    n, md = night()
    s = float(np.percentile(n, 99.9))
    img = (np.clip(n / s, 0, 1) ** (1 / 2.2) * 65535).astype(np.uint16)
    _save16(img, OUT / "night.png")
    (OUT / "night.json").write_text(json.dumps({"scale": s, "gamma": 2.2, "moon_dir": md.tolist()}))
    rep["night"] = {"scale": s}
    d, sd, kind = day()
    s = float(np.percentile(d, 99.5))
    img = (np.clip(d / s, 0, 1) ** (1 / 2.2) * 65535).astype(np.uint16)
    _save16(img, OUT / "day.png")
    (OUT / "day.json").write_text(json.dumps({"scale": s, "gamma": 2.2, "sun_dir": sd, "sky_type": kind}))
    rep["day"] = {"scale": s, "sky_type": kind}
    print("@@JSON@@" + json.dumps(rep))
