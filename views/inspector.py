# """Inspector view — toolbar, summary, file table."""

# from pathlib import Path
# import tempfile

# from nicegui import ui

# from ui_common import notify, badge, qcolor, sep, gap
# from models import FileAnalysis
# from core.presets import (
#     get_manufacturers, get_pipe_types, get_joint_types,
#     get_nominal, PIPE_TYPE_CODES,
# )
# from core.storage import (
#     rename_session, update_session_meta,
#     update_file, delete_files,
# )
# from export import export_to_excel, export_to_pdf


# def inspector_view(state, body_refresh):
#     from views.dialogs import show_upload_dialog, show_detail, show_presets_dialog

#     @ui.refreshable
#     def table_area():
#         _render_table(state, table_area)

#     # ── Row 1: Back + Session name + Mfr ─────────────────────────────
#     with ui.row().classes("w-full items-center"):
#         def _back():
#             state.view = "sessions"
#             body_refresh.refresh()
#         ui.button(icon="arrow_back", on_click=_back).props("flat dense round")

#         name_input = ui.input(
#             value=state.session_name or f"Session {state.session_id[:8]}",
#         ).props("dense borderless").style(
#             "font-size:1.1rem;font-weight:600;color:var(--c-primary);"
#             "min-width:200px;max-width:450px;flex:1"
#         )
#         def _save_name():
#             state.session_name = name_input.value
#             if state.session_id:
#                 rename_session(state.session_id, name_input.value)
#         name_input.on("blur", lambda _: _save_name())

#         ui.element("div").style("flex:1")

#         ui.label("Manufacturer").classes("toolbar-label")
#         mfr_sel = ui.select(
#             get_manufacturers(state.presets), value=state.manufacturer,
#         ).props("dense outlined").classes("tb-select")
#         def _mfr_change(e):
#             state.manufacturer = e.value
#             if state.session_id:
#                 update_session_meta(state.session_id, manufacturer=e.value)
#         mfr_sel.on_value_change(_mfr_change)

#     gap(8)

#     # ── Toolbar ──────────────────────────────────────────────────────
#     with ui.element("div").classes("toolbar-panel"):
#         with ui.row().classes("w-full items-center gap-2 flex-wrap"):
#             ui.button("Upload", icon="upload_file",
#                       on_click=lambda: show_upload_dialog(state, body_refresh)).props(
#                 "unelevated color=primary no-caps size=sm"
#             )

#             sep()

#             ui.label("Preset").classes("toolbar-label")
#             pt_sel = ui.select(get_pipe_types(), value="Main Tube").props("dense outlined").classes("tb-select")
#             jt_sel = ui.select(get_joint_types("Main Tube"), value="Slick").props("dense outlined").classes("tb-select-sm")
#             jt_sel.set_visibility(len(get_joint_types(pt_sel.value)) > 1)
#             def _pt_change(e):
#                 jts = get_joint_types(e.value)
#                 jt_sel.options = jts
#                 jt_sel.value = jts[0]
#                 jt_sel.set_visibility(len(jts) > 1)
#             pt_sel.on_value_change(_pt_change)

#             def _apply():
#                 targets = state.sel_files if state.sel_count > 0 else state.files
#                 if not targets: notify("No files", "warning"); return
#                 pt, jt = pt_sel.value, jt_sel.value
#                 nom = get_nominal(state.presets, state.manufacturer, pt, jt)
#                 for fa in targets:
#                     fa.pipe_type, fa.joint_type, fa.nominal_in = pt, jt, nom
#                     fa.manufacturer = state.manufacturer
#                     if fa.file_id:
#                         update_file(fa.file_id, pipe_type=pt, joint_type=jt,
#                                     nominal_in=nom, manufacturer=state.manufacturer)
#                     fa.ensure_grid()
#                     fa.recalculate_and_persist()
#                 table_area.refresh()
#                 notify(f"Applied to {len(targets)} files")
#             ui.button("Apply", icon="check", on_click=_apply).props(
#                 "unelevated color=primary no-caps size=sm"
#             ).tooltip("Apply to selected files (or all if none selected)")

#             sep()

