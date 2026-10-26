"""
NDT Data Quality Inspector

Layers: ``views`` (screens) call ``services`` (application logic), which use
``core`` (parsing, scoring, storage) and ``export`` (reports).
"""

import logging
import os
import secrets
import sys
import webbrowser

from nicegui import ui

from services import sessions as session_service
from ui_common import STYLESHEET
from version import __version__ as VERSION
from views import lifecycle, shell
from views.state import PageState

log = logging.getLogger(__name__)


def create_page():
    state = PageState()

    # Reopen the most recent session
    latest = session_service.latest_session_id()
    if latest and state.open_session(latest):
        if state.files:
            state.view = "session"
        else:
            state.close_session()

    ui.add_css(STYLESHEET.read_text(encoding="utf-8"))
    ui.colors(primary="#1961ED")   # Quasar parts (spinners, checkboxes) in the app's blue
    ui.query("body").classes("ndt")
    shell.build(state)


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
        n = session_service.migrate_legacy()
        if n > 0:
            log.info("Migrated %d sessions from JSON to SQLite", n)
    except Exception:
        log.exception("JSON session migration failed")

    lifecycle.install(port, auto_stop=auto_stop, require_key=require_key,
                      open_browser=open_browser)

    ui.run(
        root=create_page,   # serves every address; ui.sub_pages picks the screen
        title=f"NDT Inspector v{VERSION}",
        host="127.0.0.1",   # only this PC can reach the app
        port=port,
        reload=False,
        show=False,         # lifecycle opens the browser with the access key
        favicon="",
        storage_secret=secrets.token_hex(16),   # nothing persistent is stored
    )
