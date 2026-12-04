"""Audio: 2D/3D positional sounds, categories, ambience layers, fades and ducking."""
from __future__ import annotations

import random

from direct.showbase.Audio3DManager import Audio3DManager
from panda3d.core import AudioSound, NodePath

from ..config import AUDIO, path_str

CATEGORY_DIRS = {"voice": "voice", "sfx": "sfx", "ambience": "ambience"}


class AudioManager:
    def __init__(self, base, settings):
        self.base = base
        self.settings = settings
        self.mgr = base.sfxManagerList[0] if base.sfxManagerList else None
        import os
        import time as _t
        stamp = os.environ.get("AH_AUDIO_STAMP")
        if stamp:                       # footage recorder: when the audio device opened
            with open(stamp, "w") as f:
                f.write(f"{_t.time():.6f}")
        self.enabled = self.mgr is not None and self.mgr.is_valid()
        self.a3d = Audio3DManager(self.mgr, base.camera) if self.enabled else None
        if self.a3d:
            self.a3d.set_distance_factor(1.0)
            self.a3d.set_drop_off_factor(1.0)
        self._cache: dict[str, AudioSound] = {}
        self.layers: dict[str, dict] = {}       # ambience/loop layers with fades
        self.duck = 1.0                         # global ambience multiplier (silence beats)
        self._duck_target = 1.0
        self._duck_speed = 1.0
        self.playing: list[tuple[AudioSound, str, float]] = []
        self.log: list[str] = []                # sound events (for tests)

    # ---------------------------------------------------------------- utils
    def _file(self, name: str) -> str | None:
        for d in ("voice", "sfx", "ambience"):
            p = AUDIO / d / f"{name}.ogg"
            if p.exists():
                return path_str(p)
        return None

    def _cat_volume(self, cat: str) -> float:
        s = self.settings
        v = {"voice": s.voice_volume, "sfx": s.sfx_volume, "ambience": s.ambience_volume}.get(cat, 1.0)
        return v * s.master_volume

    def category_of(self, name: str) -> str:
        if name.startswith("amb_"):
            return "ambience"
        if name.startswith(("d_", "ok_", "rec_", "bc_", "reyes_", "c2_")):
            return "voice"
        return "sfx"

    def length(self, name: str) -> float:
        if not self.enabled:
            return 2.0
        f = self._file(name)
        if not f:
            return 0.0
        s = self.mgr.get_sound(f)
        return s.length() if s else 0.0

    # ---------------------------------------------------------------- playback
    def play(self, name: str, volume: float = 1.0, loop: bool = False, rate: float = 1.0,
             pos=None, node: NodePath | None = None, min_dist: float = 1.0) -> AudioSound | None:
        """Play a sound.  pos/node -> positional 3D, else 2D."""
        self.log.append(name)
        if not self.enabled:
            return None
        f = self._file(name)
        if f is None:
            return None
        cat = self.category_of(name)
        if pos is not None or node is not None:
            snd = self.a3d.load_sfx(f)
            if node is None:
                node = self.base.render.attach_new_node(f"snd_{name}")
                node.set_pos(*pos)
            self.a3d.attach_sound_to_object(snd, node)
            self.a3d.set_sound_min_distance(snd, min_dist)
        else:
            snd = self.mgr.get_sound(f)
        if snd is None:
            return None
        snd.set_loop(loop)
        snd.set_play_rate(rate)
        snd.set_volume(volume * self._cat_volume(cat) * (self.duck if cat == "ambience" else 1.0))
        snd.play()
        self.playing.append((snd, cat, volume))
        return snd

    def play_random(self, names: list[str], **kw):
        return self.play(random.choice(names), **kw)

    def stop(self, snd: AudioSound | None) -> None:
        if snd is not None:
            snd.stop()

    # ---------------------------------------------------------------- layers
    def layer(self, key: str, name: str, volume: float, fade: float = 1.5, pos=None, node=None,
              min_dist: float = 2.0) -> None:
        """Start (or retarget) a looping layer with a fade-in."""
        L = self.layers.get(key)
        if L is None or L["name"] != name:
            if L is not None:
                self.layer_stop(key, fade)
            snd = self.play(name, 0.0, loop=True, pos=pos, node=node, min_dist=min_dist)
            L = dict(name=name, snd=snd, vol=0.0, target=volume, speed=volume / max(fade, 0.01),
                     cat=self.category_of(name))
            self.layers[key] = L
        else:
            L["target"] = volume
            L["speed"] = abs(volume - L["vol"]) / max(fade, 0.01) or 1.0

    def layer_stop(self, key: str, fade: float = 1.5) -> None:
        L = self.layers.pop(key, None)
        if L is None:
            return
        L["target"] = 0.0
        L["speed"] = max(L["vol"], 0.01) / max(fade, 0.01)
        L["dying"] = True
        self.layers[f"__dying_{key}_{id(L)}"] = L

    def stop_layers(self, fade: float = 1.0) -> None:
        """Fade out every looping layer (chapter change)."""
        for key in list(self.layers):
            if not key.startswith("__dying_"):
                self.layer_stop(key, fade)

    def duck_ambience(self, target: float, seconds: float) -> None:
        self._duck_target = target
        self._duck_speed = abs(target - self.duck) / max(seconds, 0.01) or 1.0

    def update(self, dt: float) -> None:
        if self.duck != self._duck_target:
            step = self._duck_speed * dt
            self.duck = self._duck_target if abs(self.duck - self._duck_target) <= step else \
                self.duck + step * (1 if self._duck_target > self.duck else -1)
        for key in list(self.layers):
            L = self.layers[key]
            if L["vol"] != L["target"]:
                step = L["speed"] * dt
                L["vol"] = L["target"] if abs(L["vol"] - L["target"]) <= step else \
                    L["vol"] + step * (1 if L["target"] > L["vol"] else -1)
            if L["snd"] is not None:
                duck = self.duck if L["cat"] == "ambience" else 1.0
                L["snd"].set_volume(L["vol"] * self._cat_volume(L["cat"]) * duck)
            if L.get("dying") and L["vol"] <= 0.0:
                if L["snd"] is not None:
                    L["snd"].stop()
                del self.layers[key]
        self.playing = [p for p in self.playing if p[0].status() == AudioSound.PLAYING]
