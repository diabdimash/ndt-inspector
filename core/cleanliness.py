"""
Data cleanliness calculation for NDT Inspector.

Classifies every cell in a UT measurement grid and produces
quality statistics with full cell-level traceability.
"""

import math
from dataclasses import dataclass, field
from typing import List, Optional, Any


# -- Thresholds ---------------------------------------------------------------

UPPER_THRESHOLD_MULTIPLIER = 1.2   # Values above 120% of nominal → filtered
THRESHOLD_GOOD = 90.0              # ≥ 90 % → GOOD
THRESHOLD_WARNING = 80.0           # ≥ 80 % → WARNING, else FAIL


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
    below_minimum: int = 0

    # Breakdown of *valid* cells relative to nominal
    below_80_nominal: int = 0
    below_60_nominal: int = 0
    below_40_nominal: int = 0

    total_filtered: int = 0
    valid_cells: int = 0

    # Percentages
    empty_or_zero_pct: float = 0.0
    negative_values_pct: float = 0.0
    above_threshold_pct: float = 0.0
    below_minimum_pct: float = 0.0
    quality_pct: float = 0.0

    # Reference values
    nominal_mm: Optional[float] = None
    minimum_mm: Optional[float] = None
    upper_threshold_mm: Optional[float] = None

    has_nominal: bool = False
    has_minimum: bool = False

    # Value statistics (valid cells only)
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    mean_value: Optional[float] = None

    # Cell-level detail lists
    problem_cells: List[CellLocation] = field(default_factory=list)
    cells_below_80: List[CellLocation] = field(default_factory=list)
    cells_below_60: List[CellLocation] = field(default_factory=list)
    cells_below_40: List[CellLocation] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.quality_pct >= THRESHOLD_GOOD:
            return "good"
        if self.quality_pct >= THRESHOLD_WARNING:
            return "warning"
        return "fail"

    @property
    def grid_size_str(self) -> str:
        return f"{self.total_rows}\u00d7{self.total_cols}"


# -- Helpers ------------------------------------------------------------------

def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if math.isnan(value):
            return None
        return float(value)
    if isinstance(value, str):
        s = value.strip()
        if s == "":
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


# -- Fast stats-only calculation (no CellLocation objects) --------------------

def calculate_stats_fast(
    grid_data: List[List[Any]],
    nominal_mm: Optional[float] = None,
    minimum_mm: Optional[float] = None,
) -> CleanlinessStats:
    """
    Fast path: compute scalar statistics only (no cell-level detail lists).

    Used for table display and DB storage. ~3-4x faster than full version
    because it skips CellLocation creation, label lookups, and uses
    an inlined type check instead of _to_float().
    """
    if not grid_data or not grid_data[0]:
        return CleanlinessStats()

    total_rows = len(grid_data)
    total_cols = max(len(row) for row in grid_data)
    total_cells = sum(len(row) for row in grid_data)

    if total_cells == 0:
        return CleanlinessStats()

    has_nominal = nominal_mm is not None and nominal_mm > 0
    has_minimum = minimum_mm is not None and minimum_mm > 0
    upper_threshold = nominal_mm * UPPER_THRESHOLD_MULTIPLIER if has_nominal else None
    threshold_80 = nominal_mm * 0.8 if has_nominal else None
    threshold_60 = nominal_mm * 0.6 if has_nominal else None
    threshold_40 = nominal_mm * 0.4 if has_nominal else None

    empty_or_zero = 0
    negative_values = 0
    above_threshold = 0
    below_minimum = 0
    below_80 = 0
    below_60 = 0
    below_40 = 0

    valid_sum = 0.0
    valid_count = 0
    val_min = float("inf")
    val_max = float("-inf")

    # Hot loop — inlined type check, no function calls, no object creation
    _float = float
    _isinstance = isinstance
    for row in grid_data:
        for cell in row:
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
            if has_minimum and fval < minimum_mm:
                below_minimum += 1
                continue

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
    quality_pct = round((valid_count / total_cells) * 100, 2) if total_cells > 0 else 0.0

    return CleanlinessStats(
        total_rows=total_rows, total_cols=total_cols, total_cells=total_cells,
        empty_or_zero=empty_or_zero, negative_values=negative_values,
        above_threshold=above_threshold, below_minimum=below_minimum,
        below_80_nominal=below_80, below_60_nominal=below_60, below_40_nominal=below_40,
        total_filtered=total_filtered, valid_cells=valid_count,
        empty_or_zero_pct=round((empty_or_zero / total_cells) * 100, 2) if total_cells else 0,
        negative_values_pct=round((negative_values / total_cells) * 100, 2) if total_cells else 0,
        above_threshold_pct=round((above_threshold / total_cells) * 100, 2) if total_cells else 0,
        below_minimum_pct=round((below_minimum / total_cells) * 100, 2) if total_cells else 0,
        quality_pct=quality_pct,
        nominal_mm=nominal_mm, minimum_mm=minimum_mm,
        upper_threshold_mm=round(upper_threshold, 3) if upper_threshold else None,
        has_nominal=has_nominal, has_minimum=has_minimum,
        min_value=round(val_min, 3) if valid_count else None,
        max_value=round(val_max, 3) if valid_count else None,
        mean_value=round(valid_sum / valid_count, 3) if valid_count else None,
    )


