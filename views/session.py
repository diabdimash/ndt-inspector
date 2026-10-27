"""Session screen: header with the Files / Review tabs, summary and the
file table. Bulk changes (pipe type, threshold) act on selected rows."""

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
    ("High", "above", "r"), ("< Threshold", "below_min", "r"), ("Min", "min_val", "r"),
    ("Max", "max_val", "r"), ("Threshold", "min_thres", "r"),
]
_LEGEND = [("k-valid", "Valid"), ("k-real", "Real < threshold"), ("k-empty", "Empty"),
           ("k-neg", "Negative"), ("k-high", "High"), ("k-min", "< Threshold")]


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
        span("-", "faint")
        return
    parts = [("k-valid", s.valid_cells - s.below_min_real), ("k-real", s.below_min_real),
             ("k-empty", s.empty_or_zero), ("k-neg", s.negative_values),
             ("k-high", s.above_threshold), ("k-min", s.below_minimum)]
    with div("stack").tooltip(", ".join(f"{n:,} {lbl.lower()}" for (_cls, n), (_, lbl)
                                        in zip(parts, _LEGEND, strict=True) if n)):
        for cls, n in parts:
            if n:
                ui.element("div").classes(cls).style(f"width:{n / s.total_cells * 100:.2f}%")
    div("stack-sub", text=f"{s.total_cells:,} · {fa.size_str}")


def _two(n: int, total: int, extra: str = "", kind: str = ""):
    with div("two"):
        span(f"{n:,}", "zero" if n == 0 else kind).tag = "b"
        span(_pct(n, total) + extra).tag = "small"


def open_count(state: PageState) -> int:
    """Cells below their file's threshold that are not confirmed real."""
    return sum(f.stats.below_minimum for f in state.files if f.stats and f.minimum_mm > 0)


# ── Header with tabs (shared by the Files and Review screens) ───────────────

def session_header(state: PageState, tab: str, extra=None) -> None:
    """Breadcrumb, actions and the Files / Review tabs; ``extra`` draws
    controls at the right end of the tab row."""
    with div("topbar"):
        span("Sessions", "crumb").on("click", lambda: state.go("sessions")).mark("crumb-sessions")
        span("/", "crumb-sep")
        name = field(ui.input(value=state.session_name or f"Session {state.session_id[:8]}"),
                     "inline", "title-input", "w-lg").props('aria-label="Session name"')

        def _save_name():
            new = (name.value or "").strip()
            if not new:
                name.value = state.session_name
            elif new != state.session_name and session_service.rename(state.session_id, new):
                state.session_name = new
                state.refresh_nav()
        name.on("blur", lambda _: _save_name())
        name.on("keydown.enter", lambda _: _save_name())

        div("spacer")
        span("Model", "tb-label")
        model = field(ui.select(preset_service.manufacturer_options(state.presets, state.manufacturer),
                                value=state.manufacturer), "w-sm").props('aria-label="Model"')
        if state.manufacturer not in state.presets:
            notify(f'Model "{state.manufacturer}" is no longer in Settings › Models. '
                   "Pick another model or add it back before setting pipe types.", "warning")

        def _model(e):
            state.manufacturer = e.value
            session_service.set_model(state.session_id, e.value)
        model.on_value_change(_model)
        div("vsep")
        xl = button("Excel", lambda: excel_dialog(state, state.sorted_files()), icon="download")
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

    @ui.refreshable
    def tabs():
        with div("tabs", "flush").props('role="tablist"'):
            for key, label, count, kind in [("files", "Files", len(state.files), ""),
                                            ("review", "Review", open_count(state), "fail")]:
                def _go(k=key):
                    if k != tab:
                        state.go("session" if k == "files" else "review")
                with div("tab" + (" active" if key == tab else "")).props(
                        f'role="tab" aria-selected="{str(key == tab).lower()}"').on("click", _go).mark(
                        marker("session-tab", key)):
                    ui.icon("description" if key == "files" else "monitor_heart")
                    span(label)
                    if count:
                        chip(str(count), kind)
            if extra is not None:
                with div("tabs-extra"):
                    extra()

    tabs()
    state.header_refresh = tabs.refresh


