"""
NDT Data Quality Inspector

Clean architecture — sessions, sortable table, preset management,
detail dialogs, batch controls, export.
"""

import logging
import sys
from nicegui import ui

from ui_styles import CUSTOM_CSS
from ui_common import VERSION  # re-exported for main.py
from models import PageState
from core.storage import list_sessions, migrate_json_sessions
from views.sessions import sessions_view
from views.inspector import inspector_view
from views.updates import update_banner, check_now

log = logging.getLogger(__name__)


def create_page():
    state = PageState()

    # Auto-restore most recent session
    sessions = list_sessions()
    if sessions:
        state.restore(sessions[0]["session_id"])
        if state.files:
            state.view = "inspector"

    ui.html(CUSTOM_CSS)

    @ui.refreshable
    def body():
        if state.view == "sessions":
            sessions_view(state, body)
        else:
            inspector_view(state, body)

    with ui.element("div").classes("page-wrap"):
        with ui.element("div").classes("app-header"):
            ui.icon("assessment").style("font-size:28px;opacity:.85")
            ui.html('<span class="title">NDT Data Quality Inspector</span>')
            ui.html(f'<span class="ver">v{VERSION}</span>')
            ui.element("div").style("flex:1")
            check_btn = ui.button(icon="system_update").props("flat dense round").style(
                "color:rgba(255,255,255,.8)").tooltip("Check for updates")

        banner = update_banner()
        check_btn.on_click(lambda: check_now(banner))

        body()


def run():
    # One-time migration from old JSON sessions
    try:
        n = migrate_json_sessions()
        if n > 0:
            log.info("Migrated %d sessions from JSON to SQLite", n)
    except Exception:
        log.exception("JSON session migration failed")

    @ui.page("/")
    def index():
        create_page()

    is_frozen = getattr(sys, 'frozen', False)

    if is_frozen:
        # Packaged exe — follow NiceGUI's official recommendation.
        # NDT_PORT pins the port (e.g. for a firewall rule); NDT_NO_BROWSER=1
        # starts without opening a browser tab.
        from nicegui import native
        import os
        ui.run(
            title=f"NDT Inspector v{VERSION}",
            port=int(os.environ.get("NDT_PORT") or native.find_open_port()),
            reload=False,
            show=os.environ.get("NDT_NO_BROWSER") != "1",
            favicon="",
            storage_secret="ndt-inspector-v2",
        )
    else:
        # Development mode
        ui.run(
            title=f"NDT Inspector v{VERSION}",
            port=8090,
            reload=False,
            show=False,
            favicon="",
            storage_secret="ndt-inspector-v2",
        )