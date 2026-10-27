"""
Starting, stopping and guarding the packaged app.

The packaged app shows its screens in a window of its own (pywebview on
Microsoft Edge WebView2); closing the window stops the app. Where WebView2
is missing, or with NDT_BROWSER=1, it uses a browser tab instead and stops
by itself once the last tab has been closed for a short while (a page
reload reconnects well within the grace period). Starting it while it is already running brings the running copy to the
front instead of starting a second server (a per-log-on mutex closes the
race between two quick double-clicks).

The local server only answers the app's window or browser: requests must carry the
per-launch access key (given to the browser once in the URL, then kept in
an HttpOnly cookie) and a localhost Host header. Other users on a shared
Windows server, and web pages trying to reach 127.0.0.1, are refused.
"""

import asyncio
import hashlib
import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from nicegui import app, background_tasks
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse

from core.paths import get_data_dir

log = logging.getLogger(__name__)

PING_PATH = "/_ndt/ping"
PING_TEXT = "ndt-inspector"
COOKIE = "ndt_key"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}

# Seconds without any open tab before the app stops. Overridable for tests.
STOP_AFTER_LAST_TAB = int(os.environ.get("NDT_IDLE_STOP_SECONDS") or 20)
# If the browser never connects (e.g. it failed to open), stop after this.
STOP_IF_NEVER_CONNECTED = 180

_mutex_handle = None   # held for the life of the process
_window = False        # the screens are in the app's own window, not a browser tab
APP_MUTEX = "NDTInspectorRunning"   # = AppMutex in installer/NDT Inspector.iss


def _instance_file() -> Path:
    return get_data_dir() / "running.json"


def acquire_single_instance() -> bool:
    """True if this is the only starting/running copy in this Windows log-on
    session (named mutex in the per-session Local namespace)."""
    global _mutex_handle
    if os.name != "nt":
        return True
    import ctypes
    digest = hashlib.sha256(str(get_data_dir()).lower().encode()).hexdigest()[:16]
    name = "Local\\NDTInspector-" + digest
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, name)
    already = ctypes.GetLastError() == 183   # ERROR_ALREADY_EXISTS
    if not handle:
        return True   # cannot tell; the instance-file check still applies
    if already:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return False
    _mutex_handle = handle
    # Fixed name the installer checks (AppMutex), so it asks to quit the app
    kernel32.CreateMutexW(None, False, APP_MUTEX)
    return True


def running_instance_url(wait_seconds: float = 0) -> str | None:
    """Browser URL (with access key) of the copy already running for this
    user, if it answers with the identity recorded in its instance file."""
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            info = json.loads(_instance_file().read_text(encoding="utf-8"))
            port = int(info["port"])
            ping = f"http://127.0.0.1:{port}{PING_PATH}"
            with urllib.request.urlopen(ping, timeout=1.5) as r:
                answer = r.read().decode("utf-8", "replace").strip()
            if answer == f"{PING_TEXT}:{info['instance']}":
                key = info.get("key") or ""
                return f"http://{info.get('host') or '127.0.0.1'}:{port}/" + (f"?key={key}" if key else "")
        except (OSError, ValueError, KeyError) as e:
            log.debug("No running copy found: %s", e)
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.5)


def in_window() -> bool:
    """True when the screens are in the app's own window (no browser)."""
    return _window


_WEBVIEW2_KEY = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def webview2_available() -> bool:
    """True if the Microsoft Edge WebView2 Runtime is installed (it comes
    with Windows 11 and current Windows 10; the app window needs it)."""
    if os.name != "nt":
        return False
    import winreg
    places = ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + _WEBVIEW2_KEY),
              (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + _WEBVIEW2_KEY),
              (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + _WEBVIEW2_KEY))
    for hive, path in places:
        try:
            with winreg.OpenKey(hive, path) as k:
                if str(winreg.QueryValueEx(k, "pv")[0]) not in ("", "0.0.0.0"):  # noqa: S104 - a version, not an address
                    return True
        except OSError:
            continue
    return False


