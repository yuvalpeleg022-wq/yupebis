"""Mourner perception: sight (darkness + flashlight dependent) and hearing.  Pure logic.

Canon (CANON.md §1.1): Mourners are near-blind in darkness but acutely drawn to
bright focused light, and hear running and doors well.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class SightParams:
    fov_deg: float = 120.0
    dark_range: float = 3.2          # sees a dark, unlit target only this close
    lit_range: float = 11.0          # target standing in a lit area
    beam_range: float = 17.0         # target pointing a flashlight at the agent
    beam_glow_range: float = 8.5     # flashlight on but not pointed at the agent
    crouch_factor: float = 0.65


def sight_range(p: SightParams, light_level: float, beam: float, beam_toward: float, crouching: bool) -> float:
    """Distance at which the target is visible given illumination and flashlight state.

    light_level: scene illumination at the target (0 dark .. ~1+ well lit)
    beam: flashlight output 0..1; beam_toward: cos-angle of beam axis toward the agent (-1..1)
    """
    lit = min(1.0, max(0.0, light_level / 0.35))
    rng = p.dark_range + (p.lit_range - p.dark_range) * lit
    if beam > 0.05:
        rng = max(rng, p.beam_glow_range * beam)
        if beam_toward > 0.88:                  # being lit up / looking into the beam
            rng = max(rng, p.beam_range * beam)
    if crouching:
        rng *= p.crouch_factor
    return rng


def in_fov(agent_pos, agent_fwd, target_pos, fov_deg) -> bool:
    dx, dy = target_pos[0] - agent_pos[0], target_pos[1] - agent_pos[1]
    d = math.hypot(dx, dy)
    if d < 1e-3:
        return True
    c = (dx * agent_fwd[0] + dy * agent_fwd[1]) / (d * max(math.hypot(agent_fwd[0], agent_fwd[1]), 1e-6))
    return c >= math.cos(math.radians(fov_deg * 0.5))


def can_hear(agent_pos, noise_pos, loudness: float, occluded: bool) -> bool:
    """loudness is the radius in metres at which the noise is audible in open space."""
    r = loudness * (0.55 if occluded else 1.0)
    return math.dist(agent_pos[:2], noise_pos[:2]) <= r


# footstep / action loudness radii (metres)
NOISE = {"walk": 4.5, "sprint": 12.0, "crouch": 1.4, "land": 7.0, "door": 7.0, "door_slam": 14.0,
         "shove": 6.0, "exit_bar": 11.0, "breaker": 9.0, "generator": 25.0, "pickup": 1.5}
