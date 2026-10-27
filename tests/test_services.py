"""The service layer between the screens and the database."""

from datetime import datetime, timedelta

import pytest
from conftest import SAMPLES

import core.storage as st
from core import parse_file
from core.ascan import index_ascan_file
from services import files as file_service
from services import presets as preset_service
from services import reports, system
from services import reviews as review_service
from services import sessions as session_service


def _br(sid, minimum=12.65):
    fa = file_service.add_preview(sid, file_service.preview_upload(
        "Joint12_BR.csv", (SAMPLES / "sample_BR_issues.csv").read_bytes()), "MR-6", preset_service.load())
    file_service.set_minimum([fa], minimum)
    return fa


# ── Sessions ─────────────────────────────────────────────────────────────────

def test_session_lifecycle_and_summary():
    sid = session_service.create("  Line 4  ", "MR-6")
    assert session_service.latest_session_id() == sid
    fa = _br(sid)
    row = session_service.list_sessions()[0]
    assert (row.name, row.file_count, row.fail, row.below_min) == ("Line 4", 1, 1, 22)
    assert row.display_name == "Line 4"

    assert not session_service.rename(sid, "   ")
    assert session_service.rename(sid, "Line 5")
    session_service.set_model(sid, "HMF")
    loaded = session_service.load(sid)
    assert (loaded.name, loaded.manufacturer, len(loaded.files)) == ("Line 5", "HMF", 1)
    assert loaded.files[0].stats.quality_pct == pytest.approx(fa.stats.quality_pct)

    s = session_service.summarize(loaded.files)
    assert (s.files, s.cells, s.fail, s.below_min, s.lowest_file) == (1, 150, 1, 22, "Joint12_BR.csv")
    assert s.valid_pct == pytest.approx(113 / 150 * 100)
    assert session_service.summarize([]).files == 0

    session_service.delete(sid)
    assert session_service.load(sid) is None
    assert session_service.list_sessions() == []
    assert session_service.migrate_legacy() == 0


def test_unnamed_session_gets_a_display_name():
    sid = session_service.create("", "MR-6")
    assert session_service.list_sessions()[0].display_name == f"Session {sid[:8]}"


# ── Files ────────────────────────────────────────────────────────────────────

def test_preview_detects_pipe_type_and_rejects_non_grids():
    br = file_service.preview_upload("Joint3_BR.csv", (SAMPLES / "sample_BR_issues.csv").read_bytes())
    assert (br.ok, br.ready, br.pipe_type, br.joint_type, br.detected) == (True, True, "Booster Line", "Standard", True)
    assert len(br.sha256) == 64
    mt = file_service.preview_upload("Joint3_MT_buo.csv", (SAMPLES / "sample_MT.csv").read_bytes())
    assert (mt.pipe_type, mt.joint_type) == ("Main Tube", "Buoyant")
    unknown = file_service.preview_upload("Joint3.csv", (SAMPLES / "sample_CK.csv").read_bytes())
    assert unknown.ok and not unknown.ready and unknown.pipe_type is None
    bad = file_service.preview_upload("notes.csv", b"hello\n")
    assert not bad.ok and bad.error
    with pytest.raises(ValueError, match="not ready"):
        file_service.add_preview("x", unknown, "MR-6", preset_service.load())


def test_settings_changes_rescore_and_persist():
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    assert not file_service.update_settings(fa, fa.pipe_type, fa.joint_type, fa.nominal_in, fa.minimum_mm)
    with pytest.raises(ValueError, match="greater than 0"):
        file_service.update_settings(fa, "Booster Line", "Standard", 0, 12.65)
    assert file_service.update_settings(fa, "Booster Line", "Standard", 0.5, None, detailed=True)
    assert fa.minimum_mm == 0 and fa.stats.below_minimum == 0 and fa.stats.detailed

    nom = file_service.apply_preset([fa], preset_service.load(), "MR-6", "Choke/Kill Line", "Standard")
    assert nom == 1.0
    stored = session_service.load(sid).files[0]
    assert (stored.pipe_type, stored.nominal_in) == ("Choke/Kill Line", 1.0)
    assert file_service.preset_nominal(preset_service.load(), "MR-6", "Booster Line", "Standard") == 0.5

    assert file_service.set_ascan_path(fa, ' "C:\\scans\\a.txt" ')
    assert not file_service.set_ascan_path(fa, "C:\\scans\\a.txt")
    assert st.get_ascan_path(fa.file_id) == "C:\\scans\\a.txt"

    file_service.delete([fa])
    assert session_service.load(sid).files == []


