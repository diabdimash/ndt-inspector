"""
NDT Data Quality Inspector - Entry Point

Run (development): python main.py
Run (packaged):    double-click NDT Inspector.exe (no console window; logs go
                   to %LOCALAPPDATA%\\NDTInspector\\logs\\app.log)
Self-test:         NDT Inspector.exe --selftest [--selftest-out FILE]  (used by build_app.py)
"""

import logging
import os
import sys
import threading
from multiprocessing import freeze_support

# When packaged by PyInstaller, set correct base path
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
    os.chdir(BASE_DIR)
    sys.path.insert(0, BASE_DIR)
    if hasattr(sys, '_MEIPASS'):
        sys.path.insert(0, sys._MEIPASS)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, BASE_DIR)

# The app window runs in a child process (the only one the app starts); set
# it up before the window exists. Packaged, the child is this exe started
# with --multiprocessing-fork; from source, Python imports this file in the
# child as __mp_main__ (and has already replaced sys.argv).
if "--multiprocessing-fork" in sys.argv or __name__ == "__mp_main__":
    import window_host
    window_host.prepare()


def selftest() -> int:
    """Exercise every bundled dependency without starting the UI."""
    import tempfile
    from pathlib import Path

    from core import ascan, calculate_cleanliness, parse_file, presets, storage  # noqa: F401  (import check)
    from export import export_to_excel, export_to_pdf
    from models import FileAnalysis
    from services import files, reports, reviews, sessions, system  # noqa: F401  (import check)
    from services import presets as service_presets  # noqa: F401  (import check)

    base = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    css = base / "assets" / "app.css"
    if not css.is_file() or ".sidebar" not in css.read_text(encoding="utf-8"):
        print(f"selftest: stylesheet missing at {css}")
        return 1
    from export.pdf_export import LOGO  # the report header's logo, found from the compiled module
    if not LOGO.is_file():
        print(f"selftest: report logo missing at {LOGO}")
        return 1
    gf = parse_file(str(base / "samples" / "sample_BR_issues.csv"))
    if not gf.is_valid:
        print(f"selftest: sample parse failed: {gf.error}")
        return 1
    fa = FileAnalysis(filename=gf.filename, grid_file=gf, manufacturer="MR-6",
                      pipe_type="Booster Line", joint_type="Standard", nominal_in=0.5,
                      minimum_mm=12.65)
    fa.stats = calculate_cleanliness(gf.grid_data, fa.nominal_mm, fa.minimum_mm,
                                     gf.row_labels, gf.col_labels)
    data = [fa.to_export_dict(include_cells=True)]
    with tempfile.TemporaryDirectory() as td:
        export_to_excel(data, Path(td) / "t.xlsx", session_name="selftest")
        export_to_pdf(data, Path(td) / "t.pdf", session_name="selftest <&>")

    # Update signatures: proves cryptography is bundled and working
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from core import updater
    key = Ed25519PrivateKey.generate()
    priv = base64.b64encode(key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())).decode()
    pub = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    signed = updater.sign_manifest({"version": "0.0.1"}, priv)
    assert updater.verify_manifest(signed, pub)["version"] == "0.0.1"

    # The app window: pywebview, its .NET bridge and the WebView2 assemblies
    if os.name == "nt":
        from webview.platforms import edgechromium  # noqa: F401  (import check)

    from version import __version__
    print(f"selftest OK: v{__version__}, {gf.size_str} grid, quality {fa.stats.quality_pct}%")
    return 0


_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _log_to_file():
    """No console in the packaged app: send stdout, stderr and logging to a
    file (the web server needs real streams to write to)."""
    from core.paths import get_data_dir
    log_dir = get_data_dir() / "logs"
    log_dir.mkdir(exist_ok=True)
    path = log_dir / "app.log"
    try:
        if path.exists() and path.stat().st_size > 5 * 1024 * 1024:
            path.replace(log_dir / "app.log.1")
    except OSError:
        pass
    stream = open(path, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = stream
    logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT, stream=stream, force=True)
    threading.Thread(target=_keep_log_small, args=(path,), name="log-size", daemon=True).start()
    return path


_LOG_MAX_BYTES = 5 * 1024 * 1024


def _keep_log_small(path, every: float = 600) -> None:
    """The app may run for days: every few minutes, a log over 5 MB is copied
    to app.log.1 and emptied (it stays open in append mode, so writing goes on)."""
    import shutil
    import time
    while True:
        time.sleep(every)
        try:
            if path.stat().st_size > _LOG_MAX_BYTES:
                shutil.copyfile(path, path.with_name("app.log.1"))
                os.truncate(path, 0)
        except OSError:
            pass


def _show_error(message: str):
    """Message box for start-up failures (there is no console to print to)."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "NDT Inspector", 0x10)
    except (OSError, AttributeError, ImportError):
        logging.warning("Could not show the error message box")


if __name__ == "__main__":
    freeze_support()  # MUST be first statement in main guard (NiceGUI docs)

    if "--selftest" in sys.argv:
        # Results go to --selftest-out when there is no console to print to
        out = None
        if "--selftest-out" in sys.argv:
            out = open(sys.argv[sys.argv.index("--selftest-out") + 1], "w", encoding="utf-8")
            sys.stdout = sys.stderr = out
        logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)
        try:
            rc = selftest()
        except Exception:
            import traceback
            traceback.print_exc()
            rc = 1
        if out:
            out.close()
        sys.exit(rc)

    frozen = getattr(sys, 'frozen', False)
    log_path = None
    if frozen or sys.stdout is None:
        log_path = _log_to_file()
    else:
        logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)

    # Diagnostics: NDT_DEBUG_STACKS=<seconds> writes every thread's stack to
    # the log after that many seconds (for a copy that hangs instead of stopping)
    if (debug_after := os.environ.get("NDT_DEBUG_STACKS", "")).isdigit():
        import faulthandler
        faulthandler.dump_traceback_later(int(debug_after), file=sys.stderr)

    if frozen:
        try:
            from app import run
            run()
        except Exception:
            logging.exception("NDT Inspector failed to start")
            _show_error("NDT Inspector could not start.\n\n"
                        f"Details are in:\n{log_path}")
            sys.exit(1)
        sys.exit(0)

    from app import VERSION, run

    if not frozen:
        print("=" * 60)
        print(f"  NDT Data Quality Inspector v{VERSION}")
        print("  Pipe Integrity Assessment Tool")
        print("=" * 60)
        print()
        print("Starting application...")
        print("Open http://localhost:8090 in your browser")
        print()
        print("Press Ctrl+C to stop the server.")
        print()
    run()
