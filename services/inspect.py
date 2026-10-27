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
    rows: int = 0        # rows in the whole grid
    cols: int = 0
    row_labels: list[str] = field(default_factory=list)
    col_labels: list[str] = field(default_factory=list)
    first_row: int = 0   # the image shows rows first_row .. last_row - 1
    last_row: int = 0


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


def cscan(fa: FileAnalysis, scale: str = "nominal", max_width: int | None = 1600,
          rows: tuple[int, int] | None = None, limits: tuple[float, float] | None = None) -> CScan | None:
    """The grid (or ``rows`` of it) as a palette PNG: x along the joint, y
    around it. ``limits`` fixes the colour scale (so a close-up matches the
    overview); otherwise it follows ``scale``."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    all_rows = fa.grid_file.grid_data
    n_cols = max((len(r) for r in all_rows), default=0)
    if not all_rows or not n_cols:
        return None
    first, last = rows if rows else (0, len(all_rows))
    first, last = max(0, first), min(len(all_rows), last)
    grid = all_rows[first:last]
    n_rows = len(grid)
    if not n_rows:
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
            kind = _classify(v, first + r, c, lim)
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
    lo, hi = limits or scale_limits(fa, scale, (lo_v, hi_v) if lo_v <= hi_v else None)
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
                 rows_per_px=k, lo=lo, hi=hi, rows=len(all_rows), cols=n_cols,
                 row_labels=list(gf.row_labels), col_labels=list(gf.col_labels),
                 first_row=first, last_row=last)


def cell_at(fa: FileAnalysis, x: int, y: int, rows_per_px: int, first_row: int = 0) -> dict | None:
    """The worst cell under C-scan pixel (x, y) of an image that starts at
    grid row ``first_row``."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    gf = fa.grid_file
    grid = gf.grid_data
    lim = _limits(fa)
    best: tuple | None = None
    start = first_row + x * rows_per_px
    for r in range(start, min(start + rows_per_px, len(grid))):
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


def extremes(fa: FileAnalysis) -> tuple[dict, dict] | None:
    """Where the thinnest and thickest valid readings are (the file's Min and
    Max): row and column index, value, position and angle labels."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    gf = fa.grid_file
    lim = _limits(fa)
    lo: tuple | None = None
    hi: tuple | None = None
    for r, row in enumerate(gf.grid_data):
        for c, cell in enumerate(row):
            v = _reading(cell)
            if v is None or _classify(v, r, c, lim) != SCALE0:
                continue
            if lo is None or v < lo[0]:
                lo = (v, r, c)
            if hi is None or v > hi[0]:
                hi = (v, r, c)
    if lo is None or hi is None:
        return None

    def where(v: float, r: int, c: int) -> dict:
        return {"value": v, "row_idx": r, "col_idx": c,
                "position": gf.row_labels[r] if r < len(gf.row_labels) else str(r),
                "angle": gf.col_labels[c] if c < len(gf.col_labels) else str(c)}
    return where(*lo), where(*hi)


@dataclass
class Block:
    """A rectangle of cells picked on the map (rows and columns inclusive)."""
    first_row: int
    first_col: int
    last_row: int
    last_col: int
    from_pos: str
    to_pos: str
    from_angle: str
    to_angle: str
    cells: int
    below: int                 # open cells below the threshold
    real: int                  # below the threshold, confirmed real
    thinnest: float | None     # thinnest valid reading
    thinnest_cell: tuple[int, int] | None

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        return self.first_row, self.first_col, self.last_row, self.last_col


def block(fa: FileAnalysis, r0: int, c0: int, r1: int, c1: int) -> Block | None:
    """What is in the block between two corner cells (any two corners)."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    gf = fa.grid_file
    grid = gf.grid_data
    n_cols = max((len(r) for r in grid), default=0)
    if not grid or not n_cols:
        return None
    r0, r1 = sorted((min(max(r0, 0), len(grid) - 1), min(max(r1, 0), len(grid) - 1)))
    c0, c1 = sorted((min(max(c0, 0), n_cols - 1), min(max(c1, 0), n_cols - 1)))
    lim = _limits(fa)
    below = real = 0
    thinnest: float | None = None
    where: tuple[int, int] | None = None
    for r in range(r0, r1 + 1):
        row = grid[r]
        for c in range(c0, min(c1 + 1, len(row))):
            v = _reading(row[c])
            kind = _classify(v, r, c, lim)
            if kind == LOW:
                below += 1
            elif kind == REAL:
                real += 1
            if kind in (LOW, REAL, SCALE0) and v is not None and (thinnest is None or v < thinnest):
                thinnest, where = v, (r, c)

    def label(labels: list[str], i: int) -> str:
        return labels[i] if i < len(labels) else str(i)
    return Block(r0, c0, r1, c1, label(gf.row_labels, r0), label(gf.row_labels, r1),
                 label(gf.col_labels, c0), label(gf.col_labels, c1),
                 (r1 - r0 + 1) * (c1 - c0 + 1), below, real, thinnest, where)


# ── Wall along the joint, and spread of readings ─────────────────────────────

