# # """
# SQLite-based storage for NDT Inspector.

# Single database file stores:
#   - sessions table: lightweight metadata (instant listing)
#   - files table: per-file config + gzip-compressed grid data

# Location: platform-appropriate app data directory.
#   Windows:  %APPDATA%\\NDTInspector\\data.db
#   macOS:    ~/Library/Application Support/NDTInspector/data.db
#   Linux:    ~/.local/share/ndt_inspector/data.db
# """

import gzip
import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple


# ── Data directory ───────────────────────────────────────────────────────────

def get_data_dir() -> Path:
    """Return platform-appropriate writable data directory."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")
        p = Path(base) / "NDTInspector"
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / "NDTInspector"
    else:
        xdg = os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")
        p = Path(xdg) / "ndt_inspector"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_db_path() -> Path:
    return get_data_dir() / "data.db"


# ── Database connection ──────────────────────────────────────────────────────

_DB_PATH: Optional[Path] = None
_CONN: Optional[sqlite3.Connection] = None


def _get_conn() -> sqlite3.Connection:
    """Get or create a module-level connection with WAL mode."""
    global _DB_PATH, _CONN
    db_path = get_db_path()
    if _CONN is None or _DB_PATH != db_path:
        _DB_PATH = db_path
        _CONN = sqlite3.connect(str(db_path), timeout=10)
        _CONN.row_factory = sqlite3.Row
        _CONN.execute("PRAGMA journal_mode=WAL")      # safe concurrent reads
        _CONN.execute("PRAGMA synchronous=NORMAL")     # good perf, safe enough
        _CONN.execute("PRAGMA foreign_keys=ON")
        _init_schema(_CONN)
    return _CONN


def _init_schema(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id            TEXT PRIMARY KEY,
            name          TEXT NOT NULL DEFAULT '',
            manufacturer  TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS files (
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
            -- Cached stats (so we never decompress grids just for the table view)
            quality_pct      REAL NOT NULL DEFAULT 0,
            total_cells      INTEGER NOT NULL DEFAULT 0,
            valid_cells      INTEGER NOT NULL DEFAULT 0,
            empty_or_zero    INTEGER NOT NULL DEFAULT 0,
            negative_values  INTEGER NOT NULL DEFAULT 0,
            above_threshold  INTEGER NOT NULL DEFAULT 0,
            below_minimum    INTEGER NOT NULL DEFAULT 0,
            below_80         INTEGER NOT NULL DEFAULT 0,
            below_60         INTEGER NOT NULL DEFAULT 0,
            below_40         INTEGER NOT NULL DEFAULT 0,
            total_filtered   INTEGER NOT NULL DEFAULT 0,
            min_value        REAL,
            max_value        REAL,
            mean_value       REAL,
            status           TEXT NOT NULL DEFAULT 'fail',
            created_at    TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_files_session
            ON files(session_id);

        CREATE TABLE IF NOT EXISTS cell_reviews (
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
        );

        CREATE INDEX IF NOT EXISTS idx_reviews_file
            ON cell_reviews(file_id);
    """)
    # Migration: add stats columns to existing DBs
    _migrate_add_stats_columns(conn)
    _migrate_add_ascan_columns(conn)


def _migrate_add_stats_columns(conn: sqlite3.Connection):
    """Add stats columns if they don't exist yet (for DBs created before this version)."""
    try:
        cursor = conn.execute("PRAGMA table_info(files)")
        existing = {row[1] for row in cursor.fetchall()}
        new_cols = [
            ("quality_pct",     "REAL NOT NULL DEFAULT 0"),
            ("total_cells",     "INTEGER NOT NULL DEFAULT 0"),
            ("valid_cells",     "INTEGER NOT NULL DEFAULT 0"),
            ("empty_or_zero",   "INTEGER NOT NULL DEFAULT 0"),
            ("negative_values", "INTEGER NOT NULL DEFAULT 0"),
            ("above_threshold", "INTEGER NOT NULL DEFAULT 0"),
            ("below_minimum",   "INTEGER NOT NULL DEFAULT 0"),
            ("below_80",        "INTEGER NOT NULL DEFAULT 0"),
            ("below_60",        "INTEGER NOT NULL DEFAULT 0"),
            ("below_40",        "INTEGER NOT NULL DEFAULT 0"),
            ("total_filtered",  "INTEGER NOT NULL DEFAULT 0"),
            ("min_value",       "REAL"),
            ("max_value",       "REAL"),
            ("mean_value",      "REAL"),
            ("status",          "TEXT NOT NULL DEFAULT 'fail'"),
        ]
        for col_name, col_def in new_cols:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE files ADD COLUMN {col_name} {col_def}")
        conn.commit()
    except Exception:
        pass


