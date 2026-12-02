#!/usr/bin/env python3
"""Cut a highlights reel from a full recorded playthrough.

    python3 tools/make_highlights.py FULL.mp4 OUT.mp4 START-END [START-END ...]   (seconds)

Segments are re-encoded and concatenated with short crossfades-free hard cuts.
"""
import subprocess
import sys
import tempfile
from pathlib import Path


def main(argv):
    src, out = argv[0], argv[1]
    segs = [tuple(float(x) for x in s.split("-")) for s in argv[2:]]
    tmp = Path(tempfile.mkdtemp())
    parts = []
    for i, (a, b) in enumerate(segs):
        p = tmp / f"part{i:02d}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a}", "-to", f"{b}", "-i", src,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
                        "-af", "afade=t=in:d=0.3", str(p)], check=True)
        parts.append(p)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", out],
                   check=True)
    print("highlights:", out)


if __name__ == "__main__":
    main(sys.argv[1:])