def test_grid_is_reloaded_after_release():
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    fa.stats = file_service.compute_stats(fa, detailed=True)
    fa.release_detail()
    assert not fa.has_grid and not fa.stats.detailed
    assert file_service.compute_stats(fa) is not None and fa.has_grid
    orphan = file_service.UploadPreview("x", 0, "", None)
    assert not orphan.ok
    from models import FileAnalysis
    assert not file_service.ensure_grid(FileAnalysis("x", None, "MR-6", "Main Tube", "Slick", 1.0))


def test_cscan_marks_cells_and_pools_long_joints():
    import struct
    import zlib

    from services import inspect

    def pixels(cs):
        """Palette indexes back out of the PNG."""
        data = cs.png
        idat, i = b"", 8
        while i < len(data):
            n = struct.unpack(">I", data[i:i + 4])[0]
            if data[i + 4:i + 8] == b"IDAT":
                idat += data[i + 8:i + 8 + n]
            i += 12 + n
        raw = zlib.decompress(idat)
        rows = [raw[y * (cs.width + 1) + 1:(y + 1) * (cs.width + 1)] for y in range(cs.height)]
        return [p for row in rows for p in row]

    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    cs = inspect.cscan(fa)
    assert (cs.width, cs.height, cs.rows_per_px, cs.rows, cs.cols) == (15, 10, 1, 15, 10)
    assert cs.png[:8] == b"\x89PNG\r\n\x1a\n"
    px = pixels(cs)
    assert px.count(inspect.LOW) == 22
    assert px.count(inspect.EMPTY) + px.count(inspect.INVALID) == 15
    assert all(p >= inspect.SCALE0 for p in px if p not in (inspect.LOW, inspect.EMPTY, inspect.INVALID))

    pooled = inspect.cscan(fa, max_width=5)
    assert (pooled.width, pooled.rows_per_px) == (5, 3)
    assert pixels(pooled).count(inspect.LOW) >= 1          # a thin cell is never pooled away

    item = review_service.queue(fa)[0]
    review_service.save(fa, item.cell, True)
    px = pixels(inspect.cscan(fa))
    assert px.count(inspect.REAL) == 1 and px.count(inspect.LOW) == 21

    cell = inspect.cell_at(fa, item.cell.row_idx, item.cell.col_idx, 1)
    assert cell["kind"] == inspect.REAL and cell["value"] == item.cell.value
    assert cell["position"] == item.cell.row_pos and cell["angle"] == item.cell.col_pos
    stretched = inspect.cscan(fa, scale="data")
    assert stretched.lo >= 12.65 and stretched.hi <= 12.78
    assert inspect.scale_limits(fa, "nominal", None) == pytest.approx((12.7 * 0.8, 12.7 * 1.1))


def test_profile_along_the_joint_and_at_one_angle():
    from services import inspect
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    prof = inspect.profile(fa)
    assert len(prof.positions) == 15 and prof.numeric_positions
    assert min(v for v in prof.mins if v is not None) == pytest.approx(12.63, abs=0.01)
    assert inspect.profile(fa, max_points=5).positions == [0.0, 18.0, 36.0, 54.0, 72.0]
    one = inspect.profile(fa, column=2)                   # angle 12.0
    grid = fa.grid_file.grid_data
    for r, v in enumerate(one.mins):
        cell = grid[r][2]
        assert v == (cell if isinstance(cell, float) and 0 < cell <= 12.7 * 1.2 else None)
    assert one.mins == one.means


