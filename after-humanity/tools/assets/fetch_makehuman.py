#!/usr/bin/env python3
"""Fetch the CC0 MakeHuman assets used to rebuild the characters (Directive 02).

Assets (base mesh hm08, default skeleton + weights, face pose units, high-poly
eyes, compiled shape targets) are released under CC0 1.0 by the MakeHuman
project (see makehuman LICENSE.md, section C).  Only asset data is used; no
MakeHuman program code is executed or redistributed.

    python3 tools/assets/fetch_makehuman.py      -> content/_cache/makehuman/
"""
from __future__ import annotations

import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "content" / "_cache" / "makehuman"
RAW = "https://raw.githubusercontent.com/makehumancommunity/makehuman/master/"
FILES = [
    "LICENSE.md",
    "makehuman/data/3dobjs/base.obj",
    "makehuman/data/rigs/default.mhskel",
    "makehuman/data/rigs/default_weights.mhw",
    "makehuman/data/poseunits/face-poseunits.bvh",
    "makehuman/data/poseunits/face-poseunits.json",
    "makehuman/data/eyes/high-poly/high-poly.obj",
    "makehuman/data/eyes/high-poly/high-poly.mhclo",
]
# compiled shape targets ship inside the PyPI wheel (data only)
WHEEL = ("https://files.pythonhosted.org/packages/52/7b/d3d997e4b8ee3b16af4d5e9ff5994af82c6467db18fa50e535bb057ff077/"
         "makehuman-1.3.2-py3-none-any.whl")


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        dst = OUT / Path(f).name
        if not dst.exists():
            dst.write_bytes(get(RAW + f))
        print(f"{dst.name:28s} {dst.stat().st_size:>10d}  sha1 {hashlib.sha1(dst.read_bytes()).hexdigest()[:12]}")
    tg = OUT / "targets.npz"
    if not tg.exists():
        z = zipfile.ZipFile(io.BytesIO(get(WHEEL)))
        tg.write_bytes(z.read("makehuman/data/targets.npz"))
    print(f"{tg.name:28s} {tg.stat().st_size:>10d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
