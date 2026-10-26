"""Inspector view — toolbar, summary, file table."""

import asyncio
import logging
import shutil
import tempfile
from pathlib import Path

from nicegui import ui

from ui_common import new_dialog, notify, badge, qcolor, sep, gap, safe_filename
from core.presets import (
    manufacturer_options, get_pipe_types, get_joint_types,
    get_nominal, PIPE_TYPE_CODES,
)
from core.storage import (
    rename_session, update_session_meta,
    update_file, delete_files, current_user,
)
from export import export_to_excel, export_to_pdf

log = logging.getLogger(__name__)


async def _busy(button, work, *args):
    """Run blocking ``work`` in a thread while ``button`` shows a spinner."""
    button.props("loading")
    try:
        return await asyncio.to_thread(work, *args)
    finally:
        button.props(remove="loading")


async def _exclusive(state, button, work) -> bool:
    """Like _busy, but only one file-changing operation runs at a time, so two
    of them can never interleave their writes. False if one was running."""
    if state.busy:
        notify("Please wait until the current change has finished", "warning")
        return False
    state.busy = True
    try:
        await _busy(button, work)
        return True
    finally:
        state.busy = False


def _build_report(builder, data, session_name, suffix):
    """Write a report to a temp file and return (bytes, download name)."""
    name = safe_filename(session_name or "ndt_report", default="ndt_report") + suffix
    tmp = Path(tempfile.mkdtemp(prefix="ndt_export_"))
    try:
        out = tmp / name
        builder(data, out, session_name=session_name, generated_by=current_user())
        return out.read_bytes(), name
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def inspector_view(state, body_refresh):
    from views.dialogs import show_upload_dialog, show_presets_dialog

    @ui.refreshable
    def content_area():
        _render_content(state, content_area)

    # ── Row 1: Back + Session name + Mfr ─────────────────────────────
    with ui.row().classes("w-full items-center"):
        def _back():
            state.view = "sessions"
            body_refresh.refresh()
        ui.button(icon="arrow_back", on_click=_back).props("flat dense round")

        name_input = ui.input(
            value=state.session_name or f"Session {state.session_id[:8]}",
        ).props("dense borderless").style(
            "font-size:1.38rem;font-weight:600;color:var(--c-primary);"
            "min-width:200px;max-width:450px;flex:1"
        )
        def _save_name():
            new_name = (name_input.value or "").strip()
            if not new_name:
                name_input.value = state.session_name
                return
            # Only a real change counts: renaming bumps the session's
            # "last updated" time, which orders the sessions list.
            if new_name != state.session_name and state.session_id:
                state.session_name = new_name
                rename_session(state.session_id, new_name)
        name_input.on("blur", lambda _: _save_name())
        name_input.on("keydown.enter", lambda _: _save_name())

        ui.element("div").style("flex:1")

        ui.label("Model").classes("toolbar-label")
        mfr_sel = ui.select(
            manufacturer_options(state.presets, state.manufacturer), value=state.manufacturer,
        ).props("dense outlined").classes("tb-select")
        if state.manufacturer not in state.presets:
            notify(f'Model "{state.manufacturer}" is no longer in Presets. '
                   "Pick another model or add it back before applying presets.", "warning")
        def _mfr_change(e):
            state.manufacturer = e.value
            if state.session_id:
                update_session_meta(state.session_id, manufacturer=e.value)
        mfr_sel.on_value_change(_mfr_change)

    gap(8)

    # ── Toolbar ──────────────────────────────────────────────────────
    with ui.element("div").classes("toolbar-panel"):
        with ui.row().classes("w-full items-center gap-2 flex-wrap"):
            ui.button("Upload", icon="upload_file",
                      on_click=lambda: show_upload_dialog(state, body_refresh)).props(
                "unelevated color=primary no-caps size=sm"
            )

            sep()

            ui.label("Preset").classes("toolbar-label")
            pt_sel = ui.select(get_pipe_types(), value="Main Tube").props("dense outlined").classes("tb-select")
            jt_sel = ui.select(get_joint_types("Main Tube"), value="Slick").props("dense outlined").classes("tb-select-sm")
            jt_sel.set_visibility(len(get_joint_types(pt_sel.value)) > 1)
            def _pt_change(e):
                jts = get_joint_types(e.value)
                jt_sel.options = jts
                jt_sel.value = jts[0]
                jt_sel.set_visibility(len(jts) > 1)
            pt_sel.on_value_change(_pt_change)

            async def _apply():
                # A copy: switching session clears and refills state.files,
                # and the worker must keep to the files the user chose.
                targets = list(state.sel_files if state.sel_count > 0 else state.files)
                if not targets: notify("No files", "warning"); return
                if state.manufacturer not in state.presets:
                    notify(f'Model "{state.manufacturer}" has no presets; pick a model first',
                           "warning")
                    return
                pt, jt, mfr = pt_sel.value, jt_sel.value, state.manufacturer
                nom = get_nominal(state.presets, mfr, pt, jt)
                def _work():
                    for fa in targets:
                        fa.pipe_type, fa.joint_type, fa.nominal_in = pt, jt, nom
                        fa.manufacturer = mfr
                        if fa.file_id:
                            update_file(fa.file_id, pipe_type=pt, joint_type=jt,
                                        nominal_in=nom, manufacturer=mfr)
                        fa.ensure_grid()
                        fa.recalculate_and_persist()
                sid = state.session_id
                try:
                    if await _exclusive(state, apply_btn, _work):
                        notify(f"Applied to {len(targets)} files")
                except Exception as ex:
                    log.exception("Apply preset failed")
                    notify(f"Apply failed: {ex}", "negative")
                if state.session_id == sid:
                    content_area.refresh()
            apply_btn = ui.button("Apply", icon="check", on_click=_apply).props(
                "unelevated color=primary no-caps size=sm"
            ).tooltip("Apply to selected files (or all if none selected)")

            sep()

            ui.label("Bulk Min").classes("toolbar-label")
            min_inp = ui.number(value=0, step=0.1, min=0).props("dense outlined").classes("tb-num")
            async def _set_min():
                targets = list(state.sel_files if state.sel_count > 0 else state.files)
                if not targets: notify("No files", "warning"); return
                if min_inp.value is None:
                    notify("Enter a minimum first (0 removes it)", "warning"); return
                val = min_inp.value
                def _work():
                    for fa in targets:
                        fa.minimum_mm = val
                        if fa.file_id:
                            update_file(fa.file_id, minimum_mm=val)
                        fa.ensure_grid()
                        fa.recalculate_and_persist()
                sid = state.session_id
                try:
                    if await _exclusive(state, set_btn, _work):
                        notify(f"Min set to {val}mm for {len(targets)} files")
                except Exception as ex:
                    log.exception("Bulk min failed")
                    notify(f"Setting minimum failed: {ex}", "negative")
                if state.session_id == sid:
                    content_area.refresh()
            set_btn = ui.button("Set", on_click=_set_min).props(
                "unelevated color=primary no-caps size=sm"
            ).tooltip("Set min threshold for selected files (or all)")

            ui.element("div").style("flex:1")

            def _del_sel():
                n = state.sel_count
                if n == 0: notify("Nothing selected", "warning"); return
                with new_dialog(state.dialog_host) as cd, ui.card().style("padding:24px;min-width:340px"):
                    ui.label("Delete Files").style("font-size:1.25rem;font-weight:600;color:var(--c-text)")
                    ui.label(f"Permanently delete {n} selected file{'s' if n != 1 else ''} "
                             "and their reviews?").style(
                        "font-size:.95rem;color:var(--c-muted);margin:8px 0 16px")
                    with ui.row().classes("w-full justify-end gap-2"):
                        ui.button("Cancel", on_click=cd.close).props("flat dense no-caps")
                        def _do_del():
                            ids_to_del = [f.file_id for f in state.files if f.selected and f.file_id]
                            state.files = [f for f in state.files if not f.selected]
                            if ids_to_del:
                                delete_files(ids_to_del)
                            cd.close()
                            body_refresh.refresh()
                            notify(f"Deleted {n} files")
                        ui.button("Delete", icon="delete", on_click=_do_del).props(
                            "flat dense color=red no-caps")
                cd.open()
            ui.button("Delete", icon="delete", on_click=_del_sel).props(
                "flat color=red no-caps size=sm"
            ).tooltip("Delete selected files")

            sep()

            def _exp_xl():
                if not state.files: notify("No files", "warning"); return
                with new_dialog(state.dialog_host) as dlg, ui.card().style("padding:20px;min-width:340px"):
                    ui.label("Excel Export").style("font-size:1.1rem;font-weight:600;color:var(--c-primary)")
                    gap(6)
                    opt = ui.radio(
                        {
                            "none": "Summary only (fast)",
                            "below_min": "Include cells below minimum threshold (with review status)",
                            "all": "Include all problematic cells (slow for large files)",
                        },
                        value="none",
                    ).style("font-size:.93rem")
                    gap(10)
                    with ui.row().classes("w-full justify-end gap-2"):
                        ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                        async def _go():
                            dlg.close()
                            choice = opt.value
                            include_cells = choice != "none"
                            # Snapshot: same order as the table, and a rename or
                            # session switch during the export changes nothing
                            files = state.sorted_files()
                            session_name = state.session_name
                            notify("Generating Excel…", "info")
                            def _build():
                                data = []
                                for fa in files:
                                    # Detailed stats go into this export only, so a
                                    # concurrent edit cannot swap them mid-export
                                    stats = fa.stats
                                    if include_cells and not (stats and stats.detailed):
                                        stats = fa.compute_stats(detailed=True)
                                    data.append(fa.to_export_dict(
                                        include_cells=include_cells,
                                        cell_filter=choice if include_cells else None,
                                        stats=stats,
                                    ))
                                return _build_report(export_to_excel, data, session_name, ".xlsx")
                            try:
                                content, name = await _busy(xl_btn, _build)
                            except Exception as ex:
                                log.exception("Excel export failed")
                                notify(f"Excel export failed: {ex}", "negative")
                                return
                            ui.download(content, name)
                        ui.button("Export", on_click=_go).props("unelevated color=primary no-caps")
                dlg.open()

            async def _exp_pdf():
                if not state.files: notify("No files", "warning"); return
                data = [fa.to_export_dict() for fa in state.sorted_files()]
                try:
                    content, name = await _busy(
                        pdf_btn, _build_report, export_to_pdf, data, state.session_name, ".pdf")
                except Exception as ex:
                    log.exception("PDF export failed")
                    notify(f"PDF export failed: {ex}", "negative")
                    return
                ui.download(content, name)
            xl_btn = ui.button("Excel", icon="table_chart", on_click=_exp_xl).props("outline no-caps size=sm")
            pdf_btn = ui.button("PDF", icon="picture_as_pdf", on_click=_exp_pdf).props("outline no-caps size=sm")

            sep()

            ui.button("Presets", icon="tune",
                      on_click=lambda: show_presets_dialog(state, on_close=body_refresh.refresh)).props("outline no-caps size=sm")

    gap(8)

    content_area()


