"""Grid files: adding them to a session, their settings, and their scores."""

import hashlib
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from core import CleanlinessStats, GridFile, parse_file_bytes, storage
from core.cleanliness import MM_PER_INCH, UPPER_THRESHOLD_MULTIPLIER
from core.presets import detect_joint_type, detect_pipe_type, get_joint_types, get_nominal
from models import FileAnalysis, stats_to_dict

# ── Adding files ─────────────────────────────────────────────────────────────

@dataclass
class UploadPreview:
    """A parsed upload waiting for the user to confirm it.

    ``pipe_type`` is what the file name says (None if it says nothing); the
    user may change it before the file is added.
    """
    filename: str
    size_kb: float
    sha256: str
    grid: GridFile | None
    error: str | None = None
    pipe_type: str | None = None
    joint_type: str | None = None
    detected: bool = False

    @property
    def ok(self) -> bool:
        return self.grid is not None and self.error is None

    @property
    def ready(self) -> bool:
        return self.ok and self.pipe_type is not None


def preview_upload(filename: str, content: bytes) -> UploadPreview:
    """Parse an upload and guess its pipe type, without storing anything."""
    sha256 = hashlib.sha256(content).hexdigest()
    gf = parse_file_bytes(filename, content)
    if not gf.is_valid:
        return UploadPreview(filename=filename, size_kb=len(content) / 1024, sha256=sha256,
                             grid=None, error=gf.error or "No thickness grid found")
    pt = detect_pipe_type(filename)
    jt = None
    if pt:
        jt = (detect_joint_type(filename) if pt == "Main Tube" else None) or get_joint_types(pt)[0]
    return UploadPreview(filename=filename, size_kb=gf.file_size_kb, sha256=sha256, grid=gf,
                         pipe_type=pt, joint_type=jt, detected=pt is not None)


def add_preview(session_id: str, preview: UploadPreview, manufacturer: str,
                presets: dict) -> FileAnalysis:
    """Score and store a confirmed upload."""
    if not preview.ready or preview.grid is None or preview.pipe_type is None:
        raise ValueError(f"{preview.filename} is not ready to be added")
    gf = preview.grid
    pt = preview.pipe_type
    jt = preview.joint_type or get_joint_types(pt)[0]
    nom = get_nominal(presets, manufacturer, pt, jt)
    fa = FileAnalysis(filename=preview.filename, grid_file=gf, manufacturer=manufacturer,
                      pipe_type=pt, joint_type=jt, nominal_in=nom, file_sha256=preview.sha256)
    fa.stats = fa.compute_stats()
    fa.file_id = storage.add_file(
        session_id, preview.filename, gf.grid_data, gf.row_labels, gf.col_labels,
        gf.rows, gf.cols, gf.file_size_kb, manufacturer=manufacturer,
        pipe_type=pt, joint_type=jt, nominal_in=nom,
        stats=stats_to_dict(fa.stats) if fa.stats else None, file_sha256=preview.sha256,
    )
    return fa


# ── Grid and scores ──────────────────────────────────────────────────────────

def ensure_grid(fa: FileAnalysis) -> bool:
    """Load the file's grid from the database if it is not in memory."""
    if fa.has_grid:
        return True
    if not fa.file_id:
        return False
    data = storage.load_file_grid(fa.file_id)
    if not data:
        return False
    fa.grid_file = GridFile(
        filename=data["filename"], filepath="", grid_data=data["grid_data"],
        rows=data["rows"], cols=data["cols"], file_size_kb=0,
        row_labels=data["row_labels"], col_labels=data["col_labels"],
    )
    return True


def confirmed_real(fa: FileAnalysis) -> set:
    return storage.get_confirmed_real(fa.file_id) if fa.file_id else set()


def compute_stats(fa: FileAnalysis, detailed: bool = False) -> CleanlinessStats | None:
    """Fresh stats honouring the file's Real reviews (not stored)."""
    if not ensure_grid(fa):
        return None
    return fa.compute_stats(detailed=detailed, confirmed_real=confirmed_real(fa))


def recalculate(fa: FileAnalysis, detailed: bool = False) -> CleanlinessStats | None:
    """Rescore a file and store the new stats."""
    stats = compute_stats(fa, detailed=detailed)
    if stats is not None:
        fa.stats = stats
        if fa.file_id:
            storage.update_file_stats(fa.file_id, stats_to_dict(stats))
    return stats


def apply_preset(files: Iterable[FileAnalysis], presets: dict, manufacturer: str,
                 pipe_type: str, joint_type: str) -> float:
    """Give files a pipe type and its preset nominal, then rescore them.
    Returns the nominal (inches) that was applied."""
    nom = get_nominal(presets, manufacturer, pipe_type, joint_type)
    for fa in files:
        fa.pipe_type, fa.joint_type, fa.nominal_in = pipe_type, joint_type, nom
        fa.manufacturer = manufacturer
        if fa.file_id:
            storage.update_file(fa.file_id, pipe_type=pipe_type, joint_type=joint_type,
                                nominal_in=nom, manufacturer=manufacturer)
        recalculate(fa)
    return nom


