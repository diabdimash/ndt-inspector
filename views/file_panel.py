"""File inspector: a wide panel from the right about one grid.

The header lists the file's fields (pipe type, nominal, threshold, A-scan
file …) next to a summary of its scores and what its cells are. Three tabs
below: Map shows every cell of the joint unrolled flat (rows along the
joint, columns around it) with the thin areas listed above it; Profile
follows the wall along the joint, for all angles or one at a time; Cells
lists every problem cell with its review.
"""

import asyncio
import base64
import html
import logging
import uuid

from nicegui import background_tasks, ui

from core.cleanliness import INFINITE_VALUE_MM
from models import FileAnalysis
from services import files as file_service
from services import inspect as inspect_service
from services import presets as preset_service
from services import reviews as review_service
from ui_common import (
    badge,
    button,
    chip,
    decision_badge,
    div,
    field,
    fmt_when,
    loading,
    marker,
    new_dialog,
    notify,
    pick_file,
    pick_folder,
    span,
    status_chip,
)
from views import charts
from views.state import PageState

log = logging.getLogger(__name__)

PAGE_SIZE = 50
_TABS = [("map", "Map"), ("profile", "Profile"), ("cells", "Cells")]
_CELL_SIZES = [4, 7, 10, 14, 20]          # map zoom: pixels per cell
_FILTERS = [("below", "Below threshold"), ("all", "All problems"), ("empty", "Empty / zero"),
            ("negative", "Negative"), ("above", "Above 120% of nominal"), ("infinite", "Infinite (≥ 1000)")]
_KIND_BADGE = {inspect_service.LOW: "fail", inspect_service.REAL: "info", inspect_service.SCALE0: "good",
               inspect_service.INVALID: "", inspect_service.EMPTY: ""}
_ISSUE_LABELS = {"empty": "Empty / zero", "negative": "Negative", "above": "Above 120% nominal",
                 "infinite": "Infinite", "below_min": "Below threshold"}


def _pct(part: int, total: int) -> str:
    return f"{part / total * 100:.1f}%" if total else "0%"


def _png_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _num(label: str) -> bool:
    return label.replace(".", "", 1).replace("-", "", 1).isdigit()


def _every(count: int, cell_px: int, min_gap_px: int) -> int:
    """Label every n-th cell so labels are at least ``min_gap_px`` apart."""
    for n in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if n * cell_px >= min_gap_px or n >= count:
            return n
    return count


