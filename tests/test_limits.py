"""Limits and housekeeping: oversized files, memory, disk space."""

import random
import sqlite3

from conftest import SAMPLES

import core.storage as st
from core import updater
from core.grid_parser import MAX_CELLS, parse_file
from core.paths import get_data_dir


def test_a_crafted_wide_grid_is_refused_without_padding_it(tmp_path):
    # One 20,000-column row and 1,000 short rows: padded, 20 million cells
    path = tmp_path / "wide.csv"
    path.write_text(",".join(str(i) for i in range(20_000)) + "\n" + "1,2\n" * 1_000)
    gf = parse_file(str(path))
    assert gf.error and "too large" in gf.error and f"{MAX_CELLS:,}" in gf.error
    assert not gf.grid_data


def test_bulk_changes_and_exports_free_the_grids():
    from services import files as file_service
    from services import presets as preset_service
    from services import reports
    from services import sessions as session_service
    sid = session_service.create("mem", "MR-6")
    preview = file_service.preview_upload("Joint1_BR.csv", (SAMPLES / "sample_BR_issues.csv").read_bytes())
    fa = file_service.add_preview(sid, preview, "MR-6", preset_service.load())
    assert not fa.has_grid                                   # stored, then let go
    file_service.set_minimum([fa], 12.65)
    assert fa.stats.below_minimum and not fa.has_grid        # rescored from the database
    reports.excel([fa], "mem", "below_min")
    assert not fa.has_grid
    fa.in_panel = True                                        # the open inspector keeps its grid
    file_service.ensure_grid(fa)
    file_service.release_grid(fa)
    assert fa.has_grid


def test_deleting_gives_disk_space_back():
    rnd = random.Random(1)  # noqa: S311 - test data, not security
    sid = st.create_session("big")
    for i in range(4):
        grid = [[round(rnd.uniform(20, 26), 3) for _ in range(160)] for _ in range(1500)]
        st.add_file(sid, f"j{i}.csv", grid, [str(r) for r in range(1500)], [str(c) for c in range(160)],
                    1500, 160, 1.0)
    db = st.get_db_path()
    conn = sqlite3.connect(str(db))
    full = conn.execute("PRAGMA page_count").fetchone()[0]
    assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2      # incremental
    conn.close()
    st.delete_session(sid)
    conn = sqlite3.connect(str(db))
    after, free = (conn.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_count", "freelist_count"))
    conn.close()
    assert after < full / 4 and free == 0


def test_upgrade_backups_are_compact_and_only_two_are_kept(monkeypatch):
    import time
    conn = st._get_conn()
    for v in range(4):
        st._backup(conn, st.get_db_path(), v)
        time.sleep(0.05)
    kept = sorted(p.name.split("-")[1] for p in (get_data_dir() / "backups").glob("data-v*.db"))
    assert kept == ["v2", "v3"]                               # the newest two, by date


def test_start_up_removes_the_previous_version_and_staged_downloads():
    work = updater.updates_dir()
    for name in ("previous-version", "v9.9.9"):
        (work / name).mkdir()
        (work / name / "big.bin").write_bytes(b"x" * 1024)
    (work / "update.log").write_text("[x] Update installed\n")
    updater.tidy_updates_dir()
    assert sorted(p.name for p in work.iterdir()) == ["update.log"]
