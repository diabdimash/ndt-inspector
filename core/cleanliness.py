"""
Data cleanliness calculation for NDT Inspector.

Classifies every cell in a UT measurement grid and produces
quality statistics with full cell-level traceability.

Below-minimum cells that an inspector has confirmed as real on the
A-scan (``confirmed_real``) are true thin-wall readings: they count as
valid data and are reported separately as ``below_min_real``.
"""

import math
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import Any

# -- Thresholds ---------------------------------------------------------------

MM_PER_INCH = 25.4
UPPER_THRESHOLD_MULTIPLIER = 1.2   # Values above 120% of nominal -> filtered
THRESHOLD_GOOD = 90.0              # >= 90 % -> GOOD
THRESHOLD_WARNING = 80.0           # >= 80 % -> WARNING, else FAIL
INFINITE_VALUE_MM = 1000.0         # readings >= this are instrument "no echo" values

CellKey = tuple[int, int]          # (row_idx, col_idx)


def status_for(quality_pct: float) -> str:
    """Map a quality percentage to 'good' / 'warning' / 'fail'."""
    if quality_pct >= THRESHOLD_GOOD:
        return "good"
    if quality_pct >= THRESHOLD_WARNING:
        return "warning"
    return "fail"


# -- Data classes -------------------------------------------------------------

@dataclass
class CellLocation:
    """A single problematic or flagged cell with its exact grid position."""

    row_idx: int
    col_idx: int
    row_pos: str      # Position label from row header
    col_pos: str      # Position label from column header
    value: float
    issue: str        # 'empty', 'negative', 'above', 'below_min',
                      # 'below_80', 'below_60', 'below_40'


def _pct_of(part: int, total: int) -> float:
    return round(part / total * 100, 2) if total else 0.0


@dataclass
class CleanlinessStats:
    """Full quality statistics for one grid file."""

    # Grid dimensions
    total_rows: int = 0
    total_cols: int = 0
    total_cells: int = 0

    # Filter counts
    empty_or_zero: int = 0
    negative_values: int = 0
    above_threshold: int = 0
    below_minimum: int = 0          # below min and NOT confirmed real (filtered)
    below_min_real: int = 0         # below min, confirmed real (counted valid)

    # Breakdown of *valid* cells relative to nominal
    below_80_nominal: int = 0
    below_60_nominal: int = 0
    below_40_nominal: int = 0

    total_filtered: int = 0
    valid_cells: int = 0

    quality_pct: float = 0.0

    # Reference values
    nominal_mm: float | None = None
    minimum_mm: float | None = None

    has_nominal: bool = False
    has_minimum: bool = False

    # Value statistics (valid cells only)
    min_value: float | None = None
    max_value: float | None = None
    mean_value: float | None = None

    # Cell-level detail lists (only filled by calculate_cleanliness)
    detailed: bool = False
    problem_cells: list[CellLocation] = field(default_factory=list)
    below_min_cells: list[CellLocation] = field(default_factory=list)  # all below min, reviewed or not
    cells_below_80: list[CellLocation] = field(default_factory=list)
    cells_below_60: list[CellLocation] = field(default_factory=list)
    cells_below_40: list[CellLocation] = field(default_factory=list)

    # Percentages are derived from the counts so they can never go stale
    # (e.g. for stats rebuilt from the database).
    @property
    def empty_or_zero_pct(self) -> float:
        return _pct_of(self.empty_or_zero, self.total_cells)

    @property
    def negative_values_pct(self) -> float:
        return _pct_of(self.negative_values, self.total_cells)

    @property
    def above_threshold_pct(self) -> float:
        return _pct_of(self.above_threshold, self.total_cells)

    @property
    def below_minimum_pct(self) -> float:
        return _pct_of(self.below_minimum, self.total_cells)

    @property
    def below_min_real_pct(self) -> float:
        return _pct_of(self.below_min_real, self.total_cells)

    @property
    def upper_threshold_mm(self) -> float | None:
        if self.nominal_mm and self.nominal_mm > 0:
            return round(self.nominal_mm * UPPER_THRESHOLD_MULTIPLIER, 3)
        return None

    @property
    def status(self) -> str:
        return status_for(self.quality_pct)

    @property
    def grid_size_str(self) -> str:
        return f"{self.total_rows}×{self.total_cols}"


# -- Helpers ------------------------------------------------------------------

def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if math.isnan(value):
            return None
        return float(value)
    if isinstance(value, str):
        s = value.strip()
        if s == "" or s == "-":
            return None
        try:
            f = float(s)
        except ValueError:
            return None
        return None if math.isnan(f) else f
    return None


def _grid_dims(grid_data: list[list[Any]]) -> tuple[int, int, int]:
    total_rows = len(grid_data)
    total_cols = max(len(row) for row in grid_data)
    total_cells = sum(len(row) for row in grid_data)
    return total_rows, total_cols, total_cells


