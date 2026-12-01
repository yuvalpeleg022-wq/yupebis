"""2-D navigation grid with A* and line-of-sight path smoothing (pure logic, unit-tested).

Walkable = inside a room footprint, clear of body-height obstacles (inflated by
the agent radius).  Door openings are separate cell sets that are enabled or
disabled at runtime (locked doors block, unlocked doors are passable — the
agent pushes them open).
"""
from __future__ import annotations

import heapq
import math

import numpy as np

SQ2 = math.sqrt(2.0)


class NavGrid:
    def __init__(self, bounds, cell=0.25, agent_radius=0.3):
        self.x0, self.y0, self.x1, self.y1 = bounds
        self.cell = cell
        self.r = agent_radius
        self.w = int(math.ceil((self.x1 - self.x0) / cell))
        self.h = int(math.ceil((self.y1 - self.y0) / cell))
        self.base = np.zeros((self.w, self.h), dtype=bool)      # static walkability
        self.doors: dict[str, np.ndarray] = {}                   # door id -> boolean mask
        self.door_open: dict[str, bool] = {}
        self.walk = self.base.copy()

    # ------------------------------------------------------------ build
    def cell_of(self, x, y):
        return int((x - self.x0) / self.cell), int((y - self.y0) / self.cell)

    def center(self, i, j):
        return self.x0 + (i + 0.5) * self.cell, self.y0 + (j + 0.5) * self.cell

    def _rect_mask(self, x0, y0, x1, y1):
        i0, j0 = self.cell_of(x0, y0)
        i1, j1 = self.cell_of(x1, y1)
        i0, j0 = max(i0, 0), max(j0, 0)
        i1, j1 = min(i1, self.w - 1), min(j1, self.h - 1)
        return i0, j0, i1, j1

    def add_floor(self, rect):
        x0, y0, x1, y1 = rect
        i0, j0, i1, j1 = self._rect_mask(x0 + self.r, y0 + self.r, x1 - self.r, y1 - self.r)
        if i1 >= i0 and j1 >= j0:
            self.base[i0:i1 + 1, j0:j1 + 1] = True

    def block_box(self, cx, cy, hx, hy, heading_deg=0.0):
        """Block an (oriented) obstacle footprint, inflated by the agent radius."""
        a = math.radians(heading_deg)
        ca, sa = abs(math.cos(a)), abs(math.sin(a))
        ex = hx * ca + hy * sa + self.r
        ey = hx * sa + hy * ca + self.r
        i0, j0, i1, j1 = self._rect_mask(cx - ex, cy - ey, cx + ex, cy + ey)
        if i1 >= i0 and j1 >= j0:
            self.base[i0:i1 + 1, j0:j1 + 1] = False

    def add_door(self, did, x, y, wall, width, depth=0.7):
        m = np.zeros_like(self.base)
        hw = max(self.cell * 0.6, width / 2 - self.r - 0.03)     # true capsule clearance through the opening
        if wall == "x":
            i0, j0, i1, j1 = self._rect_mask(x - hw, y - depth, x + hw, y + depth)
        else:
            i0, j0, i1, j1 = self._rect_mask(x - depth, y - hw, x + depth, y + hw)
        if i1 >= i0 and j1 >= j0:
            m[i0:i1 + 1, j0:j1 + 1] = True
        self.doors[did] = m
        self.door_open[did] = False

    def set_door(self, did, passable: bool):
        self.door_open[did] = passable
        self.rebuild()

    def rebuild(self):
        w = self.base.copy()
        for did, m in self.doors.items():
            if self.door_open[did]:
                w |= m
        self.walk = w

    # ------------------------------------------------------------ queries
    def walkable(self, x, y) -> bool:
        i, j = self.cell_of(x, y)
        return 0 <= i < self.w and 0 <= j < self.h and bool(self.walk[i, j])

    def nearest_walkable(self, x, y, max_r=8):
        i, j = self.cell_of(x, y)
        if 0 <= i < self.w and 0 <= j < self.h and self.walk[i, j]:
            return i, j
        for r in range(1, max_r + 1):
            best = None
            for di in range(-r, r + 1):
                for dj in (-r, r) if abs(di) != r else range(-r, r + 1):
                    a, b = i + di, j + dj
                    if 0 <= a < self.w and 0 <= b < self.h and self.walk[a, b]:
                        d = di * di + dj * dj
                        if best is None or d < best[0]:
                            best = (d, a, b)
            if best:
                return best[1], best[2]
        return None

    def line_clear(self, a, b) -> bool:
        (i0, j0), (i1, j1) = a, b
        di, dj = abs(i1 - i0), abs(j1 - j0)
        si, sj = (1 if i1 > i0 else -1), (1 if j1 > j0 else -1)
        err = di - dj
        i, j = i0, j0
        while True:
            if not self.walk[i, j]:
                return False
            if (i, j) == (i1, j1):
                return True
            e2 = 2 * err
            if e2 > -dj:
                err -= dj
                i += si
            if e2 < di:
                err += di
                j += sj

    def find_path(self, start, goal, max_nodes=20000):
        """World-space start/goal -> list of world waypoints (smoothed) or None."""
        s = self.nearest_walkable(*start)
        g = self.nearest_walkable(*goal)
        if s is None or g is None:
            return None
        if s == g:
            return [self.center(*g)]
        walk = self.walk
        W, H = self.w, self.h
        openq = [(0.0, 0.0, s)]
        came = {s: None}
        cost = {s: 0.0}
        nbrs = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                (1, 1, SQ2), (1, -1, SQ2), (-1, 1, SQ2), (-1, -1, SQ2)]
        gi, gj = g
        expanded = 0
        while openq:
            _, c, cur = heapq.heappop(openq)
            if cur == g:
                break
            expanded += 1
            if expanded > max_nodes:
                return None
            ci, cj = cur
            for di, dj, w in nbrs:
                ni, nj = ci + di, cj + dj
                if not (0 <= ni < W and 0 <= nj < H) or not walk[ni, nj]:
                    continue
                if di and dj and (not walk[ci + di, cj] or not walk[ci, cj + dj]):
                    continue                     # no corner cutting
                nc = c + w
                if nc < cost.get((ni, nj), 1e18):
                    cost[(ni, nj)] = nc
                    came[(ni, nj)] = cur
                    dx, dy = abs(ni - gi), abs(nj - gj)
                    hcost = (dx + dy) + (SQ2 - 2) * min(dx, dy)
                    heapq.heappush(openq, (nc + hcost, nc, (ni, nj)))
        if g not in came:
            return None
        cells = []
        cur = g
        while cur is not None:
            cells.append(cur)
            cur = came[cur]
        cells.reverse()
        # string-pulling smoothing
        out = [cells[0]]
        k = 0
        while k < len(cells) - 1:
            far = k + 1
            for m in range(len(cells) - 1, k, -1):
                if self.line_clear(cells[k], cells[m]):
                    far = m
                    break
            out.append(cells[far])
            k = far
        return [self.center(*c) for c in out[1:]]

    def random_walkable(self, rng, near=None, radius=6.0):
        for _ in range(200):
            if near is not None:
                x = near[0] + rng.uniform(-radius, radius)
                y = near[1] + rng.uniform(-radius, radius)
            else:
                x = rng.uniform(self.x0, self.x1)
                y = rng.uniform(self.y0, self.y1)
            if self.walkable(x, y):
                return x, y
        return None
