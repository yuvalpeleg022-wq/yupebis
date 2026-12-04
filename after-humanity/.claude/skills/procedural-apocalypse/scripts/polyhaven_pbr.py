#!/usr/bin/env python3
"""Download one CC0 Poly Haven texture set (diffuse, GL normal, roughness, AO) with MD5 verification.

    python3 polyhaven_pbr.py ASSET_ID OUT_DIR [--res 1k]

Writes OUT_DIR/<asset>_{diff,nor,rough,ao}_<res>.jpg and OUT_DIR/<asset>_polyhaven.json (source URLs, md5,
authors, licence note).  Standard library only.  Production downloads belong in content/_cache/polyhaven via
tools/assets/fetch_polyhaven.py; this script is for sandboxes and one-off look-dev.
"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

API = "https://api.polyhaven.com"
UA = {"User-Agent": "after-humanity-toolchain/1.0"}
MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough", "AO": "ao"}


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def fetch(asset, out, res="1k"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = get_json(f"{API}/files/{asset}")
    info = get_json(f"{API}/info/{asset}")
    rec = {"asset": asset, "res": res, "authors": info.get("authors"), "licence": "CC0 (Poly Haven)", "maps": {}}
    for key, short in MAPS.items():
        if key not in files or res not in files[key]:
            continue
        f = files[key][res]["jpg"]
        dest = out / f"{asset}_{short}_{res}.jpg"
        if not (dest.exists() and hashlib.md5(dest.read_bytes()).hexdigest() == f["md5"]):
            with urllib.request.urlopen(urllib.request.Request(f["url"], headers=UA), timeout=120) as r:
                dest.write_bytes(r.read())
        md5 = hashlib.md5(dest.read_bytes()).hexdigest()
        if md5 != f["md5"]:
            raise SystemExit(f"md5 mismatch for {dest.name}")
        rec["maps"][short] = {"file": dest.name, "url": f["url"], "md5": md5, "bytes": dest.stat().st_size}
    (out / f"{asset}_polyhaven.json").write_text(json.dumps(rec, indent=1))
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("asset")
    ap.add_argument("out")
    ap.add_argument("--res", default="1k")
    a = ap.parse_args()
    r = fetch(a.asset, a.out, a.res)
    print(json.dumps({k: v["bytes"] for k, v in r["maps"].items()}))
    sys.exit(0 if r["maps"] else 1)
