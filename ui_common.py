# """Shared UI helper functions for NDT Inspector."""

# from nicegui import ui

# VERSION = "2.0"


# def notify(msg, type_="positive"):
#     try:
#         ui.notify(msg, type=type_, position="bottom", close_button=True)
#     except RuntimeError:
#         pass


# def badge(status):
#     c = {"good": "badge-good", "warning": "badge-warning"}.get(status, "badge-fail")
#     label = {"good": "GOOD", "warning": "WARN", "fail": "FAIL"}.get(status, status.upper())
#     return f'<span class="badge {c}">{label}</span>'


# def qcolor(pct):
#     if pct >= 90: return "var(--c-good)"
#     if pct >= 80: return "var(--c-warn)"
#     return "var(--c-fail)"


# def sep():
#     ui.element("div").style("width:1px;height:24px;background:var(--c-border);flex-shrink:0")


# def gap(h=8):
#     ui.element("div").style(f"height:{h}px")


"""Shared UI helper functions for NDT Inspector."""

from nicegui import ui

VERSION = "2.0"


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
    if pct >= 90: return "var(--c-good)"
    if pct >= 80: return "var(--c-warn)"
    return "var(--c-fail)"


def sep():
    ui.element("div").style("width:1px;height:30px;background:var(--c-border);flex-shrink:0")


def gap(h=8):
    ui.element("div").style(f"height:{h}px")