import threading

import pytest
from conftest import SAMPLES

from core import calculate_cleanliness, calculate_stats_fast, parse_file, parse_file_bytes
from core.cleanliness import status_for
from core.presets import detect_joint_type, detect_pipe_type, load_presets, save_presets

# ── Pipe / joint detection ───────────────────────────────────────────────────

@pytest.mark.parametrize("name, expected", [
    ("Joint12_BR_lock.csv", "Booster Line"),      # "lock" contains CK
    ("BR_CHECK_01.csv", "Booster Line"),          # "CHECK" contains CK
    ("Booster_Smt.csv", "Booster Line"),          # "Smt" contains MT
    ("Riser_Joint_07_CK.csv", "Choke/Kill Line"),
    ("Riser_Joint_07.csv", None),                 # "Riser" says nothing
    ("sample_MT.csv", "Main Tube"),
    ("MainTubeJoint7.csv", "Main Tube"),
    ("JT-0042-BL.xlsx", "Booster Line"),
    ("kill_line_3.csv", "Choke/Kill Line"),
    ("SUBMIT_TEST.csv", None),                    # "SUBMIT" contains MT
])
def test_detect_pipe_type(name, expected):
    assert detect_pipe_type(name) == expected


def test_detect_joint_type():
    assert detect_joint_type("MT_05_Buoyant.csv") == "Buoyant"
    assert detect_joint_type("MT_05_BUO.csv") == "Buoyant"
    assert detect_joint_type("MT_05_Slick.csv") == "Slick"
    assert detect_joint_type("MT_05.csv") is None


def test_presets_roundtrip(isolated_data_dir):
    p = load_presets()
    p["MR-6"]["Booster Line"]["Standard"]["nominal_wall_in"] = 1.0
    save_presets(p)
    assert (isolated_data_dir / "NDTInspector" / "presets.json").exists()
    assert load_presets()["MR-6"]["Booster Line"]["Standard"]["nominal_wall_in"] == 1.0


# ── Parser ───────────────────────────────────────────────────────────────────

def test_parse_sample():
    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    assert gf.is_valid
    assert (gf.rows, gf.cols) == (15, 10)
    assert gf.row_labels[:3] == ["0.0", "6.0", "12.0"]
    assert gf.col_labels[-1] == "54.0"


def test_short_rows_are_padded_as_empty():
    csv = b"Position,0,6,12\n0,10,10,10\n6,10\n12,10,10,10\n"
    gf = parse_file_bytes("t.csv", csv)
    assert all(len(r) == 3 for r in gf.grid_data)
    s = calculate_stats_fast(gf.grid_data, 10.0)
    assert s.total_cells == 9
    assert s.empty_or_zero == 2


def test_legacy_xls_rejected_with_clear_message():
    gf = parse_file_bytes("old.xls", b"\xd0\xcf\x11\xe0 not parsed")
    assert not gf.is_valid
    assert ".xlsx" in gf.error


def test_mm_header_files():
    csv = (b"Instrument,XYZ\nOperator,A\n"
           b"Pos,0mm,6mm,12mm\n0mm,10,11,12\n6mm,10,-,12\n")
    gf = parse_file_bytes("t.csv", csv)
    assert gf.col_labels == ["0", "6", "12"]
    assert gf.row_labels == ["0", "6"]
    assert gf.grid_data[1][1] is None


# ── Cleanliness ──────────────────────────────────────────────────────────────

def _br_grid():
    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    return gf.grid_data, gf.row_labels, gf.col_labels


def test_fast_and_full_agree():
    grid, rl, cl = _br_grid()
    full = calculate_cleanliness(grid, 12.7, 12.65, rl, cl)
    fast = calculate_stats_fast(grid, 12.7, 12.65)
    for f in ("total_cells", "valid_cells", "empty_or_zero", "negative_values",
              "above_threshold", "below_minimum", "below_min_real", "quality_pct",
              "below_80_nominal", "min_value", "max_value", "mean_value"):
        assert getattr(full, f) == getattr(fast, f), f
    assert full.quality_pct == 75.33
    assert full.below_minimum == 22