def _render_content(state, content_refresh):
    """Summary line + file table.

    The whole area refreshes for sorting, selection and closing the detail
    dialog; an inline minimum edit refreshes only its own row and the
    summary, so a value being typed in another row is not thrown away.
    """
    if not state.files:
        with ui.element("div").classes("card empty-state"):
            ui.icon("upload_file", size="60px").style("color:var(--c-muted)")
            gap(8)
            ui.label("Upload CSV or Excel files to begin analysis").style(
                "font-size:1.15rem;color:var(--c-muted)"
            )
        return

    @ui.refreshable
    def summary():
        n = len(state.files)
        if not n:
            return
        avg_q = sum((f.stats.quality_pct if f.stats else 0) for f in state.files) / n
        good = sum(1 for f in state.files if f.stats and f.stats.status == "good")
        warn = sum(1 for f in state.files if f.stats and f.stats.status == "warning")
        fail_ = n - good - warn
        sel_txt = f" · <b>{state.sel_count}</b> selected" if state.sel_count else ""
        ui.html(
            f'<div style="padding:5px 0;font-size:1.03rem;color:var(--c-muted)">'
            f'<b>{n}</b> files · '
            f'Avg <b style="color:{qcolor(avg_q)}">{avg_q:.1f}%</b> · '
            f'<span style="color:var(--c-good)">✓ {good}</span> · '
            f'<span style="color:var(--c-warn)">⚠ {warn}</span> · '
            f'<span style="color:var(--c-fail)">✗ {fail_}</span>'
            f'{sel_txt}</div>'
        )

    summary()
    _render_table(state, content_refresh, summary)


