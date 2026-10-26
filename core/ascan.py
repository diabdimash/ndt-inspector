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

import re, os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class AScanHeader:
    """Metadata parsed from the file header."""
    velocity_mps: float = 5832.0          # m/s
    sample_rate_hz: float = 25_000_000.0  # Hz
    gate_start_ns: float = 0.0            # ns
    gate_width_ns: float = 0.0            # ns
    num_samples: int = 392
    probe_delay_us: float = 0.0           # µs


@dataclass
class AScanIndex:
    """Index for fast random access into a large A-scan file."""
    filepath: str
    header: AScanHeader = field(default_factory=AScanHeader)
    positions: Dict[Tuple[float, float], int] = field(default_factory=dict)
    encoding: str = "utf-8"
    # (x_pos, y_pos) → byte offset in file

    @property
    def x_positions(self) -> List[float]:
        return sorted(set(k[0] for k in self.positions))

    @property
    def y_positions(self) -> List[float]:
        return sorted(set(k[1] for k in self.positions))

    @property
    def count(self) -> int:
        return len(self.positions)


@dataclass
class AScanData:
    """A single A-scan waveform."""
    x_pos: float
    y_pos: float
    amplitudes: List[float]   # % FSH values
    header: AScanHeader

    @property
    def time_axis_ns(self) -> List[float]:
        """Time values (ns) for each sample point."""
        n = len(self.amplitudes)
        if n <= 1:
            return [self.header.gate_start_ns]
        dt = self.header.gate_width_ns / (n - 1)
        return [self.header.gate_start_ns + i * dt for i in range(n)]

    def calc_thickness_mm(self, front_ns: float, back_ns: float) -> float:
        """Calculate wall thickness from front/back wall cursor positions."""
        delta_ns = abs(back_ns - front_ns)
        # thickness = (time * velocity) / 2  (pulse-echo: sound travels there and back)
        return delta_ns * self.header.velocity_mps / 2e6  # ns * m/s / 1e6 → mm


# ── Header parsing ──────────────────────────────────────────────────────────

_RE_VELOCITY = re.compile(r"Velocity\s+([\d.]+)\s*m/s", re.IGNORECASE)
_RE_SAMPLE_RATE = re.compile(r"Sample Rate\s+([\d,]+)\s*Hz", re.IGNORECASE)
_RE_GATE_START = re.compile(r"Gate Start\s+([\d,.]+)\s*ns", re.IGNORECASE)
_RE_GATE_WIDTH = re.compile(r"Gate Width\s+([\d,.]+)\s*ns", re.IGNORECASE)
_RE_NUM_SAMPLES = re.compile(r"Number of samples\s+(\d+)", re.IGNORECASE)
_RE_PROBE_DELAY = re.compile(r"Probe Delay\s+([\d.]+)", re.IGNORECASE)
_RE_POSITION = re.compile(
    r"X Position\s*=\s*([\d.]+)\s*,\s*Y Position\s*=\s*([\d.]+)"
)


def _parse_header_line(line: str, header: AScanHeader):
    """Try to extract header fields from a single line."""
    m = _RE_VELOCITY.search(line)
    if m:
        header.velocity_mps = float(m.group(1))
        return
    m = _RE_SAMPLE_RATE.search(line)
    if m:
        header.sample_rate_hz = float(m.group(1).replace(",", ""))
        return
    m = _RE_GATE_START.search(line)
    if m:
        header.gate_start_ns = float(m.group(1).replace(",", ""))
        return
    m = _RE_GATE_WIDTH.search(line)
    if m:
        header.gate_width_ns = float(m.group(1).replace(",", ""))
        return
    m = _RE_NUM_SAMPLES.search(line)
    if m:
        header.num_samples = int(m.group(1))
        return
    m = _RE_PROBE_DELAY.search(line)
    if m:
        header.probe_delay_us = float(m.group(1))


# ── Indexing ────────────────────────────────────────────────────────────────

# def index_ascan_file(filepath: str) -> Optional[AScanIndex]:
#     path = Path(filepath)
#     if not path.exists() or not path.is_file():
#         print(f"[ASCAN-INDEX] File not found: {filepath}")
#         return None

#     idx = AScanIndex(filepath=str(path))
#     header = AScanHeader()

