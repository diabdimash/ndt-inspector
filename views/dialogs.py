"""Dialog views — upload, file detail, presets management."""

import asyncio
import hashlib
import html
import logging
import sqlite3

from nicegui import events, ui

from core import calculate_stats_fast, parse_file_bytes
from core.ascan import AScanLookupError, find_ascan_for_cell, get_index
from core.cleanliness import INFINITE_VALUE_MM, MM_PER_INCH
from core.presets import (
    BUILT_IN_MANUFACTURERS,
    PIPE_TYPE_CODES,
    add_manufacturer,
    delete_manufacturer,
    detect_joint_type,
    detect_pipe_type,
    get_joint_types,
    get_nominal,
    get_pipe_types,
    save_presets,
)
from core.storage import add_file, get_cell_reviews, manufacturer_usage, update_ascan_path, update_file
from models import FileAnalysis, stats_to_dict
from ui_common import clean_path, gap, new_dialog, notify, pick_file, pick_folder, qcolor, sep
from views.ascan_viewer import export_svgs_to_folder, show_ascan_viewer

log = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# Upload Dialog
# ═══════════════════════════════════════════════════════════════════════════════

def show_upload_dialog(state, body_refresh):
    upload_log: list[list[str]] = []

    with new_dialog(state.dialog_host, persistent=True) as dlg, ui.card().style(
        "width:700px;max-width:95vw;padding:25px"
    ):
        ui.label("Upload Files").style("font-size:1.25rem;font-weight:600;color:var(--c-text)")
        ui.label("Select CSV or Excel (.xlsx) files. Files are auto-processed on upload.").style(
            "font-size:1.03rem;color:var(--c-muted);margin-bottom:15px"
        )

        @ui.refreshable
        def log_area():
            if upload_log:
                with ui.element("div").style(
                    "max-height:425px;overflow-y:auto;border:1px solid var(--c-border);"
                    "border-radius:8px;padding:10px 15px;margin-top:12px;width:100%"
                ):
                    for fname, status, msg in upload_log:
                        if status == "ok":
                            icon, color = "check_circle", "var(--c-good)"
                        elif status == "error":
                            icon, color = "error", "var(--c-fail)"
                        else:
                            icon, color = "hourglass_empty", "var(--c-muted)"
                        with ui.element("div").style(
                            "display:flex;align-items:center;gap:10px;width:100%;"
                            "padding:5px 0;border-bottom:1px solid #f0f0f0"
                        ):
                            ui.icon(icon).style(f"font-size:20px;color:{color};flex-shrink:0")
                            ui.label(fname).style(
                                "font-size:1rem;flex:1;overflow:hidden;"
                                "text-overflow:ellipsis;white-space:nowrap"
                            )
                            ui.label(msg).style(
                                f"font-size:.94rem;color:{color};flex-shrink:0;"
                                "min-width:75px;text-align:right"
                            )

                ok_count = sum(1 for _, s, _ in upload_log if s == "ok")
                err_count = sum(1 for _, s, _ in upload_log if s == "error")
                pending = sum(1 for _, s, _ in upload_log if s == "pending")
                summary = f"{ok_count} loaded"
                if err_count:
                    summary += f", {err_count} errors"
                if pending:
                    summary += f", {pending} processing…"
                ui.label(summary).style("font-size:.98rem;color:var(--c-muted);margin-top:8px")
            _update_done()

        transfer = {"active": False}   # files still travelling from the browser

        def _update_done():
            busy = transfer["active"] or any(s == "pending" for _, s, _ in upload_log)
            if "btn" in done:
                done["btn"].set_enabled(not busy)
                done["btn"].text = "Please wait…" if busy else "Done"

        done = {}

        def _process(fname, content, session_id, manufacturer, presets):
            """Parse, score and store one upload (runs in a worker thread)."""
            gf = parse_file_bytes(fname, content)
            if not gf.is_valid:
                return None, gf.error or "Parse error"
            pt = detect_pipe_type(fname) or "Main Tube"
            jt = detect_joint_type(fname) if pt == "Main Tube" else None
            jt = jt or get_joint_types(pt)[0]
            nom = get_nominal(presets, manufacturer, pt, jt)
            stats = calculate_stats_fast(gf.grid_data, nom * MM_PER_INCH, None)
            sha256 = hashlib.sha256(content).hexdigest()
            fid = add_file(
                session_id, fname, gf.grid_data,
                gf.row_labels, gf.col_labels, gf.rows, gf.cols,
                gf.file_size_kb, manufacturer=manufacturer,
                pipe_type=pt, joint_type=jt, nominal_in=nom,
                stats=stats_to_dict(stats), file_sha256=sha256,
            )
            return FileAnalysis(
                filename=fname, grid_file=gf,
                manufacturer=manufacturer,
                pipe_type=pt, joint_type=jt, nominal_in=nom,
                file_sha256=sha256, file_id=fid, stats=stats,
            ), None

        async def _on_upload(e: events.UploadEventArguments):
            fname = e.file.name
            entry = [fname, "pending", "processing…"]
            upload_log.append(entry)
            log_area.refresh()
            sid = state.session_id
            try:
                content = await e.file.read()
                fa, err = await asyncio.to_thread(
                    _process, fname, content, sid, state.manufacturer, state.presets,
                )
                if fa is None:
                    entry[1:] = ["error", err]
                else:
                    # Saved to its own session either way; only show it if
                    # that session is still the one open.
                    if state.session_id == sid:
                        state.files.append(fa)
                    entry[1:] = ["ok", f"{fa.grid_file.rows}×{fa.grid_file.cols}"]
            except sqlite3.IntegrityError:
                entry[1:] = ["error", "This session no longer exists"]
            except Exception as ex:
                log.exception("Upload of %s failed", fname)
                entry[1:] = ["error", str(ex)[:60]]
            log_area.refresh()

        def _transfer(active):
            transfer["active"] = active
            _update_done()

        uploader = ui.upload(
            on_upload=_on_upload, auto_upload=True, multiple=True,
        ).props(
            'accept=".csv,.xlsx" color=primary label="Choose Files" flat'
        ).style("width:100%").classes("upload-dlg-widget")
        uploader.on("start", lambda: _transfer(True))
        uploader.on("finish", lambda: _transfer(False))

        log_area()
        gap(15)

        with ui.row().classes("w-full justify-end"):
            def _close():
                dlg.close()
                if upload_log:
                    ok_count = sum(1 for _, s, _ in upload_log if s == "ok")
                    err_count = sum(1 for _, s, _ in upload_log if s == "error")
                    msg = f"Added {ok_count} files"
                    if err_count: msg += f", {err_count} errors"
                    notify(msg, "positive" if err_count == 0 else "warning")
                body_refresh.refresh()
            # Disabled while files are uploading or processing, so none are lost
            done["btn"] = ui.button("Done", on_click=_close).props(
                "unelevated color=primary no-caps"
            ).style("min-width:100px")

    dlg.open()


