"""The wall-profile chart of the file inspector.

Drawn on the server as SVG; a small script adds the hover readout and lets
the line morph to another angle (only its path data changes, so the browser
animates it).
"""

import html
import json
import math

from services.inspect import Profile

W, H = 900, 240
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


def y_range(p: Profile, nominal_mm: float, threshold_mm: float) -> tuple[float, float]:
    """A fixed value range for every angle of a file, so lines can morph."""
    vals = [v for v in p.mins + p.maxs if v is not None]
    vals += [v for v in (nominal_mm, threshold_mm) if v and v > 0]
    if not vals:
        return 0.0, 1.0
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 0.5
    return lo - pad, hi + pad


class _Frame:
    def __init__(self, p: Profile, yr: tuple[float, float]):
        self.x_lo = min(p.positions)
        self.x_hi = max(p.positions) if max(p.positions) > self.x_lo else self.x_lo + 1
        self.y_lo, self.y_hi = yr
        self.pw, self.ph = W - PAD_L - PAD_R, H - PAD_T - PAD_B

    def x(self, v: float) -> float:
        return PAD_L + (v - self.x_lo) / (self.x_hi - self.x_lo) * self.pw

    def y(self, v: float) -> float:
        return PAD_T + self.ph - (v - self.y_lo) / (self.y_hi - self.y_lo) * self.ph


def _path(fr: _Frame, xs: list[float], vals: list[float | None]) -> str:
    """One point per position (gaps carry the previous value), so every
    angle has the same number of points and the line can morph."""
    last = next((v for v in vals if v is not None), fr.y_lo)
    out = []
    for i, (x, v) in enumerate(zip(xs, vals, strict=True)):
        last = v if v is not None else last
        out.append(f"{'M' if i == 0 else 'L'}{fr.x(x):.1f},{fr.y(last):.1f}")
    return "".join(out)


def series(p: Profile, threshold_mm: float, yr: tuple[float, float], context: Profile | None,
           col_labels: list[str], nominal_mm: float) -> dict:
    """What changes between angles: line paths, low points, hover data."""
    fr = _Frame(p, yr)
    single = context is not None
    second = context.mins if context else p.means
    low = ""
    if threshold_mm > 0:
        low = "".join(f'<circle cx="{fr.x(x):.1f}" cy="{fr.y(v):.1f}" r="2.6" fill="#d92d20"/>'
                      for x, v in zip(p.positions, p.mins, strict=True) if v is not None and v < threshold_mm)
    pts = []
    for i, (x, v) in enumerate(zip(p.positions, p.mins, strict=True)):
        mean = p.means[i]
        col = p.min_cols[i] if i < len(p.min_cols) else None
        angle = col_labels[col] if col is not None and col < len(col_labels) else ""
        pts.append([round(fr.x(x), 1), None if v is None else round(fr.y(v), 1), _fmt(x),
                    None if v is None else round(v, 3), angle,
                    None if v is None or nominal_mm <= 0 else round(v / nominal_mm * 100),
                    None if single or mean is None else round(mean, 2)])
    return {"main": _path(fr, p.positions, p.mins), "second": _path(fr, p.positions, second),
            "low": low, "pts": pts, "single": single}


