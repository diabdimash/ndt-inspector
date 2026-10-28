"""
Grid file parser for NDT Inspector.

Reads UT scan CSV/Excel files and extracts:
  - The numeric measurement grid
  - Row labels (axial positions from the first column)
  - Column labels (circumferential positions from the header row)

Supported formats: .csv (comma, semicolon or tab separated; UTF-8 or
Windows-1252; decimal commas in ;/tab files), .xlsx. Legacy .xls is
rejected with a clear error.

Both formats are first turned into rows of text, so CSV and Excel files go
through exactly the same header / position-column detection.
"""

import csv
import datetime as _dt
import io
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# The largest grid accepted: over ten times a long Main Tube joint (~460k cells).
# A crafted file (one very wide row, or a far-away cell in an .xlsx) would
# otherwise be padded into hundreds of millions of cells and exhaust memory.
MAX_CELLS = 5_000_000


@dataclass
class GridFile:
    """Parsed grid file with measurement data and position labels."""

    filename: str
    filepath: str
    grid_data: list[list[Any]]
    rows: int
    cols: int
    file_size_kb: float
    row_labels: list[str] = field(default_factory=list)
    col_labels: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def is_valid(self) -> bool:
        return self.error is None and self.rows > 0 and self.cols > 0

    @property
    def size_str(self) -> str:
        return f"{self.rows}×{self.cols}"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_DECIMAL_COMMA = re.compile(r"^[-+]?\d+,\d+$")


