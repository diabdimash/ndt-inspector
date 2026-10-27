"""UI tests: every screen, driven by NiceGUI's simulated user."""

import asyncio
import math
import re

import pytest
from conftest import SAMPLES
from nicegui import ui
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

import core.storage as st
from core import calculate_stats_fast, parse_file
from services import files as file_service
from services import presets as preset_service
from services import sessions as session_service


@pytest.fixture(autouse=True)
def _no_update_check(monkeypatch):
    monkeypatch.setenv("NDT_UPDATE_MANIFEST", "C:/no-such-dir/latest.json")


def _run(scenario):
    asyncio.run(scenario())


def _ascan_for(grid_file, path):
    """A synthetic A-scan file with one scan per grid cell: a front echo near
    the start and a back echo one cell value deeper."""
    vel, n, width_ns = 5920.0, 300, 6000.0
    lines = ["// test", f"Velocity {vel:g} m/s", "Sample Rate 50,000,000 Hz", "Gate Start 0 ns",
             f"Gate Width {width_ns:g} ns", f"Number of samples {n}"]
    for r, row in enumerate(grid_file.grid_data):
        for c, v in enumerate(row):
            lines.append(f"X Position = {grid_file.col_labels[c]}, Y Position = {grid_file.row_labels[r]}")
            th = v if isinstance(v, float) and 0 < v < 100 else 12.7
            amps = []
            for i in range(n):
                d = width_ns * i / (n - 1) * vel / 2e6
                a = 2 + 90 * math.exp(-((d - 0.6) / 0.3) ** 2) + 70 * math.exp(-((d - 0.6 - th) / 0.3) ** 2)
                amps.append(min(a, 100.0))
            for k in range(0, n, 20):
                lines.append(", ".join(f"{a:.1f}" for a in amps[k:k + 20]))
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return str(path)


def _seed(tmp_path=None, ascan=False):
    """A session with a Booster file (22 cells below its 12.65 mm minimum)
    and a Choke/Kill file."""
    presets = preset_service.load()
    sid = session_service.create("Smoke session", "MR-6")
    br = file_service.add_preview(sid, file_service.preview_upload(
        "Joint12_BR.csv", (SAMPLES / "sample_BR_issues.csv").read_bytes()), "MR-6", presets)
    file_service.set_minimum([br], 12.65)
    file_service.add_preview(sid, file_service.preview_upload(
        "Joint12_CK.csv", (SAMPLES / "sample_CK.csv").read_bytes()), "MR-6", presets)
    if ascan:
        gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
        file_service.set_ascan_path(br, _ascan_for(gf, tmp_path / "br_ascan.txt"))
    return sid, br.file_id


def _files(sid):
    loaded = session_service.load(sid)
    return {f.filename: f for f in loaded.files}


async def _click(user, marker):
    """Click the newest element with ``marker`` once it is there (closed
    dialogs stay in the simulated page, so older matches may exist)."""
    await user.should_see(marker=marker)
    newest = max(user.find(marker=marker).elements, key=lambda e: e.id)
    UserInteraction(user, {newest}, None).click()


async def _set(user, marker, value):
    el = user.find(marker=marker).elements.pop()
    el.value = value
    return el


# ── Navigation ───────────────────────────────────────────────────────────────

def test_every_screen_has_a_way_out():
    """The app window has no browser buttons: every screen keeps the sidebar
    (Sessions, Settings, the version that checks for updates) and every
    screen below a session has a breadcrumb back up."""
    import app
    sid, file_id = _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            for path in ("/", "/settings?tab=data", f"/session/{sid}", f"/session/{sid}/review",
                         f"/session/{sid}/review?file={file_id}", f"/session/{sid}/upload",
                         "/session/no-such-session"):
                await user.open(path)
                for mark in ("nav-Sessions", "nav-Settings", "version"):
                    await user.should_see(marker=mark)
                if path.startswith(f"/session/{sid}"):
                    await user.should_see(marker="crumb-sessions")
    _run(scenario)


