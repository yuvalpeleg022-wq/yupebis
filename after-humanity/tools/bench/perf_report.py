"""Run render benchmarks for each preset/resolution and write profiling/bench_*.json + a Markdown table.

    python3 tools/bench/perf_report.py [--frames 30]
Each configuration runs in its own process under its own Xvfb display (fresh GL state).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = [("low", "1280x720"), ("medium", "1280x720"), ("high", "1280x720"),
           ("low", "1920x1080"), ("medium", "1920x1080"), ("high", "1920x1080")]


def main():
    frames = sys.argv[sys.argv.index("--frames") + 1] if "--frames" in sys.argv else "30"
    rows = []
    for q, res in CONFIGS:
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24", sys.executable, str(ROOT / "tools/bench/render_bench.py"),
               "--quality", q, "--res", res, "--frames", frames, "--power", "--flashlight"]
        out = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT).stdout
        line = next((l for l in out.splitlines() if l.startswith("BENCH ")), None)
        if line:
            rows.append(json.loads(line[6:]))
            print(line, flush=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    (ROOT / "profiling").mkdir(exist_ok=True)
    (ROOT / "profiling" / f"bench_{stamp}.json").write_text(json.dumps(rows, indent=1))
    md = ["| Preset | Resolution | Recovery | Reception | Maintenance | Quarantine | Avg ms | Avg FPS |",
          "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        m = r["ms"]
        md.append(f"| {r['quality']} | {r['res']} | {m['recovery_room']} | {m['reception']} | {m['maintenance']} | "
                  f"{m['quarantine']} | {r['avg_ms']} | {r['fps']} |")
    (ROOT / "profiling" / f"bench_{stamp}.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
