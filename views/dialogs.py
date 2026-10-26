# """Dialog views — upload, file detail, presets management."""

# from nicegui import ui, events

# from ui_common import notify, qcolor, gap, sep
# from models import FileAnalysis, stats_to_dict
# from core import calculate_cleanliness, calculate_stats_fast, parse_file_bytes
# from core.presets import (
#     load_presets, save_presets, get_nominal, get_pipe_types,
#     get_joint_types, detect_pipe_type,
#     detect_joint_type, add_manufacturer, delete_manufacturer,
#     PIPE_TYPE_CODES, BUILT_IN_MANUFACTURERS,
# )
# from core.storage import add_file, update_file


# # ═══════════════════════════════════════════════════════════════════════════════
# # Upload Dialog
# # ═══════════════════════════════════════════════════════════════════════════════

# def show_upload_dialog(state, body_refresh):
#     upload_log = []

#     with ui.dialog().props("persistent") as dlg, ui.card().style(
#         "width:560px;max-width:95vw;padding:20px"
#     ):
#         ui.label("Upload Files").style("font-size:1rem;font-weight:600;color:var(--c-text)")
#         ui.label("Select CSV or Excel files. Files are auto-processed on upload.").style(
#             "font-size:.82rem;color:var(--c-muted);margin-bottom:12px"
#         )

#         @ui.refreshable
#         def log_area():
#             if upload_log:
#                 with ui.element("div").style(
#                     "max-height:340px;overflow-y:auto;border:1px solid var(--c-border);"
#                     "border-radius:6px;padding:8px 12px;margin-top:10px;width:100%"
#                 ):
#                     for fname, status, msg in upload_log:
#                         if status == "ok":
#                             icon, color = "check_circle", "var(--c-good)"
#                         elif status == "error":
#                             icon, color = "error", "var(--c-fail)"
#                         else:
#                             icon, color = "hourglass_empty", "var(--c-muted)"
#                         with ui.element("div").style(
#                             "display:flex;align-items:center;gap:8px;width:100%;"
#                             "padding:4px 0;border-bottom:1px solid #f0f0f0"
#                         ):
#                             ui.icon(icon).style(f"font-size:16px;color:{color};flex-shrink:0")
#                             ui.label(fname).style(
#                                 "font-size:.8rem;flex:1;overflow:hidden;"
#                                 "text-overflow:ellipsis;white-space:nowrap"
#                             )
#                             ui.label(msg).style(
#                                 f"font-size:.75rem;color:{color};flex-shrink:0;"
#                                 "min-width:60px;text-align:right"
#                             )

#                 ok_count = sum(1 for _, s, _ in upload_log if s == "ok")
#                 err_count = sum(1 for _, s, _ in upload_log if s == "error")
#                 summary = f"{ok_count} loaded"
#                 if err_count:
#                     summary += f", {err_count} errors"
#                 ui.label(summary).style("font-size:.78rem;color:var(--c-muted);margin-top:6px")

#         async def _on_upload(e: events.UploadEventArguments):
#             fname = e.name
#             try:
#                 content = e.content.read()
#                 gf = parse_file_bytes(fname, content)
#                 if not gf.is_valid:
#                     upload_log.append((fname, "error", gf.error or "Parse error"))
#                     log_area.refresh()
#                     return

#                 pt = detect_pipe_type(fname) or "Main Tube"
#                 jt = detect_joint_type(fname) or ("Standard" if pt != "Main Tube" else "Slick")
#                 nom = get_nominal(state.presets, state.manufacturer, pt, jt)

#                 nominal_mm = nom * 25.4
#                 stats = calculate_stats_fast(gf.grid_data, nominal_mm, None)
#                 stats_d = stats_to_dict(stats)

#                 fid = add_file(
#                     state.session_id, fname, gf.grid_data,
#                     gf.row_labels, gf.col_labels, gf.rows, gf.cols,
#                     gf.file_size_kb, manufacturer=state.manufacturer,
#                     pipe_type=pt, joint_type=jt, nominal_in=nom,
#                     stats=stats_d,
#                 )

#                 fa = FileAnalysis(
#                     filename=fname, grid_file=gf,
#                     manufacturer=state.manufacturer,
#                     pipe_type=pt, joint_type=jt, nominal_in=nom,
#                     file_id=fid, stats=stats,
#                 )
#                 state.files.append(fa)
#                 upload_log.append((fname, "ok", f"{gf.rows}×{gf.cols}"))
#             except Exception as ex:
#                 upload_log.append((fname, "error", str(ex)[:60]))

#             log_area.refresh()

#         ui.upload(
#             on_upload=_on_upload, auto_upload=True, multiple=True,
#         ).props(
#             'accept=".csv,.xlsx,.xls" color=primary label="Choose Files" flat'
#         ).style("width:100%").classes("upload-dlg-widget")

#         log_area()
#         gap(12)

#         with ui.row().classes("w-full justify-end"):
#             def _close():
#                 dlg.close()
#                 if upload_log:
#                     ok_count = sum(1 for _, s, _ in upload_log if s == "ok")
#                     err_count = sum(1 for _, s, _ in upload_log if s == "error")
#                     msg = f"Added {ok_count} files"
#                     if err_count: msg += f", {err_count} errors"
#                     notify(msg, "positive" if err_count == 0 else "warning")
#                 body_refresh.refresh()
#             ui.button("Done", on_click=_close).props(
#                 "unelevated color=primary no-caps"
#             ).style("min-width:80px")

#     dlg.open()


# # ═══════════════════════════════════════════════════════════════════════════════
# # Detail Dialog — Complete file analysis view
# # ═══════════════════════════════════════════════════════════════════════════════

# _PAGE_SIZE = 50
# _INFINITE_THRESHOLD = 1000  # values >= this treated as sensor error / infinite


# def _pct(part, total):
#     return f"{part / total * 100:.1f}%" if total else "0%"


# def _stat_row_html(label, count, total, color, icon=""):
#     pct = count / total * 100 if total else 0
#     bar_w = max(pct, 0.4)
#     ico = f'<span style="font-size:13px;margin-right:4px;vertical-align:middle;opacity:.7">{icon}</span>' if icon else ""
#     return (
#         f'<div style="display:grid;grid-template-columns:110px 1fr 95px;'
#         f'align-items:center;gap:8px;padding:2px 0">'
#         f'<span style="font-size:.76rem;color:var(--c-muted)">{ico}{label}</span>'
#         f'<div style="background:#e8ecf0;border-radius:3px;height:12px;overflow:hidden">'
#         f'<div style="width:{bar_w}%;height:100%;background:{color};border-radius:3px"></div></div>'
#         f'<span style="font-size:.76rem;font-weight:600;text-align:right;white-space:nowrap">'
#         f'{count:,} <span style="color:var(--c-muted);font-weight:400">({pct:.1f}%)</span></span>'
#         f'</div>'
#     )


# def _paginated_table(cells, columns, row_fn):
#     total = len(cells)
#     if total == 0:
#         with ui.element("div").style("text-align:center;padding:16px"):
#             ui.icon("check_circle", size="28px").style("color:var(--c-good)")
#             ui.label("No cells in this category").style(
#                 "color:var(--c-muted);margin-top:4px;font-size:.8rem"
#             )
#         return

#     import uuid, json
#     uid = uuid.uuid4().hex[:8]

#     col_heads = "".join(f'<th>{c[0]}</th>' for c in columns)
#     all_rows = []
#     for c in cells:
#         tds = row_fn(c)
#         row = "".join(f'<td style="{s}">{h}</td>' for h, s in tds)
#         all_rows.append(f"<tr>{row}</tr>")

#     total_pages = max(1, (total + _PAGE_SIZE - 1) // _PAGE_SIZE)
#     pages_html = []
#     for p in range(total_pages):
#         a, b = p * _PAGE_SIZE, min((p + 1) * _PAGE_SIZE, total)
#         pages_html.append("".join(all_rows[a:b]))