#     # Detect encoding (Windows UT tools often use UTF-16 or BOM)
#     try:
#         with open(path, "rb") as fb:
#             bom = fb.read(4)
#         if bom[:2] == b'\xff\xfe':
#             enc = 'utf-16-le'
#         elif bom[:2] == b'\xfe\xff':
#             enc = 'utf-16-be'
#         elif bom[:3] == b'\xef\xbb\xbf':
#             enc = 'utf-8-sig'
#         elif b'\x00' in bom:
#             # No BOM but null bytes present → likely UTF-16-LE
#             enc = 'utf-16-le'
#         else:
#             enc = 'utf-8'
#         print(f"[ASCAN-INDEX] Detected encoding: {enc}")
#     except Exception:
#         enc = 'utf-8'

#     try:
#         with open(path, "r", encoding=enc, errors="replace") as f:
#             line_count = 0
#             while True:
#                 offset = f.tell()
#                 line = f.readline()
#                 if not line:
#                     break
#                 line_count += 1
#                 stripped = line.strip()
#                 if not stripped:
#                     continue

#                 # Always try header fields (no state machine)
#                 _parse_header_line(stripped, header)

#                 # Always look for position markers
#                 m = _RE_POSITION.search(stripped)
#                 if m:
#                     x = float(m.group(1))
#                     y = float(m.group(2))
#                     idx.positions[(x, y)] = offset

#                 # Debug: print first 5 lines to verify encoding
#                 if line_count <= 5:
#                     print(f"[ASCAN-INDEX] Line {line_count}: {repr(stripped[:80])}")

#         idx.header = header
#         idx.encoding = enc
#         print(f"[ASCAN-INDEX] Done: {line_count} lines, {idx.count} positions")
#         print(f"[ASCAN-INDEX] Header: gate_start={header.gate_start_ns}, gate_width={header.gate_width_ns}, vel={header.velocity_mps}")
#         return idx

#     except Exception as e:
#         print(f"[ASCAN-INDEX] Error: {e}")
#         import traceback
#         traceback.print_exc()
#         return None


def index_ascan_file(filepath: str) -> Optional[AScanIndex]:
    path = Path(filepath)
    if not path.exists() or not path.is_file():
        print(f"[ASCAN-INDEX] File not found: {filepath}")
        return None

    # # Try cache first
    # cached = _load_cache(filepath)
    # if cached is not None:
    #     return cached

    idx = AScanIndex(filepath=str(path))
    header = AScanHeader()

    # Detect encoding from first bytes
    try:
        with open(path, "rb") as fb:
            bom = fb.read(4)
        if bom[:2] == b'\xff\xfe':
            enc = 'utf-16-le'
        elif bom[:2] == b'\xfe\xff':
            enc = 'utf-16-be'
        elif bom[:3] == b'\xef\xbb\xbf':
            enc = 'utf-8-sig'
        elif b'\x00' in bom:
            enc = 'utf-16-le'
        else:
            enc = 'utf-8'
        print(f"[ASCAN-INDEX] Detected encoding: {enc}")
    except Exception:
        enc = 'utf-8'

    # Parse header from first 16KB only
    try:
        with open(path, "rb") as fb:
            head_bytes = fb.read(16384)
        head_text = head_bytes.decode(enc, errors="replace")
        for line in head_text.splitlines():
            _parse_header_line(line.strip(), header)
        print(f"[ASCAN-INDEX] Header: gate_start={header.gate_start_ns}, "
              f"gate_width={header.gate_width_ns}, vel={header.velocity_mps}")
    except Exception as e:
        print(f"[ASCAN-INDEX] Header parse error: {e}")

    # Binary scan for position markers in large chunks
    if enc in ('utf-16-le',):
        marker = "X Position".encode('utf-16-le')  # b'X\x00 \x00P\x00...'
        newline = b'\r\x00\n\x00'
        nl_len = 4
    elif enc in ('utf-16-be',):
        marker = "X Position".encode('utf-16-be')
        newline = b'\x00\r\x00\n'
        nl_len = 4
    else:
        marker = b'X Position'
        newline = b'\n'
        nl_len = 1

    # Regex to extract X,Y from decoded snippet
    re_xy = re.compile(r"X Position\s*=\s*([\d.]+)\s*,\s*Y Position\s*=\s*([\d.]+)")

    CHUNK = 8 * 1024 * 1024  # 8MB chunks
    OVERLAP = 256             # overlap to catch split markers

    try:
        file_size = os.path.getsize(path)
        t0 = __import__('time').time()
        with open(path, "rb") as fb:
            file_offset = 0
            while file_offset < file_size:
                fb.seek(file_offset)
                chunk = fb.read(CHUNK + OVERLAP)
                if not chunk:
                    break

                # Search for all marker occurrences in this chunk
                search_start = 0
                while True:
                    pos = chunk.find(marker, search_start)
                    if pos == -1:
                        break

                    # Find the start of this line (search backwards for newline)
                    line_start_in_chunk = chunk.rfind(newline, max(0, pos - 512), pos)
                    if line_start_in_chunk == -1:
                        line_start_in_chunk = 0
                    else:
                        line_start_in_chunk += nl_len

                    # Absolute byte offset of the line in file
                    abs_offset = file_offset + line_start_in_chunk

                    # Decode a small window to extract X,Y
                    snippet = chunk[pos:pos + 128].decode(enc, errors="replace")
                    m = re_xy.search(snippet)
                    if m:
                        x = float(m.group(1))
                        y = float(m.group(2))
                        idx.positions[(x, y)] = abs_offset

                    search_start = pos + len(marker)

                file_offset += CHUNK  # overlap handles split markers

        elapsed = __import__('time').time() - t0
        idx.header = header
        idx.encoding = enc
        print(f"[ASCAN-INDEX] Done: {idx.count} positions in {elapsed:.1f}s")
        # _save_cache(idx)
        return idx

    except Exception as e:
        print(f"[ASCAN-INDEX] Error: {e}")
        import traceback
        traceback.print_exc()
        return None

