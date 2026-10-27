"""
Set-up of the app window's own process (pywebview on Microsoft WebView2).

The window runs in a child process of the app. ``prepare()`` is called there
before the window exists and:

  - makes the process per-monitor DPI aware, so text is drawn at each
    monitor's real resolution. (pywebview asks only for "system" awareness;
    Windows then stretches the window as a bitmap on any monitor whose
    scaling differs from the main one, and the text goes blurry.)
  - sets the page zoom when WebView2 is ready: the size chosen in Settings,
    or the last Ctrl + mouse wheel zoom, or on "auto" a size that suits the
    screen (larger on big monitors), and keeps following Settings while
    the app runs.

The zoom lives in ``window.json`` in the data folder, shared with the
server process (services/system.py writes it from Settings).
"""

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

ZOOM_FILE = "window.json"
# Auto zoom by the logical width of the screen (pixels at 100 %)
AUTO_STEPS = [(2400, 1.25), (1900, 1.1)]


def zoom_path() -> Path:
    from core.paths import get_data_dir
    return get_data_dir() / ZOOM_FILE


def read_zoom() -> float | str:
    """The saved zoom: a factor, or "auto"."""
    try:
        value = json.loads(zoom_path().read_text(encoding="utf-8")).get("zoom", "auto")
        return value if value == "auto" else min(max(float(value), 0.5), 3.0)
    except (OSError, ValueError, TypeError, AttributeError):
        return "auto"


def write_zoom(value: float | str) -> None:
    path = zoom_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"zoom": value if value == "auto" else round(float(value), 2)}), encoding="utf-8")
    os.replace(tmp, path)


def auto_zoom(logical_width: float) -> float:
    for width, zoom in AUTO_STEPS:
        if logical_width >= width:
            return zoom
    return 1.0


def _logical_screen_width(hwnd: int) -> float:
    """Width of the monitor showing ``hwnd``, in pixels at 100 % scaling."""
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    user32, shcore = ctypes.windll.user32, ctypes.windll.shcore
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    mon = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)          # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(info))
    dpi_x, dpi_y = wintypes.UINT(96), wintypes.UINT(96)
    shcore.GetDpiForMonitor(ctypes.c_void_p(mon), 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
    return (info.rcMonitor.right - info.rcMonitor.left) * 96 / (dpi_x.value or 96)


def _apply(webview) -> None:
    """Set the zoom now, save Ctrl + wheel changes, follow Settings and, on
    auto, the monitor the window is moved to."""
    hwnd = int(webview.Handle.ToInt64())      # read on the UI thread, used from the watcher too

    def wanted() -> float:
        value = read_zoom()
        if value != "auto":
            return float(value)
        return auto_zoom(_logical_screen_width(hwnd))

    applying = {"on": False}

    def set_zoom(z: float) -> None:
        if abs(webview.ZoomFactor - z) > 0.005:
            applying["on"] = True
            webview.ZoomFactor = z
            applying["on"] = False

    def changed(sender, _):
        if not applying["on"]:       # the user zoomed (Ctrl + wheel): remember it
            write_zoom(sender.ZoomFactor)

    set_zoom(wanted())
    webview.ZoomFactorChanged += changed

    def follow():
        from System import Action
        last = wanted()
        while True:
            time.sleep(0.5)
            try:
                z = wanted()             # Settings changed, or moved to another monitor on auto
                if abs(z - last) > 0.005:
                    last = z
                    webview.Invoke(Action(lambda z=z: set_zoom(z)))
            except Exception:
                log.debug("Zoom not applied", exc_info=True)
                return                   # the window is gone
    threading.Thread(target=follow, name="window-zoom", daemon=True).start()


def prepare() -> None:
    """Call in the window process while it starts, before the window exists.

    Only cheap work happens here: the process is still starting up as a
    multiprocessing child (loading .NET now hangs the packaged app). The
    WebView2 hook is installed by wrapping the function the process then
    runs (NiceGUI's window opener, found by name when it is unpickled)."""
    if os.name != "nt":
        return
    import ctypes
    try:   # per-monitor v2 (Windows 10 1703+); pywebview's later "system" request is then ignored
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
    from nicegui.native import native_mode
    open_window = native_mode._open_window

    def _open_window(*args, **kwargs):
        _hook_webview2()
        return open_window(*args, **kwargs)
    native_mode._open_window = _open_window


def _hook_webview2() -> None:
    try:
        from webview.platforms import edgechromium
    except Exception:   # no WebView2 / .NET: the window falls back to pywebview's defaults
        log.debug("WebView2 set-up skipped", exc_info=True)
        return
    original = edgechromium.EdgeChrome.on_webview_ready

    def on_webview_ready(self, sender, args):
        original(self, sender, args)
        if args.IsSuccess:
            try:
                _apply(self.webview)
            except Exception:
                log.exception("Could not set the window zoom")
    edgechromium.EdgeChrome.on_webview_ready = on_webview_ready  # type: ignore[method-assign]
