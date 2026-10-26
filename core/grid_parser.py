"""
Grid file parser for NDT Inspector.

Reads UT scan CSV/Excel files and extracts:
  - The numeric measurement grid
  - Row labels (axial positions from the first column)
  - Column labels (circumferential positions from the header row)

Supported formats: .csv, .xlsx, .xls
"""

import os
import csv
import tempfile
from pathlib import Path
from typing import List, Tuple, Optional, Any
from dataclasses import dataclass, field


@dataclass
class GridFile:
    """Parsed grid file with measurement data and position labels."""

    filename: str
    filepath: str
    grid_data: List[List[Any]]
    rows: int
    cols: int
    file_size_kb: float
    row_labels: List[str] = field(default_factory=list)
    col_labels: List[str] = field(default_factory=list)
    error: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.error is None and self.rows > 0 and self.cols > 0

    @property
    def size_str(self) -> str:
        return f"{self.rows}\u00d7{self.cols}"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _to_float_safe(value: Any) -> Optional[float]:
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


def _is_header_row(row: List[Any]) -> bool:
    """A row is a header if any non-empty cell is non-numeric."""
    if not row:
        return False
    non_numeric = 0
    non_empty = 0
    for cell in row:
        if cell is None:
            continue
        non_empty += 1
        if _to_float_safe(cell) is None:
            non_numeric += 1
    return non_empty > 0 and non_numeric >= 1


def _is_index_column(grid_data: List[List[Any]]) -> bool:
    """Check if the first column is a sequential position index."""
    if not grid_data or len(grid_data) < 2:
        return False
    first_col = [row[0] if row else None for row in grid_data]
    numeric = [_to_float_safe(v) for v in first_col]
    numeric = [v for v in numeric if v is not None]
    if len(numeric) < 2:
        return False
    diffs = [numeric[i + 1] - numeric[i] for i in range(len(numeric) - 1)]
    avg_diff = sum(diffs) / len(diffs)
    if abs(avg_diff) < 1e-9:
        return False
    return all(abs(d - avg_diff) / max(abs(avg_diff), 1e-9) < 0.35 for d in diffs)