def test_thin_areas_group_touching_cells():
    from services import inspect
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    areas = inspect.thin_areas(fa)
    assert sum(a.cells for a in areas) == 22
    assert areas == sorted(areas, key=lambda a: (a.min_value, -a.cells))
    worst = areas[0]
    assert fa.grid_file.grid_data[worst.min_row][worst.min_col] == worst.min_value
    assert worst.first_row <= worst.min_row <= worst.last_row
    file_service.set_minimum([fa], 0)
    assert inspect.thin_areas(fa) == []


def test_block_counts_cells_below_the_threshold():
    from services import inspect
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    whole = inspect.block(fa, 99, 99, 0, 0)               # any two corners, clamped to the grid
    rows, cols = len(fa.grid_file.grid_data), max(len(r) for r in fa.grid_file.grid_data)
    assert whole.bounds == (0, 0, rows - 1, cols - 1) and whole.cells == rows * cols
    assert whole.below == 22 and whole.real == 0
    worst = inspect.thin_areas(fa)[0]
    assert whole.thinnest == worst.min_value and whole.thinnest_cell == (worst.min_row, worst.min_col)
    one = inspect.block(fa, worst.min_row, worst.min_col, worst.min_row, worst.min_col)
    assert one.cells == 1 and one.below == 1 and one.from_pos == one.to_pos


def test_thin_areas_wrap_round_the_joint():
    from services import inspect
    sid = session_service.create("s", "MR-6")
    rows = ["mm," + ",".join(str(a) for a in range(0, 360, 90))]
    rows += ["0,10,25,25,10", "1,25,25,25,25"]           # 0° and 270° touch across the seam
    fa = file_service.add_preview(sid, file_service.preview_upload(
        "Ring_MT.csv", "\n".join(rows).encode()), "MR-6", preset_service.load())
    file_service.set_minimum([fa], 20)
    (area,) = inspect.thin_areas(fa)
    assert area.cells == 2 and (area.first_col, area.last_col) == (0, 3)


def test_close_up_window_keeps_the_overview_colours():
    from services import inspect
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    over = inspect.cscan(fa, max_width=900)
    close = inspect.cscan(fa, max_width=None, rows=(5, 10), limits=(over.lo, over.hi))
    assert (close.width, close.first_row, close.last_row, close.rows) == (5, 5, 10, 15)
    assert (close.lo, close.hi) == (over.lo, over.hi)
    cell = inspect.cell_at(fa, 0, 0, 1, first_row=5)
    assert cell["row_idx"] == 5


def test_png_writer_checks_its_input():
    from core.png import palette_png
    with pytest.raises(ValueError):
        palette_png(2, 2, b"\x00", [(0, 0, 0)])
    with pytest.raises(ValueError):
        palette_png(1, 1, b"\x00", [])
    assert palette_png(1, 1, b"\x00", [(1, 2, 3)]).startswith(b"\x89PNG")


# ── Reviews ──────────────────────────────────────────────────────────────────

def test_review_queue_save_clear_and_history(tmp_path):
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    items = review_service.queue(fa)
    assert len(items) == 22 and all(i.is_open for i in items)
    review_service.save(fa, items[0].cell, True, 100.0, 4400.0, 12.6)
    review_service.save(fa, items[1].cell, False)
    assert fa.stats.below_min_real == 1
    items = review_service.queue(fa)
    assert items[0].review["is_real"] and not items[1].review["is_real"]
    assert review_service.next_open(items, 0) == 2
    assert review_service.next_open(items, 21) == 2      # wraps around
    review_service.clear(fa, items[0].cell)
    assert fa.stats.below_min_real == 0
    actions = [h["action"] for h in review_service.history(fa)]
    assert actions == ["cleared", "not_real", "real"]        # newest first

    done = [review_service.QueueItem(i.cell, {"is_real": True}) for i in items]
    assert review_service.next_open(done, 0) is None


