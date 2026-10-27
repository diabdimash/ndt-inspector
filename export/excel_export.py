"""
Excel export for NDT Inspector: the data, ready to sort, filter and reuse.

The Summary sheet is the session's name, one line saying who made it and
when, and one row per file. Each file gets a sheet with its settings and,
if asked for, its cells with their review. Figures are stored as numbers
with number formats (so they sort, filter and add up), header rows are
frozen and filtered, and sheets print landscape, one page wide.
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

from export.report_info import provenance

_EXCEL_MAX_ROWS = 1_048_576

# ── Styles: plain, colour only on status ─────────────────────────────────────

_INK, _GREY, _RULE, _HEAD = "222222", "666666", "BDBDBD", "EDEDED"
_STATUS = {"good": "16683A", "warning": "8A5300", "fail": "B42318"}
_SIDE = Side(style="thin", color=_RULE)
_BORDER = Border(left=_SIDE, right=_SIDE, top=_SIDE, bottom=_SIDE)
_HEAD_FILL = PatternFill("solid", start_color=_HEAD, end_color=_HEAD)
_HEAD_FONT = Font(name="Calibri", bold=True, size=10, color=_INK)
_BODY_FONT = Font(name="Calibri", size=10, color=_INK)
_LABEL_FONT = Font(name="Calibri", size=10, color=_GREY)
_VALUE_FONT = Font(name="Calibri", bold=True, size=10, color=_INK)
_TITLE_FONT = Font(name="Calibri", bold=True, size=14, color=_INK)
_NOTE_FONT = Font(name="Calibri", size=9, color=_GREY)
_CENTER = Alignment(horizontal="center", vertical="center")
_LEFT = Alignment(horizontal="left", vertical="center")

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


def _print_setup(ws: Worksheet, title_rows: str | None = None) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddFooter.right.text = "&8Page &P of &N"
    if title_rows:
        ws.print_title_rows = title_rows


def _header(ws: Worksheet, row: int, headers: list[str], widths: Sequence[float] | None = None) -> int:
    """Write a header row at ``row``; returns the first data row."""
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=col, value=h)
        c.font, c.fill, c.border = _HEAD_FONT, _HEAD_FILL, _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if widths:
            ws.column_dimensions[get_column_letter(col)].width = widths[col - 1]
    return row + 1


def _put(ws: Worksheet, row: int, col: int, value: Any, fmt: str | None = None,
         align: Alignment = _CENTER, font: Font | None = None) -> None:
    c = ws.cell(row=row, column=col, value="—" if value is None else value)
    c.border, c.alignment, c.font = _BORDER, align, font or _BODY_FONT
    if fmt and value is not None:
        c.number_format = fmt


def _pipe(f: dict) -> str:
    pipe = f.get("pipe_type_name") or f.get("pipe_type", "")
    if f.get("joint_type") not in (None, "", "Standard"):
        pipe += f" · {f['joint_type']}"
    return pipe


def _summary(ws: Worksheet, files: list[dict], session: str, model: str, generated_by: str) -> None:
    ws.title = "Summary"
    ws["A1"] = session or "NDT Inspector report"
    ws["A1"].font = _TITLE_FONT
    made = datetime.now().strftime("%d %b %Y, %H:%M")
    ws["A2"] = " · ".join(p for p in (f"Model {model}" if model else "", made, provenance(generated_by)) if p)
    ws["A2"].font = _NOTE_FONT

    head = ["#", "File", "Pipe type", "Nominal (in)", "Grid", "Quality", "Status", "Valid", "Empty",
            "High", "< Threshold", "Confirmed real", "Min (mm)", "Max (mm)", "Threshold (mm)"]
    widths = [5, 34, 22, 12, 12, 10, 10, 11, 10, 9, 12, 13, 11, 11, 14]
    hr = 4
    r = _header(ws, hr, head, widths)
    for i, f in enumerate(files, 1):
        status = f.get("status", "fail")
        values: list[tuple[Any, str | None]] = [
            (i, "0"), (f.get("filename", ""), None), (_pipe(f), None), (f.get("nominal_in"), "0.000"),
            (f.get("grid_size", ""), None), ((f.get("quality_pct") or 0) / 100, "0.0%"), (status.upper(), None),
            (f.get("valid_cells", 0), "#,##0"), (f.get("empty_count", 0), "#,##0"),
            (f.get("above_threshold_count", 0), "#,##0"), (f.get("below_minimum_count", 0), "#,##0"),
            (f.get("below_min_real_count", 0), "#,##0"), (f.get("min_value"), "0.00"),
            (f.get("max_value"), "0.00"), (f.get("minimum_mm_used"), "0.00"),
        ]
        for col, (v, fmt) in enumerate(values, 1):
            _put(ws, r, col, v, fmt, _LEFT if col in (2, 3) else _CENTER)
        ws.cell(row=r, column=7).font = Font(name="Calibri", bold=True, size=10, color=_STATUS.get(status, _INK))
        r += 1
    if files:
        ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(head))}{r - 1}"
    ws.freeze_panes = ws.cell(row=hr + 1, column=3)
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
    ws["A1"].font = _TITLE_FONT
    s = ws.cell(row=2, column=1, value=f"Quality {f.get('quality_pct', 0):.1f}% · {status.upper()}")
    s.font = Font(name="Calibri", bold=True, size=10, color=_STATUS.get(status, _INK))

    def mm(v):
        return "—" if v is None else f"{v:.2f} mm"
    facts = [("Pipe type", _pipe(f)),
             ("Nominal", f"{f.get('nominal_in') or 0:.3f} in · {f.get('nominal_mm') or 0:.2f} mm"),
             ("Threshold", mm(f.get("minimum_mm_used")) if f.get("minimum_mm_used") else "Not set"),
             ("Grid", f"{f.get('grid_size', '')} (positions × angles)"),
             ("Min / max / mean", f"{mm(f.get('min_value'))} / {mm(f.get('max_value'))} / {mm(f.get('mean_value'))}"),
             ("File SHA-256", f.get("file_sha256") or "not recorded (uploaded before v2.2.1)")]
    for i, (k, v) in enumerate(facts):
        ws.cell(row=4 + i, column=1, value=k).font = _LABEL_FONT
        ws.cell(row=4 + i, column=2, value=v).font = _VALUE_FONT
    r = 4 + len(facts) + 1

    cells = f.get("problem_cells") or []
    if cells:
        room = _EXCEL_MAX_ROWS - r - 3
        truncated = len(cells) - room if len(cells) > room else 0
        if truncated:
            ws.cell(row=r, column=1, value=f"First {room:,} of {len(cells):,} cells shown "
                                           "(Excel row limit)").font = _NOTE_FONT
            r += 1
        with_review = any(c["issue"] == "below_min" for c in cells)
        head = ["Position", "Angle", "Thickness (mm)", "Issue"] + (
            ["Review", "Reviewer", "Reviewed", "On the A-scan (mm)"] if with_review else [])
        hr = r
        r = _header(ws, hr, head)
        ordered = sorted(cells, key=lambda c: (_ISSUE_ORDER.get(c["issue"], 9),
                                               c["value"] if c["issue"] == "below_min" and c["value"] is not None
                                               else 0, _num_key(c["row"]), _num_key(c["col"])))
        for c in ordered[:room] if truncated else ordered:
            _put(ws, r, 1, c["row"])
            _put(ws, r, 2, c["col"])
            _put(ws, r, 3, c["value"], "0.00")
            _put(ws, r, 4, _ISSUE_LABELS.get(c["issue"], c["issue"]), None, _LEFT)
            if with_review:
                review = (c.get("review") or "Not reviewed") if c["issue"] == "below_min" else ""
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
    for col, width in zip("ABCDEFGH", (18, 14, 15, 26, 14, 18, 17, 18), strict=True):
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
    wb = openpyxl.Workbook()
    _summary(wb.active, files_data, session_name, model, generated_by)
    if include_details:
        for idx, f in enumerate(files_data, 1):
            _file_sheet(wb, idx, f)
    _no_formulas(wb)
    wb.save(output_path)
    return output_path
