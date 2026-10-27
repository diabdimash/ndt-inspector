"""Shared UI building blocks for NDT Inspector screens.

Looks come from assets/app.css; these helpers only attach its classes.
"""

import asyncio
import logging
from datetime import datetime
from pathlib import Path

from nicegui import ui

from core.cleanliness import status_for

log = logging.getLogger(__name__)

STYLESHEET = Path(__file__).resolve().parent / "assets" / "app.css"
ICON = STYLESHEET.with_name("icon.ico")                 # made by tools/make_icon.py
ICON_PNG = STYLESHEET.with_name("icon.png")
ICON_SMALL_SVG = STYLESHEET.with_name("icon-small.svg")
STATUS_LABELS = {"good": "Good", "warning": "Warning", "fail": "Fail"}


def notify(msg, type_="positive"):
    try:
        ui.notify(msg, type=type_, position="bottom", close_button=True)
    except RuntimeError:
        pass


def button(text: str = "", on_click=None, *, kind: str = "", icon: str | None = None,
           tooltip: str | None = None) -> ui.button:
    """A button in the app's style. kind: "", primary, ghost, danger, icon, lg
    (several separated by spaces)."""
    b = ui.button(text, icon=icon, on_click=on_click, color=None).props("flat no-caps no-ripple")
    b.classes("btn " + " ".join(f"btn-{k}" for k in kind.split()))
    if tooltip:
        b.tooltip(tooltip)
    return b


def field(el, *classes: str):
    """Give a Quasar input / select / number the app's compact field style."""
    return el.props("dense outlined hide-bottom-space").classes("fld " + " ".join(classes))


def div(*classes: str, text: str | None = None):
    """A div with stylesheet classes, or a text label with them."""
    if text is not None:
        return ui.label(text).classes(" ".join(classes))
    return ui.element("div").classes(" ".join(classes))


def marker(*parts) -> str:
    """A test marker from parts (markers cannot contain spaces)."""
    return "-".join(str(p) for p in parts).replace(" ", "_")


def span(text: str, *classes: str) -> ui.label:
    el = ui.label(text)
    el.tag = "span"
    return el.classes(" ".join(classes))


def chip(text: str, kind: str = "") -> ui.label:
    """A plain tag (model, pipe code, counts)."""
    return span(text, "chip", kind)


def badge(text: str, kind: str = "") -> ui.label:
    """A state badge: pill with a coloured dot. kind: good, warning, fail or ""."""
    return span(text, "badge", kind)


def status_chip(status: str, count: int | None = None) -> ui.label:
    """The one way a Good / Warning / Fail status is shown."""
    label = STATUS_LABELS.get(status, status.title())
    return badge(f"{count} {label}" if count is not None else label, status)


def decision_badge(is_real: bool) -> ui.label:
    return badge("Real" if is_real else "Not real", "good" if is_real else "fail")


def bar(pct: float, kind: str, *classes: str):
    """A small bar filled to ``pct`` (0-100). The width is data, so inline."""
    with ui.element("div").classes("bar " + " ".join(classes)) as outer:
        ui.element("div").classes(f"fill-{kind}").style(f"width:{max(0.0, min(pct, 100.0)):.1f}%")
    return outer


def quality_bar(pct: float):
    kind = status_for(pct)
    with ui.element("span").classes("qbar"):
        bar(pct, kind)
        span(f"{pct:.1f}%", f"c-{kind}", "num", "text-weight-medium")


def loading(title: str, detail: str = ""):
    """A centred spinner with a line saying what is happening."""
    with div("loading", "fade-in") as box:
        div("spinner", "lg")
        div("loading-title", text=title)
        if detail:
            div(text=detail)
    return box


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


def confirm(host, title: str, text: str, action: str, on_confirm, danger: bool = True):
    """A small Cancel / ``action`` dialog; ``on_confirm`` may be async."""
    with new_dialog(host) as dlg, ui.card().classes("dlg"):
        div("dlg-title", text=title)
        div("dlg-text", text=text)
        with div("dlg-actions"):
            button("Cancel", dlg.close, kind="ghost")

            async def _go():
                dlg.close()
                result = on_confirm()
                if asyncio.iscoroutine(result):
                    await result
            button(action, _go, kind="danger-solid" if danger else "primary").mark("confirm")
    dlg.open()
    return dlg


def fmt_mm(v: float | None, digits: int = 2) -> str:
    return "-" if v is None else f"{v:.{digits}f}"


def fmt_when(iso: str) -> str:
    """'Today 11:20', 'Oct 24' or '2025-03-01' for an ISO time."""
    if not iso:
        return "-"
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return iso[:16]
    now = datetime.now()
    if t.date() == now.date():
        return f"Today {t:%H:%M}"
    if t.year == now.year:
        return f"{t:%b} {t.day}"
    return f"{t:%Y-%m-%d}"


def initials(name: str) -> str:
    parts = [p for p in name.replace(".", " ").replace("_", " ").split() if p]
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


def _tk_dialog(kind: str, title: str) -> str | None:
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
    path = await asyncio.to_thread(_tk_dialog, "file", title)
    if path is None:
        notify("Could not open the file browser, paste the path instead", "warning")
    return path or ""


async def pick_folder(title: str) -> str:
    path = await asyncio.to_thread(_tk_dialog, "folder", title)
    if path is None:
        notify("Could not open the folder browser", "warning")
    return path or ""
