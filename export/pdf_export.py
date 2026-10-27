"""
PDF export for NDT Inspector: a formal inspection record.

Landscape A4. Every page carries a ruled header block (report number,
session, model, date, software, page x of y) and a footer. Page 1 holds the
key figures, the results per file, the method and limitations and a
sign-off block (prepared / reviewed / approved). Each file then gets a page
with its settings, its cell map, its thin areas and the cells below its
threshold with their review.

Monochrome so it prints and photocopies well; colour only on status and
on the cell map.
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Flowable,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from core.cleanliness import THRESHOLD_GOOD, THRESHOLD_WARNING, UPPER_THRESHOLD_MULTIPLIER
from version import __version__

PAGE_W, PAGE_H = landscape(A4)
MARGIN = 32
CONTENT_W = PAGE_W - 2 * MARGIN
HEADER_H = 64
LOGO = Path(__file__).resolve().parent.parent / "assets" / "icon.png"

INK = colors.HexColor("#222222")
GREY = colors.HexColor("#555555")
RULE = colors.HexColor("#BDBDBD")
HEAD_BG = colors.HexColor("#EDEDED")
STATUS_COLOUR = {"good": colors.HexColor("#16683A"), "warning": colors.HexColor("#8A5300"),
                 "fail": colors.HexColor("#B42318")}
# Cell map legend: the colours services/inspect.py draws with
MAP_LEGEND = [("#E9E9E9", "Empty / zero"), ("#969696", "Negative or above 120% of nominal"),
              ("#D92D20", "Below threshold"), ("#7F56D9", "Below threshold, confirmed real")]
MAP_SCALE = ["#F79009", "#FDB022", "#66C61C", "#087443"]
MAX_CELL_ROWS = 30      # cells listed per file; the Excel report has them all
MAX_AREAS = 8


def _esc(text: Any) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _num(val: Any, d: int = 2, suffix: str = "") -> str:
    """Rounded half up, as Excel shows it (12.635 → 12.64), so both reports agree."""
    if val is None:
        return "—"
    rounded = Decimal(str(val)).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP)
    return f"{rounded:,.{d}f}{suffix}"


_BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=8, leading=10, textColor=INK)
_SMALL = ParagraphStyle("small", parent=_BASE, fontSize=7, leading=9, textColor=GREY)
_CELL = ParagraphStyle("cell", parent=_BASE, fontSize=7.5, leading=9)
_FIGURE = ParagraphStyle("fig", parent=_BASE, fontName="Helvetica-Bold", fontSize=12, leading=15)
_SECTION = ParagraphStyle("sec", parent=_BASE, fontName="Helvetica-Bold", fontSize=8.5, leading=11,
                          spaceBefore=12, spaceAfter=5)
_NOTE = ParagraphStyle("note", parent=_BASE, fontSize=7.5, leading=10.5, alignment=TA_LEFT)


def _section(text: str, name: str = "") -> Paragraph:
    """A section heading in capitals; ``name`` (a file name) keeps its case."""
    return Paragraph(_esc(text.upper()) + (f" — {_esc(name)}" if name else ""), _SECTION)


def _grid_style() -> list:
    """Ruled table: grey header row, thin inner rules, a darker outer box."""
    return [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.5),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("GRID", (0, 0), (-1, -1), 0.5, RULE),
        ("BOX", (0, 0), (-1, -1), 0.8, INK),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]


def _figures(cells: list[tuple[str, str, str]]) -> Table:
    """A row of labelled figures (label, value, small note) in ruled boxes."""
    row = [[Paragraph(_esc(label.upper()), _SMALL), Paragraph(_esc(value), _FIGURE),
            Paragraph(_esc(note), _SMALL)] for label, value, note in cells]
    t = Table([row], colWidths=[CONTENT_W / len(cells)] * len(cells))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, INK), ("LINEBEFORE", (1, 0), (-1, 0), 0.5, RULE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t


class _Report:
    """Facts the header and footer repeat on every page."""

    def __init__(self, session: str, model: str):
        now = datetime.now()
        self.session = session or "Untitled session"
        self.model = model or "—"
        self.number = now.strftime("NDT-%Y%m%d-%H%M")
        self.date = now.strftime("%d %b %Y, %H:%M")


def _canvas_class(info: _Report):
    """A canvas that knows the page count, so every header says 'x of y'."""

    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages: list[dict] = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            for page in self._pages:
                self.__dict__.update(page)
                _draw_frame(self, info, self._pageNumber, len(self._pages))
                super().showPage()
            super().save()

    return NumberedCanvas


def _label_value(c: rl_canvas.Canvas, x: float, y: float, label: str, value: str, gap: float) -> float:
    """Draw 'label  value' (value in bold); returns where the value ends."""
    c.setFont("Helvetica", 7.5)
    c.setFillColor(GREY)
    c.drawString(x, y, label)
    c.setFont("Helvetica-Bold", 7.5)
    c.setFillColor(INK)
    c.drawString(x + gap, y, value)
    return x + gap + c.stringWidth(value, "Helvetica-Bold", 7.5)


def _draw_frame(c: rl_canvas.Canvas, info: _Report, page: int, total: int) -> None:
    top = PAGE_H - MARGIN
    x0, x1, x2, x3 = MARGIN, MARGIN + 170, PAGE_W - MARGIN - 220, PAGE_W - MARGIN
    c.saveState()
    c.setStrokeColor(INK)
    c.setLineWidth(1.1)
    c.rect(x0, top - HEADER_H, x3 - x0, HEADER_H)
    c.setLineWidth(0.8)
    c.line(x1, top - HEADER_H, x1, top)
    c.line(x2, top - HEADER_H, x2, top)
    if LOGO.is_file():
        c.drawImage(ImageReader(str(LOGO)), x0 + 12, top - HEADER_H / 2 - 13, 26, 26, mask="auto")
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(x0 + 46, top - HEADER_H / 2 - 4, "NDT Inspector")
    # Title block
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GREY)
    c.drawString(x1 + 12, top - 15, "REPORT")
    c.setFont("Helvetica-Bold", 12.5)
    c.setFillColor(INK)
    c.drawString(x1 + 12, top - 31, "UT wall-thickness data — quality report")
    session = info.session if len(info.session) <= 48 else info.session[:47] + "…"
    end = _label_value(c, x1 + 12, top - 49, "Session", session, 34)
    _label_value(c, end + 18, top - 49, "Model", info.model, 28)
    # Reference block
    for i, (k, v) in enumerate((("Report no.", info.number), ("Date", info.date),
                                ("Software", f"NDT Inspector {__version__}"), ("Page", f"{page} of {total}"))):
        _label_value(c, x2 + 12, top - 15 - i * 13, k, v, 54)
    # Footer
    c.setFont("Helvetica", 6.8)
    c.setFillColor(GREY)
    c.drawString(MARGIN, MARGIN - 14, f"{info.number} · {info.session}")
    c.drawRightString(PAGE_W - MARGIN, MARGIN - 14,
                      "Data quality only — not a fitness-for-service or pipe-integrity assessment")
    c.restoreState()


# ── Page 1 ───────────────────────────────────────────────────────────────────

def _summary(files: list[dict]) -> Table:
    n = len(files)
    good = sum(f.get("status") == "good" for f in files)
    warn = sum(f.get("status") == "warning" for f in files)
    avg = sum(f.get("quality_pct", 0) for f in files) / n if n else 0
    lowest = min(files, key=lambda f: f.get("quality_pct", 0)) if files else None
    with_min = [f for f in files if f.get("min_value") is not None]
    thinnest = min(with_min, key=lambda f: f["min_value"]) if with_min else None
    return _figures([
        ("Files", str(n), ""),
        ("Average quality", f"{avg:.1f} %",
         f"lowest {lowest['quality_pct']:.1f} % · {lowest['filename']}" if lowest and n > 1 else ""),
        ("Good / Warning / Fail", f"{good} / {warn} / {n - good - warn}",
         f"Good ≥ {THRESHOLD_GOOD:g} %, Warning ≥ {THRESHOLD_WARNING:g} %"),
        ("Thinnest valid reading", _num(thinnest["min_value"] if thinnest else None, 2, " mm"),
         thinnest["filename"] if thinnest else ""),
    ])


def _pipe(f: dict) -> str:
    pipe = f.get("pipe_type_name") or f.get("pipe_type", "")
    if f.get("joint_type") not in (None, "", "Standard"):
        pipe += f" · {f['joint_type']}"
    return pipe


def _results(files: list[dict]) -> Table:
    rows: list[list[Any]] = [["#", "File", "Pipe type", "Nominal", "Grid", "Valid", "Empty", "High",
                              "< Thr.", "Min mm", "Max mm", "Thr. mm", "Quality", "Status"]]
    for i, f in enumerate(files, 1):
        below = f"{f.get('below_minimum_count', 0):,}"
        if f.get("below_min_real_count"):
            below += f" (+{f['below_min_real_count']} real)"
        rows.append([
            str(i), Paragraph(_esc(f.get("filename", "")), _CELL), Paragraph(_esc(_pipe(f)), _CELL),
            f'{f.get("nominal_in", 0):.3f}″', f.get("grid_size", ""),
            f'{f.get("valid_cells", 0):,}', f'{f.get("empty_count", 0):,}',
            f'{f.get("above_threshold_count", 0):,}', below,
            _num(f.get("min_value")), _num(f.get("max_value")), _num(f.get("minimum_mm_used")),
            f'{f.get("quality_pct", 0):.1f} %', f.get("status", "fail").upper(),
        ])
    widths = [20, 150, 88, 44, 58, 52, 44, 36, 64, 42, 42, 42, 46, 42]
    widths[1] += CONTENT_W - sum(widths)
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [*_grid_style(), ("ALIGN", (1, 1), (2, -1), "LEFT")]
    for r, f in enumerate(files, 1):
        style += [("TEXTCOLOR", (13, r), (13, r), STATUS_COLOUR.get(f.get("status", "fail"), INK)),
                  ("FONT", (12, r), (13, r), "Helvetica-Bold", 7.5)]
    t.setStyle(TableStyle(style))
    return t


def _method() -> Table:
    upper = f"{UPPER_THRESHOLD_MULTIPLIER * 100:g} %"
    text = (
        f"<b>Quality</b> = valid cells ÷ all cells of a file (GOOD ≥ {THRESHOLD_GOOD:g} %, "
        f"WARNING ≥ {THRESHOLD_WARNING:g} %, otherwise FAIL). Not valid: empty or zero, negative, above "
        f"{upper} of nominal, and below the file's threshold unless confirmed real on the A-scan. "
        f"<b>High</b> = above {upper} of nominal. Thicknesses are in mm."
        "<br/>This report describes the quality of the inspection data only. It is not a fitness-for-service "
        "or pipe-integrity assessment and must be reviewed by qualified personnel."
    )
    t = Table([[Paragraph(text, _NOTE)]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, RULE), ("TOPPADDING", (0, 0), (-1, -1), 7),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 9)]))
    return t


def _sign_off(prepared_by: str) -> Table:
    who = ParagraphStyle("who", parent=_BASE, fontName="Helvetica-Bold", fontSize=9.5, leading=13)

    def box(label: str, name: str, line: str) -> list:
        return [Paragraph(_esc(label.upper()), _SMALL), Paragraph(_esc(name) or "&nbsp;", who),
                Spacer(1, 16), Paragraph(_esc(line), _SMALL)]
    t = Table([[box("Prepared by", prepared_by, "Signature / date"),
                box("Reviewed by", "", "Name, signature / date"),
                box("Approved by", "", "Name, signature / date")]], colWidths=[CONTENT_W / 3] * 3)
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1.1, INK), ("LINEBEFORE", (1, 0), (-1, 0), 0.8, INK),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 9)]))
    return t


# ── One page per file ────────────────────────────────────────────────────────

class _MapImage(Flowable):
    """The cell map, scaled without smoothing so every cell stays a block,
    with the thinnest (dark dot) and thickest (white dot) valid readings marked."""

    def __init__(self, m: dict, max_w: float, max_h: float):
        super().__init__()
        self.m = m
        scale = min(max_w / m["width"], max_h / m["height"])
        self.width, self.height = m["width"] * scale, m["height"] * scale

    def draw(self):
        c, m = self.canv, self.m
        c.drawImage(ImageReader(BytesIO(m["png"])), 0, 0, self.width, self.height)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.rect(0, 0, self.width, self.height)
        sx, sy = self.width / m["width"], self.height / m["height"]
        for key, fill, ring in (("max", colors.white, INK), ("min", INK, colors.white)):
            cell = m.get(key)
            if not cell:
                continue
            x = (cell["row_idx"] // max(m.get("rows_per_px", 1), 1) + 0.5) * sx
            y = self.height - (cell["col_idx"] + 0.5) * sy        # the image's first row is at the top
            c.setFillColor(fill)
            c.setStrokeColor(ring)
            c.setLineWidth(1.4)
            c.circle(x, y, 3.6, stroke=1, fill=1)


def _swatch(*fills: str) -> Table:
    t = Table([[""] * len(fills)], colWidths=[9 if len(fills) > 1 else 8] * len(fills), rowHeights=[7])
    t.setStyle(TableStyle([("BACKGROUND", (i, 0), (i, 0), colors.HexColor(c)) for i, c in enumerate(fills)]
                          + [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return t


def _legend(lo: float | None, hi: float | None) -> Table:
    items: list[Any] = []
    widths: list[float] = []
    if lo is not None and hi is not None:
        items += [_swatch(*MAP_SCALE), Paragraph(f"Valid, {lo:.2f} → {hi:.2f} mm", _SMALL)]
        widths += [40, 100]
    for colour, label in MAP_LEGEND:
        items += [_swatch(colour), Paragraph(_esc(label), _SMALL)]
        widths += [12, 10 + len(label) * 3.4]
    t = Table([items], colWidths=widths, hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    return t


def _map(m: dict) -> list:
    where = (f"Along the joint (→) {m.get('from_pos', '')} to {m.get('to_pos', '')}  ·  "
             f"around it (↓) {m.get('from_angle', '')}° to {m.get('to_angle', '')}°")
    if m.get("rows_per_px", 1) > 1:
        where += f"  ·  {m['rows_per_px']} positions per column, the worst cell shown"
    out = [_section("Cell map"), Paragraph(_esc(where), _SMALL), Spacer(1, 4),
           _MapImage(m, CONTENT_W, 140), Spacer(1, 5)]
    ends = []
    for key, dot, label in (("min", "dark dot", "Min"), ("max", "white dot", "Max")):
        cell = m.get(key)
        if cell:
            ends.append(f"<b>{label} {_num(cell['value'], 2, ' mm')}</b> ({dot}) at position "
                        f"{_esc(cell['position'])}, {_esc(cell['angle'])}°")
    if ends:
        out += [Paragraph("   ·   ".join(ends) + "   — valid readings", _NOTE), Spacer(1, 3)]
    return [*out, _legend(m.get("lo"), m.get("hi"))]


def _areas(areas: list[dict]) -> list:
    rows: list[list[Any]] = [["#", "Cells", "Confirmed real", "Thinnest", "At position", "At angle",
                              "Along the joint", "Around it"]]
    def span(a: str, b: str, unit: str = "") -> str:
        return f"{a}{unit}" if a == b else f"{a}{unit} – {b}{unit}"
    for k, a in enumerate(areas[:MAX_AREAS], 1):
        rows.append([str(k), f"{a['cells']:,}", f"{a['real']:,}", _num(a["min_value"], 2, " mm"),
                     a["position"], f"{a['angle']}°", span(a["from_pos"], a["to_pos"]),
                     span(a["from_angle"], a["to_angle"], "°")])
    t = Table(rows, colWidths=[24, 50, 70, 70, 110, 80, 200, CONTENT_W - 604], repeatRows=1)
    t.setStyle(TableStyle(_grid_style()))
    more = f" ({len(areas) - MAX_AREAS} smaller ones not listed)" if len(areas) > MAX_AREAS else ""
    return [CondPageBreak(90), _section(f"Thin areas — touching cells below the threshold{more}"), t]


def _cells(f: dict) -> list:
    cells = sorted(f.get("problem_cells") or [], key=lambda c: c.get("value") or 0)
    if not cells:
        return []
    total = f.get("below_minimum_count", 0) + f.get("below_min_real_count", 0)
    title = f"Cells below the threshold — {total:,}, thinnest first"
    if len(cells) > MAX_CELL_ROWS:
        title += f" (first {MAX_CELL_ROWS}; the Excel report lists every cell)"
    nominal = f.get("nominal_mm") or 0
    rows: list[list[Any]] = [["Position", "Angle", "Thickness", "Of nominal", "Review", "On the A-scan",
                              "Reviewer", "When"]]
    for c in cells[:MAX_CELL_ROWS]:
        v = c.get("value")
        rows.append([str(c.get("row", "")), f"{c.get('col', '')}°", _num(v, 2, " mm"),
                     f"{v / nominal * 100:.1f} %" if v is not None and nominal else "—",
                     c.get("review") or "Open", _num(c.get("measured_mm"), 2, " mm"),
                     c.get("reviewer", ""), c.get("reviewed_at", "")])
    t = Table(rows, colWidths=[100, 70, 80, 70, 90, 90, 130, CONTENT_W - 630], repeatRows=1)
    style = _grid_style()
    for r, c in enumerate(cells[:MAX_CELL_ROWS], 1):
        if c.get("review") == "Real":
            style.append(("TEXTCOLOR", (4, r), (4, r), STATUS_COLOUR["fail"]))
    t.setStyle(TableStyle(style))
    return [CondPageBreak(90), _section(title), t]


def _file_page(i: int, n: int, f: dict) -> list:
    status = f.get("status", "fail")
    out: list = [PageBreak(), _section(f"3.{i} · File {i} of {n}", f.get("filename", "")), _figures([
        ("Pipe type", _pipe(f), ""),
        ("Nominal wall", f"{f.get('nominal_in', 0):.3f} in", f"{f.get('nominal_mm', 0):.2f} mm"),
        ("Threshold", _num(f.get("minimum_mm_used"), 2, " mm") if f.get("minimum_mm_used") else "Not set", ""),
        ("Grid", f.get("grid_size", ""), "positions × angles"),
        ("Min reading", _num(f.get("min_value"), 2, " mm"), "thinnest valid"),
        ("Max reading", _num(f.get("max_value"), 2, " mm"), "thickest valid"),
        ("Quality", f"{f.get('quality_pct', 0):.1f} %", f"{f.get('valid_cells', 0):,} valid cells"),
        ("Status", status.upper(), ""),
    ])]
    if f.get("map"):
        out += _map(f["map"])
    if not f.get("minimum_mm_used"):
        return [*out, Spacer(1, 10), Paragraph("No threshold is set for this file, so no cell is checked against a minimum thickness.", _NOTE)]
    if f.get("thin_areas"):
        out += _areas(f["thin_areas"])
    return out + _cells(f)


def export_to_pdf(
    files_data: list[dict[str, Any]],
    output_path: Path,
    session_name: str = "",
    generated_by: str = "",
    model: str = "",
) -> Path:
    info = _Report(session_name, model)
    doc = BaseDocTemplate(str(output_path), pagesize=(PAGE_W, PAGE_H),
                          title=f"{info.session} — quality report", author=generated_by or "NDT Inspector",
                          creator=f"NDT Inspector {__version__}")
    frame = Frame(MARGIN, MARGIN, CONTENT_W, PAGE_H - 2 * MARGIN - HEADER_H - 12,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate("page", frames=[frame])])

    story: list = [_summary(files_data), _section("1 · Results per file"), _results(files_data),
                   KeepTogether([_section("2 · Method and limitations"), _method(), Spacer(1, 12),
                                 _sign_off(generated_by)])]
    for i, f in enumerate(files_data, 1):
        story += _file_page(i, len(files_data), f)
    doc.build(story, canvasmaker=_canvas_class(info))
    return output_path
