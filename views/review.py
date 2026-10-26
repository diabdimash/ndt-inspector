"""Review queue: go through a file's below-minimum cells one A-scan at a
time. Real / Not real saves the decision and moves to the next open cell."""

import asyncio
import logging
import uuid

from nicegui import ui

from core.ascan import AScanData, AScanIndex
from models import REVIEW_LABELS, FileAnalysis
from services import files as file_service
from services import reviews as review_service
from ui_common import (
    bar,
    button,
    chip,
    div,
    field,
    fmt_when,
    notify,
    pick_file,
    pick_folder,
    span,
)
from views import waveform
from views.state import PageState

log = logging.getLogger(__name__)


def candidates(state: PageState) -> list[FileAnalysis]:
    """Files with a minimum and cells below it (open or already reviewed)."""
    return [f for f in state.files
            if f.minimum_mm > 0 and f.stats and (f.stats.below_minimum or f.stats.below_min_real)]


def review_view(state: PageState) -> None:
    if not state.session_id:
        with div("empty"):
            ui.icon("monitor_heart")
            div("empty-title", text="No session open")
            button("Go to sessions", lambda: state.go("sessions"), kind="primary")
        return

    files = candidates(state)
    fa = state.file_by_id(state.review_file_id)
    if fa not in files:
        fa = files[0] if files else None
    state.review_file_id = fa.file_id if fa else None

    with div("topbar"):
        span(state.session_name or "Session", "crumb").on("click", lambda: state.go("session"))
        span("/", "crumb-sep")
        div("h1", text="Review queue")
        if fa:
            span("/", "crumb-sep")
            choice = field(ui.select({f.file_id: f.filename for f in files}, value=fa.file_id),
                           "w-lg").props('aria-label="File to review"')

            def _switch(e):
                state.review_file_id = e.value
                state.redraw()
            choice.on_value_change(_switch)
        div("spacer")
        if fa:
            async def _export():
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
            export = button("Export SVGs", _export, kind="ghost", icon="download")

    if fa is None:
        with div("empty"):
            ui.icon("task_alt")
            div("empty-title", text="Nothing to review")
            div(text="No file in this session has readings below its minimum wall. "
                     "Set a minimum on the session page first.")
            button("Back to session", lambda: state.go("session"), kind="primary")
        return

    ReviewScreen(state, fa).build()