# -- Fast stats-only calculation (no CellLocation objects) --------------------

def calculate_stats_fast(
    grid_data: list[list[Any]],
    nominal_mm: float | None = None,
    minimum_mm: float | None = None,
    confirmed_real: AbstractSet[CellKey] | None = None,
) -> CleanlinessStats:
    """
    Fast path: compute scalar statistics only (no cell-level detail lists).

    Used for table display and DB storage. ~3-4x faster than full version
    because it skips CellLocation creation, label lookups, and uses
    an inlined type check instead of _to_float().
    """
    if not grid_data or not grid_data[0]:
        return CleanlinessStats()

    total_rows, total_cols, total_cells = _grid_dims(grid_data)
    if total_cells == 0:
        return CleanlinessStats()

    confirmed_real = confirmed_real or frozenset()
    has_nominal = nominal_mm is not None and nominal_mm > 0
    has_minimum = minimum_mm is not None and minimum_mm > 0
    nom = float(nominal_mm) if has_nominal and nominal_mm else 0.0
    min_mm = float(minimum_mm) if has_minimum and minimum_mm else 0.0
    upper_threshold = nom * UPPER_THRESHOLD_MULTIPLIER if has_nominal else math.inf
    threshold_80 = nom * 0.8
    threshold_60 = nom * 0.6
    threshold_40 = nom * 0.4

    empty_or_zero = 0
    negative_values = 0
    above_threshold = 0
    below_minimum = 0
    below_min_real = 0
    below_80 = 0
    below_60 = 0
    below_40 = 0

    valid_sum = 0.0
    valid_count = 0
    val_min = float("inf")
    val_max = float("-inf")

    # Hot loop - inlined type check, no function calls, no object creation
    _float = float
    _isinstance = isinstance
    for row_idx, row in enumerate(grid_data):
        for col_idx, cell in enumerate(row):
            # Inline _to_float: grids from parser are float | None | str
            if cell is None:
                empty_or_zero += 1
                continue
            if _isinstance(cell, _float):
                fval = cell
            elif _isinstance(cell, int):
                fval = _float(cell)
            elif _isinstance(cell, str):
                cell = cell.strip()
                if cell == "" or cell == "-":
                    empty_or_zero += 1
                    continue
                try:
                    fval = _float(cell)
                except ValueError:
                    empty_or_zero += 1
                    continue
            else:
                empty_or_zero += 1
                continue

            if fval == 0 or fval != fval:  # 0 or NaN
                empty_or_zero += 1
                continue
            if fval < 0:
                negative_values += 1
                continue
            if has_nominal and fval > upper_threshold:
                above_threshold += 1
                continue
            if has_minimum and fval < min_mm:
                if (row_idx, col_idx) not in confirmed_real:
                    below_minimum += 1
                    continue
                below_min_real += 1

            # Valid cell
            valid_sum += fval
            valid_count += 1
            if fval < val_min:
                val_min = fval
            if fval > val_max:
                val_max = fval

            if has_nominal:
                if fval < threshold_40:
                    below_40 += 1
                    below_60 += 1
                    below_80 += 1
                elif fval < threshold_60:
                    below_60 += 1
                    below_80 += 1
                elif fval < threshold_80:
                    below_80 += 1

    total_filtered = empty_or_zero + negative_values + above_threshold + below_minimum

    return CleanlinessStats(
        total_rows=total_rows, total_cols=total_cols, total_cells=total_cells,
        empty_or_zero=empty_or_zero, negative_values=negative_values,
        above_threshold=above_threshold, below_minimum=below_minimum,
        below_min_real=below_min_real,
        below_80_nominal=below_80, below_60_nominal=below_60, below_40_nominal=below_40,
        total_filtered=total_filtered, valid_cells=valid_count,
        quality_pct=_pct_of(valid_count, total_cells),
        nominal_mm=nominal_mm, minimum_mm=minimum_mm,
        has_nominal=has_nominal, has_minimum=has_minimum,
        min_value=round(val_min, 3) if valid_count else None,
        max_value=round(val_max, 3) if valid_count else None,
        mean_value=round(valid_sum / valid_count, 3) if valid_count else None,
    )


# -- Main calculation ---------------------------------------------------------