def profile_svg(uid: str, p: Profile, nominal_mm: float, threshold_mm: float,
                yr: tuple[float, float], data: dict) -> str:
    """The chart frame plus the lines in ``data`` (see ``series``)."""
    if not any(v is not None for v in p.mins):
        return '<div class="muted">No readings to draw.</div>'
    fr = _Frame(p, yr)
    out = [f'<svg id="pc-{uid}" class="chart" viewBox="0 0 {W} {H}" width="100%" role="img" '
           f'aria-label="Wall reading along the joint">']
    for t in _ticks(fr.y_lo, fr.y_hi, 4):
        out.append(f'<line x1="{PAD_L}" y1="{fr.y(t):.1f}" x2="{W - PAD_R}" y2="{fr.y(t):.1f}" stroke="#f2f2f2"/>'
                   f'<text x="{PAD_L - 6}" y="{fr.y(t) + 4:.1f}" text-anchor="end" font-size="11" '
                   f'fill="#8a8a8a">{_fmt(t)}</text>')
    for t in _x_ticks(_ticks(fr.x_lo, fr.x_hi, 8), fr.x):
        out.append(f'<text x="{fr.x(t):.1f}" y="{H - 10}" text-anchor="middle" font-size="11" '
                   f'fill="#8a8a8a">{_fmt(t)}</text>')
    out.append(f'<text x="{W - PAD_R}" y="{H - 10}" text-anchor="end" font-size="11" fill="#8a8a8a">'
               f'{"Position (mm)" if p.numeric_positions else "Row"}</text>')
    for ref, label, colour in ((nominal_mm, f"Nominal {nominal_mm:.2f}", "#8a8a8a"),
                               (threshold_mm, f"Threshold {threshold_mm:g}", "#b42318")):
        if ref and ref > 0:
            y = fr.y(ref)
            out.append(f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{W - PAD_R}" y2="{y:.1f}" stroke="{colour}" '
                       f'stroke-dasharray="4 3"/><text x="{W - PAD_R - 4}" y="{y - 4:.1f}" text-anchor="end" '
                       f'font-size="11" fill="{colour}">{html.escape(label)}</text>')
    second_colour = "#d6d6d6" if data["single"] else "#9bb7f5"
    out.append(f'<path id="pc2-{uid}" class="pline" d="{data["second"]}" fill="none" stroke="{second_colour}" '
               f'stroke-width="1.4"/>')
    out.append(f'<path id="pc1-{uid}" class="pline" d="{data["main"]}" fill="none" stroke="#1961ed" '
               f'stroke-width="1.7" stroke-linejoin="round"/>')
    out.append(f'<g id="pcl-{uid}">{data["low"]}</g>')
    # Hover readout
    out.append(f'<line id="pcx-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + fr.ph}" stroke="#8a8a8a" '
               f'stroke-dasharray="3 3" visibility="hidden"/>'
               f'<circle id="pcd-{uid}" r="4" fill="#1961ed" stroke="#fff" stroke-width="1.5" visibility="hidden"/>'
               f'<g id="pct-{uid}" visibility="hidden"><rect rx="6" fill="#333333" opacity="0.94"/>'
               f'<text font-size="12" font-weight="600" fill="#ffffff"></text>'
               f'<text font-size="11" fill="#e3e3e3"></text></g>'
               f'<rect id="pch-{uid}" x="{PAD_L}" y="{PAD_T}" width="{fr.pw}" height="{fr.ph}" fill="transparent"/>')
    out.append("</svg>")
    return "".join(out)


def profile_js(uid: str, data: dict) -> str:
    """Hover readout for the chart (call again with new data to morph)."""
    payload = json.dumps({"pts": data["pts"], "main": data["main"], "second": data["second"],
                          "low": data["low"], "single": data["single"]})
    return "(function(d){" + _JS.replace("__UID__", uid) + "})(" + payload + ");"


_JS = """
var U="__UID__",svg=document.getElementById("pc-"+U);
if(!svg){return;}
var $=function(p){return document.getElementById(p+"-"+U);};
$("pc1").setAttribute("d",d.main);$("pc2").setAttribute("d",d.second);$("pcl").innerHTML=d.low;
svg._pts=d.pts;svg._single=d.single;
if(svg._ready){return;}
svg._ready=true;
var hit=$("pch"),cx=$("pcx"),dot=$("pcd"),tip=$("pct"),box=tip.querySelector("rect"),
    t1=tip.querySelectorAll("text")[0],t2=tip.querySelectorAll("text")[1];
function hide(){[cx,dot,tip].forEach(function(e){e.setAttribute("visibility","hidden");});}
hit.addEventListener("mousemove",function(e){
  var r=svg.getBoundingClientRect(),vx=(e.clientX-r.left)*900/r.width,pts=svg._pts,best=null,bd=1e9;
  for(var i=0;i<pts.length;i++){var dd=Math.abs(pts[i][0]-vx);if(dd<bd&&pts[i][1]!==null){bd=dd;best=pts[i];}}
  if(!best){hide();return;}
  cx.setAttribute("x1",best[0]);cx.setAttribute("x2",best[0]);
  dot.setAttribute("cx",best[0]);dot.setAttribute("cy",best[1]);
  t1.textContent="Position "+best[2]+" mm"+(best[4]!==""?"  ·  Angle "+best[4]+"°":"");
  t2.textContent=best[3].toFixed(2)+" mm"+(best[5]!==null?"  ·  "+best[5]+"% of nominal":"")+
    (best[6]!==null?"  ·  mean "+best[6].toFixed(2)+" mm":"");
  [cx,dot,tip].forEach(function(e){e.setAttribute("visibility","visible");});
  var w=Math.max(t1.getComputedTextLength(),t2.getComputedTextLength())+20,h=40;
  var tx=best[0]+12;if(tx+w>890){tx=best[0]-12-w;}
  var ty=Math.max(4,Math.min(best[1]-h-8,240-30-h));
  box.setAttribute("x",tx);box.setAttribute("y",ty);box.setAttribute("width",w);box.setAttribute("height",h);
  t1.setAttribute("x",tx+10);t1.setAttribute("y",ty+16);t2.setAttribute("x",tx+10);t2.setAttribute("y",ty+32);
});
hit.addEventListener("mouseleave",hide);
"""
