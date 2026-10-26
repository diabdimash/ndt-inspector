"""
NDT Data Quality Inspector

Clean architecture — sessions, sortable table, preset management,
detail dialogs, batch controls, export.
"""

import logging
import os
import secrets
import sys
import webbrowser
from nicegui import ui

from ui_styles import CUSTOM_CSS
from ui_common import VERSION  # re-exported for main.py
from models import PageState
from core.storage import list_sessions, migrate_json_sessions
from views.sessions import sessions_view
from views.inspector import inspector_view
from views.updates import update_banner, check_now
from views import lifecycle
from views.lifecycle import quit_button

log = logging.getLogger(__name__)


def create_page():
    state = PageState()

    # Auto-restore most recent session
    sessions = list_sessions()
    if sessions:
        state.restore(sessions[0]["session_id"])
        if state.files:
            state.view = "inspector"

    ui.add_head_html(CUSTOM_CSS)  # trusted stylesheet, kept out of the sanitised body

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
            quit_button()

        banner = update_banner()
        check_btn.on_click(lambda: check_now(banner))

        state.dialog_host = ui.element("div")
        body()


def run():
    is_frozen = getattr(sys, 'frozen', False)
    open_browser = os.environ.get("NDT_NO_BROWSER") != "1"

    if is_frozen:
        # Started again while running (or while another copy is still
        # starting): open the running copy instead of a second server.
        if not lifecycle.acquire_single_instance():
            url = lifecycle.running_instance_url(wait_seconds=30)
        else:
            url = lifecycle.running_instance_url()
        if url:
            log.info("Already running, opening it")
            if open_browser:
                webbrowser.open(url)
            return
        # NDT_PORT pins the port (e.g. for a firewall rule); NDT_NO_BROWSER=1
        # starts without opening a browser tab.
        from nicegui import native
        port = int(os.environ.get("NDT_PORT") or native.find_open_port())
        auto_stop = True
        require_key = True
    else:
        port = 8090
        open_browser = False
        auto_stop = os.environ.get("NDT_AUTO_STOP") == "1"
        require_key = os.environ.get("NDT_REQUIRE_KEY") == "1"

    # One-time migration from old JSON sessions
    try:
        n = migrate_json_sessions()
        if n > 0:
            log.info("Migrated %d sessions from JSON to SQLite", n)
    except Exception:
        log.exception("JSON session migration failed")

    lifecycle.install(port, auto_stop=auto_stop, require_key=require_key,
                      open_browser=open_browser)

    @ui.page("/")
    def index():
        create_page()

    ui.run(
        title=f"NDT Inspector v{VERSION}",
        host="127.0.0.1",   # only this PC can reach the app
        port=port,
        reload=False,
        show=False,         # lifecycle opens the browser with the access key
        favicon="",
        storage_secret=secrets.token_hex(16),   # nothing persistent is stored
    )