#     # Page 1 is rendered directly in HTML — works even in hidden tabs
#     first_page = pages_html[0]
#     info_text = f"Showing 1\u2013{min(_PAGE_SIZE, total)} of {total:,}"
#     lbl_text = f"1 / {total_pages}"

#     nav = ""
#     if total_pages > 1:
#         nav = f'''
#         <div style="display:flex;align-items:center;justify-content:space-between;padding:4px 0;margin-top:2px">
#           <span id="info_{uid}" style="font-size:.7rem;color:var(--c-muted)">{info_text}</span>
#           <div style="display:flex;align-items:center;gap:2px">
#             <button id="bf_{uid}" class="pg-btn">\u23EE</button>
#             <button id="bp_{uid}" class="pg-btn">\u25C0</button>
#             <span id="pglbl_{uid}" style="font-size:.72rem;font-weight:600;min-width:48px;text-align:center">{lbl_text}</span>
#             <button id="bn_{uid}" class="pg-btn">\u25B6</button>
#             <button id="bl_{uid}" class="pg-btn">\u23ED</button>
#           </div>
#         </div>'''

#     ui.html(f'''<div>
#       <table class="dtbl" style="width:100%"><thead><tr>{col_heads}</tr></thead>
#       <tbody id="tbody_{uid}">{first_page}</tbody></table>{nav}</div>''')

#     # JS only needed for page switching (page 1 is already rendered)
#     if total_pages > 1:
#         pages_json = json.dumps(pages_html)
#         ui.run_javascript(f'''(function _init_{uid}(){{
#           var el=document.getElementById('tbody_{uid}');
#           if(!el){{setTimeout(_init_{uid},200);return;}}
#           var pages={pages_json},total={total},ps={_PAGE_SIZE},tp={total_pages},cp=0;
#           function go(p){{p=Math.max(0,Math.min(tp-1,p));cp=p;
#             el.innerHTML=pages[p];
#             var s=p*ps+1,e=Math.min((p+1)*ps,total);
#             var i=document.getElementById('info_{uid}');
#             if(i)i.textContent='Showing '+s+'\\u2013'+e+' of '+total.toLocaleString();
#             var l=document.getElementById('pglbl_{uid}');
#             if(l)l.textContent=(p+1)+' / '+tp;}}
#           var bf=document.getElementById('bf_{uid}'),bp=document.getElementById('bp_{uid}'),
#               bn=document.getElementById('bn_{uid}'),bl=document.getElementById('bl_{uid}');
#           if(bf)bf.onclick=function(){{go(0);}};if(bp)bp.onclick=function(){{go(cp-1);}};
#           if(bn)bn.onclick=function(){{go(cp+1);}};if(bl)bl.onclick=function(){{go(tp-1);}};
#         }})();''')


# def show_detail(fa, state):
#     s = fa.stats
#     if not s:
#         notify("No data", "warning"); return
#     if not fa.ensure_grid():
#         notify("Could not load grid data", "negative"); return

#     nominal_mm = fa.nominal_in * 25.4
#     min_mm = fa.minimum_mm if fa.minimum_mm > 0 else None
#     full_stats = calculate_cleanliness(
#         fa.grid_file.grid_data, nominal_mm, min_mm,
#         fa.grid_file.row_labels, fa.grid_file.col_labels,
#     )
#     detail = {"s": full_stats}

#     with ui.dialog() as dlg, ui.card().classes("detail-dlg-card").style(
#         "width:580px;max-width:94vw;max-height:88vh;padding:0;"
#         "display:flex;flex-direction:column;overflow:hidden;border-radius:10px"
#     ):
#         # ── Header ───────────────────────────────────────────────────
#         with ui.element("div").style(
#             "background:var(--c-primary);color:#fff;padding:10px 20px;"
#             "display:flex;align-items:center;justify-content:space-between;"
#             "flex-shrink:0;width:100%;box-sizing:border-box"
#         ):
#             with ui.column().classes("gap-0"):
#                 ui.label(fa.filename).style("font-size:1.05rem;font-weight:600;letter-spacing:-.2px")
#                 ui.label(f"Grid: {fa.size_str}").style("font-size:.74rem;opacity:.65")
#             ui.button(icon="close", on_click=dlg.close).props("flat dense round").style("color:#fff")

#         # ── Settings bar ─────────────────────────────────────────────
#         with ui.element("div").style(
#             "background:var(--c-card);border-bottom:1px solid var(--c-border);"
#             "padding:6px 20px;display:flex;align-items:center;gap:8px;"
#             "flex-shrink:0"
#         ):
#             # Recalc function (called automatically on any change)
#             def _recalc():
#                 fa.pipe_type = pt_sel.value
#                 fa.joint_type = jt_sel.value
#                 fa.nominal_in = nom_inp.value or fa.nominal_in
#                 fa.minimum_mm = min_inp.value or 0.0
#                 if fa.file_id:
#                     update_file(fa.file_id, pipe_type=fa.pipe_type,
#                                 joint_type=fa.joint_type, nominal_in=fa.nominal_in,
#                                 minimum_mm=fa.minimum_mm)
#                 fa.recalculate_and_persist()
#                 nm = fa.nominal_in * 25.4
#                 mm = fa.minimum_mm if fa.minimum_mm > 0 else None
#                 detail["s"] = calculate_cleanliness(
#                     fa.grid_file.grid_data, nm, mm,
#                     fa.grid_file.row_labels, fa.grid_file.col_labels,
#                 )
#                 body_area.refresh()

#             ui.label("Pipe").style("font-size:.7rem;color:var(--c-muted);font-weight:600")
#             pt_sel = ui.select(
#                 get_pipe_types(), value=fa.pipe_type,
#             ).props("dense outlined").style("min-width:100px;max-width:130px").classes("tb-select")
#             jt_sel = ui.select(
#                 get_joint_types(fa.pipe_type), value=fa.joint_type,
#             ).props("dense outlined").style("min-width:60px;max-width:90px").classes("tb-select-sm")
#             jt_sel.set_visibility(len(get_joint_types(fa.pipe_type)) > 1)
#             def _pt_ch(e):
#                 jts = get_joint_types(e.value)
#                 jt_sel.options = jts; jt_sel.value = jts[0]
#                 jt_sel.set_visibility(len(jts) > 1)
#                 nom_inp.value = round(get_nominal(state.presets, state.manufacturer, e.value, jts[0]), 4)
#                 _recalc()
#             pt_sel.on_value_change(_pt_ch)
#             def _jt_ch(e):
#                 nom_inp.value = round(get_nominal(state.presets, state.manufacturer, pt_sel.value, e.value), 4)
#                 _recalc()
#             jt_sel.on_value_change(_jt_ch)

#             sep()
#             ui.label("Nom").style("font-size:.7rem;color:var(--c-muted);font-weight:600")
#             nom_inp = ui.number(
#                 value=round(fa.nominal_in, 4), step=0.001, min=0,
#             ).props("dense outlined").style("width:70px").classes("tb-num dlg-input")
#             ui.label("in").style("font-size:.7rem;color:var(--c-muted)")
#             nom_inp.on("blur", lambda _: _recalc())
#             nom_inp.on("keydown.enter", lambda _: _recalc())

#             sep()
#             ui.label("Min Real").style("font-size:.7rem;color:var(--c-muted);font-weight:600")
#             min_inp = ui.number(
#                 value=fa.minimum_mm if fa.minimum_mm > 0 else None,
#                 placeholder="\u2014", step=0.1, min=0,
#             ).props("dense outlined").style("width:64px").classes("tb-num dlg-input")
#             ui.label("mm").style("font-size:.7rem;color:var(--c-muted)")
#             min_inp.on("blur", lambda _: _recalc())
#             min_inp.on("keydown.enter", lambda _: _recalc())

