#!/usr/bin/env python3
"""Voice line -> jaw-open curve at the animation frame rate (fallback lip motion, NOT phoneme visemes).

    python3 -I tools/audio/voice_envelope.py content/audio/voice/LINE.wav [fps]

Speech-band (300-3400 Hz) RMS per frame, gated at -45 dBFS, attack/release smoothed (10 / 60 ms), mapped to 0..1.
Writes content/audio/voice/visemes/LINE.jaw.json. Phoneme-accurate visemes (Rhubarb Lip Sync, MIT) are the intended
next stage; that binary needs the user's approval to run in this session.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from game.audio import SR, load_wav  # noqa: E402

p = Path(sys.argv[1]).resolve()
fps = int(sys.argv[2]) if len(sys.argv) > 2 else 30
a = load_wav(p).mean(1)
F = np.fft.rfft(a)
f = np.fft.rfftfreq(len(a), 1 / SR)
F[(f < 300) | (f > 3400)] = 0
band = np.fft.irfft(F, len(a))
hop = SR // fps
n = len(band) // hop
rms = np.sqrt((band[: n * hop].reshape(n, hop) ** 2).mean(1))
dbv = 20 * np.log10(rms + 1e-9)
x = np.clip((dbv + 45) / 30, 0, 1)
y, z = np.zeros_like(x), 0.0
ka, kr = 1 - np.exp(-1 / (0.010 * fps)), 1 - np.exp(-1 / (0.060 * fps))
for i, v in enumerate(x):
    z += (v - z) * (ka if v > z else kr)
    y[i] = z
out = p.parent / "visemes" / (p.stem + ".jaw.json")
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps({"source": str(p.name), "fps": fps, "kind": "jaw_open_envelope", "frames": [round(float(v), 3) for v in y]}))
print("@@JSON@@" + json.dumps({"ok": True, "frames": int(n), "speaking_frames": int((y > 0.15).sum()), "file": str(out.name)}))
