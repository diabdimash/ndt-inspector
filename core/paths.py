"""
Where NDT Inspector keeps its data.

Windows: %LOCALAPPDATA%\\NDTInspector (database, presets, logs, updates).
Older versions used the roaming profile (%APPDATA%\\NDTInspector); a large
SQLite database does not belong there (roaming / redirected profiles copy it
at every log-on and can corrupt it), so existing data is moved over once.
"""

import logging
import os
import re
import shutil
import sys
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_lock = threading.Lock()
_moved: set = set()


def _windows_dirs():
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "NDTInspector"
    roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "NDTInspector"
    return local, roaming


def _move_from_roaming(local: Path, roaming: Path) -> None:
    """Copy data from the old roaming folder once, then mark the old folder."""
    if local == roaming or (local / "data.db").exists() or not (roaming / "data.db").exists():
        return
    try:
        # Downloaded updates are not data (and their deep paths can exceed
        # MAX_PATH). The database goes last, so a copy that fails half way
        # is retried on the next start instead of looking complete.
        shutil.copytree(roaming, local, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("updates", "data.db"))
        shutil.copy2(roaming / "data.db", local / "data.db")
        log.info("Moved app data from %s to %s", roaming, local)
    except OSError:
        log.exception("Could not copy app data from %s", roaming)
        return
    try:
        roaming.rename(roaming.with_name("NDTInspector (moved to LocalAppData)"))
    except OSError as e:   # e.g. an old copy of the app still has it open
        log.warning("Copied data but could not rename %s: %s", roaming, e)


def get_data_dir() -> Path:
    """Return the platform-appropriate writable data directory (created)."""
    if sys.platform == "win32":
        local, roaming = _windows_dirs()
        with _lock:
            key = str(local)
            if key not in _moved:
                _move_from_roaming(local, roaming)
                _moved.add(key)
        p = local
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / "NDTInspector"
    else:
        xdg = os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")
        p = Path(xdg) / "ndt_inspector"
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_filename(name: str, default: str = "file", max_len: int = 80) -> str:
    """Make a string safe to use as a Windows file name."""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name or "")).strip(" .")
    return s[:max_len] or default