#         # ── Scrollable body ──────────────────────────────────────────
#         @ui.refreshable
#         def body_area():
#             s = detail["s"]
#             nom_mm = fa.nominal_in * 25.4

#             with ui.element("div").style(
#                 "flex:1;overflow-y:scroll;overflow-x:hidden;padding:14px 20px;"
#                 "width:100%;box-sizing:border-box;min-width:0"
#             ):
#               with ui.element("div").style("width:100%;overflow:hidden"):

#                 # Hero row
#                 with ui.element("div").style(
#                     "display:flex;align-items:center;gap:16px;margin-bottom:14px"
#                 ):
#                     with ui.element("div").style("text-align:center;min-width:90px"):
#                         ui.label(f"{s.quality_pct:.1f}%").style(
#                             f"font-size:2rem;font-weight:800;color:{qcolor(s.quality_pct)};line-height:1"
#                         )
#                         st = s.status
#                         bc = {"good": "background:#dcfce7;color:#166534",
#                               "warning": "background:#fef3c7;color:#92400e",
#                               "fail": "background:#fee2e2;color:#991b1b"}.get(st, "")
#                         ui.html(f'<span style="display:inline-block;padding:2px 10px;border-radius:99px;font-size:.66rem;font-weight:700;text-transform:uppercase;margin-top:4px;{bc}">{st.upper()}</span>')

#                     ui.element("div").style("width:1px;height:50px;background:var(--c-border)")

#                     with ui.element("div").style("flex:1"):
#                         facts = [
#                             f"<b>{s.total_cells:,}</b> total cells",
#                             f"<b>{s.valid_cells:,}</b> valid ({_pct(s.valid_cells, s.total_cells)})",
#                             f"<b>{s.total_filtered:,}</b> filtered ({_pct(s.total_filtered, s.total_cells)})",
#                         ]
#                         if s.min_value is not None:
#                             facts.append(f"Range: <b>{s.min_value:.2f}</b> \u2013 <b>{s.max_value:.2f}</b> mm (mean <b>{s.mean_value:.2f}</b>)")
#                         if nom_mm > 0:
#                             facts.append(f'Nominal: <b>{fa.nominal_in:.3f}"</b> ({nom_mm:.1f} mm)')
#                         if fa.minimum_mm > 0:
#                             facts.append(f"Min real: <b>{fa.minimum_mm:.1f}</b> mm")
#                         ui.html('<div style="font-size:.8rem;color:var(--c-text);line-height:1.7">' + "<br>".join(facts) + "</div>")

#                 # Cell composition (constrained width)
#                 with ui.element("div").style(
#                     "background:var(--c-card);border:1px solid var(--c-border);"
#                     "border-radius:8px;padding:10px 14px;margin-bottom:12px;"
#                     "max-width:460px"
#                 ):
#                     ui.label("Cell Composition").style(
#                         "font-size:.7rem;font-weight:700;color:var(--c-primary);"
#                         "text-transform:uppercase;letter-spacing:.4px;margin-bottom:4px"
#                     )
#                     # Split above into normal vs infinite
#                     above_normal = above_inf = 0
#                     if s.problem_cells:
#                         for pc in s.problem_cells:
#                             if pc.issue == "above":
#                                 if pc.value >= _INFINITE_THRESHOLD:
#                                     above_inf += 1
#                                 else:
#                                     above_normal += 1
#                     rows = [
#                         ("Valid cells",           s.valid_cells,     s.total_cells, "var(--c-good)", "&#x2713;"),
#                         ("Empty / zero",          s.empty_or_zero,   s.total_cells, "#94a3b8",       "&#x25CB;"),
#                         ("Negative",              s.negative_values, s.total_cells, "var(--c-warn)", "&#x2212;"),
#                         ("Above max",             above_normal,      s.total_cells, "var(--c-warn)", "&#x2191;"),
#                         ("Infinite (\u22651000)",  above_inf,         s.total_cells, "#7c3aed",       "&#x221E;"),
#                         ("Below min real",        s.below_minimum,   s.total_cells, "var(--c-fail)", "&#x2193;"),
#                     ]
#                     ui.html("".join(
#                         _stat_row_html(lbl, cnt, tot, clr, ico)
#                         for lbl, cnt, tot, clr, ico in rows if cnt > 0 or lbl == "Valid cells"
#                     ))

#                 # Tabs
#                 with ui.tabs().props(
#                     "dense inline-label no-caps active-color=primary indicator-color=primary"
#                 ).classes("w-full").style("border-bottom:2px solid var(--c-border);margin-bottom:6px;width:100%") as tabs:
#                     t_prob = ui.tab("Problems", icon="warning")
#                     t_break = ui.tab("Breakdown", icon="analytics")
#                     t_bmin = ui.tab("Below Min Real", icon="arrow_downward")

#                 with ui.tab_panels(tabs, value=t_prob).props(':animated="false"').classes("w-full").style(
#                     "min-height:200px;width:100%"
#                 ):
#                     with ui.tab_panel(t_prob).style("padding:4px 0;width:100%"):
#                         _tab_problems(s)
#                     with ui.tab_panel(t_break).style("padding:4px 0;width:100%"):
#                         _tab_breakdown(fa, s)
#                     with ui.tab_panel(t_bmin).style("padding:4px 0;width:100%"):
#                         _tab_below_min(fa, s)

#         body_area()

#     dlg.open()


# # ── Tab: Problems ────────────────────────────────────────────────────────────

# def _tab_problems(s):
#     if not s.problem_cells:
#         with ui.element("div").style("text-align:center;padding:20px"):
#             ui.icon("check_circle", size="32px").style("color:var(--c-good)")
#             ui.label("No problem cells found").style("color:var(--c-muted);margin-top:4px;font-size:.82rem")
#         return

#     groups = {}
#     for pc in s.problem_cells:
#         if pc.issue == "above":
#             k = "infinite" if pc.value >= _INFINITE_THRESHOLD else "above"
#         else:
#             k = pc.issue
#         groups.setdefault(k, []).append(pc)

#     issue_meta = {
#         "empty":     ("Empty / Zero",               "var(--c-muted)",  "radio_button_unchecked"),
#         "negative":  ("Negative Values",             "var(--c-warn)",   "remove_circle_outline"),
#         "above":     ("Above Max (<1000)",           "var(--c-warn)",   "arrow_upward"),
#         "infinite":  ("Infinite Values (\u22651000)", "#7c3aed",         "all_inclusive"),
#         "below_min": ("Below Min Real",              "var(--c-fail)",   "arrow_downward"),
#     }

#     with ui.element("div").style("display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px"):
#         for k, (lbl, clr, ico) in issue_meta.items():
#             cnt = len(groups.get(k, []))
#             if cnt == 0: continue
#             pct = _pct(cnt, s.total_cells)
#             with ui.element("div").style(
#                 "display:flex;align-items:center;gap:4px;padding:3px 8px;"
#                 "background:var(--c-bg);border:1px solid var(--c-border);border-radius:6px"
#             ):
#                 ui.icon(ico).style(f"font-size:14px;color:{clr}")
#                 ui.label(f"{cnt:,}").style(f"font-size:.8rem;font-weight:700;color:{clr}")
#                 ui.label(f"{lbl} ({pct})").style("font-size:.68rem;color:var(--c-muted)")

#     for k, (lbl, clr, ico) in issue_meta.items():
#         cells = groups.get(k, [])
#         if not cells: continue
#         with ui.expansion(
#             f"{lbl} \u2014 {len(cells):,} cells", icon=ico,
#         ).classes("w-full mb-1").props(
#             "dense header-class=text-weight-medium"
#             + (" default-opened" if k not in ("empty",) else "")
#         ):
#             _paginated_table(
#                 cells,
#                 [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("Issue", "")],
#                 lambda c: [
#                     (c.row_pos, ""), (c.col_pos, ""),
#                     (f"{c.value:.3f}" if c.value else "\u2014", ""),
#                     ("infinite" if c.issue == "above" and c.value >= _INFINITE_THRESHOLD
#                      else c.issue, "color:var(--c-muted)"),
#                 ],
#             )


