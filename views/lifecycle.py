"""
Starting and stopping the packaged app.

The packaged app has no console window, so:
  - it stops by itself once the last browser tab has been closed for a short
    while (a page reload reconnects well within the grace period),
  - the header has a Quit button,
  - starting it while it is already running just opens the running copy
    instead of starting a second server.
"""

import asyncio
import json
import logging
import os
import time
import urllib.request
from pathlib import Path
from typing import Optional

from nicegui import app, background_tasks, ui

from ui_common import new_dialog
from starlette.responses import PlainTextResponse

from core.paths import get_data_dir

log = logging.getLogger(__name__)

PING_PATH = "/_ndt/ping"
PING_TEXT = "ndt-inspector"

# Seconds without any open tab before the app stops. Overridable for tests.
STOP_AFTER_LAST_TAB = int(os.environ.get("NDT_IDLE_STOP_SECONDS") or 20)
# If the browser never connects (e.g. it failed to open), stop after this.
STOP_IF_NEVER_CONNECTED = 180


def _instance_file() -> Path:
    return get_data_dir() / "running.json"


def running_instance_url() -> Optional[str]:
    """URL of an NDT Inspector already running on this PC, if any."""
    try:
        info = json.loads(_instance_file().read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(info['port'])}"
        with urllib.request.urlopen(url + PING_PATH, timeout=1.5) as r:
            if r.read().decode("utf-8", "replace").strip() == PING_TEXT:
                return url
    except Exception:
        pass
    return None


def install(port: int, auto_stop: bool):
    """Register the ping route, the instance file and the idle watchdog."""
    connected = set()
    state = {"since": time.monotonic(), "ever": False}

    @app.get(PING_PATH)
    def _ping():
        return PlainTextResponse(PING_TEXT)

    def _on_connect(client):
        connected.add(client.id)
        state["ever"] = True

    def _on_disconnect(client):
        connected.discard(client.id)
        state["since"] = time.monotonic()

    app.on_connect(_on_connect)
    app.on_disconnect(_on_disconnect)

    async def _watchdog():
        while True:
            await asyncio.sleep(2)
            if connected:
                continue
            idle = time.monotonic() - state["since"]
            limit = STOP_AFTER_LAST_TAB if state["ever"] else STOP_IF_NEVER_CONNECTED
            if idle >= limit:
                log.info("No browser tab open for %.0fs, stopping", idle)
                app.shutdown()
                return

    def _startup():
        try:
            _instance_file().write_text(
                json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8")
        except OSError as e:
            log.warning("Could not write instance file: %s", e)
        if auto_stop:
            background_tasks.create(_watchdog(), name="idle-stop")

    def _shutdown():
        try:
            f = _instance_file()
            if json.loads(f.read_text(encoding="utf-8")).get("pid") == os.getpid():
                f.unlink()
        except Exception:
            pass
        log.info("NDT Inspector stopped")

    app.on_startup(_startup)
    app.on_shutdown(_shutdown)


_STOPPED_PAGE_JS = (
    'document.body.innerHTML = \'<div style="font-family:system-ui,sans-serif;'
    'max-width:420px;margin:15vh auto;text-align:center;color:#334155">'
    '<h2 style="color:#1e3a5f;margin-bottom:8px">NDT Inspector has stopped</h2>'
    '<p>Your work is saved. You can close this tab.</p>'
    '<p style="color:#64748b;font-size:.9rem">Start it again from the '
    'NDT Inspector shortcut.</p></div>\';'
)


async def stop_app():
    """Show a 'stopped' page in this tab, then shut the server down."""
    ui.run_javascript(_STOPPED_PAGE_JS)
    await asyncio.sleep(0.5)
    app.shutdown()


def quit_button():
    """Header button that stops the app after a confirmation."""
    def _confirm():
        with new_dialog() as dlg, ui.card().style("padding:24px;min-width:340px"):
            ui.label("Quit NDT Inspector?").style(
                "font-size:1.2rem;font-weight:600;color:var(--c-text)")
            ui.label("Everything is saved. Open the app again from its shortcut.").style(
                "color:var(--c-muted);margin:8px 0 16px")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat no-caps")
                ui.button("Quit", icon="power_settings_new", on_click=stop_app).props(
                    "unelevated no-caps color=red")
        dlg.open()

    ui.button(icon="power_settings_new", on_click=_confirm).props("flat dense round").style(
        "color:rgba(255,255,255,.8)").tooltip("Quit NDT Inspector")