def test_ascan_index_errors_and_svg_export(tmp_path):
    from test_ui import _ascan_for
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    assert review_service.load_index("")[1] == "No A-scan file set for this file"
    assert "Check the path" in review_service.load_index(str(tmp_path / "missing.txt"))[1]
    empty = tmp_path / "empty.txt"
    empty.write_text("// nothing here\n", encoding="utf-8")
    assert "No 'X Position" in review_service.load_index(str(empty))[1]
    with pytest.raises(ValueError):
        review_service.export_svgs(fa, str(tmp_path))

    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    file_service.set_ascan_path(fa, _ascan_for(gf, tmp_path / "scan.txt"))
    idx, error = review_service.load_index(fa.ascan_path)
    assert error is None and idx.count == 150
    items = review_service.queue(fa)
    scan, error = review_service.scan_for(idx, items[0].cell)
    assert scan is not None and error is None
    from core.cleanliness import CellLocation
    far = CellLocation(0, 0, "999", "999", 1.0, "below_min")
    assert review_service.scan_for(idx, far)[0] is None

    review_service.save(fa, items[0].cell, True, 200.0, 4470.0, 12.64)
    out = tmp_path / "svgs"
    out.mkdir()
    written, total = review_service.export_svgs(fa, str(out))
    assert (written, total) == (22, 22)
    texts = [p.read_text(encoding="utf-8") for p in out.glob("*.svg")]
    assert sum("REAL: 12.640 mm" in t for t in texts) == 1


def test_save_needs_a_stored_file():
    from core.cleanliness import CellLocation
    from models import FileAnalysis
    fa = FileAnalysis("x", None, "MR-6", "Main Tube", "Slick", 1.0)
    with pytest.raises(ValueError):
        review_service.save(fa, CellLocation(0, 0, "0", "0", 1.0, "below_min"), True)
    review_service.clear(fa, CellLocation(0, 0, "0", "0", 1.0, "below_min"))   # nothing to clear
    assert review_service.history(fa) == [] and review_service.reviews_for(fa) == {}


# ── Presets ──────────────────────────────────────────────────────────────────

def test_preset_entry_validation_and_reset():
    p = preset_service.load()
    assert preset_service.update_entry(p, "MR-6", "Booster Line", "Standard", 0, 5.0) == \
        "Nominal wall must be greater than 0"
    assert preset_service.update_entry(p, "MR-6", "Booster Line", "Standard", 0.5, -1) == \
        "Outside diameter must be greater than 0"
    assert preset_service.update_entry(p, "MR-6", "Booster Line", "Standard", 0.5, 5.0) is None   # unchanged
    assert preset_service.update_entry(p, "MR-6", "Booster Line", "Standard", 0.55, None) is None
    assert p["MR-6"]["Booster Line"]["Standard"] == {"nominal_wall_in": 0.55, "external_diameter_in": 5.0}
    preset_service.reset_model(p, "MR-6")
    assert p["MR-6"]["Booster Line"]["Standard"]["nominal_wall_in"] == 0.5
    assert preset_service.add_model(p, " ") == "Enter a name"
    assert preset_service.add_model(p, "MR-6") == "MR-6 already exists"
    assert preset_service.add_model(p, "Mine") is None
    assert preset_service.delete_model(p, "Mine") is None and "Mine" not in p
    assert "Booster Line" in preset_service.detection_words()


# ── Reports ──────────────────────────────────────────────────────────────────

def test_reports_reject_unknown_detail():
    with pytest.raises(ValueError):
        reports.excel([], "s", "everything")


def test_system_facts():
    assert system.current_user()
    assert system.data_dir().is_dir()


# ── Pure UI helpers ──────────────────────────────────────────────────────────

def test_format_helpers():
    from ui_common import fmt_mm, fmt_when, initials, marker
    now = datetime.now()
    assert fmt_when(now.isoformat()).startswith("Today ")
    assert fmt_when("") == "—" and fmt_when("not a date") == "not a date"
    earlier = now.replace(month=1, day=2) if now.month > 1 else now - timedelta(days=40)
    if earlier.year == now.year:
        assert fmt_when(earlier.isoformat()) == f"{earlier:%b} {earlier.day}"
    assert fmt_when("2001-02-03T04:05:06") == "2001-02-03"
    assert initials("di.abdimash") == "DA" and initials("") == "?"
    assert fmt_mm(None) == "—" and fmt_mm(1.234) == "1.23"
    assert marker("nom", "Main Tube", "Slick") == "nom-Main_Tube-Slick"