def test_leaving_the_screen_closes_the_file_inspector():
    """Settings clicked in the sidebar with a file open must not leave the
    inspector lying over the Settings screen."""
    import app
    _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            user.find(marker="open-Joint12_BR.csv").click()
            await user.should_see("Thin areas", retries=50)
            user.find(marker="nav-Settings").click()
            await user.should_see("Models & pipe types")
            # closed dialogs stay in the simulated page, so check that none is open
            await asyncio.sleep(0.2)
            assert not [d for d in user.find(kind=ui.dialog).elements if d.value]
    _run(scenario)


# ── Sessions ─────────────────────────────────────────────────────────────────

def test_empty_install_creates_first_session():
    import app

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Check UT thickness data before it leaves the site")
            user.find(marker="welcome-new").click()
            await user.should_see("Name")
            await _set(user, "new-session-name", "Line 7 inspection")
            user.find(kind=ui.button, content="Create").click()
            await user.should_see("No files in this session yet")
            await user.should_see("Line 7 inspection")
    _run(scenario)
    assert [r.name for r in session_service.list_sessions()] == ["Line 7 inspection"]


def test_welcome_opens_the_sample_session_and_help_starts_the_tour():
    import app
    from services import sample

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            user.find(marker="welcome-sample").click()
            await user.should_see("Joint12_BR.csv")
            await user.should_see("Joint12_MT.csv")
            sid = sample.find()
            assert sid and sample.open_or_create() == sid      # made once, then reused
            await user.open("/settings?tab=about")
            await user.should_see("Getting started")
            user.find(marker="help-tour").click()
            await user.should_see("Joint12_CK.csv")             # the sample session, tour starting
    _run(scenario)
    loaded = session_service.load(sample.find())
    br = next(f for f in loaded.files if f.filename == "Joint12_BR.csv")
    assert br.minimum_mm == 12.65 and br.ascan_path and br.stats.below_minimum == 22


def test_sessions_table_search_rename_and_delete():
    import app
    _sid, _ = _seed()
    session_service.create("Other session", "HMF")

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("All sessions")    # the latest session is empty: stay on the list
            await user.should_see("Other session")
            await user.should_see("1 Fail")
            await _set(user, "session-search", "zzz")
            await user.should_see("No sessions match your search.")
            await _set(user, "session-search", "smoke")
            await user.should_see("1 of 2")
            await _set(user, "session-search", "")
            await _click(user, "rename-Smoke_session")
            await _set(user, "rename-input", "Renamed session")
            user.find(kind=ui.button, content="Save").click()
            await user.should_see("Renamed session")
            await _click(user, "delete-Renamed_session")
            await user.should_see("Delete session")
            await _click(user, "confirm")
            await user.should_see("Deleted 1 session")
    _run(scenario)
    names = {r.name for r in session_service.list_sessions()}
    assert len(names) == 1


def test_sessions_bulk_delete_with_checkboxes():
    import app
    session_service.create("First", "MR-6")
    session_service.create("Second", "HMF")

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Second")
            for box in user.find(kind=ui.checkbox).elements:
                if box.props.get("aria-label") == "Select all sessions":
                    box.value = True
            await user.should_see("2 selected")
            await _click(user, "delete-selected")
            await user.should_see("Delete sessions")
            await _click(user, "confirm")
            await user.should_see("Deleted 2 sessions")
    _run(scenario)
    assert session_service.list_sessions() == []


# ── Session files ────────────────────────────────────────────────────────────

def test_session_screen_shows_every_column_and_summary():
    import app
    _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            for text in ["Joint12_BR.csv", "Joint12_CK.csv", "75.3%", "95.2%", "Fail", "Good",
                         "Average quality", "Below threshold", "22 open", "Thinnest valid reading",
                         "Threshold", "< Threshold", "High", "Empty", "113", "12.65",
                         "Select rows to set their pipe type or threshold"]:
                await user.should_see(text)
            user.find(kind=ui.label, content="Quality").click()     # sort by quality
            await user.should_see("↑")
    _run(scenario)


