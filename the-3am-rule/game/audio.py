"""Audio architecture for THE 3:00 RULE.

One scene description, two renderers:

  AudioScene      what is audible: beds (non-positional stereo loops), emitters (positioned loops / one-shots),
                  the listener, and the per-bus gains. Built from the street layout (streetlight buzz at each lamp
                  head, ...) so sound sources sit where the visible sources are.
  RuntimeAudio    real-time, Panda3D OpenAL (Audio3DManager): distance attenuation by OpenAL's inverse-distance
                  model, occlusion by a ray cast listener->emitter against house geometry (gain only: Panda's OpenAL
                  backend exposes no per-source EFX low-pass, so occlusion here is a -10 dB duck, stated plainly).
  OfflineMix      numpy renderer used for recorded walkthroughs (this machine renders video offline). Same rules plus
                  what the runtime can't do: equal-power panning by azimuth, air absorption and occlusion as one-pole
                  low-passes, and an outdoor reverb (first reflection off the nearest facade + short diffuse tail).

Buses: amb (beds), world (positioned loops), foley (player body), sfx (one-shots), voice, music. Every clip is a
real recorded/generated file under content/audio (provenance in content/audio/AUDIO_MANIFEST.json); nothing is a
synthesised placeholder tone.
"""
import json
import math
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import CONTENT

AUDIO = CONTENT / "audio"
SR = 44100
C_SOUND = 343.0
BUS_DB = {"amb": -6.0, "world": -3.0, "foley": -4.0, "sfx": 0.0, "voice": 0.0, "music": -10.0}


def db2lin(d):
    return 10 ** (d / 20.0)


def load_wav(path, target_peak_db=None):
    with wave.open(str(path)) as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        a = np.frombuffer(w.readframes(n), dtype={2: np.int16, 4: np.int32}[sw]).astype(np.float32)
    a = a.reshape(-1, ch) / float(2 ** (8 * sw - 1))
    a -= a.mean(0, keepdims=True)                 # remove DC (the generated buzz loop carries ~1 %)
    if ch == 1:
        a = np.repeat(a, 2, 1)
    if sr != SR:                                   # linear resample (all current assets are 44.1 kHz)
        t = np.arange(0, len(a), sr / SR)
        a = np.stack([np.interp(t, np.arange(len(a)), a[:, c]) for c in range(2)], 1).astype(np.float32)
    if target_peak_db is not None:                 # level-match takes of one sound (generated takes vary ~20 dB)
        pk = float(np.abs(a).max()) or 1.0
        a *= db2lin(target_peak_db) / pk
    return a


@dataclass
class Bed:
    clip: str
    bus: str = "amb"
    gain_db: float = 0.0


@dataclass
class Emitter:
    name: str
    clip: str
    pos: tuple
    bus: str = "world"
    gain_db: float = 0.0
    ref_dist: float = 1.0          # distance at which gain_db applies
    max_dist: float = 60.0
    loop: bool = True


@dataclass
class OneShot:
    t: float
    clips: list
    pos: tuple = None              # None = at the listener (player foley)
    bus: str = "foley"
    gain_db: float = 0.0


@dataclass
class AudioScene:
    beds: list = field(default_factory=list)
    emitters: list = field(default_factory=list)
    shots: list = field(default_factory=list)
    occluders: object = None       # callable (a, b) -> True if a solid blocks the segment
    reflectors: object = None      # callable (p) -> distance to nearest large facade, or None

    @classmethod
    def street_night(cls, street, rain=True):
        s = cls()
        if rain:
            s.beds.append(Bed("amb/amb_rain_street_loop.wav", "amb", 0.0))
        s.beds.append(Bed("amb/amb_town_distant_loop.wav", "amb", -9.0))
        if (AUDIO / "world/sfx_streetlight_buzz_loop.wav").exists():
            for L in street.lights:
                if L["kind"] == "street":
                    p = L["pos"]
                    s.emitters.append(Emitter(f"lamp{L['id']}", "world/sfx_streetlight_buzz_loop.wav",
                                              (p.x, p.y, p.z), gain_db=-40.0, ref_dist=2.0, max_dist=25.0))
                    # file is mastered at -3.8 dBFS RMS; -40 dB puts it ~6 dB under the rain bed when standing beneath
        return s


