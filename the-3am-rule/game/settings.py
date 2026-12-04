"""Graphics presets. Numbers are what each preset asks the renderer for; what it achieves on a given machine is
measured by tools/bench (never assumed)."""
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Preset:
    name: str
    width: int
    height: int
    msaa: int
    shadows: bool
    moon_shadow_size: int
    spot_shadows: int          # how many of the nearest streetlights cast shadows
    spot_shadow_size: int
    max_lights: int
    env_size: int              # IBL prefiltered cubemap size
    rain_drops: int
    light_cones: bool          # restrained volumetric light cones under streetlights
    house_lod_dist: float      # beyond this the LOD1 house mesh is shown
    exposure: float

    def as_dict(self):
        return asdict(self)


PRESETS = {
    "low": Preset("low", 960, 540, 0, False, 0, 0, 0, 8, 32, 1500, False, 35.0, 1.0),
    "medium": Preset("medium", 1280, 720, 0, True, 1024, 0, 0, 12, 64, 3000, True, 55.0, 1.0),
    "high": Preset("high", 1920, 1080, 0, True, 2048, 2, 1024, 16, 64, 5000, True, 80.0, 1.0),
    "cinematic": Preset("cinematic", 1920, 1080, 4, True, 4096, 4, 2048, 20, 128, 8000, True, 1e9, 1.0),
}