# # ── Tab: Breakdown ───────────────────────────────────────────────────────────

# def _tab_breakdown(fa, s):
#     nom = fa.nominal_in * 25.4
#     if not s.has_nominal or nom <= 0:
#         with ui.element("div").style("text-align:center;padding:20px"):
#             ui.icon("info", size="28px").style("color:var(--c-muted)")
#             ui.label("Set a nominal thickness to see breakdown").style(
#                 "color:var(--c-muted);margin-top:4px;font-size:.82rem")
#         return

#     levels = [
#         ("<80% nominal", s.below_80_nominal, s.cells_below_80, nom * .8, "var(--c-warn)"),
#         ("<60% nominal", s.below_60_nominal, s.cells_below_60, nom * .6, "var(--c-fail)"),
#         ("<40% nominal", s.below_40_nominal, s.cells_below_40, nom * .4, "#991b1b"),
#     ]

#     with ui.element("div").style("display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px"):
#         for lbl, cnt, _, thresh, clr in levels:
#             pct = _pct(cnt, s.valid_cells)
#             with ui.element("div").style(
#                 "display:flex;align-items:center;gap:5px;padding:3px 10px;"
#                 "background:var(--c-bg);border:1px solid var(--c-border);border-radius:6px"
#             ):
#                 ui.label(f"{cnt:,}").style(f"font-size:.82rem;font-weight:700;color:{clr}")
#                 ui.label(f"{lbl} ({pct})").style("font-size:.7rem;color:var(--c-muted)")

#     for lbl, cnt, cells, thresh, clr in levels:
#         if not cells: continue
#         with ui.expansion(
#             f"{lbl}: {len(cells):,} cells (< {thresh:.2f} mm)", icon="analytics",
#         ).classes("w-full mb-1").props("dense header-class=text-weight-medium"):
#             _paginated_table(
#                 cells,
#                 [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("% of Nominal", "")],
#                 lambda c, n=nom: [
#                     (c.row_pos, ""), (c.col_pos, ""),
#                     (f"{c.value:.3f}", ""),
#                     (f"{c.value/n*100:.1f}%", f"color:{qcolor(c.value/n*100)};font-weight:600"),
#                 ],
#             )


# # ── Tab: Below Min Real ──────────────────────────────────────────────────────

# def _tab_below_min(fa, s):
#     if fa.minimum_mm <= 0:
#         with ui.element("div").style("text-align:center;padding:20px"):
#             ui.icon("tune", size="28px").style("color:var(--c-muted)")
#             ui.label("No minimum real threshold set").style(
#                 "color:var(--c-muted);margin-top:4px;font-size:.82rem")
#             ui.label('Set a value in "Min Real" above and click Recalculate.').style(
#                 "color:var(--c-muted);font-size:.76rem;margin-top:2px")
#         return

#     below_cells = [pc for pc in (s.problem_cells or []) if pc.issue == "below_min"]
#     cnt = len(below_cells)
#     pct = _pct(cnt, s.valid_cells)
#     nom_mm = fa.nominal_in * 25.4

#     with ui.element("div").style(
#         "background:var(--c-bg);border:1px solid var(--c-border);"
#         "border-radius:8px;padding:10px 14px;margin-bottom:8px"
#     ):
#         with ui.element("div").style("display:flex;align-items:center;gap:16px;flex-wrap:wrap"):
#             with ui.element("div"):
#                 ui.label(f"{cnt:,}").style("font-size:1.3rem;font-weight:800;color:var(--c-fail);line-height:1")
#                 ui.label("cells below min real").style("font-size:.68rem;color:var(--c-muted)")
#             ui.element("div").style("width:1px;height:28px;background:var(--c-border)")
#             ui.html(
#                 f'<span style="font-size:.78rem;color:var(--c-text)">'
#                 f'Threshold: <b>{fa.minimum_mm:.1f} mm</b> \u00B7 {pct} of valid cells \u00B7 '
#                 f'Nominal: {fa.nominal_in:.3f}" ({nom_mm:.1f} mm)</span>'
#             )

#     if not below_cells:
#         with ui.element("div").style("text-align:center;padding:16px"):
#             ui.icon("check_circle", size="28px").style("color:var(--c-good)")
#             ui.label("All cells are above the minimum real threshold").style(
#                 "color:var(--c-muted);margin-top:4px;font-size:.82rem")
#         return

#     _paginated_table(
#         below_cells,
#         [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("% of Nominal", ""), ("Deficit (mm)", "")],
#         lambda c, n=nom_mm, m=fa.minimum_mm: [
#             (c.row_pos, ""),
#             (c.col_pos, ""),
#             (f"{c.value:.3f}", "font-weight:600;color:var(--c-fail)"),
#             (f"{c.value/n*100:.1f}%" if n > 0 else "\u2014",
#              f"color:{qcolor(c.value/n*100) if n > 0 else 'var(--c-muted)'};font-weight:600"),
#             (f"{m - c.value:.3f}", "color:var(--c-fail)"),
#         ],
#     )


# # ═══════════════════════════════════════════════════════════════════════════════
# # Presets Management Dialog
# # ═══════════════════════════════════════════════════════════════════════════════

# def show_presets_dialog(state):
#     with ui.dialog() as dlg, ui.card().style(
#         "width:700px;max-width:95vw;max-height:90vh;overflow:auto;padding:20px"
#     ):
#         @ui.refreshable
#         def content():
#             ui.label("Manage Presets").style("font-size:1.1rem;font-weight:700;color:var(--c-primary)")
#             ui.label(
#                 "Edit manufacturer nominal wall thicknesses. Built-in manufacturers cannot be deleted."
#             ).style("font-size:.82rem;color:var(--c-muted);margin-bottom:12px")

#             with ui.row().classes("items-center gap-2 mb-3"):
#                 new_name = ui.input(placeholder="New manufacturer name").props("dense outlined").style("min-width:180px")
#                 def _add():
#                     name = new_name.value.strip()
#                     if not name: notify("Enter a name", "warning"); return
#                     if name in state.presets: notify("Already exists", "warning"); return
#                     add_manufacturer(state.presets, name)
#                     save_presets(state.presets)
#                     content.refresh()
#                     notify(f"Added {name}")
#                 ui.button("Add", icon="add", on_click=_add).props("dense unelevated color=primary size=sm")

#             for mfr_name in list(state.presets.keys()):
#                 mfr_data = state.presets[mfr_name]
#                 is_builtin = mfr_name in BUILT_IN_MANUFACTURERS

#                 with ui.expansion(
#                     mfr_name + (" (built-in)" if is_builtin else ""), icon="factory"
#                 ).classes("w-full mb-2").props("dense"):

#                     p = ['<table class="preset-tbl"><thead><tr>',
#                          '<th>Pipe Type</th><th>Joint</th><th>Nominal (in)</th><th>Ext Dia (in)</th>',
#                          '</tr></thead><tbody>']
#                     for pt_name, joints in mfr_data.items():
#                         for jt_name, vals in joints.items():
#                             p.append(
#                                 f"<tr><td>{pt_name}</td><td>{jt_name}</td>"
#                                 f"<td>{vals.get('nominal_wall_in', '?')}</td>"
#                                 f"<td>{vals.get('external_diameter_in', '?')}</td></tr>"
#                             )
#                     p.append("</tbody></table>")
#                     ui.html("".join(p))
#                     gap()

