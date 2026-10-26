"""What the file inspector draws: a full-resolution C-scan of the grid, the
wall along the joint, and the spread of readings.

Rows of a grid are axial positions along the joint, columns are angles
around it; a C-scan image is one pixel per cell (several rows per pixel
for very long joints, keeping each pixel's worst cell).
"""

import math
from array import array
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from core.cleanliness import UPPER_THRESHOLD_MULTIPLIER
from core.png import palette_png
from models import FileAnalysis
from services import files as file_service

# Palette indexes; the rest of the palette is the thickness colour scale
NONE, EMPTY, INVALID, LOW, REAL = 0, 1, 2, 3, 4
SCALE0, SCALE_STEPS = 5, 251
_FIXED = [(255, 255, 255), (233, 233, 233), (150, 150, 150), (217, 45, 32), (127, 86, 217)]
_STOPS = [(0.0, (247, 144, 9)), (0.35, (253, 176, 34)), (0.65, (102, 198, 28)), (1.0, (8, 116, 67))]
# How bad a cell is, for keeping the worst cell of a pixel
_RANK = {NONE: 0, EMPTY: 1, INVALID: 2, SCALE0: 3, REAL: 4, LOW: 5}
KIND_LABELS = {EMPTY: "Empty / zero", INVALID: "Negative or above 120% of nominal",
               LOW: "Below threshold", REAL: "Below threshold, confirmed real", SCALE0: "Valid"}


def _colour(t: float) -> tuple[int, int, int]:
    for (t0, c0), (t1, c1) in pairwise(_STOPS):
        if t <= t1:
            f = (t - t0) / (t1 - t0) if t1 > t0 else 0
            return tuple(round(a + (b - a) * f) for a, b in zip(c0, c1, strict=True))  # type: ignore[return-value]
    return _STOPS[-1][1]


PALETTE = _FIXED + [_colour(i / (SCALE_STEPS - 1)) for i in range(SCALE_STEPS)]


def _reading(cell: Any) -> float | None:
    """The cell as a number, or None when it holds no reading."""
    if cell is None:
        return None
    if isinstance(cell, float | int):
        v = float(cell)
    else:
        try:
            v = float(str(cell).strip())
        except ValueError:
            return None
    return None if v == 0 or v != v else v


@dataclass
class _Limits:
    upper: float
    minimum: float
    real: set


def _limits(fa: FileAnalysis) -> _Limits:
    upper = fa.nominal_mm * UPPER_THRESHOLD_MULTIPLIER if fa.nominal_mm > 0 else math.inf
    return _Limits(upper, fa.minimum_mm if fa.minimum_mm > 0 else 0.0, file_service.confirmed_real(fa))


def _classify(v: float | None, r: int, c: int, lim: _Limits) -> int:
    if v is None:
        return EMPTY
    if v < 0 or v > lim.upper:
        return INVALID
    if v < lim.minimum:
        return REAL if (r, c) in lim.real else LOW
    return SCALE0


# ── C-scan ───────────────────────────────────────────────────────────────────

@dataclass
class CScan:
    png: bytes
    width: int           # pixels along the joint
    height: int          # pixels around it (one per angle)
    rows_per_px: int     # grid rows in one pixel
    lo: float            # thickness at the bottom / top of the colour scale (mm)
    hi: float
    rows: int = 0
    cols: int = 0
    row_labels: list[str] = field(default_factory=list)
    col_labels: list[str] = field(default_factory=list)


def scale_limits(fa: FileAnalysis, scale: str, readings: tuple[float, float] | None) -> tuple[float, float]:
    """Thickness range of the colour scale: around the nominal wall, or
    stretched to the file's own readings (shows small differences)."""
    if scale == "data" and readings and readings[1] > readings[0]:
        return readings
    if fa.nominal_mm > 0:
        return fa.nominal_mm * 0.8, fa.nominal_mm * 1.1
    if readings and readings[1] > readings[0]:
        return readings
    return 0.0, 1.0


