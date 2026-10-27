"""
A-scan file parser for NDT Inspector.

Handles the large TXT files (~1 GB+) produced by UT instruments.
Builds a lightweight index mapping (x_pos, y_pos) → file byte offset,
then reads individual A-scans on demand via seeking.

File format:
  - Header block with channel metadata (velocity, sample rate, gate info)
  - Data blocks: "X Position = N, Y Position = M" followed by amplitude rows
  - Each position has `num_samples` amplitude values (% FSH, 0-100)
"""

import bisect
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

log = logging.getLogger(__name__)



MAX_SAMPLES = 1_000_000   # samples per waveform; real files have a few hundred

@dataclass
class AScanHeader:
    """Metadata parsed from the file header."""
    velocity_mps: float = 5832.0          # m/s
    sample_rate_hz: float = 25_000_000.0  # Hz
    gate_start_ns: float = 0.0            # ns
    gate_width_ns: float = 0.0            # ns
    num_samples: int = 392
    probe_delay_us: float = 0.0           # µs
    velocity_from_file: bool = False      # False → the default above is used
    # Set when gate width and sample rate in the header imply different
    # sample spacings (the time axis, and so thickness, uses the gate width)
    timing_mismatch: str | None = None


@dataclass
class AScanIndex:
    """Index for fast random access into a large A-scan file."""
    filepath: str
    header: AScanHeader = field(default_factory=AScanHeader)
    positions: dict[tuple[float, float], int] = field(default_factory=dict)
    encoding: str = "utf-8"
    # (x_pos, y_pos) → byte offset in file

    _xs: list[float] | None = field(default=None, repr=False)
    _ys: list[float] | None = field(default=None, repr=False)

    @property
    def x_positions(self) -> list[float]:
        if self._xs is None:
            self._xs = sorted(set(k[0] for k in self.positions))
        return self._xs

    @property
    def y_positions(self) -> list[float]:
        if self._ys is None:
            self._ys = sorted(set(k[1] for k in self.positions))
        return self._ys

    @property
    def count(self) -> int:
        return len(self.positions)


@dataclass
class AScanData:
    """A single A-scan waveform."""
    x_pos: float
    y_pos: float
    amplitudes: list[float]   # % FSH values
    header: AScanHeader

    @property
    def time_axis_ns(self) -> list[float]:
        """Time values (ns) for each sample point.

        Uses the gate width when the header has one, otherwise the sample
        rate, so the axis (and every thickness read from it) is never flat.
        """
        n = len(self.amplitudes)
        if n <= 1:
            return [self.header.gate_start_ns]
        if self.header.gate_width_ns > 0:
            dt = self.header.gate_width_ns / (n - 1)
        elif self.header.sample_rate_hz > 0:
            dt = 1e9 / self.header.sample_rate_hz
        else:
            dt = 1.0
        return [self.header.gate_start_ns + i * dt for i in range(n)]

    def calc_thickness_mm(self, front_ns: float, back_ns: float) -> float:
        """Calculate wall thickness from front/back wall cursor positions."""
        return abs(ns_to_depth_mm(back_ns, self.header.velocity_mps)
                   - ns_to_depth_mm(front_ns, self.header.velocity_mps))


def ns_to_depth_mm(ns: float, velocity_mps: float) -> float:
    """Pulse-echo depth: sound travels there and back, so half the path.
    ns * m/s = 1e-9 m * ... → mm is ns * v / 2e6."""
    return ns * velocity_mps / 2e6


# ── Header parsing ──────────────────────────────────────────────────────────

_NUM = r"-?[\d.]+"

