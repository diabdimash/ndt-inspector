"""Data models for NDT Inspector.

Plain data and pure calculations only. Reading and writing the database is
the job of the ``services`` package; the screens never touch either directly.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from core import CleanlinessStats, GridFile, calculate_cleanliness, calculate_stats_fast
from core.cleanliness import MM_PER_INCH, CellKey
from core.presets import PIPE_TYPE_CODES


def stats_to_dict(s: CleanlinessStats) -> dict:
    """Convert CleanlinessStats to dict for DB storage."""
    return {
        "quality_pct": s.quality_pct, "total_cells": s.total_cells,
        "valid_cells": s.valid_cells, "empty_or_zero": s.empty_or_zero,
        "negative_values": s.negative_values, "above_threshold": s.above_threshold,
        "below_minimum": s.below_minimum, "below_min_real": s.below_min_real,
        "below_80": s.below_80_nominal,
        "below_60": s.below_60_nominal, "below_40": s.below_40_nominal,
        "total_filtered": s.total_filtered,
        "min_value": s.min_value, "max_value": s.max_value,
        "mean_value": s.mean_value, "status": s.status,
    }


def stats_from_db(d: dict) -> CleanlinessStats:
    """Build a lightweight CleanlinessStats from DB row (no CellLocation lists)."""
    nominal_mm = (d.get("nominal_in") or 0) * MM_PER_INCH
    minimum_mm = d.get("minimum_mm") or 0
    return CleanlinessStats(
        total_rows=d.get("rows", 0),
        total_cols=d.get("cols", 0),
        total_cells=d.get("total_cells", 0),
        valid_cells=d.get("valid_cells", 0),
        empty_or_zero=d.get("empty_or_zero", 0),
        negative_values=d.get("negative_values", 0),
        above_threshold=d.get("above_threshold", 0),
        below_minimum=d.get("below_minimum", 0),
        below_min_real=d.get("below_min_real", 0) or 0,
        below_80_nominal=d.get("below_80", 0),
        below_60_nominal=d.get("below_60", 0),
        below_40_nominal=d.get("below_40", 0),
        total_filtered=d.get("total_filtered", 0),
        quality_pct=d.get("quality_pct", 0),
        min_value=d.get("min_value"),
        max_value=d.get("max_value"),
        mean_value=d.get("mean_value"),
        nominal_mm=nominal_mm if nominal_mm > 0 else None,
        minimum_mm=minimum_mm if minimum_mm > 0 else None,
        has_nominal=nominal_mm > 0,
        has_minimum=minimum_mm > 0,
    )


REVIEW_LABELS = {True: "Real", False: "Not real"}


@dataclass
class FileAnalysis:
    filename: str
    grid_file: GridFile | None
    manufacturer: str
    pipe_type: str
    joint_type: str
    nominal_in: float
    minimum_mm: float = 0.0
    ascan_path: str = ""
    file_sha256: str = ""        # fingerprint of the uploaded file
    stats: CleanlinessStats | None = None
    selected: bool = False
    file_id: int | None = None
    in_panel: bool = False       # the file inspector is open on it: keep its grid in memory

    @property
    def nominal_mm(self) -> float:
        return self.nominal_in * MM_PER_INCH

    @property
    def has_grid(self) -> bool:
        return bool(self.grid_file and self.grid_file.grid_data)

    def compute_stats(self, detailed: bool = False,
                      confirmed_real: frozenset[CellKey] | set[CellKey] = frozenset(),
                      ) -> CleanlinessStats | None:
        """Stats from the loaded grid; below-minimum cells in ``confirmed_real``
        count as valid. None if the grid is not loaded.

        detailed=True also builds the cell-level lists used by the file panel
        and cell exports.
        """
        if not self.has_grid or self.grid_file is None:
            return None
        gf = self.grid_file
        min_mm = self.minimum_mm if self.minimum_mm > 0 else None
        if detailed:
            return calculate_cleanliness(
                gf.grid_data, self.nominal_mm, min_mm, gf.row_labels, gf.col_labels,
                confirmed_real=confirmed_real,
            )
        return calculate_stats_fast(gf.grid_data, self.nominal_mm, min_mm,
                                    confirmed_real=confirmed_real)

    def release_detail(self):
        """Drop cell lists and the grid once a file panel is closed; both
        are rebuilt from the database when needed again."""
        s = self.stats
        if s is not None and s.detailed:
            self.stats = replace(s, detailed=False, problem_cells=[], below_min_cells=[],
                                 cells_below_80=[], cells_below_60=[], cells_below_40=[])
        if self.file_id and self.grid_file and self.grid_file.grid_data:
            self.grid_file.grid_data = []

    def to_export_dict(self, include_cells: bool = False, cell_filter: str | None = None,
                       stats: CleanlinessStats | None = None,
                       reviews: Mapping[CellKey, dict] | None = None) -> dict[str, Any]:
        """Report row. ``stats`` overrides self.stats (exports pass their own
        snapshot so a concurrent edit cannot swap the stats mid-export);
        ``reviews`` are the file's cell reviews, for the cell rows."""
        s = stats if stats is not None else self.stats
        gf = self.grid_file
        grid_size = gf.size_str if gf else "0×0"
        d: dict[str, Any] = {
            "filename": self.filename, "grid_size": grid_size,
            "file_sha256": self.file_sha256,
            "pipe_type": PIPE_TYPE_CODES.get(self.pipe_type, self.pipe_type),
            "nominal_in": self.nominal_in,
            "nominal_mm": round(self.nominal_mm, 3),
            "quality_pct": s.quality_pct if s else 0,
            "status": s.status if s else "fail",
            "total_cells": s.total_cells if s else 0,
            "valid_cells": s.valid_cells if s else 0,
            "total_filtered": s.total_filtered if s else 0,
            "empty_count": s.empty_or_zero if s else 0,
            "negative_count": s.negative_values if s else 0,
            "above_threshold_count": s.above_threshold if s else 0,
            "below_minimum_count": s.below_minimum if s else 0,
            "below_min_real_count": s.below_min_real if s else 0,
            "empty_pct": s.empty_or_zero_pct if s else 0,
            "negative_pct": s.negative_values_pct if s else 0,
            "above_threshold_pct": s.above_threshold_pct if s else 0,
            "below_minimum_pct": s.below_minimum_pct if s else 0,
            "below_min_real_pct": s.below_min_real_pct if s else 0,
            "threshold_mm": s.upper_threshold_mm if s else None,
            "minimum_mm_used": self.minimum_mm if self.minimum_mm > 0 else None,
            "min_value": s.min_value if s else None,
            "max_value": s.max_value if s else None,
            "mean_value": s.mean_value if s else None,
        }
        if include_cells and s:
            reviews = reviews or {}
            # "below_min": every below-min cell, including those confirmed real
            cells = s.below_min_cells if cell_filter == "below_min" else s.problem_cells
            d["problem_cells"] = []
            for c in cells:
                rev = reviews.get((c.row_idx, c.col_idx))
                d["problem_cells"].append({
                    "row": c.row_pos, "col": c.col_pos, "value": c.value, "issue": c.issue,
                    "review": REVIEW_LABELS[rev["is_real"]] if rev else "",
                    "reviewer": rev.get("reviewer", "") if rev else "",
                    "reviewed_at": (rev.get("reviewed_at") or "")[:16].replace("T", " ") if rev else "",
                    "measured_mm": rev.get("calc_thickness_mm") if rev else None,
                })
        return d

    @property
    def size_str(self) -> str:
        return self.grid_file.size_str if self.grid_file else "-"


def sort_key(fa: FileAnalysis, column: str):
    """Value a file table column sorts by."""
    s = fa.stats
    values = {
        "filename": fa.filename.lower(), "pipe_type": fa.pipe_type,
        "nominal": fa.nominal_in,
        "quality": s.quality_pct if s else 0,
        "status": (0 if (s and s.status == "good") else 1 if (s and s.status == "warning") else 2),
        "total": s.total_cells if s else 0, "valid": s.valid_cells if s else 0,
        "empty": s.empty_or_zero if s else 0, "above": s.above_threshold if s else 0,
        "below_min": s.below_minimum if s else 0,
        "min_val": s.min_value if s and s.min_value else 0,
        "max_val": s.max_value if s and s.max_value else 0,
        "min_thres": fa.minimum_mm,
    }
    return values.get(column, fa.filename.lower())
