"""Session screen: summary, bulk settings and the file table."""

import logging

from nicegui import ui

from models import FileAnalysis
from services import files as file_service
from services import presets as preset_service
from services import reports
from services import sessions as session_service
from ui_common import (
    button,
    chip,
    confirm,
    div,
    field,
    fmt_mm,
    marker,
    new_dialog,
    notify,
    quality_bar,
    span,
    status_chip,
)
from views.file_panel import open_file_panel
from views.sessions import th
from views.state import PageState, exclusive, run_busy

log = logging.getLogger(__name__)

# (header, sort key, cell class)
_COLUMNS = [
    ("#", "", "c w-idx"), ("Filename", "filename", ""), ("Type", "pipe_type", ""),
    ("Nom", "nominal", "r"), ("Quality", "quality", ""), ("Status", "status", ""),
    ("Cells", "total", ""), ("Valid", "valid", "r"), ("Empty", "empty", "r"),
    ("High", "above", "r"), ("<Min", "below_min", "r"), ("Min", "min_val", "r"),
    ("Max", "max_val", "r"), ("Min thres.", "min_thres", "r"),
]
_LEGEND = [("k-valid", "Valid"), ("k-real", "Real < min"), ("k-empty", "Empty"),
           ("k-neg", "Negative"), ("k-high", "High"), ("k-min", "Below min")]


def _pct(part: int, total: int) -> str:
    return f"{part / total * 100:.1f}%" if total else "0%"


def legend():
    with div("legend"):
        for cls, label in _LEGEND:
            with ui.element("span"):
                ui.element("i").classes(cls)
                span(label)


def cell_stack(fa: FileAnalysis):
    """Stacked bar of what the file's cells are."""
    s = fa.stats
    if not s or not s.total_cells:
        span("—", "faint")
        return
    parts = [("k-valid", s.valid_cells - s.below_min_real), ("k-real", s.below_min_real),
             ("k-empty", s.empty_or_zero), ("k-neg", s.negative_values),
             ("k-high", s.above_threshold), ("k-min", s.below_minimum)]
    with div("stack").tooltip(", ".join(f"{n:,} {lbl.lower()}" for (cls, n), (_, lbl)
                                        in zip(parts, _LEGEND, strict=True) if n)):
        for cls, n in parts:
            if n:
                ui.element("div").classes(cls).style(f"width:{n / s.total_cells * 100:.2f}%")
    div("stack-sub", text=f"{s.total_cells:,} · {fa.size_str}")


def _two(n: int, total: int, extra: str = "", kind: str = ""):
    with div("two"):
        span(f"{n:,}", "zero" if n == 0 else kind).tag = "b"
        span(_pct(n, total) + extra).tag = "small"


def session_view(state: PageState) -> None:
    if not state.session_id:
        with div("empty"):
            ui.icon("folder_open")
            div("empty-title", text="No session open")
            button("Go to sessions", lambda: state.go("sessions"), kind="primary")
        return

    _header(state)

    @ui.refreshable
    def summary():
        _summary(state)

    summary()

    if not state.files:
        with div("empty"):
            ui.icon("upload_file")
            div("empty-title", text="No files in this session yet")
            div(text="Add CSV or Excel thickness grids to score them.")
            button("Add files", lambda: state.go("upload"), kind="primary", icon="add")
        return

    @ui.refreshable
    def table():
        _table(state, table, summary, selbar, hint)

    @ui.refreshable
    def selbar():
        _selection_bar(state, table, selbar, hint)

    hint = _toolbar(state)
    table()
    div("footnote", text="Min, Max and thresholds in mm. Quality = valid cells ÷ all cells; "
                         "good ≥ 90%, warning ≥ 80%. High = above 120% of nominal. "
                         "Below-min cells confirmed real on the A-scan count as valid.")
    selbar()


# ── Header ───────────────────────────────────────────────────────────────────