#             ui.label("Bulk Min").classes("toolbar-label")
#             min_inp = ui.number(value=0, step=0.1, min=0).props("dense outlined").classes("tb-num")
#             def _set_min():
#                 targets = state.sel_files if state.sel_count > 0 else state.files
#                 if not targets: return
#                 val = min_inp.value or 0.0
#                 for fa in targets:
#                     fa.minimum_mm = val
#                     if fa.file_id:
#                         update_file(fa.file_id, minimum_mm=val)
#                     fa.ensure_grid()
#                     fa.recalculate_and_persist()
#                 table_area.refresh()
#                 notify(f"Min set to {val}mm for {len(targets)} files")
#             ui.button("Set", on_click=_set_min).props(
#                 "unelevated color=primary no-caps size=sm"
#             ).tooltip("Set min threshold for selected files (or all)")

#             ui.element("div").style("flex:1")

#             def _del_sel():
#                 if state.sel_count == 0: notify("Nothing selected", "warning"); return
#                 n = state.sel_count
#                 ids_to_del = [f.file_id for f in state.files if f.selected and f.file_id]
#                 state.files = [f for f in state.files if not f.selected]
#                 if ids_to_del:
#                     delete_files(ids_to_del)
#                 table_area.refresh()
#                 body_refresh.refresh()
#                 notify(f"Deleted {n} files")
#             ui.button("Delete", icon="delete", on_click=_del_sel).props(
#                 "flat color=red no-caps size=sm"
#             ).tooltip("Delete selected files")

#             sep()

#             def _exp_xl():
#                 if not state.files: notify("No files", "warning"); return
#                 data = [fa.to_export_dict() for fa in state.files]
#                 out = Path(tempfile.mkdtemp()) / "ndt_report.xlsx"
#                 export_to_excel(data, out)
#                 ui.download(str(out), "ndt_report.xlsx")
#             def _exp_pdf():
#                 if not state.files: notify("No files", "warning"); return
#                 data = [fa.to_export_dict() for fa in state.files]
#                 out = Path(tempfile.mkdtemp()) / "ndt_report.pdf"
#                 export_to_pdf(data, out)
#                 ui.download(str(out), "ndt_report.pdf")
#             ui.button("Excel", icon="table_chart", on_click=_exp_xl).props("outline no-caps size=sm")
#             ui.button("PDF", icon="picture_as_pdf", on_click=_exp_pdf).props("outline no-caps size=sm")

#             sep()

#             ui.button("Presets", icon="tune",
#                       on_click=lambda: show_presets_dialog(state)).props("outline no-caps size=sm")

#     gap(8)

#     # ── Table or empty state ─────────────────────────────────────────
#     if not state.files:
#         with ui.element("div").classes("card empty-state"):
#             ui.icon("upload_file", size="48px").style("color:var(--c-muted)")
#             gap(8)
#             ui.label("Upload CSV or Excel files to begin analysis").style(
#                 "font-size:.92rem;color:var(--c-muted)"
#             )
#     else:
#         n = len(state.files)
#         avg_q = sum((f.stats.quality_pct if f.stats else 0) for f in state.files) / n
#         good = sum(1 for f in state.files if f.stats and f.stats.status == "good")
#         warn = sum(1 for f in state.files if f.stats and f.stats.status == "warning")
#         fail_ = sum(1 for f in state.files if f.stats and f.stats.status == "fail")
#         sel_txt = f" · <b>{state.sel_count}</b> selected" if state.sel_count else ""
#         ui.html(
#             f'<div style="padding:4px 0;font-size:.82rem;color:var(--c-muted)">'
#             f'<b>{n}</b> files · '
#             f'Avg <b style="color:{qcolor(avg_q)}">{avg_q:.1f}%</b> · '
#             f'<span style="color:var(--c-good)">✓ {good}</span> · '
#             f'<span style="color:var(--c-warn)">⚠ {warn}</span> · '
#             f'<span style="color:var(--c-fail)">✗ {fail_}</span>'
#             f'{sel_txt}</div>'
#         )
#         table_area()


# # ═══════════════════════════════════════════════════════════════════════════════
# # File Table
# # ═══════════════════════════════════════════════════════════════════════════════

# _CS = "font-size:.72rem;text-align:center"

