"""Regression tests for the 2.2.1 fixes (review findings)."""

import asyncio
import datetime
import io
import json
import re
import zipfile

import openpyxl
import pytest

from core import parse_file_bytes, calculate_stats_fast


def _parse(name, content):
    gf = parse_file_bytes(name, content)
    assert gf.error is None, gf.error
    return gf


def _quality(gf, nominal=10.0):
    return calculate_stats_fast(gf.grid_data, nominal).quality_pct


# ── Parser ───────────────────────────────────────────────────────────────────

def test_trailing_delimiter_is_not_a_column():
    gf = _parse("t.csv", b"Position,0,6,12,\n0,10,10,10,\n6,10,10,10,\n")
    assert (gf.rows, gf.cols) == (2, 3)
    assert _quality(gf) == 100.0


def test_labelled_empty_column_still_counts_as_missing_data():
    gf = _parse("t.csv", b"Position,0,6,12\n0,10,10,\n6,10,10,\n")
    assert gf.cols == 3
    assert calculate_stats_fast(gf.grid_data, 10.0).empty_or_zero == 2


def test_unevenly_spaced_positions_are_labels_not_readings():
    gf = _parse("t.csv", b"Position,0,6,12\n0,10,10,10\n6,10,10,10\n30,10,10,10\n")
    assert gf.row_labels == ["0.0", "6.0", "30.0"]
    assert gf.cols == 3
    assert _quality(gf) == 100.0


def test_single_row_file():
    gf = _parse("t.csv", b"Position,0,6,12\n0,10,10,10\n")
    assert (gf.rows, gf.cols, gf.row_labels) == (1, 3, ["0.0"])


def test_blank_corner_header():
    gf = _parse("t.csv", b",0.0,6.0,12.0\n0,10,10,10\n6,10,10,10\n")
    assert gf.col_labels == ["0.0", "6.0", "12.0"]
    assert _quality(gf) == 100.0


def test_semicolon_and_decimal_comma():
    gf = _parse("t.csv", b"Position;0;6\n0;10,5;10,5\n6;10,5;10,5\n")
    assert gf.grid_data == [[10.5, 10.5], [10.5, 10.5]]


def test_windows_1252_file():
    gf = _parse("t.csv", "Pos °,0,6\n0,10,10\n6,10,10\n".encode("cp1252"))
    assert _quality(gf) == 100.0


def test_metadata_lines_above_grid_are_skipped():
    gf = _parse("t.csv", b"Date,2024-01-02\nOperator,Jo Smith\nPosition,0,6\n0,10,10\n6,10,10\n")
    assert (gf.rows, gf.cols) == (2, 2)
    assert _quality(gf) == 100.0


def test_headerless_numbers_unchanged():
    gf = _parse("t.csv", b"10,10,10\n10,10,10\n")
    assert (gf.rows, gf.cols, gf.row_labels) == (2, 3, ["0", "1"])


def _xlsx(rows) -> bytes:
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_xlsx_with_date_metadata_parses_and_saves():
    import core.storage as st
    content = _xlsx([["Date", datetime.datetime(2024, 1, 2)], ["Position", 0, 6],
                     [0, 10, 10], [6, 10, 10]])
    gf = _parse("t.xlsx", content)
    assert (gf.rows, gf.cols) == (2, 2)
    json.dumps(gf.grid_data)  # everything stored must be JSON-safe
    st.add_file(st.create_session("x"), gf.filename, gf.grid_data, gf.row_labels,
                gf.col_labels, gf.rows, gf.cols, 1.0)


def test_xlsx_with_wrong_dimension_tag_is_read_fully():
    content = _xlsx([["Position", 0, 6, 12]] + [[r * 6, 10, 10, 10] for r in range(10)])
    # Rewrite the sheet's <dimension> to claim it is only A1:B3
    src = zipfile.ZipFile(io.BytesIO(content))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:B3"', data)
            dst.writestr(item, data)
    gf = _parse("t.xlsx", out.getvalue())
    assert (gf.rows, gf.cols) == (10, 3)


# ── A-scan ───────────────────────────────────────────────────────────────────

