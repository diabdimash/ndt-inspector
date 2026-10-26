"""
SQLite-based storage for NDT Inspector.

Single database file stores:
  - sessions table: lightweight metadata (instant listing)
  - files table: per-file config + gzip-compressed grid data

Location: platform-appropriate app data directory (see core/paths.py).
  Windows:  %LOCALAPPDATA%\\NDTInspector\\data.db
  macOS:    ~/Library/Application Support/NDTInspector/data.db
  Linux:    ~/.local/share/ndt_inspector/data.db
"""

import getpass
import gzip
import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from core.paths import get_data_dir

log = logging.getLogger(__name__)

# Cached per-file stats columns, in the order they are written.
_STATS_COLUMNS = (
    "quality_pct", "total_cells", "valid_cells", "empty_or_zero",
    "negative_values", "above_threshold", "below_minimum", "below_min_real",
    "below_80", "below_60", "below_40", "total_filtered",
    "min_value", "max_value", "mean_value", "status",
)
_STATS_DEFAULTS = {"status": "fail", "min_value": None, "max_value": None, "mean_value": None}


def _stats_values(stats: dict) -> list:
    return [stats.get(c, _STATS_DEFAULTS.get(c, 0)) for c in _STATS_COLUMNS]


# ── Data directory ───────────────────────────────────────────────────────────

def get_db_path() -> Path:
    return get_data_dir() / "data.db"


# ── Database connection ──────────────────────────────────────────────────────

# One connection per thread: heavy work (uploads, recalculation, exports)
# runs in worker threads, and sqlite3 connections must not be shared
# across threads.
_LOCAL = threading.local()
_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY: set = set()
# Every connection opened, so all can be closed at shutdown. Each is still
# used only by the thread that opened it (check_same_thread is off only so
# that close_all_connections() may close them from the main thread).
_ALL_CONNS: list[sqlite3.Connection] = []
_ALL_LOCK = threading.Lock()


def close_all_connections() -> None:
    """Close every database connection (app shutdown, tests)."""
    with _ALL_LOCK:
        conns, _ALL_CONNS[:] = list(_ALL_CONNS), []
    for c in conns:
        try:
            c.close()
        except sqlite3.Error:
            pass
    _SCHEMA_READY.clear()


def _get_conn() -> sqlite3.Connection:
    """Get or create this thread's connection (WAL mode)."""
    db_path = get_db_path()
    conn = getattr(_LOCAL, "conn", None)
    if conn is not None and conn not in _ALL_CONNS:   # closed by close_all_connections
        conn = None
    if conn is None or getattr(_LOCAL, "path", None) != db_path:
        # isolation_level=None: transactions are explicit (BEGIN ... COMMIT),
        # so schema upgrades are atomic; other statements autocommit as before
        conn = sqlite3.connect(str(db_path), timeout=10, isolation_level=None,
                               check_same_thread=False)
        with _ALL_LOCK:
            _ALL_CONNS.append(conn)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")      # safe concurrent reads
        conn.execute("PRAGMA synchronous=NORMAL")     # good perf, safe enough
        conn.execute("PRAGMA foreign_keys=ON")
        with _SCHEMA_LOCK:
            if db_path not in _SCHEMA_READY:
                try:
                    _init_schema(conn, db_path)
                except Exception:
                    conn.close()
                    raise
                _SCHEMA_READY.add(db_path)
        _LOCAL.conn, _LOCAL.path = conn, db_path
    return conn


class StorageError(Exception):
    """The database cannot be used (the message says why and what to do)."""


# ── Schema versions ──────────────────────────────────────────────────────────
#
# PRAGMA user_version records which migrations a database has had. Each
# migration runs in one transaction together with the version bump, after a
# backup copy of the database has been taken; any failure rolls it back and
# stops start-up with a clear error instead of failing later on an INSERT.
# Migrations are idempotent so databases from before versioning (version 0,
# possibly with some columns already added by older releases) upgrade cleanly.