# ═══════════════════════════════════════════════════════════════════════════════
# Detail Dialog — Complete file analysis view
# ═══════════════════════════════════════════════════════════════════════════════

_PAGE_SIZE = 50
_INFINITE_THRESHOLD = INFINITE_VALUE_MM  # sensor "no echo" readings, shown separately


def _pct(part, total):
    return f"{part / total * 100:.1f}%" if total else "0%"


def _stat_row_html(label, count, total, color, icon=""):
    pct = count / total * 100 if total else 0
    bar_w = max(pct, 0.4)
    ico = f'<span style="font-size:16px;margin-right:5px;vertical-align:middle;opacity:.7">{icon}</span>' if icon else ""
    return (
        f'<div style="display:grid;grid-template-columns:138px 1fr 119px;'
        f'align-items:center;gap:10px;padding:3px 0">'
        f'<span style="font-size:.95rem;color:var(--c-muted)">{ico}{label}</span>'
        f'<div style="background:#e8ecf0;border-radius:4px;height:15px;overflow:hidden">'
        f'<div style="width:{bar_w}%;height:100%;background:{color};border-radius:4px"></div></div>'
        f'<span style="font-size:.95rem;font-weight:600;text-align:right;white-space:nowrap">'
        f'{count:,} <span style="color:var(--c-muted);font-weight:400">({pct:.1f}%)</span></span>'
        f'</div>'
    )