def test_percentages_derive_from_counts():
    grid, _, _ = _br_grid()
    s = calculate_stats_fast(grid, 12.7, 12.65)
    assert s.empty_or_zero_pct == round(s.empty_or_zero / s.total_cells * 100, 2)
    assert s.below_minimum_pct == round(22 / 150 * 100, 2)
    assert s.upper_threshold_mm == 15.24


def test_confirmed_real_cells_count_as_valid():
    grid, rl, cl = _br_grid()
    base = calculate_cleanliness(grid, 12.7, 12.65, rl, cl)
    real = {(c.row_idx, c.col_idx) for c in base.below_min_cells[:5]}

    full = calculate_cleanliness(grid, 12.7, 12.65, rl, cl, confirmed_real=real)
    fast = calculate_stats_fast(grid, 12.7, 12.65, confirmed_real=real)
    for s in (full, fast):
        assert s.below_min_real == 5
        assert s.below_minimum == 17
        assert s.valid_cells == base.valid_cells + 5
        assert s.total_filtered == base.total_filtered - 5
    # All below-min cells stay listed for review; only unconfirmed are problems
    assert len(full.below_min_cells) == 22
    assert sum(1 for c in full.problem_cells if c.issue == "below_min") == 17
    # Min value now includes the confirmed thin readings
    assert full.min_value < base.min_value


def test_reviews_of_cells_above_threshold_are_ignored():
    grid, _, _ = _br_grid()
    s = calculate_stats_fast(grid, 12.7, 12.65, confirmed_real={(0, 0)})  # 12.66 ≥ min
    assert s.below_min_real == 0


def test_status_thresholds():
    assert status_for(90) == "good"
    assert status_for(89.99) == "warning"
    assert status_for(80) == "warning"
    assert status_for(79.9) == "fail"


# ── Storage + models ─────────────────────────────────────────────────────────

def test_reopened_session_keeps_percentages_and_reviews():
    import core.storage as st
    import models
    from services import files as file_service
    from services import sessions as session_service

    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    sid = st.create_session("t")
    fa = models.FileAnalysis(filename=gf.filename, grid_file=gf, manufacturer="MR-6",
                             pipe_type="Booster Line", joint_type="Standard",
                             nominal_in=0.5, minimum_mm=12.65)
    fa.stats = fa.compute_stats()
    fa.file_id = st.add_file(sid, gf.filename, gf.grid_data, gf.row_labels, gf.col_labels,
                             gf.rows, gf.cols, 1.0, nominal_in=0.5, minimum_mm=12.65,
                             stats=models.stats_to_dict(fa.stats))

    cell = calculate_cleanliness(gf.grid_data, 12.7, 12.65).below_min_cells[0]
    st.upsert_cell_review(fa.file_id, cell.row_idx, cell.col_idx, "r", "c", cell.value, True)
    file_service.recalculate(fa)

    loaded = session_service.load(sid)
    assert loaded is not None
    s = loaded.files[0].stats
    assert s.below_min_real == 1
    assert s.below_minimum == 21
    assert s.below_minimum_pct == 14.0          # was exported as 0.0 before the fix
    assert s.empty_or_zero_pct > 0

    d = loaded.files[0].to_export_dict()
    assert d["below_minimum_pct"] == 14.0
    assert d["below_min_real_count"] == 1

    st.delete_cell_review(fa.file_id, cell.row_idx, cell.col_idx)
    assert st.get_confirmed_real(fa.file_id) == set()


def test_storage_usable_from_worker_threads():
    import core.storage as st
    sid = st.create_session("main thread")
    errors = []

    def work():
        try:
            st.rename_session(sid, "renamed in thread")
            st.list_sessions()
        except Exception as e:  # noqa: BLE001  # pragma: no cover - failure path
            errors.append(e)

    t = threading.Thread(target=work)
    t.start(); t.join()
    assert not errors
    assert st.get_session(sid)["name"] == "renamed in thread"