_BASE_TABLES = [
    """CREATE TABLE IF NOT EXISTS sessions (
        id            TEXT PRIMARY KEY,
        name          TEXT NOT NULL DEFAULT '',
        manufacturer  TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS files (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id    TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        filename      TEXT NOT NULL,
        manufacturer  TEXT NOT NULL DEFAULT '',
        pipe_type     TEXT NOT NULL DEFAULT 'Main Tube',
        joint_type    TEXT NOT NULL DEFAULT 'Slick',
        nominal_in    REAL NOT NULL DEFAULT 1.0,
        minimum_mm    REAL NOT NULL DEFAULT 0.0,
        rows          INTEGER NOT NULL DEFAULT 0,
        cols          INTEGER NOT NULL DEFAULT 0,
        file_size_kb  REAL NOT NULL DEFAULT 0.0,
        row_labels    TEXT NOT NULL DEFAULT '[]',
        col_labels    TEXT NOT NULL DEFAULT '[]',
        grid_blob     BLOB NOT NULL,
        created_at    TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_files_session ON files(session_id)",
    """CREATE TABLE IF NOT EXISTS cell_reviews (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        file_id       INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        row_idx       INTEGER NOT NULL,
        col_idx       INTEGER NOT NULL,
        row_label     TEXT NOT NULL DEFAULT '',
        col_label     TEXT NOT NULL DEFAULT '',
        cell_value    REAL NOT NULL DEFAULT 0,
        is_real       INTEGER NOT NULL DEFAULT 1,
        front_ns      REAL,
        back_ns       REAL,
        calc_thickness_mm REAL,
        reviewed_at   TEXT NOT NULL,
        UNIQUE(file_id, row_idx, col_idx)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_reviews_file ON cell_reviews(file_id)",
]


@contextmanager
def _transaction():
    """All statements inside commit together or not at all."""
    conn = _get_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def current_user() -> str:
    """Windows user name, recorded as the reviewer of cell reviews."""
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):
        return ""


