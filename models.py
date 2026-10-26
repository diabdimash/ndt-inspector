"""Data models and state management for NDT Inspector."""

from typing import List, Dict, Optional, Any
from dataclasses import dataclass, replace

from core import CleanlinessStats, calculate_cleanliness, calculate_stats_fast, GridFile
from core.cleanliness import MM_PER_INCH
from core.presets import (
    load_presets, get_manufacturers, PIPE_TYPE_CODES,
)
from core.storage import (
    get_session, load_session_meta, load_file_grid,
    update_file_stats, get_confirmed_real, get_cell_reviews,
)


def stats_to_dict(s: CleanlinessStats) -> Dict:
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


def stats_from_db(d: Dict) -> CleanlinessStats:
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


_REVIEW_LABELS = {True: "Real", False: "Not real"}


@dataclass
class FileAnalysis:
    filename: str
    grid_file: Optional[GridFile]
    manufacturer: str
    pipe_type: str
    joint_type: str
    nominal_in: float
    minimum_mm: float = 0.0
    ascan_path: str = ""
    file_sha256: str = ""        # fingerprint of the uploaded file
    stats: Optional[CleanlinessStats] = None
    selected: bool = False
    file_id: Optional[int] = None

    @property
    def nominal_mm(self) -> float:
        return self.nominal_in * MM_PER_INCH

    def confirmed_real(self) -> set:
        return get_confirmed_real(self.file_id) if self.file_id else set()

    def compute_stats(self, detailed: bool = False) -> Optional[CleanlinessStats]:
        """Stats from the grid, honouring Real/Not-real reviews (not stored).

        detailed=True also builds the cell-level lists used by the detail
        dialog and cell exports.
        """
        if not self.ensure_grid():
            return None
        min_mm = self.minimum_mm if self.minimum_mm > 0 else None
        real = self.confirmed_real()
        if detailed:
            return calculate_cleanliness(
                self.grid_file.grid_data, self.nominal_mm, min_mm,
                self.grid_file.row_labels, self.grid_file.col_labels,
                confirmed_real=real,
            )
        return calculate_stats_fast(
            self.grid_file.grid_data, self.nominal_mm, min_mm, confirmed_real=real,
        )

    def recalculate(self, detailed: bool = False):
        stats = self.compute_stats(detailed=detailed)
        if stats is not None:
            self.stats = stats

    def release_detail(self):
        """Drop cell lists and the grid after a detail view is closed; both
        are rebuilt from the database when needed again."""
        s = self.stats
        if s is not None and s.detailed:
            self.stats = replace(s, detailed=False, problem_cells=[], below_min_cells=[],
                                 cells_below_80=[], cells_below_60=[], cells_below_40=[])
        if self.file_id and self.grid_file and self.grid_file.grid_data:
            self.grid_file.grid_data = []

    def recalculate_and_persist(self, detailed: bool = False):
        self.recalculate(detailed=detailed)
        if self.stats and self.file_id:
            update_file_stats(self.file_id, stats_to_dict(self.stats))

    def ensure_grid(self) -> bool:
        if self.grid_file and self.grid_file.grid_data:
            return True
        if not self.file_id:
            return False
        data = load_file_grid(self.file_id)
        if not data:
            return False
        self.grid_file = GridFile(
            filename=data["filename"], filepath="",
            grid_data=data["grid_data"],
            rows=data["rows"], cols=data["cols"],
            file_size_kb=0,
            row_labels=data["row_labels"],
            col_labels=data["col_labels"],
        )
        return True

    def to_export_dict(self, include_cells: bool = False, cell_filter: Optional[str] = None,
                       stats: Optional[CleanlinessStats] = None) -> Dict[str, Any]:
        """Report row. ``stats`` overrides self.stats (exports pass their own
        snapshot so a concurrent edit cannot swap the stats mid-export)."""
        s = stats if stats is not None else self.stats
        gf = self.grid_file
        grid_size = gf.size_str if gf else "0×0"
        d = {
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
            reviews = get_cell_reviews(self.file_id) if self.file_id else {}
            if cell_filter == "below_min":
                # Every below-min cell, including those confirmed real
                cells = s.below_min_cells
            else:
                cells = s.problem_cells
            d["problem_cells"] = []
            for c in cells:
                rev = reviews.get((c.row_idx, c.col_idx))
                d["problem_cells"].append({
                    "row": c.row_pos, "col": c.col_pos, "value": c.value, "issue": c.issue,
                    "review": _REVIEW_LABELS[rev["is_real"]] if rev else "",
                    "reviewer": rev.get("reviewer", "") if rev else "",
                    "reviewed_at": (rev.get("reviewed_at") or "")[:16].replace("T", " ") if rev else "",
                    "measured_mm": rev.get("calc_thickness_mm") if rev else None,
                })
        return d

    @property
    def size_str(self) -> str:
        return self.grid_file.size_str if self.grid_file else "—"


class PageState:
    def __init__(self):
        self.files: List[FileAnalysis] = []
        self.presets: Dict = load_presets()
        self.manufacturer: str = get_manufacturers(self.presets)[0] if self.presets else "MR-6"
        self.sort_col: str = "filename"
        self.sort_asc: bool = True
        self.session_id: str = ""
        self.session_name: str = ""
        self.view: str = "sessions"
        self.busy: bool = False   # a bulk change to files is running
        # Page-level element that hosts dialogs, outside every refreshable
        # area (set by app.create_page)
        self.dialog_host = None

    def restore(self, session_id: str) -> bool:
        meta = get_session(session_id)
        if not meta:
            return False
        self.session_id = session_id
        self.session_name = meta.get("name", "")
        self.manufacturer = meta.get("manufacturer", self.manufacturer)
        self.files.clear()

        for fd in load_session_meta(session_id):
            gf = GridFile(
                filename=fd["filename"], filepath="",
                grid_data=[], rows=fd["rows"], cols=fd["cols"],
                file_size_kb=fd["file_size_kb"],
                row_labels=fd.get("row_labels", []),
                col_labels=fd.get("col_labels", []),
            )
            self.files.append(FileAnalysis(
                filename=fd["filename"], grid_file=gf,
                manufacturer=fd.get("manufacturer", self.manufacturer),
                pipe_type=fd.get("pipe_type", "Main Tube"),
                joint_type=fd.get("joint_type", "Slick"),
                nominal_in=fd.get("nominal_in", 1.0),
                minimum_mm=fd.get("minimum_mm", 0.0),
                ascan_path=fd.get("ascan_path", ""),
                file_sha256=fd.get("file_sha256", ""),
                file_id=fd["file_id"],
                stats=stats_from_db(fd),
            ))
        return True

    def sorted_files(self) -> List[FileAnalysis]:
        rev = not self.sort_asc
        def key(fa):
            s = fa.stats
            m = {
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
            return m.get(self.sort_col, fa.filename.lower())
        return sorted(self.files, key=key, reverse=rev)

    @property
    def sel_count(self): return sum(1 for f in self.files if f.selected)
    @property
    def sel_files(self): return [f for f in self.files if f.selected]
    @property
    def all_sel(self): return len(self.files) > 0 and all(f.selected for f in self.files)
