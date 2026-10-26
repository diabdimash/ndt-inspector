"""File record: a panel that slides in from the right with everything about
one file: its settings and scores, problem cells, breakdown and review log."""

import asyncio
import html
import logging

from nicegui import ui

from core.cleanliness import INFINITE_VALUE_MM
from models import FileAnalysis
from services import files as file_service
from services import presets as preset_service
from services import reviews as review_service
from ui_common import (
    bar,
    button,
    chip,
    div,
    field,
    fmt_when,
    new_dialog,
    notify,
    pick_file,
    pick_folder,
    span,
    status_chip,
)
from views.state import PageState

log = logging.getLogger(__name__)

PAGE_SIZE = 50
_TABS = [("overview", "Overview"), ("problems", "Problems"), ("breakdown", "Breakdown"),
         ("history", "Review history")]
_WALL_COLOURS = {"ok": "#cdebd7", "real": "#9fd3b2", "low": "#f4a3a0", "bad": "#d9d9d9", "none": "#ffffff"}
_ISSUES = {
    "empty":     "Empty / zero",
    "negative":  "Negative values",
    "above":     "Above 120% of nominal",
    "infinite":  "Infinite values (≥ 1000)",
    "below_min": "Below minimum (not confirmed real)",
}


def _pct(part: int, total: int) -> str:
    return f"{part / total * 100:.1f}%" if total else "0%"


# ── Paginated cell tables ────────────────────────────────────────────────────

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


def cell_table(cells: list, headers: list[str], row_fn) -> None:
    """Cells shown one page at a time, so a file with hundreds of thousands
    of problem cells still opens instantly."""
    if not cells:
        div("muted", text="No cells in this category")
        return
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    page = {"p": 0}

    @ui.refreshable
    def _page():
        a = page["p"] * PAGE_SIZE
        body = "".join(
            "<tr>" + "".join(f'<td class="{cls}">{html.escape(str(v))}</td>' for v, cls in row_fn(c)) + "</tr>"
            for c in cells[a:a + PAGE_SIZE])
        ui.html(f'<table class="dtbl"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>')
        if len(cells) > PAGE_SIZE:
            pager(page, len(cells), _page.refresh)

    _page()


# ── Wall map ─────────────────────────────────────────────────────────────────