def _ascan_file(tmp_path, velocity_line="Velocity 5,920 m/s"):
    lines = [velocity_line, "Sample Rate 25,000,000 Hz", "Probe Delay 1,250"]
    for y in (0.0, 6.0):
        for x in (0.0, 6.0, 12.0):
            lines.append(f"X Position = {x}, Y Position = {y}")
            lines.append(", ".join(["5.0"] * 20))
    p = tmp_path / "a.txt"
    p.write_text("\n".join(lines) + "\n")
    return p


def test_header_numbers_with_thousands_separators(tmp_path):
    from core.ascan import index_ascan_file
    h = index_ascan_file(str(_ascan_file(tmp_path))).header
    assert h.velocity_mps == 5920 and h.velocity_from_file
    assert h.sample_rate_hz == 25_000_000
    assert h.probe_delay_us == 1250


def test_default_velocity_is_flagged(tmp_path):
    from core.ascan import index_ascan_file
    h = index_ascan_file(str(_ascan_file(tmp_path, velocity_line="// no velocity"))).header
    assert not h.velocity_from_file


def test_ascan_lookup_refuses_far_or_non_numeric_cells(tmp_path):
    from core.ascan import AScanLookupError, find_ascan_for_cell, index_ascan_file
    idx = index_ascan_file(str(_ascan_file(tmp_path)))
    a = find_ascan_for_cell(idx, "6.0", "12.0")
    assert (a.x_pos, a.y_pos) == (12.0, 6.0)
    assert find_ascan_for_cell(idx, "7.0", "11.0").x_pos == 12.0   # within half a step
    with pytest.raises(AScanLookupError, match="No A-scan near"):
        find_ascan_for_cell(idx, "6.0", "60.0")                     # off the raster
    with pytest.raises(AScanLookupError, match="no numeric position"):
        find_ascan_for_cell(idx, "Row A", "12.0")


# ── Apply/Set race ───────────────────────────────────────────────────────────

class _Button:
    def props(self, *a, **k):
        pass


def test_only_one_file_change_runs_at_a_time(monkeypatch):
    import views.inspector as insp
    from models import PageState
    monkeypatch.setattr(insp, "notify", lambda *a, **k: None)
    state = PageState()
    ran = []

    async def scenario():
        first = asyncio.create_task(insp._exclusive(state, _Button(), lambda: ran.append(1) or __import__("time").sleep(0.3)))
        await asyncio.sleep(0.05)
        second = await insp._exclusive(state, _Button(), lambda: ran.append(2))
        return await first, second

    assert asyncio.run(scenario()) == (True, False)
    assert ran == [1] and state.busy is False


# ── Deleted model ────────────────────────────────────────────────────────────

def test_model_in_use_is_reported_and_kept_in_dropdown():
    import core.storage as st
    from core.presets import manufacturer_options
    sid = st.create_session("s", manufacturer="Custom-X")
    assert st.manufacturer_usage("Custom-X") == 1
    assert st.manufacturer_usage("Nobody") == 0
    st.add_file(sid, "f.csv", [[1.0]], ["0"], ["0"], 1, 1, 1.0, manufacturer="Other-Y")
    assert st.manufacturer_usage("Other-Y") == 1
    assert manufacturer_options({"MR-6": {}}, "Custom-X") == ["MR-6", "Custom-X"]


# ── Excel export ─────────────────────────────────────────────────────────────

def test_excel_text_is_never_a_formula_and_control_chars_are_removed(tmp_path):
    from export import export_to_excel
    evil = '=HYPERLINK("http://example.com","x")'
    data = [{"filename": evil + "\x07.csv", "status": "good", "quality_pct": 95.0,
             "problem_cells": [{"row": "=1+1", "col": "0", "value": 1.0,
                                "issue": "below_min", "review": ""}]}]
    out = export_to_excel(data, tmp_path / "r.xlsx", session_name="=SUM(A1)\x01")
    wb = openpyxl.load_workbook(out)
    cells = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value]
    assert not [c for c in cells if c.data_type == "f"]
    texts = [str(c.value) for c in cells]
    assert "=SUM(A1)" in texts and "=1+1" in texts
    assert any(t.startswith(evil) for t in texts)
    assert not any("\x07" in t or "\x01" in t for t in texts)
