"""Shared UI helper functions for NDT Inspector."""

import logging
import re
from typing import Optional

from nicegui import ui

from core.cleanliness import status_for

from version import __version__ as VERSION

log = logging.getLogger(__name__)


def notify(msg, type_="positive"):
    try:
        ui.notify(msg, type=type_, position="bottom", close_button=True)
    except RuntimeError:
        pass


def badge(status):
    c = {"good": "badge-good", "warning": "badge-warning"}.get(status, "badge-fail")
    label = {"good": "GOOD", "warning": "WARN", "fail": "FAIL"}.get(status, status.upper())
    return f'<span class="badge {c}">{label}</span>'


def qcolor(pct):
    """Colour for a quality percentage, using the same thresholds as the status."""
    return {"good": "var(--c-good)", "warning": "var(--c-warn)"}.get(status_for(pct), "var(--c-fail)")


def new_dialog(host=None, persistent: bool = False) -> ui.dialog:
    """A dialog that deletes itself once closed.

    ``host`` should be an element outside every refreshable area (see
    PageState.dialog_host). A dialog created inside a refreshable is deleted
    whenever that area refreshes, closing it under the user's hands.
    """
    if host is not None:
        with host:
            dlg = ui.dialog()
    else:
        dlg = ui.dialog()
    if persistent:
        dlg.props("persistent")
    dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    return dlg


def sep():
    ui.element("div").style("width:1px;height:30px;background:var(--c-border);flex-shrink:0")


def gap(h=8):
    ui.element("div").style(f"height:{h}px")


def safe_filename(name: str, default: str = "file", max_len: int = 80) -> str:
    """Make a string safe to use as a Windows file name."""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name or "")).strip(" .")
    return s[:max_len] or default


def _tk_dialog(kind: str, title: str) -> Optional[str]:
    """Native open-file / choose-folder dialog. Returns None if it could not be shown.

    Runs in a worker thread (asyncio.to_thread); the Tk root is created and
    destroyed in that same thread.
    """
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            if kind == "folder":
                return filedialog.askdirectory(title=title) or ""
            return filedialog.askopenfilename(
                title=title,
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            ) or ""
        finally:
            root.destroy()
    except Exception:
        log.exception("Native %s dialog failed", kind)
        return None


async def pick_file(title: str) -> str:
    import asyncio
    path = await asyncio.to_thread(_tk_dialog, "file", title)
    if path is None:
        notify("Could not open the file browser, paste the path instead", "warning")
    return path or ""


async def pick_folder(title: str) -> str:
    import asyncio
    path = await asyncio.to_thread(_tk_dialog, "folder", title)
    if path is None:
        notify("Could not open the folder browser", "warning")
    return path or ""


def clean_path(text: str) -> str:
    """Strip whitespace and the quotes Windows 'Copy as path' adds."""
    return (text or "").strip().strip('"').strip("'").strip()