def calculate_cleanliness(
    grid_data: list[list[Any]],
    nominal_mm: float | None = None,
    minimum_mm: float | None = None,
    row_labels: list[str] | None = None,
    col_labels: list[str] | None = None,
    confirmed_real: AbstractSet[CellKey] | None = None,
) -> CleanlinessStats:
    """
    Analyse a measurement grid and return full quality statistics.

    Parameters
    ----------
    grid_data : list[list]
        2-D grid of measurement values (after header/index removal).
    nominal_mm : float | None
        Expected wall thickness in mm.
    minimum_mm : float | None
        Hard minimum threshold in mm (user-supplied).
    row_labels, col_labels : list[str] | None
        Human-readable position labels extracted from the file headers.
    confirmed_real : set[(row_idx, col_idx)] | None
        Below-minimum cells confirmed as real readings on the A-scan.
    """
    if not grid_data or not grid_data[0]:
        return CleanlinessStats()

    total_rows, total_cols, total_cells = _grid_dims(grid_data)
    if total_cells == 0:
        return CleanlinessStats()

    # Fall back to numeric indices when no labels provided
    if not row_labels:
        row_labels = [str(i) for i in range(total_rows)]
    if not col_labels:
        col_labels = [str(i) for i in range(total_cols)]

    confirmed_real = confirmed_real or frozenset()
    has_nominal = nominal_mm is not None and nominal_mm > 0
    has_minimum = minimum_mm is not None and minimum_mm > 0
    nom = float(nominal_mm) if has_nominal and nominal_mm else 0.0
    min_mm = float(minimum_mm) if has_minimum and minimum_mm else 0.0
    upper_threshold = nom * UPPER_THRESHOLD_MULTIPLIER if has_nominal else math.inf
    threshold_80 = nom * 0.8
    threshold_60 = nom * 0.6
    threshold_40 = nom * 0.4

    # Accumulators
    empty_or_zero = 0
    negative_values = 0
    above_threshold = 0
    below_minimum = 0
    below_min_real = 0
    below_80 = 0
    below_60 = 0
    below_40 = 0

    valid_values: list[float] = []
    problem_cells: list[CellLocation] = []
    below_min_cells: list[CellLocation] = []
    cells_below_80: list[CellLocation] = []
    cells_below_60: list[CellLocation] = []
    cells_below_40: list[CellLocation] = []

    for row_idx, row in enumerate(grid_data):
        rpos = str(row_labels[row_idx]) if row_idx < len(row_labels) else str(row_idx)

        for col_idx, cell in enumerate(row):
            fval = _to_float(cell)

            def _cell(val, issue, row_idx=row_idx, col_idx=col_idx, rpos=rpos):
                cpos = col_labels[col_idx] if col_idx < len(col_labels) else col_idx
                return CellLocation(
                    row_idx=row_idx, col_idx=col_idx,
                    row_pos=rpos, col_pos=str(cpos),
                    value=val if val is not None else 0.0,
                    issue=issue,
                )

            # --- Filtering pipeline (order matters) ---

            if fval is None or fval == 0:
                empty_or_zero += 1
                problem_cells.append(_cell(fval, "empty"))
                continue

            if fval < 0:
                negative_values += 1
                problem_cells.append(_cell(fval, "negative"))
                continue

            if has_nominal and fval > upper_threshold:
                above_threshold += 1
                problem_cells.append(_cell(fval, "above"))
                continue

            if has_minimum and fval < min_mm:
                loc = _cell(fval, "below_min")
                below_min_cells.append(loc)
                if (row_idx, col_idx) not in confirmed_real:
                    below_minimum += 1
                    problem_cells.append(loc)
                    continue
                below_min_real += 1

            # --- Valid cell ---
            valid_values.append(fval)

            if has_nominal:
                if fval < threshold_40:
                    below_40 += 1
                    cells_below_40.append(_cell(fval, "below_40"))
                    below_60 += 1
                    cells_below_60.append(_cell(fval, "below_60"))
                    below_80 += 1
                    cells_below_80.append(_cell(fval, "below_80"))
                elif fval < threshold_60:
                    below_60 += 1
                    cells_below_60.append(_cell(fval, "below_60"))
                    below_80 += 1
                    cells_below_80.append(_cell(fval, "below_80"))
                elif fval < threshold_80:
                    below_80 += 1
                    cells_below_80.append(_cell(fval, "below_80"))

    # --- Compute totals ---
    valid_count = len(valid_values)
    total_filtered = empty_or_zero + negative_values + above_threshold + below_minimum

    return CleanlinessStats(
        total_rows=total_rows,
        total_cols=total_cols,
        total_cells=total_cells,
        empty_or_zero=empty_or_zero,
        negative_values=negative_values,
        above_threshold=above_threshold,
        below_minimum=below_minimum,
        below_min_real=below_min_real,
        below_80_nominal=below_80,
        below_60_nominal=below_60,
        below_40_nominal=below_40,
        total_filtered=total_filtered,
        valid_cells=valid_count,
        quality_pct=_pct_of(valid_count, total_cells),
        nominal_mm=nominal_mm,
        minimum_mm=minimum_mm,
        has_nominal=has_nominal,
        has_minimum=has_minimum,
        min_value=round(min(valid_values), 3) if valid_values else None,
        max_value=round(max(valid_values), 3) if valid_values else None,
        mean_value=round(sum(valid_values) / len(valid_values), 3) if valid_values else None,
        detailed=True,
        problem_cells=problem_cells,
        below_min_cells=below_min_cells,
        cells_below_80=cells_below_80,
        cells_below_60=cells_below_60,
        cells_below_40=cells_below_40,
    )