def _header(state: PageState) -> None:
    with div("topbar"):
        span("Sessions", "crumb").on("click", lambda: state.go("sessions"))
        span("/", "crumb-sep")
        name = field(ui.input(value=state.session_name or f"Session {state.session_id[:8]}"),
                     "inline", "title-input", "w-lg").props('aria-label="Session name"')

        def _save_name():
            new = (name.value or "").strip()
            if not new:
                name.value = state.session_name
            elif new != state.session_name and session_service.rename(state.session_id, new):
                state.session_name = new
        name.on("blur", lambda _: _save_name())
        name.on("keydown.enter", lambda _: _save_name())

        div("spacer")
        span("Model", "tb-label")
        model = field(ui.select(preset_service.manufacturer_options(state.presets, state.manufacturer),
                                value=state.manufacturer), "w-sm").props('aria-label="Model"')
        if state.manufacturer not in state.presets:
            notify(f'Model "{state.manufacturer}" is no longer in Settings › Models. '
                   "Pick another model or add it back before applying presets.", "warning")

        def _model(e):
            state.manufacturer = e.value
            session_service.set_model(state.session_id, e.value)
        model.on_value_change(_model)
        div("vsep")
        xl = button("Excel", lambda: _excel_dialog(state, state.sorted_files()), icon="download")
        xl.props('aria-label="Export Excel report"')

        async def _pdf():
            if not state.files:
                notify("No files", "warning")
                return
            try:
                content, fname = await run_busy(pdf, reports.pdf, state.sorted_files(),
                                                state.session_name)
            except Exception as ex:
                log.exception("PDF export failed")
                notify(f"PDF export failed: {ex}", "negative")
                return
            ui.download(content, fname)
        pdf = button("PDF", _pdf, icon="download")
        button("Add files", lambda: state.go("upload"), kind="primary", icon="add")


def _excel_dialog(state: PageState, files: list[FileAnalysis]) -> None:
    if not files:
        notify("No files", "warning")
        return
    with new_dialog(state.dialog_host) as dlg, ui.card().classes("dlg wide"):
        div("dlg-title", text="Excel report")
        div("dlg-text", text=f"{len(files)} file{'s' if len(files) != 1 else ''}")
        detail = ui.radio(reports.EXCEL_DETAIL, value="none")
        with div("dlg-actions"):
            button("Cancel", dlg.close, kind="ghost")

            async def _go():
                choice = detail.value
                session_name = state.session_name
                try:
                    content, fname = await run_busy(go_btn, reports.excel, files, session_name, choice)
                except Exception as ex:
                    log.exception("Excel export failed")
                    notify(f"Excel export failed: {ex}", "negative")
                    return
                dlg.close()
                ui.download(content, fname)
            go_btn = button("Export", _go, kind="primary")
    dlg.open()


# ── Summary ──────────────────────────────────────────────────────────────────

def _stat(label: str, value: str, sub: str = "", value_cls: str = ""):
    with div("stat"):
        div("stat-label", text=label)
        div("stat-value", value_cls, text=value)
        if sub:
            div("stat-sub", text=sub)


def _summary(state: PageState) -> None:
    s = session_service.summarize(state.files)
    if not s.files:
        return
    with ui.element("section").classes("stats").props('aria-label="Session summary"'):
        _stat("Files", str(s.files), f"{s.cells:,} cells in total")
        q = s.avg_quality
        _stat("Average quality", f"{q:.1f}%",
              f"lowest {s.lowest_quality:.1f}% · {s.lowest_file}" if s.lowest_quality is not None else "",
              f"c-{'good' if q >= 90 else 'warning' if q >= 80 else 'fail'}")
        with div("stat"):
            div("stat-label", text="Status")
            with div("chip-row"):
                chip(f"{s.good} good", "good")
                chip(f"{s.warning} warning", "warning")
                chip(f"{s.fail} fail", "fail")
        _stat("Valid cells", f"{s.valid:,}", f"{s.valid_pct:.1f}% of all cells")
        _stat("Below minimum", f"{s.below_min:,}", f"{s.below_min_real:,} confirmed real",
              "c-fail" if s.below_min else "")


# ── Bulk toolbar ─────────────────────────────────────────────────────────────

