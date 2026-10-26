"""App-wide facts and housekeeping: who is working, where data lives."""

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