_HNUM = r"(-?[\d][\d,.]*)"
_RE_VELOCITY = re.compile(rf"Velocity\s+{_HNUM}\s*m/s", re.IGNORECASE)
_RE_SAMPLE_RATE = re.compile(rf"Sample Rate\s+{_HNUM}\s*Hz", re.IGNORECASE)
_RE_GATE_START = re.compile(rf"Gate Start\s+{_HNUM}\s*ns", re.IGNORECASE)
_RE_GATE_WIDTH = re.compile(rf"Gate Width\s+{_HNUM}\s*ns", re.IGNORECASE)
_RE_NUM_SAMPLES = re.compile(r"Number of samples\s+(\d+)", re.IGNORECASE)
_RE_PROBE_DELAY = re.compile(rf"Probe Delay\s+{_HNUM}", re.IGNORECASE)
_RE_POSITION = re.compile(
    rf"X Position\s*=\s*({_NUM})\s*,\s*Y Position\s*=\s*({_NUM})"
)
_THOUSANDS = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$")


def _header_number(text: str) -> float:
    """'5,920' → 5920, '25,000,000' → 25e6, '1,25' → 1.25, '5920.5' → 5920.5."""
    s = text.strip().rstrip(".,")
    if _THOUSANDS.match(s):
        return float(s.replace(",", ""))
    if "," in s and "." not in s:
        return float(s.replace(",", "."))   # decimal comma
    return float(s.replace(",", ""))


def _parse_header_line(line: str, header: AScanHeader):
    """Try to extract header fields from a single line."""
    try:
        m = _RE_VELOCITY.search(line)
        if m:
            header.velocity_mps = _header_number(m.group(1))
            header.velocity_from_file = True
            return
        m = _RE_SAMPLE_RATE.search(line)
        if m:
            header.sample_rate_hz = _header_number(m.group(1))
            return
        m = _RE_GATE_START.search(line)
        if m:
            header.gate_start_ns = _header_number(m.group(1))
            return
        m = _RE_GATE_WIDTH.search(line)
        if m:
            header.gate_width_ns = _header_number(m.group(1))
            return
        m = _RE_NUM_SAMPLES.search(line)
        if m:
            header.num_samples = min(max(int(m.group(1)), 1), MAX_SAMPLES)   # a crafted header cannot ask for terabytes
            return
        m = _RE_PROBE_DELAY.search(line)
        if m:
            header.probe_delay_us = _header_number(m.group(1))
    except ValueError:
        log.warning("Unreadable A-scan header line: %r", line[:120])


def _detect_encoding(path: Path) -> str:
    with open(path, "rb") as fb:
        bom = fb.read(4)
    if bom[:2] == b'\xff\xfe':
        return 'utf-16-le'
    if bom[:2] == b'\xfe\xff':
        return 'utf-16-be'
    if bom[:3] == b'\xef\xbb\xbf':
        return 'utf-8-sig'
    if b'\x00' in bom:
        return 'utf-16-le'
    return 'utf-8'


def _check_timing(header: AScanHeader) -> None:
    """Flag headers whose gate width and sample rate disagree by > 1 %."""
    n = header.num_samples
    if header.gate_width_ns > 0 and header.sample_rate_hz > 0 and n > 1:
        from_rate = (n - 1) * 1e9 / header.sample_rate_hz
        diff = abs(from_rate - header.gate_width_ns) / header.gate_width_ns
        if diff > 0.01:
            header.timing_mismatch = (
                f"Gate width {header.gate_width_ns:g} ns and sample rate "
                f"{header.sample_rate_hz:g} Hz ({n} samples) disagree by {diff:.0%}; "
                "the time axis uses the gate width")
            log.warning("A-scan header: %s", header.timing_mismatch)


# ── Indexing ────────────────────────────────────────────────────────────────

