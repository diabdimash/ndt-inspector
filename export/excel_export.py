"""
Excel export for NDT Inspector, styled like the PDF record.

The Summary sheet has the report facts (session, model, report number,
date, software, prepared by), the key figures and one row per file; each
file gets a sheet with its settings, its counts and, if asked for, its
cells with their review. Figures are stored as numbers with number formats
(so they sort, filter and add up), header rows are frozen and filtered, and
every sheet prints landscape, one page wide, with page numbers.
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from core.cleanliness import THRESHOLD_GOOD, THRESHOLD_WARNING
from export.report_info import method_note, provenance
from version import __version__

_EXCEL_MAX_ROWS = 1_048_576

# ── Colours & styles (the PDF's: monochrome, colour only on status) ─────────

_INK, _GREY, _RULE, _HEAD = "222222", "555555", "BDBDBD", "EDEDED"
_STATUS = {"good": "16683A", "warning": "8A5300", "fail": "B42318"}
_SIDE = Side(style="thin", color=_RULE)
_BORDER = Border(left=_SIDE, right=_SIDE, top=_SIDE, bottom=_SIDE)
_HEAD_FILL = PatternFill("solid", start_color=_HEAD, end_color=_HEAD)
_HEAD_FONT = Font(name="Calibri", bold=True, size=9, color=_INK)
_LABEL_FONT = Font(name="Calibri", size=9, color=_GREY)
_VALUE_FONT = Font(name="Calibri", bold=True, size=10, color=_INK)
_FIGURE_FONT = Font(name="Calibri", bold=True, size=14, color=_INK)
_SECTION_FONT = Font(name="Calibri", bold=True, size=10, color=_INK)
_NOTE_FONT = Font(name="Calibri", size=9, color=_GREY)
_CENTER = Alignment(horizontal="center", vertical="center")
_LEFT = Alignment(horizontal="left", vertical="center")
_WRAP = Alignment(horizontal="left", vertical="top", wrap_text=True)

_ISSUE_LABELS = {"empty": "Empty / zero", "negative": "Negative", "above": "High (above 120% of nominal)",
                 "below_min": "Below threshold"}
_ISSUE_ORDER = {"below_min": 0, "negative": 1, "above": 2, "empty": 3}


def _num_key(label):
    """Sort position labels numerically when they are numbers ("12" after "6")."""
    try:
        return (0, float(label), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(label))


def _clean(obj: Any) -> Any:
    """Remove characters Excel cannot store (they would abort the export)."""
    if isinstance(obj, str):
        return ILLEGAL_CHARACTERS_RE.sub("", obj)
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    return obj


def _no_formulas(wb) -> None:
    """Store every text cell as text. openpyxl turns any string starting with
    '=' into a live formula, and file names, labels and session names come
    from users' files; this report never contains real formulas."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "f":
                    c.data_type = "s"


def _pct(count: int, total: int) -> float | None:
    return count / total if total else None


def _print_setup(ws: Worksheet, title_rows: str | None = None) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    ws.oddFooter.left.text = "&8NDT Inspector — data quality only, not a pipe-integrity assessment"
    ws.oddFooter.right.text = "&8Page &P of &N"
    if title_rows:
        ws.print_title_rows = title_rows
    ws.sheet_view.showGridLines = False


def _table(ws: Worksheet, row: int, headers: list[str], widths: Sequence[float] | None = None) -> int:
    """Write a header row at ``row``; returns the first data row."""
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=col, value=h)
        c.font, c.fill, c.border = _HEAD_FONT, _HEAD_FILL, _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if widths:
            ws.column_dimensions[get_column_letter(col)].width = widths[col - 1]
    ws.row_dimensions[row].height = 28
    return row + 1


def _put(ws: Worksheet, row: int, col: int, value: Any, fmt: str | None = None,
         align: Alignment = _CENTER, font: Font | None = None) -> None:
    c = ws.cell(row=row, column=col, value=value)
    c.border, c.alignment = _BORDER, align
    c.font = font or Font(name="Calibri", size=10, color=_INK)
    if fmt:
        c.number_format = fmt