#                     ui.label("Edit").style("font-size:.82rem;font-weight:600;color:var(--c-primary)")
#                     for pt_name in list(mfr_data.keys()):
#                         for jt_name in list(mfr_data[pt_name].keys()):
#                             cur = mfr_data[pt_name][jt_name]
#                             with ui.row().classes("items-center gap-2 mb-1"):
#                                 ui.label(f"{PIPE_TYPE_CODES.get(pt_name, pt_name)} / {jt_name}").style(
#                                     "font-size:.82rem;min-width:100px"
#                                 )
#                                 ni = ui.number(value=cur.get("nominal_wall_in", 1.0),
#                                                step=0.001, min=0, label="Nom").props("dense outlined").style("width:100px")
#                                 di = ui.number(value=cur.get("external_diameter_in", 21.25),
#                                                step=0.01, min=0, label="Dia").props("dense outlined").style("width:100px")
#                                 def _sv(m=mfr_name, p2=pt_name, j=jt_name, n=ni, d=di):
#                                     state.presets[m][p2][j]["nominal_wall_in"] = n.value
#                                     state.presets[m][p2][j]["external_diameter_in"] = d.value
#                                     save_presets(state.presets)
#                                     notify(f"Saved {m} {PIPE_TYPE_CODES.get(p2, p2)}/{j}")
#                                 ui.button(icon="save", on_click=_sv).props("flat dense round size=sm color=primary")

#                     if not is_builtin:
#                         gap()
#                         def _del_mfr(m=mfr_name):
#                             delete_manufacturer(state.presets, m)
#                             save_presets(state.presets)
#                             content.refresh()
#                             notify(f"Deleted {m}")
#                         ui.button(f"Delete {mfr_name}", icon="delete", on_click=_del_mfr).props(
#                             "flat dense color=red size=sm"
#                         )

#         content()
#         gap(12)
#         with ui.row().classes("w-full justify-end"):
#             ui.button("Close", on_click=dlg.close).props("flat dense")

#     dlg.open()





















"""Dialog views — upload, file detail, presets management."""

from nicegui import ui, events

from ui_common import notify, qcolor, gap, sep
from models import FileAnalysis, stats_to_dict
from core import calculate_cleanliness, calculate_stats_fast, parse_file_bytes
from core.presets import (
    load_presets, save_presets, get_nominal, get_pipe_types,
    get_joint_types, detect_pipe_type,
    detect_joint_type, add_manufacturer, delete_manufacturer,
    PIPE_TYPE_CODES, BUILT_IN_MANUFACTURERS,
)
from core.storage import add_file, update_file


# ═══════════════════════════════════════════════════════════════════════════════
# Upload Dialog
# ═══════════════════════════════════════════════════════════════════════════════

