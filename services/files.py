"""Grid files: adding them to a session, their settings, and their scores."""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from core import CleanlinessStats, GridFile, parse_file_bytes, storage
from core.cleanliness import MM_PER_INCH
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
    release_grid(fa)
    return fa


# ── Grid and scores ──────────────────────────────────────────────────────────

def release_grid(fa: FileAnalysis) -> None:
    """Free a saved file's grid after a one-off use (a long joint's grid is
    ~14 MB in memory); it is reloaded from the database when needed. The file
    open in the inspector keeps its grid."""
    if fa.file_id and not fa.in_panel and fa.grid_file is not None and fa.grid_file.grid_data:
        fa.grid_file.grid_data = []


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
        release_grid(fa)
    return nom


def set_minimum(files: Iterable[FileAnalysis], minimum_mm: float | None) -> None:
    """Set the minimum wall (mm; None or 0 removes it) and rescore."""
    value = max(float(minimum_mm or 0.0), 0.0)
    for fa in files:
        fa.minimum_mm = value
        if fa.file_id:
            storage.update_file(fa.file_id, minimum_mm=value)
        recalculate(fa)
        release_grid(fa)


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


def mm_to_in(mm: float) -> float:
    return mm / MM_PER_INCH
