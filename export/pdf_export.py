# """
# PDF export for NDT Inspector.

# Generates a landscape A4 summary report using ReportLab.
# """

# from pathlib import Path
# from datetime import datetime
# from typing import List, Dict, Any

# from reportlab.lib import colors
# from reportlab.lib.pagesizes import A4, landscape
# from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
# from reportlab.lib.units import mm
# from reportlab.lib.enums import TA_CENTER
# from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer


# _PRIMARY   = colors.HexColor("#1e3a5f")
# _GOOD      = colors.HexColor("#22c55e")
# _WARNING   = colors.HexColor("#f59e0b")
# _FAIL      = colors.HexColor("#ef4444")
# _LIGHT_GRAY = colors.HexColor("#f3f4f6")


# def _status_color(status: str) -> colors.Color:
#     return {"good": _GOOD, "warning": _WARNING}.get(status, _FAIL)


# def export_to_pdf(
#     files_data: List[Dict[str, Any]],
#     output_path: Path,
# ) -> Path:
#     doc = SimpleDocTemplate(
#         str(output_path),
#         pagesize=landscape(A4),
#         rightMargin=20 * mm, leftMargin=20 * mm,
#         topMargin=15 * mm,  bottomMargin=15 * mm,
#     )

#     styles = getSampleStyleSheet()
#     elements: list = []

#     title_style = ParagraphStyle(
#         "RPTitle", parent=styles["Heading1"],
#         fontSize=18, textColor=_PRIMARY, alignment=TA_CENTER, spaceAfter=5,
#     )
#     subtitle_style = ParagraphStyle(
#         "RPSub", parent=styles["Normal"],
#         fontSize=10, textColor=colors.gray, alignment=TA_CENTER, spaceAfter=15,
#     )
#     section_style = ParagraphStyle(
#         "RPSec", parent=styles["Heading2"],
#         fontSize=12, textColor=_PRIMARY, spaceBefore=10, spaceAfter=8,
#     )

#     # Header
#     elements.append(Paragraph("NDT Data Quality Report", title_style))
#     elements.append(Paragraph(
#         f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", subtitle_style))

#     # Summary
#     elements.append(Paragraph("Summary Statistics", section_style))
#     n = len(files_data)
#     good = sum(1 for f in files_data if f.get("status") == "good")
#     warn = sum(1 for f in files_data if f.get("status") == "warning")
#     fail = sum(1 for f in files_data if f.get("status") == "fail")
#     avg  = sum(f.get("quality_pct", 0) for f in files_data) / n if n else 0

#     st = Table(
#         [["Total Files", "Avg Quality", "Good (\u226590%)", "Warning (80-90%)", "Failed (<80%)"],
#          [str(n), f"{avg:.1f}%", str(good), str(warn), str(fail)]],
#         colWidths=[80, 90, 80, 100, 80],
#     )
#     st.setStyle(TableStyle([
#         ("BACKGROUND", (0, 0), (-1, 0), _PRIMARY),
#         ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
#         ("ALIGN",      (0, 0), (-1, -1), "CENTER"),
#         ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
#         ("FONTSIZE",   (0, 0), (-1, -1), 10),
#         ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
#         ("TOPPADDING",    (0, 0), (-1, -1), 8),
#         ("BACKGROUND", (0, 1), (-1, 1), _LIGHT_GRAY),
#         ("GRID",       (0, 0), (-1, -1), 0.5, colors.gray),
#     ]))
#     elements.append(st)
#     elements.append(Spacer(1, 15))

#     # File table
#     elements.append(Paragraph("File Analysis Results", section_style))
#     headers = ["#", "Filename", "Grid", "Type", "Nominal", "Quality",
#                "Status", "Valid", "Empty", "Neg", "High"]
#     table_data = [headers]
#     for i, fd in enumerate(files_data, 1):
#         table_data.append([
#             str(i),
#             fd.get("filename", "")[:35],
#             fd.get("grid_size", ""),
#             fd.get("pipe_type", ""),
#             f"{fd.get('nominal_in', 0):.3f}\"",
#             f"{fd.get('quality_pct', 0):.1f}%",
#             fd.get("status", "").upper(),
#             str(fd.get("valid_cells", 0)),
#             str(fd.get("empty_count", 0)),
#             str(fd.get("negative_count", 0)),
#             str(fd.get("above_threshold_count", 0)),
#         ])

