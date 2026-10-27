"""Small SVG charts for the file inspector (drawn on the server)."""

import html
import math

from services.inspect import Profile

W, H = 900, 220
PAD_L, PAD_R, PAD_T, PAD_B = 48, 16, 14, 30


def _ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    step = mag * min([1, 2, 2.5, 5, 10], key=lambda s: abs(s * mag - raw))
    v = math.ceil(lo / step) * step
    out = []
    while v <= hi + step * 1e-6:
        out.append(round(v, 10))
        v += step
    return out


def _fmt(v: float) -> str:
    if v == int(v):
        return f"{v:.0f}"
    return f"{v:.0f}" if abs(v) >= 100 else f"{v:.1f}" if abs(v) >= 10 else f"{v:.2f}"


def _x_ticks(ticks: list[float], x, label_room: float = 90) -> list[float]:
    """Ticks that leave room for the axis title at the right end."""
    return [t for t in ticks if x(t) < W - PAD_R - label_room]


def _ref_line(y: float, label: str, colour: str, dash: str = "4 3") -> str:
    return (f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{W - PAD_R}" y2="{y:.1f}" stroke="{colour}" '
            f'stroke-dasharray="{dash}"/><text x="{W - PAD_R - 4}" y="{y - 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="{colour}">{html.escape(label)}</text>')


def profile_svg(p: Profile, nominal_mm: float, threshold_mm: float, context: Profile | None = None) -> str:
    """Reading along the joint with nominal and threshold. ``p`` is either
    the thinnest-and-mean around the joint or a single angle; ``context``
    (the thinnest around the joint) is drawn faintly behind a single angle."""
    pts = [(x, lo, me) for x, lo, me in zip(p.positions, p.mins, p.means, strict=True) if lo is not None]
    if not pts:
        return '<div class="muted">No readings to draw.</div>'
    ctx = [(x, lo) for x, lo in zip(context.positions, context.mins, strict=True)
           if lo is not None] if context else []
    xs = [x for x, _, _ in pts]
    vals = [lo for _, lo, _ in pts] + [lo for _, lo in ctx] +         ([] if context else [me for _, _, me in pts if me is not None])
    refs = [v for v in (nominal_mm, threshold_mm) if v and v > 0]
    y_lo, y_hi = min(vals + refs), max(vals + refs)
    pad = (y_hi - y_lo) * 0.08 or 0.5
    y_lo, y_hi = y_lo - pad, y_hi + pad
    x_lo, x_hi = min(xs), max(xs) if max(xs) > min(xs) else min(xs) + 1
    pw, ph = W - PAD_L - PAD_R, H - PAD_T - PAD_B

    def X(v):
        return PAD_L + (v - x_lo) / (x_hi - x_lo) * pw

    def Y(v):
        return PAD_T + ph - (v - y_lo) / (y_hi - y_lo) * ph

    out = [f'<svg class="chart" viewBox="0 0 {W} {H}" width="100%" role="img" '
           f'aria-label="Thinnest and mean wall reading along the joint">']
    for t in _ticks(y_lo, y_hi, 4):
        out.append(f'<line x1="{PAD_L}" y1="{Y(t):.1f}" x2="{W - PAD_R}" y2="{Y(t):.1f}" stroke="#f2f2f2"/>'
                   f'<text x="{PAD_L - 6}" y="{Y(t) + 4:.1f}" text-anchor="end" font-size="11" '
                   f'fill="#8a8a8a">{_fmt(t)}</text>')
    for t in _x_ticks(_ticks(x_lo, x_hi, 8), X):
        out.append(f'<text x="{X(t):.1f}" y="{H - 10}" text-anchor="middle" font-size="11" '
                   f'fill="#8a8a8a">{_fmt(t)}</text>')
    out.append(f'<text x="{W - PAD_R}" y="{H - 10}" text-anchor="end" font-size="11" fill="#8a8a8a">'
               f'{"Position (mm)" if p.numeric_positions else "Row"}</text>')
    if nominal_mm > 0:
        out.append(_ref_line(Y(nominal_mm), f"Nominal {nominal_mm:.2f}", "#8a8a8a"))
    if threshold_mm > 0:
        out.append(_ref_line(Y(threshold_mm), f"Threshold {threshold_mm:g}", "#b42318"))
    if ctx:
        line = " ".join(f"{X(x):.1f},{Y(lo):.1f}" for x, lo in ctx)
        out.append(f'<polyline points="{line}" fill="none" stroke="#d6d6d6" stroke-width="1.4"/>')
    else:
        means = " ".join(f"{X(x):.1f},{Y(me):.1f}" for x, _, me in pts if me is not None)
        out.append(f'<polyline points="{means}" fill="none" stroke="#9bb7f5" stroke-width="1.4"/>')
    mins = " ".join(f"{X(x):.1f},{Y(lo):.1f}" for x, lo, _ in pts)
    out.append(f'<polyline points="{mins}" fill="none" stroke="#1961ed" stroke-width="1.6" '
               f'stroke-linejoin="round"/>')
    if threshold_mm > 0:
        for x, lo, _ in pts:
            if lo < threshold_mm:
                out.append(f'<circle cx="{X(x):.1f}" cy="{Y(lo):.1f}" r="2.5" fill="#d92d20"/>')
    out.append("</svg>")
    return "".join(out)
