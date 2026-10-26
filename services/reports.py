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
from services import reviews as review_service

# Excel cell detail: none, the below-minimum cells, or every problem cell
EXCEL_DETAIL = {
    "none": "Summary only (fast)",
    "below_min": "Summary and cells below the minimum, with their review",
    "all": "Summary and every problem cell (slow for large files)",
}


def _build(builder: Callable, data: list[dict], session_name: str, suffix: str) -> tuple[bytes, str]:
    """Write a report to a temp folder and return (bytes, download name)."""
    name = safe_filename(session_name or "ndt_report", default="ndt_report") + suffix
    tmp = Path(tempfile.mkdtemp(prefix="ndt_export_"))
    try:
        out = tmp / name
        builder(data, out, session_name=session_name, generated_by=current_user())
        return out.read_bytes(), name
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def excel(files: Sequence[FileAnalysis], session_name: str, detail: str = "none") -> tuple[bytes, str]:
    """Excel report. Detailed stats are computed for this export only, so a
    concurrent edit cannot swap them mid-export."""
    if detail not in EXCEL_DETAIL:
        raise ValueError(f"Unknown detail level {detail!r}")
    include = detail != "none"
    data = []
    for fa in files:
        stats = fa.stats
        if include and not (stats and stats.detailed):
            stats = file_service.compute_stats(fa, detailed=True) or stats
        data.append(fa.to_export_dict(
            include_cells=include, cell_filter=detail if include else None, stats=stats,
            reviews=review_service.reviews_for(fa) if include else None,
        ))
    return _build(export_to_excel, data, session_name, ".xlsx")


def pdf(files: Sequence[FileAnalysis], session_name: str) -> tuple[bytes, str]:
    return _build(export_to_pdf, [fa.to_export_dict() for fa in files], session_name, ".pdf")
