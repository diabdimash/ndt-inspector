"""Sessions screen: every session as a table row."""

from datetime import datetime

from nicegui import ui

from services import presets as preset_service
from services import sessions as session_service
from services import system
from ui_common import (
    button,
    chip,
    confirm,
    div,
    field,
    fmt_when,
    marker,
    new_dialog,
    notify,
    quality_bar,
    span,
)
from views.state import PageState

_SORTS = {"updated": "Last updated", "created": "Newest first", "name": "Name", "files": "Most files"}
_COLUMNS = [("Name", ""), ("Model", ""), ("Files", "r"), ("Avg quality", ""), ("Status", ""),
            ("Below min", "r"), ("Updated", ""), ("Created", ""), ("", "w-act")]


def _default_name() -> str:
    return f"Session {datetime.now().strftime('%b %d %H:%M')}"


def th(text: str, cls: str = ""):
    with ui.element("th").classes(cls) as el:
        if text:
            span(text, "")
    return el


def new_session_dialog(state: PageState) -> None:
    with new_dialog(state.dialog_host) as dlg, ui.card().classes("dlg wide"):
        div("dlg-title", text="New session")
        with div("dlg-body"):
            with ui.element("label").classes("field-label"):
                span("Name", "muted")
                name = field(ui.input(value=_default_name()), "w-full", "fld-lg").mark("new-session-name")
            models = preset_service.get_manufacturers(state.presets)
            with ui.element("label").classes("field-label"):
                span("Model", "muted")
                start = state.manufacturer if state.manufacturer in models else (models[0] if models else None)
                model = field(ui.select(models, value=start), "w-full", "fld-lg")
        with div("dlg-actions"):
            button("Cancel", dlg.close, kind="ghost")

            def _create():
                sid = session_service.create(name.value or _default_name(), model.value)
                dlg.close()
                state.open_session(sid)
                state.go("session")
            button("Create", _create, kind="primary")
    dlg.open()


def rename_dialog(state: PageState, session_id: str, current: str) -> None:
    with new_dialog(state.dialog_host) as dlg, ui.card().classes("dlg wide"):
        div("dlg-title", text="Rename session")
        with div("dlg-body"):
            name = field(ui.input(value=current), "w-full", "fld-lg").mark("rename-input")
        with div("dlg-actions"):
            button("Cancel", dlg.close, kind="ghost")

            def _save():
                if not session_service.rename(session_id, name.value):
                    notify("Enter a name", "warning")
                    return
                if session_id == state.session_id:
                    state.session_name = name.value.strip()
                dlg.close()
                state.redraw()
            button("Save", _save, kind="primary")
    dlg.open()


def sessions_view(state: PageState) -> None:
    rows = session_service.list_sessions()
    query = {"text": "", "sort": "updated"}

    with div("topbar"):
        ui.icon("folder_open").classes("muted")
        div("h1", text="Sessions")
        div("spacer")
        button("New session", lambda: new_session_dialog(state), kind="primary", icon="add")

    if not rows:
        with div("empty"):
            ui.icon("content_paste_search")
            div("empty-title", text="No sessions yet")
            div(text="Create a session, then add CSV or Excel thickness grids to it.")
            button("New session", lambda: new_session_dialog(state), kind="primary", icon="add")
        return

    with div("toolbar"):
        span("All sessions", "text-weight-medium")
        count_label = span(str(len(rows)), "muted")
        div("spacer")
        search = field(ui.input(placeholder="Search sessions"), "w-lg").props(
            'clearable aria-label="Search sessions"').mark("session-search")
        sort = field(ui.select(_SORTS, value="updated"), "w-md").props('aria-label="Sort sessions"')

    @ui.refreshable
    def table():
        term = query["text"].strip().lower()
        shown = [r for r in rows if not term or term in r.display_name.lower()
                 or term in r.manufacturer.lower()]
        key = {
            "updated": lambda r: r.updated_at, "created": lambda r: r.created_at,
            "name": lambda r: r.display_name.lower(), "files": lambda r: r.file_count,
        }[query["sort"]]
        shown.sort(key=key, reverse=query["sort"] != "name")
        count_label.text = f"{len(shown)} of {len(rows)}" if term else str(len(rows))
        if not shown:
            div("empty", text="No sessions match your search.")
            return
        with div("tbl-wrap"), ui.element("table").classes("tbl sessions"):
            with ui.element("thead"), ui.element("tr"):
                for h, cls in _COLUMNS:
                    th(h, cls)
            with ui.element("tbody"):
                for r in shown:
                    _session_row(state, r)

    search.on_value_change(lambda e: (query.update(text=e.value or ""), table.refresh()))
    sort.on_value_change(lambda e: (query.update(sort=e.value or "updated"), table.refresh()))
    table()
    total_files = sum(r.file_count for r in rows)
    div("footnote", text=f"{len(rows)} sessions · {total_files} files · Data: {system.data_dir()}")


def _session_row(state: PageState, r: session_service.SessionRow) -> None:
    def _open():
        if state.open_session(r.id):
            state.go("session")
        else:
            notify("This session no longer exists", "warning")
            state.redraw()

    def _delete():
        session_service.delete(r.id)
        if r.id == state.session_id:
            state.close_session()
        notify(f'Deleted "{r.display_name}"', "info")
        state.redraw()

    with ui.element("tr").classes("picked" if r.id == state.session_id else ""):
        with ui.element("td"):
            with div("qbar", "cell-name").on("click", _open).mark(marker("session", r.display_name)):
                div("avatar-sq", text=(r.display_name[:1] or "S").upper())
                span(r.display_name)
        with ui.element("td"):
            chip(r.manufacturer or "—")
        with ui.element("td").classes("r"):
            span(str(r.file_count), "num")
        with ui.element("td"):
            if r.avg_quality is None:
                span("—", "faint")
            else:
                quality_bar(r.avg_quality)
        with ui.element("td"):
            if r.file_count:
                with div("chip-row"):
                    for n, kind in [(r.good, "good"), (r.warning, "warning"), (r.fail, "fail")]:
                        if n:
                            chip(f"{n} {kind}", kind)
            else:
                span("—", "faint")
        with ui.element("td").classes("r"):
            span(str(r.below_min), "c-fail" if r.below_min else "faint")
        with ui.element("td"):
            span(fmt_when(r.updated_at), "muted")
        with ui.element("td"):
            span(fmt_when(r.created_at), "muted")
        with ui.element("td").classes("w-act"):
            with button(icon="more_horiz", kind="icon ghost", tooltip="More actions"), ui.menu():
                ui.menu_item("Open", _open)
                ui.menu_item("Rename…", lambda: rename_dialog(state, r.id, r.display_name)).mark(
                    marker("rename", r.display_name))
                ui.menu_item("Delete…", lambda: confirm(
                    state.dialog_host, "Delete session",
                    f'Permanently delete "{r.display_name}", its {r.file_count} files and their reviews?',
                    "Delete", _delete)).mark(marker("delete", r.display_name))
