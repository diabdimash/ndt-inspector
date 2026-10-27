"""Excel and PDF reports of a session's files."""

import shutil
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from core.paths import safe_filename
from core.storage import current_user
from export import export_to_excel, export_to_pdf
from models import FileAnalysis
from services import files as file_service
from services import inspect as inspect_service
from services import reviews as review_service

# Excel cell detail: none, the below-minimum cells, or every problem cell
EXCEL_DETAIL = {
    "none": "Summary only (fast)",
    "below_min": "Summary and cells below the minimum, with their review",
    "all": "Summary and every problem cell (slow for large files)",
}


def _build(builder: Callable, data: list[dict], session_name: str, suffix: str, **extra) -> tuple[bytes, str]:
    """Write a report to a temp folder and return (bytes, download name)."""
    name = safe_filename(session_name or "ndt_report", default="ndt_report") + suffix
    tmp = Path(tempfile.mkdtemp(prefix="ndt_export_"))
    try:
        out = tmp / name
        builder(data, out, session_name=session_name, generated_by=current_user(), **extra)
        return out.read_bytes(), name
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _model(files: Sequence[FileAnalysis]) -> str:
    return ", ".join(sorted({fa.manufacturer for fa in files if fa.manufacturer}))


def _row(fa: FileAnalysis, include: bool, cell_filter: str | None) -> dict:
    """A file's report row. Detailed stats are computed for this export only,
    so a concurrent edit cannot swap them mid-export."""
    stats = fa.stats
    if include and not (stats and stats.detailed):
        stats = file_service.compute_stats(fa, detailed=True) or stats
    d = fa.to_export_dict(include_cells=include, cell_filter=cell_filter, stats=stats,
                          reviews=review_service.reviews_for(fa) if include else None)
    d.update(pipe_type_name=fa.pipe_type, joint_type=fa.joint_type)
    return d


def excel(files: Sequence[FileAnalysis], session_name: str, detail: str = "none") -> tuple[bytes, str]:
    if detail not in EXCEL_DETAIL:
        raise ValueError(f"Unknown detail level {detail!r}")
    include = detail != "none"
    data = []
    for fa in files:
        data.append(_row(fa, include, detail if include else None))
        file_service.release_grid(fa)
    return _build(export_to_excel, data, session_name, ".xlsx", model=_model(files))


def _map(fa: FileAnalysis) -> dict | None:
    scan = inspect_service.cscan(fa, max_width=900)
    if scan is None:
        return None
    rl, cl = scan.row_labels, scan.col_labels
    ends = inspect_service.extremes(fa)
    return {"png": scan.png, "width": scan.width, "height": scan.height, "rows_per_px": scan.rows_per_px,
            "lo": scan.lo, "hi": scan.hi, "from_pos": rl[0] if rl else "", "to_pos": rl[-1] if rl else "",
            "from_angle": cl[0] if cl else "", "to_angle": cl[-1] if cl else "",
            "min": ends[0] if ends else None, "max": ends[1] if ends else None}


def pdf(files: Sequence[FileAnalysis], session_name: str) -> tuple[bytes, str]:
    """PDF record: the summary, then each file with its map, thin areas and
    the cells below its threshold with their review."""
    data = []
    for fa in files:
        d = _row(fa, fa.minimum_mm > 0, "below_min")
        d["map"] = _map(fa)
        d["thin_areas"] = [vars(a) for a in inspect_service.thin_areas(fa)]
        data.append(d)
        file_service.release_grid(fa)
    return _build(export_to_pdf, data, session_name, ".pdf", model=_model(files))
