# """Sessions list view."""

# from datetime import datetime
# from nicegui import ui

# from ui_common import notify, gap
# from core.presets import get_manufacturers
# from core.storage import (
#     list_sessions, create_session, rename_session,
#     delete_session, get_data_dir,
# )


# def sessions_view(state, body_refresh):
#     from views.dialogs import show_presets_dialog  # lazy to avoid circular

#     all_sessions = list_sessions()

#     # ── Header ───────────────────────────────────────────────────────
#     with ui.row().classes("w-full items-center justify-between"):
#         with ui.row().classes("items-center gap-3"):
#             ui.icon("folder_open").style("font-size:26px;color:var(--c-primary);opacity:.65")
#             ui.label("Sessions").style(
#                 "font-size:1.35rem;font-weight:700;color:var(--c-primary);letter-spacing:-.3px"
#             )
#         with ui.row().classes("gap-2"):
#             ui.button("Manage Presets", icon="settings",
#                       on_click=lambda: show_presets_dialog(state)).props(
#                 "outline dense color=grey-8 no-caps"
#             ).style("min-width:148px")

#             def _new():
#                 with ui.dialog() as new_dlg, ui.card().style("padding:24px;min-width:380px"):
#                     ui.label("New Session").style("font-size:1rem;font-weight:600;color:var(--c-text)")
#                     gap(8)
#                     new_name = ui.input(
#                         label="Session name",
#                         value=f"Session {datetime.now().strftime('%b %d %H:%M')}",
#                     ).props("dense outlined").style("width:100%")
#                     gap(4)
#                     new_mfr = ui.select(
#                         get_manufacturers(state.presets), value=state.manufacturer,
#                         label="Manufacturer",
#                     ).props("dense outlined").style("width:100%")
#                     gap(12)
#                     with ui.row().classes("w-full justify-end gap-2"):
#                         ui.button("Cancel", on_click=new_dlg.close).props("flat dense no-caps")
#                         def _create():
#                             name = new_name.value.strip() or f"Session {datetime.now().strftime('%b %d %H:%M')}"
#                             mfr = new_mfr.value
#                             state.files.clear()
#                             state.manufacturer = mfr
#                             state.session_id = create_session(name, mfr)
#                             state.session_name = name
#                             state.view = "inspector"
#                             new_dlg.close()
#                             body_refresh.refresh()
#                         ui.button("Create", icon="add", on_click=_create).props(
#                             "unelevated dense color=primary no-caps"
#                         )
#                 new_dlg.open()
#             ui.button("New Session", icon="add", on_click=_new).props(
#                 "unelevated dense color=primary no-caps"
#             ).style("min-width:148px")

#     gap(16)

#     # ── Summary bar ──────────────────────────────────────────────────
#     if all_sessions:
#         total_files = sum(s["file_count"] for s in all_sessions)
#         mfrs = set(s["manufacturer"] for s in all_sessions if s["manufacturer"])
#         with ui.element("div").classes("sess-summary"):
#             for val, lbl in [
#                 (str(len(all_sessions)), "Sessions"),
#                 (str(total_files), "Total Files"),
#                 (", ".join(sorted(mfrs)) if mfrs else "—", "Manufacturers"),
#             ]:
#                 with ui.element("div").classes("sess-summary-item"):
#                     ui.html(f'<span class="val">{val}</span>')
#                     ui.html(f'<span class="lbl">{lbl}</span>')

#     # ── Empty state ──────────────────────────────────────────────────
#     if not all_sessions:
#         with ui.element("div").classes("card empty-state"):
#             ui.icon("content_paste_search", size="56px").style("color:var(--c-muted)")
#             gap(12)
#             ui.label("No sessions yet").style("font-size:1.05rem;font-weight:600;color:var(--c-text)")
#             ui.label("Create a new session to start uploading and analysing UT scan data.").style(
#                 "font-size:.9rem;color:var(--c-muted);max-width:360px;margin:4px auto 0"
#             )
#         return

#     # ── Search + Sort ────────────────────────────────────────────────
#     search_term = {"val": ""}
#     sort_key = {"val": "newest"}

#     @ui.refreshable
#     def session_list():
#         term = search_term["val"].strip().lower()
#         filtered = all_sessions
#         if term:
#             filtered = [s for s in all_sessions
#                         if term in (s.get("name") or s["session_id"]).lower()
#                         or term in s.get("manufacturer", "").lower()]

