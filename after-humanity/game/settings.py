"""Persistent user settings and graphics quality presets."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .config import SAVE_DIR

QUALITY_PRESETS = {
    # max_lights includes the flashlight
    # render_scale: resolution of the 3D scene buffer relative to the window (upscaled in post)
    # pcf: shadow-map filter radius in texels (0 = single tap); hemi: ambient multiplier (ground, sky)
    # char_detail: character material tier (0 = albedo only, 1 = + normal/roughness maps, SSS, hair cards)
    "low": dict(max_lights=3, shadows=False, shadow_size=256, grain=0.035, chroma=0.0, fog=True, msaa=0,
                render_scale=0.55, pcf=0.0, hemi=(0.75, 1.1), char_detail=1),
    "medium": dict(max_lights=5, shadows=True, shadow_size=512, grain=0.05, chroma=0.6, fog=True, msaa=0,
                   render_scale=0.75, pcf=1.0, hemi=(0.75, 1.1), char_detail=1),
    "high": dict(max_lights=8, shadows=True, shadow_size=1024, grain=0.055, chroma=1.0, fog=True, msaa=0,
                 render_scale=1.0, pcf=1.5, hemi=(0.75, 1.1), char_detail=1),
}


@dataclass
class Settings:
    mouse_sensitivity: float = 0.10      # degrees per pixel
    invert_y: bool = False
    fov: float = 74.0
    head_bob: float = 1.0                # 0 = off, 1 = default, 1.5 = strong
    master_volume: float = 0.9
    sfx_volume: float = 1.0
    voice_volume: float = 1.0
    ambience_volume: float = 0.85
    subtitles: bool = True
    quality: str = "medium"
    resolution: list = field(default_factory=lambda: [1280, 720])
    fullscreen: bool = False
    vsync: bool = False
    brightness: float = 0.0              # exposure offset (stops)
    show_fps: bool = False

    @property
    def preset(self) -> dict:
        return QUALITY_PRESETS.get(self.quality, QUALITY_PRESETS["medium"])

    @classmethod
    def load(cls) -> "Settings":
        p = SAVE_DIR / "settings.json"
        s = cls()
        if p.exists():
            try:
                data = json.loads(p.read_text())
                for k, v in data.items():
                    if hasattr(s, k):
                        setattr(s, k, v)
            except (ValueError, OSError):
                pass
        return s

    def save(self) -> None:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        (SAVE_DIR / "settings.json").write_text(json.dumps(asdict(self), indent=1))
