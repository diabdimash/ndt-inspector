"""
Excel export for NDT Inspector.

Main table mirrors the session page UI exactly.
Detail sheets provide organised per-file breakdown.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.cleanliness import THRESHOLD_GOOD, THRESHOLD_WARNING
from export.report_info import method_note, provenance

_EXCEL_MAX_ROWS = 1_048_576


# ── Colours & styles ─────────────────────────────────────────────────────────

_PRIMARY     = "1e3a5f"
_HDR_FONT    = Font(bold=True, color="FFFFFF", size=10)
_HDR_FILL    = PatternFill(start_color=_PRIMARY, end_color=_PRIMARY, fill_type="solid")
_GOOD_FILL   = PatternFill(start_color="dcfce7", end_color="dcfce7", fill_type="solid")
_WARN_FILL   = PatternFill(start_color="fef3c7", end_color="fef3c7", fill_type="solid")
_FAIL_FILL   = PatternFill(start_color="fee2e2", end_color="fee2e2", fill_type="solid")
_STRIPE_FILL = PatternFill(start_color="f8fafc", end_color="f8fafc", fill_type="solid")
_BORDER      = Border(*(Side(style="thin", color="d1d5db"),) * 4)
_CTR         = Alignment(horizontal="center", vertical="center", wrap_text=True)
_LEFT        = Alignment(horizontal="left",   vertical="center", wrap_text=True)

_GOOD_FONT   = Font(bold=True, color="16a34a")
_WARN_FONT   = Font(bold=True, color="d97706")
_FAIL_FONT   = Font(bold=True, color="dc2626")
_MUTED_FONT  = Font(size=9, color="888888")
_SECTION_FONT = Font(bold=True, size=10, color=_PRIMARY)


def _status_fill(s):
    return {"good": _GOOD_FILL, "warning": _WARN_FILL}.get(s, _FAIL_FILL)

def _status_font(s):
    return {"good": _GOOD_FONT, "warning": _WARN_FONT}.get(s, _FAIL_FONT)

def _fmt(val, suffix="", d=1):
    if val is None: return "—"
    return f"{val:.{d}f}{suffix}"

def _num_key(label):
    """Sort position labels numerically when they are numbers ("12" after "6")."""
    try:
        return (0, float(label), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(label))

def _count_pct(count, pct):
    """Format as 'count\npct%' like the UI table."""
    p = f"{pct:.1f}%" if pct is not None else ""
    return f"{count:,}\n{p}"


# ── Public API ───────────────────────────────────────────────────────────────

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


def export_to_excel(
    files_data: list[dict[str, Any]],
    output_path: Path,
    include_details: bool = True,
    session_name: str = "",
    generated_by: str = "",
) -> Path:
    files_data = _clean(files_data)
    session_name = _clean(session_name)
    generated_by = _clean(generated_by)
    wb = openpyxl.Workbook()

    # ══════════════════════════════════════════════════════════════════════
    #  SUMMARY SHEET
    # ══════════════════════════════════════════════════════════════════════
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_properties.tabColor = _PRIMARY

    # Title
    title = session_name or "NDT Data Quality Report"
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=16, color=_PRIMARY)
    ws.merge_cells("A1:H1")

    ws["A2"] = (f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  \u00B7  "
                f"{provenance(generated_by)}")
    ws["A2"].font = Font(italic=True, color="888888", size=9)
    ws["A3"] = method_note()
    ws["A3"].font = Font(italic=True, color="888888", size=9)

    # Summary stats row
    n = len(files_data)
    good = sum(1 for f in files_data if f.get("status") == "good")
    warn = sum(1 for f in files_data if f.get("status") == "warning")
    fail = sum(1 for f in files_data if f.get("status") == "fail")
    avg_q = sum(f.get("quality_pct", 0) for f in files_data) / n if n else 0

    g, w = f"{THRESHOLD_GOOD:g}", f"{THRESHOLD_WARNING:g}"
    stat_labels = ["Files Analysed", "Avg Quality", f"Good (≥{g}%)", f"Warning ({w}–{g}%)", f"Failed (<{w}%)"]
    stat_values = [str(n), f"{avg_q:.1f}%", str(good), str(warn), str(fail)]
    stat_fills  = [None, None, _GOOD_FILL, _WARN_FILL, _FAIL_FILL]

    for col, (lbl, val, fill) in enumerate(zip(stat_labels, stat_values, stat_fills, strict=True), 1):
        lc = ws.cell(row=4, column=col, value=lbl)
        lc.font, lc.fill, lc.alignment, lc.border = _HDR_FONT, _HDR_FILL, _CTR, _BORDER
        vc = ws.cell(row=5, column=col, value=val)
        vc.font = Font(bold=True, size=12)
        vc.alignment, vc.border = _CTR, _BORDER
        if fill:
            vc.fill = fill

    # ── Main table (mirrors UI) ──────────────────────────────────────────
    hdr_row = 7
    headers = ["#", "Filename", "Type", "Nom", "Quality", "Status",
               "Total", "Valid", "Empty", "High", "<Min",
               "Min", "Max", "Thres"]
    widths  = [5, 40, 8, 9, 10, 10,
               13, 13, 13, 13, 13,
               9, 9, 9]

    for col, (h, width) in enumerate(zip(headers, widths, strict=True), 1):
        c = ws.cell(row=hdr_row, column=col, value=h)
        c.font, c.fill, c.alignment, c.border = _HDR_FONT, _HDR_FILL, _CTR, _BORDER
        ws.column_dimensions[get_column_letter(col)].width = width

    for idx, fd in enumerate(files_data, 1):
        r = hdr_row + idx
        status = fd.get("status", "fail")
        stripe = _STRIPE_FILL if idx % 2 == 0 else None

        vals = [
            str(idx),
            fd.get("filename", ""),
            fd.get("pipe_type", ""),
            f'{fd.get("nominal_in", 0):.3f}"',
            f'{fd.get("quality_pct", 0):.1f}%',
            status.upper(),
            str(fd.get("total_cells", 0)),
            _count_pct(fd.get("valid_cells", 0),    fd.get("quality_pct")),
            _count_pct(fd.get("empty_count", 0),     fd.get("empty_pct")),
            _count_pct(fd.get("above_threshold_count", 0), fd.get("above_threshold_pct")),
            _count_pct(fd.get("below_minimum_count", 0),   fd.get("below_minimum_pct")),
            _fmt(fd.get("min_value"), "", 1),
            _fmt(fd.get("max_value"), "", 1),
            _fmt(fd.get("minimum_mm_used"), "", 1) if fd.get("minimum_mm_used") else "—",
        ]

        for col, v in enumerate(vals, 1):
            c = ws.cell(row=r, column=col, value=v)
            c.border = _BORDER
            c.alignment = _CTR if col != 2 else _LEFT

            if stripe and col not in (5, 6):
                c.fill = stripe

            # Quality + Status cells get status colour
            if col == 5:
                c.fill = _status_fill(status)
                c.font = Font(bold=True, size=10)
            elif col == 6:
                c.fill = _status_fill(status)
                c.font = _status_font(status)

    # Row height for count+pct lines
    for r in range(hdr_row + 1, hdr_row + len(files_data) + 1):
        ws.row_dimensions[r].height = 32

    # ══════════════════════════════════════════════════════════════════════
    #  DETAIL SHEETS
    # ══════════════════════════════════════════════════════════════════════
    if include_details:
        for idx, fd in enumerate(files_data, 1):
            fname = fd.get("filename", "Unknown")
            sheet_name = fname[:28] + "…" if len(fname) > 31 else fname
            sheet_name = "".join(c for c in sheet_name if c not in r'\/*?:[]')
            try:
                wsd = wb.create_sheet(title=sheet_name)
            except ValueError:
                wsd = wb.create_sheet(title=f"File_{idx}")

            status = fd.get("status", "fail")
            wsd.sheet_properties.tabColor = (
                "22c55e" if status == "good" else "f59e0b" if status == "warning" else "ef4444"
            )

            # ── File title ───────────────────────────────────────────────
            wsd["A1"] = fname
            wsd["A1"].font = Font(bold=True, size=14, color=_PRIMARY)
            wsd.merge_cells("A1:D1")

            quality_str = f'{fd.get("quality_pct", 0):.1f}%'
            wsd["A2"] = f"{quality_str}  —  {status.upper()}"
            wsd["A2"].font = Font(bold=True, size=12,
                                  color="22c55e" if status == "good"
                                  else "d97706" if status == "warning" else "dc2626")

            # ── Sections ─────────────────────────────────────────────────
            row = 4

            def _section(title, items, wsd=wsd):
                nonlocal row
                wsd.cell(row=row, column=1, value=title).font = _SECTION_FONT
                row += 1
                for label, value in items:
                    wsd.cell(row=row, column=1, value=label).font = Font(color="555555")
                    wsd.cell(row=row, column=2, value=value).font = Font(bold=True)
                    wsd.cell(row=row, column=1).border = _BORDER
                    wsd.cell(row=row, column=2).border = _BORDER
                    row += 1
                row += 1

            _section("Pipe Information", [
                ("Pipe Type",     fd.get("pipe_type", "")),
                ("Nominal",       f'{_fmt(fd.get("nominal_in"), chr(34), 3)}  ({_fmt(fd.get("nominal_mm"), " mm", 2)})'),
                ("Min Real",      _fmt(fd.get("minimum_mm_used"), " mm", 2) if fd.get("minimum_mm_used") else "—"),
                ("File SHA-256",  fd.get("file_sha256") or "not recorded (uploaded before v2.2.1)"),
            ])

            _section("Wall Thickness (mm)", [
                ("Minimum",  _fmt(fd.get("min_value"),  " mm", 2)),
                ("Maximum",  _fmt(fd.get("max_value"),  " mm", 2)),
                ("Mean",     _fmt(fd.get("mean_value"), " mm", 2)),
            ])

            _section("Cell Counts", [
                ("Total Cells",   f'{fd.get("total_cells", 0):,}'),
                ("Valid Cells",   f'{fd.get("valid_cells", 0):,}'),
                ("Filtered Out",  f'{fd.get("total_filtered", 0):,}'),
            ])

            _section("Issue Breakdown", [
                ("Empty / Zero",    f'{fd.get("empty_count", 0):,}  ({_fmt(fd.get("empty_pct"), "%")})'),
                ("Negative",        f'{fd.get("negative_count", 0):,}  ({_fmt(fd.get("negative_pct"), "%")})'),
                ("Above Threshold", f'{fd.get("above_threshold_count", 0):,}  ({_fmt(fd.get("above_threshold_pct"), "%")})'),
                ("Below Minimum",   f'{fd.get("below_minimum_count", 0):,}  ({_fmt(fd.get("below_minimum_pct"), "%")})'),
                ("Below Min, confirmed real (counted valid)",
                 f'{fd.get("below_min_real_count", 0):,}  ({_fmt(fd.get("below_min_real_pct"), "%")})'),
            ])

            # ── Problem cells table ──────────────────────────────────────
            cells = fd.get("problem_cells", [])
            if cells:
                # Keep within Excel's sheet row limit (header + note rows)
                room = _EXCEL_MAX_ROWS - row - 3
                truncated = len(cells) - room if len(cells) > room else 0
                title = f"Problematic Cells ({len(cells):,})"
                if truncated:
                    title += f" — first {room:,} shown, {truncated:,} omitted (Excel row limit)"
                wsd.cell(row=row, column=1, value=title).font = _SECTION_FONT
                row += 1

                _ISSUE_LABELS = {
                    "empty": "Empty/Zero", "negative": "Negative",
                    "above": "Above Threshold", "below_min": "Below Minimum",
                }

                with_review = any(c["issue"] == "below_min" for c in cells)
                heads = ["Row", "Col", "Value (mm)", "Issue"] + (
                    ["Review", "Reviewer", "Reviewed", "Measured (mm)"] if with_review else [])
                for col, h in enumerate(heads, 1):
                    c = wsd.cell(row=row, column=col, value=h)
                    c.font, c.fill, c.alignment, c.border = _HDR_FONT, _HDR_FILL, _CTR, _BORDER
                row += 1

                _ISSUE_FILLS = {
                    "empty":     PatternFill(start_color="e5e7eb", end_color="e5e7eb", fill_type="solid"),
                    "negative":  PatternFill(start_color="fecaca", end_color="fecaca", fill_type="solid"),
                    "above":     PatternFill(start_color="fed7aa", end_color="fed7aa", fill_type="solid"),
                    "below_min": PatternFill(start_color="fde68a", end_color="fde68a", fill_type="solid"),
                }

                issue_order = {"empty": 0, "negative": 1, "above": 2, "below_min": 3}
                cells_sorted = sorted(cells, key=lambda c: (
                    issue_order.get(c["issue"], 9), _num_key(c["row"]), _num_key(c["col"])
                ))
                if truncated:
                    cells_sorted = cells_sorted[:room]

                for cell in cells_sorted:
                    issue = cell["issue"]
                    wsd.cell(row=row, column=1, value=cell["row"]).alignment = _CTR
                    wsd.cell(row=row, column=2, value=cell["col"]).alignment = _CTR
                    wsd.cell(row=row, column=3, value=f'{cell["value"]:.2f}' if cell["value"] is not None else "—").alignment = _CTR
                    ic = wsd.cell(row=row, column=4, value=_ISSUE_LABELS.get(issue, issue))
                    ic.alignment = _LEFT
                    fill = _ISSUE_FILLS.get(issue)
                    if fill:
                        ic.fill = fill
                    if with_review and issue == "below_min":
                        rc = wsd.cell(row=row, column=5, value=cell.get("review") or "Not reviewed")
                        rc.alignment = _LEFT
                        if cell.get("review") == "Real":
                            rc.fill = _GOOD_FILL
                        if cell.get("review"):
                            wsd.cell(row=row, column=6, value=cell.get("reviewer") or "")
                            wsd.cell(row=row, column=7, value=cell.get("reviewed_at") or "")
                            m = cell.get("measured_mm")
                            wsd.cell(row=row, column=8, value=f"{m:.3f}" if m else "").alignment = _CTR
                    row += 1

                row += 1

            wsd.column_dimensions["A"].width = 20
            wsd.column_dimensions["B"].width = 32
            wsd.column_dimensions["C"].width = 14
            wsd.column_dimensions["D"].width = 18
            wsd.column_dimensions["E"].width = 14
            wsd.column_dimensions["F"].width = 16
            wsd.column_dimensions["G"].width = 17
            wsd.column_dimensions["H"].width = 14

    _no_formulas(wb)
    wb.save(output_path)
    return output_path
