"""Frame-time / memory profiler.  Writes JSON reports to profiling/."""
from __future__ import annotations

import json
import os
import resource
import time
from pathlib import Path

from ..config import PROFILE_DIR


def rss_mb() -> float:
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


class FrameProfiler:
    def __init__(self, label: str = "session") -> None:
        self.label = label
        self.frames_ms: list[float] = []
        self.samples: list[dict] = []     # one per second
        self._sec_frames: list[float] = []
        self._sec_start = time.perf_counter()
        self._last = None
        self.start_wall = time.time()
        self.context = {}

    def tick(self, tag: str = "") -> None:
        now = time.perf_counter()
        if self._last is not None:
            ms = (now - self._last) * 1000.0
            self.frames_ms.append(ms)
            self._sec_frames.append(ms)
        self._last = now
        if now - self._sec_start >= 1.0 and self._sec_frames:
            fr = sorted(self._sec_frames)
            self.samples.append(dict(t=round(time.time() - self.start_wall, 2), tag=tag,
                                     fps=round(len(fr) / (now - self._sec_start), 1),
                                     avg_ms=round(sum(fr) / len(fr), 2), max_ms=round(fr[-1], 2),
                                     rss_mb=round(rss_mb(), 1)))
            self._sec_frames = []
            self._sec_start = now

    def summary(self) -> dict:
        fr = sorted(self.frames_ms[30:]) or [0.0]   # ignore warm-up frames
        avg = sum(fr) / len(fr)
        return dict(
            frames=len(fr), avg_ms=round(avg, 2), avg_fps=round(1000.0 / avg, 1) if avg else 0,
            p50_ms=round(percentile(fr, 0.5), 2), p95_ms=round(percentile(fr, 0.95), 2),
            p99_ms=round(percentile(fr, 0.99), 2), max_ms=round(fr[-1], 2),
            fps_1pct_low=round(1000.0 / percentile(fr, 0.99), 1) if fr[-1] else 0,
            rss_mb_now=round(rss_mb(), 1),
            rss_mb_peak=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1),
        )

    def write(self, extra: dict | None = None) -> Path:
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        p = PROFILE_DIR / f"{self.label}_{stamp}.json"
        data = dict(label=self.label, summary=self.summary(), per_second=self.samples,
                    context=self.context, pid=os.getpid())
        if extra:
            data.update(extra)
        p.write_text(json.dumps(data, indent=1))
        return p
