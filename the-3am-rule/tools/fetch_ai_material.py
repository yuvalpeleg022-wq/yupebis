#!/usr/bin/env python3
"""Download 3D AI Studio (Patina text-to-material) PBR map sets into content/textures/<name>/ and record them.

    python3 tools/fetch_ai_material.py            # every entry in MATERIALS
The connector's material result lists one URL per map; they follow
  s.3daistudio.com/media/thumbnails/<prompt without punctuation, first 40 chars, spaces -> _>_Patina_<label[:8]>_<task[:12]>[_<i>].png
which is reproduced here and verified by HTTP 200 + PNG signature. Maps: basecolor, normal, roughness, height.
"""
import hashlib, json, re, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATERIALS = {
 "denim": ("03112c5a-320c-4212-af27-647f8007d8df", "Realistic worn indigo denim fabric, visible diagonal twill weave"),
 "cotton_shirt": ("aca3a29d-0c2b-4812-9ddb-43a47d82814a", "Realistic soft cotton shirt fabric in muted grey-blue"),
 "jacket_canvas": ("f5daa327-e7c6-4bf1-bf05-643c35838e83", "Realistic dark charcoal waxed cotton canvas jacket fabric"),
 "wet_asphalt": ("ef7d4789-d0eb-41e3-844d-7ea76e0c0361", "Realistic wet dark asphalt road surface at night"),
 "concrete_sidewalk": ("b0c22ea8-d9bd-415f-aa9d-9403d4fac9c7", "Realistic weathered concrete sidewalk slab, broom finish"),
 "lawn": ("78508a46-9bf9-44ce-8947-bcd88925e788", "Realistic short suburban lawn grass, slightly uneven"),
 "oak_floor": ("16000d03-2cd0-4c9e-a4d6-2d73e0848804", "Realistic oak hardwood floor planks, medium brown"),
 "painted_wall": ("c713a9ba-93db-4bb9-94cd-39f1993d12f6", "Realistic painted interior plaster wall, off-white eggshell"),
 "ceramic_tile": ("9216754a-cd1c-429b-94e6-e2c301c2b2c8", "Realistic white ceramic square bathroom tiles 15 cm"),
 "carpet": ("4c9e6fc9-1c9f-4dc0-8f5d-ae4722a61cec", "Realistic dull beige low-pile carpet, slightly worn, tileable"),
 "wood_siding": ("62192bdc-290b-4bc2-a0d5-b02fd6b81447", "Realistic painted horizontal wooden lap siding, muted"),
 "rib_knit": ("66e7999a-4711-490c-8539-cced771c4001", "Close-up of dark charcoal 2x2 rib knit fabric, tight vertical knitted ribs as used on bomber jacket waistbands"),
 "soil": ("47dc979d-dbe3-422f-8429-81cb6ec51b20", "Realistic dark garden soil with mulch and small wet leaves"),
}
MAPS = [("basecolor", 1), ("normal", 2), ("roughness", 3), ("height", 5)]


def slugs(p):
    """Candidate slugs: the server's exact rule is not documented; both observed variants are tried."""
    a = re.sub(r"[^A-Za-z0-9 ]", "", p)[:40].replace(" ", "_").strip("_")   # punctuation dropped first
    b = re.sub(r"[^A-Za-z0-9]+", "_", p[:40]).strip("_")                   # truncate, then replace
    c = " ".join(re.sub(r"[^A-Za-z0-9]", " ", p).split())[:40].replace(" ", "_").strip("_")  # punct -> space
    return list(dict.fromkeys([c, a, b]))


def main():
    man_p = ROOT / "content/textures/manifest.json"
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    for name, (tid, prompt) in MATERIALS.items():
        d = ROOT / "content/textures" / name
        d.mkdir(parents=True, exist_ok=True)
        rec = {"task_id": tid, "prompt_start": prompt, "source": "3D AI Studio Patina text-to-material (owner account)", "maps": {}}
        for label, i in MAPS:
            data, err = None, None
            for sl in slugs(prompt):
                url = f"https://s.3daistudio.com/media/thumbnails/{sl}_Patina_{label[:8]}_{tid.replace('-', '')[:12]}_{i}.png"
                try:
                    data = urllib.request.urlopen(url, timeout=120).read()
                    break
                except Exception as e:  # noqa: BLE001
                    err = e
            if data is None:
                rec["maps"][label] = f"FAILED {err}"
                continue
            assert data[:8] == b"\x89PNG\r\n\x1a\n", url
            (d / f"{label}.png").write_bytes(data)
            rec["maps"][label] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()[:16]}
        man[name] = rec
        print(name, {k: ("ok" if isinstance(v, dict) else v) for k, v in rec["maps"].items()})
    man_p.write_text(json.dumps(man, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