def _columns(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_columns(conn: sqlite3.Connection, table: str, cols) -> None:
    existing = _columns(conn, table)
    for name, definition in cols:
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def _migration_1(conn):
    """Base tables plus the cached stats and A-scan columns that older
    releases added one by one."""
    for stmt in _BASE_TABLES:
        conn.execute(stmt)
    _add_columns(conn, "files", [
        ("quality_pct",     "REAL NOT NULL DEFAULT 0"),
        ("total_cells",     "INTEGER NOT NULL DEFAULT 0"),
        ("valid_cells",     "INTEGER NOT NULL DEFAULT 0"),
        ("empty_or_zero",   "INTEGER NOT NULL DEFAULT 0"),
        ("negative_values", "INTEGER NOT NULL DEFAULT 0"),
        ("above_threshold", "INTEGER NOT NULL DEFAULT 0"),
        ("below_minimum",   "INTEGER NOT NULL DEFAULT 0"),
        ("below_min_real",  "INTEGER NOT NULL DEFAULT 0"),
        ("below_80",        "INTEGER NOT NULL DEFAULT 0"),
        ("below_60",        "INTEGER NOT NULL DEFAULT 0"),
        ("below_40",        "INTEGER NOT NULL DEFAULT 0"),
        ("total_filtered",  "INTEGER NOT NULL DEFAULT 0"),
        ("min_value",       "REAL"),
        ("max_value",       "REAL"),
        ("mean_value",      "REAL"),
        ("status",          "TEXT NOT NULL DEFAULT 'fail'"),
        ("ascan_path",      "TEXT NOT NULL DEFAULT ''"),
    ])


def _migration_2(conn):
    """Traceability: who reviewed a cell, the full review history, and a
    fingerprint of each uploaded file."""
    _add_columns(conn, "cell_reviews", [("reviewer", "TEXT NOT NULL DEFAULT ''")])
    _add_columns(conn, "files", [("file_sha256", "TEXT NOT NULL DEFAULT ''")])
    conn.execute("""CREATE TABLE IF NOT EXISTS cell_review_history (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        file_id       INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        row_idx       INTEGER NOT NULL,
        col_idx       INTEGER NOT NULL,
        action        TEXT NOT NULL,          -- 'real', 'not_real' or 'cleared'
        cell_value    REAL,
        front_ns      REAL,
        back_ns       REAL,
        calc_thickness_mm REAL,
        minimum_mm    REAL,
        reviewer      TEXT NOT NULL DEFAULT '',
        at            TEXT NOT NULL
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_history_file "
                 "ON cell_review_history(file_id)")


_MIGRATIONS = [_migration_1, _migration_2]
SCHEMA_VERSION = len(_MIGRATIONS)
_BACKUPS_KEPT = 5


def _backup(conn: sqlite3.Connection, db_path: Path, version: int) -> Path:
    """Consistent copy of the database (SQLite online backup, WAL-safe)."""
    folder = db_path.parent / "backups"
    folder.mkdir(exist_ok=True)
    dest = folder / f"data-v{version}-{datetime.now():%Y%m%d-%H%M%S}.db"
    target = sqlite3.connect(str(dest))
    try:
        conn.backup(target)
    finally:
        target.close()
    for old in sorted(folder.glob("data-v*.db"))[:-_BACKUPS_KEPT]:
        old.unlink(missing_ok=True)
    return dest


def _init_schema(conn: sqlite3.Connection, db_path: Path):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise StorageError(
            f"The database at {db_path} was created by a newer NDT Inspector "
            f"(schema {version}, this version understands {SCHEMA_VERSION}). "
            "Update the app instead of using this older version.")
    if version == SCHEMA_VERSION:
        return
    has_data = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'").fetchone()
    backup = _backup(conn, db_path, version) if has_data else None
    for step in range(version, SCHEMA_VERSION):
        try:
            conn.execute("BEGIN IMMEDIATE")
            _MIGRATIONS[step](conn)
            conn.execute(f"PRAGMA user_version = {step + 1}")
            conn.execute("COMMIT")
        except Exception as e:
            conn.execute("ROLLBACK")
            log.exception("Database upgrade to schema %d failed", step + 1)
            where = f" A copy of the data from before the upgrade is at {backup}." if backup else ""
            raise StorageError(
                f"The database could not be upgraded (step {step + 1}): {e}.{where}") from e
    log.info("Database at schema %d%s", SCHEMA_VERSION,
             f" (backup before upgrade: {backup})" if backup else "")


# ── Compression helpers ──────────────────────────────────────────────────────

def _compress_grid(grid_data: list[list[Any]]) -> bytes:
    """Serialize grid to JSON then gzip. Typically 10-15x compression."""
    raw = json.dumps(grid_data, separators=(",", ":")).encode("utf-8")
    return gzip.compress(raw, compresslevel=6)


def _decompress_grid(blob: bytes) -> list[list[Any]]:
    """Decompress gzip blob back to grid."""
    raw = gzip.decompress(blob)
    return json.loads(raw)


# ── Session CRUD ─────────────────────────────────────────────────────────────

def new_session_id() -> str:
    return uuid.uuid4().hex[:12]


def create_session(name: str = "", manufacturer: str = "MR-6") -> str:
    """Create a new empty session. Returns session_id."""
    conn = _get_conn()
    sid = new_session_id()
    now = datetime.now().isoformat()
    conn.execute(
        "INSERT INTO sessions (id, name, manufacturer, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (sid, name, manufacturer, now, now),
    )
    conn.commit()
    return sid


def update_session_meta(session_id: str, name: str | None = None,
                         manufacturer: str | None = None):
    """Update session name and/or manufacturer."""
    conn = _get_conn()
    parts: list[str] = []
    vals: list[Any] = []
    if name is not None:
        parts.append("name=?"); vals.append(name)
    if manufacturer is not None:
        parts.append("manufacturer=?"); vals.append(manufacturer)
    if not parts:
        return
    parts.append("updated_at=?"); vals.append(datetime.now().isoformat())
    vals.append(session_id)
    conn.execute(f"UPDATE sessions SET {','.join(parts)} WHERE id=?", vals)
    conn.commit()


def rename_session(session_id: str, new_name: str):
    update_session_meta(session_id, name=new_name)


def delete_session(session_id: str):
    """Delete session and all its files (CASCADE)."""
    conn = _get_conn()
    conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))
    conn.commit()


def list_sessions() -> list[dict]:
    """List all sessions with file counts and quality stats. Instant — no grid data read."""
    conn = _get_conn()
    rows = conn.execute("""
        SELECT s.id, s.name, s.manufacturer, s.created_at, s.updated_at,
               COUNT(f.id) AS file_count,
               AVG(f.quality_pct) AS avg_quality,
               SUM(CASE WHEN f.status='good' THEN 1 ELSE 0 END) AS good_count,
               SUM(CASE WHEN f.status='warning' THEN 1 ELSE 0 END) AS warn_count,
               SUM(CASE WHEN f.status='fail' THEN 1 ELSE 0 END) AS fail_count,
               SUM(f.below_minimum) AS below_min
        FROM sessions s
        LEFT JOIN files f ON f.session_id = s.id
        GROUP BY s.id
        ORDER BY s.updated_at DESC
    """).fetchall()
    return [
        {
            "session_id":   r["id"],
            "name":         r["name"],
            "manufacturer": r["manufacturer"],
            "created_at":   r["created_at"],
            "saved_at":     r["updated_at"],
            "file_count":   r["file_count"],
            "avg_quality":  round(r["avg_quality"], 1) if r["avg_quality"] is not None else None,
            "good_count":   r["good_count"] or 0,
            "warn_count":   r["warn_count"] or 0,
            "fail_count":   r["fail_count"] or 0,
            "below_min":    r["below_min"] or 0,
        }
        for r in rows
    ]


def manufacturer_usage(name: str) -> int:
    """Number of sessions that use a manufacturer (model), directly or via a file."""
    conn = _get_conn()
    r = conn.execute(
        "SELECT COUNT(*) FROM sessions s WHERE s.manufacturer=? "
        "OR EXISTS (SELECT 1 FROM files f WHERE f.session_id=s.id AND f.manufacturer=?)",
        (name, name),
    ).fetchone()
    return r[0]


def get_session(session_id: str) -> dict | None:
    """Get session metadata only (no files)."""
    conn = _get_conn()
    r = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not r:
        return None
    return {
        "session_id": r["id"], "name": r["name"],
        "manufacturer": r["manufacturer"],
        "created_at": r["created_at"], "saved_at": r["updated_at"],
    }


# ── File CRUD ────────────────────────────────────────────────────────────────

def add_file(session_id: str, filename: str, grid_data: list[list[Any]],
             row_labels: list[str], col_labels: list[str],
             rows: int, cols: int, file_size_kb: float,
             manufacturer: str = "", pipe_type: str = "Main Tube",
             joint_type: str = "Slick", nominal_in: float = 1.0,
             minimum_mm: float = 0.0,
             stats: dict | None = None,
             file_sha256: str = "") -> int:
    """
    Add a file to a session. Compresses grid and stores as blob.
    Optionally stores pre-calculated stats dict and the SHA-256 of the
    uploaded file (shown in reports to identify the exact input).
    Returns file id.
    """
    blob = _compress_grid(grid_data)
    now = datetime.now().isoformat()

    columns = (
        "session_id", "filename", "manufacturer", "pipe_type", "joint_type",
        "nominal_in", "minimum_mm", "rows", "cols", "file_size_kb",
        "row_labels", "col_labels", "grid_blob", "file_sha256",
        *_STATS_COLUMNS, "created_at",
    )
    vals = [session_id, filename, manufacturer, pipe_type, joint_type,
            nominal_in, minimum_mm, rows, cols, file_size_kb,
            json.dumps(row_labels), json.dumps(col_labels), blob, file_sha256,
            *_stats_values(stats or {}), now]
    with _transaction() as conn:
        cur = conn.execute(
            f"INSERT INTO files ({', '.join(columns)}) VALUES ({','.join('?' * len(columns))})",
            vals,
        )
        conn.execute("UPDATE sessions SET updated_at=? WHERE id=?",
                     (now, session_id))
    return cur.lastrowid


def update_file_stats(file_id: int, stats: dict):
    """Update cached stats for a file after recalculation."""
    conn = _get_conn()
    conn.execute(
        f"UPDATE files SET {', '.join(c + '=?' for c in _STATS_COLUMNS)} WHERE id=?",
        [*_stats_values(stats), file_id],
    )
    conn.commit()


def update_file(file_id: int, pipe_type: str | None = None,
                joint_type: str | None = None,
                nominal_in: float | None = None,
                minimum_mm: float | None = None,
                manufacturer: str | None = None):
    """Update file config (no grid rewrite needed)."""
    conn = _get_conn()
    parts: list[str] = []
    vals: list[Any] = []
    if pipe_type is not None:     parts.append("pipe_type=?");   vals.append(pipe_type)
    if joint_type is not None:    parts.append("joint_type=?");  vals.append(joint_type)
    if nominal_in is not None:    parts.append("nominal_in=?");  vals.append(nominal_in)
    if minimum_mm is not None:    parts.append("minimum_mm=?");  vals.append(minimum_mm)
    if manufacturer is not None:  parts.append("manufacturer=?"); vals.append(manufacturer)
    if not parts:
        return
    vals.append(file_id)
    conn.execute(f"UPDATE files SET {','.join(parts)} WHERE id=?", vals)
    conn.commit()


def delete_file(file_id: int):
    """Delete a single file from its session."""
    conn = _get_conn()
    conn.execute("DELETE FROM files WHERE id=?", (file_id,))
    conn.commit()


def delete_files(file_ids: list[int]):
    """Delete multiple files in one transaction."""
    if not file_ids:
        return
    conn = _get_conn()
    placeholders = ",".join("?" * len(file_ids))
    conn.execute(f"DELETE FROM files WHERE id IN ({placeholders})", file_ids)
    conn.commit()


def load_session_files(session_id: str) -> list[dict]:
    """
    Load all files for a session, decompressing grids.
    This is the only expensive operation — called once when opening a session.
    """
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM files WHERE session_id=? ORDER BY created_at",
        (session_id,),
    ).fetchall()

    result = []
    for r in rows:
        grid_data = _decompress_grid(r["grid_blob"])
        result.append({
            "file_id":      r["id"],
            "filename":     r["filename"],
            "manufacturer": r["manufacturer"],
            "pipe_type":    r["pipe_type"],
            "joint_type":   r["joint_type"],
            "nominal_in":   r["nominal_in"],
            "minimum_mm":   r["minimum_mm"],
            "rows":         r["rows"],
            "cols":         r["cols"],
            "file_size_kb": r["file_size_kb"],
            "row_labels":   json.loads(r["row_labels"]),
            "col_labels":   json.loads(r["col_labels"]),
            "grid_data":    grid_data,
        })
    return result


def load_session_meta(session_id: str) -> list[dict]:
    """
    Load all files for a session WITH cached stats but WITHOUT grid data.
    This is the fast path for session open — no grid decompression at all.
    Returns list of dicts with file config + scalar stats.
    """
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, filename, manufacturer, pipe_type, joint_type, "
        "nominal_in, minimum_mm, rows, cols, file_size_kb, "
        "row_labels, col_labels, ascan_path, file_sha256, "
        f"{', '.join(_STATS_COLUMNS)} "
        "FROM files WHERE session_id=? ORDER BY created_at, id",
        (session_id,),
    ).fetchall()
    result = []
    for r in rows:
        d = {
            "file_id":         r["id"],
            "filename":        r["filename"],
            "manufacturer":    r["manufacturer"],
            "pipe_type":       r["pipe_type"],
            "joint_type":      r["joint_type"],
            "nominal_in":      r["nominal_in"],
            "minimum_mm":      r["minimum_mm"],
            "rows":            r["rows"],
            "cols":            r["cols"],
            "file_size_kb":    r["file_size_kb"],
            "row_labels":      json.loads(r["row_labels"]),
            "col_labels":      json.loads(r["col_labels"]),
            "ascan_path":      r["ascan_path"] or "",
            "file_sha256":     r["file_sha256"] or "",
        }
        d.update({c: r[c] for c in _STATS_COLUMNS})
        result.append(d)
    return result


def load_file_grid(file_id: int) -> dict | None:
    """
    Load and decompress grid data for a single file.
    Only called when user opens detail dialog or recalculation is needed.
    """
    conn = _get_conn()
    r = conn.execute(
        "SELECT id, filename, grid_blob, row_labels, col_labels, "
        "rows, cols, nominal_in, minimum_mm "
        "FROM files WHERE id=?",
        (file_id,),
    ).fetchone()
    if not r:
        return None
    return {
        "file_id":    r["id"],
        "filename":   r["filename"],
        "grid_data":  _decompress_grid(r["grid_blob"]),
        "row_labels": json.loads(r["row_labels"]),
        "col_labels": json.loads(r["col_labels"]),
        "rows":       r["rows"],
        "cols":       r["cols"],
        "nominal_in": r["nominal_in"],
        "minimum_mm": r["minimum_mm"],
    }


def list_session_files_meta(session_id: str) -> list[dict]:
    """List file metadata only (no grid, no stats). For quick display."""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, filename, manufacturer, pipe_type, joint_type, "
        "nominal_in, minimum_mm, rows, cols, file_size_kb "
        "FROM files WHERE session_id=? ORDER BY created_at",
        (session_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# ── Migration from old JSON sessions ────────────────────────────────────────

def migrate_json_sessions():
    """
    One-time migration: import old JSON session files into SQLite.
    Looks in the old location (~/.ndt_inspector/sessions/*.json).
    """
    old_dir = Path.home() / ".ndt_inspector" / "sessions"
    if not old_dir.exists():
        return 0

    imported = 0
    conn = _get_conn()

    for jp in old_dir.glob("*.json"):
        try:
            with open(jp) as f:
                data = json.load(f)

            sid = data.get("session_id", jp.stem)

            # Skip if already imported
            exists = conn.execute(
                "SELECT 1 FROM sessions WHERE id=?", (sid,)
            ).fetchone()
            if exists:
                continue

            name = data.get("name", "")
            mfr = data.get("manufacturer", "MR-6")
            created = data.get("created_at", data.get("saved_at", datetime.now().isoformat()))
            updated = data.get("saved_at", datetime.now().isoformat())

            # One transaction per session: a bad file row leaves no
            # half-imported session behind (the file is retried next start)
            with _transaction() as tx:
                _import_json_session(tx, sid, name, mfr, created, updated, data)
            imported += 1

            # Rename old file so we don't re-import
            jp.rename(jp.with_suffix(".json.migrated"))

        except Exception as e:  # noqa: BLE001 - one bad file must not stop the others
            log.warning("Migration warning: %s: %s", jp.name, e)
            continue

    return imported


def _import_json_session(conn, sid, name, mfr, created, updated, data):
    conn.execute(
        "INSERT INTO sessions (id, name, manufacturer, created_at, updated_at) "
        "VALUES (?,?,?,?,?)",
        (sid, name, mfr, created, updated),
    )
    for fd in data.get("files", []):
        grid = fd.get("grid_data", [])
        if not grid:
            continue
        blob = _compress_grid(grid)
        conn.execute(
            "INSERT INTO files "
            "(session_id, filename, manufacturer, pipe_type, joint_type, "
            " nominal_in, minimum_mm, rows, cols, file_size_kb, "
            " row_labels, col_labels, grid_blob, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, fd.get("filename", ""), fd.get("manufacturer", mfr),
             fd.get("pipe_type", "Main Tube"), fd.get("joint_type", "Slick"),
             fd.get("nominal_in", 1.0), fd.get("minimum_mm", 0.0),
             fd.get("rows", len(grid)),
             fd.get("cols", max((len(r) for r in grid), default=0)),
             fd.get("file_size_kb", 0.0),
             json.dumps(fd.get("row_labels", [])),
             json.dumps(fd.get("col_labels", [])),
             blob, updated),
        )


# ── A-scan path ──────────────────────────────────────────────────────────────

def update_ascan_path(file_id: int, ascan_path: str):
    """Store the A-scan TXT file path for a file."""
    conn = _get_conn()
    conn.execute("UPDATE files SET ascan_path=? WHERE id=?", (ascan_path, file_id))
    conn.commit()


def get_ascan_path(file_id: int) -> str:
    """Get the A-scan TXT file path for a file."""
    conn = _get_conn()
    r = conn.execute("SELECT ascan_path FROM files WHERE id=?", (file_id,)).fetchone()
    return r["ascan_path"] if r and r["ascan_path"] else ""


# ── Cell Reviews (Real / Not Real markings) ──────────────────────────────────

def upsert_cell_review(
    file_id: int, row_idx: int, col_idx: int,
    row_label: str, col_label: str, cell_value: float,
    is_real: bool,
    front_ns: float | None = None,
    back_ns: float | None = None,
    calc_thickness_mm: float | None = None,
    reviewer: str | None = None,
    minimum_mm: float | None = None,
):
    """Insert or update a cell review (real/not-real marking) and append it
    to the cell's review history."""
    now = datetime.now().isoformat()
    reviewer = current_user() if reviewer is None else reviewer
    with _transaction() as conn:
        conn.execute(
            "INSERT INTO cell_reviews "
            "(file_id, row_idx, col_idx, row_label, col_label, cell_value, "
            " is_real, front_ns, back_ns, calc_thickness_mm, reviewed_at, reviewer) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(file_id, row_idx, col_idx) DO UPDATE SET "
            "is_real=excluded.is_real, front_ns=excluded.front_ns, "
            "back_ns=excluded.back_ns, calc_thickness_mm=excluded.calc_thickness_mm, "
            "reviewed_at=excluded.reviewed_at, reviewer=excluded.reviewer",
            (file_id, row_idx, col_idx, row_label, col_label, cell_value,
             1 if is_real else 0, front_ns, back_ns, calc_thickness_mm, now, reviewer),
        )
        _log_review(conn, file_id, row_idx, col_idx, "real" if is_real else "not_real",
                    cell_value, front_ns, back_ns, calc_thickness_mm, minimum_mm, reviewer, now)


def _log_review(conn, file_id, row_idx, col_idx, action, cell_value, front_ns, back_ns,
                calc_thickness_mm, minimum_mm, reviewer, at):
    conn.execute(
        "INSERT INTO cell_review_history (file_id, row_idx, col_idx, action, cell_value, "
        "front_ns, back_ns, calc_thickness_mm, minimum_mm, reviewer, at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (file_id, row_idx, col_idx, action, cell_value, front_ns, back_ns,
         calc_thickness_mm, minimum_mm, reviewer, at),
    )


def get_review_history(file_id: int) -> list[dict]:
    """Every review action on a file, oldest first."""
    rows = _get_conn().execute(
        "SELECT row_idx, col_idx, action, cell_value, calc_thickness_mm, minimum_mm, "
        "reviewer, at FROM cell_review_history WHERE file_id=? ORDER BY id",
        (file_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_cell_reviews(file_id: int) -> dict[tuple[int, int], dict]:
    """
    Load all cell reviews for a file.
    Returns dict keyed by (row_idx, col_idx).
    """
    conn = _get_conn()
    rows = conn.execute(
        "SELECT row_idx, col_idx, row_label, col_label, cell_value, "
        "is_real, front_ns, back_ns, calc_thickness_mm, reviewed_at, reviewer "
        "FROM cell_reviews WHERE file_id=?",
        (file_id,),
    ).fetchall()
    return {
        (r["row_idx"], r["col_idx"]): {
            "row_label": r["row_label"],
            "col_label": r["col_label"],
            "cell_value": r["cell_value"],
            "is_real": bool(r["is_real"]),
            "front_ns": r["front_ns"],
            "back_ns": r["back_ns"],
            "calc_thickness_mm": r["calc_thickness_mm"],
            "reviewed_at": r["reviewed_at"],
            "reviewer": r["reviewer"],
        }
        for r in rows
    }


def get_confirmed_real(file_id: int) -> set:
    """(row_idx, col_idx) of every cell reviewed as a real reading."""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT row_idx, col_idx FROM cell_reviews WHERE file_id=? AND is_real=1",
        (file_id,),
    ).fetchall()
    return {(r["row_idx"], r["col_idx"]) for r in rows}


def delete_cell_review(file_id: int, row_idx: int, col_idx: int,
                       reviewer: str | None = None):
    """Clear a cell's current review. The history keeps the earlier review
    and records who cleared it."""
    reviewer = current_user() if reviewer is None else reviewer
    with _transaction() as conn:
        conn.execute(
            "DELETE FROM cell_reviews WHERE file_id=? AND row_idx=? AND col_idx=?",
            (file_id, row_idx, col_idx),
        )
        _log_review(conn, file_id, row_idx, col_idx, "cleared", None, None, None, None,
                    None, reviewer, datetime.now().isoformat())