def _migrate_add_ascan_columns(conn: sqlite3.Connection):
    """Add ascan_path column to files table if it doesn't exist."""
    try:
        cursor = conn.execute("PRAGMA table_info(files)")
        existing = {row[1] for row in cursor.fetchall()}
        if "ascan_path" not in existing:
            conn.execute("ALTER TABLE files ADD COLUMN ascan_path TEXT NOT NULL DEFAULT ''")
            conn.commit()
    except Exception:
        pass


# ── Compression helpers ──────────────────────────────────────────────────────

def _compress_grid(grid_data: List[List[Any]]) -> bytes:
    """Serialize grid to JSON then gzip. Typically 10-15x compression."""
    raw = json.dumps(grid_data, separators=(",", ":")).encode("utf-8")
    return gzip.compress(raw, compresslevel=6)


def _decompress_grid(blob: bytes) -> List[List[Any]]:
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


def update_session_meta(session_id: str, name: Optional[str] = None,
                         manufacturer: Optional[str] = None):
    """Update session name and/or manufacturer."""
    conn = _get_conn()
    parts, vals = [], []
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


def list_sessions() -> List[Dict]:
    """List all sessions with file counts and quality stats. Instant — no grid data read."""
    conn = _get_conn()
    rows = conn.execute("""
        SELECT s.id, s.name, s.manufacturer, s.created_at, s.updated_at,
               COUNT(f.id) AS file_count,
               AVG(f.quality_pct) AS avg_quality,
               SUM(CASE WHEN f.status='good' THEN 1 ELSE 0 END) AS good_count,
               SUM(CASE WHEN f.status='warning' THEN 1 ELSE 0 END) AS warn_count,
               SUM(CASE WHEN f.status='fail' THEN 1 ELSE 0 END) AS fail_count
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
        }
        for r in rows
    ]


def get_session(session_id: str) -> Optional[Dict]:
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

def add_file(session_id: str, filename: str, grid_data: List[List[Any]],
             row_labels: List[str], col_labels: List[str],
             rows: int, cols: int, file_size_kb: float,
             manufacturer: str = "", pipe_type: str = "Main Tube",
             joint_type: str = "Slick", nominal_in: float = 1.0,
             minimum_mm: float = 0.0,
             stats: Optional[Dict] = None) -> int:
    """
    Add a file to a session. Compresses grid and stores as blob.
    Optionally stores pre-calculated stats dict.
    Returns file id.
    """
    conn = _get_conn()
    blob = _compress_grid(grid_data)
    now = datetime.now().isoformat()

    s = stats or {}
    cur = conn.execute(
        "INSERT INTO files "
        "(session_id, filename, manufacturer, pipe_type, joint_type, "
        " nominal_in, minimum_mm, rows, cols, file_size_kb, "
        " row_labels, col_labels, grid_blob, "
        " quality_pct, total_cells, valid_cells, empty_or_zero, "
        " negative_values, above_threshold, below_minimum, "
        " below_80, below_60, below_40, total_filtered, "
        " min_value, max_value, mean_value, status, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (session_id, filename, manufacturer, pipe_type, joint_type,
         nominal_in, minimum_mm, rows, cols, file_size_kb,
         json.dumps(row_labels), json.dumps(col_labels), blob,
         s.get("quality_pct", 0), s.get("total_cells", 0),
         s.get("valid_cells", 0), s.get("empty_or_zero", 0),
         s.get("negative_values", 0), s.get("above_threshold", 0),
         s.get("below_minimum", 0), s.get("below_80", 0),
         s.get("below_60", 0), s.get("below_40", 0),
         s.get("total_filtered", 0), s.get("min_value"),
         s.get("max_value"), s.get("mean_value"),
         s.get("status", "fail"), now),
    )
    conn.execute("UPDATE sessions SET updated_at=? WHERE id=?",
                 (now, session_id))
    conn.commit()
    return cur.lastrowid


def update_file_stats(file_id: int, stats: Dict):
    """Update cached stats for a file after recalculation."""
    conn = _get_conn()
    conn.execute(
        "UPDATE files SET "
        "quality_pct=?, total_cells=?, valid_cells=?, empty_or_zero=?, "
        "negative_values=?, above_threshold=?, below_minimum=?, "
        "below_80=?, below_60=?, below_40=?, total_filtered=?, "
        "min_value=?, max_value=?, mean_value=?, status=? "
        "WHERE id=?",
        (stats.get("quality_pct", 0), stats.get("total_cells", 0),
         stats.get("valid_cells", 0), stats.get("empty_or_zero", 0),
         stats.get("negative_values", 0), stats.get("above_threshold", 0),
         stats.get("below_minimum", 0), stats.get("below_80", 0),
         stats.get("below_60", 0), stats.get("below_40", 0),
         stats.get("total_filtered", 0), stats.get("min_value"),
         stats.get("max_value"), stats.get("mean_value"),
         stats.get("status", "fail"), file_id),
    )
    conn.commit()


def update_file(file_id: int, pipe_type: Optional[str] = None,
                joint_type: Optional[str] = None,
                nominal_in: Optional[float] = None,
                minimum_mm: Optional[float] = None,
                manufacturer: Optional[str] = None):
    """Update file config (no grid rewrite needed)."""
    conn = _get_conn()
    parts, vals = [], []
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


def delete_files(file_ids: List[int]):
    """Delete multiple files in one transaction."""
    if not file_ids:
        return
    conn = _get_conn()
    placeholders = ",".join("?" * len(file_ids))
    conn.execute(f"DELETE FROM files WHERE id IN ({placeholders})", file_ids)
    conn.commit()


def load_session_files(session_id: str) -> List[Dict]:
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


def load_session_meta(session_id: str) -> List[Dict]:
    """
    Load all files for a session WITH cached stats but WITHOUT grid data.
    This is the fast path for session open — no grid decompression at all.
    Returns list of dicts with file config + scalar stats.
    """
    conn = _get_conn()
    rows = conn.execute(
        "SELECT id, filename, manufacturer, pipe_type, joint_type, "
        "nominal_in, minimum_mm, rows, cols, file_size_kb, "
        "row_labels, col_labels, ascan_path, "
        "quality_pct, total_cells, valid_cells, empty_or_zero, "
        "negative_values, above_threshold, below_minimum, "
        "below_80, below_60, below_40, total_filtered, "
        "min_value, max_value, mean_value, status "
        "FROM files WHERE session_id=? ORDER BY created_at",
        (session_id,),
    ).fetchall()
    return [
        {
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
            "ascan_path":      r["ascan_path"] if "ascan_path" in r.keys() else "",
            "quality_pct":     r["quality_pct"],
            "total_cells":     r["total_cells"],
            "valid_cells":     r["valid_cells"],
            "empty_or_zero":   r["empty_or_zero"],
            "negative_values": r["negative_values"],
            "above_threshold": r["above_threshold"],
            "below_minimum":   r["below_minimum"],
            "below_80":        r["below_80"],
            "below_60":        r["below_60"],
            "below_40":        r["below_40"],
            "total_filtered":  r["total_filtered"],
            "min_value":       r["min_value"],
            "max_value":       r["max_value"],
            "mean_value":      r["mean_value"],
            "status":          r["status"],
        }
        for r in rows
    ]


def load_file_grid(file_id: int) -> Optional[Dict]:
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


def list_session_files_meta(session_id: str) -> List[Dict]:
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
            conn.commit()
            imported += 1

            # Rename old file so we don't re-import
            jp.rename(jp.with_suffix(".json.migrated"))

        except Exception as e:
            print(f"Migration warning: {jp.name}: {e}")
            continue

    return imported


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
    front_ns: Optional[float] = None,
    back_ns: Optional[float] = None,
    calc_thickness_mm: Optional[float] = None,
):
    """Insert or update a cell review (real/not-real marking)."""
    conn = _get_conn()
    now = datetime.now().isoformat()
    conn.execute(
        "INSERT INTO cell_reviews "
        "(file_id, row_idx, col_idx, row_label, col_label, cell_value, "
        " is_real, front_ns, back_ns, calc_thickness_mm, reviewed_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(file_id, row_idx, col_idx) DO UPDATE SET "
        "is_real=excluded.is_real, front_ns=excluded.front_ns, "
        "back_ns=excluded.back_ns, calc_thickness_mm=excluded.calc_thickness_mm, "
        "reviewed_at=excluded.reviewed_at",
        (file_id, row_idx, col_idx, row_label, col_label, cell_value,
         1 if is_real else 0, front_ns, back_ns, calc_thickness_mm, now),
    )
    conn.commit()


def get_cell_reviews(file_id: int) -> Dict[Tuple[int, int], Dict]:
    """
    Load all cell reviews for a file.
    Returns dict keyed by (row_idx, col_idx).
    """
    conn = _get_conn()
    rows = conn.execute(
        "SELECT row_idx, col_idx, row_label, col_label, cell_value, "
        "is_real, front_ns, back_ns, calc_thickness_mm, reviewed_at "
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
        }
        for r in rows
    }


def delete_cell_review(file_id: int, row_idx: int, col_idx: int):
    """Delete a single cell review."""
    conn = _get_conn()
    conn.execute(
        "DELETE FROM cell_reviews WHERE file_id=? AND row_idx=? AND col_idx=?",
        (file_id, row_idx, col_idx),
    )
    conn.commit()