# _COLS = (
#     "30px 24px "
#     "minmax(60px,1fr) "
#     "36px 52px "
#     "52px 64px "
#     "50px 48px 44px 42px "
#     "38px "
#     "42px 42px "
#     "50px "
#     "28px"
# )
# _COL_GAP = "column-gap:4px;"
# _HDRS = [
#     ("Filename",  "filename"),
#     ("Type",      "pipe_type"),
#     ("Nom",       "nominal"),
#     ("Quality",   "quality"),
#     ("Status",    "status"),
#     ("Total",     "total"),
#     ("Valid",     "valid"),
#     ("Empty",     "empty"),
#     ("High",      "above"),
#     ("<Min",      "below_min"),
#     ("Min",       "min_val"),
#     ("Max",       "max_val"),
#     ("Thres",     "min_thres"),
# ]


# def _render_table(state, tbl_refresh):
#     from views.dialogs import show_detail

#     if not state.files:
#         return

#     files = state.sorted_files()

#     with ui.element("div").classes("card").style("padding:0;overflow:hidden"):

#         # ── Header ───────────────────────────────────────────────────
#         with ui.element("div").classes("tbl-header").style(
#             f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
#         ):
#             def _toggle_all(e):
#                 for f in state.files: f.selected = e.value
#                 tbl_refresh.refresh()
#             ui.checkbox(value=state.all_sel, on_change=_toggle_all).props("dark dense")
#             ui.label("#").style("font-size:.68rem;text-align:center;font-weight:600")

#             for label, cid in _HDRS:
#                 arrow = ""
#                 if state.sort_col == cid:
#                     arrow = " ▲" if state.sort_asc else " ▼"
#                 def _sort(c=cid):
#                     if state.sort_col == c: state.sort_asc = not state.sort_asc
#                     else: state.sort_col = c; state.sort_asc = True
#                     tbl_refresh.refresh()
#                 ui.label(f"{label}{arrow}").style(
#                     "font-size:.68rem;font-weight:600;cursor:pointer;text-align:center;"
#                     "user-select:none;white-space:nowrap"
#                 ).on("click", _sort)

#             ui.label("")

#         # ── Body rows ────────────────────────────────────────────────
#         for idx, fa in enumerate(files):
#             s = fa.stats
#             q = s.quality_pct if s else 0
#             status = s.status if s else "fail"
#             bg = "#eff6ff" if fa.selected else ("#f8fafc" if idx % 2 else "#fff")

#             with ui.element("div").style(
#                 f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
#                 f"align-items:center;padding:0 8px;min-height:32px;"
#                 f"border-bottom:1px solid var(--c-border);background:{bg}"
#             ):
#                 def _tog(f=fa):
#                     def cb(e): f.selected = e.value; tbl_refresh.refresh()
#                     return cb
#                 ui.checkbox(value=fa.selected, on_change=_tog(fa)).props("dense")
#                 ui.label(str(idx + 1)).style("font-size:.7rem;color:var(--c-muted);text-align:center")

#                 def _det(f=fa):
#                     def go(): show_detail(f, state)
#                     return go
#                 ui.label(fa.filename).style(
#                     "font-size:.74rem;font-weight:500;cursor:pointer;color:var(--c-accent);"
#                     "overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
#                 ).on("click", _det(fa))

#                 ui.label(PIPE_TYPE_CODES.get(fa.pipe_type, "?")).style(_CS)
#                 ui.label(f'{fa.nominal_in:.3f}"').style(_CS)
#                 ui.label(f"{q:.1f}%").style(
#                     f"font-size:.74rem;font-weight:700;text-align:center;color:{qcolor(q)}"
#                 )
#                 ui.html(badge(status)).style("text-align:center")

#                 for v in [s.total_cells if s else 0, s.valid_cells if s else 0,
#                           s.empty_or_zero if s else 0, s.above_threshold if s else 0]:
#                     ui.label(str(v)).style(_CS)

#                 bm = s.below_minimum if s else 0
#                 ui.label(str(bm)).style(
#                     _CS + (";color:var(--c-fail);font-weight:600" if bm > 0 else "")
#                 )

#                 for v in [s.min_value if s else None, s.max_value if s else None]:
#                     ui.label(f"{v:.1f}" if v is not None else "—").style(_CS)