def _to_float_safe(value: Any) -> float | None:
    """Try to convert a value to float; return None on failure."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _convert_cell(text: str, decimal_comma: bool) -> Any:
    """Text cell -> None (empty), float, or the stripped string."""
    s = text.strip()
    if s == "" or s == "-":
        return None
    fv = _to_float_safe(s)
    if fv is None and decimal_comma and _DECIMAL_COMMA.match(s):
        fv = float(s.replace(",", "."))
    return fv if fv is not None else s


def _is_number(v: Any) -> bool:
    return isinstance(v, float)


def _non_empty(row: list[Any]) -> list[Any]:
    return [v for v in row if v is not None]


def _is_data_like(row: list[Any]) -> bool:
    """At least two numbers, and numbers make up at least half the row."""
    cells = _non_empty(row)
    nums = sum(1 for v in cells if _is_number(v))
    return nums >= 2 and nums * 2 >= len(cells)


def _is_position_header(row: list[Any]) -> bool:
    """'Position, 0, 6, 12' or ', 0, 6, 12': a label (or blank) corner cell
    followed by numeric column positions."""
    if len(row) < 2:
        return False
    rest = _non_empty(row[1:])
    return (row[0] is None or not _is_number(row[0])) and len(rest) >= 1 \
        and all(_is_number(v) for v in rest)


def _is_header_row(row: list[Any]) -> bool:
    """Header if any cell is text, or a blank corner with numeric positions."""
    cells = _non_empty(row)
    if not cells:
        return False
    if any(not _is_number(v) for v in cells):
        return True
    return row[0] is None and _is_position_header(row)


def _is_index_column(data_rows: list[list[Any]]) -> bool:
    """Header-less files: is the first column a sequential position index?"""
    if not data_rows or len(data_rows) < 2:
        return False
    first = [row[0] if row else None for row in data_rows]
    numeric: list[float] = [v for v in first if isinstance(v, float)]
    if len(numeric) < 2 or len(numeric) < len(first):
        return False
    diffs = [numeric[i + 1] - numeric[i] for i in range(len(numeric) - 1)]
    avg_diff = sum(diffs) / len(diffs)
    if abs(avg_diff) < 1e-9:
        return False
    evenly_spaced = all(abs(d - avg_diff) / abs(avg_diff) < 0.35 for d in diffs)
    # Positions with a skipped stretch (0, 6, 12, 30) are still positions
    increasing_from_zero = numeric[0] == 0 and all(d > 0 for d in diffs)
    return evenly_spaced or increasing_from_zero


def _label(v: Any) -> str:
    return str(v).strip()


def _extract_labels_and_data(
    raw_rows: list[list[Any]],
    force_index: bool = False,
) -> tuple[list[list[Any]], list[str], list[str]]:
    """
    Detect and strip header row / position column.

    Returns (grid_data, row_labels, col_labels).

    For a typical UT file like:
        Position, 0.0, 6.0, 12.0, ...
        0.0,      25.1, 25.3, ...
        6.0,      25.2, 25.4, ...

    col_labels = ["0.0", "6.0", "12.0", ...]
    row_labels = ["0.0", "6.0", ...]
    grid_data  = [[25.1, 25.3, ...], [25.2, 25.4, ...], ...]
    """
    if not raw_rows:
        return [], [], []

    has_header = _is_header_row(raw_rows[0])
    header_row: list[Any] = raw_rows[0] if has_header else []
    data_rows = raw_rows[1:] if has_header else raw_rows

    if not data_rows:
        return [], [], []

    # A header whose corner is a label/blank and whose other cells are
    # positions means the first column holds row positions, however they
    # are spaced.
    has_index = force_index or (has_header and _is_position_header(header_row)) \
        or _is_index_column(data_rows)

    # Header cells for the data columns (None = blank)
    start = 1 if has_index else 0
    header_cells = list(header_row[start:]) if has_header else []

    # Build row labels and strip index column
    row_labels: list[str] = []
    grid_data: list[list[Any]] = []
    for r_idx, row in enumerate(data_rows):
        if has_index:
            label = row[0] if row else None
            row_labels.append(_label(label) if label is not None else str(r_idx))
            grid_data.append(list(row[1:]))
        else:
            row_labels.append(str(r_idx))
            grid_data.append(list(row))

    # Strip trailing rows that are entirely empty/None (data collection stopped)
    while grid_data and all(v is None for v in grid_data[-1]):
        grid_data.pop()
        row_labels.pop()
    if not grid_data:
        return [], [], []

    # Drop trailing columns with no header and no values: the empty field
    # after a trailing delimiter ("25.1,25.3,") is not a missing reading.
    width = max(len(header_cells), max(len(r) for r in grid_data))
    while width > 0:
        j = width - 1
        blank_header = j >= len(header_cells) or header_cells[j] is None
        no_values = all(j >= len(r) or r[j] is None for r in grid_data)
        if not (blank_header and no_values):
            break
        width -= 1

    col_labels = [
        _label(header_cells[i]) if i < len(header_cells) and header_cells[i] is not None else str(i)
        for i in range(width)
    ]

    if width * len(grid_data) > MAX_CELLS:
        raise ValueError(f"the grid is too large ({len(grid_data):,} rows × {width:,} columns; "
                         f"at most {MAX_CELLS:,} cells)")

    # Pad short rows so readings missing at the end of a row count as empty
    # cells instead of silently shrinking the grid.
    for i, r in enumerate(grid_data):
        if len(r) < width:
            r.extend([None] * (width - len(r)))
        elif len(r) > width:
            grid_data[i] = r[:width]

    return grid_data, row_labels, col_labels


# ---------------------------------------------------------------------------
# Rows of text -> parsed rows
# ---------------------------------------------------------------------------


def _strip_mm(s: str) -> str:
    """Remove 'mm' suffix and strip whitespace from position labels."""
    s = s.strip()
    if s.lower().endswith("mm"):
        s = s[:-2].strip()
    return s


def _rows_from_text(
    all_rows: list[list[str]], decimal_comma: bool,
) -> tuple[list[list[Any]], bool, str | None]:
    """Skip instrument metadata above the grid and convert cells.

    Returns (rows, first_column_is_positions, error).
    """
    all_rows = [r for r in all_rows if r and any(c.strip() for c in r)]

    # Instrument exports: column header row where most cells end with "mm"
    for i, row in enumerate(all_rows):
        if len(row) < 3:
            continue
        mm_count = sum(1 for c in row[1:] if c.strip().lower().endswith("mm"))
        if mm_count > len(row) * 0.5:
            # Position labels are kept as text ("0mm" -> "0")
            header = ["Position"] + [_strip_mm(c) or None for c in row[1:]]
            result = [header]
            for raw in all_rows[i + 1:]:
                first = raw[0].strip() if raw else ""
                parsed = [_strip_mm(first) if first.lower().endswith("mm")
                          else _convert_cell(first, decimal_comma)]
                parsed += [_convert_cell(c, decimal_comma) for c in raw[1:]]
                result.append(parsed)
            if len(result) < 2:
                return [], False, "File is empty or contains no valid data"
            return result, True, None

    rows = [[_convert_cell(c, decimal_comma) for c in r] for r in all_rows]
    if not rows:
        return [], False, "File is empty or contains no valid data"

    # Generic files: drop metadata lines ("Date, 2024-01-02", "Operator, A")
    # above the grid. The grid starts at the first of two consecutive
    # mostly-numeric rows; the line before it is kept as a text header when
    # it is about as wide as the data.
    k = next((i for i in range(len(rows))
              if _is_data_like(rows[i]) and (i + 1 == len(rows) or _is_data_like(rows[i + 1]))),
             0)
    start = k
    if k > 0 and not _is_position_header(rows[k]):
        prev = _non_empty(rows[k - 1])
        if len(prev) >= max(2, len(_non_empty(rows[k])) / 2):
            start = k - 1
    return rows[start:], False, None


# ---------------------------------------------------------------------------
# CSV / Excel readers
# ---------------------------------------------------------------------------

def _read_csv_rows(filepath: str) -> tuple[list[list[str]], bool]:
    """Rows of text, and whether decimal commas are possible."""
    raw = Path(filepath).read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("latin-1")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
        delimiter = dialect.delimiter
    except csv.Error:
        dialect, delimiter = csv.excel, ","
    rows = list(csv.reader(io.StringIO(text), dialect))
    return rows, delimiter != ","


def _excel_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return repr(float(v))
    if isinstance(v, (_dt.datetime, _dt.date, _dt.time)):
        return v.isoformat()
    return str(v)


def _read_excel_rows(filepath: str) -> list[list[str]]:
    import openpyxl

    wb = openpyxl.load_workbook(filepath, data_only=True, read_only=True)
    try:
        ws = wb.active
        # Some writers store a wrong sheet size; read the cells that exist
        ws.reset_dimensions()
        rows, cells = [], 0
        for row in ws.iter_rows(values_only=True):
            vals = list(row)
            while vals and vals[-1] is None:     # read-only rows are padded to the widest
                vals.pop()
            cells += len(vals)
            if cells > MAX_CELLS:
                raise ValueError(f"the sheet holds more than {MAX_CELLS:,} cells")
            rows.append([_excel_text(v) for v in vals])
        return rows
    finally:
        wb.close()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _error_file(path: Path, filepath: str, size_kb: float, error: str) -> GridFile:
    return GridFile(filename=path.name, filepath=filepath, grid_data=[], rows=0, cols=0,
                    file_size_kb=size_kb, error=error)


def parse_file(filepath: str) -> GridFile:
    """Parse a grid file (CSV or Excel) into a GridFile."""
    path = Path(filepath)
    ext = path.suffix.lower()

    try:
        file_size_kb = path.stat().st_size / 1024
    except OSError:
        file_size_kb = 0.0

    try:
        if ext == ".csv":
            text_rows, decimal_comma = _read_csv_rows(filepath)
        elif ext in (".xlsx", ".xlsm"):
            text_rows, decimal_comma = _read_excel_rows(filepath), True
        elif ext == ".xls":
            # openpyxl cannot read the legacy binary format
            return _error_file(path, filepath, file_size_kb,
                               "Legacy .xls is not supported, save the file as .xlsx or .csv")
        else:
            return _error_file(path, filepath, file_size_kb, f"Unsupported file format: {ext}")
    except Exception as e:  # noqa: BLE001 - any reader failure becomes this file's error
        kind = "CSV" if ext == ".csv" else "Excel"
        return _error_file(path, filepath, file_size_kb, f"Failed to parse {kind}: {e}")

    raw_rows, force_index, error = _rows_from_text(text_rows, decimal_comma)
    if error:
        return _error_file(path, filepath, file_size_kb, error)

    try:
        grid_data, row_labels, col_labels = _extract_labels_and_data(raw_rows, force_index)
    except ValueError as e:     # too large
        return _error_file(path, filepath, file_size_kb, f"Not loaded: {e}")

    if not grid_data or not any(_is_number(v) for r in grid_data for v in r):
        return _error_file(path, filepath, file_size_kb,
                           "No numeric data found after header/index removal")

    # Any text left in the grid (e.g. "N/A") is kept as a string, which the
    # quality calculation counts as empty; everything stored is JSON-safe.
    return GridFile(
        filename=path.name,
        filepath=filepath,
        grid_data=grid_data,
        rows=len(grid_data),
        cols=max(len(r) for r in grid_data),
        file_size_kb=file_size_kb,
        row_labels=row_labels,
        col_labels=col_labels,
    )


def parse_file_bytes(filename: str, content: bytes) -> GridFile:
    """Parse a grid file from in-memory bytes (upload handler)."""
    ext = Path(filename).suffix.lower()
    fd = None
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(suffix=ext)
        os.write(fd, content)
        os.close(fd)
        fd = None

        result = parse_file(tmp_path)
        result.filename = filename
        result.filepath = ""
        result.file_size_kb = len(content) / 1024
        return result

    except Exception as e:  # noqa: BLE001 - reported as this upload's error
        return GridFile(
            filename=filename, filepath="",
            grid_data=[], rows=0, cols=0,
            file_size_kb=len(content) / 1024 if content else 0,
            error=f"Failed to process file: {e}",
        )
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
