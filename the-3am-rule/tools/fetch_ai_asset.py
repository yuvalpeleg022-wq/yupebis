#!/usr/bin/env python3
"""Download one finished 3D AI Studio generation into content/source/ai/ and record it in the asset manifest.

    python3 tools/fetch_ai_asset.py NAME TASK_ID MODEL_URL [--model "Prism 3.1"] [--prompt "..."]

The MCP connector returns the model_url (object storage); this script fetches it with the standard library,
records size + sha256, and appends/updates content/source/ai/manifest.json (source of truth for licence records:
3D AI Studio outputs are cleared for commercial use by the account owner's paid plan).
Raw downloads are the *source* stage only; game-ready files are produced by tools/refine_asset.py.
"""
import argparse, hashlib, json, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DST = ROOT / "content/source/ai"
MAN = DST / "manifest.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("task_id"); ap.add_argument("url")
    ap.add_argument("--model", default="Prism 3.1"); ap.add_argument("--prompt", default="")
    a = ap.parse_args()
    DST.mkdir(parents=True, exist_ok=True)
    ext = Path(a.url.split("?")[0]).suffix or ".glb"
    out = DST / f"{a.name}{ext}"
    with urllib.request.urlopen(a.url, timeout=600) as r:
        data = r.read()
    out.write_bytes(data)
    man = json.loads(MAN.read_text()) if MAN.exists() else {}
    man[a.name] = {"file": str(out.relative_to(ROOT)), "task_id": a.task_id, "model": a.model, "prompt": a.prompt,
                   "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                   "source": "3D AI Studio (owner account, paid MONTHLY_STUDIO plan)",
                   "licence": "3D AI Studio generation, commercial use per plan", "fetched": time.strftime("%Y-%m-%d %H:%M")}
    MAN.write_text(json.dumps(man, indent=1, sort_keys=True))
    print(json.dumps({"ok": True, "name": a.name, "bytes": len(data)}))


if __name__ == "__main__":
    main()