# -- Main calculation ---------------------------------------------------------

def calculate_cleanliness(
    grid_data: List[List[Any]],
    nominal_mm: Optional[float] = None,
    minimum_mm: Optional[float] = None,
    row_labels: Optional[List[str]] = None,
    col_labels: Optional[List[str]] = None,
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
    """
    if not grid_data or not grid_data[0]:
        return CleanlinessStats()

    total_rows = len(grid_data)
    total_cols = max(len(row) for row in grid_data)
    total_cells = sum(len(row) for row in grid_data)

    if total_cells == 0:
        return CleanlinessStats()

    # Fall back to numeric indices when no labels provided
    if not row_labels:
        row_labels = [str(i) for i in range(total_rows)]
    if not col_labels:
        col_labels = [str(i) for i in range(total_cols)]

    has_nominal = nominal_mm is not None and nominal_mm > 0
    has_minimum = minimum_mm is not None and minimum_mm > 0
    upper_threshold = nominal_mm * UPPER_THRESHOLD_MULTIPLIER if has_nominal else None
    threshold_80 = nominal_mm * 0.8 if has_nominal else None
    threshold_60 = nominal_mm * 0.6 if has_nominal else None
    threshold_40 = nominal_mm * 0.4 if has_nominal else None

    # Accumulators
    empty_or_zero = 0
    negative_values = 0
    above_threshold = 0
    below_minimum = 0
    below_80 = 0
    below_60 = 0
    below_40 = 0

    valid_values: List[float] = []
    problem_cells: List[CellLocation] = []
    cells_below_80: List[CellLocation] = []
    cells_below_60: List[CellLocation] = []
    cells_below_40: List[CellLocation] = []

    for row_idx, row in enumerate(grid_data):
        rpos = row_labels[row_idx] if row_idx < len(row_labels) else str(row_idx)

        for col_idx, cell in enumerate(row):
            cpos = col_labels[col_idx] if col_idx < len(col_labels) else str(col_idx)
            fval = _to_float(cell)

            def _cell(val, issue):
                return CellLocation(
                    row_idx=row_idx, col_idx=col_idx,
                    row_pos=str(rpos), col_pos=str(cpos),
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

            if has_minimum and fval < minimum_mm:
                below_minimum += 1
                problem_cells.append(_cell(fval, "below_min"))
                continue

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

    def _pct(n: int) -> float:
        return round((n / total_cells) * 100, 2) if total_cells > 0 else 0.0

    quality_pct = round((valid_count / total_cells) * 100, 2) if total_cells > 0 else 0.0

    return CleanlinessStats(
        total_rows=total_rows,
        total_cols=total_cols,
        total_cells=total_cells,
        empty_or_zero=empty_or_zero,
        negative_values=negative_values,
        above_threshold=above_threshold,
        below_minimum=below_minimum,
        below_80_nominal=below_80,
        below_60_nominal=below_60,
        below_40_nominal=below_40,
        total_filtered=total_filtered,
        valid_cells=valid_count,
        empty_or_zero_pct=_pct(empty_or_zero),
        negative_values_pct=_pct(negative_values),
        above_threshold_pct=_pct(above_threshold),
        below_minimum_pct=_pct(below_minimum),
        quality_pct=quality_pct,
        nominal_mm=nominal_mm,
        minimum_mm=minimum_mm,
        upper_threshold_mm=round(upper_threshold, 3) if upper_threshold else None,
        has_nominal=has_nominal,
        has_minimum=has_minimum,
        min_value=round(min(valid_values), 3) if valid_values else None,
        max_value=round(max(valid_values), 3) if valid_values else None,
        mean_value=round(sum(valid_values) / len(valid_values), 3) if valid_values else None,
        problem_cells=problem_cells,
        cells_below_80=cells_below_80,
        cells_below_60=cells_below_60,
        cells_below_40=cells_below_40,
    )