def test_waveform_cursors_and_script(tmp_path):
    from test_ui import _ascan_for

    from views import waveform
    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    idx = index_ascan_file(_ascan_for(gf, tmp_path / "s.txt"))
    from core.ascan import find_ascan_for_cell
    scan = find_ascan_for_cell(idx, gf.row_labels[0], gf.col_labels[0])
    front, back = waveform.initial_cursors_mm(scan, 12.7)
    assert front == pytest.approx(0.6, abs=0.1) and back == pytest.approx(front + 12.7)
    assert waveform.initial_cursors_mm(scan, None)[1] > front
    saved = waveform.initial_cursors_mm(scan, 12.7, 200.0, 4470.0)
    assert saved[1] - saved[0] == pytest.approx((4470 - 200) * scan.header.velocity_mps / 2e6)
    svg = waveform.svg(scan, "abc", front, back)
    assert 'id="svg-abc"' in svg and "Depth (mm)" in svg
    js = waveform.cursor_js("abc", scan, front, back)
    assert '"f": ' in js and "init(0)" in js and "MIN" not in js
    assert "svg-abc" in waveform.READ_CURSORS_JS.format(uid="abc")


def test_profile_chart_hover_data_and_morph():
    from services import inspect
    from views import charts
    sid = session_service.create("s", "MR-6")
    fa = _br(sid)
    allp = inspect.profile(fa)
    yr = charts.y_range(allp, fa.nominal_mm, fa.minimum_mm)
    cols = fa.grid_file.col_labels
    data = charts.series(allp, fa.minimum_mm, yr, None, cols, fa.nominal_mm)
    svg = charts.profile_svg("u1", allp, fa.nominal_mm, fa.minimum_mm, yr, data)
    assert "Nominal 12.70" in svg and "Threshold 12.65" in svg and 'id="pc1-u1"' in svg
    assert data["low"].count("<circle") >= 1 and not data["single"]
    worst = min((p for p in data["pts"] if p[3] is not None), key=lambda p: p[3])
    assert worst[3] == pytest.approx(12.63, abs=0.01) and worst[4] in cols and worst[6] is not None
    one = charts.series(inspect.profile(fa, column=2), fa.minimum_mm, yr, allp, cols, fa.nominal_mm)
    assert one["single"] and one["main"].count("L") == data["main"].count("L")   # same points: morphs
    js = charts.profile_js("u1", one)
    assert 'getElementById("pc-"+U)' in js and '"single": true' in js
    assert "No readings" in charts.profile_svg("u2", inspect.Profile([1.0], [None], [None]), 1, 0, (0, 1),
                                               {"main": "", "second": "", "low": "", "pts": [], "single": False})


# ── Layering and styling rules ───────────────────────────────────────────────

def _screen_sources():
    from conftest import ROOT
    return [p for p in [*(ROOT / "views").glob("*.py"), ROOT / "ui_common.py", ROOT / "app.py"]]


def test_screens_use_services_not_the_database():
    import re
    pattern = re.compile(r"^\s*(from core import .*\bstorage\b|from core\.storage|import core\.storage)", re.M)
    offenders = [p.name for p in _screen_sources() if pattern.search(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_only_data_driven_inline_styles_remain():
    """Looks live in assets/app.css; inline styles are only data: bar widths
    and the position of the map window."""
    import re
    calls = [(p.name, m.group(1).strip()) for p in _screen_sources()
             for m in re.finditer(r"\.style\(([^)]*)\)", p.read_text(encoding="utf-8"))]
    assert calls and all(arg.startswith(('f"width:', 'f"left:', 'f"--')) for _, arg in calls), calls