# def read_ascan(filepath: str, offset: int, header: AScanHeader, encoding: str = "utf-8") -> Optional[AScanData]:
#     """
#     Read a single A-scan from a file at the given byte offset.

#     Seeks to offset, reads the position line, then reads amplitude rows
#     until the next comment/position block or EOF.
#     """
#     try:
#         with open(filepath, "r", encoding=encoding, errors="replace") as f:
#             f.seek(offset)
#             pos_line = f.readline().strip()

#             m = _RE_POSITION.search(pos_line)
#             if not m:
#                 return None
#             x = float(m.group(1))
#             y = float(m.group(2))

#             amplitudes = []
#             while True:
#                 line = f.readline()
#                 if not line:
#                     break
#                 stripped = line.strip()
#                 if not stripped:
#                     continue
#                 # Stop at next position header or comment block
#                 if stripped.startswith("//") or stripped.startswith("/*"):
#                     break
#                 if _RE_POSITION.search(stripped):
#                     break

#                 # Parse comma-separated amplitude values
#                 try:
#                     vals = [float(v.strip()) for v in stripped.split(",") if v.strip()]
#                     amplitudes.extend(vals)
#                 except ValueError:
#                     continue

#             if not amplitudes:
#                 return None

#             return AScanData(
#                 x_pos=x, y_pos=y,
#                 amplitudes=amplitudes,
#                 header=header,
#             )

#     except Exception as e:
#         print(f"[ascan] Error reading at offset {offset}: {e}")
#         return None



def read_ascan(filepath: str, offset: int, header: AScanHeader, encoding: str = "utf-8") -> Optional[AScanData]:
    """Read a single A-scan from file at given byte offset. Uses binary seek for accuracy."""
    try:
        # Read a generous window from the byte offset (392 samples × ~8 chars each × 2 for utf16 ≈ 12KB)
        with open(filepath, "rb") as fb:
            fb.seek(offset)
            raw = fb.read(32768)

        text = raw.decode(encoding, errors="replace")
        lines = text.splitlines()

        # First line should be the position header
        x, y = 0.0, 0.0
        amplitudes = []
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

    except Exception as e:
        print(f"[ASCAN] Error reading at offset {offset}: {e}")
        return None


def find_nearest_position(
    index: AScanIndex,
    target_x: float,
    target_y: float,
) -> Optional[Tuple[float, float]]:
    """
    Find the nearest indexed A-scan position to the given target coordinates.
    Uses Euclidean distance. Returns (x, y) tuple or None if index is empty.
    """
    if not index.positions:
        return None

    best = None
    best_dist = float("inf")
    for (px, py) in index.positions:
        d = (px - target_x) ** 2 + (py - target_y) ** 2
        if d < best_dist:
            best_dist = d
            best = (px, py)
    return best


def get_ascan_for_cell(index, row_label, col_label):
    try:
        target_y = float(row_label)
    except (ValueError, TypeError):
        target_y = 0.0
    try:
        target_x = float(col_label)
    except (ValueError, TypeError):
        target_x = 0.0

    print(f"[ASCAN] find_nearest: target_x={target_x}, target_y={target_y}")
    pos = find_nearest_position(index, target_x, target_y)
    print(f"[ASCAN] nearest pos: {pos}")
    if pos is None:
        return None

    offset = index.positions.get(pos)
    print(f"[ASCAN] offset: {offset}, encoding: {index.encoding}")
    if offset is None:
        return None

    return read_ascan(index.filepath, offset, index.header, index.encoding)