def focus_window() -> bool:
    """Bring the running copy's window to the front; False if it has none
    (it runs in a browser tab). Windows lets a process the user just started
    hand over the focus, which the running copy itself could not take."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    exe = os.path.basename(sys.executable).lower()

    def image_name(pid: int) -> str:
        handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            ok = kernel32.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, buf, ctypes.byref(size))
            return os.path.basename(buf.value).lower() if ok else ""
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))

    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _each(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) \
                and not user32.GetWindow(hwnd, 4):           # GW_OWNER: top-level only
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != os.getpid() and image_name(pid.value) == exe:
                found.append(hwnd)
        return True

    user32.EnumWindows(_each, 0)
    if not found:
        return False
    if user32.IsIconic(found[0]):
        user32.ShowWindow(found[0], 9)                       # SW_RESTORE
    user32.SetForegroundWindow(found[0])
    return True


# Title bar and border in the app's colours (sidebar grey, border grey, text)
# instead of the system's; Windows 11 only, ignored elsewhere
_FRAME_COLOURS = {35: 0xFAFAFA, 36: 0x333333, 34: 0xEBEBEB}   # DWMWA_CAPTION / TEXT / BORDER_COLOR


def style_window_frame(timeout: float = 30.0) -> bool:
    """Wait for the app window (a child process) and colour its frame."""
    if os.name != "nt":
        return False
    import ctypes
    import multiprocessing
    from ctypes import wintypes
    user32, dwmapi = ctypes.windll.user32, ctypes.windll.dwmapi
    seen: dict = {"pids": set(), "windows": []}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _each(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in seen["pids"] and user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            seen["windows"].append(hwnd)
        return True

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        seen["pids"], seen["windows"] = {p.pid for p in multiprocessing.active_children()}, []
        user32.EnumWindows(_each, 0)
        for hwnd in seen["windows"]:
            for attr, rgb in _FRAME_COLOURS.items():
                colour = wintypes.DWORD(((rgb & 0xFF) << 16) | (rgb & 0xFF00) | (rgb >> 16))   # 0x00BBGGRR
                dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(colour), ctypes.sizeof(colour))
        if seen["windows"]:
            return True
        time.sleep(0.2)
    return False


def _hostname(host: str) -> str:
    host = (host or "").strip().lower()
    if host.startswith("["):                 # [::1]:8090
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0]


def check_request(host: str, path: str, cookie_key: str | None,
                  query_key: str | None, key: str | None, app_host: str | None = None) -> str:
    """Decide a request: 'allow', 'login' (valid key in the URL: set the
    cookie), 'forbidden_host' or 'forbidden'. ``key`` None disables the key
    check (development); the Host check always applies.

    ``app_host`` is the launch's own name (ndt-<random>.localhost): pages are
    served under it only, so the access cookie, which browsers share between
    all ports of one host name, is never sent to another server on 127.0.0.1.
    The ping (no key, no data) also answers on 127.0.0.1 for a second start."""
    name = _hostname(host)
    if path == PING_PATH:
        return "allow" if name in LOCAL_HOSTS or name == app_host else "forbidden_host"
    if name != app_host if app_host else name not in LOCAL_HOSTS:
        return "forbidden_host"
    if key is None:
        return "allow"
    if cookie_key and secrets.compare_digest(cookie_key, key):
        return "allow"
    if query_key and secrets.compare_digest(query_key, key):
        return "login"
    return "forbidden"


# A standalone page (refused requests never get the app stylesheet)
_FORBIDDEN_PAGE = (
    "<!doctype html><meta charset=utf-8><title>NDT Inspector</title>"
    "<style>body{font:14px Inter,'Segoe UI',system-ui,sans-serif;color:#333}"
    "main{max-width:440px;margin:15vh auto;text-align:center}h1{font-size:18px}</style>"
    "<main><h1>NDT Inspector</h1>"
    "<p>Open NDT Inspector from its shortcut on this computer.</p></main>"
)


def install(port: int, auto_stop: bool, require_key: bool, open_browser: bool,
            window: bool = False) -> str:
    """Register the guard, ping route, instance file and idle watchdog.
    Returns the address that opens the app (with the access key).

    In a window (``window``) the app stops when the window closes, so there
    is no idle watchdog: a laptop waking from sleep must find it running."""
    global _window
    _window = window
    connected = set()
    state = {"since": time.monotonic(), "ever": False}
    key = secrets.token_urlsafe(24) if require_key else None
    # A host name of this launch's own (browsers resolve *.localhost to this PC)
    app_host = f"ndt-{secrets.token_hex(6)}.localhost" if require_key else None
    instance = secrets.token_hex(8)

    @app.middleware("http")
    async def _guard(request, call_next):
        decision = check_request(request.headers.get("host", ""), request.url.path,
                                 request.cookies.get(COOKIE), request.query_params.get("key"), key, app_host)
        if decision == "allow":
            return await call_next(request)
        if decision == "login":   # drop the key from the address bar
            resp = RedirectResponse(request.url.path, status_code=303)
            resp.set_cookie(COOKIE, key or "", httponly=True, samesite="strict")
            return resp
        if decision == "forbidden_host":
            return PlainTextResponse("Forbidden", status_code=403)
        return HTMLResponse(_FORBIDDEN_PAGE, status_code=403)

    @app.get(PING_PATH)
    def _ping():
        return PlainTextResponse(f"{PING_TEXT}:{instance}")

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
                shutdown()
                return

    start_url = f"http://{app_host or '127.0.0.1'}:{port}/" + (f"?key={key}" if key else "")

    async def _open_browser_when_ready():
        for _ in range(100):   # wait until the server accepts connections
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                await asyncio.sleep(0.1)
        webbrowser.open(start_url)

    def _startup():
        try:
            _instance_file().write_text(json.dumps(
                {"pid": os.getpid(), "port": port, "instance": instance, "key": key or "",
                 "host": app_host or ""}),
                encoding="utf-8")
        except OSError as e:
            log.warning("Could not write instance file: %s", e)
        if auto_stop and not window:
            background_tasks.create(_watchdog(), name="idle-stop")
        if open_browser:
            background_tasks.create(_open_browser_when_ready(), name="open-browser")
        if auto_stop:
            threading.Thread(target=watch_for_stop, name="exit-watch", daemon=True).start()
        if window:
            threading.Thread(target=style_window_frame, name="window-frame", daemon=True).start()

    def _shutdown():
        try:
            f = _instance_file()
            if json.loads(f.read_text(encoding="utf-8")).get("pid") == os.getpid():
                f.unlink()
        except (OSError, ValueError) as e:
            log.debug("Instance file not removed: %s", e)
        from services.system import close_database
        close_database()
        log.info("NDT Inspector stopped")

    app.on_startup(_startup)
    app.on_shutdown(_shutdown)
    return start_url


# How long a stopping server may take before the process is ended anyway
FORCE_EXIT_AFTER = 10.0


def _force_exit(reason: str) -> None:
    log.warning("%s, ending the process", reason)
    import multiprocessing
    for child in multiprocessing.active_children():   # the app window
        child.terminate()
    from services.system import close_database
    close_database()
    logging.shutdown()
    os._exit(0)


def watch_for_stop(force_after: float = FORCE_EXIT_AFTER, poll: float = 1.0, server=None) -> None:
    """End the process if the server has been stopping for ``force_after``
    seconds, whatever started the stop (Quit, the idle timer, an update, or
    the server itself). Runs in a daemon thread for the app's lifetime."""
    if server is None:
        from nicegui.server import Server
        server = Server.instance
    since = None
    while True:
        time.sleep(poll)
        if not getattr(server, "should_exit", False):
            since = None
            continue
        since = since or time.monotonic()
        if time.monotonic() - since >= force_after:
            _force_exit(f"Server still stopping after {force_after:.0f}s")
            return


def shutdown(force_after: float = FORCE_EXIT_AFTER) -> None:
    """Stop the server; if the process is still alive ``force_after``
    seconds later, close the database and end it.

    The web server occasionally hangs while stopping (a browser connection
    that never closes). A copy left running holds its files, so the next
    start, an update or a rebuild cannot replace them.
    """
    def _force():
        time.sleep(force_after)
        _force_exit(f"Server did not stop within {force_after:.0f}s")
    threading.Thread(target=_force, name="force-exit", daemon=True).start()
    app.shutdown()
