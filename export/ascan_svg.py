"""Standalone A-scan SVGs (one file per below-minimum cell) for reports."""

import os
from collections.abc import Mapping, Sequence
from html import escape

from core.ascan import AScanData, AScanIndex, get_ascan_for_cell, ns_to_depth_mm
from core.cleanliness import CellKey, CellLocation
from core.paths import safe_filename


def export_svgs_to_folder(nominal_mm: float, cells: Sequence[CellLocation], index: AScanIndex,
                          reviews: Mapping[CellKey, dict], folder: str) -> tuple[int, int]:
    """Write one SVG per cell's A-scan into ``folder``. Returns (written, total)."""
    written = 0
    used: set[str] = set()
    for cell in cells:
        ascan = get_ascan_for_cell(index, cell.row_pos, cell.col_pos)
        if ascan is None:
            continue
        svg = standalone_svg(ascan, cell, nominal_mm, reviews.get((cell.row_idx, cell.col_idx)))
        base = safe_filename(f"ascan_{cell.row_pos}_{cell.col_pos}", default="ascan")
        name, n = base, 1
        while name in used:  # labels can collide after sanitising
            n += 1
            name = f"{base}_{n}"
        used.add(name)
        with open(os.path.join(folder, name + ".svg"), "w", encoding="utf-8") as f:
            f.write(svg)
        written += 1
    return written, len(cells)


def standalone_svg(ascan: AScanData, cell: CellLocation, nominal_mm: float,
                   review: dict | None = None) -> str:
    """An A-scan with a title line (and the saved cursors of its review)."""
    vel = ascan.header.velocity_mps
    amps = ascan.amplitudes
    times = ascan.time_axis_ns

    W, H = 700, 340
    PAD_L, PAD_R, PAD_T, PAD_B = 55, 20, 45, 35
    pw = W - PAD_L - PAD_R
    ph = H - PAD_T - PAD_B

    mm_min = ns_to_depth_mm(times[0], vel)
    mm_max = ns_to_depth_mm(times[-1], vel)
    mm_range = mm_max - mm_min if mm_max > mm_min else 1

    def _x(mm_v):
        return PAD_L + (mm_v - mm_min) / mm_range * pw

    pts = " ".join(
        f"{_x(ns_to_depth_mm(t, vel)):.1f},{PAD_T + ph - (a / 100.0 * ph):.1f}"
        for t, a in zip(times, amps, strict=False))

    ticks = ""
    for i in range(7):
        mm_v = mm_min + i * mm_range / 6
        x = PAD_L + i * pw / 6
        ticks += f'<line x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{PAD_T + ph}" stroke="#ebebeb" stroke-width="0.5"/>'
        ticks += f'<text x="{x:.1f}" y="{H - 5}" text-anchor="middle" fill="#8a8a8a" font-size="11">{mm_v:.1f}</text>'
    for a in [0, 25, 50, 75, 100]:
        y = PAD_T + ph - (a / 100.0 * ph)
        ticks += f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{PAD_L + pw}" y2="{y:.1f}" stroke="#ebebeb" stroke-width="0.5"/>'
        ticks += f'<text x="{PAD_L - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#8a8a8a" font-size="11">{a}</text>'

    title = f"Cell ({cell.row_pos}, {cell.col_pos})  |  Value: {cell.value:.3f} mm  |  Nominal: {nominal_mm:.1f} mm"
    cursors = ""
    if review:
        title += "  |  " + ("REAL" if review["is_real"] else "NOT REAL")
        th = review.get("calc_thickness_mm")
        if th:
            title += f": {th:.3f} mm"
        for key, colour in (("front_ns", "#16683a"), ("back_ns", "#b42318")):
            if review.get(key) is not None:
                x = min(max(_x(ns_to_depth_mm(review[key], vel)), PAD_L), PAD_L + pw)
                cursors += (f'<line x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{PAD_T + ph}" '
                            f'stroke="{colour}" stroke-width="2" stroke-dasharray="6,3"/>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'style="background:#fff;font-family:sans-serif">'
        f'<rect width="{W}" height="{H}" fill="#fff"/>'
        f'<text x="{W / 2}" y="18" text-anchor="middle" fill="#333333" font-size="13" font-weight="600">{escape(title)}</text>'
        f'{ticks}'
        f'<rect x="{PAD_L}" y="{PAD_T}" width="{pw}" height="{ph}" fill="none" stroke="#d6d6d6" stroke-width="1"/>'
        f'<polyline points="{pts}" fill="none" stroke="#1961ed" stroke-width="1.5" stroke-linejoin="round"/>'
        f'{cursors}'
        f'<text x="{W / 2}" y="{H}" text-anchor="middle" fill="#6b6b6b" font-size="12">Depth (mm)</text>'
        f'<text x="12" y="{H / 2}" text-anchor="middle" fill="#6b6b6b" font-size="12" '
        f'transform="rotate(-90,12,{H / 2})">Amplitude (%)</text>'
        f'</svg>'
    )
