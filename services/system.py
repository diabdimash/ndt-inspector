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


def legal_file(name: str) -> Path | None:
    """LICENSE.txt or THIRD_PARTY_NOTICES.txt: next to the exe in the packaged
    app (the build puts them there), in the project when run from source."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    path = base / name
    return path if path.is_file() else None
