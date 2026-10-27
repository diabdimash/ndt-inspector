import openpyxl
from conftest import SAMPLES

import models
from core import parse_file
from export import export_to_excel, export_to_pdf


def _file_with_review():
    import core.storage as st
    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    sid = st.create_session("exports")
    fa = models.FileAnalysis(filename=gf.filename, grid_file=gf, manufacturer="MR-6",
                             pipe_type="Booster Line", joint_type="Standard",
                             nominal_in=0.5, minimum_mm=12.65)
    fa.file_id = st.add_file(sid, gf.filename, gf.grid_data, gf.row_labels, gf.col_labels,
                             gf.rows, gf.cols, 1.0, nominal_in=0.5, minimum_mm=12.65)
    from services import files as file_service
    file_service.recalculate(fa, detailed=True)
    c = fa.stats.below_min_cells[0]
    st.upsert_cell_review(fa.file_id, c.row_idx, c.col_idx, c.row_pos, c.col_pos, c.value, True)
    file_service.recalculate(fa, detailed=True)
    return fa


def test_excel_below_min_export_has_review_status(tmp_path):
    fa = _file_with_review()
    from services import reviews as review_service
    data = [fa.to_export_dict(include_cells=True, cell_filter="below_min",
                              reviews=review_service.reviews_for(fa))]
    out = export_to_excel(data, tmp_path / "r.xlsx", session_name="S")
    wb = openpyxl.load_workbook(out)
    ws = wb[wb.sheetnames[1]]
    values = [[c.value for c in row] for row in ws.iter_rows()]
    flat = [v for row in values for v in row if v is not None]
    assert "Review" in flat
    assert flat.count("Real") == 1
    assert flat.count("Not reviewed") == 21
    assert any(isinstance(v, str) and v.startswith("Confirmed real (counted valid)") for v in flat)
    # The summary stores figures as numbers (they sort, filter and add up)
    summary = wb["Summary"]
    head = [c.value for c in summary[12]]
    row = {h: c for h, c in zip(head, summary[13], strict=True)}
    assert row["< Threshold"].value == 21
    assert abs(row["< Threshold %"].value - 0.14) < 1e-9 and row["< Threshold %"].number_format == "0.0%"
    assert row["Confirmed real"].value == 1
    assert summary.freeze_panes == "C13" and summary.auto_filter.ref.startswith("A12:")


def test_pdf_title_with_markup_characters(tmp_path):
    fa = _file_with_review()
    out = export_to_pdf([fa.to_export_dict()], tmp_path / "r.pdf", session_name="Line <A> & B")
    assert out.stat().st_size > 1000


def test_report_service_returns_bytes_and_cleans_up(tmp_path, monkeypatch):
    import tempfile

    from services import reports
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    fa = _file_with_review()
    content, name = reports.excel([fa], 'Bad:/name*', "below_min")
    assert name == "Bad__name_.xlsx"
    assert content[:2] == b"PK"
    content, name = reports.pdf([fa], "")
    assert name == "ndt_report.pdf" and content[:4] == b"%PDF"
    assert not list(tmp_path.glob("ndt_export_*"))
