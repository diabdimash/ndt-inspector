"""Database versioning, backups, transactions, traceability, presets, paths."""

import json
import sqlite3

import pytest

import core.storage as st
from core.paths import get_data_dir


def _reset_conn():
    """Drop this thread's cached connection and schema state (new DB file)."""
    conn = getattr(st._LOCAL, "conn", None)
    if conn is not None:
        conn.close()
    st._LOCAL.conn = None
    st._SCHEMA_READY.clear()


def _legacy_db(path):
    """A database as written by NDT Inspector 2.0 (no version, fewer columns)."""
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        CREATE TABLE sessions (id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
            manufacturer TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE files (id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            filename TEXT NOT NULL, manufacturer TEXT NOT NULL DEFAULT '',
            pipe_type TEXT NOT NULL DEFAULT 'Main Tube', joint_type TEXT NOT NULL DEFAULT 'Slick',
            nominal_in REAL NOT NULL DEFAULT 1.0, minimum_mm REAL NOT NULL DEFAULT 0.0,
            rows INTEGER NOT NULL DEFAULT 0, cols INTEGER NOT NULL DEFAULT 0,
            file_size_kb REAL NOT NULL DEFAULT 0.0, row_labels TEXT NOT NULL DEFAULT '[]',
            col_labels TEXT NOT NULL DEFAULT '[]', grid_blob BLOB NOT NULL,
            quality_pct REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
        INSERT INTO sessions VALUES ('s1', 'Old session', 'MR-6', '2025-01-01', '2025-01-01');
    """)
    conn.execute("INSERT INTO files (session_id, filename, grid_blob, quality_pct, created_at) "
                 "VALUES ('s1', 'old.csv', ?, 91.5, '2025-01-01')", (st._compress_grid([[1.0]]),))
    conn.commit()
    conn.close()


def test_new_database_is_at_current_schema():
    st.list_sessions()
    v = st._get_conn().execute("PRAGMA user_version").fetchone()[0]
    assert v == st.SCHEMA_VERSION


def test_legacy_database_upgrades_with_backup_and_keeps_data():
    _reset_conn()
    _legacy_db(st.get_db_path())
    sessions = st.list_sessions()
    assert sessions[0]["name"] == "Old session"
    meta = st.load_session_meta("s1")[0]
    assert meta["quality_pct"] == 91.5 and meta["file_sha256"] == ""
    assert "reviewer" in st._columns(st._get_conn(), "cell_reviews")
    backups = list((get_data_dir() / "backups").glob("data-v0-*.db"))
    assert len(backups) == 1
    b = sqlite3.connect(str(backups[0]))
    assert b.execute("SELECT name FROM sessions").fetchone()[0] == "Old session"
    b.close()


def test_failed_upgrade_rolls_back_and_says_where_the_backup_is(monkeypatch):
    _reset_conn()
    _legacy_db(st.get_db_path())

    def broken(conn):
        conn.execute("ALTER TABLE files ADD COLUMN half_done TEXT")
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(st, "_MIGRATIONS", [st._MIGRATIONS[0], broken])
    with pytest.raises(st.StorageError, match="backups"):
        st.list_sessions()
    _reset_conn()
    raw = sqlite3.connect(str(st.get_db_path()))
    assert raw.execute("PRAGMA user_version").fetchone()[0] == 1      # step 1 kept
    cols = {r[1] for r in raw.execute("PRAGMA table_info(files)")}
    assert "half_done" not in cols                                      # step 2 rolled back
    raw.close()


def test_database_from_newer_version_is_refused():
    _reset_conn()
    raw = sqlite3.connect(str(st.get_db_path()))
    raw.execute(f"PRAGMA user_version = {st.SCHEMA_VERSION + 1}")
    raw.close()
    with pytest.raises(st.StorageError, match="newer"):
        st.list_sessions()
    _reset_conn()


def test_json_session_with_bad_file_is_not_half_imported(isolated_data_dir):
    old = isolated_data_dir / ".ndt_inspector" / "sessions"
    old.mkdir(parents=True)
    (old / "bad.json").write_text(json.dumps({
        "session_id": "j1", "name": "From JSON",
        "files": [{"filename": "ok.csv", "grid_data": [[1.0]]},
                  {"filename": "bad.csv", "grid_data": [[1.0]], "rows": None}],
    }))
    assert st.migrate_json_sessions() == 0
    assert st.get_session("j1") is None                  # nothing left behind
    assert (old / "bad.json").exists()                   # retried next start


def test_review_history_and_reviewer_are_kept():
    sid = st.create_session("s")
    fid = st.add_file(sid, "f.csv", [[1.0]], ["0"], ["0"], 1, 1, 1.0, file_sha256="abc")
    st.upsert_cell_review(fid, 0, 0, "0", "0", 1.0, True, reviewer="alice", minimum_mm=2.0)
    st.upsert_cell_review(fid, 0, 0, "0", "0", 1.0, False, reviewer="bob", minimum_mm=2.0)
    assert st.get_cell_reviews(fid)[(0, 0)]["reviewer"] == "bob"
    st.delete_cell_review(fid, 0, 0, reviewer="carol")
    hist = st.get_review_history(fid)
    assert [(h["action"], h["reviewer"]) for h in hist] == [
        ("real", "alice"), ("not_real", "bob"), ("cleared", "carol")]
    assert hist[0]["minimum_mm"] == 2.0
    assert st.load_session_meta(sid)[0]["file_sha256"] == "abc"


def test_presets_merge_user_values_over_new_builtins():
    from core import presets
    path = get_data_dir() / "presets.json"
    path.write_text(json.dumps({
        "MR-6": {"Booster Line": {"Standard": {"nominal_wall_in": 0.6}}},   # user edit
        "Custom": {"Main Tube": {"Slick": {"nominal_wall_in": 0.9}}},       # user model
    }))
    presets._SHARED.clear()
    p = presets.load_presets()
    assert p["MR-6"]["Booster Line"]["Standard"]["nominal_wall_in"] == 0.6   # kept
    assert p["MR-6"]["Main Tube"]["Buoyant"]["nominal_wall_in"] == 1.0       # built-in filled in
    assert "HMF" in p and p["Custom"]["Main Tube"]["Slick"]["nominal_wall_in"] == 0.9
    assert presets.load_presets() is p                                        # shared by tabs
    presets.save_presets(p)
    assert not path.with_suffix(".json.tmp").exists()
    presets._SHARED.clear()


def test_data_moves_from_roaming_profile_once(isolated_data_dir, monkeypatch):
    import core.paths as paths
    roaming = isolated_data_dir / "roam2" / "NDTInspector"
    roaming.mkdir(parents=True)
    (roaming / "data.db").write_bytes(b"db")
    (roaming / "presets.json").write_text("{}")
    local_root = isolated_data_dir / "local2"
    monkeypatch.setenv("APPDATA", str(roaming.parent))
    monkeypatch.setenv("LOCALAPPDATA", str(local_root))
    paths._moved.clear()
    d = paths.get_data_dir()
    assert d == local_root / "NDTInspector"
    assert (d / "data.db").read_bytes() == b"db" and (d / "presets.json").exists()
    assert not roaming.exists()                                   # renamed, not deleted
    assert (roaming.parent / "NDTInspector (moved to LocalAppData)" / "data.db").exists()
    paths._moved.clear()


def test_reports_state_version_method_and_fingerprint(tmp_path):
    import openpyxl

    from export import export_to_excel, export_to_pdf
    data = [{"filename": "f.csv", "status": "good", "quality_pct": 95.0, "file_sha256": "deadbeef"}]
    out = export_to_excel(data, tmp_path / "r.xlsx", session_name="S", generated_by="alice")
    wb = openpyxl.load_workbook(out)
    text = " ".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows()
                    for c in row if c.value)
    assert "NDT Inspector v" in text and "by alice" in text
    assert "data quality, not a pipe-integrity verdict" in text
    assert "deadbeef" in text
    export_to_pdf(data, tmp_path / "r.pdf", session_name="S", generated_by="alice")
