"""The page frame: sidebar navigation and the area the screens draw into."""

from nicegui import ui

from services import sessions as session_service
from services import system
from ui_common import button, chip, div, initials, marker, notify, span
from version import __version__ as VERSION
from views import review, session, sessions, settings, upload
from views.lifecycle import quit_button
from views.state import PageState
from views.updates import check_now, update_banner

_SCREENS = {
    "sessions": sessions.sessions_view,
    "session": session.session_view,
    "upload": upload.upload_view,
    "review": review.review_view,
    "settings": settings.settings_view,
}


def _nav_item(label: str, icon: str, active: bool, on_click, badge: str | None = None):
    with div("nav-item" + (" active" if active else "")).on("click", on_click).mark(marker("nav", label)) as item:
        ui.icon(icon)
        span(label, "nav-label")
        if badge:
            chip(badge, "fail")
    return item


def _session_avatar(name: str):
    div("avatar-sq", text=(name[:1] or "S").upper())


def build(state: PageState) -> None:
    @ui.refreshable
    def sidebar():
        v = state.view
        with div("brand"):
            div("brand-mark", text="N")
            span("NDT Inspector", "brand-name")
            span(f"v{VERSION}", "brand-ver")

        div("nav-section", text="Workspace")
        _nav_item("Sessions", "folder_open", v == "sessions", lambda: state.go("sessions"))
        if state.session_id:
            open_cells = sum(f.stats.below_minimum for f in state.files if f.stats)
            _nav_item("Review queue", "monitor_heart", v == "review", lambda: state.go("review"),
                      badge=str(open_cells) if open_cells else None)
        _nav_item("Settings", "settings", v == "settings", lambda: state.go("settings"))

        recent = session_service.list_sessions()[:6]
        if recent:
            div("nav-section", text="Recent sessions")
            for row in recent:
                def _open(sid=row.id):
                    if state.open_session(sid):
                        state.go("session")
                    else:
                        notify("This session no longer exists", "warning")
                        state.redraw()
                active = row.id == state.session_id and v in ("session", "upload")
                with div("nav-item" + (" active" if active else "")).on("click", _open).mark(
                        marker("recent", row.display_name)):
                    _session_avatar(row.display_name)
                    span(row.display_name, "nav-label")

        user = system.current_user()
        with div("side-foot"):
            div("avatar", text=initials(user))
            span(user, "side-user")
            button(icon="system_update", kind="icon ghost", tooltip="Check for updates",
                   on_click=lambda: check_now(state.banner))
            quit_button()

    @ui.refreshable
    def body():
        _SCREENS[state.view](state)

    def navigate():
        sidebar.refresh()
        body.refresh()

    state.bind(navigate, sidebar.refresh)

    with div("app"):
        with ui.element("nav").classes("sidebar").props('aria-label="Main"'):
            sidebar()
        with ui.element("main").classes("main"):
            state.banner = update_banner()
            state.dialog_host = ui.element("div")
            body()
