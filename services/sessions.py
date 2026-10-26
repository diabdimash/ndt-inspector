"""Sessions: listing, creating, opening, renaming and deleting them."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from core import GridFile, storage
from models import FileAnalysis, stats_from_db


@dataclass(frozen=True)
class SessionRow:
    """One line of the sessions list."""
    id: str
    name: str
    manufacturer: str
    file_count: int
    avg_quality: float | None
    good: int
    warning: int
    fail: int
    below_min: int
    created_at: str
    updated_at: str

    @property
    def display_name(self) -> str:
        return self.name or f"Session {self.id[:8]}"


@dataclass
class LoadedSession:
    id: str
    name: str
    manufacturer: str
    files: list[FileAnalysis] = field(default_factory=list)


@dataclass(frozen=True)
class Summary:
    """Totals shown above a session's file table."""
    files: int = 0
    cells: int = 0
    valid: int = 0
    avg_quality: float = 0.0
    lowest_quality: float | None = None
    lowest_file: str = ""
    good: int = 0
    warning: int = 0
    fail: int = 0
    below_min: int = 0
    below_min_real: int = 0

    @property
    def valid_pct(self) -> float:
        return self.valid / self.cells * 100 if self.cells else 0.0


def list_sessions() -> list[SessionRow]:
    """Every session, most recently changed first."""
    return [
        SessionRow(
            id=r["session_id"], name=r["name"] or "", manufacturer=r["manufacturer"] or "",
            file_count=r["file_count"], avg_quality=r["avg_quality"],
            good=r["good_count"], warning=r["warn_count"], fail=r["fail_count"],
            below_min=r["below_min"], created_at=r["created_at"] or "",
            updated_at=r["saved_at"] or "",
        )
        for r in storage.list_sessions()
    ]


def latest_session_id() -> str | None:
    rows = storage.list_sessions()
    return rows[0]["session_id"] if rows else None


def create(name: str, manufacturer: str) -> str:
    return storage.create_session(name.strip(), manufacturer)


def rename(session_id: str, name: str) -> bool:
    """Rename a session. False (and nothing changes) for a blank name."""
    name = (name or "").strip()
    if not name:
        return False
    storage.rename_session(session_id, name)
    return True


def set_model(session_id: str, manufacturer: str) -> None:
    storage.update_session_meta(session_id, manufacturer=manufacturer)


def delete(session_id: str) -> None:
    storage.delete_session(session_id)


def load(session_id: str) -> LoadedSession | None:
    """A session with its files' settings and cached stats; grids are loaded
    on demand (see services.files.ensure_grid)."""
    meta = storage.get_session(session_id)
    if not meta:
        return None
    loaded = LoadedSession(id=session_id, name=meta.get("name") or "",
                           manufacturer=meta.get("manufacturer") or "")
    for fd in storage.load_session_meta(session_id):
        gf = GridFile(
            filename=fd["filename"], filepath="",
            grid_data=[], rows=fd["rows"], cols=fd["cols"],
            file_size_kb=fd["file_size_kb"],
            row_labels=fd.get("row_labels", []),
            col_labels=fd.get("col_labels", []),
        )
        loaded.files.append(FileAnalysis(
            filename=fd["filename"], grid_file=gf,
            manufacturer=fd.get("manufacturer") or loaded.manufacturer,
            pipe_type=fd.get("pipe_type", "Main Tube"),
            joint_type=fd.get("joint_type", "Slick"),
            nominal_in=fd.get("nominal_in", 1.0),
            minimum_mm=fd.get("minimum_mm", 0.0),
            ascan_path=fd.get("ascan_path", ""),
            file_sha256=fd.get("file_sha256", ""),
            file_id=fd["file_id"],
            stats=stats_from_db(fd),
        ))
    return loaded


def summarize(files: Sequence[FileAnalysis]) -> Summary:
    """Session totals from the files' current stats."""
    if not files:
        return Summary()
    scored = [(f, f.stats) for f in files if f.stats is not None]
    stats = [s for _, s in scored]
    lowest = min(scored, key=lambda fs: fs[1].quality_pct, default=None)
    statuses = [f.stats.status if f.stats else "fail" for f in files]
    return Summary(
        files=len(files),
        cells=sum(s.total_cells for s in stats),
        valid=sum(s.valid_cells for s in stats),
        avg_quality=sum(s.quality_pct for s in stats) / len(files),
        lowest_quality=lowest[1].quality_pct if lowest else None,
        lowest_file=lowest[0].filename if lowest else "",
        good=statuses.count("good"),
        warning=statuses.count("warning"),
        fail=statuses.count("fail"),
        below_min=sum(s.below_minimum for s in stats),
        below_min_real=sum(s.below_min_real for s in stats),
    )


def migrate_legacy() -> int:
    """Import sessions saved as JSON by very old versions (once)."""
    return storage.migrate_json_sessions()