def show_upload_dialog(state, body_refresh):
    upload_log = []

    with ui.dialog().props("persistent") as dlg, ui.card().style(
        "width:700px;max-width:95vw;padding:25px"
    ):
        ui.label("Upload Files").style("font-size:1.25rem;font-weight:600;color:var(--c-text)")
        ui.label("Select CSV or Excel files. Files are auto-processed on upload.").style(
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
                summary = f"{ok_count} loaded"
                if err_count:
                    summary += f", {err_count} errors"
                ui.label(summary).style("font-size:.98rem;color:var(--c-muted);margin-top:8px")

        async def _on_upload(e: events.UploadEventArguments):
            fname = e.name
            try:
                content = e.content.read()
                gf = parse_file_bytes(fname, content)
                if not gf.is_valid:
                    upload_log.append((fname, "error", gf.error or "Parse error"))
                    log_area.refresh()
                    return

                pt = detect_pipe_type(fname) or "Main Tube"
                jt = detect_joint_type(fname) or ("Standard" if pt != "Main Tube" else "Slick")
                nom = get_nominal(state.presets, state.manufacturer, pt, jt)

                nominal_mm = nom * 25.4
                stats = calculate_stats_fast(gf.grid_data, nominal_mm, None)
                stats_d = stats_to_dict(stats)

                fid = add_file(
                    state.session_id, fname, gf.grid_data,
                    gf.row_labels, gf.col_labels, gf.rows, gf.cols,
                    gf.file_size_kb, manufacturer=state.manufacturer,
                    pipe_type=pt, joint_type=jt, nominal_in=nom,
                    stats=stats_d,
                )

                fa = FileAnalysis(
                    filename=fname, grid_file=gf,
                    manufacturer=state.manufacturer,
                    pipe_type=pt, joint_type=jt, nominal_in=nom,
                    file_id=fid, stats=stats,
                )
                state.files.append(fa)
                upload_log.append((fname, "ok", f"{gf.rows}×{gf.cols}"))
            except Exception as ex:
                upload_log.append((fname, "error", str(ex)[:60]))

            log_area.refresh()

        ui.upload(
            on_upload=_on_upload, auto_upload=True, multiple=True,
        ).props(
            'accept=".csv,.xlsx,.xls" color=primary label="Choose Files" flat'
        ).style("width:100%").classes("upload-dlg-widget")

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
            ui.button("Done", on_click=_close).props(
                "unelevated color=primary no-caps"
            ).style("min-width:100px")

    dlg.open()


# ═══════════════════════════════════════════════════════════════════════════════
# Detail Dialog — Complete file analysis view
# ═══════════════════════════════════════════════════════════════════════════════

_PAGE_SIZE = 50
_INFINITE_THRESHOLD = 1000  # values >= this treated as sensor error / infinite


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


def _paginated_table(cells, columns, row_fn):
    total = len(cells)
    if total == 0:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("check_circle", size="35px").style("color:var(--c-good)")
            ui.label("No cells in this category").style(
                "color:var(--c-muted);margin-top:5px;font-size:1rem"
            )
        return

    import uuid, json
    uid = uuid.uuid4().hex[:8]

    col_heads = "".join(f'<th>{c[0]}</th>' for c in columns)
    all_rows = []
    for c in cells:
        tds = row_fn(c)
        row = "".join(f'<td style="{s}">{h}</td>' for h, s in tds)
        all_rows.append(f"<tr>{row}</tr>")

    total_pages = max(1, (total + _PAGE_SIZE - 1) // _PAGE_SIZE)
    pages_html = []
    for p in range(total_pages):
        a, b = p * _PAGE_SIZE, min((p + 1) * _PAGE_SIZE, total)
        pages_html.append("".join(all_rows[a:b]))

    # Page 1 is rendered directly in HTML — works even in hidden tabs
    first_page = pages_html[0]
    info_text = f"Showing 1\u2013{min(_PAGE_SIZE, total)} of {total:,}"
    lbl_text = f"1 / {total_pages}"

    nav = ""
    if total_pages > 1:
        nav = f'''
        <div style="display:flex;align-items:center;justify-content:space-between;padding:4px 0;margin-top:2px">
          <span id="info_{uid}" style="font-size:.88rem;color:var(--c-muted)">{info_text}</span>
          <div style="display:flex;align-items:center;gap:3px">
            <button id="bf_{uid}" class="pg-btn">\u23EE</button>
            <button id="bp_{uid}" class="pg-btn">\u25C0</button>
            <span id="pglbl_{uid}" style="font-size:.9rem;font-weight:600;min-width:60px;text-align:center">{lbl_text}</span>
            <button id="bn_{uid}" class="pg-btn">\u25B6</button>
            <button id="bl_{uid}" class="pg-btn">\u23ED</button>
          </div>
        </div>'''

    ui.html(f'''<div>
      <table class="dtbl" style="width:100%"><thead><tr>{col_heads}</tr></thead>
      <tbody id="tbody_{uid}">{first_page}</tbody></table>{nav}</div>''')

    # JS only needed for page switching (page 1 is already rendered)
    if total_pages > 1:
        pages_json = json.dumps(pages_html)
        ui.run_javascript(f'''(function _init_{uid}(){{
          var el=document.getElementById('tbody_{uid}');
          if(!el){{setTimeout(_init_{uid},200);return;}}
          var pages={pages_json},total={total},ps={_PAGE_SIZE},tp={total_pages},cp=0;
          function go(p){{p=Math.max(0,Math.min(tp-1,p));cp=p;
            el.innerHTML=pages[p];
            var s=p*ps+1,e=Math.min((p+1)*ps,total);
            var i=document.getElementById('info_{uid}');
            if(i)i.textContent='Showing '+s+'\\u2013'+e+' of '+total.toLocaleString();
            var l=document.getElementById('pglbl_{uid}');
            if(l)l.textContent=(p+1)+' / '+tp;}}
          var bf=document.getElementById('bf_{uid}'),bp=document.getElementById('bp_{uid}'),
              bn=document.getElementById('bn_{uid}'),bl=document.getElementById('bl_{uid}');
          if(bf)bf.onclick=function(){{go(0);}};if(bp)bp.onclick=function(){{go(cp-1);}};
          if(bn)bn.onclick=function(){{go(cp+1);}};if(bl)bl.onclick=function(){{go(tp-1);}};
        }})();''')


# def show_detail(fa, state):
def show_detail(fa, state, on_close=None):
    s = fa.stats
    if not s:
        notify("No data", "warning"); return
    if not fa.ensure_grid():
        notify("Could not load grid data", "negative"); return

    nominal_mm = fa.nominal_in * 25.4
    min_mm = fa.minimum_mm if fa.minimum_mm > 0 else None
    full_stats = calculate_cleanliness(
        fa.grid_file.grid_data, nominal_mm, min_mm,
        fa.grid_file.row_labels, fa.grid_file.col_labels,
    )
    detail = {"s": full_stats}

    with ui.dialog() as dlg, ui.card().classes("detail-dlg-card").style(
        "width:725px;max-width:94vw;max-height:88vh;padding:0;"
        "display:flex;flex-direction:column;overflow:hidden;border-radius:12px"
    ):
        # ── Header ───────────────────────────────────────────────────
        with ui.element("div").style(
            "background:var(--c-primary);color:#fff;padding:12px 25px;"
            "display:flex;align-items:center;justify-content:space-between;"
            "flex-shrink:0;width:100%;box-sizing:border-box"
        ):
            with ui.column().classes("gap-0"):
                ui.label(fa.filename).style("font-size:1.31rem;font-weight:600;letter-spacing:-.2px")
                ui.label(f"Grid: {fa.size_str}").style("font-size:.93rem;opacity:.65")
            # ui.button(icon="close", on_click=dlg.close).props("flat dense round").style("color:#fff")
            def _close_detail():
                dlg.close()
                if on_close:
                    on_close()
            ui.button(icon="close", on_click=_close_detail).props("flat dense round").style("color:#fff")

        # ── Settings bar ─────────────────────────────────────────────
        # ── Settings bar ─────────────────────────────────────────────
        with ui.element("div").style(
            "background:var(--c-card);border-bottom:1px solid var(--c-border);"
            "padding:8px 25px;display:flex;align-items:center;gap:10px;"
            "flex-shrink:0;width:100%;box-sizing:border-box;justify-content:center"
        ):
            # Recalc function (called automatically on any change)
            def _recalc():
                fa.pipe_type = pt_sel.value
                fa.joint_type = jt_sel.value
                fa.nominal_in = nom_inp.value or fa.nominal_in
                fa.minimum_mm = min_inp.value or 0.0
                if fa.file_id:
                    update_file(fa.file_id, pipe_type=fa.pipe_type,
                                joint_type=fa.joint_type, nominal_in=fa.nominal_in,
                                minimum_mm=fa.minimum_mm)
                fa.recalculate_and_persist()
                nm = fa.nominal_in * 25.4
                mm = fa.minimum_mm if fa.minimum_mm > 0 else None
                detail["s"] = calculate_cleanliness(
                    fa.grid_file.grid_data, nm, mm,
                    fa.grid_file.row_labels, fa.grid_file.col_labels,
                )
                body_area.refresh()

            ui.label("Pipe").style("font-size:.88rem;color:var(--c-muted);font-weight:600")
            pt_sel = ui.select(
                get_pipe_types(), value=fa.pipe_type,
            ).props("dense outlined").style("min-width:125px;max-width:162px").classes("tb-select")
            jt_sel = ui.select(
                get_joint_types(fa.pipe_type), value=fa.joint_type,
            ).props("dense outlined").style("min-width:75px;max-width:112px").classes("tb-select-sm")
            jt_sel.set_visibility(len(get_joint_types(fa.pipe_type)) > 1)
            def _pt_ch(e):
                jts = get_joint_types(e.value)
                jt_sel.options = jts; jt_sel.value = jts[0]
                jt_sel.set_visibility(len(jts) > 1)
                nom_inp.value = round(get_nominal(state.presets, state.manufacturer, e.value, jts[0]), 4)
                ui.timer(0.05, _recalc, once=True)
            pt_sel.on_value_change(_pt_ch)
            def _jt_ch(e):
                nom_inp.value = round(get_nominal(state.presets, state.manufacturer, pt_sel.value, e.value), 4)
                ui.timer(0.05, _recalc, once=True)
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
                placeholder="\u2014", step=0.1, min=0,
            ).props("dense outlined").style("width:80px").classes("tb-num dlg-input")
            ui.label("mm").style("font-size:.88rem;color:var(--c-muted)")
            min_inp.on("blur", lambda _: _recalc())
            min_inp.on("keydown.enter", lambda _: _recalc())

        # ── Scrollable body ──────────────────────────────────────────
        @ui.refreshable
        def body_area():
            s = detail["s"]
            nom_mm = fa.nominal_in * 25.4

            with ui.element("div").style(
                "flex:1;overflow-y:scroll;overflow-x:hidden;padding:18px 25px;"
                "width:100%;box-sizing:border-box;min-width:0"
            ):
              with ui.element("div").style("width:100%;overflow:hidden"):

                # Hero row
                # with ui.element("div").style(
                #     "display:flex;align-items:center;gap:20px;margin-bottom:18px"
                # ):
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
                            facts.append(f"Range: <b>{s.min_value:.2f}</b> \u2013 <b>{s.max_value:.2f}</b> mm (mean <b>{s.mean_value:.2f}</b>)")
                        if nom_mm > 0:
                            facts.append(f'Nominal: <b>{fa.nominal_in:.3f}"</b> ({nom_mm:.1f} mm)')
                        if fa.minimum_mm > 0:
                            facts.append(f"Min real: <b>{fa.minimum_mm:.1f}</b> mm")
                        ui.html('<div style="font-size:1rem;color:var(--c-text);line-height:1.7">' + "<br>".join(facts) + "</div>")

                # Cell composition (constrained width)
                # with ui.element("div").style(
                #     "background:var(--c-card);border:1px solid var(--c-border);"
                #     "border-radius:10px;padding:12px 18px;margin-bottom:15px;"
                #     "max-width:575px"
                # ):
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
                    if s.problem_cells:
                        for pc in s.problem_cells:
                            if pc.issue == "above":
                                if pc.value >= _INFINITE_THRESHOLD:
                                    above_inf += 1
                                else:
                                    above_normal += 1
                    rows = [
                        ("Valid cells",           s.valid_cells,     s.total_cells, "var(--c-good)", "&#x2713;"),
                        ("Empty / zero",          s.empty_or_zero,   s.total_cells, "#94a3b8",       "&#x25CB;"),
                        ("Negative",              s.negative_values, s.total_cells, "var(--c-warn)", "&#x2212;"),
                        ("Above max",             above_normal,      s.total_cells, "var(--c-warn)", "&#x2191;"),
                        ("Infinite (\u22651000)",  above_inf,         s.total_cells, "#7c3aed",       "&#x221E;"),
                        ("Below min real",        s.below_minimum,   s.total_cells, "var(--c-fail)", "&#x2193;"),
                    ]
                    ui.html("".join(
                        _stat_row_html(lbl, cnt, tot, clr, ico)
                        for lbl, cnt, tot, clr, ico in rows if cnt > 0 or lbl == "Valid cells"
                    ))

                # Tabs
                with ui.tabs().props(
                    "dense inline-label no-caps active-color=primary indicator-color=primary"
                ).classes("w-full").style("border-bottom:2px solid var(--c-border);margin-bottom:8px;width:100%") as tabs:
                    t_prob = ui.tab("Problems", icon="warning")
                    t_break = ui.tab("Breakdown", icon="analytics")
                    t_bmin = ui.tab("Below Min Real", icon="arrow_downward")

                with ui.tab_panels(tabs, value=t_prob).props(':animated="false"').classes("w-full").style(
                    "min-height:250px;width:100%"
                ):
                    with ui.tab_panel(t_prob).style("padding:5px 0;width:100%"):
                        _tab_problems(s)
                    with ui.tab_panel(t_break).style("padding:4px 0;width:100%"):
                        _tab_breakdown(fa, s)
                    with ui.tab_panel(t_bmin).style("padding:4px 0;width:100%"):
                        _tab_below_min(fa, s)

        body_area()

    dlg.open()


# ── Tab: Problems ────────────────────────────────────────────────────────────

def _tab_problems(s):
    if not s.problem_cells:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("check_circle", size="40px").style("color:var(--c-good)")
            ui.label("No problem cells found").style("color:var(--c-muted);margin-top:5px;font-size:1.03rem")
        return

    groups = {}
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
        "infinite":  ("Infinite Values (\u22651000)", "#7c3aed",         "all_inclusive"),
        "below_min": ("Below Min Real",              "var(--c-fail)",   "arrow_downward"),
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

    for k, (lbl, clr, ico) in issue_meta.items():
        cells = groups.get(k, [])
        if not cells: continue
        with ui.expansion(
            f"{lbl} \u2014 {len(cells):,} cells", icon=ico,
        ).classes("w-full mb-1").props(
            "dense header-class=text-weight-medium"
            + (" default-opened" if k not in ("empty",) else "")
        ):
            _paginated_table(
                cells,
                [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("Issue", "")],
                lambda c: [
                    (c.row_pos, ""), (c.col_pos, ""),
                    (f"{c.value:.3f}" if c.value else "\u2014", ""),
                    ("infinite" if c.issue == "above" and c.value >= _INFINITE_THRESHOLD
                     else c.issue, "color:var(--c-muted)"),
                ],
            )


# ── Tab: Breakdown ───────────────────────────────────────────────────────────

def _tab_breakdown(fa, s):
    nom = fa.nominal_in * 25.4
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
        for lbl, cnt, _, thresh, clr in levels:
            pct = _pct(cnt, s.valid_cells)
            with ui.element("div").style(
                "display:flex;align-items:center;gap:6px;padding:4px 12px;"
                "background:var(--c-bg);border:1px solid var(--c-border);border-radius:8px"
            ):
                ui.label(f"{cnt:,}").style(f"font-size:1.03rem;font-weight:700;color:{clr}")
                ui.label(f"{lbl} ({pct})").style("font-size:.88rem;color:var(--c-muted)")

    for lbl, cnt, cells, thresh, clr in levels:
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

# def _tab_below_min(fa, s):
#     if fa.minimum_mm <= 0:
#         with ui.element("div").style("text-align:center;padding:25px"):
#             ui.icon("tune", size="35px").style("color:var(--c-muted)")
#             ui.label("No minimum real threshold set").style(
#                 "color:var(--c-muted);margin-top:5px;font-size:1.03rem")
#             ui.label('Set a value in "Min Real" above and click Recalculate.').style(
#                 "color:var(--c-muted);font-size:.95rem;margin-top:2px")
#         return

#     below_cells = [pc for pc in (s.problem_cells or []) if pc.issue == "below_min"]
#     cnt = len(below_cells)
#     pct = _pct(cnt, s.valid_cells)
#     nom_mm = fa.nominal_in * 25.4

#     with ui.element("div").style(
#         "background:var(--c-bg);border:1px solid var(--c-border);"
#         "border-radius:10px;padding:12px 18px;margin-bottom:10px"
#     ):
#         with ui.element("div").style("display:flex;align-items:center;gap:20px;flex-wrap:wrap"):
#             with ui.element("div"):
#                 ui.label(f"{cnt:,}").style("font-size:1.63rem;font-weight:800;color:var(--c-fail);line-height:1")
#                 ui.label("cells below min real").style("font-size:.85rem;color:var(--c-muted)")
#             ui.element("div").style("width:1px;height:35px;background:var(--c-border)")
#             ui.html(
#                 f'<span style="font-size:.98rem;color:var(--c-text)">'
#                 f'Threshold: <b>{fa.minimum_mm:.1f} mm</b> \u00B7 {pct} of valid cells \u00B7 '
#                 f'Nominal: {fa.nominal_in:.3f}" ({nom_mm:.1f} mm)</span>'
#             )

#     if not below_cells:
#         with ui.element("div").style("text-align:center;padding:20px"):
#             ui.icon("check_circle", size="35px").style("color:var(--c-good)")
#             ui.label("All cells are above the minimum real threshold").style(
#                 "color:var(--c-muted);margin-top:5px;font-size:1.03rem")
#         return

#     _paginated_table(
#         below_cells,
#         [("Row (mm)", ""), ("Col (°)", ""), ("Value (mm)", ""), ("% of Nominal", ""), ("Deficit (mm)", "")],
#         lambda c, n=nom_mm, m=fa.minimum_mm: [
#             (c.row_pos, ""),
#             (c.col_pos, ""),
#             (f"{c.value:.3f}", "font-weight:600;color:var(--c-fail)"),
#             (f"{c.value/n*100:.1f}%" if n > 0 else "\u2014",
#              f"color:{qcolor(c.value/n*100) if n > 0 else 'var(--c-muted)'};font-weight:600"),
#             (f"{m - c.value:.3f}", "color:var(--c-fail)"),
#         ],
#     )



def _tab_below_min(fa, s):
    if fa.minimum_mm <= 0:
        with ui.element("div").style("text-align:center;padding:25px"):
            ui.icon("tune", size="35px").style("color:var(--c-muted)")
            ui.label("No minimum real threshold set").style(
                "color:var(--c-muted);margin-top:5px;font-size:1.03rem")
            ui.label('Set a value in "Min Real" above and click Recalculate.').style(
                "color:var(--c-muted);font-size:.95rem;margin-top:2px")
        return

    below_cells = [pc for pc in (s.problem_cells or []) if pc.issue == "below_min"]
    cnt = len(below_cells)
    pct = _pct(cnt, s.valid_cells)
    nom_mm = fa.nominal_in * 25.4

    # Load existing reviews
    reviews = {}
    if fa.file_id:
        from core.storage import get_cell_reviews
        reviews = get_cell_reviews(fa.file_id)

    reviewed_real = sum(1 for r in reviews.values() if r["is_real"])
    reviewed_not_real = sum(1 for r in reviews.values() if not r["is_real"])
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
                    f'Threshold: <b>{fa.minimum_mm:.1f} mm</b> \u00B7 '
                    f'{pct} of valid \u00B7 '
                    f'Nominal: {fa.nominal_in:.3f}\u2033 ({nom_mm:.1f} mm)</span>'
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
                        f'<b style="color:var(--c-good)">{reviewed_real}</b> real'
                        f' \u00B7 <b style="color:var(--c-fail)">{reviewed_not_real}</b> not real'
                        f' \u00B7 <span style="color:var(--c-muted)">{unreviewed} remaining</span>'
                        f'</span>'
                    )
                    # Progress bar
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
        ascan_cache = {"idx": None, "path": ""}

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
                path = ascan_inp.value.strip()
                fa.ascan_path = path
                ascan_cache["idx"] = None
                ascan_cache["path"] = ""
                if fa.file_id:
                    from core.storage import update_ascan_path
                    update_ascan_path(fa.file_id, path)
                if path:
                    notify("A-scan path saved")
            ascan_inp.on("blur", lambda _: _save_path())
            ascan_inp.on("keydown.enter", lambda _: _save_path())

            # Browse button — opens native file dialog
            async def _browse():
                import asyncio
                def _pick():
                    try:
                        import tkinter as tk
                        from tkinter import filedialog
                        root = tk.Tk()
                        root.withdraw()
                        root.attributes("-topmost", True)
                        path = filedialog.askopenfilename(
                            title="Select A-Scan TXT file",
                            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
                        )
                        root.destroy()
                        return path
                    except Exception:
                        return ""
                path = await asyncio.to_thread(_pick)
                if path:
                    ascan_inp.set_value(path)
                    _save_path()

            ui.button(icon="folder_open", on_click=_browse).props(
                "flat dense color=primary"
            ).tooltip("Browse for file")

            # Test button
            test_btn = ui.button("Test", icon="search").props(
                "unelevated color=primary no-caps size=sm"
            ).tooltip("Verify the file can be read")

            async def _index_file():
                path = ascan_inp.value.strip()
                if not path:
                    notify("Enter a file path first", "warning")
                    return
                test_btn.props("loading")
                try:
                    import asyncio
                    from core.ascan import index_ascan_file
                    idx = await asyncio.to_thread(index_ascan_file, path)
                    if idx is None:
                        notify("Could not read file — check path", "negative")
                        return
                    ascan_cache["idx"] = idx
                    ascan_cache["path"] = path
                    notify(f"Indexed {idx.count} A-scan positions")
                except Exception as e:
                    notify(f"Error: {e}", "negative")
                finally:
                    test_btn.props(remove="loading")

            test_btn.on_click(_index_file)

            ui.element("div").style("width:1px;height:24px;background:#bfdbfe")

            # Batch export button
            export_btn = ui.button("Export All PNGs", icon="save_alt").props(
                "flat no-caps size=sm color=grey-8"
            ).tooltip("Export all A-scan waveforms to a folder")

            async def _batch_export():
                if not ascan_inp.value.strip():
                    notify("Set A-scan file path first", "warning")
                    return
                import asyncio
                # Pick output folder
                def _pick_folder():
                    try:
                        import tkinter as tk
                        from tkinter import filedialog
                        root = tk.Tk()
                        root.withdraw()
                        root.attributes("-topmost", True)
                        folder = filedialog.askdirectory(title="Select folder for A-scan PNGs")
                        root.destroy()
                        return folder
                    except Exception:
                        return ""
                folder = await asyncio.to_thread(_pick_folder)
                if not folder:
                    return

                # Ensure index
                idx = ascan_cache.get("idx")
                if idx is None or ascan_cache.get("path") != fa.ascan_path:
                    from core.ascan import index_ascan_file
                    export_btn.props("loading")
                    try:
                        idx = await asyncio.to_thread(index_ascan_file, fa.ascan_path)
                        if idx is None:
                            notify("Could not read file", "negative")
                            return
                        ascan_cache["idx"] = idx
                        ascan_cache["path"] = fa.ascan_path
                    finally:
                        export_btn.props(remove="loading")

                # Do export to chosen folder
                from views.ascan_viewer import _do_batch_export_to_folder
                export_btn.props("loading")
                try:
                    await _do_batch_export_to_folder(fa, below_cells, ascan_cache, reviews, folder)
                finally:
                    export_btn.props(remove="loading")

            export_btn.on_click(_batch_export)



        # ── Cell table with review status ────────────────────────────
        _paginated_table_with_ascan(
            below_cells, fa, reviews, nom_mm, ascan_cache,   
        )