def test_apply_preset_and_minimum_to_selected_files():
    import app
    sid, _ = _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_CK.csv")
            boxes = sorted(user.find(kind=ui.checkbox).elements, key=lambda e: e.id)
            boxes[2].value = True                              # Joint12_CK (rows sorted by name)
            await user.should_see("1 selected")
            await _click(user, "bulk-pipe-BR-Standard")
            await user.should_see("1 file set to Booster Line")
            boxes = sorted(user.find(kind=ui.checkbox).elements, key=lambda e: e.id)
            boxes[2].value = True
            await user.should_see("1 selected")
            await _click(user, "bulk-threshold")             # the bar turns into the editor
            await user.should_see(marker="bulk-threshold-value")
            await _set(user, "bulk-threshold-value", 12.0)
            await _click(user, "bulk-threshold-set")
            await user.should_see("Threshold set to 12 mm for 1 file")
    _run(scenario)
    files = _files(sid)
    assert files["Joint12_CK.csv"].pipe_type == "Booster Line"
    assert files["Joint12_CK.csv"].nominal_in == 0.5
    assert files["Joint12_CK.csv"].minimum_mm == 12.0
    assert files["Joint12_BR.csv"].minimum_mm == 12.65


def test_inline_minimum_edit_rescores_the_row():
    import app
    sid, _ = _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            inp = await _set(user, "min-Joint12_BR.csv", 0)
            user.find(marker="min-Joint12_BR.csv").trigger("blur")
            await asyncio.sleep(0.3)
            assert inp.value == 0
            await user.should_see("90.0%")      # the 22 below-minimum cells count again
    _run(scenario)
    assert _files(sid)["Joint12_BR.csv"].minimum_mm == 0


def test_delete_selected_file_after_confirming():
    import app
    sid, _ = _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_CK.csv")
            boxes = sorted(user.find(kind=ui.checkbox).elements, key=lambda e: e.id)
            boxes[2].value = True
            await user.should_see("1 selected")
            user.find(kind=ui.button, content="Delete").click()
            await user.should_see("Delete files")
            await _click(user, "confirm")
            await user.should_see("Deleted 1 file")
    _run(scenario)
    assert set(_files(sid)) == {"Joint12_BR.csv"}


def test_excel_and_pdf_downloads():
    import app
    _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            user.find(kind=ui.button, content="PDF").click()
            for _ in range(50):
                if user.download.http_responses:
                    break
                await asyncio.sleep(0.1)
            user.find(kind=ui.button, content="Excel").click()
            await user.should_see("Excel report")
            user.find(kind=ui.radio).elements.pop().value = "below_min"
            user.find(kind=ui.button, content="Export").click()
            for _ in range(80):
                if len(user.download.http_responses) >= 2:
                    break
                await asyncio.sleep(0.1)
            assert len(user.download.http_responses) == 2
    _run(scenario)


def test_model_change_is_saved():
    import app
    sid, _ = _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            model = next(e for e in user.find(kind=ui.select).elements if e.value == "MR-6")
            model.value = "HMF"
            await asyncio.sleep(0.1)
    _run(scenario)
    assert session_service.load(sid).manufacturer == "HMF"


# ── File panel ───────────────────────────────────────────────────────────────