def _label_value(ws: Worksheet, row: int, col: int, label: str, value: Any) -> None:
    ws.cell(row=row, column=col, value=label).font = _LABEL_FONT
    v = ws.cell(row=row, column=col + 1, value=value)
    v.font, v.alignment = _VALUE_FONT, _LEFT


def _summary(ws: Worksheet, files: list[dict], session: str, model: str, generated_by: str,
             number: str, now: datetime) -> None:
    ws.title = "Summary"
    ws["A1"] = "UT wall-thickness data — quality report"
    ws["A1"].font = Font(name="Calibri", bold=True, size=15, color=_INK)
    facts = [("Session", session or "Untitled session"), ("Model", model or "—"), ("Report no.", number),
             ("Date", now.strftime("%d %b %Y, %H:%M")), ("Software", f"NDT Inspector {__version__}"),
             ("Prepared by", generated_by or "—")]
    for i, (k, v) in enumerate(facts):
        _label_value(ws, 3 + i % 3, 1 + (i // 3) * 4, k, v)

    # Key figures
    n = len(files)
    good = sum(f.get("status") == "good" for f in files)
    warn = sum(f.get("status") == "warning" for f in files)
    avg = sum(f.get("quality_pct", 0) for f in files) / n / 100 if n else 0
    with_min = [f for f in files if f.get("min_value") is not None]
    thinnest = min(with_min, key=lambda f: f["min_value"]) if with_min else None
    figures = [("FILES", n, "0"), ("AVERAGE QUALITY", avg, "0.0%"),
               ("GOOD / WARNING / FAIL", f"{good} / {warn} / {n - good - warn}", None),
               ("THINNEST VALID READING", f"{thinnest['min_value']:.2f} mm" if thinnest else "—", None)]
    for i, (label, value, fmt) in enumerate(figures):
        col = 1 + i * 3
        ws.cell(row=7, column=col, value=label).font = _LABEL_FONT
        c = ws.cell(row=8, column=col, value=value)
        c.font, c.alignment = _FIGURE_FONT, _LEFT
        if fmt:
            c.number_format = fmt
    if thinnest:
        ws.cell(row=9, column=10, value=thinnest["filename"]).font = _NOTE_FONT
    ws.cell(row=9, column=7, value=f"Good ≥ {THRESHOLD_GOOD:g}%, Warning ≥ {THRESHOLD_WARNING:g}%").font = _NOTE_FONT

    # Results per file
    ws.cell(row=11, column=1, value="RESULTS PER FILE").font = _SECTION_FONT
    head = ["#", "File", "Pipe type", "Nominal (in)", "Grid", "Cells", "Valid", "Valid %", "Empty", "Empty %",
            "High", "High %", "< Threshold", "< Threshold %", "Confirmed real", "Min (mm)", "Max (mm)",
            "Threshold (mm)", "Quality", "Status"]
    widths = [5, 34, 18, 11, 11, 10, 10, 9, 9, 9, 8, 8, 11, 11, 10, 9, 9, 11, 9, 9]
    hr = 12
    r = _table(ws, hr, head, widths)
    for i, f in enumerate(files, 1):
        total = f.get("total_cells", 0)
        pipe = f.get("pipe_type_name") or f.get("pipe_type", "")
        if f.get("joint_type") not in (None, "", "Standard"):
            pipe += f" · {f['joint_type']}"
        status = f.get("status", "fail")
        values: list[tuple[Any, str | None]] = [
            (i, "0"), (f.get("filename", ""), None), (pipe, None), (f.get("nominal_in"), "0.000"),
            (f.get("grid_size", ""), None), (total, "#,##0"), (f.get("valid_cells", 0), "#,##0"),
            (_pct(f.get("valid_cells", 0), total), "0.0%"), (f.get("empty_count", 0), "#,##0"),
            (_pct(f.get("empty_count", 0), total), "0.0%"), (f.get("above_threshold_count", 0), "#,##0"),
            (_pct(f.get("above_threshold_count", 0), total), "0.0%"), (f.get("below_minimum_count", 0), "#,##0"),
            (_pct(f.get("below_minimum_count", 0), total), "0.0%"), (f.get("below_min_real_count", 0), "#,##0"),
            (f.get("min_value"), "0.00"), (f.get("max_value"), "0.00"), (f.get("minimum_mm_used"), "0.00"),
            ((f.get("quality_pct") or 0) / 100, "0.0%"), (status.upper(), None),
        ]
        for col, (v, fmt) in enumerate(values, 1):
            _put(ws, r, col, "—" if v is None else v, fmt, _LEFT if col in (2, 3) else _CENTER)
        ws.cell(row=r, column=20).font = Font(name="Calibri", bold=True, size=10, color=_STATUS.get(status, _INK))
        ws.cell(row=r, column=19).font = Font(name="Calibri", bold=True, size=10, color=_INK)
        r += 1
    if files:
        ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(head))}{r - 1}"
    ws.freeze_panes = ws.cell(row=hr + 1, column=3)

    # Method, provenance and sign-off
    r += 1
    ws.cell(row=r, column=1, value="METHOD AND LIMITATIONS").font = _SECTION_FONT
    ws.cell(row=r + 1, column=1, value=method_note()).font = _NOTE_FONT
    ws.cell(row=r + 2, column=1, value="High = above 120% of nominal. Thicknesses in mm. This report describes "
            "the quality of the inspection data only; it is not a fitness-for-service or pipe-integrity "
            "assessment and must be reviewed by qualified personnel.").font = _NOTE_FONT
    ws.cell(row=r + 3, column=1, value=provenance(generated_by)).font = _NOTE_FONT
    r += 5
    for i, (label, name) in enumerate((("PREPARED BY", generated_by), ("REVIEWED BY", ""), ("APPROVED BY", ""))):
        col = 2 + i * 6 if i else 1
        ws.cell(row=r, column=col, value=label).font = _LABEL_FONT
        ws.cell(row=r + 1, column=col, value=name or None).font = _VALUE_FONT
        ws.cell(row=r + 3, column=col, value="Signature / date").font = _NOTE_FONT
    _print_setup(ws, f"{hr}:{hr}")


