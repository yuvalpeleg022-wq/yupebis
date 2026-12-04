"""Chapter 2 (Northgate street) render/update benchmark for each preset and resolution.

    python3 tools/bench/c2_perf_report.py [--frames 40]

Each configuration runs tools/showcase/c2_shots.py --bench-frames N --no-save in its own process under its own
Xvfb display (fresh GL state).  At each of the nine street spots the running game is timed for N full frames
(AI, crowd, FX, post, render).  Writes profiling/c2_bench_<stamp>.json and a Markdown table.
These are software-rendering numbers when the renderer is llvmpipe (the renderer string is recorded).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = [("low", "1280x720"), ("medium", "1280x720"), ("high", "1280x720"),
           ("low", "1920x1080"), ("medium", "1920x1080"), ("high", "1920x1080")]
SPOTS = ["terrace_edge", "steps_down", "kessler_north", "kessler_vista", "triage", "jam", "crowd", "gate3", "look_back"]


def main():
    frames = sys.argv[sys.argv.index("--frames") + 1] if "--frames" in sys.argv else "40"
    rows = []
    for q, res in CONFIGS:
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24", sys.executable,
               str(ROOT / "tools/showcase/c2_shots.py"), "--quality", q, "--res", res, "--bench-frames", frames,
               "--no-save", "--out", str(ROOT / "profiling" / "c2_bench_tmp")]
        t0 = time.time()
        out = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT).stdout
        line = next((l for l in out.splitlines() if l.startswith("BENCH ")), None)
        if line:
            r = json.loads(line[6:])
            r["wall_s"] = round(time.time() - t0, 1)
            rows.append(r)
            print(f"{q} {res}: mean {r['mean_ms']} ms ({1000.0 / r['mean_ms']:.1f} fps)", flush=True)
        else:
            print(f"{q} {res}: no result", flush=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    (ROOT / "profiling").mkdir(exist_ok=True)
    (ROOT / "profiling" / f"c2_bench_{stamp}.json").write_text(json.dumps(rows, indent=1))
    md = ["| Preset | Resolution | " + " | ".join(SPOTS) + " | Mean ms | Mean FPS | Worst p95 ms | RSS MB |",
          "|---|---|" + "---|" * len(SPOTS) + "---|---|---|---|"]
    for r in rows:
        sp = r["spots"]
        md.append(f"| {r['quality']} | {r['res']} | " + " | ".join(str(sp[s]["mean_ms"]) for s in SPOTS) +
                  f" | {r['mean_ms']} | {1000.0 / r['mean_ms']:.1f} | {max(v['p95_ms'] for v in sp.values())} | "
                  f"{max(v['rss_mb'] for v in sp.values())} |")
    (ROOT / "profiling" / f"c2_bench_{stamp}.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    print("renderer:", rows[0]["renderer"] if rows else "?")


if __name__ == "__main__":
    main()