@dataclass
class Profile:
    positions: list[float]     # axial position of each point (mm, or row number)
    mins: list[float | None]   # thinnest reading around the joint at that position
    means: list[float | None]
    maxs: list[float | None] = field(default_factory=list)
    min_cols: list[int | None] = field(default_factory=list)   # angle (column) of the thinnest
    numeric_positions: bool = True


def _position(label: Any, index: int) -> tuple[float, bool]:
    try:
        return float(label), True
    except (TypeError, ValueError):
        return float(index), False


def profile(fa: FileAnalysis, max_points: int = 700, column: int | None = None) -> Profile | None:
    """Reading along the joint: the thinnest and mean around the joint at
    each axial position, or only angle ``column`` (readings: positive, not
    above 120% of nominal; below-threshold cells are included, they are the
    point of the chart)."""
    if not file_service.ensure_grid(fa) or fa.grid_file is None:
        return None
    gf = fa.grid_file
    upper = fa.nominal_mm * UPPER_THRESHOLD_MULTIPLIER if fa.nominal_mm > 0 else math.inf
    n = len(gf.grid_data)
    k = max(1, math.ceil(n / max_points))
    out = Profile([], [], [])
    first_col = column or 0
    for start in range(0, n, k):
        lo, hi, total, count, lo_col = math.inf, -math.inf, 0.0, 0, None
        for row in gf.grid_data[start:start + k]:
            cells = row if column is None else row[column:column + 1]
            for c, cell in enumerate(cells):
                v = _reading(cell)
                if v is not None and 0 < v <= upper:
                    if v < lo:
                        lo, lo_col = v, first_col + c
                    hi = max(hi, v)
                    total += v
                    count += 1
        pos, numeric = _position(gf.row_labels[start] if start < len(gf.row_labels) else None, start)
        out.numeric_positions = out.numeric_positions and numeric
        out.positions.append(pos)
        out.mins.append(lo if count else None)
        out.means.append(total / count if count else None)
        out.maxs.append(hi if count else None)
        out.min_cols.append(lo_col)
    return out


@dataclass
class ThinArea:
    """Touching cells below the threshold (one defect, as an inspector sees it)."""
    cells: int
    real: int                   # of them confirmed real
    min_value: float
    min_row: int                # where the thinnest reading is
    min_col: int
    first_row: int              # extent along the joint (rows) and around it (columns)
    last_row: int
    first_col: int
    last_col: int
    position: str = ""          # labels of the thinnest cell
    angle: str = ""
    from_pos: str = ""
    to_pos: str = ""
    from_angle: str = ""
    to_angle: str = ""


def _wraps(col_labels: list[str]) -> bool:
    """True when the columns go all the way round (first and last touch)."""
    try:
        angles = [float(c) for c in col_labels]
    except ValueError:
        return False
    if len(angles) < 3:
        return False
    step = (angles[-1] - angles[0]) / (len(angles) - 1)
    return angles[-1] - angles[0] + step >= 355


def _label(labels: list[str], i: int) -> str:
    return labels[i] if i < len(labels) else str(i)


def thin_areas(fa: FileAnalysis, limit: int = 50) -> list[ThinArea]:
    """Areas of touching below-threshold cells, thinnest first."""
    if fa.minimum_mm <= 0 or not file_service.ensure_grid(fa) or fa.grid_file is None:
        return []
    gf = fa.grid_file
    lim = _limits(fa)
    low: dict[tuple[int, int], float] = {}
    for r, row in enumerate(gf.grid_data):
        for c, cell in enumerate(row):
            v = _reading(cell)
            if v is not None and _classify(v, r, c, lim) in (LOW, REAL):
                low[(r, c)] = v
    n_cols = max((len(r) for r in gf.grid_data), default=0)
    wrap = _wraps(list(gf.col_labels))
    seen: set[tuple[int, int]] = set()
    areas: list[ThinArea] = []
    for start in low:
        if start in seen:
            continue
        stack, members = [start], []
        seen.add(start)
        while stack:
            r, c = stack.pop()
            members.append((r, c))
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if wrap:
                    nc %= n_cols
                key = (nr, nc)
                if key in low and key not in seen:
                    seen.add(key)
                    stack.append(key)
        mr, mc = min(members, key=lambda rc: low[rc])
        rows = [r for r, _ in members]
        cols = [c for _, c in members]
        area = ThinArea(cells=len(members), real=sum(1 for m in members if m in lim.real),
                        min_value=low[(mr, mc)], min_row=mr, min_col=mc,
                        first_row=min(rows), last_row=max(rows), first_col=min(cols), last_col=max(cols))
        rl, cl = gf.row_labels, gf.col_labels
        area.position, area.angle = _label(rl, mr), _label(cl, mc)
        area.from_pos, area.to_pos = _label(rl, area.first_row), _label(rl, area.last_row)
        area.from_angle, area.to_angle = _label(cl, area.first_col), _label(cl, area.last_col)
        areas.append(area)
    areas.sort(key=lambda a: (a.min_value, -a.cells))
    return areas[:limit]