#     cw = [25, 150, 55, 40, 50, 50, 55, 50, 45, 45, 45]
#     ft = Table(table_data, colWidths=cw)
#     style = [
#         ("BACKGROUND", (0, 0), (-1, 0), _PRIMARY),
#         ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
#         ("ALIGN",      (0, 0), (-1, -1), "CENTER"),
#         ("ALIGN",      (1, 1), (1, -1), "LEFT"),
#         ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
#         ("FONTSIZE",   (0, 0), (-1, -1), 8),
#         ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
#         ("TOPPADDING",    (0, 0), (-1, -1), 5),
#         ("GRID",       (0, 0), (-1, -1), 0.5, colors.gray),
#     ]
#     for ri, fd in enumerate(files_data, 1):
#         if ri % 2 == 0:
#             style.append(("BACKGROUND", (0, ri), (-1, ri), _LIGHT_GRAY))
#         sc = _status_color(fd.get("status", "fail"))
#         style.append(("BACKGROUND", (6, ri), (6, ri), sc))
#         style.append(("TEXTCOLOR",  (6, ri), (6, ri), colors.white))
#         style.append(("FONTNAME",   (6, ri), (6, ri), "Helvetica-Bold"))
#     ft.setStyle(TableStyle(style))
#     elements.append(ft)

#     # Footer
#     elements.append(Spacer(1, 20))
#     elements.append(Paragraph(
#         "NDT Data Quality Inspector v1.4 \u2014 Pipe Integrity Assessment Tool",
#         ParagraphStyle("Ftr", parent=styles["Normal"],
#                        fontSize=8, textColor=colors.gray, alignment=TA_CENTER),
#     ))

#     doc.build(elements)
#     return output_path


















"""
PDF export for NDT Inspector.

Main table mirrors the session page UI exactly.
Clean landscape A4 layout using ReportLab.
"""

from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable,
)


_PRIMARY    = colors.HexColor("#1e3a5f")
_GOOD       = colors.HexColor("#16a34a")
_WARNING    = colors.HexColor("#d97706")
_FAIL       = colors.HexColor("#dc2626")
_GOOD_BG    = colors.HexColor("#dcfce7")
_WARN_BG    = colors.HexColor("#fef3c7")
_FAIL_BG    = colors.HexColor("#fee2e2")
_LIGHT_GRAY = colors.HexColor("#f8fafc")
_BORDER     = colors.HexColor("#d1d5db")


def _status_bg(s):
    return {"good": _GOOD_BG, "warning": _WARN_BG}.get(s, _FAIL_BG)

def _status_clr(s):
    return {"good": _GOOD, "warning": _WARNING}.get(s, _FAIL)

def _fmt(val, suffix="", d=1):
    if val is None: return "—"
    return f"{val:.{d}f}{suffix}"