def _toolbar(state: PageState):
    with div("toolbar"):
        span("Preset", "tb-label")
        pipe_types = preset_service.get_pipe_types()
        pt = field(ui.select(pipe_types, value=pipe_types[0]), "w-md").props('aria-label="Pipe type"')
        pt.mark("preset-pipe")
        jt = field(ui.select(preset_service.get_joint_types(pipe_types[0]), value="Slick"),
                   "w-sm").props('aria-label="Joint type"')

        def _pt(e):
            jts = preset_service.get_joint_types(e.value)
            jt.options = jts
            jt.value = jts[0]
            jt.set_visibility(len(jts) > 1)
        pt.on_value_change(_pt)

        async def _apply():
            targets = state.targets()
            if state.manufacturer not in state.presets:
                notify(f'Model "{state.manufacturer}" has no presets; pick a model first', "warning")
                return
            args = (state.presets, state.manufacturer, pt.value, jt.value)
            try:
                if await exclusive(state, apply_btn, lambda: file_service.apply_preset(targets, *args)):
                    notify(f"Applied {pt.value} to {len(targets)} file{'s' if len(targets) != 1 else ''}")
            except Exception as ex:
                log.exception("Apply preset failed")
                notify(f"Apply failed: {ex}", "negative")
            state.redraw()
        apply_btn = button("Apply", _apply).mark("apply-preset")
        div("vsep")
        span("Minimum (mm)", "tb-label")
        min_inp = field(ui.number(value=None, min=0, step=0.1, format="%.2f"), "w-xs", "num-right")
        min_inp.props('aria-label="Minimum wall thickness in mm"').mark("bulk-min")

        async def _set_min():
            targets = state.targets()
            if min_inp.value is None:
                notify("Enter a minimum first (0 removes it)", "warning")
                return
            val = float(min_inp.value)
            try:
                if await exclusive(state, set_btn, lambda: file_service.set_minimum(targets, val)):
                    notify(f"Minimum set to {val:g} mm for {len(targets)} file{'s' if len(targets) != 1 else ''}")
            except Exception as ex:
                log.exception("Setting minimum failed")
                notify(f"Setting minimum failed: {ex}", "negative")
            state.redraw()
        set_btn = button("Set", _set_min).mark("set-min")

        @ui.refreshable
        def hint():
            n = state.sel_count
            span(f"Applies to the {n} selected file{'s' if n != 1 else ''}" if n
                 else f"Applies to all {len(state.files)} files", "tb-hint")
        hint()
        div("spacer")
        legend()
    return hint


# ── Table ────────────────────────────────────────────────────────────────────

def _table(state: PageState, table, summary, selbar, hint) -> None:
    files = state.sorted_files()

    def _changed():
        table.refresh()
        selbar.refresh()
        hint.refresh()

    with div("tbl-wrap"), ui.element("table").classes("tbl files"):
        with ui.element("thead"), ui.element("tr"):
            with th("", "w-check"):
                def _all(e):
                    for f in state.files:
                        f.selected = e.value
                    _changed()
                ui.checkbox(value=state.all_sel, on_change=_all).props(
                    'dense aria-label="Select all files"')
            for label, key, cls in _COLUMNS:
                cell = th("", cls + (" sortable" if key else ""))
                with cell:
                    span(label)
                    if key and state.sort_col == key:
                        span("↑" if state.sort_asc else "↓", "sort-arrow")
                if key:
                    def _sort(k=key):
                        state.sort_by(k)
                        table.refresh()
                    cell.on("click", _sort)
            th("", "w-act")
        with ui.element("tbody"):
            for idx, fa in enumerate(files):
                _row(state, fa, idx, _changed, summary)


