"""
Excel export for NDT Inspector: the data, readable and ready to reuse.

Summary sheet: the session's name and one line saying who made it and when,
four key figures, and one row per file as an Excel table (banded rows,
sort and filter built in, a data bar on Quality, the status coloured).
Each file gets a sheet with its settings and cell counts side by side and,
if asked for, its cells with their review as another table. Figures are
stored as numbers with number formats (they sort, filter and add up),
headers are frozen and every sheet prints landscape, one page wide.
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import CellIsRule, DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from export.report_info import provenance

_EXCEL_MAX_ROWS = 1_048_576

# ── Styles: the app's colours, used sparingly ────────────────────────────────

_INK, _GREY, _RULE = "1F2937", "6B7280", "D9DEE7"
_TILE = "F5F7FB"
_STATUS = {"good": "16683A", "warning": "8A5300", "fail": "B42318"}
_STATUS_FILL = {"GOOD": "E7F6EC", "WARNING": "FFF3D6", "FAIL": "FDEBEC"}
_SIDE = Side(style="thin", color=_RULE)
_BORDER = Border(left=_SIDE, right=_SIDE, top=_SIDE, bottom=_SIDE)
_LABEL_FILL = PatternFill("solid", start_color=_TILE, end_color=_TILE)
_BODY = Font(name="Calibri", size=10, color=_INK)
_LABEL = Font(name="Calibri", size=9, color=_GREY)
_VALUE = Font(name="Calibri", bold=True, size=10, color=_INK)
_FIGURE = Font(name="Calibri", bold=True, size=14, color=_INK)
_TITLE = Font(name="Calibri", bold=True, size=16, color=_INK)
_SECTION = Font(name="Calibri", bold=True, size=11, color=_INK)
_NOTE = Font(name="Calibri", size=9, color=_GREY)
_CENTER = Alignment(horizontal="center", vertical="center")
_LEFT = Alignment(horizontal="left", vertical="center")
_TABLE_STYLE = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)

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


def _table(ws: Worksheet, name: str, first_row: int, headers: list[str], rows: list[list[Any]],
           formats: Sequence[str | None], widths: Sequence[float] | None = None) -> int:
    """Write ``rows`` under ``headers`` as an Excel table; returns the last row."""
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=first_row, column=col, value=h)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if widths:
            ws.column_dimensions[get_column_letter(col)].width = widths[col - 1]
    ws.row_dimensions[first_row].height = 30
    r = first_row
    for row in rows:
        r += 1
        for col, v in enumerate(row, 1):
            c = ws.cell(row=r, column=col, value="—" if v is None else v)
            c.font = _BODY
            c.alignment = _CENTER
            fmt = formats[col - 1]
            if fmt and v is not None:
                c.number_format = fmt
    last = max(r, first_row + 1)    # a table needs a data row
    t = Table(displayName=name, ref=f"A{first_row}:{get_column_letter(len(headers))}{last}")
    t.tableStyleInfo = _TABLE_STYLE
    ws.add_table(t)
    return last


def _pipe(f: dict) -> str:
    pipe = f.get("pipe_type_name") or f.get("pipe_type", "")
    if f.get("joint_type") not in (None, "", "Standard"):
        pipe += f" · {f['joint_type']}"
    return pipe


def _tile(ws: Worksheet, row: int, col: int, label: str, value: Any, note: str = "",
          fmt: str | None = None, width: int = 2) -> None:
    """A key figure: label, big value and a note, on a light tile ``width`` columns wide."""
    for r in range(row, row + 3):
        for c in range(col, col + width):
            ws.cell(row=r, column=c).fill = _LABEL_FILL
    ws.cell(row=row, column=col, value=label.upper()).font = _LABEL
    v = ws.cell(row=row + 1, column=col, value=value)
    v.font, v.alignment = _FIGURE, _LEFT
    if fmt:
        v.number_format = fmt
    if note:
        ws.cell(row=row + 2, column=col, value=note).font = _NOTE


def _summary(ws: Worksheet, files: list[dict], session: str, model: str, generated_by: str) -> None:
    ws.title = "Summary"
    ws.sheet_view.showGridLines = True
    ws["A1"] = session or "NDT Inspector report"
    ws["A1"].font = _TITLE
    made = datetime.now().strftime("%d %b %Y, %H:%M")
    ws["A2"] = " · ".join(p for p in (f"Model {model}" if model else "", made, provenance(generated_by)) if p)
    ws["A2"].font = _NOTE

    n = len(files)
    good = sum(f.get("status") == "good" for f in files)
    warn = sum(f.get("status") == "warning" for f in files)
    avg = sum(f.get("quality_pct", 0) for f in files) / n / 100 if n else 0
    lowest = min(files, key=lambda f: f.get("quality_pct", 0)) if files else None
    with_min = [f for f in files if f.get("min_value") is not None]
    thinnest = min(with_min, key=lambda f: f["min_value"]) if with_min else None
    _tile(ws, 4, 2, "Files", n)
    _tile(ws, 4, 5, "Average quality", avg, f"lowest {lowest['quality_pct']:.1f}%" if lowest and n > 1 else "",
          "0.0%")
    _tile(ws, 4, 8, "Good / Warning / Fail", f"{good} / {warn} / {n - good - warn}")
    _tile(ws, 4, 11, "Thinnest valid reading", f"{thinnest['min_value']:.2f} mm" if thinnest else "—",
          thinnest["filename"] if thinnest else "", width=3)

    head = ["#", "File", "Pipe type", "Nominal (in)", "Grid", "Quality", "Status", "Valid", "Empty",
            "High", "< Threshold", "Confirmed real", "Min (mm)", "Max (mm)", "Threshold (mm)"]
    formats = ["0", None, None, "0.000", None, "0.0%", None, "#,##0", "#,##0", "#,##0", "#,##0", "#,##0",
               "0.00", "0.00", "0.00"]
    widths = [5, 34, 22, 12, 12, 11, 11, 11, 10, 9, 12, 13, 11, 11, 14]
    rows = [[i, f.get("filename", ""), _pipe(f), f.get("nominal_in"), f.get("grid_size", ""),
             (f.get("quality_pct") or 0) / 100, f.get("status", "fail").upper(), f.get("valid_cells", 0),
             f.get("empty_count", 0), f.get("above_threshold_count", 0), f.get("below_minimum_count", 0),
             f.get("below_min_real_count", 0), f.get("min_value"), f.get("max_value"), f.get("minimum_mm_used")]
            for i, f in enumerate(files, 1)]
    hr = 8
    last = _table(ws, "Files", hr, head, rows, formats, widths)
    for r in range(hr + 1, last + 1):
        ws.cell(row=r, column=2).alignment = ws.cell(row=r, column=3).alignment = _LEFT
    if files:
        ws.conditional_formatting.add(f"F{hr + 1}:F{last}", DataBarRule(
            start_type="num", start_value=0, end_type="num", end_value=1, color="3BA55C"))
        for label, fill in _STATUS_FILL.items():
            colour = _STATUS[label.lower()]
            ws.conditional_formatting.add(f"G{hr + 1}:G{last}", CellIsRule(
                operator="equal", formula=[f'"{label}"'], fill=PatternFill("solid", start_color=fill, end_color=fill),
                font=Font(bold=True, color=colour)))
        ws.conditional_formatting.add(f"K{hr + 1}:K{last}", CellIsRule(
            operator="greaterThan", formula=["0"], font=Font(bold=True, color=_STATUS["fail"])))
    ws.freeze_panes = ws.cell(row=hr + 1, column=3)
    _print_setup(ws, f"{hr}:{hr}")


def _block(ws: Worksheet, row: int, col: int, title: str, items: list[tuple[str, Any, str | None]]) -> int:
    """A titled two-column block (label on a light fill, value bold); returns its last row."""
    ws.cell(row=row, column=col, value=title).font = _SECTION
    for i, (k, v, fmt) in enumerate(items, 1):
        lc = ws.cell(row=row + i, column=col, value=k)
        lc.font, lc.fill, lc.border = _LABEL, _LABEL_FILL, _BORDER
        vc = ws.cell(row=row + i, column=col + 1, value="—" if v is None else v)
        vc.font, vc.border, vc.alignment = _VALUE, _BORDER, _LEFT
        if fmt and v is not None:
            vc.number_format = fmt
    return row + len(items)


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
    ws["A1"].font = _TITLE
    s = ws.cell(row=2, column=1, value=f"Quality {f.get('quality_pct', 0):.1f}% · {status.upper()}")
    fill = _STATUS_FILL.get(status.upper(), "FFFFFF")
    s.font = Font(name="Calibri", bold=True, size=10, color=_STATUS.get(status, _INK))
    s.fill = PatternFill("solid", start_color=fill, end_color=fill)

    total = f.get("total_cells", 0) or 0

    def share(n):
        return n / total if total else None
    end = _block(ws, 4, 1, "Settings", [
        ("Pipe type", _pipe(f), None),
        ("Nominal (in)", f.get("nominal_in"), "0.000"),
        ("Nominal (mm)", f.get("nominal_mm"), "0.00"),
        ("Threshold (mm)", f.get("minimum_mm_used"), "0.00"),
        ("Grid", f"{f.get('grid_size', '')} (positions × angles)", None),
        ("Min / max (mm)", f"{f['min_value']:.2f} / {f['max_value']:.2f}"
         if f.get("min_value") is not None and f.get("max_value") is not None else None, None),
        ("File SHA-256", f.get("file_sha256") or "not recorded", None),
    ])
    counts = [("Valid", f.get("valid_cells", 0)), ("Empty / zero", f.get("empty_count", 0)),
              ("Negative", f.get("negative_count", 0)), ("High (> 120 %)", f.get("above_threshold_count", 0)),
              ("Below threshold", f.get("below_minimum_count", 0)),
              ("Confirmed real (valid)", f.get("below_min_real_count", 0))]
    ws.cell(row=4, column=5, value="Cells").font = _SECTION
    for i, (label, n) in enumerate(counts, 1):
        lc = ws.cell(row=4 + i, column=5, value=label)
        lc.font, lc.fill, lc.border = _LABEL, _LABEL_FILL, _BORDER
        for col, (v, fmt) in enumerate(((n, "#,##0"), (share(n), "0.0%")), 6):
            c = ws.cell(row=4 + i, column=col, value="" if v is None else v)
            c.font, c.border, c.alignment, c.number_format = _VALUE, _BORDER, _CENTER, fmt
    r = max(end, 4 + len(counts)) + 2

    cells = f.get("problem_cells") or []
    if cells:
        room = _EXCEL_MAX_ROWS - r - 3
        truncated = len(cells) - room if len(cells) > room else 0
        title = f"Cells — {len(cells):,}" + (f" (first {room:,} shown: Excel row limit)" if truncated else "")
        ws.cell(row=r, column=1, value=title).font = _SECTION
        with_review = any(c["issue"] == "below_min" for c in cells)
        head = ["Position", "Angle", "Thickness (mm)", "Issue"] + (
            ["Review", "Reviewer", "Reviewed", "On the A-scan (mm)"] if with_review else [])
        ordered = sorted(cells, key=lambda c: (_ISSUE_ORDER.get(c["issue"], 9),
                                               c["value"] if c["issue"] == "below_min" and c["value"] is not None
                                               else 0, _num_key(c["row"]), _num_key(c["col"])))
        rows = []
        for c in ordered[:room] if truncated else ordered:
            row = [c["row"], c["col"], c["value"], _ISSUE_LABELS.get(c["issue"], c["issue"])]
            if with_review:
                review = (c.get("review") or "Not reviewed") if c["issue"] == "below_min" else ""
                row += [review, c.get("reviewer") or "", c.get("reviewed_at") or "", c.get("measured_mm") or ""]
            rows.append(row)
        hr = r + 1
        last = _table(ws, f"Cells_{idx}", hr, head, rows, [None, None, "0.00", None, None, None, None, "0.000"])
        for rr in range(hr + 1, last + 1):
            ws.cell(row=rr, column=4).alignment = _LEFT
        if with_review:
            ws.conditional_formatting.add(f"E{hr + 1}:E{last}", CellIsRule(
                operator="equal", formula=['"Real"'], font=Font(bold=True, color=_STATUS["fail"])))
            ws.conditional_formatting.add(f"E{hr + 1}:E{last}", CellIsRule(
                operator="equal", formula=['"Not real"'], font=Font(color=_GREY)))
        ws.freeze_panes = ws.cell(row=hr + 1, column=1)
        _print_setup(ws, f"{hr}:{hr}")
    else:
        _print_setup(ws)
    for letter, width in zip("ABCDEFGH", (18, 16, 15, 28, 22, 12, 16, 18), strict=True):
        ws.column_dimensions[letter].width = width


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
