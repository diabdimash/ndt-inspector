"""A-scan reviews: deciding whether a below-minimum reading is real."""

from dataclasses import dataclass

from core import storage
from core.ascan import AScanData, AScanIndex, AScanLookupError, find_ascan_for_cell, get_index
from core.cleanliness import CellKey, CellLocation
from export.ascan_svg import export_svgs_to_folder
from models import FileAnalysis
from services import files as file_service


@dataclass
class QueueItem:
    """A below-minimum cell and its current review (None while open)."""
    cell: CellLocation
    review: dict | None = None

    @property
    def key(self) -> CellKey:
        return (self.cell.row_idx, self.cell.col_idx)

    @property
    def is_open(self) -> bool:
        return self.review is None


def reviews_for(fa: FileAnalysis) -> dict[CellKey, dict]:
    return storage.get_cell_reviews(fa.file_id) if fa.file_id else {}


def history(fa: FileAnalysis) -> list[dict]:
    """Every review action on the file, newest first."""
    return list(reversed(storage.get_review_history(fa.file_id))) if fa.file_id else []


def queue(fa: FileAnalysis) -> list[QueueItem]:
    """The file's below-minimum cells (in grid order) with their reviews.
    Rescores the file, so the stats are current."""
    stats = file_service.recalculate(fa, detailed=True)
    if stats is None:
        return []
    revs = reviews_for(fa)
    return [QueueItem(c, revs.get((c.row_idx, c.col_idx))) for c in stats.below_min_cells]


def next_open(items: list[QueueItem], after: int) -> int | None:
    """Index of the next open item after ``after`` (wrapping), or None."""
    n = len(items)
    for step in range(1, n + 1):
        i = (after + step) % n
        if items[i].is_open:
            return i
    return None


def save(fa: FileAnalysis, cell: CellLocation, is_real: bool, front_ns: float | None = None,
         back_ns: float | None = None, thickness_mm: float | None = None) -> None:
    """Record a decision and rescore the file (a Real reading counts as valid)."""
    if not fa.file_id:
        raise ValueError("The file is not saved")
    storage.upsert_cell_review(
        file_id=fa.file_id, row_idx=cell.row_idx, col_idx=cell.col_idx,
        row_label=cell.row_pos, col_label=cell.col_pos, cell_value=cell.value,
        is_real=is_real, front_ns=front_ns, back_ns=back_ns,
        calc_thickness_mm=thickness_mm, minimum_mm=fa.minimum_mm or None,
    )
    file_service.recalculate(fa)


def clear(fa: FileAnalysis, cell: CellLocation) -> None:
    """Undo a decision (the history keeps it) and rescore the file."""
    if not fa.file_id:
        return
    storage.delete_cell_review(fa.file_id, cell.row_idx, cell.col_idx)
    file_service.recalculate(fa)


def load_index(path: str) -> tuple[AScanIndex | None, str | None]:
    """Index an A-scan file (cached). (index, None) or (None, why not)."""
    if not path:
        return None, "No A-scan file set for this file"
    try:
        idx = get_index(path)
    except (OSError, ValueError) as e:  # unreadable file: say why, do not fail the screen
        return None, f"Could not read the A-scan file: {e}"
    if idx is None:
        return None, "Could not read the A-scan file. Check the path."
    if idx.count == 0:
        return None, "No 'X Position = …, Y Position = …' blocks found in the A-scan file"
    return idx, None


def scan_for(index: AScanIndex, cell: CellLocation) -> tuple[AScanData | None, str | None]:
    """The A-scan at a cell, or (None, why there is none)."""
    try:
        return find_ascan_for_cell(index, cell.row_pos, cell.col_pos), None
    except AScanLookupError as e:
        return None, str(e)


def export_svgs(fa: FileAnalysis, folder: str) -> tuple[int, int]:
    """Save every below-minimum A-scan of the file as an SVG in ``folder``."""
    idx, error = load_index(fa.ascan_path)
    if idx is None:
        raise ValueError(error)
    items = queue(fa)
    return export_svgs_to_folder(fa.nominal_mm, [i.cell for i in items], idx,
                                 {i.key: i.review for i in items if i.review}, folder)
