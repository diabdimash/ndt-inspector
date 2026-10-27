"""Per-tab UI state and the busy guard shared by the screens."""

import asyncio
from collections.abc import Callable

from nicegui import ui

from models import FileAnalysis, sort_key
from services import presets as preset_service
from services import sessions as session_service
from ui_common import notify

# Screens and their addresses (real URLs, so the browser's back and
# forward buttons work)
VIEWS = ("sessions", "session", "upload", "review", "settings")


class PageState:
    def __init__(self):
        self.files: list[FileAnalysis] = []
        self.presets: dict = preset_service.load()
        models = preset_service.get_manufacturers(self.presets)
        self.manufacturer: str = models[0] if models else "MR-6"
        self.sort_col: str = "filename"
        self.sort_asc: bool = True
        self.session_id: str = ""
        self.session_name: str = ""
        self.view: str = "sessions"
        self.busy: bool = False   # a change to files is running
        self.review_file_id: int | None = None
        self.review_cell: tuple[int, int] | None = None   # open the review at this cell
        # Review only the cells of this block: first row, first column, last row, last column
        self.review_block: tuple[int, int, int, int] | None = None
        self.settings_tab: str = "models"
        self.uploads: list = []   # UploadPreviews waiting for confirmation
        self.selbar_threshold = False   # the selection bar is editing the threshold inline
        self.panel = None   # the open file inspector's dialog; leaving the screen closes it
        # Page-level element that hosts dialogs, outside every refreshable
        # area (set by the shell)
        self.dialog_host = None
        self.banner = None        # update banner (set by the shell)
        self.frame = None         # the ui.sub_pages element (set by the shell)
        self.header_refresh: Callable[[], object] | None = None   # a session's tab counts
        self._refresh_nav: Callable[[], object] | None = None

    # ── Navigation ──────────────────────────────────────────────────
    def bind(self, refresh_nav: Callable[[], object]) -> None:
        self._refresh_nav = refresh_nav

    def path(self, view: str) -> str:
        if view not in VIEWS:
            raise ValueError(view)
        if view == "sessions":
            return "/"
        if view == "settings":
            return f"/settings?tab={self.settings_tab}"
        base = f"/session/{self.session_id}"
        if view == "upload":
            return base + "/upload"
        if view == "review":
            query = []
            if self.review_file_id:
                query.append(f"file={self.review_file_id}")
            if self.review_cell:
                query.append(f"cell={self.review_cell[0]}-{self.review_cell[1]}")
            if self.review_block:
                query.append("block=" + "-".join(str(v) for v in self.review_block))
            return base + "/review" + ("?" + "&".join(query) if query else "")
        return base

    def go(self, view: str) -> None:
        """Open a screen (adds a browser history entry)."""
        ui.navigate.to(self.path(view))

    def redraw(self) -> None:
        """Draw the current screen and the sidebar again."""
        if self.frame is not None:
            self.frame.refresh()
        self.refresh_nav()

    def redraw_header(self) -> None:
        """Redraw a session's Files / Review tab counts."""
        if self.header_refresh:
            self.header_refresh()

    def refresh_nav(self) -> None:
        """Redraw only the sidebar (e.g. its open-review count)."""
        if self._refresh_nav:
            self._refresh_nav()

    def ensure_session(self, session_id: str) -> bool:
        """Make ``session_id`` the open session (a screen's address names it)."""
        return session_id == self.session_id or self.open_session(session_id)

    # ── Session ─────────────────────────────────────────────────────
    def open_session(self, session_id: str) -> bool:
        loaded = session_service.load(session_id)
        if loaded is None:
            return False
        self.session_id = loaded.id
        self.session_name = loaded.name
        self.manufacturer = loaded.manufacturer or self.manufacturer
        self.files = loaded.files
        self.review_file_id = None
        self.review_block = None
        self.uploads = []
        return True

    def close_session(self) -> None:
        self.session_id = ""
        self.session_name = ""
        self.files = []
        self.review_file_id = None
        self.review_block = None
        self.uploads = []

    def file_by_id(self, file_id: int | None) -> FileAnalysis | None:
        return next((f for f in self.files if f.file_id == file_id), None)

    # ── File table ──────────────────────────────────────────────────
    def sorted_files(self) -> list[FileAnalysis]:
        return sorted(self.files, key=lambda f: sort_key(f, self.sort_col), reverse=not self.sort_asc)

    def sort_by(self, column: str) -> None:
        if self.sort_col == column:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_col, self.sort_asc = column, True

    @property
    def sel_count(self) -> int:
        return sum(1 for f in self.files if f.selected)

    @property
    def sel_files(self) -> list[FileAnalysis]:
        return [f for f in self.files if f.selected]

    @property
    def all_sel(self) -> bool:
        return len(self.files) > 0 and all(f.selected for f in self.files)

    def targets(self) -> list[FileAnalysis]:
        """The selected files, or every file if none is selected."""
        return list(self.sel_files or self.files)


async def run_busy(button, work, *args):
    """Run blocking ``work`` in a thread while ``button`` shows a spinner."""
    if button is not None:
        button.props("loading")
    try:
        return await asyncio.to_thread(work, *args)
    finally:
        if button is not None and not button.is_deleted:
            button.props(remove="loading")


async def exclusive(state: PageState, button, work) -> bool:
    """Like run_busy, but only one file-changing operation runs at a time, so
    two of them can never interleave their writes. False if one was running."""
    if state.busy:
        notify("Please wait until the current change has finished", "warning")
        return False
    state.busy = True
    try:
        await run_busy(button, work)
        return True
    finally:
        state.busy = False
