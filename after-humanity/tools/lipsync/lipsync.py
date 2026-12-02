#!/usr/bin/env python3
"""AFTER HUMANITY — audio + text driven lip sync (phoneme -> viseme -> mouth curves).

    python3 tools/lipsync/lipsync.py AUDIO "transcript text" OUT.json [--voice en-us]
    python3 tools/lipsync/lipsync.py --all          # every line in content/dialogue/chapter1.json

Pipeline
  1. decode audio (ffmpeg) -> 16 kHz mono; RMS envelope at 100 Hz
  2. voice-activity detection -> voiced spans (hysteresis + minimum gap)
  3. transcript -> IPA phonemes (espeak-ng), word boundaries kept
  4. phonemes laid out over the voiced spans, weighted by class duration
     (vowels > liquids/nasals > fricatives > stops); words never straddle a pause
     when the number of pauses allows it
  5. phonemes -> visemes (Preston Blair / Rhubarb-compatible A-H + X)
  6. visemes -> mouth channels {jaw, mouth_open, mouth_wide, mouth_round,
     lips_press, lip_lower_tuck}, scaled by loudness, then coarticulated with
     asymmetric attack/release smoothing
Output JSON: {"fps": 30, "duration": s, "visemes": [[t, "A"], ...], "frames": [{...}, ...]}

This replaces Rhubarb Lip Sync, whose binaries could not be downloaded in the
build environment (see docs/pipeline/FACIAL_ANIMATION.md).  The JSON layout is
deliberately close to Rhubarb's so either tool can feed the game.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FPS = 30

# IPA symbol -> viseme.  Multi-char symbols are matched first.
VISEME_OF = {
    # closed lips
    "p": "A", "b": "A", "m": "A",
    # teeth on lip
    "f": "G", "v": "G",
    # rounded / puckered
    "uː": "F", "u": "F", "ʊ": "F", "w": "F", "oʊ": "F", "əʊ": "F", "o": "F", "ʃ": "F", "ʒ": "F", "tʃ": "F", "dʒ": "F",
    "ɔː": "E", "ɔ": "E", "ɒ": "E", "ɜː": "E", "ɝ": "E", "ɚ": "E", "r": "E", "ɹ": "E",
    # wide open
    "ɑː": "D", "ɑ": "D", "a": "D", "aɪ": "D", "aʊ": "D", "æ": "D", "ʌ": "D",
    # open
    "ɛ": "C", "e": "C", "eɪ": "C", "ə": "C", "ɐ": "C", "ɪə": "C", "eə": "C", "ɔɪ": "E",
    # slightly open / teeth (most consonants, front vowels)
    "iː": "B", "i": "B", "ɪ": "B", "j": "B", "s": "B", "z": "B", "t": "B", "d": "B", "n": "B", "k": "B",
    "ɡ": "B", "g": "B", "ŋ": "B", "h": "B", "θ": "B", "ð": "B", "ɾ": "B", "ʔ": "B",
    # tongue
    "l": "H", "ɫ": "H",
}
# relative durations per viseme class (vowel-heavy visemes last longer)
WEIGHT = {"A": 0.8, "B": 0.75, "C": 1.15, "D": 1.3, "E": 1.2, "F": 1.1, "G": 0.85, "H": 0.85, "X": 1.0}
# viseme -> mouth channels (0..1)
SHAPE = {
    "X": dict(jaw=0.0, mouth_open=0.0, mouth_wide=0.0, mouth_round=0.0, lips_press=0.15, lip_lower_tuck=0.0),
    "A": dict(jaw=0.02, mouth_open=0.0, mouth_wide=0.0, mouth_round=0.05, lips_press=0.9, lip_lower_tuck=0.0),
    "B": dict(jaw=0.18, mouth_open=0.2, mouth_wide=0.45, mouth_round=0.0, lips_press=0.0, lip_lower_tuck=0.0),
    "C": dict(jaw=0.42, mouth_open=0.5, mouth_wide=0.25, mouth_round=0.0, lips_press=0.0, lip_lower_tuck=0.0),
    "D": dict(jaw=0.8, mouth_open=0.85, mouth_wide=0.1, mouth_round=0.0, lips_press=0.0, lip_lower_tuck=0.0),
    "E": dict(jaw=0.45, mouth_open=0.45, mouth_wide=0.0, mouth_round=0.45, lips_press=0.0, lip_lower_tuck=0.0),
    "F": dict(jaw=0.2, mouth_open=0.2, mouth_wide=0.0, mouth_round=0.95, lips_press=0.0, lip_lower_tuck=0.0),
    "G": dict(jaw=0.12, mouth_open=0.1, mouth_wide=0.15, mouth_round=0.0, lips_press=0.0, lip_lower_tuck=0.9),
    "H": dict(jaw=0.32, mouth_open=0.35, mouth_wide=0.2, mouth_round=0.0, lips_press=0.0, lip_lower_tuck=0.0),
}
CHANNELS = list(SHAPE["X"].keys())

# ---- Category 1.1: fine viseme set used by the in-game face rig (game/characters/face.py)
VISEMES2 = ["rest", "A", "E", "I", "O", "U", "MBP", "FV", "L", "SZ", "TH", "WQ", "ETC"]
VIS2_OF = {
    "p": "MBP", "b": "MBP", "m": "MBP",
    "f": "FV", "v": "FV",
    "θ": "TH", "ð": "TH",
    "l": "L", "ɫ": "L",
    "s": "SZ", "z": "SZ", "ʃ": "SZ", "ʒ": "SZ", "tʃ": "SZ", "dʒ": "SZ",
    "w": "WQ", "r": "WQ", "ɹ": "WQ",
    "uː": "U", "u": "U", "ʊ": "U",
    "o": "O", "ɔː": "O", "ɔ": "O", "ɒ": "O",
    "ɑː": "A", "ɑ": "A", "a": "A", "æ": "A", "ʌ": "A",
    "ɛ": "E", "e": "E", "ə": "E", "ɐ": "E", "ɜː": "E", "ɝ": "E", "ɚ": "E", "ɪə": "E", "eə": "E",
    "iː": "I", "i": "I", "ɪ": "I", "j": "I",
    "t": "ETC", "d": "ETC", "n": "ETC", "k": "ETC", "ɡ": "ETC", "g": "ETC", "ŋ": "ETC", "h": "ETC",
    "ɾ": "ETC", "ʔ": "ETC",
}
DIPHTHONG = {"aɪ": ("A", "I"), "aʊ": ("A", "U"), "eɪ": ("E", "I"), "oʊ": ("O", "U"), "əʊ": ("O", "U"),
             "ɔɪ": ("O", "I")}
# how strongly loudness scales the shape (open vowels follow the voice; closures do not)
LOUD_SCALED = {"A", "E", "O", "I", "U", "ETC", "L", "TH"}
# lip rounding and closures are anticipated (coarticulation): they start before the phoneme
ANTICIPATE = {"WQ": 0.65, "U": 0.55, "O": 0.45, "MBP": 0.5, "FV": 0.45}


# ------------------------------------------------------------------ audio
def load_audio(path: Path, sr=16000) -> np.ndarray:
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768.0


def envelope(x: np.ndarray, sr=16000, rate=100) -> np.ndarray:
    hop = sr // rate
    n = len(x) // hop
    frames = x[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    return rms


def voiced_spans(env: np.ndarray, rate=100, min_gap=0.14, min_len=0.06):
    peak = np.percentile(env, 98)
    hi, lo = peak * 0.14, peak * 0.07
    spans, on, start = [], False, 0
    for i, v in enumerate(env):
        if not on and v > hi:
            on, start = True, i
        elif on and v < lo:
            on = False
            spans.append([start, i])
    if on:
        spans.append([start, len(env)])
    merged = []
    for s in spans:
        if merged and (s[0] - merged[-1][1]) / rate < min_gap:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    return [(a / rate, b / rate) for a, b in merged if (b - a) / rate >= min_len]


# ------------------------------------------------------------------ text
def phonemize(text: str, voice="en-us"):
    """-> list of words, each a list of IPA phoneme strings."""
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    clean = text.replace("...", ", ").replace("—", ", ").replace("'", "'")
    if exe:
        ipa = subprocess.run([exe, "-q", "--ipa", "-v", voice, clean], capture_output=True, text=True).stdout
    else:  # crude fallback: letters as phonemes
        ipa = clean.lower()
    words = []
    keys = sorted(VISEME_OF, key=len, reverse=True)
    for w in ipa.replace("\n", " ").split():
        w = w.replace("ˈ", "").replace("ˌ", "").replace("ː", "ː").strip(",.!?;:")
        ph, i = [], 0
        while i < len(w):
            for k in keys:
                if w.startswith(k, i):
                    ph.append(k)
                    i += len(k)
                    break
            else:
                if w[i].isalpha():
                    ph.append(w[i])
                i += 1
        if ph:
            words.append(ph)
    return words


# ------------------------------------------------------------------ alignment
def split_phrases(text: str):
    import re
    parts = [p.strip() for p in re.split(r"(?:\.\.\.|[.,!?;:—])", text) if p.strip()]
    return parts or [text]


def _merge_spans(spans, k):
    spans = [list(s) for s in spans]
    while len(spans) > k:
        gaps = [spans[i + 1][0] - spans[i][1] for i in range(len(spans) - 1)]
        i = int(np.argmin(gaps))
        spans[i] = [spans[i][0], spans[i + 1][1]]
        del spans[i + 1]
    return [tuple(s) for s in spans]


def _layout(words, a, b):
    """Phonemes of `words` laid out inside [a, b] by class weight."""
    flat = [p for w in words for p in w]
    if not flat:
        return []
    pw = [WEIGHT[VISEME_OF.get(p, "B")] for p in flat]
    s = sum(pw)
    out, t = [], a
    for p, wgt in zip(flat, pw):
        d = (b - a) * wgt / s
        out.append((t, VISEME_OF.get(p, "B"), d, p))
        t += d
    return out


def align(phrases_words, spans):
    """phrases_words: list of phrases, each a list of words (list of phonemes).
    Returns [(t, viseme, duration)] (Category 1 API); see align_ph for the phoneme-carrying variant."""
    return [(t, v, d) for t, v, d, _ in align_ph(phrases_words, spans)]


def align_ph(phrases_words, spans):
    """As align(), but each entry also carries its IPA phoneme: (t, viseme, duration, phoneme)."""
    phrases = [p for p in phrases_words if p]
    if not spans or not phrases:
        return []
    # make the counts agree: merge closest spans, or merge adjacent phrases
    if len(spans) > len(phrases):
        spans = _merge_spans(spans, len(phrases))
    while len(phrases) > len(spans):
        sizes = [sum(len(w) for w in p) for p in phrases]
        i = int(np.argmin([sizes[j] + sizes[j + 1] for j in range(len(sizes) - 1)]))
        phrases[i] = phrases[i] + phrases[i + 1]
        del phrases[i + 1]
    out = []
    for words, (a, b) in zip(phrases, spans):
        out += _layout(words, a, b)
    return out


def curves(timeline, env, duration, rate=100):
    n = int(np.ceil(duration * FPS)) + 1
    target = {c: np.zeros(n) for c in CHANNELS}
    vis = ["X"] * n
    for t, v, d, *_ in timeline:
        i0, i1 = int(t * FPS), max(int((t + d) * FPS), int(t * FPS) + 1)
        for i in range(i0, min(i1, n)):
            vis[i] = v
    # loudness at each frame (0..1)
    loud = np.interp(np.arange(n) / FPS, np.arange(len(env)) / rate, env / (np.percentile(env, 98) + 1e-9))
    loud = np.clip(loud, 0, 1.3)
    for i in range(n):
        sh = SHAPE[vis[i]]
        k = 0.45 + 0.55 * min(1.0, loud[i]) if vis[i] != "X" else 1.0
        for c in CHANNELS:
            val = sh[c] * (k if c in ("jaw", "mouth_open") else 1.0)
            target[c][i] = val
    # coarticulation: anticipate the next shape slightly, then asymmetric smoothing
    out = {}
    for c in CHANNELS:
        tg = target[c]
        tg = np.maximum(tg, np.roll(tg, -2) * 0.6) if c in ("lips_press", "mouth_round", "lip_lower_tuck") else tg
        y = np.zeros(n)
        v = 0.0
        for i in range(n):
            a = 0.55 if tg[i] > v else 0.32          # open fast, close slower
            v += (tg[i] - v) * a
            y[i] = v
        out[c] = y
    frames = [{c: round(float(out[c][i]), 3) for c in CHANNELS} for i in range(n)]
    changes, last = [], None
    for i, v in enumerate(vis):
        if v != last:
            changes.append([round(i / FPS, 3), v])
            last = v
    return frames, changes


def viseme_weights(timeline, env, duration, rate=100):
    """Fine viseme weights per frame (dict viseme -> weight), coarticulated.
    Diphthongs are split in two targets; rounding/closures are anticipated; every
    channel uses asymmetric attack/release so shapes overlap like real speech."""
    n = int(np.ceil(duration * FPS)) + 1
    V = {v: np.zeros(n) for v in VISEMES2}
    loud = np.interp(np.arange(n) / FPS, np.arange(len(env)) / rate, env / (np.percentile(env, 98) + 1e-9))
    loud = np.clip(loud, 0, 1.3)
    targets = []
    for t, _v, d, ph in timeline:
        if ph in DIPHTHONG:
            a_, b_ = DIPHTHONG[ph]
            targets += [(t, a_, d * 0.55), (t + d * 0.55, b_, d * 0.45)]
        else:
            targets.append((t, VIS2_OF.get(ph, "ETC"), d))
    speaking = np.zeros(n, bool)
    for t, v, d in targets:
        i0 = int(round(t * FPS))
        i1 = max(int(round((t + d) * FPS)), i0 + 1)
        pre = ANTICIPATE.get(v, 0.0)
        if pre:
            for k in (1, 2):
                if 0 <= i0 - k < n:
                    V[v][i0 - k] = max(V[v][i0 - k], pre / k)
        for i in range(max(0, i0), min(i1, n)):
            g = 1.0
            if v in LOUD_SCALED:
                g = 0.5 + 0.5 * min(1.0, loud[i] * 1.1)
            V[v][i] = max(V[v][i], g)
            speaking[i] = True
    V["rest"][~speaking] = 1.0
    out = {}
    for v, tg in V.items():
        y = np.zeros(n)
        cur = 0.0
        att, rel = (0.75, 0.45) if v in ("MBP", "FV") else (0.55, 0.32)
        for i in range(n):
            cur += (tg[i] - cur) * (att if tg[i] > cur else rel)
            y[i] = cur
        out[v] = y
    frames = []
    for i in range(n):
        tot = sum(out[v][i] for v in VISEMES2) + 1e-6
        fr = {v: round(float(out[v][i] / max(1.0, tot)), 3) for v in VISEMES2 if out[v][i] > 0.02}
        frames.append(fr)
    return frames, [[round(t, 3), v, round(d, 3)] for t, v, d in targets]


def process(audio: Path, text: str, out: Path, voice="en-us") -> dict:
    x = load_audio(audio)
    env = envelope(x)
    duration = len(x) / 16000.0
    spans = voiced_spans(env)
    phrases = [phonemize(ph, voice) for ph in split_phrases(text)]
    tl = align_ph(phrases, spans)
    frames, vis = curves(tl, env, duration)
    vframes, vtargets = viseme_weights(tl, env, duration)
    data = dict(fps=FPS, duration=round(duration, 3), text=text, voiced_spans=[[round(a, 3), round(b, 3)] for a, b in spans],
                phonemes=[[round(t, 3), v, round(d, 3), ph] for t, v, d, ph in tl], visemes=vis, frames=frames,
                viseme_set=VISEMES2, viseme_targets=vtargets, vis=vframes)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data))
    return data


def main(argv):
    if argv and argv[0] == "--all":
        lines = json.loads((ROOT / "content" / "dialogue" / "chapter1.json").read_text())
        for lid, info in lines.items():
            if lid.startswith("_"):
                continue
            a = ROOT / "content" / "audio" / "voice" / f"{lid}.ogg"
            raw = ROOT / "content" / "_cache" / "audio" / f"{lid}.wav"   # undistorted source if present
            src = raw if raw.exists() else a
            if not src.exists():
                continue
            d = process(src, info["text"], ROOT / "content" / "dialogue" / "visemes" / f"{lid}.json")
            print(f"{lid:16s} {d['duration']:5.2f}s spans={len(d['voiced_spans'])} phonemes={len(d['phonemes'])}")
        return 0
    audio, text, out = Path(argv[0]), argv[1], Path(argv[2])
    voice = argv[argv.index("--voice") + 1] if "--voice" in argv else "en-us"
    d = process(audio, text, out, voice)
    print(json.dumps({k: d[k] for k in ("duration", "voiced_spans")}), len(d["phonemes"]), "phonemes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