def _paginated_table_with_ascan(cells, fa, reviews, nom_mm, ascan_cache):
    """Paginated table for below-min cells with A-scan review integration."""
    from views.ascan_viewer import show_ascan_viewer
    from core.ascan import index_ascan_file, get_ascan_for_cell

    PAGE = 50
    page_state = {"p": 0}
    total = len(cells)
    max_page = max(0, (total - 1) // PAGE)

    @ui.refreshable
    def _table():
        p = page_state["p"]
        start = p * PAGE
        end = min(start + PAGE, total)
        page_cells = cells[start:end]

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
            key = (c.row_idx, c.col_idx)
            rev = reviews.get(key)
            bg = "#f8fafc" if i % 2 else "#fff"

            # Review status styling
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

                async def _open_ascan(cell=c, review=rev, cell_idx=start + i):
                    try:
                        if not fa.ascan_path:
                            notify("Set A-scan file path first", "warning")
                            return
                        idx = ascan_cache.get("idx")
                        if idx is None or ascan_cache.get("path") != fa.ascan_path:
                            import asyncio
                            spinner = ui.spinner("dots", size="sm")
                            try:
                                notify("Indexing A-scan file…", "info")
                                idx = await asyncio.to_thread(index_ascan_file, fa.ascan_path)
                                if idx is None:
                                    notify("Could not read A-scan file — check path", "negative")
                                    return
                                ascan_cache["idx"] = idx
                                ascan_cache["path"] = fa.ascan_path
                            finally:
                                spinner.delete()
                        ascan = get_ascan_for_cell(idx, cell.row_pos, cell.col_pos)
                        if ascan is None:
                            notify(f"No A-scan for ({cell.row_pos}, {cell.col_pos})", "warning")
                            return
                        show_ascan_viewer(
                            ascan=ascan, cell=cell, fa=fa,
                            existing_review=review,
                            on_review_change=lambda: _refresh_reviews(),
                            all_cells=cells,
                            current_cell_idx=cell_idx,
                            ascan_cache=ascan_cache,
                            reviews=reviews,
                        )
                    except Exception as e:
                        notify(f"A-scan error: {e}", "negative")

                ui.button(icon="show_chart", on_click=_open_ascan).props(
                    "flat dense round size=sm color=primary"
                ).tooltip("View A-Scan")

        # Pagination
        if total > PAGE:
            with ui.element("div").style(
                "display:flex;align-items:center;gap:8px;padding:8px 10px;"
                "justify-content:center;background:#f8fafc;border-radius:0 0 8px 8px"
            ):
                def _prev():
                    if page_state["p"] > 0:
                        page_state["p"] -= 1
                        _table.refresh()
                def _next():
                    if page_state["p"] < max_page:
                        page_state["p"] += 1
                        _table.refresh()
                ui.button(icon="chevron_left", on_click=_prev).props("flat dense round size=sm")
                ui.label(f"{start + 1}-{end} of {total}").style(
                    "font-size:.88rem;color:var(--c-muted);min-width:100px;text-align:center"
                )
                ui.button(icon="chevron_right", on_click=_next).props("flat dense round size=sm")

    def _refresh_reviews():
        """Reload reviews from DB and refresh the table."""
        if fa.file_id:
            from core.storage import get_cell_reviews
            reviews.clear()
            reviews.update(get_cell_reviews(fa.file_id))
        _table.refresh()

    _table()

# ═══════════════════════════════════════════════════════════════════════════════
# Presets Management Dialog
# ═══════════════════════════════════════════════════════════════════════════════

def show_presets_dialog(state):
    with ui.dialog() as dlg, ui.card().classes("detail-dlg-card").style(
        "width:780px;max-width:95vw;max-height:90vh;padding:0;"
        "display:flex;flex-direction:column;overflow:hidden;border-radius:12px"
    ):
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
                            name = new_name.value.strip()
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
                                                state.presets[m][p2][j]["nominal_wall_in"] = n.value
                                                state.presets[m][p2][j]["external_diameter_in"] = d.value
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