def index_ascan_file(filepath: str) -> AScanIndex | None:
    path = Path(filepath)
    if not path.exists() or not path.is_file():
        log.warning("A-scan file not found: %s", filepath)
        return None

    idx = AScanIndex(filepath=str(path))
    header = AScanHeader()

    try:
        enc = _detect_encoding(path)
    except OSError:
        enc = 'utf-8'

    # Parse header from first 16KB only
    try:
        with open(path, "rb") as fb:
            head_bytes = fb.read(16384)
        head_text = head_bytes.decode(enc, errors="replace")
        for line in head_text.splitlines():
            _parse_header_line(line.strip(), header)
    except (OSError, UnicodeError) as e:
        log.warning("A-scan header parse error in %s: %s", filepath, e)

    # Binary scan for position markers in large chunks
    if enc == 'utf-16-le':
        marker = "X Position".encode('utf-16-le')
        newline = b'\n\x00'
    elif enc == 'utf-16-be':
        marker = "X Position".encode('utf-16-be')
        newline = b'\x00\n'
    else:
        marker = b'X Position'
        newline = b'\n'
    nl_len = len(newline)
    char_w = 2 if enc.startswith('utf-16') else 1

    CHUNK = 8 * 1024 * 1024  # 8MB chunks (even, so UTF-16 stays aligned)
    OVERLAP = 512             # overlap to catch markers split across chunks

    try:
        file_size = os.path.getsize(path)
        t0 = time.time()
        with open(path, "rb") as fb:
            file_offset = 0
            while file_offset < file_size:
                fb.seek(file_offset)
                chunk = fb.read(CHUNK + OVERLAP)
                if not chunk:
                    break

                search_start = 0
                while True:
                    pos = chunk.find(marker, search_start)
                    if pos == -1:
                        break
                    search_start = pos + len(marker)
                    if char_w == 2 and pos % 2:
                        continue  # mis-aligned match inside a UTF-16 character

                    # Find the start of this line (search backwards for newline)
                    nl = chunk.rfind(newline, max(0, pos - 512), pos)
                    line_start = nl + nl_len if nl != -1 else pos
                    if char_w == 2 and line_start % 2:
                        line_start = pos

                    snippet = chunk[pos:pos + 128 * char_w].decode(enc, errors="replace")
                    m = _RE_POSITION.search(snippet)
                    if m:
                        idx.positions[(float(m.group(1)), float(m.group(2)))] = (
                            file_offset + line_start
                        )

                file_offset += CHUNK

        _check_timing(header)
        idx.header = header
        idx.encoding = enc
        log.info("Indexed %d A-scan positions in %.1fs (%s, %s)",
                 idx.count, time.time() - t0, enc, filepath)
        return idx

    except Exception:   # any failure means the file cannot be indexed (logged)
        log.exception("Failed to index A-scan file %s", filepath)
        return None


# Indexing a 1 GB file takes seconds, so indexes are cached per file and
# rebuilt only when the file changes on disk. Only the most recently used
# few are kept: each holds an entry per scan position.
_INDEX_CACHE: "OrderedDict[str, tuple[float, int, AScanIndex]]" = OrderedDict()
_INDEX_CACHE_SIZE = 1   # an index of a long joint's A-scan is ~80 MB
_INDEX_LOCK = threading.Lock()


def get_index(filepath: str) -> AScanIndex | None:
    """Return a cached index for ``filepath``, (re)building it if needed."""
    try:
        st = os.stat(filepath)
    except OSError:
        return None
    key = os.path.abspath(filepath)
    with _INDEX_LOCK:
        hit = _INDEX_CACHE.get(key)
        if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
            _INDEX_CACHE.move_to_end(key)
            return hit[2]
    idx = index_ascan_file(filepath)
    if idx is not None:
        with _INDEX_LOCK:
            _INDEX_CACHE[key] = (st.st_mtime, st.st_size, idx)
            _INDEX_CACHE.move_to_end(key)
            while len(_INDEX_CACHE) > _INDEX_CACHE_SIZE:
                _INDEX_CACHE.popitem(last=False)
    return idx


