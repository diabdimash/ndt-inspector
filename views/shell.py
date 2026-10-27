"""The page frame: sidebar navigation and the routed screen area.

Every screen has its own address (``/session/<id>/review`` …), so back
and forward work: the sidebar's arrows (the app window has no browser
buttons), Alt+←/→ and the mouse's side buttons, or the browser's own.
The sidebar stays on every screen; in a narrow window it shrinks to icons.
"""

from nicegui import context, ui
from nicegui.page_arguments import PageArguments

from services import sessions as session_service
from services import system
from ui_common import ICON_SMALL_SVG, button, div, initials, marker, span
from version import __version__ as VERSION
from views import lifecycle, review, session, sessions, settings, tour, upload
from views.lifecycle import quit_button
from views.state import PageState
from views.updates import check_now, update_banner


def _nav_item(label: str, icon: str, active: bool, on_click):
    with div("nav-item" + (" active" if active else "")).on("click", on_click).mark(marker("nav", label)) as item:
        ui.icon(icon)
        span(label, "nav-label")
    item.props["title"] = label   # the only label when the sidebar shows icons only


# Greys out an arrow with nowhere to go (Navigation API, Chromium 102+)
_HISTORY_SYNC_JS = """
(() => {
  const nav = window.navigation;
  const sync = () => document.querySelectorAll('.hist-btn').forEach(b =>
    b.classList.toggle('off', !!nav && !(b.dataset.dir === 'back' ? nav.canGoBack : nav.canGoForward)));
  if (nav && !window.__ndtHistory) {
    window.__ndtHistory = true;
    nav.addEventListener('currententrychange', () => setTimeout(sync, 0));
  }
  sync();
})()
"""

# The app window has no browser shortcuts: Alt+Left/Right and the mouse's
# back/forward buttons are handled here (a browser does it by itself)
_WINDOW_KEYS_JS = """
if (!window.__ndtKeys) {
  window.__ndtKeys = true;
  document.addEventListener('keydown', e => {
    if (e.altKey && e.key === 'ArrowLeft') { e.preventDefault(); history.back(); }
    if (e.altKey && e.key === 'ArrowRight') { e.preventDefault(); history.forward(); }
  });
  document.addEventListener('mouseup', e => {
    if (e.button === 3) { e.preventDefault(); history.back(); }
    if (e.button === 4) { e.preventDefault(); history.forward(); }
  });
}
"""


def _history_buttons() -> None:
    with div("hist"):
        for direction, icon, tip in (("back", "arrow_back", "Back (Alt+←)"),
                                     ("forward", "arrow_forward", "Forward (Alt+→)")):
            b = button(icon=icon, kind="icon ghost", tooltip=tip).classes("hist-btn")
            b.props["data-dir"] = direction
            b.props["aria-label"] = direction.capitalize()
            b.on("click", js_handler=f"() => history.{direction}()")
            b.mark(marker("history", direction))
    js = _HISTORY_SYNC_JS + (_WINDOW_KEYS_JS if lifecycle.in_window() else "")
    ui.timer(0.3, lambda: ui.run_javascript(js), once=True)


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
                        marker("recent", row.display_name)) as item:
                    div("avatar-sq", text=(row.display_name[:1] or "S").upper())
                    span(row.display_name, "nav-label")
                item.props["title"] = row.display_name

        user = system.current_user()
        with div("side-foot"):
            div("avatar", text=initials(user))
            span(user, "side-user")
            button(icon="system_update", kind="icon ghost", tooltip=f"Check for updates (v{VERSION})",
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

    def _session_page(sid: str, args: PageArguments):
        first_load["done"] = True
        state.view = "session"
        if state.ensure_session(sid):
            session.session_view(state)
            if args.query_parameters.get("tour"):   # from the welcome page or Settings
                state.refresh_nav()
                ui.timer(0.6, tour.run, once=True)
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
            with div("brand"):
                ui.html(ICON_SMALL_SVG.read_text(encoding="utf-8")).classes("brand-mark")
                span("NDT Inspector", "brand-name")
                _history_buttons()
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