def excel_dialog(state: PageState, files: list[FileAnalysis]) -> None:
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


# ── Files screen ─────────────────────────────────────────────────────────────

def session_view(state: PageState) -> None:
    session_header(state, "files")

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
        _table(state, table, summary, selbar)

    @ui.refreshable
    def selbar():
        _selection_bar(state, table, selbar)

    with div("toolbar"):
        span("All files", "text-weight-medium")
        span(f"· {len(state.files)}", "muted")
        span("Select rows to set their pipe type or threshold", "tb-hint")
        div("spacer")
        legend()
    table()
    div("footnote", text="Min, Max and Threshold in mm. Quality = valid cells ÷ all cells; "
                         "good ≥ 90%, warning ≥ 80%. High = above 120% of nominal. "
                         "Cells below the threshold that are confirmed real on the A-scan count as valid.")
    selbar()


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
                for n, kind in [(s.good, "good"), (s.warning, "warning"), (s.fail, "fail")]:
                    if n:
                        status_chip(kind, n)
        thinnest = min(((f.stats.min_value, f.filename) for f in state.files
                        if f.stats and f.stats.min_value is not None), default=None)
        _stat("Thinnest valid reading", f"{thinnest[0]:.2f} mm" if thinnest else "-",
              thinnest[1] if thinnest else "")
        with div("stat"):
            div("stat-label", text="Below threshold")
            div("stat-value", "c-fail" if s.below_min else "", text=f"{s.below_min:,} open")
            with div("stat-sub"):
                span(f"{s.below_min_real:,} confirmed real")
                if s.below_min:
                    span(" · ")
                    span("Review", "link").on("click", lambda: state.go("review")).mark("summary-review")


# ── Table ────────────────────────────────────────────────────────────────────

def _table(state: PageState, table, summary, selbar) -> None:
    files = state.sorted_files()

    def _changed():
        table.refresh()
        selbar.refresh()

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
                    cell.on("click", _sort).mark(marker("sort", key))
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
                                      placeholder="-", min=0), "inline", "w-xs", "num-right")
                inp.props["aria-label"] = f"Threshold for {fa.filename}"   # set as a value, not parsed
                inp.mark(marker("min", fa.filename))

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
                        state.redraw_header()
                inp.on("blur", lambda _: _commit())
                inp.on("keydown.enter", lambda _: _commit())
            with ui.element("td").classes("w-act"):
                open_btn = button(icon="chevron_right", kind="icon ghost", on_click=_open, tooltip="Open file")
                open_btn.props["aria-label"] = f"Open {fa.filename}"

    row()


# ── Selection bar: bulk changes act on the selected rows ────────────────────

def _pipe_choices() -> list[tuple[str, str, str]]:
    out = []
    for pt in preset_service.get_pipe_types():
        joints = preset_service.get_joint_types(pt)
        for jt in joints:
            out.append((pt, jt, f"{pt} · {jt}" if len(joints) > 1 else pt))
    return out


def _threshold_now(files: list) -> str:
    """What the selected files have now: 'now 12.65 mm', 'none set yet' or a mix."""
    values = sorted({f.minimum_mm for f in files})
    if len(values) == 1:
        return f"now {values[0]:g} mm" if values[0] > 0 else "none set yet"
    shown = ", ".join(f"{v:g}" if v > 0 else "none" for v in values[:3])
    return f"now {shown}" + (" …" if len(values) > 3 else "") + " mm"