def cscan(fa: FileAnalysis, scale: str = "nominal", max_width: int | None = 1600) -> CScan | None:
    """The grid as a palette PNG: x along the joint, y around it."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    grid = fa.grid_file.grid_data
    n_rows = len(grid)
    n_cols = max((len(r) for r in grid), default=0)
    if not n_rows or not n_cols:
        return None
    lim = _limits(fa)
    k = math.ceil(n_rows / max_width) if max_width and n_rows > max_width else 1
    width = math.ceil(n_rows / k)
    rank = bytearray(width * n_cols)           # worst kind seen in each pixel
    worst = array("d", [math.inf]) * (width * n_cols)   # lowest valid reading per pixel
    lo_v, hi_v = math.inf, -math.inf
    rank_of = _RANK
    for r, row in enumerate(grid):
        x = r // k
        for c, cell in enumerate(row):
            v = _reading(cell)
            kind = _classify(v, r, c, lim)
            i = c * width + x
            rk = rank_of[kind]
            if kind == SCALE0:
                assert v is not None
                lo_v = min(lo_v, v)
                hi_v = max(hi_v, v)
                if v < worst[i]:
                    worst[i] = v
            if rk > rank[i]:
                rank[i] = rk
    lo, hi = scale_limits(fa, scale, (lo_v, hi_v) if lo_v <= hi_v else None)
    span = hi - lo if hi > lo else 1.0
    by_rank = {v: k for k, v in rank_of.items()}
    pixels = bytearray(len(rank))
    steps = SCALE_STEPS - 1
    for i, rk in enumerate(rank):
        kind = by_rank[rk]
        if kind == SCALE0:
            t = (worst[i] - lo) / span
            pixels[i] = SCALE0 + round(min(max(t, 0.0), 1.0) * steps)
        else:
            pixels[i] = kind
    gf = fa.grid_file
    return CScan(png=palette_png(width, n_cols, pixels, PALETTE), width=width, height=n_cols,
                 rows_per_px=k, lo=lo, hi=hi, rows=n_rows, cols=n_cols,
                 row_labels=list(gf.row_labels), col_labels=list(gf.col_labels))


def cell_at(fa: FileAnalysis, x: int, y: int, rows_per_px: int) -> dict | None:
    """The worst cell under C-scan pixel (x, y)."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    gf = fa.grid_file
    grid = gf.grid_data
    lim = _limits(fa)
    best: tuple | None = None
    for r in range(x * rows_per_px, min((x + 1) * rows_per_px, len(grid))):
        row = grid[r]
        if y >= len(row):
            continue
        v = _reading(row[y])
        kind = _classify(v, r, y, lim)
        key = (_RANK[kind], -(v if (kind == SCALE0 and v is not None) else 0))
        if best is None or key > best[0]:
            best = (key, r, v, kind)
    if best is None:
        return None
    _, r, v, kind = best
    return {
        "row_idx": r, "col_idx": y, "kind": kind, "label": KIND_LABELS[kind], "value": v,
        "position": gf.row_labels[r] if r < len(gf.row_labels) else str(r),
        "angle": gf.col_labels[y] if y < len(gf.col_labels) else str(y),
        "pct_nominal": v / fa.nominal_mm * 100 if v and fa.nominal_mm > 0 else None,
    }


# ── Wall along the joint, and spread of readings ─────────────────────────────

@dataclass
class Profile:
    positions: list[float]     # axial position of each point (mm, or row number)
    mins: list[float | None]   # thinnest reading around the joint at that position
    means: list[float | None]
    numeric_positions: bool = True


def _position(label: Any, index: int) -> tuple[float, bool]:
    try:
        return float(label), True
    except (TypeError, ValueError):
        return float(index), False


def profile(fa: FileAnalysis, max_points: int = 700) -> Profile | None:
    """Thinnest and mean reading around the joint at each axial position
    (readings: positive, not above 120% of nominal; below-threshold cells
    are included, they are the point of the chart)."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    gf = fa.grid_file
    upper = fa.nominal_mm * UPPER_THRESHOLD_MULTIPLIER if fa.nominal_mm > 0 else math.inf
    n = len(gf.grid_data)
    k = max(1, math.ceil(n / max_points))
    out = Profile([], [], [])
    for start in range(0, n, k):
        lo, total, count = math.inf, 0.0, 0
        for row in gf.grid_data[start:start + k]:
            for cell in row:
                v = _reading(cell)
                if v is not None and 0 < v <= upper:
                    lo = min(lo, v)
                    total += v
                    count += 1
        pos, numeric = _position(gf.row_labels[start] if start < len(gf.row_labels) else None, start)
        out.numeric_positions = out.numeric_positions and numeric
        out.positions.append(pos)
        out.mins.append(lo if count else None)
        out.means.append(total / count if count else None)
    return out


@dataclass
class Histogram:
    edges: list[float]   # bins + 1 edges (mm)
    counts: list[int]


def histogram(fa: FileAnalysis, bins: int = 40) -> Histogram | None:
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    upper = fa.nominal_mm * UPPER_THRESHOLD_MULTIPLIER if fa.nominal_mm > 0 else math.inf
    values = [v for row in fa.grid_file.grid_data for cell in row
              if (v := _reading(cell)) is not None and 0 < v <= upper]
    if not values:
        return Histogram([], [])
    lo, hi = min(values), max(values)
    if hi <= lo:
        hi = lo + 0.01
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in values:
        counts[min(int((v - lo) / width), bins - 1)] += 1
    return Histogram([lo + i * width for i in range(bins + 1)], counts)