# ------------------------------------------------------------------------------------------------ offline mix
class OfflineMix:
    """Render an AudioScene along a listener trajectory: path(t) -> (pos xyz, yaw_deg). Returns float32 stereo."""

    def __init__(self, scene, seconds, path, block=1024):
        self.s, self.T, self.path, self.B = scene, seconds, path, block
        self.cache = {}

    def clip(self, name, peak=None):
        k = (name, peak)
        if k not in self.cache:
            self.cache[k] = load_wav(AUDIO / name, peak)
        return self.cache[k]

    @staticmethod
    def _onepole(x, fc, state):
        a = math.exp(-2 * math.pi * fc / SR)
        y = np.empty_like(x)
        z = state
        for i in range(len(x)):                    # per-block loop; blocks are short
            z = (1 - a) * x[i] + a * z
            y[i] = z
        return y, z

    def _spatial(self, src, lis, yaw):
        d = np.array(src) - np.array(lis[:3])
        dist = max(0.3, float(np.linalg.norm(d)))
        az = math.atan2(d[0], d[1]) - math.radians(-yaw)        # Panda heading: 0 = +Y, positive = turn left
        pan = math.sin(az)                                        # -1 left .. +1 right
        th = (pan + 1) * math.pi / 4
        return dist, math.cos(th), math.sin(th)

    def render(self):
        n = int(self.T * SR)
        out = np.zeros((n, 2), np.float32)
        # beds: straight stereo, looped
        for b in self.s.beds:
            c = self.clip(b.clip)
            reps = int(np.ceil(n / len(c)))
            out += np.tile(c, (reps, 1))[:n] * db2lin(b.gain_db + BUS_DB[b.bus])
        # positioned loops: block-wise gain/pan/filters
        for e in self.s.emitters:
            c = self.clip(e.clip)
            m = c.mean(1)
            state = 0.0
            for i0 in range(0, n, self.B):
                i1 = min(n, i0 + self.B)
                pos, yaw = self.path(i0 / SR)
                dist, gl, gr = self._spatial(e.pos, pos, yaw)
                if dist > e.max_dist:
                    continue
                g = db2lin(e.gain_db + BUS_DB[e.bus]) * min(1.0, e.ref_dist / dist)
                fc = 16000.0 / (1 + dist / 25.0)                 # air absorption: highs fall off with distance
                if self.s.occluders and self.s.occluders(pos, e.pos):
                    g *= db2lin(-10.0)
                    fc = min(fc, 1200.0)
                idx = np.arange(i0, i1) % len(m)
                y, state = self._onepole(m[idx], fc, state)
                out[i0:i1, 0] += y * g * gl
                out[i0:i1, 1] += y * g * gr
        # one-shots (footsteps etc.)
        rng = np.random.default_rng(3)
        for sh in self.s.shots:
            c = self.clip(rng.choice(sh.clips), -12.0)
            i0 = int(sh.t * SR)
            if i0 >= n:
                continue
            seg = c[: n - i0] * db2lin(sh.gain_db + BUS_DB[sh.bus]) * db2lin(rng.uniform(-2.0, 1.0))
            if sh.pos is not None:
                pos, yaw = self.path(sh.t)
                dist, gl, gr = self._spatial(sh.pos, pos, yaw)
                seg = seg.mean(1, keepdims=True) * np.array([[gl, gr]]) * min(1.0, 1.0 / dist)
            out[i0:i0 + len(seg)] += seg
            # outdoor reflection off the nearest facade: one delayed, darker, quieter copy
            if self.s.reflectors:
                pos, _ = self.path(sh.t)
                r = self.s.reflectors(pos)
                if r:
                    dl = int(2 * r / C_SOUND * SR)
                    j0 = i0 + dl
                    if j0 < n:
                        refl, _ = self._onepole(seg.mean(1)[: n - j0], 2500.0, 0.0)
                        out[j0:j0 + len(refl)] += (refl * 0.35 * min(1.0, 4.0 / r))[:, None]
        # short diffuse tail for the foley (wet street: little absorption, many hard surfaces)
        tail = (np.random.default_rng(9).standard_normal(int(0.45 * SR)) * np.exp(-np.arange(int(0.45 * SR)) / (0.09 * SR))).astype(np.float32)
        tail *= 0.02
        dry = out.copy()
        for c in range(2):
            L = len(dry) + len(tail) - 1
            nfft = 1 << (L - 1).bit_length()
            wet = np.fft.irfft(np.fft.rfft(dry[:, c], nfft) * np.fft.rfft(tail, nfft), nfft)[: len(dry)]
            out[:, c] += wet.astype(np.float32)
        pk = float(np.abs(out).max())
        if pk > db2lin(-1.0):                                   # true safety limiter, not loudness maximising
            out *= db2lin(-1.0) / pk
        return out

    @staticmethod
    def write(path, a):
        a16 = (np.clip(a, -1, 1) * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(a16.tobytes())


# ------------------------------------------------------------------------------------------------ runtime
class RuntimeAudio:
    """Real-time playback through Panda3D's OpenAL backend (needs `audio-library-name p3openal_audio`)."""

    def __init__(self, base, scene, street=None):
        from direct.showbase.Audio3DManager import Audio3DManager
        from panda3d import core as p3d
        self.base, self.s = base, scene
        self.mgr = base.sfxManagerList[0]
        self.a3d = Audio3DManager(self.mgr, base.camera)
        self.a3d.set_distance_factor(1.0)
        self.a3d.set_drop_off_factor(1.0)
        self.live = []
        for b in scene.beds:
            snd = base.loader.load_sfx(p3d.Filename.from_os_specific(str(AUDIO / b.clip)))
            snd.set_loop(True)
            snd.set_volume(db2lin(b.gain_db + BUS_DB[b.bus]))
            snd.play()
            self.live.append(snd)
        self.emit = []
        for e in scene.emitters:
            snd = self.a3d.load_sfx(str(AUDIO / e.clip))
            snd.set_loop(e.loop)
            node = base.render.attach_new_node(e.name)
            node.set_pos(*e.pos)
            self.a3d.attach_sound_to_object(snd, node)
            self.a3d.set_sound_min_distance(snd, e.ref_dist)
            self.a3d.set_sound_max_distance(snd, e.max_dist)
            snd.set_volume(db2lin(e.gain_db + BUS_DB[e.bus]))
            snd.play()
            self.emit.append((e, snd))
        base.task_mgr.add(self._update, "audio_occlusion", sort=45)

    def _update(self, task):
        if self.s.occluders and task.frame % 6 == 0:            # ray casts at ~10 Hz, not per frame
            lp = self.base.camera.get_pos(self.base.render)
            for e, snd in self.emit:
                occ = self.s.occluders((lp.x, lp.y, lp.z), e.pos)
                snd.set_volume(db2lin(e.gain_db + BUS_DB[e.bus] + (-10.0 if occ else 0.0)))
        return task.cont


def manifest_entry(path, task_id, prompt, tool, seconds, loop):
    """Provenance record for content/audio/AUDIO_MANIFEST.json."""
    return {"file": str(Path(path).relative_to(AUDIO)), "task_id": task_id, "tool": tool, "prompt": prompt,
            "seconds": seconds, "loop": loop, "licence": "3D AI Studio output, cleared for commercial use (tool terms)"}


def load_manifest():
    p = AUDIO / "AUDIO_MANIFEST.json"
    return json.loads(p.read_text()) if p.exists() else []