def _file_sheet(wb, idx: int, f: dict) -> None:
    fname = f.get("filename", "Unknown")
    sheet_name = fname[:28] + "…" if len(fname) > 31 else fname
    sheet_name = "".join(c for c in sheet_name if c not in r'\/*?:[]')
    try:
        ws = wb.create_sheet(title=sheet_name)
    except ValueError:
        ws = wb.create_sheet(title=f"File_{idx}")
    status = f.get("status", "fail")
    ws.sheet_properties.tabColor = _STATUS.get(status, _INK)
    ws["A1"] = fname
    ws["A1"].font = Font(name="Calibri", bold=True, size=14, color=_INK)
    s = ws.cell(row=2, column=1, value=f"{f.get('quality_pct', 0):.1f}% · {status.upper()}")
    s.font = Font(name="Calibri", bold=True, size=11, color=_STATUS.get(status, _INK))

    total = f.get("total_cells", 0)
    pipe = f.get("pipe_type_name") or f.get("pipe_type", "")
    settings = [("Pipe type", pipe), ("Joint", f.get("joint_type") or "—"),
                ("Nominal", f"{f.get('nominal_in') or 0:.3f} in · {f.get('nominal_mm') or 0:.2f} mm"),
                ("Threshold", f"{f['minimum_mm_used']:.2f} mm" if f.get("minimum_mm_used") else "Not set"),
                ("Grid", f"{f.get('grid_size', '')} (positions × angles)"),
                ("File SHA-256", f.get("file_sha256") or "not recorded (uploaded before v2.2.1)")]
    ws.cell(row=4, column=1, value="SETTINGS").font = _SECTION_FONT
    for i, (k, v) in enumerate(settings):
        _label_value(ws, 5 + i, 1, k, v)

    counts: list[tuple[str, Any, Any]] = [
        ("Cells", total, None), ("Valid", f.get("valid_cells", 0), _pct(f.get("valid_cells", 0), total)),
        ("Empty / zero", f.get("empty_count", 0), _pct(f.get("empty_count", 0), total)),
        ("Negative", f.get("negative_count", 0), _pct(f.get("negative_count", 0), total)),
        ("High (above 120% of nominal)", f.get("above_threshold_count", 0),
         _pct(f.get("above_threshold_count", 0), total)),
        ("Below threshold", f.get("below_minimum_count", 0), _pct(f.get("below_minimum_count", 0), total)),
        ("Confirmed real (counted valid)", f.get("below_min_real_count", 0),
         _pct(f.get("below_min_real_count", 0), total)),
    ]
    ws.cell(row=12, column=1, value="CELLS").font = _SECTION_FONT
    r = _table(ws, 13, ["", "Count", "Share"])
    for label, count, share in counts:
        _put(ws, r, 1, label, None, _LEFT)
        _put(ws, r, 2, count, "#,##0")
        _put(ws, r, 3, "" if share is None else share, "0.0%")
        r += 1
    r += 1
    ws.cell(row=r, column=1, value="WALL THICKNESS").font = _SECTION_FONT
    for i, (k, key) in enumerate((("Minimum", "min_value"), ("Maximum", "max_value"), ("Mean", "mean_value"))):
        v = f.get(key)
        _label_value(ws, r + 1 + i, 1, k, "—" if v is None else round(v, 2))
        ws.cell(row=r + 1 + i, column=2).number_format = '0.00" mm"'
    r += 5

    cells = f.get("problem_cells") or []
    if cells:
        room = _EXCEL_MAX_ROWS - r - 3
        truncated = len(cells) - room if len(cells) > room else 0
        title = f"CELLS — {len(cells):,}"
        if truncated:
            title += f" (first {room:,} shown, {truncated:,} omitted: Excel row limit)"
        ws.cell(row=r, column=1, value=title).font = _SECTION_FONT
        with_review = any(c["issue"] == "below_min" for c in cells)
        head = ["Position", "Angle", "Thickness (mm)", "Issue"] + (
            ["Review", "Reviewer", "Reviewed", "On the A-scan (mm)"] if with_review else [])
        hr = r + 1
        r = _table(ws, hr, head)
        ordered = sorted(cells, key=lambda c: (_ISSUE_ORDER.get(c["issue"], 9),
                                               c["value"] if c["issue"] == "below_min" and c["value"] is not None
                                               else 0, _num_key(c["row"]), _num_key(c["col"])))
        for c in ordered[:room] if truncated else ordered:
            _put(ws, r, 1, c["row"])
            _put(ws, r, 2, c["col"])
            _put(ws, r, 3, c["value"] if c["value"] is not None else "—", "0.00")
            _put(ws, r, 4, _ISSUE_LABELS.get(c["issue"], c["issue"]), None, _LEFT)
            if with_review:
                review = c.get("review") or "Not reviewed" if c["issue"] == "below_min" else ""
                _put(ws, r, 5, review, None, _LEFT,
                     Font(name="Calibri", size=10, bold=review == "Real",
                          color=_STATUS["fail"] if review == "Real" else _INK))
                _put(ws, r, 6, c.get("reviewer") or "", None, _LEFT)
                _put(ws, r, 7, c.get("reviewed_at") or "")
                _put(ws, r, 8, c.get("measured_mm") or "", "0.000")
            r += 1
        ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(head))}{r - 1}"
        ws.freeze_panes = ws.cell(row=hr + 1, column=1)
        _print_setup(ws, f"{hr}:{hr}")
    else:
        _print_setup(ws)
    for col, width in zip("ABCDEFGH", (30, 14, 14, 24, 14, 18, 17, 18), strict=True):
        ws.column_dimensions[col].width = width


def export_to_excel(
    files_data: list[dict[str, Any]],
    output_path: Path,
    include_details: bool = True,
    session_name: str = "",
    generated_by: str = "",
    model: str = "",
) -> Path:
    files_data = _clean(files_data)
    session_name, generated_by, model = _clean(session_name), _clean(generated_by), _clean(model)
    now = datetime.now()
    wb = openpyxl.Workbook()
    _summary(wb.active, files_data, session_name, model, generated_by, now.strftime("NDT-%Y%m%d-%H%M"), now)
    if include_details:
        for idx, f in enumerate(files_data, 1):
            _file_sheet(wb, idx, f)
    _no_formulas(wb)
    wb.save(output_path)
    return output_path