def wall_map_svg(wm: file_service.WallMap) -> str:
    """The reduced grid as an SVG: rows are positions, columns are angles."""
    if not wm.blocks:
        return ""
    n_rows, n_cols = len(wm.blocks), len(wm.blocks[0])
    size = max(6, min(22, 560 // max(n_cols, 1)))
    gap = 2 if size >= 10 else 1
    left, top = 40, 18
    w = left + n_cols * size
    h = top + n_rows * size
    out = [f'<svg class="wallmap" viewBox="0 0 {w} {h}" role="img" '
           f'aria-label="Wall map, {n_rows} by {n_cols} blocks">']
    label_every_c = max(1, n_cols // 10)
    label_every_r = max(1, n_rows // 12)
    for c in range(0, n_cols, label_every_c):
        out.append(f'<text x="{left + c * size + size / 2:.1f}" y="12" font-size="9" fill="#8a8a8a" '
                   f'text-anchor="middle">{html.escape(str(wm.col_labels[c]))[:6]}</text>')
    for r, row in enumerate(wm.blocks):
        if r % label_every_r == 0:
            out.append(f'<text x="{left - 6}" y="{top + r * size + size * .7:.1f}" font-size="9" '
                       f'fill="#8a8a8a" text-anchor="end">{html.escape(str(wm.row_labels[r]))[:7]}</text>')
        for c, cls in enumerate(row):
            out.append(f'<rect x="{left + c * size}" y="{top + r * size}" width="{size - gap}" '
                       f'height="{size - gap}" rx="2" fill="{_WALL_COLOURS[cls]}"/>')
    out.append("</svg>")
    return "".join(out)


# ── The panel ────────────────────────────────────────────────────────────────

async def open_file_panel(state: PageState, fa: FileAnalysis, on_close=None) -> None:
    if state.busy:
        notify("Please wait until the current change has finished", "warning")
        return
    # The panel holds the page's change lock while open: a bulk Apply / Set
    # cannot run underneath it and be undone by the panel's older values.
    state.busy = True
    try:
        stats = await asyncio.to_thread(file_service.compute_stats, fa, True)
        reviews = await asyncio.to_thread(review_service.reviews_for, fa)
    except Exception:
        state.busy = False
        log.exception("Opening %s failed", fa.filename)
        notify("Could not load grid data", "negative")
        return
    if stats is None:
        state.busy = False
        notify("Could not load grid data", "negative")
        return
    fa.stats = stats
    detail = {"tab": "overview", "reviews": reviews, "working": False, "again": False}

    def _closed(e):
        if e.value:
            return
        state.busy = False
        fa.release_detail()   # cell lists and grid are reloaded when needed
        if on_close:
            on_close()

    with new_dialog(state.dialog_host) as dlg:
        dlg.props("position=right full-height")
        dlg.on_value_change(_closed)   # the X button, Esc and a backdrop click alike
        with ui.card().classes("panel").props(f'aria-label="{html.escape(fa.filename)}"'):
            _panel(state, fa, detail, dlg)
    dlg.open()


def _panel(state: PageState, fa: FileAnalysis, detail: dict, dlg) -> None:
    def _review():
        state.review_file_id = fa.file_id
        dlg.close()
        state.go("review")

    @ui.refreshable
    def top():
        s = fa.stats
        with div("panel-bar"):
            button(icon="close", kind="icon ghost", on_click=dlg.close, tooltip="Close")
            div("spacer")
            if s and s.below_minimum and fa.minimum_mm > 0:
                button(f"Review {s.below_minimum} cell{'s' if s.below_minimum != 1 else ''}",
                       _review, kind="primary")
        status = s.status if s else "fail"
        with div("panel-head"):
            with div("panel-title"):
                with div("panel-ic", status):
                    ui.icon("description")
                ui.html(f"<h2>{html.escape(fa.filename)}</h2>")
                status_chip(status)
            sha = f" · SHA-256 {fa.file_sha256[:12]}…" if fa.file_sha256 else ""
            div("panel-sub", text=f"{fa.size_str} grid · {fa.manufacturer} · {fa.pipe_type}{sha}")
        with div("tabs").props('role="tablist"'):
            for key, label in _TABS:
                def _tab(k=key):
                    detail["tab"] = k
                    top.refresh()
                    body.refresh()
                with div("tab" + (" active" if detail["tab"] == key else "")).props(
                        f'role="tab" aria-selected="{str(detail["tab"] == key).lower()}"').on(
                        "click", _tab).mark(f"tab-{key}"):
                    span(label)
                    if key == "problems" and s and s.total_filtered:
                        chip(f"{s.total_filtered:,}", "fail" if s.below_minimum else "")

    async def recalc(force: bool = False):
        """Re-score after a settings change (in a worker thread). Changes
        made while a re-score runs are picked up by one more pass."""
        if detail["working"]:
            detail["again"] = True
            return
        detail["working"] = True
        try:
            while True:
                detail["again"] = False
                pt, jt, nom, mn = (settings["pt"].value, settings["jt"].value,
                                   settings["nom"].value, settings["min"].value)
                if nom is None or nom <= 0:
                    notify("Nominal wall must be greater than 0", "warning")
                    settings["nom"].value = fa.nominal_in
                    break
                try:
                    changed = await asyncio.to_thread(
                        file_service.update_settings, fa, pt, jt, nom, mn, True)
                except Exception as ex:
                    log.exception("Re-scoring %s failed", fa.filename)
                    notify(f"Could not re-score: {ex}", "negative")
                    break
                if force and not changed:
                    await asyncio.to_thread(file_service.recalculate, fa, True)
                force = False
                if not detail["again"]:
                    break
        finally:
            detail["working"] = False
        if not dlg.is_deleted:
            top.refresh()
            body.refresh()

    settings: dict = {}

    @ui.refreshable
    def body():
        with div("panel-body"):
            tab = detail["tab"]
            if tab == "overview":
                _overview(state, fa, settings, recalc)
            elif tab == "problems":
                _problems(fa)
            elif tab == "breakdown":
                _breakdown(fa)
            else:
                _history(fa)

    top()
    body()


# ── Tab: Overview ────────────────────────────────────────────────────────────

def _overview(state: PageState, fa: FileAnalysis, settings: dict, recalc) -> None:
    s = fa.stats
    if s is None:
        return
    with div("hero"):
        for value, label, cls in [
            (f"{s.quality_pct:.1f}%", "Quality", f"c-{s.status}"),
            (f"{s.valid_cells:,}", f"valid of {s.total_cells:,} cells", ""),
            (f"{s.below_minimum:,}", "below minimum, open", "c-fail" if s.below_minimum else ""),
            (f"{s.below_min_real:,}", "confirmed real", ""),
        ]:
            with div():
                div("hero-num", cls, text=value)
                div("hero-lbl", text=label)

    with ui.element("section"):
        ui.html('<h3 class="section-title">Settings</h3>')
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
            div("k", text="Minimum wall")
            with div("v"):
                mn = field(ui.number(value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                                     placeholder="—", step=0.1, min=0), "w-sm", "num-right").props("suffix=mm").mark("panel-min")
                span("Readings below it are checked on the A-scan", "muted")
            div("k", text="Readings")
            with div("v"):
                if s.min_value is not None:
                    span(f"{s.min_value:.2f} – {s.max_value:.2f} mm, mean {s.mean_value:.2f} mm")
                else:
                    span("No valid readings", "muted")
            div("k", text="Model")
            div("v", text=fa.manufacturer or "—")
        settings.update(pt=pt, jt=jt, nom=nom, min=mn)

        def _preset_nominal():
            return preset_service_nominal(state, fa, pt.value, jt.value)

        async def _pt(e):
            options = preset_service.get_joint_types(e.value)
            jt.options = options
            jt.value = options[0]
            jt.set_visibility(len(options) > 1)
            nom.value = _preset_nominal()
            await recalc()
        pt.on_value_change(_pt)

        async def _jt(e):
            if e.value is None:
                return
            nom.value = _preset_nominal()
            await recalc()
        jt.on_value_change(_jt)
        for inp in (nom, mn):
            inp.on("blur", lambda _: recalc())
            inp.on("keydown.enter", lambda _: recalc())

    with ui.element("section"):
        ui.html('<h3 class="section-title">Cell composition</h3>')
        above_inf = sum(1 for c in s.problem_cells if c.issue == "above" and c.value >= INFINITE_VALUE_MM)
        for label, n, kind in [
            ("Valid", s.valid_cells, "good"),
            ("incl. real below min", s.below_min_real, "good"),
            ("Empty / zero", s.empty_or_zero, "accent"),
            ("Negative", s.negative_values, "warning"),
            ("Above 120% nominal", s.above_threshold - above_inf, "warning"),
            ("Infinite (≥ 1000)", above_inf, "warning"),
            ("Below minimum", s.below_minimum, "fail"),
        ]:
            if n == 0 and label != "Valid":
                continue
            with div("comp"):
                span(label, "muted")
                bar(n / s.total_cells * 100 if s.total_cells else 0, kind)
                with div("r"):
                    span(f"{n:,} ")
                    span(f"({_pct(n, s.total_cells)})", "muted")

    with ui.element("section"):
        with div("section-title"):
            span("Wall map")
            div("spacer")
            with div("legend"):
                for cls, label in [("ok", "OK"), ("real", "Real < min"), ("low", "Below min"),
                                   ("bad", "Empty / invalid")]:
                    with ui.element("span"):
                        ui.element("i").classes(f"wm-{cls}")
                        span(label)
        wm = file_service.wall_map(fa)
        ui.html(wall_map_svg(wm))
        if wm.rows_per_block > 1 or wm.cols_per_block > 1:
            div("muted", text=f"Each block is {wm.rows_per_block} × {wm.cols_per_block} cells "
                              "and shows its worst cell.")

    _ascan_section(fa)


def preset_service_nominal(state: PageState, fa: FileAnalysis, pt: str, jt: str) -> float:
    return file_service.preset_nominal(state.presets, fa.manufacturer or state.manufacturer, pt, jt)


def _ascan_section(fa: FileAnalysis) -> None:
    with ui.element("section"):
        ui.html('<h3 class="section-title">A-scan file</h3>')
        with div("field-row"):
            path = field(ui.input(value=fa.ascan_path, placeholder="Path to the A-scan TXT file"),
                         "w-full").props('aria-label="A-scan file path"')

            def _save():
                if file_service.set_ascan_path(fa, path.value) and fa.ascan_path:
                    notify("A-scan path saved")
                if path.value != fa.ascan_path:
                    path.value = fa.ascan_path
            path.on("blur", lambda _: _save())
            path.on("keydown.enter", lambda _: _save())

        with div("chip-row"):
            async def _browse():
                chosen = await pick_file("Select the A-scan TXT file")
                if chosen:
                    path.set_value(chosen)
                    _save()
            button("Browse…", _browse, icon="folder_open")

            async def _test():
                _save()
                test.props("loading")
                try:
                    idx, error = await asyncio.to_thread(review_service.load_index, fa.ascan_path)
                finally:
                    test.props(remove="loading")
                if idx is None:
                    notify(error, "negative")
                else:
                    notify(f"Indexed {idx.count} A-scan positions")
            test = button("Test", _test, icon="search")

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
            export = button("Export SVGs", _export, icon="download",
                            tooltip="Save every below-minimum A-scan (with its review cursors) as SVG")


# ── Tab: Problems ────────────────────────────────────────────────────────────

def _problems(fa: FileAnalysis) -> None:
    s = fa.stats
    if not s or not s.problem_cells:
        with div("empty"):
            ui.icon("check_circle")
            div(text="No problem cells")
        return
    groups: dict[str, list] = {}
    for c in s.problem_cells:
        key = "infinite" if c.issue == "above" and c.value >= INFINITE_VALUE_MM else c.issue
        groups.setdefault(key, []).append(c)
    with div("count-chips"):
        for key, label in _ISSUES.items():
            if groups.get(key):
                chip(f"{len(groups[key]):,} {label.lower()} ({_pct(len(groups[key]), s.total_cells)})",
                     "fail" if key == "below_min" else "")
    with div("groups"):
        for key, label in _ISSUES.items():
            cells = groups.get(key)
            if not cells:
                continue
            with ui.expansion(f"{label} — {len(cells):,} cells", value=key != "empty").classes("group w-full"):
                cell_table(cells, ["Row (mm)", "Col (°)", "Value (mm)", "Issue"], lambda c: [
                    (c.row_pos, ""), (c.col_pos, ""), (f"{c.value:.3f}" if c.value else "—", ""),
                    ("infinite" if c.issue == "above" and c.value >= INFINITE_VALUE_MM else c.issue, "muted"),
                ])


# ── Tab: Breakdown ───────────────────────────────────────────────────────────

def _breakdown(fa: FileAnalysis) -> None:
    s = fa.stats
    nom = fa.nominal_mm
    if not s or not s.has_nominal or nom <= 0:
        div("muted", text="Set a nominal wall to see the breakdown.")
        return
    levels = [
        ("Below 80% of nominal", s.cells_below_80, nom * .8),
        ("Below 60% of nominal", s.cells_below_60, nom * .6),
        ("Below 40% of nominal", s.cells_below_40, nom * .4),
    ]
    with div("count-chips"):
        for label, cells, _ in levels:
            chip(f"{len(cells):,} {label.lower()} ({_pct(len(cells), s.valid_cells)} of valid)",
                 "fail" if cells else "")
    with div("groups"):
        for label, cells, limit in levels:
            if not cells:
                continue
            with ui.expansion(f"{label}: {len(cells):,} cells (< {limit:.2f} mm)").classes("group w-full"):
                cell_table(cells, ["Row (mm)", "Col (°)", "Value (mm)", "% of nominal"], lambda c: [
                    (c.row_pos, ""), (c.col_pos, ""), (f"{c.value:.3f}", ""),
                    (f"{c.value / nom * 100:.1f}%", "c-fail"),
                ])


# ── Tab: Review history ──────────────────────────────────────────────────────

_ACTIONS = {"real": ("confirmed", "Real", "good"), "not_real": ("marked", "Not real", "fail"),
            "cleared": ("review cleared", "", "")}


def _history(fa: FileAnalysis) -> None:
    events = review_service.history(fa)
    if not events:
        div("muted", text="No cell of this file has been reviewed yet.")
        return
    gf = fa.grid_file
    rows = gf.row_labels if gf else []
    cols = gf.col_labels if gf else []
    with div("tl"):
        for ev in events[:200]:
            r, c = ev["row_idx"], ev["col_idx"]
            where = (f"Position {rows[r] if r < len(rows) else r} · "
                     f"column {cols[c] if c < len(cols) else c}")
            verb, label, kind = _ACTIONS.get(ev["action"], (ev["action"], "", ""))
            with div("tl-item", ev["action"]):
                span(where, "text-weight-medium")
                span(f" {verb} ")
                if label:
                    chip(label, kind)
                measured = ev.get("calc_thickness_mm")
                extra = f" · measured {measured:.2f} mm" if measured else ""
                span(f" · {ev['reviewer'] or 'unknown'} · {fmt_when(ev['at'])}{extra}", "muted")
        if len(events) > 200:
            div("muted", text=f"Showing the latest 200 of {len(events)} actions.")