def test_file_panel_tabs_and_settings():
    import app
    sid, _ = _seed()

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            user.find(marker="open-Joint12_BR.csv").click()
            await user.should_see("Thin areas", retries=50)          # Map tab, once loaded
            await user.should_see("Review 22 cells")
            await user.should_see("Thinnest reading")
            await user.should_see("What the cells are")             # composition above the tabs
            await user.should_see("click a value to change it")     # the sidebar's settings group
            await user.should_see("Hover to read a cell")
            user.find(marker="cscan").trigger("mousemove", {"r": 0, "a": 2})
            await user.should_see("Position 0.0 mm")
            user.find(marker="cscan").trigger("click", {"r": 0, "a": 2})
            await user.should_see("Selected cell")                  # the selection card
            user.find(marker="map").trigger("keydown", {"r": 1, "a": 2})   # an arrow key moves it
            await user.should_see("row 2")
            await _click(user, "area-0")                            # outline the thinnest area
            await user.should_see("Selected cell")                  # the selection stays
            await _click(user, "zoom-in")
            await _click(user, "zoom-out")
            await _click(user, "sel-profile")
            await user.should_see("Angle 12.0°")                   # that angle on the Profile tab
            await _click(user, "angle-next")
            await _click(user, "profile-all")
            await user.should_see("Hover the chart")
            await _click(user, "tab-cells")
            await user.should_see("Below threshold")
            await _click(user, "filter-empty")
            await user.should_see("Empty / zero")
            await _set(user, "panel-min", 12.645)
            user.find(marker="panel-min").trigger("blur")
            expected = calculate_stats_fast(parse_file(str(SAMPLES / "sample_BR_issues.csv")).grid_data,
                                            12.7, 12.645).below_minimum
            await user.should_see(f"Review {expected} cell")
    _run(scenario)
    assert _files(sid)["Joint12_BR.csv"].minimum_mm == 12.645


def test_map_block_reviews_only_its_cells(tmp_path):
    import app
    from services import inspect
    sid, _ = _seed(tmp_path, ascan=True)
    fa = _files(sid)["Joint12_BR.csv"]
    area = inspect.thin_areas(fa)[0]
    in_block = inspect.block(fa, area.first_row, area.first_col, area.last_row, area.last_col).below
    assert 0 < in_block < 22

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            user.find(marker="open-Joint12_BR.csv").click()
            await user.should_see("Thin areas", retries=50)
            user.find(marker="cscan").trigger("mouseup", {"r0": area.last_row, "a0": area.last_col,
                                                          "r1": area.first_row, "a1": area.first_col})
            await user.should_see("Block selected")
            await _click(user, "review-block")
            await user.should_see(f"Block from the map · {in_block} cell", retries=50)
            await user.should_see(f"{in_block} left")
            await _click(user, "review-all")
            await user.should_see("22 left", retries=50)
    _run(scenario)


# ── Review queue ─────────────────────────────────────────────────────────────

def test_review_real_not_real_undo_and_keyboard(tmp_path):
    import app
    sid, fid = _seed(tmp_path, ascan=True)

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            user.javascript_rules[re.compile(r'.*getElementById\("svg-.*')] = \
                lambda _: {"front": 200.0, "back": 4470.0, "thickness": 12.64}
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            user.find(marker="session-tab-review").click()
            await user.should_see("Cell 1 of 22", retries=50)
            await user.should_see("0 of 22 reviewed", retries=50)
            user.find(marker="decide-real").click()
            await user.should_see("Cell 2 of 22", retries=50)
            await user.should_see("1 of 22 reviewed", retries=50)
            user.find(marker="decide-notreal").click()
            await user.should_see("Cell 3 of 22", retries=50)
            user.find(kind=ui.button, content="Undo").click()
            await user.should_see("1 of 22 reviewed", retries=50)
            await user.should_see("Cell 2 of 22", retries=50)
    _run(scenario)
    reviews = st.get_cell_reviews(fid)
    assert len(reviews) == 1
    (rev,) = reviews.values()
    assert rev["is_real"] is True and rev["calc_thickness_mm"] == 12.64
    assert _files(sid)["Joint12_BR.csv"].stats.below_min_real == 1


def test_review_asks_for_the_ascan_file(tmp_path):
    import app
    _sid, fid = _seed()
    gf = parse_file(str(SAMPLES / "sample_BR_issues.csv"))
    path = _ascan_for(gf, tmp_path / "late.txt")

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            user.find(marker="session-tab-review").click()
            await user.should_see("Choose the A-scan file for Joint12_BR.csv", retries=50)
            await _set(user, "ascan-path", f'"{path}"')
            user.find(kind=ui.button, content="Use this file").click()
            await user.should_see("Cell 1 of 22", retries=50)
    _run(scenario)
    assert st.get_ascan_path(fid) == path


