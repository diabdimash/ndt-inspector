"""App-wide facts and housekeeping: who is working, where data lives."""

import sys
from pathlib import Path

from core import storage
from core.paths import get_data_dir


def current_user() -> str:
    return storage.current_user()


def data_dir() -> Path:
    return get_data_dir()


def close_database() -> None:
    """Close every database connection (on shutdown)."""
    storage.close_all_connections()


def window_zoom() -> float | str:
    """The app window's zoom: a factor (1.0 = 100 %) or "auto"."""
    from window_host import read_zoom
    return read_zoom()


def set_window_zoom(value: float | str) -> None:
    """Saved for the next start and applied by the open window within a second."""
    from window_host import write_zoom
    write_zoom(value)


def legal_file(name: str) -> Path | None:
    """LICENSE.txt or THIRD_PARTY_NOTICES.txt: next to the exe in the packaged
    app (the build puts them there), in the project when run from source."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    path = base / name
    return path if path.is_file() else None