def _extract_labels_and_data(
    raw_rows: List[List[Any]],
) -> Tuple[List[List[Any]], List[str], List[str]]:
    """
    Detect and strip header row / index column.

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

    col_labels: List[str] = []
    row_labels: List[str] = []

    has_header = _is_header_row(raw_rows[0])
    header_row = raw_rows[0] if has_header else None
    data_rows = raw_rows[1:] if has_header else raw_rows

    if not data_rows:
        return [], [], []

    has_index = _is_index_column(data_rows)

    # Build column labels
    if has_header:
        start = 1 if has_index else 0
        col_labels = [
            str(c).strip() if c is not None else str(i)
            for i, c in enumerate(header_row[start:])
        ]
    else:
        ncols = max(len(r) for r in data_rows)
        offset = 1 if has_index else 0
        col_labels = [str(i) for i in range(ncols - offset)]

    # Build row labels and strip index column
    grid_data: List[List[Any]] = []
    for r_idx, row in enumerate(data_rows):
        if has_index:
            label = row[0] if row else r_idx
            row_labels.append(
                str(label).strip() if label is not None else str(r_idx)
            )
            grid_data.append(row[1:])
        else:
            row_labels.append(str(r_idx))
            grid_data.append(list(row))

    # Strip trailing rows that are entirely empty/None (data collection stopped)
    while grid_data and all(v is None for v in grid_data[-1]):
        grid_data.pop()
        if row_labels:
            row_labels.pop()
            
    return grid_data, row_labels, col_labels


# ---------------------------------------------------------------------------
# CSV parser
# ---------------------------------------------------------------------------

# def _parse_csv_raw(filepath: str) -> Tuple[List[List[Any]], Optional[str]]:
#     """Read a CSV into raw rows of mixed str/float/None."""
#     try:
#         with open(filepath, "r", encoding="utf-8-sig") as f:
#             sample = f.read(8192)
#             f.seek(0)
#             try:
#                 dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
#             except csv.Error:
#                 dialect = csv.excel

#             rows: List[List[Any]] = []
#             for raw_row in csv.reader(f, dialect):
#                 if not raw_row or all(c.strip() == "" for c in raw_row):
#                     continue
#                 parsed = []
#                 for cell in raw_row:
#                     cell = cell.strip()
#                     if cell == "":
#                         parsed.append(None)
#                     else:
#                         fv = _to_float_safe(cell)
#                         parsed.append(fv if fv is not None else cell)
#                 rows.append(parsed)

#         if not rows:
#             return [], "File is empty or contains no valid data"
#         return rows, None

#     except Exception as e:
#         return [], f"Failed to parse CSV: {e}"


def _strip_mm(s: str) -> str:
    """Remove 'mm' suffix and strip whitespace from position labels."""
    s = s.strip()
    if s.lower().endswith("mm"):
        s = s[:-2].strip()
    return s


def _parse_csv_raw(filepath: str) -> Tuple[List[List[Any]], Optional[str]]:
    """Read a CSV, skipping equipment metadata header blocks."""
    try:
        with open(filepath, "r", encoding="utf-8-sig") as f:
            sample = f.read(8192)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel

            all_rows = list(csv.reader(f, dialect))

        # Find the column header row: first row where most cells end with "mm"
        col_header_idx = None
        for i, row in enumerate(all_rows):
            if len(row) < 3:
                continue
            mm_count = sum(1 for c in row[1:] if c.strip().lower().endswith("mm"))
            if mm_count > len(row) * 0.5:
                col_header_idx = i
                break

        if col_header_idx is None:
            # Fallback: no mm headers found, parse normally
            rows = []
            for raw_row in all_rows:
                if not raw_row or all(c.strip() == "" for c in raw_row):
                    continue
                parsed = []
                for cell in raw_row:
                    cell = cell.strip()
                    if cell == "" or cell == "-":
                        parsed.append(None)
                    else:
                        fv = _to_float_safe(cell)
                        parsed.append(fv if fv is not None else cell)
                rows.append(parsed)
            if not rows:
                return [], "File is empty or contains no valid data"
            return rows, None

        # We found the column header row — everything before is metadata, skip it
        # col_header_idx is the column labels row
        # col_header_idx+1 onwards is data
        header_row = all_rows[col_header_idx]
        data_rows = all_rows[col_header_idx + 1:]

        # Build result: first row is the header (with mm stripped)
        parsed_header = []
        for cell in header_row:
            cell = cell.strip()
            if cell == "" or cell == "-":
                parsed_header.append(cell if cell else None)
            elif cell.lower().endswith("mm"):
                parsed_header.append(_strip_mm(cell))
            else:
                parsed_header.append(cell)
        parsed_header[0] = "Position"
        result = [parsed_header]

        for raw_row in data_rows:
            if not raw_row or all(c.strip() == "" for c in raw_row):
                continue
            parsed = []
            for j, cell in enumerate(raw_row):
                cell = cell.strip()
                if cell == "" or cell == "-":
                    parsed.append(None)
                elif j == 0 and cell.lower().endswith("mm"):
                    # Row label — strip mm, keep as string
                    parsed.append(_strip_mm(cell))
                else:
                    fv = _to_float_safe(cell)
                    parsed.append(fv if fv is not None else cell)
            result.append(parsed)

        if len(result) < 2:
            return [], "File is empty or contains no valid data"
        return result, None

    except Exception as e:
        return [], f"Failed to parse CSV: {e}"


# ---------------------------------------------------------------------------
# Excel parser
# ---------------------------------------------------------------------------

def _parse_excel_raw(filepath: str) -> Tuple[List[List[Any]], Optional[str]]:
    """Read an Excel file into raw rows."""
    try:
        import openpyxl

        wb = openpyxl.load_workbook(filepath, data_only=True, read_only=True)
        ws = wb.active
        rows: List[List[Any]] = []

        for xl_row in ws.iter_rows():
            parsed = []
            has_data = False
            for cell in xl_row:
                val = cell.value
                if val is None or (isinstance(val, str) and val.strip() == ""):
                    parsed.append(None)
                elif isinstance(val, (int, float)):
                    parsed.append(float(val))
                    has_data = True
                else:
                    fv = _to_float_safe(val)
                    if fv is not None:
                        parsed.append(fv)
                        has_data = True
                    else:
                        parsed.append(val)
            if has_data or any(v is not None for v in parsed):
                rows.append(parsed)

        wb.close()

        if not rows:
            return [], "File is empty or contains no valid data"
        return rows, None

    except Exception as e:
        return [], f"Failed to parse Excel: {e}"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_file(filepath: str) -> GridFile:
    """Parse a grid file (CSV or Excel) into a GridFile."""
    path = Path(filepath)
    ext = path.suffix.lower()

    try:
        file_size_kb = path.stat().st_size / 1024
    except OSError:
        file_size_kb = 0.0

    if ext == ".csv":
        raw_rows, error = _parse_csv_raw(filepath)
    elif ext in (".xlsx", ".xls"):
        raw_rows, error = _parse_excel_raw(filepath)
    else:
        return GridFile(
            filename=path.name, filepath=filepath,
            grid_data=[], rows=0, cols=0,
            file_size_kb=file_size_kb,
            error=f"Unsupported file format: {ext}",
        )

    if error:
        return GridFile(
            filename=path.name, filepath=filepath,
            grid_data=[], rows=0, cols=0,
            file_size_kb=file_size_kb, error=error,
        )

    grid_data, row_labels, col_labels = _extract_labels_and_data(raw_rows)

    if not grid_data:
        return GridFile(
            filename=path.name, filepath=filepath,
            grid_data=[], rows=0, cols=0,
            file_size_kb=file_size_kb,
            error="No numeric data found after header/index removal",
        )

    nrows = len(grid_data)
    ncols = max(len(r) for r in grid_data) if grid_data else 0

    return GridFile(
        filename=path.name,
        filepath=filepath,
        grid_data=grid_data,
        rows=nrows,
        cols=ncols,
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

    except Exception as e:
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
