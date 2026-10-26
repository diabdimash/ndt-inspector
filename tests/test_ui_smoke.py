"""UI smoke tests: the real pages, driven by NiceGUI's simulated user."""

import asyncio

from conftest import SAMPLES
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation


def _run(scenario):
    asyncio.run(scenario())


def _seed_session():
    import core.storage as st
    import models
    from core import calculate_stats_fast, parse_file
    sid = st.create_session("Smoke session", manufacturer="MR-6")
    g = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    s = calculate_stats_fast(g.grid_data, 12.7, 12.65)
    st.add_file(sid, "Joint12_BR.csv", g.grid_data, g.row_labels, g.col_labels, g.rows, g.cols, 1.0,
                pipe_type="Booster Line", joint_type="Standard", nominal_in=0.5, minimum_mm=12.65,
                stats=models.stats_to_dict(s))
    return sid


def test_empty_install_shows_sessions_page(monkeypatch):
    import app
    monkeypatch.setenv("NDT_UPDATE_MANIFEST", "C:/no-such-dir/latest.json")

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Sessions")
            await user.should_see("No sessions yet")
    _run(scenario)


def test_session_opens_with_table_and_detail(monkeypatch):
    import app
    monkeypatch.setenv("NDT_UPDATE_MANIFEST", "C:/no-such-dir/latest.json")
    _seed_session()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Smoke session")          # last session reopens
            await user.should_see("Joint12_BR.csv")
            await user.should_see("75.3%")
            user.find("Joint12_BR.csv").click()               # detail dialog
            await user.should_see("Cell Composition")
            await user.should_see("Below min real")
    _run(scenario)


def test_new_session_dialog_creates_session(monkeypatch):
    import app
    import core.storage as st
    monkeypatch.setenv("NDT_UPDATE_MANIFEST", "C:/no-such-dir/latest.json")

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            user.find(kind=ui.button, content="New Session").click()
            await user.should_see("Session name")
            user.find(kind=ui.button, content="Create").click()
            await user.should_see("Upload CSV or Excel files to begin analysis")
    _run(scenario)
    assert len(st.list_sessions()) == 1