# ═══════════════════════════════════════════════════════════════════════════════
# File Table
# ═══════════════════════════════════════════════════════════════════════════════

_CS = "font-size:1.03rem;text-align:center"

_COLS = (
    "36px 30px "
    "minmax(75px,1fr) "
    "44px 64px "
    "64px 78px "
    "64px "
    "82px 72px 72px "
    "72px "
    "52px 52px "
    "62px "
    "34px"
)
_COL_GAP = "column-gap:5px;"
_HDRS = [
    ("Filename",  "filename"),
    ("Type",      "pipe_type"),
    ("Nom",       "nominal"),
    ("Quality",   "quality"),
    ("Status",    "status"),
    ("Total",     "total"),
    ("Valid",     "valid"),
    ("Empty",     "empty"),
    ("High",      "above"),
    ("<Min",      "below_min"),
    ("Min",       "min_val"),
    ("Max",       "max_val"),
    ("Thres",     "min_thres"),
]


def _val_pct_html(val, total, color="", note=""):
    """Render a value with small percentage underneath."""
    pct = f"{val / total * 100:.1f}%" if total else "0%"
    clr = f"color:{color};" if color else ""
    return (
        f'<div style="text-align:center;line-height:1.2">'
        f'<div style="font-size:1.03rem;font-weight:500;{clr}">{val:,}</div>'
        f'<div style="font-size:.75rem;color:var(--c-muted)">{pct}{note}</div>'
        f'</div>'
    )