def _row(state: PageState, fa: FileAnalysis, idx: int, changed, summary) -> None:
    async def _open():
        await open_file_panel(state, fa, on_close=state.redraw)

    @ui.refreshable
    def row():
        s = fa.stats
        tot = s.total_cells if s else 0
        with ui.element("tr").classes("picked" if fa.selected else ""):
            with ui.element("td").classes("w-check"):
                def _toggle(e):
                    fa.selected = e.value
                    changed()
                ui.checkbox(value=fa.selected, on_change=_toggle).props(
                    f'dense aria-label="Select {fa.filename}"')
            with ui.element("td").classes("c w-idx"):
                span(str(idx + 1))
            with ui.element("td"):
                span(fa.filename, "cell-name").on("click", _open).mark(marker("open", fa.filename))
            with ui.element("td"):
                chip(preset_service.PIPE_TYPE_CODES.get(fa.pipe_type, "?"))
                if fa.pipe_type == "Main Tube":
                    span(" " + fa.joint_type, "muted")
            with ui.element("td").classes("r"):
                span(f'{fa.nominal_in:.3f}″')
            with ui.element("td"):
                quality_bar(s.quality_pct if s else 0)
            with ui.element("td"):
                status_chip(s.status if s else "fail")
            with ui.element("td"):
                cell_stack(fa)
            with ui.element("td").classes("r"):
                _two(s.valid_cells if s else 0, tot)
            with ui.element("td").classes("r"):
                _two(s.empty_or_zero if s else 0, tot)
            with ui.element("td").classes("r"):
                _two(s.above_threshold if s else 0, tot)
            with ui.element("td").classes("r"):
                bm = s.below_minimum if s else 0
                real = s.below_min_real if s else 0
                _two(bm, tot, f" · {real} real" if real else "", "c-fail")
            with ui.element("td").classes("r"):
                span(fmt_mm(s.min_value if s else None))
            with ui.element("td").classes("r"):
                span(fmt_mm(s.max_value if s else None))
            with ui.element("td").classes("r"):
                inp = field(ui.number(value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                                      placeholder="—", min=0), "inline", "w-xs", "num-right")
                inp.props(f'aria-label="Minimum threshold for {fa.filename}"').mark(marker("min", fa.filename))

                async def _commit():
                    val = float(inp.value or 0.0)
                    if val == fa.minimum_mm:
                        return
                    if not await exclusive(state, None, lambda: file_service.set_minimum([fa], val)):
                        inp.value = fa.minimum_mm if fa.minimum_mm > 0 else None
                        return
                    if not inp.is_deleted:   # the view may have changed meanwhile
                        row.refresh()
                        summary.refresh()
                inp.on("blur", lambda _: _commit())
                inp.on("keydown.enter", lambda _: _commit())
            with ui.element("td").classes("w-act"):
                button(icon="chevron_right", kind="icon ghost", on_click=_open,
                       tooltip="Open file").props(f'aria-label="Open {fa.filename}"')

    row()


# ── Selection bar ────────────────────────────────────────────────────────────

def _selection_bar(state: PageState, table, selbar, hint) -> None:
    sel = state.sel_files
    if not sel:
        return

    def _clear():
        for f in state.files:
            f.selected = False
        table.refresh()
        selbar.refresh()
        hint.refresh()

    def _delete():
        file_service.delete(sel)
        ids = {id(f) for f in sel}
        state.files = [f for f in state.files if id(f) not in ids]
        notify(f"Deleted {len(sel)} file{'s' if len(sel) != 1 else ''}")
        state.redraw()

    with div("selbar").props('role="toolbar" aria-label="Selection actions"'):
        span(f"{len(sel)} selected", "selbar-count")
        to_review = [f for f in sel if f.stats and f.stats.below_minimum]
        if to_review:
            n = sum(f.stats.below_minimum for f in to_review if f.stats)

            def _review():
                state.review_file_id = to_review[0].file_id
                state.go("review")
            button(f"Review {n} below-min cell{'s' if n != 1 else ''}", _review, kind="ghost")
        button("Export", lambda: _excel_dialog(state, [f for f in state.sorted_files() if f.selected]),
               kind="ghost")
        button("Delete", lambda: confirm(
            state.dialog_host, "Delete files",
            f"Permanently delete {len(sel)} selected file{'s' if len(sel) != 1 else ''} and their reviews?",
            "Delete", _delete), kind="ghost danger")
        button(icon="close", kind="icon ghost", on_click=_clear, tooltip="Clear selection")