#                 min_inp = ui.number(
#                     value=fa.minimum_mm if fa.minimum_mm > 0 else None,
#                     placeholder="—",
#                 ).props("dense borderless").style(
#                     "width:100%;font-size:.7rem;text-align:center"
#                 ).classes("inline-min")
#                 def _min_commit(f=fa, inp=min_inp):
#                     val = inp.value or 0.0
#                     if val == f.minimum_mm: return
#                     f.minimum_mm = val
#                     if f.file_id: update_file(f.file_id, minimum_mm=val)
#                     f.ensure_grid()
#                     f.recalculate_and_persist()
#                     tbl_refresh.refresh()
#                 min_inp.on("blur", lambda _, f=fa, inp=min_inp: _min_commit(f, inp))
#                 min_inp.on("keydown.enter", lambda _, f=fa, inp=min_inp: _min_commit(f, inp))

#                 ui.button(icon="visibility", on_click=_det(fa)).props(
#                     "flat dense round size=xs color=primary"
#                 )

#         # ── Footer ───────────────────────────────────────────────────
#         with ui.element("div").style(
#             "display:flex;align-items:center;gap:8px;padding:5px 10px;"
#             "background:#f8fafc;border-top:1px solid var(--c-border)"
#         ):
#             def _sa():
#                 for f in state.files: f.selected = True
#                 tbl_refresh.refresh()
#             def _sn():
#                 for f in state.files: f.selected = False
#                 tbl_refresh.refresh()
#             ui.button("All", on_click=_sa).props("flat dense size=sm no-caps")
#             ui.button("None", on_click=_sn).props("flat dense size=sm no-caps")
#             ui.label(f"{state.sel_count} of {len(state.files)} selected").style(
#                 "font-size:.74rem;color:var(--c-muted)"
#             )









"""Inspector view — toolbar, summary, file table."""

from pathlib import Path
import tempfile

from nicegui import ui

from ui_common import notify, badge, qcolor, sep, gap
from models import FileAnalysis
from core.presets import (
    get_manufacturers, get_pipe_types, get_joint_types,
    get_nominal, PIPE_TYPE_CODES,
)
from core.storage import (
    rename_session, update_session_meta,
    update_file, delete_files,
)
from export import export_to_excel, export_to_pdf