class ReviewScreen:
    """State of one file's review: the queue, the current cell and its scan."""

    def __init__(self, state: PageState, fa: FileAnalysis):
        self.state = state
        self.fa = fa
        self.items: list[review_service.QueueItem] = []
        self.idx = 0
        self.index: AScanIndex | None = None
        self.index_error: str | None = None
        self.scan: AScanData | None = None
        self.scan_error: str | None = None
        self.uid = ""
        self.undo: list[int] = []
        self.saving = False
        self.loaded = False

    # ── Loading ─────────────────────────────────────────────────────
    def build(self) -> None:
        self.render()
        ui.keyboard(on_key=self.on_key, ignore=["input", "textarea", "select"])
        ui.timer(0.05, self.load, once=True)

    async def load(self) -> None:
        fa = self.fa
        try:
            self.items = await asyncio.to_thread(review_service.queue, fa)
            self.index, self.index_error = await asyncio.to_thread(review_service.load_index, fa.ascan_path)
        except Exception as ex:
            log.exception("Loading the review queue failed")
            notify(f"Could not load the review queue: {ex}", "negative")
            return
        first = next((i for i, it in enumerate(self.items) if it.is_open), 0)
        self.loaded = True
        await self.show(first)

    async def show(self, idx: int) -> None:
        """Make cell ``idx`` current, reading its scan off the UI thread."""
        if not self.items:
            self.render.refresh()
            return
        self.idx = idx % len(self.items)
        self.scan, self.scan_error = None, None
        if self.index is not None:
            self.scan, self.scan_error = await asyncio.to_thread(
                review_service.scan_for, self.index, self.items[self.idx].cell)
        self.render.refresh()

    # ── Actions ─────────────────────────────────────────────────────
    async def decide(self, is_real: bool) -> None:
        if self.saving or not self.items or self.scan is None:
            return
        self.saving = True
        try:
            item = self.items[self.idx]
            cursors = await self._cursors()
            await asyncio.to_thread(
                review_service.save, self.fa, item.cell, is_real,
                cursors.get("front"), cursors.get("back"), cursors.get("thickness"))
            item.review = {"is_real": is_real, "reviewer": "", "reviewed_at": "",
                           "calc_thickness_mm": cursors.get("thickness")}
            self.undo.append(self.idx)
            self.state.refresh_nav()
            nxt = review_service.next_open(self.items, self.idx)
            await self.show(self.idx if nxt is None else nxt)
        except Exception as ex:
            log.exception("Saving the review failed")
            notify(f"Could not save: {ex}", "negative")
        finally:
            self.saving = False

    async def undo_last(self) -> None:
        if self.saving or not self.undo:
            return
        self.saving = True
        try:
            idx = self.undo.pop()
            await asyncio.to_thread(review_service.clear, self.fa, self.items[idx].cell)
            self.items[idx].review = None
            self.state.refresh_nav()
            await self.show(idx)
        finally:
            self.saving = False

    async def clear_current(self) -> None:
        item = self.items[self.idx]
        await asyncio.to_thread(review_service.clear, self.fa, item.cell)
        item.review = None
        self.state.refresh_nav()
        self.render.refresh()

    async def _cursors(self) -> dict:
        try:
            result = await ui.run_javascript(waveform.READ_CURSORS_JS.format(uid=self.uid), timeout=2.0)
        except Exception:   # no browser answer: save without cursor positions
            return {}
        return result or {}

    async def on_key(self, e) -> None:
        if not e.action.keydown or e.action.repeat or e.modifiers.ctrl or e.modifiers.alt:
            return
        key = e.key.name.lower()
        if key == "r":
            await self.decide(True)
        elif key == "n":
            await self.decide(False)
        elif key == "u":
            await self.undo_last()
        elif key in ("j", "arrowdown"):
            await self.show(self.idx + 1)
        elif key in ("k", "arrowup"):
            await self.show(self.idx - 1)

    async def use_ascan_file(self, path: str) -> None:
        file_service.set_ascan_path(self.fa, path)
        self.index, self.index_error = await asyncio.to_thread(review_service.load_index, self.fa.ascan_path)
        if self.index_error:
            notify(self.index_error, "negative")
        await self.show(self.idx)

    # ── Drawing ─────────────────────────────────────────────────────
    @ui.refreshable_method
    def render(self) -> None:
        # The flex layout box sits inside the refreshable's own wrapper
        with div("review"):
            self._render()

    def _render(self) -> None:
        self._queue()
        with div("stage"), div("stage-inner"):
            if not self.loaded:
                div("muted", text="Loading…")
            elif not self.items:
                with div("empty"):
                    ui.icon("task_alt")
                    div("empty-title", text="No cells below the minimum")
            elif self.index is None:
                self._ascan_setup()
            else:
                self._stage()

    def _queue(self) -> None:
        done = sum(1 for it in self.items if not it.is_open)
        total = len(self.items)
        with div("queue").props('aria-label="Cells to review"'):
            with div("queue-head"):
                with div("queue-progress"):
                    span(f"{done} of {total} reviewed", "text-weight-medium")
                    div("spacer")
                    span(f"{total - done} left", "muted")
                bar(done / total * 100 if total else 0, "accent", "wide")
            with div("queue-list"):
                for i, it in enumerate(self.items):
                    c = it.cell
                    cls = "q-row" + (" done" if not it.is_open else "") + (" current" if i == self.idx else "")
                    with div(cls).on("click", lambda _, i=i: self.show(i)).mark(f"cell-{i}"):
                        div("dot")
                        span(f"Pos {c.row_pos} · col {c.col_pos}", "q-row-name")
                        if it.review:
                            chip(REVIEW_LABELS[it.review["is_real"]],
                                 "good" if it.review["is_real"] else "fail").classes("q-row-val")
                        else:
                            span(f"{c.value:.2f} mm", "q-row-val")

    def _ascan_setup(self) -> None:
        with div("note", "warn" if not self.fa.ascan_path else "error"):
            ui.icon("info")
            with div():
                div("note-title", text="Choose the A-scan file for " + self.fa.filename)
                div("muted", text=self.index_error or "The review shows each cell's A-scan from this file.")
        with div("field-row"):
            path = field(ui.input(value=self.fa.ascan_path, placeholder="Path to the A-scan TXT file"),
                         "w-full").props('aria-label="A-scan file path"').mark("ascan-path")

            async def _browse():
                chosen = await pick_file("Select the A-scan TXT file")
                if chosen:
                    path.value = chosen
                    await self.use_ascan_file(chosen)
            button("Browse…", _browse, icon="folder_open")
            button("Use this file", lambda: self.use_ascan_file(path.value), kind="primary")

    def _stage(self) -> None:
        item = self.items[self.idx]
        c = item.cell
        all_done = all(not it.is_open for it in self.items)
        if all_done:
            with div("note"):
                ui.icon("task_alt")
                with div():
                    div("note-title", text=f"All {len(self.items)} cells of {self.fa.filename} are reviewed")
                    div("muted", text="You can still change any decision below.")
                div("spacer")
                button("Back to session", lambda: self.state.go("session"))

        with div("cell-head"):
            with div():
                div("cell-kicker", text=f"Cell {self.idx + 1} of {len(self.items)}")
                div("cell-title", text=f"Position {c.row_pos} · column {c.col_pos}")
            div("spacer")
            with div("reading"):
                div("reading-val", text=f"{c.value:.2f} mm")
                div("reading-sub", text=f"minimum {self.fa.minimum_mm:g} mm")

        with div("wave-card"):
            if self.scan is None:
                with div("wave-missing"):
                    ui.icon("report_problem")
                    div(text=self.scan_error or "No A-scan for this cell")
            else:
                self.uid = uuid.uuid4().hex[:8]
                rev = item.review or {}
                front, back = waveform.initial_cursors_mm(self.scan, c.value, rev.get("front_ns"),
                                                          rev.get("back_ns"))
                ui.html(waveform.svg(self.scan, self.uid, front, back) + waveform.readout(self.uid))
                js = waveform.cursor_js(self.uid, self.scan, front, back, self.fa.minimum_mm)
                ui.timer(0.1, lambda: ui.run_javascript(js), once=True)
                header = self.scan.header
                if not header.velocity_from_file:
                    div("muted", text=f"Velocity not in the A-scan file; using {header.velocity_mps:g} m/s. "
                                      "Thickness readings may be off.")
                if header.timing_mismatch:
                    div("muted", text=header.timing_mismatch + ". Thickness readings may be off.")

        if item.review:
            r = item.review
            who = f" by {r['reviewer']}" if r.get("reviewer") else ""
            when = f" on {fmt_when(r['reviewed_at'])}" if r.get("reviewed_at") else ""
            measured = f" · measured {r['calc_thickness_mm']:.2f} mm" if r.get("calc_thickness_mm") else ""
            with div("hints"):
                span(f"Marked {REVIEW_LABELS[r['is_real']]}{who}{when}{measured}", "prev-review")
                button("Clear decision", self.clear_current, kind="ghost")

        disabled = self.scan is None
        with div("decide-row"):
            for is_real, cls, icon, label, key in [(True, "real", "check", "Real", "R"),
                                                    (False, "notreal", "close", "Not real", "N")]:
                with ui.button(on_click=lambda v=is_real: self.decide(v), color=None).props(
                        "flat no-caps no-ripple").classes(f"decide {cls}").mark(f"decide-{cls}") as b:
                    with div("decide-ic"):
                        ui.icon(icon)
                    span(label)
                    span(key, "kbd")
                if disabled:
                    b.disable()

        with div("hints"):
            span("Saves and moves to the next open cell")
            span("|", "faint")
            button("Undo", self.undo_last, kind="ghost").set_enabled(bool(self.undo))
            span("U", "kbd")
            with ui.element("span"):
                span("J", "kbd")
                span(" ")
                span("K", "kbd")
                span(" next / previous")