def pager(page: dict, total: int, refresh, page_size: int = PAGE_SIZE) -> None:
    pages = max(1, (total + page_size - 1) // page_size)
    p = page["p"]

    def _go(target):
        page["p"] = max(0, min(pages - 1, target))
        refresh()

    with div("pager"):
        span(f"Showing {p * page_size + 1}–{min((p + 1) * page_size, total)} of {total:,}")
        with div("pager-btns"):
            button(icon="first_page", kind="icon ghost", on_click=lambda: _go(0))
            button(icon="chevron_left", kind="icon ghost", on_click=lambda: _go(p - 1))
            span(f"{p + 1} / {pages}", "num")
            button(icon="chevron_right", kind="icon ghost", on_click=lambda: _go(p + 1))
            button(icon="last_page", kind="icon ghost", on_click=lambda: _go(pages - 1))


async def open_file_panel(state: PageState, fa: FileAnalysis, on_close=None) -> None:
    if state.busy:
        notify("Please wait until the current change has finished", "warning")
        return
    # The panel holds the page's change lock while open: a bulk change
    # cannot run underneath it and be undone by the panel's older values.
    state.busy = True
    FilePanel(state, fa, on_close).open()


class FilePanel:
    def __init__(self, state: PageState, fa: FileAnalysis, on_close):
        self.state, self.fa, self.on_close = state, fa, on_close
        self.uid = uuid.uuid4().hex[:8]
        self.tab = "map"
        self.loaded = False
        self.failed: str | None = None
        self.full: inspect_service.CScan | None = None   # every cell, one pixel each
        self.areas: list[inspect_service.ThinArea] = []
        self.area: int | None = None          # selected thin area
        self.cell_px = 10
        self._centre: list | None = None      # view centre to keep after a zoom
        self.prof_all: inspect_service.Profile | None = None
        self.yr: tuple[float, float] = (0.0, 1.0)
        self.angle: int | None = None          # profile of one angle (column), or all
        self.reviews: dict = {}
        self.hover: dict | None = None
        self.pinned: dict | None = None
        self.cell_filter = "below"
        self.page = {"p": 0}
        self.working = False
        self.again = False
        self.inputs: dict = {}
        self.dlg: ui.dialog | None = None

    # ── Life cycle ──────────────────────────────────────────────────
    def open(self) -> None:
        with new_dialog(self.state.dialog_host) as dlg:
            self.dlg = dlg
            dlg.props("position=right full-height")
            dlg.on_value_change(self._closed)   # the X button, Esc and a backdrop click alike
            with ui.card().classes("panel wide").props(f'aria-label="{html.escape(self.fa.filename)}"'):
                self.head()
                self.tabs()
                self.body()
        dlg.open()
        background_tasks.create(self.load(), name="file-panel")

    def _closed(self, e) -> None:
        if e.value:
            return
        self.state.busy = False
        self.fa.release_detail()   # cell lists and grid are reloaded when needed
        if self.on_close:
            self.on_close()

    def _compute(self):
        fa = self.fa
        stats = file_service.compute_stats(fa, detailed=True)
        if stats is None:
            raise ValueError("Could not load the grid")
        fa.stats = stats
        full = inspect_service.cscan(fa, max_width=None)
        return (review_service.reviews_for(fa), full, inspect_service.thin_areas(fa),
                inspect_service.profile(fa))

    async def load(self) -> None:
        try:
            self.reviews, self.full, self.areas, self.prof_all = await asyncio.to_thread(self._compute)
            if self.prof_all:
                self.yr = charts.y_range(self.prof_all, self.fa.nominal_mm, self.fa.minimum_mm)
            self.area = 0 if self.areas else None
            self.failed = None
        except Exception as ex:
            log.exception("Opening %s failed", self.fa.filename)
            self.failed = str(ex)
        self.loaded = True
        self._redraw()

    def _redraw(self) -> None:
        if self.dlg is not None and not self.dlg.is_deleted:
            self.head.refresh()
            self.tabs.refresh()
            self.body.refresh()

    def _review(self, cell: tuple[int, int] | None = None) -> None:
        self.state.review_file_id = self.fa.file_id
        self.state.review_cell = cell
        if self.dlg:
            self.dlg.close()
        self.state.go("review")

    # ── Header: fields and summary ──────────────────────────────────
    @ui.refreshable_method
    def head(self) -> None:
        fa, s = self.fa, self.fa.stats
        with div("panel-bar"):
            button(icon="close", kind="icon ghost", on_click=lambda: self.dlg.close() if self.dlg else None,
                   tooltip="Close")
            div("spacer")
            if s and s.below_minimum and fa.minimum_mm > 0:
                button(f"Review {s.below_minimum} cell{'s' if s.below_minimum != 1 else ''}",
                       lambda: self._review(), kind="primary", icon="monitor_heart")
        status = s.status if s else "fail"
        with div("rec-head"):
            with div("panel-title"):
                with div("panel-ic", status):
                    ui.icon("description")
                ui.html(f"<h2>{html.escape(fa.filename)}</h2>")
                status_chip(status)
                if self.working:
                    with div("inline-loading"):
                        div("spinner")
                        span("Re-scoring…")
            with div("rec-grid"):
                self._fields()
                self._summary()

    def _field_row(self, icon: str, label: str):
        row = div("rec-field")
        with row:
            with div("rec-key"):
                ui.icon(icon)
                span(label)
        return row

    def _fields(self) -> None:
        fa, state = self.fa, self.state
        with div("rec-fields"):
            with self._field_row("category", "Pipe type"), div("rec-val"):
                pt = field(ui.select(preset_service.get_pipe_types(), value=fa.pipe_type), "inline", "w-md")
                jts = preset_service.get_joint_types(fa.pipe_type)
                jt = field(ui.select(jts, value=fa.joint_type if fa.joint_type in jts else jts[0]),
                           "inline", "w-sm")
                jt.set_visibility(len(jts) > 1)
            with self._field_row("straighten", "Nominal wall"), div("rec-val"):
                nom = field(ui.number(value=round(fa.nominal_in, 4), step=0.001, min=0, format="%.3f"),
                            "inline", "w-sm").props("suffix=in").mark("panel-nom")
                span(f"{fa.nominal_mm:.2f} mm", "faint")
            with self._field_row("vertical_align_bottom", "Threshold"), div("rec-val"):
                mn = field(ui.number(value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                                     placeholder="Not set", step=0.1, min=0), "inline", "w-sm").props(
                    "suffix=mm").mark("panel-min")
            with self._field_row("graphic_eq", "A-scan file"), div("rec-val"):
                _ascan_button(fa)
            with self._field_row("grid_on", "Grid"), div("rec-val"):
                total = f" · {fa.stats.total_cells:,} cells" if fa.stats else ""
                span(f"{fa.size_str} positions × angles{total}")
            with self._field_row("precision_manufacturing", "Model"), div("rec-val"):
                span(fa.manufacturer or "—")
            if fa.file_sha256:
                with self._field_row("fingerprint", "SHA-256"), div("rec-val"):
                    span(f"{fa.file_sha256[:16]}…", "mono").tooltip(fa.file_sha256)
        self.inputs.update(pt=pt, jt=jt, nom=nom, min=mn)

        def _preset_nominal():
            return file_service.preset_nominal(state.presets, fa.manufacturer or state.manufacturer,
                                               pt.value, jt.value)

        async def _pt(e):
            options = preset_service.get_joint_types(e.value)
            jt.options = options
            jt.value = options[0]
            jt.set_visibility(len(options) > 1)
            nom.value = _preset_nominal()
            await self.recalc()
        pt.on_value_change(_pt)

        async def _jt(e):
            if e.value is None:
                return
            nom.value = _preset_nominal()
            await self.recalc()
        jt.on_value_change(_jt)
        for inp in (nom, mn):
            inp.on("blur", lambda _: self.recalc())
            inp.on("keydown.enter", lambda _: self.recalc())

    def _summary(self) -> None:
        s = self.fa.stats
        with div("rec-summary"):
            if not s:
                loading("Scoring…")
                return
            with div("sum-top"):
                div("sum-num", f"c-{s.status}", text=f"{s.quality_pct:.1f}%")
                with div():
                    div("sum-label", text="Quality")
                    div("faint", text="valid cells ÷ all cells")
            thinnest = min((v for v in (self.prof_all.mins if self.prof_all else []) if v is not None),
                           default=None)
            for label, value, cls in [
                ("Valid cells", f"{s.valid_cells:,} of {s.total_cells:,}", ""),
                ("Below threshold", f"{s.below_minimum:,} open · {s.below_min_real:,} real",
                 "c-fail" if s.below_minimum else ""),
                ("Thinnest reading", f"{thinnest:.2f} mm" + (f" · {thinnest / self.fa.nominal_mm * 100:.0f}%"
                                                              if self.fa.nominal_mm > 0 else "")
                 if thinnest is not None else "—", ""),
            ]:
                with div("sum-row"):
                    span(label, "muted")
                    span(value, "num", cls)
            self._composition()

    def _composition(self) -> None:
        s = self.fa.stats
        if not s or not s.total_cells:
            return
        above_inf = sum(1 for c in s.problem_cells if c.issue == "above" and c.value >= INFINITE_VALUE_MM)
        parts = [("k-valid", "Valid", s.valid_cells - s.below_min_real),
                 ("k-real", "Real < threshold", s.below_min_real),
                 ("k-empty", "Empty / zero", s.empty_or_zero),
                 ("k-neg", "Negative", s.negative_values),
                 ("k-high", "Above 120%", s.above_threshold - above_inf),
                 ("k-inf", "Infinite", above_inf),
                 ("k-min", "Below threshold", s.below_minimum)]
        with div("composition"):
            div("sum-label", text="What the cells are")
            with div("comp-bar").props(f'role="img" aria-label="What the {s.total_cells:,} cells are"'):
                for cls, label, n in parts:
                    if n:
                        ui.element("div").classes(cls).style(f"width:{n / s.total_cells * 100:.3f}%") \
                            .tooltip(f"{label}: {n:,} ({_pct(n, s.total_cells)})")
            with div("comp-keys"):
                for cls, label, n in parts:
                    if n:
                        with div("comp-key"):
                            ui.element("i").classes(cls)
                            span(label, "muted")
                            span(_pct(n, s.total_cells), "num")

    # ── Tabs ────────────────────────────────────────────────────────
    @ui.refreshable_method
    def tabs(self) -> None:
        s = self.fa.stats
        with div("tabs").props('role="tablist"'):
            for key, label in _TABS:
                def _tab(k=key):
                    self.tab = k
                    self.tabs.refresh()
                    self.body.refresh()
                with div("tab" + (" active" if self.tab == key else "")).props(
                        f'role="tab" aria-selected="{str(self.tab == key).lower()}"').on(
                        "click", _tab).mark(f"tab-{key}"):
                    span(label)
                    if key == "map" and self.areas:
                        chip(f"{len(self.areas)} thin area{'s' if len(self.areas) != 1 else ''}", "fail")
                    if key == "cells" and s and s.total_filtered:
                        chip(f"{s.total_filtered:,}", "fail" if s.below_minimum else "")

    @ui.refreshable_method
    def body(self) -> None:
        with div("panel-body", "tab-in"):
            if not self.loaded:
                loading("Reading the grid", f"{self.fa.size_str} cells")
                div("skeleton", "block")
                div("skeleton", "line")
                return
            if self.failed:
                with div("note", "error"):
                    ui.icon("report_problem")
                    div(text=f"Could not open this file: {self.failed}")
                return
            {"map": self._map_tab, "profile": self._profile_tab, "cells": self._cells_tab}[self.tab]()

    # ── Map: every cell, the joint unrolled flat ────────────────────
    def _select_area(self, i: int) -> None:
        self.area = i
        self.body.refresh()

    def _area_profile(self, i: int) -> None:
        self.area = i
        self.angle = self.areas[i].min_col
        self.tab = "profile"
        self.tabs.refresh()
        self.body.refresh()

    async def _zoom(self, step: int) -> None:
        i = _CELL_SIZES.index(self.cell_px) if self.cell_px in _CELL_SIZES else 2
        new = _CELL_SIZES[max(0, min(len(_CELL_SIZES) - 1, i + step))]
        if new == self.cell_px:
            return
        try:   # keep the centre of the view where it is
            centre = await ui.run_javascript(
                f'(() => {{const m = document.getElementById("map-{self.uid}"); if (!m) return null;'
                f'return [(m.scrollLeft + m.clientWidth / 2) / m.scrollWidth,'
                f' (m.scrollTop + m.clientHeight / 2) / m.scrollHeight];}})()', timeout=2)
        except Exception:
            centre = None
        self.cell_px = new
        self._centre = centre
        self.body.refresh()

    def _map_tab(self) -> None:
        fa, full = self.fa, self.full
        if full is None:
            div("muted", text="No grid to draw.")
            return
        with ui.element("section"):
            with div("section-title"):
                span("Thin areas")
                span("touching cells below the threshold, thinnest first", "faint", "text-weight-regular")
            if fa.minimum_mm <= 0:
                div("muted", text="Set a threshold above to find the areas below it.")
            elif not self.areas:
                with div("inline-loading"):
                    ui.icon("check_circle").classes("c-good")
                    span("No cells below the threshold.")
            else:
                self._areas_table()

        with ui.element("section"):
            with div("section-title"):
                span("Map")
                span("the joint unrolled flat · each square is one cell", "faint", "text-weight-regular")
                div("spacer")
                with div("map-zoom"):
                    button(icon="remove", kind="icon ghost", on_click=lambda: self._zoom(-1),
                           tooltip="Smaller cells").mark("zoom-out")
                    span(f"{self.cell_px} px", "num", "faint")
                    button(icon="add", kind="icon ghost", on_click=lambda: self._zoom(1),
                           tooltip="Bigger cells").mark("zoom-in")
            with div("map-legend"):
                span("Thickness", "muted")
                span(f"{full.lo:.1f}", "num")
                ui.html('<span class="cscan-scale"></span>')
                span(f"{full.hi:.1f} mm", "num")
                span("thin → thick", "faint")
                for cls, label in (("low", "Below threshold"), ("real", "Confirmed real"),
                                   ("empty", "No reading"), ("invalid", "Invalid")):
                    with ui.element("span").classes("key"):
                        ui.element("i").classes(f"cs-{cls}")
                        span(label)
            self._map_view()
            self.readout()

    def _areas_table(self) -> None:
        nom = self.fa.nominal_mm
        with div("tbl-wrap"), ui.element("table").classes("tbl compact areas"):
            with ui.element("thead"), ui.element("tr"):
                for h, cls in [("", "w-idx"), ("Along the joint (mm)", ""), ("Around (°)", ""),
                               ("Cells", "r"), ("Thinnest", "r"), ("% nominal", "r"), ("Reviewed", ""), ("", "")]:
                    with ui.element("th").classes(cls):
                        span(h)
            with ui.element("tbody"):
                for i, a in enumerate(self.areas[:12]):
                    with ui.element("tr").classes("picked" if self.area == i else "").on(
                            "click", lambda i=i: self._select_area(i)).mark(f"area-{i}"):
                        for text, cls in [(str(i + 1), "w-idx"),
                                          (f"{a.from_pos} – {a.to_pos}", ""),
                                          (f"{a.from_angle} – {a.to_angle}", ""),
                                          (f"{a.cells:,}", "r"),
                                          (f"{a.min_value:.2f} mm", "r c-fail"),
                                          (f"{a.min_value / nom * 100:.0f}%" if nom > 0 else "—", "r")]:
                            with ui.element("td").classes(cls):
                                span(text)
                        with ui.element("td"):
                            span(f"{a.real} real" if a.real else "—", "muted")
                        with ui.element("td").classes("r"), div("row-actions"):
                            span("Profile", "link").on("click.stop", lambda i=i: self._area_profile(i)).mark(
                                f"area-profile-{i}")
                            span("Review thinnest", "link").on(
                                "click.stop", lambda a=a: self._review((a.min_row, a.min_col)))
        if len(self.areas) > 12:
            div("muted", "small-note", text=f"Showing the 12 thinnest of {len(self.areas)} areas; "
                                            "the Cells tab lists every cell.")

    def _map_view(self) -> None:
        cs, px, uid = self.full, self.cell_px, self.uid
        if cs is None:
            return
        rows = cs.row_labels or [str(i) for i in range(cs.rows)]
        cols = cs.col_labels or [str(i) for i in range(cs.cols)]
        nx = _every(cs.rows, px, 64)
        ny = _every(cs.cols, px, 18)
        x_labels = "".join(f'<span style="--i:{i}">{html.escape(rows[i])}</span>' for i in range(0, cs.rows, nx))
        y_labels = "".join(f'<span style="--j:{j}">{html.escape(cols[j])}°</span>' for j in range(0, cs.cols, ny))
        with div("map-scroll").props(f'id="map-{uid}"').style(f"--cell:{px}px;--w:{cs.rows};--h:{cs.cols}"):
            with div("map-canvas"):
                div("map-corner", text="mm / °")
                ui.html(x_labels).classes("map-xruler")
                ui.html(y_labels).classes("map-yruler")
                with div("map-body"):
                    img = ui.element("img").classes("map-img").props(
                        f'src="{_png_url(cs.png)}" alt="Map of every cell" draggable=false')
                    move = (f'(e) => {{const c = {px}, r = Math.floor(e.offsetX / c), a = Math.floor(e.offsetY / c);'
                            f'const h = document.getElementById("mh-{uid}");'
                            f'if (h) {{h.style.display = "block"; h.style.transform = '
                            f'"translate(" + r * c + "px," + a * c + "px)";}} emit({{r: r, a: a}});}}')
                    img.on("mousemove", self._hover, js_handler=move, throttle=0.04)
                    img.on("click", self._pin, js_handler=(
                        f"(e) => emit({{r: Math.floor(e.offsetX / {px}), a: Math.floor(e.offsetY / {px})}})"))
                    img.on("mouseleave", self._leave, js_handler=(
                        f'() => {{const h = document.getElementById("mh-{uid}"); if (h) h.style.display = "none";'
                        f' emit();}}')).mark("cscan")
                    if px >= 7:
                        div("map-grid")
                    if self.area is not None and self.area < len(self.areas):
                        a = self.areas[self.area]
                        ui.element("div").classes("map-area").style(
                            f"--x:{a.first_row};--y:{a.first_col};--aw:{a.last_row - a.first_row + 1};"
                            f"--ah:{a.last_col - a.first_col + 1}")
                    ui.element("div").classes("map-hover").props(f'id="mh-{uid}"')
        # Scroll to the selected area (or keep the centre after a zoom)
        centre, self._centre = self._centre, None
        if centre:
            target = f"m.scrollLeft = {centre[0]} * m.scrollWidth - m.clientWidth / 2;" \
                     f"m.scrollTop = {centre[1]} * m.scrollHeight - m.clientHeight / 2;"
        elif self.area is not None and self.area < len(self.areas):
            a = self.areas[self.area]
            cx, cy = (a.first_row + a.last_row + 1) / 2, (a.first_col + a.last_col + 1) / 2
            target = f"m.scrollTo({{left: 52 + {cx} * {px} - m.clientWidth / 2, " \
                     f"top: 22 + {cy} * {px} - m.clientHeight / 2, behavior: 'smooth'}});"
        else:
            target = ""
        if target:
            ui.timer(0.05, lambda: ui.run_javascript(
                f'(function go(n) {{const m = document.getElementById("map-{uid}");'
                f'if (!m) {{ if (n < 20) setTimeout(() => go(n + 1), 50); return; }} {target}}})(0)'), once=True)

    def _cell(self, e) -> dict | None:
        cs = self.full
        if cs is None or not isinstance(e.args, dict):
            return None
        r = min(max(int(e.args.get("r", 0)), 0), cs.rows - 1)
        a = min(max(int(e.args.get("a", 0)), 0), cs.cols - 1)
        return inspect_service.cell_at(self.fa, r, a, 1)

    def _hover(self, e) -> None:
        self.hover = self._cell(e)
        self.readout.refresh()

    def _leave(self, _e=None) -> None:
        self.hover = None
        self.readout.refresh()

    def _pin(self, e) -> None:
        self.pinned = self._cell(e)
        self.readout.refresh()

    @ui.refreshable_method
    def readout(self) -> None:
        cell = self.hover or self.pinned
        with div("cscan-readout"):
            if not cell:
                span("Move over the map to read a cell; click to keep it here", "muted")
                return
            span(f"Position {cell['position']} mm", "text-weight-medium")
            span(f"Angle {cell['angle']}°", "text-weight-medium")
            if cell["value"] is not None:
                pct = f" · {cell['pct_nominal']:.0f}% of nominal" if cell["pct_nominal"] else ""
                span(f"{cell['value']:.2f} mm{pct}", "num")
            badge(cell["label"], _KIND_BADGE.get(cell["kind"], ""))
            if self.pinned is cell:
                div("spacer")
                button("Profile at this angle", lambda c=cell: self._show_angle(c["col_idx"]), kind="ghost")
                if cell["kind"] in (inspect_service.LOW, inspect_service.REAL):
                    button("Review this cell", lambda c=cell: self._review((c["row_idx"], c["col_idx"])),
                           kind="primary", icon="monitor_heart").mark("review-this-cell")

    def _show_angle(self, col: int) -> None:
        self.angle = col
        self.tab = "profile"
        self.tabs.refresh()
        self.body.refresh()

    # ── Profile: along the joint, all angles or one ─────────────────
    def _cols(self) -> list[str]:
        cs = self.full
        return (cs.col_labels if cs else []) or [str(i) for i in range(cs.cols if cs else 0)]

    def _series(self) -> dict:
        fa = self.fa
        if self.angle is None or self.prof_all is None:
            return charts.series(self.prof_all, fa.minimum_mm, self.yr, None, self._cols(), fa.nominal_mm) \
                if self.prof_all else {}
        prof = inspect_service.profile(fa, column=self.angle)
        return charts.series(prof, fa.minimum_mm, self.yr, self.prof_all, self._cols(), fa.nominal_mm) \
            if prof else {}

    async def _set_angle(self, col: int | None) -> None:
        """Change the angle; within one-angle mode the line morphs in place."""
        n = len(self._cols())
        if col is not None and n:
            col %= n
        mode_changed = (col is None) != (self.angle is None)
        self.angle = col
        if mode_changed:
            self.body.refresh()
            return
        data = await asyncio.to_thread(self._series)
        # The clicked control is redrawn below, so the script goes through the panel
        if data and self.dlg is not None and not self.dlg.is_deleted:
            self.dlg.client.run_javascript(charts.profile_js(self.uid, data))
        self.profile_tools.refresh()

    @ui.refreshable_method
    def profile_tools(self) -> None:
        cols = self._cols()
        with div("profile-tools"):
            with div("seg"):
                button("Thinnest around the joint", lambda: self._set_angle(None), kind="ghost").classes(
                    "seg-on" if self.angle is None else "").mark("profile-all")
                button("One angle", lambda: self._set_angle(self.angle if self.angle is not None
                                                             else self._worst_col()),
                       kind="ghost").classes("seg-on" if self.angle is not None else "").mark("profile-one")
            if self.angle is not None and cols:
                button(icon="chevron_left", kind="icon ghost", on_click=lambda: self._set_angle(self.angle - 1),
                       tooltip="Previous angle").mark("angle-prev")
                slider = ui.slider(min=0, max=len(cols) - 1, step=1, value=self.angle).classes("angle-slider")
                slider.props("dense").on("change", lambda e: self._set_angle(int(e.args)))
                slider.mark("angle-slider")
                button(icon="chevron_right", kind="icon ghost", on_click=lambda: self._set_angle(self.angle + 1),
                       tooltip="Next angle").mark("angle-next")
                lbl = cols[self.angle]
                span(f"Angle {lbl}°" if _num(lbl) else f"Column {lbl}", "angle-label")
                if self.areas:
                    button("Thinnest angle", lambda: self._set_angle(self._worst_col()), kind="ghost")
            div("spacer")
            with div("legend"):
                keys = ((("line-key-thin", "Thinnest around the joint"), ("line-key-mean", "Mean"))
                        if self.angle is None else
                        (("line-key-thin", "This angle"), ("line-key-ctx", "Thinnest around the joint")))
                for cls, label in (*keys, ("line-key-low", "Below threshold")):
                    with ui.element("span"):
                        ui.element("i").classes(cls)
                        span(label)

    def _profile_tab(self) -> None:
        fa = self.fa
        self.profile_tools()
        data = self._series()
        if self.prof_all and data:
            ui.html(charts.profile_svg(self.uid, self.prof_all, fa.nominal_mm, fa.minimum_mm, self.yr, data))
            js = charts.profile_js(self.uid, data)
            ui.timer(0.05, lambda: ui.run_javascript(js), once=True)
        div("muted", "small-note", text=(
            "Hover the chart for the position, angle and thickness. Each point is the thinnest reading "
            "around the joint at that position." if self.angle is None else
            "The reading at one angle along the joint. Step through angles with the arrows or the slider; "
            "the grey line is the thinnest around the joint for comparison."))

    def _worst_col(self) -> int:
        if self.area is not None and self.area < len(self.areas):
            return self.areas[self.area].min_col
        return self.areas[0].min_col if self.areas else 0

    # ── Cells ───────────────────────────────────────────────────────
    def _cells(self, key: str) -> list:
        s = self.fa.stats
        if not s:
            return []
        if key == "below":
            return list(s.below_min_cells)
        if key == "all":
            return list(s.problem_cells)
        if key == "infinite":
            return [c for c in s.problem_cells if c.issue == "above" and c.value >= INFINITE_VALUE_MM]
        if key == "above":
            return [c for c in s.problem_cells if c.issue == "above" and c.value < INFINITE_VALUE_MM]
        return [c for c in s.problem_cells if c.issue == key]

    def _cells_tab(self) -> None:
        fa = self.fa
        counts = {key: len(self._cells(key)) for key, _ in _FILTERS}
        with div("filter-row"):
            for key, label in _FILTERS:
                if not counts[key] and key not in ("below", "all"):
                    continue

                def _f(k=key):
                    self.cell_filter = k
                    self.page["p"] = 0
                    self.body.refresh()
                with div("filter" + (" on" if self.cell_filter == key else "")).on("click", _f).mark(
                        marker("filter", key)):
                    span(label)
                    span(f"{counts[key]:,}", "filter-n")
        cells = self._cells(self.cell_filter)
        nom = fa.nominal_mm
        if not cells:
            with div("empty"):
                ui.icon("check_circle")
                div(text="No cells in this group" if fa.minimum_mm > 0 or self.cell_filter != "below"
                    else "Set a threshold above to list the cells below it")
        else:
            @ui.refreshable
            def table():
                a = self.page["p"] * PAGE_SIZE
                with div("tbl-wrap"), ui.element("table").classes("tbl compact cells"):
                    with ui.element("thead"), ui.element("tr"):
                        for h, cls in [("Position (mm)", ""), ("Angle (°)", ""), ("Reading (mm)", "r"),
                                       ("% nominal", "r"), ("Issue", ""), ("Review", "")]:
                            with ui.element("th").classes(cls):
                                span(h)
                    with ui.element("tbody"):
                        for c in cells[a:a + PAGE_SIZE]:
                            self._cell_row(c, nom)
                if len(cells) > PAGE_SIZE:
                    pager(self.page, len(cells), table.refresh)
            table()

        events = review_service.history(fa)
        if events:
            with ui.expansion(f"Review log · {len(events)} action{'s' if len(events) != 1 else ''}").classes(
                    "group w-full"):
                self._history(events)

    def _cell_row(self, c, nom: float) -> None:
        rev = self.reviews.get((c.row_idx, c.col_idx))
        issue = "infinite" if c.issue == "above" and c.value >= INFINITE_VALUE_MM else c.issue
        with ui.element("tr"):
            for text, cls in [(c.row_pos, ""), (c.col_pos, ""),
                              (f"{c.value:.3f}" if c.value else "—", "r"),
                              (f"{c.value / nom * 100:.1f}%" if c.value and nom > 0 else "—", "r")]:
                with ui.element("td").classes(cls):
                    span(str(text))
            with ui.element("td"):
                badge(_ISSUE_LABELS.get(issue, issue), "fail" if issue == "below_min" else "")
            with ui.element("td"):
                if issue != "below_min":
                    span("—", "faint")
                elif rev:
                    decision_badge(rev["is_real"])
                else:
                    span("Review", "link").on("click", lambda c=c: self._review((c.row_idx, c.col_idx))).mark(
                        "review-cell")

    def _history(self, events: list[dict]) -> None:
        gf = self.fa.grid_file
        rows = gf.row_labels if gf else []
        cols = gf.col_labels if gf else []
        verbs = {"real": ("confirmed", True), "not_real": ("marked", False), "cleared": ("review cleared", None)}
        with div("tl"):
            for ev in events[:200]:
                r, c = ev["row_idx"], ev["col_idx"]
                verb, real = verbs.get(ev["action"], (ev["action"], None))
                with div("tl-item", ev["action"]):
                    span(f"Position {rows[r] if r < len(rows) else r} · angle {cols[c] if c < len(cols) else c}",
                         "text-weight-medium")
                    span(f" {verb} ")
                    if real is not None:
                        decision_badge(real)
                    measured = ev.get("calc_thickness_mm")
                    extra = f" · measured {measured:.2f} mm" if measured else ""
                    span(f" · {ev['reviewer'] or 'unknown'} · {fmt_when(ev['at'])}{extra}", "muted")
            if len(events) > 200:
                div("muted", text=f"Showing the latest 200 of {len(events)} actions.")

    # ── Settings changes ────────────────────────────────────────────
    async def recalc(self) -> None:
        """Re-score after a settings change (in a worker thread). Changes
        made while a re-score runs are picked up by one more pass."""
        if self.working:
            self.again = True
            return
        self.working = True
        changed_any = False
        try:
            while True:
                self.again = False
                pt, jt, nom, mn = (self.inputs["pt"].value, self.inputs["jt"].value,
                                   self.inputs["nom"].value, self.inputs["min"].value)
                if nom is None or nom <= 0:
                    notify("Nominal wall must be greater than 0", "warning")
                    self.inputs["nom"].value = self.fa.nominal_in
                    break
                try:
                    changed = await asyncio.to_thread(file_service.update_settings, self.fa, pt, jt, nom, mn, True)
                except Exception as ex:
                    log.exception("Re-scoring %s failed", self.fa.filename)
                    notify(f"Could not re-score: {ex}", "negative")
                    break
                changed_any = changed_any or changed
                if not self.again:
                    break
        finally:
            self.working = False
        if changed_any:
            self.area = None
            await self.load()


def _ascan_button(fa: FileAnalysis) -> None:
    """The A-scan file as a compact button; its menu sets, tests and exports it."""
    name = fa.ascan_path.replace("\\", "/").rsplit("/", 1)[-1] if fa.ascan_path else "Not set"
    with button(name, kind="ghost", icon="graphic_eq").classes("ascan-btn").mark("ascan-menu"), \
            ui.menu().props("anchor='bottom left' self='top left'"), div("menu-form", "wide"):
        span("A-scan TXT file for this grid", "muted")
        path = field(ui.input(value=fa.ascan_path, placeholder="Path to the A-scan TXT file"),
                     "w-full").props('aria-label="A-scan file path"').mark("panel-ascan")

        def _save():
            if file_service.set_ascan_path(fa, path.value) and fa.ascan_path:
                notify("A-scan path saved")
            if path.value != fa.ascan_path:
                path.value = fa.ascan_path
        path.on("blur", lambda _: _save())
        path.on("keydown.enter", lambda _: _save())

        with div("chip-row"):
            async def _browse():
                browse.props("loading")
                try:
                    chosen = await pick_file("Select the A-scan TXT file")
                finally:
                    browse.props(remove="loading")
                if chosen:
                    path.set_value(chosen)
                    _save()
                    await _test()
            browse = button("Browse…", _browse, kind="ghost", icon="folder_open")

            async def _test():
                _save()
                if not fa.ascan_path:
                    notify("Enter or browse to the A-scan file first", "warning")
                    return
                test.props("loading")
                status.set_visibility(True)
                try:
                    idx, error = await asyncio.to_thread(review_service.load_index, fa.ascan_path)
                finally:
                    test.props(remove="loading")
                    status.set_visibility(False)
                if idx is None:
                    notify(error, "negative")
                else:
                    notify(f"Indexed {idx.count:,} A-scan positions")
            test = button("Test", _test, kind="ghost", icon="search")

            async def _export():
                _save()
                folder = await pick_folder("Folder for the A-scan SVGs")
                if not folder:
                    return
                export.props("loading")
                try:
                    written, total = await asyncio.to_thread(review_service.export_svgs, fa, folder)
                    notify(f"Saved {written} of {total} A-scans to {folder}")
                except Exception as ex:
                    log.exception("A-scan SVG export failed")
                    notify(f"Export failed: {ex}", "negative")
                finally:
                    export.props(remove="loading")
            export = button("Export SVGs", _export, kind="ghost", icon="download",
                            tooltip="Save every A-scan below the threshold (with its review cursors) as SVG")
        with div("inline-loading") as status:
            div("spinner")
            span("Reading the A-scan file… large files take a moment the first time")
        status.set_visibility(False)
