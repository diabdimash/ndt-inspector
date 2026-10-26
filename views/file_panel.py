"""File inspector: a wide panel from the right that shows what a grid looks
like. A full-resolution C-scan (thickness map) finds thin areas at a glance;
the wall profile along the joint and the spread of readings show how bad
they are; the cell table lists every problem with its review; settings
hold the file's pipe type, nominal, threshold and A-scan file."""

import asyncio
import base64
import html
import logging

from nicegui import background_tasks, ui

from core.cleanliness import INFINITE_VALUE_MM
from models import FileAnalysis
from services import files as file_service
from services import inspect as inspect_service
from services import presets as preset_service
from services import reviews as review_service
from ui_common import (
    badge,
    bar,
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
_TABS = [("cscan", "C-scan"), ("profile", "Profile"), ("cells", "Cells"), ("settings", "Settings")]
_ZOOMS = [("fit", "Fit", 1), ("2", "2×", 2), ("4", "4×", 4), ("8", "8×", 8)]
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
        self.tab = "cscan"
        self.scale = "nominal"
        self.zoom = "fit"
        self.loaded = False
        self.failed: str | None = None
        self.cs: inspect_service.CScan | None = None
        self.cs_full: inspect_service.CScan | None = None
        self.prof: inspect_service.Profile | None = None
        self.hist: inspect_service.Histogram | None = None
        self.reviews: dict = {}
        self.hover: dict | None = None
        self.pinned: dict | None = None
        self.cell_filter = "below"
        self.page = {"p": 0}
        self.working = False
        self.again = False
        self.settings: dict = {}
        self.dlg: ui.dialog | None = None

    # ── Life cycle ──────────────────────────────────────────────────
    def open(self) -> None:
        with new_dialog(self.state.dialog_host) as dlg:
            self.dlg = dlg
            dlg.props("position=right full-height")
            dlg.on_value_change(self._closed)   # the X button, Esc and a backdrop click alike
            with ui.card().classes("panel wide").props(f'aria-label="{html.escape(self.fa.filename)}"'):
                self.top()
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
        return (review_service.reviews_for(fa), inspect_service.cscan(fa, self.scale),
                inspect_service.profile(fa), inspect_service.histogram(fa))

    async def load(self) -> None:
        try:
            self.reviews, self.cs, self.prof, self.hist = await asyncio.to_thread(self._compute)
            self.cs_full = None
            self.failed = None
        except Exception as ex:
            log.exception("Opening %s failed", self.fa.filename)
            self.failed = str(ex)
        self.loaded = True
        self._redraw()

    def _redraw(self) -> None:
        if self.dlg is not None and not self.dlg.is_deleted:
            self.top.refresh()
            self.body.refresh()

    async def _rescale(self, scale: str) -> None:
        self.scale = scale
        self.cs = await asyncio.to_thread(inspect_service.cscan, self.fa, scale)
        self.cs_full = None
        self.body.refresh()

    async def _set_zoom(self, zoom: str) -> None:
        self.zoom = zoom
        if zoom != "fit" and self.cs and self.cs.rows_per_px > 1 and self.cs_full is None:
            self.cs_full = await asyncio.to_thread(inspect_service.cscan, self.fa, self.scale, None)
        self.body.refresh()

    def _review(self, cell: tuple[int, int] | None = None) -> None:
        self.state.review_file_id = self.fa.file_id
        self.state.review_cell = cell
        if self.dlg:
            self.dlg.close()
        self.state.go("review")

    # ── Header ──────────────────────────────────────────────────────
    @ui.refreshable_method
    def top(self) -> None:
        fa, s = self.fa, self.fa.stats
        with div("panel-bar"):
            button(icon="close", kind="icon ghost", on_click=lambda: self.dlg.close() if self.dlg else None,
                   tooltip="Close")
            div("spacer")
            if s and s.below_minimum and fa.minimum_mm > 0:
                button(f"Review {s.below_minimum} cell{'s' if s.below_minimum != 1 else ''}",
                       lambda: self._review(), kind="primary", icon="monitor_heart")
        status = s.status if s else "fail"
        with div("panel-head"):
            with div("panel-title"):
                with div("panel-ic", status):
                    ui.icon("description")
                ui.html(f"<h2>{html.escape(fa.filename)}</h2>")
                status_chip(status)
            div("panel-sub", text=f"{fa.size_str} grid · {fa.pipe_type} · nominal {fa.nominal_in:.3f}″ "
                                  f"({fa.nominal_mm:.2f} mm)" + (f" · threshold {fa.minimum_mm:g} mm"
                                                                 if fa.minimum_mm > 0 else ""))
            if s:
                with div("hero", "panel-metrics"):
                    thinnest = min((v for v in (self.prof.mins if self.prof else []) if v is not None),
                                   default=None)
                    for value, label, cls in [
                        (f"{s.quality_pct:.1f}%", "quality", f"c-{s.status}"),
                        (f"{s.valid_cells:,}", f"valid of {s.total_cells:,} cells", ""),
                        (f"{s.below_minimum:,}", "below threshold, open", "c-fail" if s.below_minimum else ""),
                        (f"{s.below_min_real:,}", "confirmed real", ""),
                        (f"{thinnest:.2f}" if thinnest is not None else "—", "thinnest reading, mm", ""),
                    ]:
                        with div():
                            div("hero-num", cls, text=value)
                            div("hero-lbl", text=label)
        with div("tabs").props('role="tablist"'):
            for key, label in _TABS:
                def _tab(k=key):
                    self.tab = k
                    self.top.refresh()
                    self.body.refresh()
                with div("tab" + (" active" if self.tab == key else "")).props(
                        f'role="tab" aria-selected="{str(self.tab == key).lower()}"').on(
                        "click", _tab).mark(f"tab-{key}"):
                    span(label)
                    if key == "cells" and s and (s.below_minimum or s.total_filtered):
                        chip(f"{s.total_filtered:,}", "fail" if s.below_minimum else "")

    # ── Body ────────────────────────────────────────────────────────
    @ui.refreshable_method
    def body(self) -> None:
        with div("panel-body", "fade-in"):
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
            {"cscan": self._cscan_tab, "profile": self._profile_tab, "cells": self._cells_tab,
             "settings": self._settings_tab}[self.tab]()

    # ── C-scan ──────────────────────────────────────────────────────
    def _cscan_tab(self) -> None:
        cs = self.cs
        if cs is None:
            div("muted", text="No grid to draw.")
            return
        with div("cscan-tools"):
            with div("seg"):
                for key, label, _ in _ZOOMS:
                    b = button(label, lambda k=key: self._set_zoom(k), kind="ghost")
                    b.classes("seg-on" if self.zoom == key else "").mark(f"zoom-{key}")
            with div("seg"):
                for key, label in (("nominal", "Around nominal"), ("data", "Stretch to readings")):
                    b = button(label, lambda k=key: self._rescale(k), kind="ghost")
                    b.classes("seg-on" if self.scale == key else "").mark(f"scale-{key}")
            div("spacer")
            with div("cscan-legend"):
                span(f"{cs.lo:.2f}", "num")
                ui.html('<span class="cscan-scale"></span>')
                span(f"{cs.hi:.2f} mm", "num")
                for cls, label in (("low", "Below threshold"), ("real", "Confirmed real"),
                                   ("empty", "Empty"), ("invalid", "Invalid")):
                    with ui.element("span").classes("key"):
                        ui.element("i").classes(f"cs-{cls}")
                        span(label)

        img_cs = self.cs_full if self.zoom != "fit" and self.cs_full is not None else cs
        factor = next(f for k, _, f in _ZOOMS if k == self.zoom)
        rows, cols = cs.row_labels or [str(i) for i in range(cs.rows)], cs.col_labels or [str(i) for i in range(cs.cols)]
        with div("cscan-frame"):
            with div("cscan-yaxis"):
                for lbl in (cols[0], cols[len(cols) // 2], cols[-1]):
                    span(f"{lbl}°" if lbl.replace(".", "", 1).isdigit() else lbl)
            with div("cscan-scroll"):
                img = ui.element("img").classes(f"cscan z{factor}").props(
                    f'src="{_png_url(img_cs.png)}" alt="C-scan of {html.escape(self.fa.filename)}" draggable=false')
                img.on("mousemove", self._hover, js_handler=(
                    "(e) => emit({x: e.offsetX / e.target.clientWidth, y: e.offsetY / e.target.clientHeight})"),
                    throttle=0.06)
                img.on("click", self._pin, js_handler=(
                    "(e) => emit({x: e.offsetX / e.target.clientWidth, y: e.offsetY / e.target.clientHeight})"))
                img.on("mouseleave", self._leave).mark("cscan")
                with div("cscan-xaxis", f"z{factor}"):
                    n = 4 * factor
                    for i in range(n + 1):
                        lbl = rows[min(round(i * (len(rows) - 1) / n), len(rows) - 1)]
                        span(f"{lbl} mm" if lbl.replace(".", "", 1).isdigit() else lbl)
        self.readout()
        div("muted", "small-note", text=(
            f"{cs.rows:,} positions × {cs.cols} angles. "
            + (f"At Fit each pixel holds {cs.rows_per_px} positions and shows the thinnest; zoom in for "
               "every cell. " if cs.rows_per_px > 1 and self.zoom == "fit" else "")
            + "Click a cell to keep its reading here."))

    def _cell_from(self, e) -> dict | None:
        cs = self.cs_full if self.zoom != "fit" and self.cs_full is not None else self.cs
        if cs is None or not isinstance(e.args, dict):
            return None
        x = min(int(e.args.get("x", 0) * cs.width), cs.width - 1)
        y = min(int(e.args.get("y", 0) * cs.height), cs.height - 1)
        return inspect_service.cell_at(self.fa, max(x, 0), max(y, 0), cs.rows_per_px)

    def _hover(self, e) -> None:
        self.hover = self._cell_from(e)
        self.readout.refresh()

    def _leave(self, _e=None) -> None:
        self.hover = None
        self.readout.refresh()

    def _pin(self, e) -> None:
        self.pinned = self._cell_from(e)
        self.readout.refresh()

    @ui.refreshable_method
    def readout(self) -> None:
        cell = self.hover or self.pinned
        with div("cscan-readout"):
            if not cell:
                span("Move over the map to read a cell", "muted")
                return
            span(f"Position {cell['position']} mm · angle {cell['angle']}°", "text-weight-medium")
            if cell["value"] is not None:
                pct = f" ({cell['pct_nominal']:.0f}% of nominal)" if cell["pct_nominal"] else ""
                span(f"{cell['value']:.2f} mm{pct}", "num")
            badge(cell["label"], _KIND_BADGE.get(cell["kind"], ""))
            if self.pinned and cell is self.pinned and not self.hover:
                span("kept", "faint")
            if cell["kind"] in (inspect_service.LOW, inspect_service.REAL) and self.pinned is cell:
                div("spacer")
                button("Review this cell", lambda c=cell: self._review((c["row_idx"], c["col_idx"])),
                       kind="primary", icon="monitor_heart").mark("review-this-cell")

    # ── Profile ─────────────────────────────────────────────────────
    def _profile_tab(self) -> None:
        fa, s = self.fa, self.fa.stats
        with ui.element("section"):
            with div("section-title"):
                span("Wall along the joint")
                div("spacer")
                with div("legend"):
                    for cls, label in (("line-key-thin", "Thinnest around the joint"), ("line-key-mean", "Mean"),
                                       ("line-key-low", "Below threshold")):
                        with ui.element("span"):
                            ui.element("i").classes(cls)
                            span(label)
            if self.prof:
                ui.html(charts.profile_svg(self.prof, fa.nominal_mm, fa.minimum_mm))
        with ui.element("section"):
            div("section-title", text="Spread of readings")
            if self.hist:
                ui.html(charts.histogram_svg(self.hist, fa.nominal_mm, fa.minimum_mm))
        if s:
            with ui.element("section"):
                div("section-title", text="Cell composition")
                above_inf = sum(1 for c in s.problem_cells if c.issue == "above" and c.value >= INFINITE_VALUE_MM)
                for label, n, kind in [
                    ("Valid", s.valid_cells, "good"),
                    ("incl. real below threshold", s.below_min_real, "good"),
                    ("Empty / zero", s.empty_or_zero, "accent"),
                    ("Negative", s.negative_values, "warning"),
                    ("Above 120% nominal", s.above_threshold - above_inf, "warning"),
                    ("Infinite (≥ 1000)", above_inf, "warning"),
                    ("Below threshold", s.below_minimum, "fail"),
                ]:
                    if n == 0 and label != "Valid":
                        continue
                    with div("comp"):
                        span(label, "muted")
                        bar(n / s.total_cells * 100 if s.total_cells else 0, kind)
                        with div("r"):
                            span(f"{n:,} ")
                            span(f"({_pct(n, s.total_cells)})", "muted")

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
                    else "Set a threshold (Settings tab) to list the cells below it")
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

    # ── Settings ────────────────────────────────────────────────────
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
                pt, jt, nom, mn = (self.settings["pt"].value, self.settings["jt"].value,
                                   self.settings["nom"].value, self.settings["min"].value)
                if nom is None or nom <= 0:
                    notify("Nominal wall must be greater than 0", "warning")
                    self.settings["nom"].value = self.fa.nominal_in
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
            await self.load()

    def _settings_tab(self) -> None:
        fa, state = self.fa, self.state
        with ui.element("section"):
            div("section-title", text="Scoring")
            with div("props"):
                div("k", text="Pipe type")
                with div("v"):
                    pt = field(ui.select(preset_service.get_pipe_types(), value=fa.pipe_type), "w-md")
                    jts = preset_service.get_joint_types(fa.pipe_type)
                    jt = field(ui.select(jts, value=fa.joint_type if fa.joint_type in jts else jts[0]), "w-sm")
                    jt.set_visibility(len(jts) > 1)
                div("k", text="Nominal wall")
                with div("v"):
                    nom = field(ui.number(value=round(fa.nominal_in, 4), step=0.001, min=0, format="%.3f"),
                                "w-sm", "num-right").props("suffix=in").mark("panel-nom")
                    span(f"{fa.nominal_mm:.2f} mm", "muted")
                div("k", text="Threshold")
                with div("v"):
                    mn = field(ui.number(value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                                         placeholder="—", step=0.1, min=0), "w-sm", "num-right").props(
                        "suffix=mm").mark("panel-min")
                    span("Cells below it are checked on the A-scan", "muted")
                div("k", text="Model")
                div("v", text=fa.manufacturer or "—")
        self.settings.update(pt=pt, jt=jt, nom=nom, min=mn)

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

        with ui.element("section"):
            div("section-title", text="A-scan file")
            _ascan_field(fa)

        with ui.element("section"):
            div("section-title", text="File")
            with div("props"):
                div("k", text="Grid")
                div("v", text=f"{fa.size_str} ({fa.stats.total_cells:,} cells)" if fa.stats else fa.size_str)
                div("k", text="SHA-256")
                div("v", "mono", text=fa.file_sha256 or "—")


def _ascan_field(fa: FileAnalysis) -> None:
    """The A-scan file path with Browse / Test / Export SVGs."""
    with div("ascan-field"):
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

