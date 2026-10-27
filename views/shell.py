"""The page frame: sidebar navigation and the routed screen area.

Every screen has its own address (``/session/<id>/review`` …), so the
browser's back and forward buttons and reloading a page all work.
"""

from nicegui import context, ui
from nicegui.page_arguments import PageArguments

from services import sessions as session_service
from services import system
from ui_common import button, div, initials, marker, span
from version import __version__ as VERSION
from views import review, session, sessions, settings, upload
from views.lifecycle import quit_button
from views.state import PageState
from views.updates import check_now, update_banner


def _nav_item(label: str, icon: str, active: bool, on_click):
    with div("nav-item" + (" active" if active else "")).on("click", on_click).mark(marker("nav", label)):
        ui.icon(icon)
        span(label, "nav-label")


def _missing_session(state: PageState) -> None:
    with div("empty"):
        ui.icon("folder_off")
        div("empty-title", text="This session no longer exists")
        button("Go to sessions", lambda: state.go("sessions"), kind="primary")


def build(state: PageState) -> None:
    current = {"path": context.client.sub_pages_router.current_path.split("?")[0]}

    @ui.refreshable
    def sidebar():
        path = current["path"]
        with div("brand"):
            div("brand-mark", text="N")
            span("NDT Inspector", "brand-name")
            span(f"v{VERSION}", "brand-ver")

        div("nav-section", text="Workspace")
        _nav_item("Sessions", "folder_open", path in ("", "/"), lambda: state.go("sessions"))
        _nav_item("Settings", "settings", path.startswith("/settings"), lambda: state.go("settings"))

        recent = session_service.list_sessions()[:8]
        if recent:
            div("nav-section", text="Recent sessions")
            for row in recent:
                def _open(sid=row.id):
                    ui.navigate.to(f"/session/{sid}")
                active = path.startswith(f"/session/{row.id}")
                with div("nav-item" + (" active" if active else "")).on("click", _open).mark(
                        marker("recent", row.display_name)):
                    div("avatar-sq", text=(row.display_name[:1] or "S").upper())
                    span(row.display_name, "nav-label")

        user = system.current_user()
        with div("side-foot"):
            div("avatar", text=initials(user))
            span(user, "side-user")
            button(icon="system_update", kind="icon ghost", tooltip="Check for updates",
                   on_click=lambda: check_now(state.banner))
            quit_button()

    first_load = {"done": False}

    def _sessions_page():
        # Coming back to the app: reopen the last session that has files,
        # once per page load (Back then returns to this list)
        if not first_load["done"]:
            first_load["done"] = True
            latest = session_service.latest_session_id()
            loaded = session_service.load(latest) if latest else None
            if loaded and loaded.files:
                ui.navigate.to(f"/session/{latest}")
                return
        state.view = "sessions"
        sessions.sessions_view(state)

    def _session_page(sid: str):
        first_load["done"] = True
        state.view = "session"
        if state.ensure_session(sid):
            session.session_view(state)
        else:
            _missing_session(state)

    def _review_page(sid: str, args: PageArguments):
        first_load["done"] = True
        state.view = "review"
        if not state.ensure_session(sid):
            _missing_session(state)
            return
        file_id = args.query_parameters.get("file")
        state.review_file_id = int(file_id) if file_id and file_id.isdigit() else None
        cell = (args.query_parameters.get("cell") or "").split("-")
        state.review_cell = (int(cell[0]), int(cell[1])) if len(cell) == 2 and all(
            p.isdigit() for p in cell) else None
        block = (args.query_parameters.get("block") or "").split("-")
        state.review_block = (int(block[0]), int(block[1]), int(block[2]), int(block[3])) \
            if len(block) == 4 and all(p.isdigit() for p in block) else None
        review.review_view(state)

    def _upload_page(sid: str):
        first_load["done"] = True
        state.view = "upload"
        if state.ensure_session(sid):
            upload.upload_view(state)
        else:
            _missing_session(state)

    def _settings_page(args: PageArguments):
        first_load["done"] = True
        state.view = "settings"
        state.settings_tab = args.query_parameters.get("tab") or "models"
        settings.settings_view(state)

    def _path_changed(path: str):
        current["path"] = path.split("?")[0]
        sidebar.refresh()

    state.bind(sidebar.refresh)

    with div("app"):
        with ui.element("nav").classes("sidebar").props('aria-label="Main"'):
            sidebar()
        with ui.element("main").classes("main"):
            state.banner = update_banner()
            state.dialog_host = ui.element("div")
            state.frame = ui.sub_pages({
                "/": _sessions_page,
                "/session/{sid}": _session_page,
                "/session/{sid}/review": _review_page,
                "/session/{sid}/upload": _upload_page,
                "/settings": _settings_page,
            })
    context.client.sub_pages_router.on_path_changed(_path_changed)