def test_review_with_nothing_to_review():
    import app
    sid = session_service.create("No minimum", "MR-6")
    file_service.add_preview(sid, file_service.preview_upload(
        "Joint12_CK.csv", (SAMPLES / "sample_CK.csv").read_bytes()), "MR-6", preset_service.load())

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_CK.csv")
            user.find(marker="session-tab-review").click()
            await user.should_see("Nothing to review")      # no file has a minimum
    _run(scenario)


# ── Upload ───────────────────────────────────────────────────────────────────

def test_upload_confirm_and_add():
    import app
    sid = session_service.create("Uploads", "MR-6")

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            user.find(marker="session-Uploads").click()
            await user.should_see("No files in this session yet")
            user.find(kind=ui.button, content="Add files").click()
            await user.should_see("Drop thickness grids here")
            uploader = user.find(marker="uploader").elements.pop()
            await uploader.handle_uploads([
                SmallFileUpload("Joint9_BR.csv", "text/csv", (SAMPLES / "sample_BR_issues.csv").read_bytes()),
                SmallFileUpload("Joint9.csv", "text/csv", (SAMPLES / "sample_CK.csv").read_bytes()),
                SmallFileUpload("notes.csv", "text/csv", b"just,some\ntext,here\n"),
            ])
            await user.should_see("Needs pipe type")
            await user.should_see("Could not tell from the name")
            await user.should_see("Will be skipped")
            add = user.find(kind=ui.button, content="Add 1 file").elements.pop()
            assert not add.enabled                        # a file still needs a pipe type
            user.find(marker="pt-Joint9.csv").elements.pop().value = "Choke/Kill Line"
            await user.should_see("Chosen by you")
            user.find(kind=ui.button, content="Add 2 files").click()
            await user.should_see("Added 2 files")
    _run(scenario)
    files = _files(sid)
    assert set(files) == {"Joint9_BR.csv", "Joint9.csv"}
    assert files["Joint9.csv"].pipe_type == "Choke/Kill Line"
    assert files["Joint9_BR.csv"].pipe_type == "Booster Line"


# ── Settings ─────────────────────────────────────────────────────────────────

def test_settings_models_add_edit_delete_and_reset():
    import app

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            user.find(marker="nav-Settings").click()
            await user.should_see("Models & pipe types")
            await user.should_see("File-name detection")
            nom = await _set(user, "nom-BR-Standard", 0.55)
            user.find(marker="nom-BR-Standard").trigger("blur")
            await user.should_see("13.97")
            assert preset_service.load()["MR-6"]["Booster Line"]["Standard"]["nominal_wall_in"] == 0.55
            user.find(kind=ui.button, content="Reset to defaults").click()
            await _click(user, "confirm")
            await user.should_see("MR-6 reset to its standard values")
            assert preset_service.load()["MR-6"]["Booster Line"]["Standard"]["nominal_wall_in"] == 0.5
            assert nom is not None

            user.find(kind=ui.button, content="New").click()
            await _set(user, "new-model-name", "Custom-T")
            user.find(kind=ui.button, content="Add").click()
            await user.should_see("Added Custom-T")
            await user.should_see("Delete Custom-T")
            user.find(kind=ui.button, content="Delete Custom-T").click()
            await user.should_see("Delete this model and its values?")
            await _click(user, "confirm")
            await user.should_see("Deleted Custom-T")
            assert "Custom-T" not in preset_service.load()

            for section, text in [("updates", "Installed version"), ("data", "Data folder"),
                                  ("about", "Licence")]:
                user.find(marker=f"settings-{section}").click()
                await user.should_see(text)
    _run(scenario)


