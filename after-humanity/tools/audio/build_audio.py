#!/usr/bin/env python3
"""Download the 3D AI Studio audio generations and convert them for the game.

    python3 tools/audio/build_audio.py

Sources: tools/audio/audio_sources.tsv (id, kind, url).  Raw WAVs are cached in
content/_cache/audio; game files are written as Ogg Vorbis:
  content/audio/voice/<id>.ogg     mono (positional / dialogue)
  content/audio/sfx/<id>.ogg       mono (positional)
  content/audio/ambience/<id>.ogg  stereo loops (ids starting with amb_)

Special processing:
  rec_01  -> the opening recorder message.  Daniel's own take, deliberately
            disguised (pitch shift, telephone band, tape wow, bit-crush, hiss)
            so the player cannot recognise the voice (CANON §6).
"""
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools" / "audio" / "audio_sources.tsv"
CACHE = ROOT / "content" / "_cache" / "audio"
OUT = ROOT / "content" / "audio"

RECORDER_FILTER = (
    "[0:a]aresample=44100,asetrate=44100*0.92,aresample=44100,atempo=1.087,"
    "highpass=f=300,lowpass=f=3300,vibrato=f=4.2:d=0.10,"
    "acrusher=bits=9:mix=0.35:mode=log,volume=1.6[v];"
    "[1:a]highpass=f=1200,lowpass=f=6000,volume=0.5[n];"
    "[v][n]amix=inputs=2:duration=first:normalize=0,apad=pad_dur=0.4"
)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    rows = [l.split("\t") for l in SRC.read_text().splitlines() if l.strip() and not l.startswith("#")]
    for rid, kind, url in rows:
        raw = CACHE / f"{rid}.wav"
        if not raw.exists():
            urllib.request.urlretrieve(url.strip(), raw)
        if rid.startswith("amb_"):
            dst, ch = OUT / "ambience" / f"{rid}.ogg", "2"
        elif kind == "voice":
            dst, ch = OUT / "voice" / f"{rid}.ogg", "1"
        else:
            dst, ch = OUT / "sfx" / f"{rid}.ogg", "1"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rid == "rec_01":
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-f", "lavfi",
                 "-i", "anoisesrc=color=pink:amplitude=0.035:sample_rate=44100",
                 "-filter_complex", RECORDER_FILTER, "-ac", "1", "-c:a", "libvorbis", "-q:a", "5", str(dst)])
        else:
            af = "loudnorm=I=-18:TP=-1.5:LRA=11" if kind == "voice" else "anull"
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", af, "-ar", "44100",
                 "-ac", ch, "-c:a", "libvorbis", "-q:a", "4", str(dst)])
        print("audio", rid, "->", dst.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