def inspector_view(state, body_refresh):
    from views.dialogs import show_upload_dialog, show_detail, show_presets_dialog

    @ui.refreshable
    def table_area():
        _render_table(state, table_area)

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
            state.session_name = name_input.value
            if state.session_id:
                rename_session(state.session_id, name_input.value)
        name_input.on("blur", lambda _: _save_name())

        ui.element("div").style("flex:1")

        ui.label("Model").classes("toolbar-label")
        mfr_sel = ui.select(
            get_manufacturers(state.presets), value=state.manufacturer,
        ).props("dense outlined").classes("tb-select")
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

            def _apply():
                targets = state.sel_files if state.sel_count > 0 else state.files
                if not targets: notify("No files", "warning"); return
                pt, jt = pt_sel.value, jt_sel.value
                nom = get_nominal(state.presets, state.manufacturer, pt, jt)
                for fa in targets:
                    fa.pipe_type, fa.joint_type, fa.nominal_in = pt, jt, nom
                    fa.manufacturer = state.manufacturer
                    if fa.file_id:
                        update_file(fa.file_id, pipe_type=pt, joint_type=jt,
                                    nominal_in=nom, manufacturer=state.manufacturer)
                    fa.ensure_grid()
                    fa.recalculate_and_persist()
                table_area.refresh()
                notify(f"Applied to {len(targets)} files")
            ui.button("Apply", icon="check", on_click=_apply).props(
                "unelevated color=primary no-caps size=sm"
            ).tooltip("Apply to selected files (or all if none selected)")

            sep()

            ui.label("Bulk Min").classes("toolbar-label")
            min_inp = ui.number(value=0, step=0.1, min=0).props("dense outlined").classes("tb-num")
            def _set_min():
                targets = state.sel_files if state.sel_count > 0 else state.files
                if not targets: return
                val = min_inp.value or 0.0
                for fa in targets:
                    fa.minimum_mm = val
                    if fa.file_id:
                        update_file(fa.file_id, minimum_mm=val)
                    fa.ensure_grid()
                    fa.recalculate_and_persist()
                table_area.refresh()
                notify(f"Min set to {val}mm for {len(targets)} files")
            ui.button("Set", on_click=_set_min).props(
                "unelevated color=primary no-caps size=sm"
            ).tooltip("Set min threshold for selected files (or all)")

            ui.element("div").style("flex:1")

            def _del_sel():
                if state.sel_count == 0: notify("Nothing selected", "warning"); return
                n = state.sel_count
                ids_to_del = [f.file_id for f in state.files if f.selected and f.file_id]
                state.files = [f for f in state.files if not f.selected]
                if ids_to_del:
                    delete_files(ids_to_del)
                table_area.refresh()
                body_refresh.refresh()
                notify(f"Deleted {n} files")
            ui.button("Delete", icon="delete", on_click=_del_sel).props(
                "flat color=red no-caps size=sm"
            ).tooltip("Delete selected files")

            sep()

            # def _exp_xl():
            #     if not state.files: notify("No files", "warning"); return
            #     data = [fa.to_export_dict() for fa in state.files]
            def _exp_xl():
                if not state.files: notify("No files", "warning"); return
                with ui.dialog() as dlg, ui.card().style("padding:20px;min-width:340px"):
                    ui.label("Excel Export").style("font-size:1.1rem;font-weight:600;color:var(--c-primary)")
                    gap(6)
                    opt = ui.radio(
                        {
                            "none": "Summary only (fast)",
                            "below_min": "Include cells below minimum threshold",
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
                            notify("Generating Excel…", "info")
                            import asyncio
                            from core import calculate_cleanliness
                            for fa in state.files:
                                fa.ensure_grid()
                            def _build():
                                if include_cells:
                                    for fa in state.files:
                                        if fa.grid_file and (not fa.stats or not fa.stats.problem_cells):
                                            nm = fa.nominal_in * 25.4
                                            mm = fa.minimum_mm if fa.minimum_mm > 0 else None
                                            fa.stats = calculate_cleanliness(
                                                fa.grid_file.grid_data, nm, mm,
                                                fa.grid_file.row_labels, fa.grid_file.col_labels,
                                            )
                                data = [fa.to_export_dict(
                                    include_cells=include_cells,
                                    cell_filter=choice if include_cells else None,
                                ) for fa in state.files]
                                safe = "".join(c for c in (state.session_name or "ndt_report") if c not in r'\/:*?"<>|')[:80]
                                out = Path(tempfile.mkdtemp()) / f"{safe}.xlsx"
                                export_to_excel(data, out, session_name=state.session_name)
                                return out
                            out = await asyncio.to_thread(_build)
                            ui.download(str(out), out.name)
                        ui.button("Export", on_click=_go).props("unelevated color=primary no-caps")
                dlg.open()

            def _exp_pdf():
                if not state.files: notify("No files", "warning"); return
                data = [fa.to_export_dict() for fa in state.files]
                safe = "".join(c for c in (state.session_name or "ndt_report") if c not in r'\/:*?"<>|')[:80]
                out = Path(tempfile.mkdtemp()) / f"{safe}.pdf"
                export_to_pdf(data, out, session_name=state.session_name)
                ui.download(str(out), out.name)
            ui.button("Excel", icon="table_chart", on_click=_exp_xl).props("outline no-caps size=sm")
            ui.button("PDF", icon="picture_as_pdf", on_click=_exp_pdf).props("outline no-caps size=sm")

            sep()

            ui.button("Presets", icon="tune",
                      on_click=lambda: show_presets_dialog(state)).props("outline no-caps size=sm")

    gap(8)

    # ── Table or empty state ─────────────────────────────────────────
    if not state.files:
        with ui.element("div").classes("card empty-state"):
            ui.icon("upload_file", size="60px").style("color:var(--c-muted)")
            gap(8)
            ui.label("Upload CSV or Excel files to begin analysis").style(
                "font-size:1.15rem;color:var(--c-muted)"
            )
    else:
        n = len(state.files)
        avg_q = sum((f.stats.quality_pct if f.stats else 0) for f in state.files) / n
        good = sum(1 for f in state.files if f.stats and f.stats.status == "good")
        warn = sum(1 for f in state.files if f.stats and f.stats.status == "warning")
        fail_ = sum(1 for f in state.files if f.stats and f.stats.status == "fail")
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
        table_area()


# ═══════════════════════════════════════════════════════════════════════════════
# File Table
# ═══════════════════════════════════════════════════════════════════════════════

_CS = "font-size:1.03rem;text-align:center"
_CS_SM = "font-size:.82rem;color:var(--c-muted);text-align:center"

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


def _val_pct_html(val, total, color=""):
    """Render a value with small percentage underneath."""
    pct = f"{val / total * 100:.1f}%" if total else "0%"
    clr = f"color:{color};" if color else ""
    return (
        f'<div style="text-align:center;line-height:1.2">'
        f'<div style="font-size:1.03rem;font-weight:500;{clr}">{val:,}</div>'
        f'<div style="font-size:.75rem;color:var(--c-muted)">{pct}</div>'
        f'</div>'
    )


def _render_table(state, tbl_refresh):
    from views.dialogs import show_detail

    if not state.files:
        return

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
            s = fa.stats
            q = s.quality_pct if s else 0
            status = s.status if s else "fail"
            bg = "#eff6ff" if fa.selected else ("#f8fafc" if idx % 2 else "#fff")

            with ui.element("div").style(
                f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
                f"align-items:center;padding:2px 10px;min-height:50px;"
                f"border-bottom:1px solid var(--c-border);background:{bg}"
            ):
                def _tog(f=fa):
                    def cb(e): f.selected = e.value; tbl_refresh.refresh()
                    return cb
                ui.checkbox(value=fa.selected, on_change=_tog(fa)).props("dense")
                ui.label(str(idx + 1)).style("font-size:.9rem;color:var(--c-muted);text-align:center")

                def _det(f=fa):
                    # def go(): show_detail(f, state)
                    def go(): show_detail(f, state, on_close=tbl_refresh.refresh)
                    return go
                ui.label(fa.filename).style(
                    "font-size:.95rem;font-weight:500;cursor:pointer;color:var(--c-accent);"
                    "overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
                ).on("click", _det(fa))

                ui.label(PIPE_TYPE_CODES.get(fa.pipe_type, "?")).style(_CS)
                ui.label(f'{fa.nominal_in:.3f}"').style(_CS)
                ui.label(f"{q:.1f}%").style(
                    f"font-size:1.03rem;font-weight:700;text-align:center;color:{qcolor(q)}"
                )
                ui.html(badge(status)).style("text-align:center")

                tot = s.total_cells if s else 0
                ui.label(f"{tot:,}").style(_CS)

                # Valid, Empty, High, <Min — with percentages
                valid = s.valid_cells if s else 0
                ui.html(_val_pct_html(valid, tot))
                empty = s.empty_or_zero if s else 0
                ui.html(_val_pct_html(empty, tot))
                above = s.above_threshold if s else 0
                ui.html(_val_pct_html(above, tot))

                bm = s.below_minimum if s else 0
                ui.html(_val_pct_html(bm, tot, "var(--c-fail)" if bm > 0 else ""))

                for v in [s.min_value if s else None, s.max_value if s else None]:
                    ui.label(f"{v:.1f}" if v is not None else "—").style(_CS)

                min_inp = ui.number(
                    value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                    placeholder="—",
                ).props("dense borderless").style(
                    "width:100%;font-size:.88rem;text-align:center"
                ).classes("inline-min")
                def _min_commit(f=fa, inp=min_inp):
                    val = inp.value or 0.0
                    if val == f.minimum_mm: return
                    f.minimum_mm = val
                    if f.file_id: update_file(f.file_id, minimum_mm=val)
                    f.ensure_grid()
                    f.recalculate_and_persist()
                    tbl_refresh.refresh()
                min_inp.on("blur", lambda _, f=fa, inp=min_inp: _min_commit(f, inp))
                min_inp.on("keydown.enter", lambda _, f=fa, inp=min_inp: _min_commit(f, inp))

                ui.button(icon="visibility", on_click=_det(fa)).props(
                    "flat dense round size=sm color=primary"
                )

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