def test_model_in_use_cannot_be_deleted():
    presets = preset_service.load()
    assert preset_service.add_model(presets, "Custom-U") is None
    session_service.create("uses it", "Custom-U")
    assert "used by 1 session" in preset_service.delete_model(presets, "Custom-U")
    assert "built in" in preset_service.delete_model(presets, "MR-6")


# ── Updates and quitting ─────────────────────────────────────────────────────

def test_update_banner_later_and_install_dialog(monkeypatch, tmp_path):
    import app
    from core import updater
    from views import updates
    info = updater.UpdateInfo(version="9.9.9", url=str(tmp_path / "x.zip"), sha256="0" * 64, size=1000,
                              notes="Faster review.")

    async def fake_get_update(force=False):
        updates._cache["info"] = info
        return info, None
    monkeypatch.setattr(updates, "get_update", fake_get_update)
    monkeypatch.setattr(updates, "_cache", {"at": 0.0, "info": None, "error": None})
    monkeypatch.setattr(updates, "_dismissed", set())

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await asyncio.sleep(1.3)                      # the check runs a second after load
            await user.should_see("Version 9.9.9 is available.")
            await user.should_see("Faster review.")
            user.find(kind=ui.button, content="Later").click()
            await user.should_not_see("Version 9.9.9 is available.")
            with user:
                await updates.check_now(None)             # brings a dismissed version back
                # Installing from source is refused with the reason and a link
                updates.show_install_dialog(info)
            await user.should_see("Update to 9.9.9")
            await user.should_see("Updates install only in the packaged app")
    _run(scenario)


def test_check_now_reports_each_outcome(monkeypatch):
    import app
    from views import updates
    results = iter([(None, "offline"), (None, None)])

    async def fake_get_update(force=False):
        return next(results)
    monkeypatch.setattr(updates, "get_update", fake_get_update)

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            user.find(marker="nav-Settings").click()
            await _click(user, "settings-updates")
            await user.should_see("Installed version")
            user.find(kind=ui.button, content="Check for updates now").click()
            await user.should_see("Could not check for updates: offline")
            user.find(kind=ui.button, content="Check for updates now").click()
            await user.should_see("You have the latest version")
    _run(scenario)


def test_file_panel_ascan_section_and_history(tmp_path):
    import app
    from services import reviews as review_service
    sid, _ = _seed(tmp_path, ascan=True)
    fa = _files(sid)["Joint12_BR.csv"]
    review_service.save(fa, review_service.queue(fa)[0].cell, False, None, None, 12.5)

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Joint12_BR.csv")
            await _click(user, "open-Joint12_BR.csv")
            await user.should_see("Thin areas", retries=50)
            await user.should_see("br_ascan.txt")                   # the A-scan file button
            user.find(kind=ui.button, content="Test").click()
            await user.should_see("Indexed 150 A-scan positions", retries=50)
            await _click(user, "tab-cells")
            await user.should_see("Not real")
            await user.should_see("Review log · 1 action")
            await _click(user, "review-cell")
            await user.should_see(" of 22", retries=50)          # the review opens at that cell
    _run(scenario)


def test_every_screen_has_an_address_and_back_works(tmp_path):
    import app
    sid, fid = _seed(tmp_path, ascan=True)

    async def scenario():
        async with user_simulation(root=app.create_page) as user:
            await user.open("/")
            await user.should_see("Thinnest valid reading")         # last session reopens
            await _click(user, "session-tab-review")
            await user.should_see("Cell 1 of 22", retries=50)
            user.navigate.back()
            await user.should_see("Thinnest valid reading")
            user.navigate.forward()
            await user.should_see("Cell 1 of 22", retries=50)
            await user.open(f"/session/{sid}/review?file={fid}")    # a direct address
            await user.should_see("Cell 1 of 22", retries=50)
            await user.open("/settings?tab=about")
            await user.should_see("Licence")
            await user.open("/session/nope")
            await user.should_see("This session no longer exists")
    _run(scenario)