def _render_table(state, tbl_refresh, summary):
    from views.dialogs import show_detail

    files = state.sorted_files()

    with ui.element("div").classes("card").style("padding:0;overflow:hidden"):

        # ── Header ───────────────────────────────────────────────────
        with ui.element("div").classes("tbl-header").style(
            f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
        ):
            def _toggle_all(e):
                for f in state.files: f.selected = e.value
                tbl_refresh.refresh()
            ui.checkbox(value=state.all_sel, on_change=_toggle_all).props("dark dense")
            ui.label("#").style("font-size:.9rem;text-align:center;font-weight:600")

            for label, cid in _HDRS:
                arrow = ""
                if state.sort_col == cid:
                    arrow = " ▲" if state.sort_asc else " ▼"
                def _sort(c=cid):
                    if state.sort_col == c: state.sort_asc = not state.sort_asc
                    else: state.sort_col = c; state.sort_asc = True
                    tbl_refresh.refresh()
                ui.label(f"{label}{arrow}").style(
                    "font-size:.9rem;font-weight:600;cursor:pointer;text-align:center;"
                    "user-select:none;white-space:nowrap"
                ).on("click", _sort)

            ui.label("")

        # ── Body rows ────────────────────────────────────────────────
        for idx, fa in enumerate(files):
            _render_row(state, fa, idx, tbl_refresh, summary, show_detail)

        # ── Footer ───────────────────────────────────────────────────
        with ui.element("div").style(
            "display:flex;align-items:center;gap:10px;padding:6px 12px;"
            "background:#f8fafc;border-top:1px solid var(--c-border)"
        ):
            def _sa():
                for f in state.files: f.selected = True
                tbl_refresh.refresh()
            def _sn():
                for f in state.files: f.selected = False
                tbl_refresh.refresh()
            ui.button("All", on_click=_sa).props("flat dense size=sm no-caps")
            ui.button("None", on_click=_sn).props("flat dense size=sm no-caps")
            ui.label(f"{state.sel_count} of {len(state.files)} selected").style(
                "font-size:.93rem;color:var(--c-muted)"
            )