#         sk = sort_key["val"]
#         if sk == "newest":
#             filtered = sorted(filtered, key=lambda s: s["saved_at"] or "", reverse=True)
#         elif sk == "oldest":
#             filtered = sorted(filtered, key=lambda s: s["saved_at"] or "")
#         elif sk == "name":
#             filtered = sorted(filtered, key=lambda s: (s.get("name") or s["session_id"]).lower())
#         elif sk == "files":
#             filtered = sorted(filtered, key=lambda s: s["file_count"], reverse=True)

#         if not filtered:
#             ui.label("No sessions match your search.").style("color:var(--c-muted);padding:24px 0;font-size:.9rem")
#             return

#         for sess in filtered[:30]:
#             sid = sess["session_id"]
#             name = sess.get("name") or f"Session {sid[:8]}"
#             ts_raw = sess["saved_at"][:16].replace("T", " ") if sess["saved_at"] else ""
#             fc = sess["file_count"]
#             mfr = sess["manufacturer"]
#             is_cur = sid == state.session_id

#             with ui.element("div").classes("sess-card" + (" active" if is_cur else "")):
#                 with ui.row().classes("w-full items-center justify-between"):
#                     with ui.row().classes("items-center gap-2").style("flex:1;min-width:0"):
#                         name_inp = ui.input(value=name).props("dense borderless").classes(
#                             "sess-name-input").style("max-width:280px;flex:0 1 auto")
#                         def _on_rename(s=sid, inp=name_inp):
#                             new_n = inp.value.strip()
#                             if new_n:
#                                 rename_session(s, new_n)
#                                 if s == state.session_id: state.session_name = new_n
#                         name_inp.on("blur", lambda _, s=sid, inp=name_inp: _on_rename(s, inp))
#                         if is_cur:
#                             ui.html('<span class="badge" style="background:var(--c-accent);color:#fff;font-size:.58rem;padding:2px 8px">ACTIVE</span>')

#                     with ui.element("div").classes("sess-meta"):
#                         for ico, txt in [("description", f"{fc} file{'s' if fc != 1 else ''}"),
#                                          ("precision_manufacturing", mfr), ("schedule", ts_raw)]:
#                             with ui.element("span").classes("sess-meta-item"):
#                                 ui.icon(ico).style("font-size:15px")
#                                 ui.label(txt)

#                     with ui.row().classes("gap-1 items-center").style("flex-shrink:0"):
#                         def _open(s=sid):
#                             if state.restore(s):
#                                 state.view = "inspector"; body_refresh.refresh()
#                             else: notify("Failed to load session", "negative")
#                         ui.button("Open", icon="login", on_click=_open).props("flat dense color=primary no-caps")

#                         def _confirm_del(s=sid, n=name, cur=is_cur):
#                             with ui.dialog() as cd, ui.card().style("padding:24px;min-width:340px"):
#                                 ui.label("Delete Session").style("font-size:1rem;font-weight:600;color:var(--c-text)")
#                                 ui.label(f'Permanently delete "{n}"?').style("font-size:.88rem;color:var(--c-muted);margin:8px 0 16px")
#                                 with ui.row().classes("w-full justify-end gap-2"):
#                                     ui.button("Cancel", on_click=cd.close).props("flat dense no-caps")
#                                     def _do_del(ss=s, cc=cur):
#                                         delete_session(ss)
#                                         if cc: state.files.clear(); state.session_id = ""; state.session_name = ""
#                                         cd.close(); body_refresh.refresh(); notify("Session deleted", "info")
#                                     ui.button("Delete", icon="delete", on_click=_do_del).props("flat dense color=red no-caps")
#                             cd.open()
#                         ui.button(icon="delete_outline", on_click=_confirm_del).props("flat dense round color=grey-6").tooltip("Delete session")

#         ui.html(f'<div class="sess-footer">Click a session name to rename it · Data stored in {get_data_dir()}</div>')

#     with ui.element("div").classes("sess-toolbar"):
#         search_input = ui.input(placeholder="Search sessions...").props("dense outlined clearable").style("flex:1;max-width:320px")
#         def _on_search(e):
#             search_term["val"] = (e.args if isinstance(e.args, str) else "") or ""
#             session_list.refresh()
#         search_input.on("update:model-value", _on_search)
#         ui.element("div").style("flex:1")
#         ui.label("Sort:").style("font-size:.82rem;color:var(--c-muted)")
#         sort_select = ui.select(
#             {"newest": "Newest first", "oldest": "Oldest first", "name": "Name", "files": "Most files"},
#             value="newest",
#         ).props("dense outlined").style("min-width:130px")
#         def _on_sort(e):
#             sort_key["val"] = e.args if isinstance(e.args, str) else (e.value if hasattr(e, 'value') else "newest")
#             session_list.refresh()
#         sort_select.on("update:model-value", _on_sort)

