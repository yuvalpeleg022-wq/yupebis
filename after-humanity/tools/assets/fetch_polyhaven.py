#!/usr/bin/env python3
"""Fetch the CC0 Poly Haven textures and models used by AFTER HUMANITY.

Raw downloads go to content/_cache/polyhaven (git-ignored).  The Blender
build step (tools/blender/build_level.py) and tools/assets/optimize_assets.py
turn them into the optimised, committed game assets.

All Poly Haven assets are CC0 (public domain): https://polyhaven.com/license
Usage:  python3 tools/assets/fetch_polyhaven.py [--res 1k]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "content" / "_cache" / "polyhaven"
MANIFEST = ROOT / "tools" / "assets" / "polyhaven_manifest.json"

API = "https://api.polyhaven.com"
UA = {"User-Agent": "after-humanity-asset-fetcher/1.0"}

# map name in API -> short name on disk
TEX_MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough", "AO": "ao", "Metal": "metal"}


def get_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url: str, dest: Path, retries: int = 4) -> int:
    if dest.exists() and dest.stat().st_size > 0:
        return dest.stat().st_size
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(str(dest) + ".part", "wb") as f:
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(str(dest) + ".part", dest)
            return dest.stat().st_size
        except Exception as exc:  # network hiccup: back off and retry
            print(f"  retry {attempt + 1} for {url}: {exc}", file=sys.stderr)
            time.sleep(2 ** attempt)
    raise RuntimeError(f"failed to download {url}")


def fetch_texture(asset: str, res: str) -> dict:
    files = get_json(f"{API}/files/{asset}")
    out = {}
    for api_name, short in TEX_MAPS.items():
        entry = files.get(api_name, {}).get(res, {})
        fmt = entry.get("jpg") or entry.get("png")
        if not fmt:
            continue
        ext = "jpg" if "jpg" in entry else "png"
        dest = CACHE / "textures" / asset / f"{asset}_{short}_{res}.{ext}"
        download(fmt["url"], dest)
        out[short] = str(dest.relative_to(ROOT))
    return out


def fetch_model(asset: str, res: str) -> dict:
    files = get_json(f"{API}/files/{asset}")
    gl = files.get("gltf", {}).get(res, {}).get("gltf")
    if not gl:
        return {}
    base = CACHE / "models" / asset
    main = base / Path(gl["url"]).name
    download(gl["url"], main)
    for rel, inc in gl.get("include", {}).items():
        download(inc["url"], base / rel)
    return {"gltf": str(main.relative_to(ROOT))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="1k")
    args = ap.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    results = {"textures": {}, "models": {}}
    with ThreadPoolExecutor(max_workers=4) as pool:
        tex_jobs = {a: pool.submit(fetch_texture, a, args.res) for a in manifest["textures"]}
        mdl_jobs = {a: pool.submit(fetch_model, a, args.res) for a in manifest["models"]}
        for a, j in tex_jobs.items():
            try:
                results["textures"][a] = j.result()
                print("texture", a, "ok")
            except Exception as exc:
                print("texture", a, "FAILED", exc, file=sys.stderr)
        for a, j in mdl_jobs.items():
            try:
                results["models"][a] = j.result()
                print("model", a, "ok")
            except Exception as exc:
                print("model", a, "FAILED", exc, file=sys.stderr)
    (CACHE / "index.json").write_text(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