def _pager(page_state, total, refresh, key="p", page_size=_PAGE_SIZE):
    """First/prev/next/last controls for a server-side paginated list."""
    total_pages = max(1, (total + page_size - 1) // page_size)
    p = page_state[key]
    a, b = p * page_size, min((p + 1) * page_size, total)

    def _go(target):
        page_state[key] = max(0, min(total_pages - 1, target))
        refresh()

    with ui.element("div").style(
        "display:flex;align-items:center;justify-content:space-between;padding:4px 0;margin-top:2px"
    ):
        ui.label(f"Showing {a + 1}–{b} of {total:,}").style(
            "font-size:.88rem;color:var(--c-muted)")
        with ui.element("div").style("display:flex;align-items:center;gap:3px"):
            ui.button(icon="first_page", on_click=lambda: _go(0)).props("flat dense round size=sm")
            ui.button(icon="chevron_left", on_click=lambda: _go(p - 1)).props("flat dense round size=sm")
            ui.label(f"{p + 1} / {total_pages}").style(
                "font-size:.9rem;font-weight:600;min-width:60px;text-align:center")
            ui.button(icon="chevron_right", on_click=lambda: _go(p + 1)).props("flat dense round size=sm")
            ui.button(icon="last_page", on_click=lambda: _go(total_pages - 1)).props("flat dense round size=sm")


def _paginated_table(cells, columns, row_fn):
    """Cell table rendered one page at a time on the server.

    Only the visible page is sent to the browser, so a file with hundreds
    of thousands of problem cells still opens instantly.
    """
    total = len(cells)
    if total == 0:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("check_circle", size="35px").style("color:var(--c-good)")
            ui.label("No cells in this category").style(
                "color:var(--c-muted);margin-top:5px;font-size:1rem"
            )
        return

    col_heads = "".join(f'<th>{html.escape(c[0])}</th>' for c in columns)
    page = {"p": 0}

    @ui.refreshable
    def _page():
        a = page["p"] * _PAGE_SIZE
        rows = []
        for c in cells[a:a + _PAGE_SIZE]:
            tds = "".join(f'<td style="{s}">{html.escape(str(h))}</td>' for h, s in row_fn(c))
            rows.append(f"<tr>{tds}</tr>")
        ui.html(f'<table class="dtbl" style="width:100%"><thead><tr>{col_heads}</tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table>')
        if total > _PAGE_SIZE:
            _pager(page, total, _page.refresh)

    _page()


async def show_detail(fa, state, on_close=None):
    if not fa.stats:
        notify("No data", "warning"); return
    if state.busy:
        notify("Please wait until the current change has finished", "warning"); return

    # The dialog holds the page's change lock while open: a bulk Apply / Set
    # cannot run underneath it and be undone by the dialog's older values.
    state.busy = True
    try:
        stats = await asyncio.to_thread(fa.compute_stats, True)
        reviews = await asyncio.to_thread(get_cell_reviews, fa.file_id) if fa.file_id else {}
    except Exception:
        state.busy = False
        log.exception("Opening %s failed", fa.filename)
        notify("Could not load grid data", "negative"); return
    if stats is None:
        state.busy = False
        notify("Could not load grid data", "negative"); return
    fa.stats = stats
    detail = {
        "s": stats,
        "tab": "Problems",
        "bm_page": 0,
        "reviews": reviews,
        "working": False,
        "again": False,
    }

    def _closed(e):
        if e.value:
            return
        state.busy = False
        fa.release_detail()   # cell lists and grid are reloaded when needed
        if on_close:
            on_close()

    with new_dialog(state.dialog_host) as dlg, ui.card().classes("detail-dlg-card").style(
        "width:725px;max-width:94vw;max-height:88vh;padding:0;"
        "display:flex;flex-direction:column;overflow:hidden;border-radius:12px"
    ):
        # Fires for the X button, Esc and a backdrop click alike
        dlg.on_value_change(_closed)

        # A-scan viewer dialogs live here, outside the refreshable body, so
        # refreshing the body after a review does not destroy an open viewer.
        viewer_host = ui.element("div")

        # ── Header ───────────────────────────────────────────────────
        with ui.element("div").style(
            "background:var(--c-primary);color:#fff;padding:12px 25px;"
            "display:flex;align-items:center;justify-content:space-between;"
            "flex-shrink:0;width:100%;box-sizing:border-box"
        ):
            with ui.column().classes("gap-0"):
                ui.label(fa.filename).style("font-size:1.31rem;font-weight:600;letter-spacing:-.2px")
                ui.label(f"Grid: {fa.size_str}").style("font-size:.93rem;opacity:.65")
            ui.button(icon="close", on_click=dlg.close).props("flat dense round").style("color:#fff")

        # ── Settings bar ─────────────────────────────────────────────
        with ui.element("div").style(
            "background:var(--c-card);border-bottom:1px solid var(--c-border);"
            "padding:8px 25px;display:flex;align-items:center;gap:10px;"
            "flex-shrink:0;width:100%;box-sizing:border-box;justify-content:center"
        ):
            async def _recalc(force=False):
                """Apply the settings bar and rescore (in a worker thread).

                No-op if nothing changed. Changes made while a rescore runs
                are picked up by one more pass afterwards.
                """
                if detail["working"]:
                    detail["again"] = True
                    return
                detail["working"] = True
                changed_any = False
                try:
                    while True:
                        detail["again"] = False
                        new = (pt_sel.value, jt_sel.value,
                               nom_inp.value or fa.nominal_in, min_inp.value or 0.0)
                        old = (fa.pipe_type, fa.joint_type, fa.nominal_in, fa.minimum_mm)
                        if new == old and not force:
                            break
                        changed_any = changed_any or new != old
                        fa.pipe_type, fa.joint_type, fa.nominal_in, fa.minimum_mm = new

                        def _work(persist_settings=new != old):
                            if fa.file_id and persist_settings:
                                update_file(fa.file_id, pipe_type=fa.pipe_type,
                                            joint_type=fa.joint_type, nominal_in=fa.nominal_in,
                                            minimum_mm=fa.minimum_mm)
                            fa.recalculate_and_persist(detailed=True)
                        await asyncio.to_thread(_work)
                        force = False
                        if not detail["again"]:
                            break
                finally:
                    detail["working"] = False
                if dlg.is_deleted or fa.stats is detail["s"]:
                    return
                detail["s"] = fa.stats
                if changed_any:
                    detail["bm_page"] = 0
                body_area.refresh()

            def _preset_nominal(pt, jt):
                return round(get_nominal(state.presets, fa.manufacturer or state.manufacturer, pt, jt), 4)

            ui.label("Pipe").style("font-size:.88rem;color:var(--c-muted);font-weight:600")
            pt_sel = ui.select(
                get_pipe_types(), value=fa.pipe_type,
            ).props("dense outlined").style("min-width:125px;max-width:162px").classes("tb-select")
            jt_sel = ui.select(
                get_joint_types(fa.pipe_type), value=fa.joint_type,
            ).props("dense outlined").style("min-width:75px;max-width:112px").classes("tb-select-sm")
            jt_sel.set_visibility(len(get_joint_types(fa.pipe_type)) > 1)
            async def _pt_ch(e):
                jts = get_joint_types(e.value)
                jt_sel.options = jts; jt_sel.value = jts[0]
                jt_sel.set_visibility(len(jts) > 1)
                nom_inp.value = _preset_nominal(e.value, jts[0])
                await _recalc()
            pt_sel.on_value_change(_pt_ch)
            async def _jt_ch(e):
                if e.value is None:
                    return
                nom_inp.value = _preset_nominal(pt_sel.value, e.value)
                await _recalc()
            jt_sel.on_value_change(_jt_ch)

            sep()

            ui.label("Nom").style("font-size:.88rem;color:var(--c-muted);font-weight:600")
            nom_inp = ui.number(
                value=round(fa.nominal_in, 4), step=0.001, min=0,
            ).props("dense outlined").style("width:88px").classes("tb-num dlg-input")
            ui.label("in").style("font-size:.88rem;color:var(--c-muted)")
            nom_inp.on("blur", lambda _: _recalc())
            nom_inp.on("keydown.enter", lambda _: _recalc())

            sep()

            ui.label("Min Real").style("font-size:.88rem;color:var(--c-muted);font-weight:600")
            min_inp = ui.number(
                value=fa.minimum_mm if fa.minimum_mm > 0 else None,
                placeholder="—", step=0.1, min=0,
            ).props("dense outlined").style("width:80px").classes("tb-num dlg-input")
            ui.label("mm").style("font-size:.88rem;color:var(--c-muted)")
            min_inp.on("blur", lambda _: _recalc())
            min_inp.on("keydown.enter", lambda _: _recalc())

        async def _on_review_change():
            detail["reviews"].clear()
            if fa.file_id:
                detail["reviews"].update(get_cell_reviews(fa.file_id))
            await _recalc(force=True)

        # ── Scrollable body ──────────────────────────────────────────
        @ui.refreshable
        def body_area():
            s = detail["s"]
            nom_mm = fa.nominal_mm

            with ui.element("div").style(
                "flex:1;overflow-y:scroll;overflow-x:hidden;padding:18px 25px;"
                "width:100%;box-sizing:border-box;min-width:0"
            ):
              with ui.element("div").style("width:100%;overflow:hidden"):

                # Hero row
                with ui.element("div").style(
                    "display:flex;align-items:center;gap:20px;margin-bottom:18px;"
                    "max-width:575px;margin-left:auto;margin-right:auto"
                ):
                    with ui.element("div").style("text-align:center;min-width:112px"):
                        ui.label(f"{s.quality_pct:.1f}%").style(
                            f"font-size:2.5rem;font-weight:800;color:{qcolor(s.quality_pct)};line-height:1"
                        )
                        st = s.status
                        bc = {"good": "background:#dcfce7;color:#166534",
                              "warning": "background:#fef3c7;color:#92400e",
                              "fail": "background:#fee2e2;color:#991b1b"}.get(st, "")
                        ui.html(f'<span style="display:inline-block;padding:3px 12px;border-radius:99px;font-size:.83rem;font-weight:700;text-transform:uppercase;margin-top:5px;{bc}">{st.upper()}</span>')

                    ui.element("div").style("width:1px;height:62px;background:var(--c-border)")

                    with ui.element("div").style("flex:1"):
                        facts = [
                            f"<b>{s.total_cells:,}</b> total cells",
                            f"<b>{s.valid_cells:,}</b> valid ({_pct(s.valid_cells, s.total_cells)})",
                            f"<b>{s.total_filtered:,}</b> filtered ({_pct(s.total_filtered, s.total_cells)})",
                        ]
                        if s.min_value is not None:
                            facts.append(f"Range: <b>{s.min_value:.2f}</b> – <b>{s.max_value:.2f}</b> mm (mean <b>{s.mean_value:.2f}</b>)")
                        if nom_mm > 0:
                            facts.append(f'Nominal: <b>{fa.nominal_in:.3f}"</b> ({nom_mm:.1f} mm)')
                        if fa.minimum_mm > 0:
                            facts.append(f"Min real: <b>{fa.minimum_mm:g}</b> mm")
                        ui.html('<div style="font-size:1rem;color:var(--c-text);line-height:1.7">' + "<br>".join(facts) + "</div>")

                # Cell composition (constrained width)
                with ui.element("div").style(
                    "background:var(--c-card);border:1px solid var(--c-border);"
                    "border-radius:10px;padding:12px 18px;margin-bottom:15px;"
                    "max-width:575px;margin-left:auto;margin-right:auto"
                ):
                    ui.label("Cell Composition").style(
                        "font-size:.88rem;font-weight:700;color:var(--c-primary);"
                        "text-transform:uppercase;letter-spacing:.4px;margin-bottom:5px"
                    )
                    # Split above into normal vs infinite
                    above_normal = above_inf = 0
                    for pc in s.problem_cells:
                        if pc.issue == "above":
                            if pc.value >= _INFINITE_THRESHOLD:
                                above_inf += 1
                            else:
                                above_normal += 1
                    rows = [
                        ("Valid cells",           s.valid_cells,     s.total_cells, "var(--c-good)", "&#x2713;"),
                        (" incl. real < min", s.below_min_real, s.total_cells, "#16a34a",       "&#x2713;"),
                        ("Empty / zero",          s.empty_or_zero,   s.total_cells, "#94a3b8",       "&#x25CB;"),
                        ("Negative",              s.negative_values, s.total_cells, "var(--c-warn)", "&#x2212;"),
                        ("Above max",             above_normal,      s.total_cells, "var(--c-warn)", "&#x2191;"),
                        ("Infinite (≥1000)",  above_inf,         s.total_cells, "#7c3aed",       "&#x221E;"),
                        ("Below min real",        s.below_minimum,   s.total_cells, "var(--c-fail)", "&#x2193;"),
                    ]
                    ui.html("".join(
                        _stat_row_html(lbl, cnt, tot, clr, ico)
                        for lbl, cnt, tot, clr, ico in rows if cnt > 0 or lbl == "Valid cells"
                    ))

                # Tabs (selected tab survives a refresh)
                with ui.tabs(value=detail["tab"]).props(
                    "dense inline-label no-caps active-color=primary indicator-color=primary"
                ).classes("w-full").style("border-bottom:2px solid var(--c-border);margin-bottom:8px;width:100%") as tabs:
                    ui.tab("Problems", icon="warning")
                    ui.tab("Breakdown", icon="analytics")
                    ui.tab("Below Min Real", icon="arrow_downward")
                tabs.on_value_change(lambda e: detail.__setitem__("tab", e.value))

                with ui.tab_panels(tabs, value=detail["tab"]).props(':animated="false"').classes("w-full").style(
                    "min-height:250px;width:100%"
                ):
                    with ui.tab_panel("Problems").style("padding:5px 0;width:100%"):
                        _tab_problems(s)
                    with ui.tab_panel("Breakdown").style("padding:4px 0;width:100%"):
                        _tab_breakdown(fa, s)
                    with ui.tab_panel("Below Min Real").style("padding:4px 0;width:100%"):
                        _tab_below_min(fa, s, detail, viewer_host, _on_review_change)

        body_area()

    dlg.open()


# ── Tab: Problems ────────────────────────────────────────────────────────────

def _tab_problems(s):
    if not s.problem_cells:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("check_circle", size="40px").style("color:var(--c-good)")
            ui.label("No problem cells found").style("color:var(--c-muted);margin-top:5px;font-size:1.03rem")
        return

    groups: dict[str, list] = {}
    for pc in s.problem_cells:
        if pc.issue == "above":
            k = "infinite" if pc.value >= _INFINITE_THRESHOLD else "above"
        else:
            k = pc.issue
        groups.setdefault(k, []).append(pc)

    issue_meta = {
        "empty":     ("Empty / Zero",               "var(--c-muted)",  "radio_button_unchecked"),
        "negative":  ("Negative Values",             "var(--c-warn)",   "remove_circle_outline"),
        "above":     ("Above Max (<1000)",           "var(--c-warn)",   "arrow_upward"),
        "infinite":  ("Infinite Values (≥1000)", "#7c3aed",         "all_inclusive"),
        "below_min": ("Below Min Real (unconfirmed)", "var(--c-fail)",  "arrow_downward"),
    }

    with ui.element("div").style("display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px"):
        for k, (lbl, clr, ico) in issue_meta.items():
            cnt = len(groups.get(k, []))
            if cnt == 0: continue
            pct = _pct(cnt, s.total_cells)
            with ui.element("div").style(
                "display:flex;align-items:center;gap:5px;padding:4px 10px;"
                "background:var(--c-bg);border:1px solid var(--c-border);border-radius:8px"
            ):
                ui.icon(ico).style(f"font-size:18px;color:{clr}")
                ui.label(f"{cnt:,}").style(f"font-size:1rem;font-weight:700;color:{clr}")
                ui.label(f"{lbl} ({pct})").style("font-size:.85rem;color:var(--c-muted)")

    for k, (lbl, _clr, ico) in issue_meta.items():
        cells = groups.get(k, [])
        if not cells: continue
        with ui.expansion(
            f"{lbl} — {len(cells):,} cells", icon=ico,
        ).classes("w-full mb-1").props(
            "dense header-class=text-weight-medium"
            + (" default-opened" if k not in ("empty",) else "")
        ):
            _paginated_table(
                cells,
                [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("Issue", "")],
                lambda c: [
                    (c.row_pos, ""), (c.col_pos, ""),
                    (f"{c.value:.3f}" if c.value else "—", ""),
                    ("infinite" if c.issue == "above" and c.value >= _INFINITE_THRESHOLD
                     else c.issue, "color:var(--c-muted)"),
                ],
            )


# ── Tab: Breakdown ───────────────────────────────────────────────────────────

def _tab_breakdown(fa, s):
    nom = fa.nominal_mm
    if not s.has_nominal or nom <= 0:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("info", size="35px").style("color:var(--c-muted)")
            ui.label("Set a nominal thickness to see breakdown").style(
                "color:var(--c-muted);margin-top:5px;font-size:1.03rem")
        return

    levels = [
        ("<80% nominal", s.below_80_nominal, s.cells_below_80, nom * .8, "var(--c-warn)"),
        ("<60% nominal", s.below_60_nominal, s.cells_below_60, nom * .6, "var(--c-fail)"),
        ("<40% nominal", s.below_40_nominal, s.cells_below_40, nom * .4, "#991b1b"),
    ]

    with ui.element("div").style("display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px"):
        for lbl, cnt, _, _thresh, clr in levels:
            pct = _pct(cnt, s.valid_cells)
            with ui.element("div").style(
                "display:flex;align-items:center;gap:6px;padding:4px 12px;"
                "background:var(--c-bg);border:1px solid var(--c-border);border-radius:8px"
            ):
                ui.label(f"{cnt:,}").style(f"font-size:1.03rem;font-weight:700;color:{clr}")
                ui.label(f"{lbl} ({pct} of valid)").style("font-size:.88rem;color:var(--c-muted)")

    for lbl, _cnt, cells, thresh, _clr in levels:
        if not cells: continue
        with ui.expansion(
            f"{lbl}: {len(cells):,} cells (< {thresh:.2f} mm)", icon="analytics",
        ).classes("w-full mb-1").props("dense header-class=text-weight-medium"):
            _paginated_table(
                cells,
                [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("% of Nominal", "")],
                lambda c, n=nom: [
                    (c.row_pos, ""), (c.col_pos, ""),
                    (f"{c.value:.3f}", ""),
                    (f"{c.value/n*100:.1f}%", f"color:{qcolor(c.value/n*100)};font-weight:600"),
                ],
            )


# ── Tab: Below Min Real ──────────────────────────────────────────────────────

def _tab_below_min(fa, s, detail, viewer_host, on_review_change):
    if fa.minimum_mm <= 0:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("tune", size="35px").style("color:var(--c-muted)")
            ui.label("No minimum real threshold set").style(
                "color:var(--c-muted);margin-top:5px;font-size:1.03rem")
            ui.label('Set a value in "Min Real" above.').style(
                "color:var(--c-muted);font-size:.95rem;margin-top:2px")
        return

    below_cells = s.below_min_cells
    cnt = len(below_cells)
    nom_mm = fa.nominal_mm
    reviews = detail["reviews"]

    # Count only reviews of cells that are below the current threshold;
    # reviews of cells above it are kept but no longer relevant.
    current = [reviews.get((c.row_idx, c.col_idx)) for c in below_cells]
    reviewed_real = sum(1 for r in current if r and r["is_real"])
    reviewed_not_real = sum(1 for r in current if r and not r["is_real"])
    unreviewed = cnt - reviewed_real - reviewed_not_real

    with ui.element("div").style("width:650px;max-width:100%"):

        # ── Summary card ─────────────────────────────────────────────
        with ui.element("div").style(
            "background:var(--c-bg);border:1px solid var(--c-border);"
            "border-radius:10px;padding:14px 20px;margin-bottom:12px"
        ):
            # Row 1: count + threshold info
            with ui.element("div").style(
                "display:flex;align-items:center;gap:18px;flex-wrap:wrap"
            ):
                with ui.element("div"):
                    ui.label(f"{cnt:,}").style(
                        "font-size:1.6rem;font-weight:800;color:var(--c-fail);line-height:1"
                    )
                    ui.label("cells below min real").style(
                        "font-size:.83rem;color:var(--c-muted)"
                    )
                ui.element("div").style("width:1px;height:32px;background:var(--c-border)")
                ui.html(
                    f'<span style="font-size:.93rem;color:var(--c-text)">'
                    f'Threshold: <b>{fa.minimum_mm:g} mm</b> · '
                    f'{_pct(cnt, s.total_cells)} of cells · '
                    f'Nominal: {fa.nominal_in:.3f}″ ({nom_mm:.1f} mm)</span>'
                )

            # Row 2: review progress (only if any reviews exist)
            if reviewed_real or reviewed_not_real:
                with ui.element("div").style(
                    "display:flex;align-items:center;gap:12px;margin-top:10px;"
                    "padding:8px 12px;background:var(--c-card);border-radius:8px;"
                    "border:1px solid var(--c-border)"
                ):
                    ui.icon("fact_check").style("font-size:18px;color:var(--c-primary);opacity:.6")
                    ui.html(
                        f'<span style="font-size:.9rem">'
                        f'<b style="color:var(--c-good)">{reviewed_real}</b> real (counted valid)'
                        f' · <b style="color:var(--c-fail)">{reviewed_not_real}</b> not real'
                        f' · <span style="color:var(--c-muted)">{unreviewed} remaining</span>'
                        f'</span>'
                    )
                    if cnt > 0:
                        done_pct = (reviewed_real + reviewed_not_real) / cnt * 100
                        with ui.element("div").style(
                            "flex:1;height:6px;background:#e2e8f0;border-radius:3px;overflow:hidden;min-width:80px"
                        ):
                            ui.element("div").style(
                                f"width:{done_pct:.1f}%;height:100%;border-radius:3px;"
                                f"background:var(--c-primary)"
                            )

        if not below_cells:
            with ui.element("div").style("text-align:center;padding:20px"):
                ui.icon("check_circle", size="35px").style("color:var(--c-good)")
                ui.label("All cells are above the minimum real threshold").style(
                    "color:var(--c-muted);margin-top:5px;font-size:1.03rem")
            return

        # ── A-Scan file path + actions ───────────────────────────────
        with ui.element("div").style(
            "display:flex;align-items:center;gap:8px;margin-bottom:12px;"
            "padding:10px 14px;background:#eff6ff;border-radius:8px;"
            "border:1px solid #bfdbfe;flex-wrap:wrap"
        ):
            ui.icon("insert_drive_file").style("font-size:20px;color:#3b82f6;opacity:.7")
            ui.label("A-Scan File:").style(
                "font-size:.9rem;font-weight:600;color:#1e40af;white-space:nowrap"
            )
            ascan_inp = ui.input(
                value=fa.ascan_path,
                placeholder="Path to A-scan TXT file",
            ).props("dense outlined").style("flex:1;min-width:200px;font-size:.9rem")

            def _save_path():
                path = clean_path(ascan_inp.value)
                if path != ascan_inp.value:
                    ascan_inp.value = path
                if path == fa.ascan_path:
                    return
                fa.ascan_path = path
                if fa.file_id:
                    update_ascan_path(fa.file_id, path)
                if path:
                    notify("A-scan path saved")
            ascan_inp.on("blur", lambda _: _save_path())
            ascan_inp.on("keydown.enter", lambda _: _save_path())

            async def _browse():
                path = await pick_file("Select A-Scan TXT file")
                if path:
                    ascan_inp.set_value(path)
                    _save_path()

            ui.button(icon="folder_open", on_click=_browse).props(
                "flat dense color=primary"
            ).tooltip("Browse for file")

            test_btn = ui.button("Test", icon="search").props(
                "unelevated color=primary no-caps size=sm"
            ).tooltip("Verify the file can be read")

            async def _index_file():
                _save_path()
                if not fa.ascan_path:
                    notify("Enter a file path first", "warning")
                    return
                test_btn.props("loading")
                try:
                    idx = await _load_index(fa.ascan_path)
                    if idx is not None:
                        notify(f"Indexed {idx.count} A-scan positions")
                finally:
                    test_btn.props(remove="loading")

            test_btn.on_click(_index_file)

            ui.element("div").style("width:1px;height:24px;background:#bfdbfe")

            export_btn = ui.button("Export All SVGs", icon="save_alt").props(
                "flat no-caps size=sm color=grey-8"
            ).tooltip("Save every below-min A-scan (with review cursors) as SVG files in a folder")

            async def _batch_export():
                _save_path()
                if not fa.ascan_path:
                    notify("Set A-scan file path first", "warning")
                    return
                folder = await pick_folder("Select folder for A-scan SVGs")
                if not folder:
                    return
                export_btn.props("loading")
                try:
                    idx = await _load_index(fa.ascan_path)
                    if idx is None:
                        return
                    count, total = await asyncio.to_thread(
                        export_svgs_to_folder, fa, below_cells, idx, reviews, folder)
                    notify(f"Exported {count}/{total} A-scans to {folder}")
                except Exception as e:
                    log.exception("A-scan batch export failed")
                    notify(f"Export failed: {e}", "negative")
                finally:
                    export_btn.props(remove="loading")

            export_btn.on_click(_batch_export)

        # ── Cell table with review status ────────────────────────────
        _paginated_table_with_ascan(
            below_cells, fa, detail, nom_mm, viewer_host, on_review_change,
        )


async def _load_index(path):
    """Index (or fetch the cached index of) an A-scan file, notifying on failure."""
    try:
        idx = await asyncio.to_thread(get_index, path)
    except Exception as e:
        log.exception("A-scan indexing failed")
        notify(f"Could not read A-scan file: {e}", "negative")
        return None
    if idx is None:
        notify("Could not read A-scan file — check path", "negative")
    elif idx.count == 0:
        notify("No 'X Position = …, Y Position = …' blocks found in this file", "warning")
        return None
    return idx


def _paginated_table_with_ascan(cells, fa, detail, nom_mm, viewer_host, on_review_change):
    """Paginated table for below-min cells with A-scan review integration."""

    reviews = detail["reviews"]
    total = len(cells)
    detail["bm_page"] = min(detail["bm_page"], max(0, (total - 1) // _PAGE_SIZE))

    @ui.refreshable
    def _table():
        start = detail["bm_page"] * _PAGE_SIZE
        page_cells = cells[start:start + _PAGE_SIZE]

        # Table header
        cols = "90px 90px 90px 100px 90px 100px 90px"
        with ui.element("div").style(
            f"display:grid;grid-template-columns:{cols};gap:0;"
            "background:var(--c-primary);color:#fff;padding:6px 10px;"
            "border-radius:8px 8px 0 0;font-size:.82rem;font-weight:600;text-align:center"
        ):
            for h in ["Row (mm)", "Col (°)", "Value (mm)", "% of Nominal", "Deficit", "Status", "A-Scan"]:
                ui.label(h).style("text-align:center")

        for i, c in enumerate(page_cells):
            rev = reviews.get((c.row_idx, c.col_idx))
            bg = "#f8fafc" if i % 2 else "#fff"

            if rev:
                if rev["is_real"]:
                    status_html = '<span style="color:var(--c-good);font-weight:600">✓ Real</span>'
                    bg = "#f0fdf4" if i % 2 else "#f7fef9"
                else:
                    status_html = '<span style="color:var(--c-fail);font-weight:600">✗ Not Real</span>'
                    bg = "#fef2f2" if i % 2 else "#fff5f5"
            else:
                status_html = '<span style="color:var(--c-muted)">—</span>'

            with ui.element("div").style(
                f"display:grid;grid-template-columns:{cols};gap:0;"
                f"padding:5px 10px;border-bottom:1px solid var(--c-border);"
                f"background:{bg};align-items:center;text-align:center;"
                f"font-size:.9rem"
            ):
                ui.label(c.row_pos)
                ui.label(c.col_pos)
                ui.label(f"{c.value:.3f}").style("font-weight:600;color:var(--c-fail)")
                pct_nom = c.value / nom_mm * 100 if nom_mm > 0 else 0
                ui.label(f"{pct_nom:.1f}%").style(
                    f"color:{qcolor(pct_nom)};font-weight:600"
                )
                ui.label(f"{fa.minimum_mm - c.value:.3f}").style("color:var(--c-fail)")
                ui.html(status_html)

                async def _open_ascan(cell=c, cell_idx=start + i):
                    if not fa.ascan_path:
                        notify("Set A-scan file path first", "warning")
                        return
                    idx = await _load_index(fa.ascan_path)
                    if idx is None:
                        return
                    try:
                        ascan = await asyncio.to_thread(
                            find_ascan_for_cell, idx, cell.row_pos, cell.col_pos)
                    except AScanLookupError as e:
                        notify(str(e), "warning")
                        return
                    except Exception as e:
                        log.exception("Reading A-scan failed")
                        notify(f"A-scan error: {e}", "negative")
                        return
                    viewer_host.clear()
                    with viewer_host:
                        show_ascan_viewer(
                            ascan=ascan, cell=cell, fa=fa,
                            on_review_change=on_review_change,
                            all_cells=cells,
                            current_cell_idx=cell_idx,
                            ascan_index=idx,
                            reviews=reviews,
                        )

                ui.button(icon="show_chart", on_click=_open_ascan).props(
                    "flat dense round size=sm color=primary"
                ).tooltip("View A-Scan")

        if total > _PAGE_SIZE:
            _pager(detail, total, _table.refresh, key="bm_page")

    _table()


# ═══════════════════════════════════════════════════════════════════════════════
# Presets Management Dialog
# ═══════════════════════════════════════════════════════════════════════════════

def show_presets_dialog(state, on_close=None):
    """Edit model presets. ``on_close`` runs when the dialog closes (the
    page uses it to redraw model dropdowns with any added models)."""
    with new_dialog(state.dialog_host) as dlg, ui.card().classes("detail-dlg-card").style(
        "width:780px;max-width:95vw;max-height:90vh;padding:0;"
        "display:flex;flex-direction:column;overflow:hidden;border-radius:12px"
    ):
        if on_close:
            dlg.on_value_change(lambda e: on_close() if not e.value else None)
        # ── Header ───────────────────────────────────────────────────
        with ui.element("div").style(
            "background:var(--c-primary);color:#fff;padding:14px 28px;"
            "display:flex;align-items:center;justify-content:space-between;"
            "flex-shrink:0;width:100%;box-sizing:border-box"
        ):
            with ui.column().classes("gap-0"):
                ui.label("Manage Presets").style(
                    "font-size:1.3rem;font-weight:600;letter-spacing:-.2px"
                )
                ui.label("Edit model nominal wall thicknesses").style(
                    "font-size:.9rem;opacity:.65"
                )
            ui.button(icon="close", on_click=dlg.close).props(
                "flat dense round"
            ).style("color:#fff")

        # ── Body (fixed scrollbar to prevent width shift) ────────────
        with ui.element("div").style(
            "flex:1;overflow-y:scroll;overflow-x:hidden;padding:20px 28px;"
            "width:100%;box-sizing:border-box"
        ):
            with ui.element("div").style("width:100%;overflow:hidden"):
                @ui.refreshable
                def content():
                    # Add model row
                    with ui.element("div").style(
                        "display:flex;align-items:center;gap:12px;margin-bottom:20px;"
                        "padding:12px 16px;background:var(--c-bg);border-radius:10px;"
                        "border:1px solid var(--c-border)"
                    ):
                        ui.icon("add_circle").style(
                            "font-size:22px;color:var(--c-primary);opacity:.6"
                        )
                        new_name = ui.input(
                            placeholder="New model name"
                        ).props("dense outlined").style("flex:1;font-size:1rem")
                        def _add():
                            name = (new_name.value or "").strip()
                            if not name: notify("Enter a name", "warning"); return
                            if name in state.presets: notify("Already exists", "warning"); return
                            add_manufacturer(state.presets, name)
                            save_presets(state.presets)
                            content.refresh()
                            notify(f"Added {name}")
                        ui.button("Add Model", icon="add", on_click=_add).props(
                            "unelevated color=primary no-caps"
                        ).style("font-size:.95rem")

                    # Model sections
                    for mfr_name in list(state.presets.keys()):
                        mfr_data = state.presets[mfr_name]
                        is_builtin = mfr_name in BUILT_IN_MANUFACTURERS

                        with ui.expansion(
                            mfr_name + (" (built-in)" if is_builtin else ""),
                            icon="factory"
                        ).classes("w-full mb-3 preset-exp").props(
                            "dense header-class=text-weight-medium"
                        ).style(
                            "border:1px solid var(--c-border);border-radius:10px;overflow:hidden"
                        ):

                            with ui.element("div").style("padding:4px 12px"):
                                # Editable rows for each pipe/joint combo
                                for pt_name in list(mfr_data.keys()):
                                    for jt_name in list(mfr_data[pt_name].keys()):
                                        cur = mfr_data[pt_name][jt_name]
                                        with ui.element("div").style(
                                            "display:flex;align-items:center;gap:12px;padding:8px 0;"
                                            "border-bottom:1px solid var(--c-border)"
                                        ):
                                            ui.label(
                                                f"{PIPE_TYPE_CODES.get(pt_name, pt_name)} / {jt_name}"
                                            ).style(
                                                "font-size:.95rem;font-weight:500;"
                                                "min-width:120px;color:var(--c-text)"
                                            )
                                            ui.element("div").style("flex:1")
                                            ui.label("Nominal").style(
                                                "font-size:.85rem;color:var(--c-muted)"
                                            )
                                            ni = ui.number(
                                                value=cur.get("nominal_wall_in", 1.0),
                                                step=0.001, min=0,
                                            ).props("dense outlined").style("width:100px")
                                            ui.label("in").style(
                                                "font-size:.85rem;color:var(--c-muted)"
                                            )
                                            sep()
                                            ui.label("Diameter").style(
                                                "font-size:.85rem;color:var(--c-muted)"
                                            )
                                            di = ui.number(
                                                value=cur.get("external_diameter_in", 21.25),
                                                step=0.01, min=0,
                                            ).props("dense outlined").style("width:100px")
                                            ui.label("in").style(
                                                "font-size:.85rem;color:var(--c-muted)"
                                            )
                                            def _auto_sv(m=mfr_name, p2=pt_name, j=jt_name, n=ni, d=di):
                                                entry = state.presets[m][p2][j]
                                                if not n.value or n.value <= 0:
                                                    n.value = entry["nominal_wall_in"]
                                                    notify("Nominal must be greater than 0", "warning")
                                                    return
                                                if (entry["nominal_wall_in"], entry["external_diameter_in"]) == (n.value, d.value):
                                                    return
                                                entry["nominal_wall_in"] = n.value
                                                entry["external_diameter_in"] = d.value
                                                save_presets(state.presets)
                                            ni.on("blur", lambda _, fn=_auto_sv: fn())
                                            ni.on("keydown.enter", lambda _, fn=_auto_sv: fn())
                                            di.on("blur", lambda _, fn=_auto_sv: fn())
                                            di.on("keydown.enter", lambda _, fn=_auto_sv: fn())

                                if not is_builtin:
                                    with ui.element("div").style(
                                        "padding:12px 0;display:flex;justify-content:flex-end"
                                    ):
                                        def _del_mfr(m=mfr_name):
                                            used = manufacturer_usage(m)
                                            if used:
                                                notify(f"{m} is used by {used} session"
                                                       f"{'s' if used != 1 else ''} and cannot "
                                                       "be deleted", "warning")
                                                return
                                            delete_manufacturer(state.presets, m)
                                            save_presets(state.presets)
                                            content.refresh()
                                            notify(f"Deleted {m}")
                                        ui.button(
                                            f"Delete {mfr_name}", icon="delete",
                                            on_click=_del_mfr
                                        ).props("flat color=red no-caps").style("font-size:.95rem")

                content()

    dlg.open()