def set_minimum(files: Iterable[FileAnalysis], minimum_mm: float | None) -> None:
    """Set the minimum wall (mm; None or 0 removes it) and rescore."""
    value = max(float(minimum_mm or 0.0), 0.0)
    for fa in files:
        fa.minimum_mm = value
        if fa.file_id:
            storage.update_file(fa.file_id, minimum_mm=value)
        recalculate(fa)


def update_settings(fa: FileAnalysis, pipe_type: str, joint_type: str, nominal_in: float,
                    minimum_mm: float | None, detailed: bool = False) -> bool:
    """Change one file's settings and rescore it. False if nothing changed."""
    new = (pipe_type, joint_type, float(nominal_in), max(float(minimum_mm or 0.0), 0.0))
    if new == (fa.pipe_type, fa.joint_type, fa.nominal_in, fa.minimum_mm):
        return False
    if new[2] <= 0:
        raise ValueError("Nominal wall must be greater than 0")
    fa.pipe_type, fa.joint_type, fa.nominal_in, fa.minimum_mm = new
    if fa.file_id:
        storage.update_file(fa.file_id, pipe_type=pipe_type, joint_type=joint_type,
                            nominal_in=new[2], minimum_mm=new[3])
    recalculate(fa, detailed=detailed)
    return True


def preset_nominal(presets: dict, manufacturer: str, pipe_type: str, joint_type: str) -> float:
    return round(get_nominal(presets, manufacturer, pipe_type, joint_type), 4)


def delete(files: Sequence[FileAnalysis]) -> None:
    storage.delete_files([f.file_id for f in files if f.file_id])


def set_ascan_path(fa: FileAnalysis, path: str) -> bool:
    """Store the A-scan file path. False if it did not change."""
    path = clean_path(path)
    if path == fa.ascan_path:
        return False
    fa.ascan_path = path
    if fa.file_id:
        storage.update_ascan_path(fa.file_id, path)
    return True


def clean_path(text: str) -> str:
    """Strip whitespace and the quotes Windows 'Copy as path' adds."""
    return (text or "").strip().strip('"').strip("'").strip()


# ── Wall map ─────────────────────────────────────────────────────────────────

# Cell classes, worst first: a map block shows its worst cell
WALL_CLASSES = ("low", "bad", "real", "ok", "none")


@dataclass
class WallMap:
    """A grid reduced to at most max_rows × max_cols blocks of cell classes:
    low (below minimum, open), bad (empty / negative / too high),
    real (below minimum, confirmed real), ok, none (no cell)."""
    blocks: list[list[str]] = field(default_factory=list)
    row_labels: list[str] = field(default_factory=list)
    col_labels: list[str] = field(default_factory=list)
    rows_per_block: int = 1
    cols_per_block: int = 1


def _cell_class(cell: Any, upper: float, min_mm: float, is_real: bool) -> str:
    if cell is None:
        return "bad"
    try:
        v = float(cell)
    except (TypeError, ValueError):
        return "bad"
    if v == 0 or v != v or v < 0 or v > upper:
        return "bad"
    if v < min_mm:
        return "real" if is_real else "low"
    return "ok"


def wall_map(fa: FileAnalysis, max_rows: int = 40, max_cols: int = 60) -> WallMap:
    if not ensure_grid(fa) or fa.grid_file is None:
        return WallMap()
    gf = fa.grid_file
    grid = gf.grid_data
    n_rows = len(grid)
    n_cols = max((len(r) for r in grid), default=0)
    if not n_rows or not n_cols:
        return WallMap()
    upper = fa.nominal_mm * UPPER_THRESHOLD_MULTIPLIER if fa.nominal_mm > 0 else math.inf
    real = confirmed_real(fa)
    rpb = math.ceil(n_rows / max_rows)
    cpb = math.ceil(n_cols / max_cols)
    rank = {c: i for i, c in enumerate(WALL_CLASSES)}
    blocks = [["none"] * math.ceil(n_cols / cpb) for _ in range(math.ceil(n_rows / rpb))]
    for r, row in enumerate(grid):
        out = blocks[r // rpb]
        for c, cell in enumerate(row):
            cls = _cell_class(cell, upper, fa.minimum_mm, (r, c) in real)
            b = c // cpb
            if rank[cls] < rank[out[b]]:
                out[b] = cls
    labels_r = list(gf.row_labels) or [str(i) for i in range(n_rows)]
    labels_c = list(gf.col_labels) or [str(i) for i in range(n_cols)]
    return WallMap(blocks=blocks, row_labels=labels_r[::rpb], col_labels=labels_c[::cpb],
                   rows_per_block=rpb, cols_per_block=cpb)


def mm_to_in(mm: float) -> float:
    return mm / MM_PER_INCH