def _render_row(state, fa, idx, tbl_refresh, summary, show_detail):
    async def _open_detail():
        await show_detail(fa, state, on_close=tbl_refresh.refresh)

    @ui.refreshable
    def row():
        s = fa.stats
        q = s.quality_pct if s else 0
        status = s.status if s else "fail"
        bg = "#eff6ff" if fa.selected else ("#f8fafc" if idx % 2 else "#fff")

        with ui.element("div").style(
            f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
            f"align-items:center;padding:2px 10px;min-height:50px;"
            f"border-bottom:1px solid var(--c-border);background:{bg}"
        ):
            def _toggle(e):
                fa.selected = e.value
                tbl_refresh.refresh()
            ui.checkbox(value=fa.selected, on_change=_toggle).props("dense")
            ui.label(str(idx + 1)).style("font-size:.9rem;color:var(--c-muted);text-align:center")

            ui.label(fa.filename).style(
                "font-size:.95rem;font-weight:500;cursor:pointer;color:var(--c-accent);"
                "overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
            ).on("click", _open_detail)

            ui.label(PIPE_TYPE_CODES.get(fa.pipe_type, "?")).style(_CS)
            ui.label(f'{fa.nominal_in:.3f}"').style(_CS)
            ui.label(f"{q:.1f}%").style(
                f"font-size:1.03rem;font-weight:700;text-align:center;color:{qcolor(q)}"
            )
            ui.html(badge(status)).style("text-align:center")

            tot = s.total_cells if s else 0
            ui.label(f"{tot:,}").style(_CS)

            # Valid, Empty, High, <Min — with percentages
            ui.html(_val_pct_html(s.valid_cells if s else 0, tot))
            ui.html(_val_pct_html(s.empty_or_zero if s else 0, tot))
            ui.html(_val_pct_html(s.above_threshold if s else 0, tot))

            bm = s.below_minimum if s else 0
            real = s.below_min_real if s else 0
            ui.html(_val_pct_html(
                bm, tot, "var(--c-fail)" if bm > 0 else "",
                f' · {real} real' if real else "",
            ))

            for v in [s.min_value if s else None, s.max_value if s else None]:
                ui.label(f"{v:.1f}" if v is not None else "—").style(_CS)

            min_inp = ui.number(
                value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                placeholder="—",
            ).props("dense borderless").style(
                "width:100%;font-size:.88rem;text-align:center"
            ).classes("inline-min")

            async def _min_commit():
                val = min_inp.value or 0.0
                if val == fa.minimum_mm:
                    return
                if state.busy:
                    min_inp.value = fa.minimum_mm if fa.minimum_mm > 0 else None
                    notify("Please wait until the current change has finished", "warning")
                    return
                state.busy = True
                fa.minimum_mm = val
                def _work():
                    if fa.file_id:
                        update_file(fa.file_id, minimum_mm=val)
                    fa.ensure_grid()
                    fa.recalculate_and_persist()
                try:
                    await asyncio.to_thread(_work)
                finally:
                    state.busy = False
                if not min_inp.is_deleted:   # the view may have changed meanwhile
                    row.refresh()
                    summary.refresh()
            min_inp.on("blur", lambda _: _min_commit())
            min_inp.on("keydown.enter", lambda _: _min_commit())

            ui.button(icon="visibility", on_click=_open_detail).props(
                "flat dense round size=sm color=primary"
            )

    row()