def export_to_pdf(
    files_data: List[Dict[str, Any]],
    output_path: Path,
    session_name: str = "",
) -> Path:
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=landscape(A4),
        rightMargin=15 * mm, leftMargin=15 * mm,
        topMargin=12 * mm,  bottomMargin=12 * mm,
    )

    styles = getSampleStyleSheet()
    elements: list = []

    # ── Styles ───────────────────────────────────────────────────────────
    title_s = ParagraphStyle("T", parent=styles["Heading1"],
                             fontSize=16, textColor=_PRIMARY, alignment=TA_LEFT, spaceAfter=2)
    date_s  = ParagraphStyle("D", parent=styles["Normal"],
                             fontSize=9, textColor=colors.gray, alignment=TA_LEFT, spaceAfter=8)
    sec_s   = ParagraphStyle("S", parent=styles["Heading2"],
                             fontSize=11, textColor=_PRIMARY, spaceBefore=8, spaceAfter=6)

    # Cell paragraph styles
    cell   = ParagraphStyle("c",  parent=styles["Normal"], fontSize=7, leading=9, alignment=TA_CENTER)
    cell_l = ParagraphStyle("cl", parent=cell, alignment=TA_LEFT)
    cell_b = ParagraphStyle("cb", parent=cell, fontName="Helvetica-Bold")

    def _esc(text):
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def P(text, style=cell):
        return Paragraph(_esc(text), style)

    def PB(text):
        """Bold paragraph with escaped content."""
        return Paragraph(f"<b>{_esc(text)}</b>", cell_b)

    # ── Header ───────────────────────────────────────────────────────────
    title = session_name or "NDT Data Quality Report"
    elements.append(Paragraph(title, title_s))
    elements.append(Paragraph(
        f"Generated {datetime.now().strftime('%Y-%m-%d  %H:%M')}", date_s))
    elements.append(HRFlowable(width="100%", thickness=1, color=_PRIMARY, spaceAfter=6))

    # ── Summary bar ──────────────────────────────────────────────────────
    n = len(files_data)
    good = sum(1 for f in files_data if f.get("status") == "good")
    warn = sum(1 for f in files_data if f.get("status") == "warning")
    fail = sum(1 for f in files_data if f.get("status") == "fail")
    avg  = sum(f.get("quality_pct", 0) for f in files_data) / n if n else 0

    st = Table(
        [["Files Analysed", "Avg Quality", "Good (≥90%)", "Warning (80–90%)", "Failed (<80%)"],
         [str(n), f"{avg:.1f}%", str(good), str(warn), str(fail)]],
        colWidths=[90, 90, 80, 100, 80],
    )
    st.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), _PRIMARY),
        ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0), 8),
        ("FONTSIZE",      (0, 1), (-1, 1), 11),
        ("FONTNAME",      (0, 1), (-1, 1), "Helvetica-Bold"),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("BACKGROUND",    (2, 1), (2, 1), _GOOD_BG),
        ("BACKGROUND",    (3, 1), (3, 1), _WARN_BG),
        ("BACKGROUND",    (4, 1), (4, 1), _FAIL_BG),
        ("GRID",          (0, 0), (-1, -1), 0.5, _BORDER),
    ]))
    elements.append(st)
    elements.append(Spacer(1, 10))

    # ── File table (mirrors UI) ──────────────────────────────────────────
    elements.append(Paragraph("File Analysis Results", sec_s))

    headers = ["#", "Filename", "Type", "Nom", "Quality", "Status",
               "Total", "Valid", "Empty", "High", "<Min",
               "Min", "Max", "Thres"]

    table_data = [[PB(h) for h in headers]]

    def _count_pct_str(count, pct):
        p = f"{pct:.1f}%" if pct is not None else ""
        return f"{count:,}\n{p}"

    for i, fd in enumerate(files_data, 1):
        status = fd.get("status", "fail")
        row = [
            P(str(i)),
            P(fd.get("filename", "")[:42], cell_l),
            P(fd.get("pipe_type", "")),
            P(f'{fd.get("nominal_in", 0):.3f}"'),
            P(f'{fd.get("quality_pct", 0):.1f}%', cell_b),
            P(status.upper(), cell_b),
            P(f'{fd.get("total_cells", 0):,}'),
            P(_count_pct_str(fd.get("valid_cells", 0),            fd.get("quality_pct"))),
            P(_count_pct_str(fd.get("empty_count", 0),            fd.get("empty_pct"))),
            P(_count_pct_str(fd.get("above_threshold_count", 0),  fd.get("above_threshold_pct"))),
            P(_count_pct_str(fd.get("below_minimum_count", 0),    fd.get("below_minimum_pct"))),
            P(_fmt(fd.get("min_value"))),
            P(_fmt(fd.get("max_value"))),
            P(_fmt(fd.get("minimum_mm_used"))),
        ]
        table_data.append(row)

    cw = [18, 130, 30, 35, 38, 38, 42, 50, 50, 50, 50, 30, 30, 32]
    ft = Table(table_data, colWidths=cw, repeatRows=1)

    style_cmds = [
        ("BACKGROUND",    (0, 0), (-1, 0), _PRIMARY),
        ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("ALIGN",         (1, 1), (1, -1), "LEFT"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE",      (0, 0), (-1, -1), 7),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING",   (0, 0), (-1, -1), 3),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 3),
        ("GRID",          (0, 0), (-1, -1), 0.4, _BORDER),
    ]

    for ri, fd in enumerate(files_data, 1):
        if ri % 2 == 0:
            style_cmds.append(("BACKGROUND", (0, ri), (-1, ri), _LIGHT_GRAY))
        status = fd.get("status", "fail")
        bg = _status_bg(status)
        style_cmds.append(("BACKGROUND", (4, ri), (5, ri), bg))

    ft.setStyle(TableStyle(style_cmds))
    elements.append(ft)

    # ── Footer ───────────────────────────────────────────────────────────
    elements.append(Spacer(1, 15))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey, spaceAfter=4))
    elements.append(Paragraph(
        "NDT Data Quality Inspector — Pipe Integrity Assessment Tool",
        ParagraphStyle("F", parent=styles["Normal"],
                       fontSize=7, textColor=colors.gray, alignment=TA_CENTER),
    ))

    doc.build(elements)
    return output_path