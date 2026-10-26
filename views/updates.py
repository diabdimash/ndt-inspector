"""Update banner, manual check and install dialog."""

import asyncio
import logging
import threading
import time
from typing import Any

from nicegui import app, background_tasks, ui

from core import update_config, updater
from ui_common import new_dialog, notify
from version import __version__ as VERSION

log = logging.getLogger(__name__)

# One check per app process (shared by every browser tab), refreshed every
# CHECK_INTERVAL_HOURS; a failed check is retried after ERROR_RETRY_SECONDS.
ERROR_RETRY_SECONDS = 600
_cache: dict[str, Any] = {"at": 0.0, "info": None, "error": None}
_lock = asyncio.Lock()
_dismissed: set[str] = set()   # versions the user chose "Later" for, this run only


async def get_update(force: bool = False):
    """(UpdateInfo | None, error message | None), cached between calls."""
    async with _lock:
        max_age = ERROR_RETRY_SECONDS if _cache["error"] else update_config.CHECK_INTERVAL_HOURS * 3600
        fresh = time.time() - _cache["at"] < max_age
        if force or not fresh:
            try:
                _cache["info"] = await asyncio.to_thread(updater.check_for_update, VERSION)
                _cache["error"] = None
            except updater.UpdateError as e:
                _cache["info"], _cache["error"] = None, str(e)
                log.info("Update check: %s", e)
            except Exception as e:  # never let an update check break the app
                _cache["info"], _cache["error"] = None, str(e)
                log.exception("Update check failed")
            _cache["at"] = time.time()
        return _cache["info"], _cache["error"]


def update_banner():
    """Render the banner slot; it fills itself once the background check is done."""

    @ui.refreshable
    def banner():
        info = _cache["info"]
        if not info or info.version in _dismissed:
            return
        with ui.element("div").style(
            "display:flex;align-items:center;gap:12px;flex-wrap:wrap;"
            "background:#eff6ff;border:1px solid #bfdbfe;border-radius:10px;"
            "padding:10px 16px;margin:0 0 12px 0"
        ):
            ui.icon("system_update").style("font-size:24px;color:#1d4ed8")
            with ui.element("div").style("flex:1;min-width:220px"):
                ui.label(f"Version {info.version} is available").style(
                    "font-weight:600;color:#1e3a8a;font-size:1.02rem")
                ui.label(f"You have {VERSION}." + (f" {info.notes}" if info.notes else "")).style(
                    "color:#334155;font-size:.92rem")
            def _later():
                _dismissed.add(info.version)
                banner.refresh()
            ui.button("Later", on_click=_later).props("flat no-caps color=grey-8")
            ui.button("Install & restart", icon="download",
                      on_click=lambda: show_install_dialog(info)).props(
                "unelevated no-caps color=primary")

    banner()

    async def _check():
        problem = await asyncio.to_thread(updater.last_update_problem)
        if problem:
            notify(f"The last update could not be installed: {problem}. "
                   "Close all NDT Inspector windows and try again.", "warning")
        await get_update()
        banner.refresh()
    ui.timer(1.0, _check, once=True)
    return banner


async def check_now(banner):
    """Header button: check right away and say what happened."""
    info, error = await get_update(force=True)
    if info:
        _dismissed.discard(info.version)
        banner.refresh()
        notify(f"Version {info.version} is available", "info")
    elif error:
        notify(f"Could not check for updates: {error}", "warning")
    else:
        notify(f"You have the latest version ({VERSION})")


def show_install_dialog(info: updater.UpdateInfo):
    reason = updater.can_install()

    with new_dialog(persistent=True) as dlg, ui.card().style(
        "width:520px;max-width:95vw;padding:24px"
    ):
        ui.label(f"Update to {info.version}").style(
            "font-size:1.25rem;font-weight:600;color:var(--c-text)")

        if reason:
            ui.label(reason).style("color:var(--c-muted);margin:10px 0")
            ui.link("Download it manually", update_config.RELEASES_PAGE, new_tab=True)
            with ui.row().classes("w-full justify-end"):
                ui.button("Close", on_click=dlg.close).props("flat no-caps")
            dlg.open()
            return

        size_mb = info.size / 1024 / 1024
        status = ui.label(f"Downloading {size_mb:.0f} MB…").style(
            "color:var(--c-muted);margin:10px 0 6px 0")
        bar = ui.linear_progress(value=0, show_value=False).props("rounded size=10px")
        progress = {"done": 0}
        cancel = threading.Event()

        def _tick():
            bar.value = progress["done"] / info.size if info.size else 0
        timer = ui.timer(0.25, _tick)

        with ui.row().classes("w-full justify-end gap-2").style("margin-top:16px"):
            def _cancel():
                cancel.set()          # stops the download; it does not run on
                dlg.close()           # in the background after the dialog closes
            cancel_btn = ui.button("Cancel", on_click=_cancel).props("flat no-caps")
            install_btn = ui.button("Install & restart", icon="restart_alt").props(
                "unelevated no-caps color=primary")
            install_btn.disable()

    dlg.open()

    async def _download():
        def _progress(done, total):
            progress["done"] = done
        try:
            staged = await asyncio.to_thread(updater.download_update, info, _progress, cancel)
        except Exception as e:
            if cancel.is_set():
                return
            log.exception("Update download failed")
            timer.cancel()
            status.text = f"Download failed: {e}"
            status.style("color:var(--c-fail)")
            return
        timer.cancel()
        bar.value = 1
        status.text = ("Ready. The app will close, update itself and reopen in a "
                       "new browser tab (about a minute). Your sessions are kept.")

        async def _install():
            install_btn.disable()
            cancel_btn.disable()
            try:
                updater.install_and_restart(staged)
            except Exception as e:
                log.exception("Starting the update failed")
                status.text = f"Could not start the update: {e}"
                status.style("color:var(--c-fail)")
                cancel_btn.enable()
                return
            status.text = "Updating… you can close this browser tab."
            await asyncio.sleep(1.0)
            app.shutdown()

        install_btn.on_click(_install)
        install_btn.enable()

    background_tasks.create(_download(), name="update-download")
