"""The sample session: the bundled sample grids, a threshold on one of them
and a matching A-scan file, so every feature can be tried (and the tour
run) without one's own data."""

import math
from pathlib import Path

from core import GridFile
from core.paths import get_data_dir
from services import files as file_service
from services import presets as preset_service
from services import sessions as session_service

NAME = "Sample session"
MODEL = "MR-6"
SAMPLES = Path(__file__).resolve().parent.parent / "samples"
# (stored name, bundled file, threshold in mm or None)
FILES = [("Joint12_BR.csv", "sample_BR_issues.csv", 12.65),
         ("Joint12_CK.csv", "sample_CK.csv", None),
         ("Joint12_MT.csv", "sample_MT.csv", None)]


def find() -> str | None:
    """The sample session's id, if there is one."""
    return next((r.id for r in session_service.list_sessions() if r.name == NAME), None)


def open_or_create() -> str:
    return find() or create()


def create() -> str:
    presets = preset_service.load()
    sid = session_service.create(NAME, MODEL)
    for stored, bundled, threshold in FILES:
        preview = file_service.preview_upload(stored, (SAMPLES / bundled).read_bytes())
        fa = file_service.add_preview(sid, preview, MODEL, presets)
        if threshold:
            file_service.set_minimum([fa], threshold)
            if preview.grid is not None:
                path = get_data_dir() / "samples" / f"{Path(stored).stem}_ascan.txt"
                file_service.set_ascan_path(fa, write_ascan(preview.grid, path))
    return sid


def write_ascan(grid: GridFile, path: Path) -> str:
    """A synthetic A-scan file with one waveform per grid cell: a front-wall
    echo near the start and a back-wall echo one cell value deeper."""
    vel, n, width_ns = 5920.0, 300, 6000.0
    lines = ["// NDT Inspector sample A-scan", f"Velocity {vel:g} m/s", "Sample Rate 50,000,000 Hz",
             "Gate Start 0 ns", f"Gate Width {width_ns:g} ns", f"Number of samples {n}"]
    for r, row in enumerate(grid.grid_data):
        for c, v in enumerate(row):
            lines.append(f"X Position = {grid.col_labels[c]}, Y Position = {grid.row_labels[r]}")
            th = v if isinstance(v, float) and 0 < v < 100 else 12.7
            amps = []
            for i in range(n):
                d = width_ns * i / (n - 1) * vel / 2e6
                a = 2 + 90 * math.exp(-((d - 0.6) / 0.3) ** 2) + 70 * math.exp(-((d - 0.6 - th) / 0.3) ** 2)
                amps.append(min(a, 100.0))
            for k in range(0, n, 20):
                lines.append(", ".join(f"{a:.1f}" for a in amps[k:k + 20]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return str(path)
