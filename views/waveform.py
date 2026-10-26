"""Interactive A-scan waveform: an SVG with draggable front / back wall
cursors, a minimum-wall marker and a hover readout.

The SVG scales with its container (viewBox), so the cursor script converts
mouse positions from screen pixels to viewBox units.
"""

import json
import math

from core.ascan import AScanData, ns_to_depth_mm

W, H = 860, 360
PAD_L, PAD_R, PAD_T, PAD_B = 44, 14, 30, 34
PW, PH = W - PAD_L - PAD_R, H - PAD_T - PAD_B


def _axis(ascan: AScanData) -> tuple[float, float, float]:
    vel = ascan.header.velocity_mps
    times = ascan.time_axis_ns
    mm_min = ns_to_depth_mm(times[0], vel)
    mm_max = ns_to_depth_mm(times[-1], vel)
    return mm_min, mm_max, (mm_max - mm_min) if mm_max > mm_min else 1.0


def initial_cursors_mm(ascan: AScanData, reading_mm: float | None,
                       front_ns: float | None = None, back_ns: float | None = None) -> tuple[float, float]:
    """Saved cursor positions; otherwise the front wall at the strongest echo
    in the first quarter of the scan and the back wall one grid reading
    further, so the cursors start where the grid says the wall is."""
    vel = ascan.header.velocity_mps
    mm_min, mm_max, _ = _axis(ascan)
    if front_ns is not None and back_ns is not None:
        return ns_to_depth_mm(front_ns, vel), ns_to_depth_mm(back_ns, vel)
    amps = ascan.amplitudes
    times = ascan.time_axis_ns
    head = max(1, len(amps) // 4)
    i = max(range(head), key=lambda k: amps[k])
    front = ns_to_depth_mm(times[i], vel)
    back = front + reading_mm if reading_mm and reading_mm > 0 else mm_min + (mm_max - mm_min) * .65
    return front, min(max(back, mm_min), mm_max)


def _nice_step(span_mm: float) -> float:
    raw = span_mm / 8
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    return mag * min([1, 2, 2.5, 5, 10], key=lambda s: abs(s * mag - raw))


def svg(ascan: AScanData, uid: str, front_mm: float, back_mm: float) -> str:
    mm_min, mm_max, mm_range = _axis(ascan)
    vel = ascan.header.velocity_mps

    def x(mm):
        return PAD_L + (mm - mm_min) / mm_range * PW

    def y(amp):
        return PAD_T + PH - amp / 100.0 * PH

    pts = [(x(ns_to_depth_mm(t, vel)), y(a)) for t, a in zip(ascan.time_axis_ns, ascan.amplitudes, strict=False)]
    line = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
    area = f"M{PAD_L},{PAD_T + PH} " + " ".join(f"L{px:.1f},{py:.1f}" for px, py in pts) + \
        f" L{PAD_L + PW},{PAD_T + PH}Z"

    parts = []
    step = _nice_step(mm_range)
    v = math.ceil(mm_min / step) * step
    while v <= mm_max + step * 0.01:
        px = x(v)
        parts.append(f'<line x1="{px:.1f}" y1="{PAD_T}" x2="{px:.1f}" y2="{PAD_T + PH}" stroke="#f2f2f2"/>')
        label = f"{v:.1f}" if step < 1 else f"{v:.0f}"
        parts.append(f'<text x="{px:.1f}" y="{PAD_T + PH + 18}" text-anchor="middle" '
                     f'font-size="11" fill="#8a8a8a">{label}</text>')
        v += step
    for a in (0, 25, 50, 75, 100):
        py = y(a)
        parts.append(f'<line x1="{PAD_L}" y1="{py:.1f}" x2="{PAD_L + PW}" y2="{py:.1f}" stroke="#f2f2f2"/>')
        parts.append(f'<text x="{PAD_L - 8}" y="{py + 4:.1f}" text-anchor="end" font-size="11" '
                     f'fill="#8a8a8a">{a}</text>')
    parts.append(f'<text x="{PAD_L + PW}" y="{H - 2}" text-anchor="end" font-size="11" '
                 f'fill="#8a8a8a">Depth (mm)</text>')
    grid = "".join(parts)

    t_mm = abs(back_mm - front_mm)
    return (
        f'<svg id="svg-{uid}" class="wave" viewBox="0 0 {W} {H}" width="100%" role="img" '
        f'aria-label="A-scan waveform: amplitude against depth, with front and back wall cursors" '
        f'data-front-ns="{front_mm * 2e6 / vel:.2f}" data-back-ns="{back_mm * 2e6 / vel:.2f}" '
        f'data-thick-mm="{t_mm:.4f}">'
        f'{grid}'
        f'<line x1="{PAD_L}" y1="{PAD_T + PH}" x2="{PAD_L + PW}" y2="{PAD_T + PH}" stroke="#d6d6d6"/>'
        f'<line id="min-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + PH}" stroke="#b42318" '
        f'stroke-dasharray="3 3" opacity="0.7" visibility="hidden"/>'
        f'<text id="minl-{uid}" x="0" y="{PAD_T + 14}" font-size="11" fill="#b42318" visibility="hidden">Min</text>'
        f'<path d="{area}" fill="#1961ed" opacity="0.07"/>'
        f'<polyline points="{line}" fill="none" stroke="#1961ed" stroke-width="1.6" stroke-linejoin="round"/>'
        f'<line id="front-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + PH}" stroke="#16683a" '
        f'stroke-width="1.5" stroke-dasharray="5 3"/>'
        f'<text id="flbl-{uid}" x="0" y="{PAD_T - 8}" text-anchor="middle" font-size="11" '
        f'font-weight="600" fill="#16683a">Front</text>'
        f'<line id="back-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + PH}" stroke="#333333" '
        f'stroke-width="1.5"/>'
        f'<rect id="btag-{uid}" x="0" y="{PAD_T - 24}" width="72" height="20" rx="4" fill="#333333"/>'
        f'<text id="blbl-{uid}" x="0" y="{PAD_T - 10}" text-anchor="middle" font-size="12" '
        f'font-weight="600" fill="#ffffff"></text>'
        f'<line id="xh-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + PH}" stroke="#8a8a8a" '
        f'stroke-dasharray="3 3" visibility="hidden"/>'
        f'<circle id="xdot-{uid}" cx="0" cy="0" r="3" fill="#1961ed" visibility="hidden"/>'
        f'<text id="xtip-{uid}" x="0" y="0" font-size="11" fill="#333333" visibility="hidden"></text>'
        f'</svg>'
    )


def readout(uid: str) -> str:
    return (f'<div class="wave-readout">'
            f'<span>Front <b id="fval-{uid}">—</b> mm</span>'
            f'<span>Back <b id="bval-{uid}">—</b> mm</span>'
            f'<span>Thickness <b id="tval-{uid}">—</b> mm</span>'
            f'<span>Drag a cursor to measure again</span></div>')


def cursor_js(uid: str, ascan: AScanData, front_mm: float, back_mm: float,
              minimum_mm: float | None) -> str:
    mm_min, _, mm_range = _axis(ascan)
    cfg = {
        "U": uid, "W": W, "PL": PAD_L, "PW": PW, "PT": PAD_T, "PH": PH, "MN": mm_min, "MR": mm_range,
        "VL": ascan.header.velocity_mps, "MIN": minimum_mm or 0, "f": front_mm, "b": back_mm,
        "amps": [round(a, 1) for a in ascan.amplitudes],
    }
    return "(function(c){" + _JS + "})(" + json.dumps(cfg) + ");"


_JS = """
function init(n){
var U=c.U,svg=document.getElementById("svg-"+U);
if(!svg){if(n<50)setTimeout(function(){init(n+1);},100);return;}
var $=function(p){return document.getElementById(p+"-"+U);};
var fl=$("front"),bl=$("back"),ft=$("flbl"),bt=$("blbl"),tag=$("btag"),ml=$("min"),mt=$("minl"),
    xh=$("xh"),xd=$("xdot"),xt=$("xtip"),fv=$("fval"),bv=$("bval"),tv=$("tval");
var fM=c.f,bM=c.b,dr=null,N=c.amps.length;
function m2x(m){return c.PL+(m-c.MN)/c.MR*c.PW;}
function x2m(x){return c.MN+(x-c.PL)/c.PW*c.MR;}
function cl(x){return Math.max(c.PL,Math.min(c.PL+c.PW,x));}
function vx(e){var r=svg.getBoundingClientRect();return (e.clientX-r.left)*c.W/r.width;}
function tol(){var r=svg.getBoundingClientRect();return 10*c.W/r.width;}
function mm2ns(m){return m*2e6/c.VL;}
function ampAt(m){var fi=(m-c.MN)/c.MR*(N-1),i0=Math.floor(fi),i1=Math.min(i0+1,N-1);
  if(i0<0)return c.amps[0];if(i0>=N-1)return c.amps[N-1];var f=fi-i0;return c.amps[i0]*(1-f)+c.amps[i1]*f;}
function set(el,k,v){el.setAttribute(k,v);}
function upd(){
  var fx=m2x(fM),bx=m2x(bM),th=Math.abs(bM-fM);
  set(fl,"x1",fx);set(fl,"x2",fx);set(ft,"x",fx);
  set(bl,"x1",bx);set(bl,"x2",bx);set(bt,"x",bx);set(tag,"x",bx-36);
  bt.textContent=th.toFixed(2)+" mm";
  if(c.MIN>0){var mx=m2x(Math.min(fM,bM)+c.MIN);
    if(mx>=c.PL&&mx<=c.PL+c.PW){set(ml,"x1",mx);set(ml,"x2",mx);set(mt,"x",mx+4);
      mt.textContent="Threshold "+c.MIN;set(ml,"visibility","visible");set(mt,"visibility","visible");}
    else{set(ml,"visibility","hidden");set(mt,"visibility","hidden");}}
  if(fv){fv.textContent=fM.toFixed(2);bv.textContent=bM.toFixed(2);tv.textContent=th.toFixed(3);}
  svg.dataset.frontNs=mm2ns(fM).toFixed(2);svg.dataset.backNs=mm2ns(bM).toFixed(2);
  svg.dataset.thickMm=th.toFixed(4);
}
function hide(){[xh,xd,xt].forEach(function(e){set(e,"visibility","hidden");});}
upd();
svg.addEventListener("mousemove",function(e){
  if(dr)return;var mx=vx(e);
  if(mx<c.PL||mx>c.PL+c.PW){hide();return;}
  var m=x2m(mx),a=ampAt(m),ay=c.PT+c.PH-a/100*c.PH;
  set(xh,"x1",mx);set(xh,"x2",mx);set(xd,"cx",mx);set(xd,"cy",ay);
  xt.textContent=m.toFixed(2)+" mm  "+a.toFixed(0)+"%";
  set(xt,"x",mx+8>c.PL+c.PW-110?mx-110:mx+8);set(xt,"y",Math.max(c.PT+12,ay-8));
  [xh,xd,xt].forEach(function(e){set(e,"visibility","visible");});
});
svg.addEventListener("mouseleave",hide);
svg.addEventListener("mousedown",function(e){
  var mx=vx(e),t=tol();
  if(Math.abs(mx-m2x(fM))<t)dr="f";else if(Math.abs(mx-m2x(bM))<t)dr="b";
  else{var m=x2m(cl(mx));if(Math.abs(m-fM)<Math.abs(m-bM)){fM=m;dr="f";}else{bM=m;dr="b";}upd();}
  hide();e.preventDefault();
});
if(window._ascanMove){document.removeEventListener("mousemove",window._ascanMove);
  document.removeEventListener("mouseup",window._ascanUp);}
window._ascanMove=function(e){if(!dr||!document.body.contains(svg))return;
  var m=x2m(cl(vx(e)));if(dr==="f")fM=m;else bM=m;upd();};
window._ascanUp=function(){dr=null;};
document.addEventListener("mousemove",window._ascanMove);
document.addEventListener("mouseup",window._ascanUp);
}
init(0);
"""

READ_CURSORS_JS = (
    '(function(){{var s=document.getElementById("svg-{uid}");'
    'if(!s||!s.dataset.frontNs)return null;'
    'return{{front:parseFloat(s.dataset.frontNs),back:parseFloat(s.dataset.backNs),'
    'thickness:parseFloat(s.dataset.thickMm)}};}})()'
)