def read_ascan(filepath: str, offset: int, header: AScanHeader, encoding: str = "utf-8") -> AScanData | None:
    """Read a single A-scan from file at given byte offset. Uses binary seek for accuracy."""
    try:
        # Room for every sample (up to ~10 chars each, x2 for UTF-16) plus the header line
        char_w = 2 if encoding.startswith("utf-16") else 1
        window = max(32768, (header.num_samples * 12 + 1024) * char_w)
        with open(filepath, "rb") as fb:
            fb.seek(offset)
            raw = fb.read(window)

        text = raw.decode(encoding, errors="replace")
        lines = text.splitlines()

        # First line should be the position header
        x, y = 0.0, 0.0
        amplitudes: list[float] = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue

            m = _RE_POSITION.search(stripped)
            if m and not amplitudes:
                x = float(m.group(1))
                y = float(m.group(2))
                continue
            elif m and amplitudes:
                break  # next position block

            if stripped.startswith("//") or stripped.startswith("/*"):
                if amplitudes:
                    break
                continue

            # Parse amplitude values
            try:
                vals = [float(v.strip()) for v in stripped.split(",") if v.strip()]
                amplitudes.extend(vals)
            except ValueError:
                continue

        if not amplitudes:
            return None

        return AScanData(x_pos=x, y_pos=y, amplitudes=amplitudes, header=header)

    except (OSError, UnicodeError, ValueError, MemoryError) as e:
        log.warning("Error reading A-scan at offset %s in %s: %s", offset, filepath, e)
        return None


def _nearest(sorted_vals: list[float], target: float) -> float:
    i = bisect.bisect_left(sorted_vals, target)
    if i == 0:
        return sorted_vals[0]
    if i == len(sorted_vals):
        return sorted_vals[-1]
    before, after = sorted_vals[i - 1], sorted_vals[i]
    return before if target - before <= after - target else after


def find_nearest_position(
    index: AScanIndex,
    target_x: float,
    target_y: float,
) -> tuple[float, float] | None:
    """
    Find the nearest indexed A-scan position to the given target coordinates.
    Returns (x, y) tuple or None if index is empty.

    Scans are on a regular X/Y raster, so snapping each axis to its nearest
    value is exact in the normal case; a full Euclidean search is only used
    when that raster point is missing.
    """
    if not index.positions:
        return None

    snapped = (_nearest(index.x_positions, target_x), _nearest(index.y_positions, target_y))
    if snapped in index.positions:
        return snapped

    best = None
    best_dist = float("inf")
    for (px, py) in index.positions:
        d = (px - target_x) ** 2 + (py - target_y) ** 2
        if d < best_dist:
            best_dist = d
            best = (px, py)
    return best


class AScanLookupError(Exception):
    """No A-scan can be matched to a grid cell (the message says why)."""


def _axis_tolerance(values: list[float]) -> float:
    """Half the typical spacing of the scan raster along one axis."""
    steps = sorted(b - a for a, b in pairwise(values) if b - a > 1e-9)
    if not steps:
        return 0.5
    return steps[len(steps) // 2] / 2 + 1e-6


def find_ascan_for_cell(index: AScanIndex, row_label, col_label) -> AScanData:
    """A-scan for a grid cell: row label → Y position, column label → X.

    Raises AScanLookupError when the labels are not positions, or when no
    scan lies within half a raster step of the cell, so a waveform from
    somewhere else is never shown in its place.
    """
    try:
        target_y = float(row_label)
        target_x = float(col_label)
    except (ValueError, TypeError):
        raise AScanLookupError(
            f"Cell ({row_label}, {col_label}) has no numeric position, "
            "so its A-scan cannot be located") from None

    pos = find_nearest_position(index, target_x, target_y)
    if pos is None:
        raise AScanLookupError("The A-scan file has no positions")

    tol_x, tol_y = _axis_tolerance(index.x_positions), _axis_tolerance(index.y_positions)
    if abs(pos[0] - target_x) > tol_x or abs(pos[1] - target_y) > tol_y:
        raise AScanLookupError(
            f"No A-scan near cell ({row_label}, {col_label}); the nearest is at "
            f"X={pos[0]:g}, Y={pos[1]:g}. Check that this is the A-scan file for this grid.")

    ascan = read_ascan(index.filepath, index.positions[pos], index.header, index.encoding)
    if ascan is None:
        raise AScanLookupError(f"Could not read the A-scan at X={pos[0]:g}, Y={pos[1]:g}")
    return ascan


def get_ascan_for_cell(index, row_label, col_label) -> AScanData | None:
    """Like find_ascan_for_cell, but returns None instead of raising."""
    try:
        return find_ascan_for_cell(index, row_label, col_label)
    except AScanLookupError as e:
        log.info("%s", e)
        return None