#     session_list()




















"""Sessions list view."""

from datetime import datetime
from nicegui import ui

from ui_common import notify, gap
from core.presets import get_manufacturers
from core.storage import (
    list_sessions, create_session, rename_session,
    delete_session, get_data_dir,
)


def sessions_view(state, body_refresh):
    from views.dialogs import show_presets_dialog  # lazy to avoid circular

    all_sessions = list_sessions()

    # ── Header ───────────────────────────────────────────────────────
    with ui.row().classes("w-full items-center justify-between"):
        with ui.row().classes("items-center gap-3"):
            ui.icon("folder_open").style("font-size:26px;color:var(--c-primary);opacity:.65")
            ui.label("Sessions").style(
                "font-size:1.35rem;font-weight:700;color:var(--c-primary);letter-spacing:-.3px"
            )
        with ui.row().classes("gap-2"):
            ui.button("Manage Presets", icon="settings",
                      on_click=lambda: show_presets_dialog(state)).props(
                "outline dense color=grey-8 no-caps"
            ).style("min-width:148px")

            def _new():
                with ui.dialog() as new_dlg, ui.card().style(
                    "padding:28px 32px;min-width:440px;border-radius:12px"
                ):
                    ui.label("New Session").style(
                        "font-size:1.4rem;font-weight:700;color:var(--c-text)"
                    )
                    gap(12)
                    new_name = ui.input(
                        label="Session name",
                        value=f"Session {datetime.now().strftime('%b %d %H:%M')}",
                    ).props("outlined").style("width:100%;font-size:1rem")
                    gap(8)
                    new_mfr = ui.select(
                        get_manufacturers(state.presets), value=state.manufacturer,
                        label="Manufacturer",
                    ).props("outlined").style("width:100%;font-size:1rem")
                    gap(16)
                    with ui.row().classes("w-full justify-end gap-3"):
                        ui.button("Cancel", on_click=new_dlg.close).props(
                            "flat no-caps"
                        ).style("font-size:1rem")
                        def _create():
                            name = new_name.value.strip() or f"Session {datetime.now().strftime('%b %d %H:%M')}"
                            mfr = new_mfr.value
                            state.files.clear()
                            state.manufacturer = mfr
                            state.session_id = create_session(name, mfr)
                            state.session_name = name
                            state.view = "inspector"
                            new_dlg.close()
                            body_refresh.refresh()
                        ui.button("Create", icon="add", on_click=_create).props(
                            "unelevated color=primary no-caps"
                        ).style("font-size:1rem;padding:6px 20px")
                new_dlg.open()
            ui.button("New Session", icon="add", on_click=_new).props(
                "unelevated dense color=primary no-caps"
            ).style("min-width:148px")

    gap(16)

    # ── Summary bar ──────────────────────────────────────────────────
    if all_sessions:
        total_files = sum(s["file_count"] for s in all_sessions)
        mfrs = set(s["manufacturer"] for s in all_sessions if s["manufacturer"])
        with ui.element("div").classes("sess-summary"):
            for val, lbl in [
                (str(len(all_sessions)), "Sessions"),
                (str(total_files), "Total Files"),
                (", ".join(sorted(mfrs)) if mfrs else "—", "Manufacturers"),
            ]:
                with ui.element("div").classes("sess-summary-item"):
                    ui.html(f'<span class="val">{val}</span>')
                    ui.html(f'<span class="lbl">{lbl}</span>')

    # ── Empty state ──────────────────────────────────────────────────
    if not all_sessions:
        with ui.element("div").classes("card empty-state"):
            ui.icon("content_paste_search", size="70px").style("color:var(--c-muted)")
            gap(12)
            ui.label("No sessions yet").style("font-size:1.05rem;font-weight:600;color:var(--c-text)")
            ui.label("Create a new session to start uploading and analysing UT scan data.").style(
                "font-size:1.13rem;color:var(--c-muted);max-width:360px;margin:4px auto 0"
            )
        return

    # ── Search + Sort ────────────────────────────────────────────────
    search_term = {"val": ""}
    sort_key = {"val": "newest"}

    @ui.refreshable
    def session_list():
        term = search_term["val"].strip().lower()
        filtered = all_sessions
        if term:
            filtered = [s for s in all_sessions
                        if term in (s.get("name") or s["session_id"]).lower()
                        or term in s.get("manufacturer", "").lower()]

        sk = sort_key["val"]
        if sk == "newest":
            filtered = sorted(filtered, key=lambda s: s["saved_at"] or "", reverse=True)
        elif sk == "oldest":
            filtered = sorted(filtered, key=lambda s: s["saved_at"] or "")
        elif sk == "name":
            filtered = sorted(filtered, key=lambda s: (s.get("name") or s["session_id"]).lower())
        elif sk == "files":
            filtered = sorted(filtered, key=lambda s: s["file_count"], reverse=True)

        if not filtered:
            ui.label("No sessions match your search.").style("color:var(--c-muted);padding:24px 0;font-size:1.13rem")
            return

        for sess in filtered[:30]:
            sid = sess["session_id"]
            name = sess.get("name") or f"Session {sid[:8]}"
            ts_raw = sess["saved_at"][:16].replace("T", " ") if sess["saved_at"] else ""
            fc = sess["file_count"]
            mfr = sess["manufacturer"]
            is_cur = sid == state.session_id

            with ui.element("div").classes("sess-card" + (" active" if is_cur else "")):
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.row().classes("items-center gap-2").style("flex:1;min-width:0"):
                        name_inp = ui.input(value=name).props("dense borderless").classes(
                            "sess-name-input").style("max-width:280px;flex:0 1 auto")
                        def _on_rename(s=sid, inp=name_inp):
                            new_n = inp.value.strip()
                            if new_n:
                                rename_session(s, new_n)
                                if s == state.session_id: state.session_name = new_n
                        name_inp.on("blur", lambda _, s=sid, inp=name_inp: _on_rename(s, inp))
                        if is_cur:
                            ui.html('<span class="badge" style="background:var(--c-accent);color:#fff;font-size:.58rem;padding:2px 8px">ACTIVE</span>')

                    with ui.element("div").classes("sess-meta"):
                        for ico, txt in [("description", f"{fc} file{'s' if fc != 1 else ''}"),
                                         ("precision_manufacturing", mfr), ("schedule", ts_raw)]:
                            with ui.element("span").classes("sess-meta-item"):
                                ui.icon(ico).style("font-size:15px")
                                ui.label(txt)

                    with ui.row().classes("gap-1 items-center").style("flex-shrink:0"):
                        def _open(s=sid):
                            if state.restore(s):
                                state.view = "inspector"; body_refresh.refresh()
                            else: notify("Failed to load session", "negative")
                        ui.button("Open", icon="login", on_click=_open).props("flat dense color=primary no-caps")

                        def _confirm_del(s=sid, n=name, cur=is_cur):
                            with ui.dialog() as cd, ui.card().style("padding:24px;min-width:340px"):
                                ui.label("Delete Session").style("font-size:1.25rem;font-weight:600;color:var(--c-text)")
                                ui.label(f'Permanently delete "{n}"?').style("font-size:.88rem;color:var(--c-muted);margin:8px 0 16px")
                                with ui.row().classes("w-full justify-end gap-2"):
                                    ui.button("Cancel", on_click=cd.close).props("flat dense no-caps")
                                    def _do_del(ss=s, cc=cur):
                                        delete_session(ss)
                                        if cc: state.files.clear(); state.session_id = ""; state.session_name = ""
                                        cd.close(); body_refresh.refresh(); notify("Session deleted", "info")
                                    ui.button("Delete", icon="delete", on_click=_do_del).props("flat dense color=red no-caps")
                            cd.open()
                        ui.button(icon="delete_outline", on_click=_confirm_del).props("flat dense round color=grey-6").tooltip("Delete session")

        ui.html(f'<div class="sess-footer">Click a session name to rename it · Data stored in {get_data_dir()}</div>')

    with ui.element("div").classes("sess-toolbar"):
        search_input = ui.input(placeholder="Search sessions...").props("dense outlined clearable").style("flex:1;max-width:320px")
        def _on_search(e):
            search_term["val"] = (e.args if isinstance(e.args, str) else "") or ""
            session_list.refresh()
        search_input.on("update:model-value", _on_search)
        ui.element("div").style("flex:1")
        ui.label("Sort:").style("font-size:1.03rem;color:var(--c-muted)")
        sort_select = ui.select(
            {"newest": "Newest first", "oldest": "Oldest first", "name": "Name", "files": "Most files"},
            value="newest",
        ).props("dense outlined").style("min-width:130px")
        def _on_sort(e):
            sort_key["val"] = e.args if isinstance(e.args, str) else (e.value if hasattr(e, 'value') else "newest")
            session_list.refresh()
        sort_select.on("update:model-value", _on_sort)

    session_list()