def _selection_bar(state: PageState, table, selbar) -> None:
    sel = state.sel_files
    if not sel:
        state.selbar_threshold = False
        return
    n = len(sel)
    files_txt = f"{n} file{'s' if n != 1 else ''}"

    def _clear():
        for f in state.files:
            f.selected = False
        state.selbar_threshold = False
        table.refresh()
        selbar.refresh()

    def _delete():
        file_service.delete(sel)
        ids = {id(f) for f in sel}
        state.files = [f for f in state.files if id(f) not in ids]
        notify(f"Deleted {files_txt}")
        state.redraw()

    async def _set_pipe(pt: str, jt: str):
        if state.manufacturer not in state.presets:
            notify(f'Model "{state.manufacturer}" has no presets; pick a model first', "warning")
            return
        args = (state.presets, state.manufacturer, pt, jt)
        try:
            if await exclusive(state, None, lambda: file_service.apply_preset(sel, *args)):
                notify(f"{files_txt} set to {pt}")
        except Exception as ex:
            log.exception("Setting the pipe type failed")
            notify(f"Could not set the pipe type: {ex}", "negative")
        state.redraw()

    async def _set_threshold(value: float | None):
        try:
            if await exclusive(state, None, lambda: file_service.set_minimum(sel, value)):
                notify(f"Threshold {'set to ' + format(value, 'g') + ' mm' if value else 'removed'} "
                       f"for {files_txt}")
        except Exception as ex:
            log.exception("Setting the threshold failed")
            notify(f"Could not set the threshold: {ex}", "negative")
        state.redraw()

    def _edit_threshold(on: bool):
        state.selbar_threshold = on
        selbar.refresh()

    if state.selbar_threshold:
        # The bar itself becomes the threshold editor: no floating menu
        with div("selbar editing").props('role="toolbar" aria-label="Set the threshold"'):
            span(f"{n} selected", "selbar-count")
            span("Threshold", "text-weight-medium")
            current = {f.minimum_mm for f in sel}
            value = field(ui.number(value=next(iter(current)) if len(current) == 1 and sel[0].minimum_mm > 0
                                    else None, min=0, step=0.01, suffix="mm", placeholder="e.g. 12.65"),
                          "w-sm").props("autofocus").mark("bulk-threshold-value")

            async def _apply():
                if value.value is None:
                    notify("Enter a threshold in mm", "warning")
                    return
                state.selbar_threshold = False
                await _set_threshold(float(value.value))
            value.on("keydown.enter", _apply)
            value.on("keydown.esc", lambda: _edit_threshold(False))
            button("Set", _apply, kind="primary").mark("bulk-threshold-set")
            if any(f.minimum_mm > 0 for f in sel):
                async def _remove():
                    state.selbar_threshold = False
                    await _set_threshold(None)
                button("Remove", _remove, kind="ghost").mark("bulk-threshold-remove")
            span(_threshold_now(sel), "muted selbar-hint")
            button(icon="close", kind="icon ghost", on_click=lambda: _edit_threshold(False), tooltip="Cancel")
        return

    with div("selbar").props('role="toolbar" aria-label="Selection actions"'):
        span(f"{n} selected", "selbar-count")
        with button("Pipe type", kind="ghost", icon="category").mark("bulk-pipe"), ui.menu():
            for pt, jt, label in _pipe_choices():
                ui.menu_item(label, lambda pt=pt, jt=jt: _set_pipe(pt, jt)).mark(
                    marker("bulk-pipe", preset_service.PIPE_TYPE_CODES.get(pt, pt), jt))
        button("Threshold", lambda: _edit_threshold(True), kind="ghost", icon="straighten").mark("bulk-threshold")
        to_review = [f for f in sel if f.stats and f.stats.below_minimum]
        if to_review:
            cells = sum(f.stats.below_minimum for f in to_review if f.stats)

            def _review():
                state.review_file_id = to_review[0].file_id
                state.go("review")
            button(f"Review {cells} cell{'s' if cells != 1 else ''}", _review, kind="ghost", icon="monitor_heart")
        button("Export", lambda: excel_dialog(state, [f for f in state.sorted_files() if f.selected]),
               kind="ghost", icon="download")
        button("Delete", lambda: confirm(
            state.dialog_host, "Delete files",
            f"Permanently delete {files_txt} and their reviews?", "Delete", _delete),
            kind="ghost danger", icon="delete_outline")
        button(icon="close", kind="icon ghost", on_click=_clear, tooltip="Clear selection")

