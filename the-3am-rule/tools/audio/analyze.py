#!/usr/bin/env python3
"""Audio QA: measurements + spectrograms for every clip under content/audio (or the files given).

    python3 -I tools/audio/analyze.py [files...]   -> docs/evidence/audio/{audio_report.json, spectrograms.jpg}

Per file: format, duration, peak and RMS (dBFS), DC offset, clipping count, leading/trailing silence, crest factor,
spectral centroid, and for loops the seam jump (|last-first| sample step, and RMS of the 20 ms either side of the seam)
so a click at the loop point shows up as a number. Pure numpy (no scipy here).
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/evidence/audio"


def load(p):
    with wave.open(str(p)) as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        a = np.frombuffer(w.readframes(n), dtype={2: np.int16, 4: np.int32}[sw]).astype(np.float64)
    a = a.reshape(-1, ch) / float(2 ** (8 * sw - 1))
    return a, sr


def db(x):
    return round(float(20 * np.log10(max(x, 1e-9))), 1)


def spec(mono, sr, w=480, h=160):
    nfft, hop = 1024, max(1, len(mono) // w)
    cols = []
    win = np.hanning(nfft)
    for i in range(w):
        s = mono[i * hop: i * hop + nfft]
        if len(s) < nfft:
            s = np.pad(s, (0, nfft - len(s)))
        cols.append(np.abs(np.fft.rfft(s * win)))
    S = 20 * np.log10(np.array(cols).T + 1e-7)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    # log-frequency rows 40 Hz .. 16 kHz
    rows = np.geomspace(40, min(16000, sr / 2), h)
    idx = np.searchsorted(f, rows).clip(0, len(f) - 1)
    S = S[idx][::-1]
    S = np.clip((S + 100) / 90, 0, 1)
    rgb = np.stack([S ** 0.7, S ** 1.6, 0.35 + 0.65 * S ** 3], -1)
    return Image.fromarray((rgb * 255).astype(np.uint8))


def analyze(p):
    a, sr = load(p)
    mono = a.mean(1)
    pk = float(np.abs(a).max())
    rms = float(np.sqrt((a ** 2).mean()))
    thr = 10 ** (-50 / 20)
    nz = np.where(np.abs(mono) > thr)[0]
    lead = (nz[0] / sr) if len(nz) else len(mono) / sr
    trail = ((len(mono) - 1 - nz[-1]) / sr) if len(nz) else 0
    mag = np.abs(np.fft.rfft(mono[: min(len(mono), sr * 4)]))
    fr = np.fft.rfftfreq(min(len(mono), sr * 4), 1 / sr)
    k = int(0.02 * sr)
    r = {"file": str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p), "sr": sr, "channels": a.shape[1], "seconds": round(len(a) / sr, 3),
         "peak_dbfs": db(pk), "rms_dbfs": db(rms), "crest_db": round(db(pk) - db(rms), 1),
         "dc": round(float(mono.mean()), 5), "clipped_samples": int((np.abs(a) > 0.999).sum()),
         "lead_silence_s": round(float(lead), 3), "trail_silence_s": round(float(trail), 3),
         "centroid_hz": int((mag * fr).sum() / max(mag.sum(), 1e-9))}
    if "loop" in p.name:
        r["seam_step"] = round(float(np.abs(a[0] - a[-1]).max()), 4)
        r["seam_rms_ratio_db"] = round(db(np.sqrt((a[-k:] ** 2).mean())) - db(np.sqrt((a[:k] ** 2).mean())), 1)
    return r, spec(mono, sr)


def main():
    files = [Path(f).resolve() for f in sys.argv[1:]] or sorted((ROOT / "content/audio").rglob("*.wav"))
    out = OUT if not sys.argv[1:] else Path(sys.argv[1]).resolve().parent
    out.mkdir(parents=True, exist_ok=True)
    reps, tiles = [], []
    for p in files:
        r, im = analyze(p)
        reps.append(r)
        d = ImageDraw.Draw(im)
        d.text((4, 2), f"{p.name}  {r['seconds']}s  pk {r['peak_dbfs']}  rms {r['rms_dbfs']} dBFS", fill=(255, 255, 255))
        tiles.append(im)
    S = Image.new("RGB", (480, 160 * len(tiles)))
    for i, t in enumerate(tiles):
        S.paste(t, (0, 160 * i))
    S.save(out / "spectrograms.jpg", quality=88)
    (out / "audio_report.json").write_text(json.dumps(reps, indent=1))
    print("@@JSON@@" + json.dumps({"ok": True, "files": len(reps)}))
    for r in reps:
        print(r)


if __name__ == "__main__":
    main()
