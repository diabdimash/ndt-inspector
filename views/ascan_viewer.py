"""
A-scan viewer — interactive waveform modal with draggable cursors.

Features:
  - Amplitude vs depth (mm) plot with draggable front/back wall cursors
  - Live thickness readout in mm
  - Prev/Next navigation arrows flanking the graph
  - Save individual PNG, batch export all A-scans as SVG
  - Mark cells as Real / Not Real with persistence (and clear a review)
"""

import asyncio
import html
import inspect
import logging
import math
import os
import uuid

from nicegui import ui

from core.ascan import (
    AScanData,
    AScanLookupError,
    find_ascan_for_cell,
    get_ascan_for_cell,
    ns_to_depth_mm,
)
from core.storage import delete_cell_review, get_cell_reviews, upsert_cell_review
from ui_common import new_dialog, notify, safe_filename

log = logging.getLogger(__name__)


# ── SVG builder ─────────────────────────────────────────────────────────────

_ns_to_mm = ns_to_depth_mm


def _initial_cursors_ns(ascan: AScanData, front_ns=None, back_ns=None):
    """Saved cursor positions, or defaults at 30% / 65% of the time window."""
    times = ascan.time_axis_ns
    t_min, t_max = times[0], times[-1]
    t_range = t_max - t_min if t_max > t_min else 1
    if front_ns is None:
        front_ns = t_min + t_range * 0.3
    if back_ns is None:
        back_ns = t_min + t_range * 0.65
    return front_ns, back_ns


def _build_svg_html(ascan: AScanData, uid: str, init_front_ns=None, init_back_ns=None) -> str:
    """Build SVG waveform — no border card, detailed axes, interactive crosshair."""
    amps = ascan.amplitudes
    times = ascan.time_axis_ns
    n = len(amps)
    vel = ascan.header.velocity_mps

    W, H = 650, 275
    PAD_L, PAD_R, PAD_T, PAD_B = 48, 12, 12, 40
    pw = W - PAD_L - PAD_R
    ph = H - PAD_T - PAD_B

    t_min, t_max = times[0], times[-1]
    mm_min = _ns_to_mm(t_min, vel)
    mm_max = _ns_to_mm(t_max, vel)
    mm_range = mm_max - mm_min if mm_max > mm_min else 1

    # Polyline points
    pts = []
    for i in range(n):
        mm_val = _ns_to_mm(times[i], vel)
        x = PAD_L + (mm_val - mm_min) / mm_range * pw
        y = PAD_T + ph - (amps[i] / 100.0 * ph)
        pts.append(f"{x:.1f},{y:.1f}")
    polyline_str = " ".join(pts)

    # ── Detailed tick marks ──────────────────────────────────
    tick_svg = ""
    raw_step = mm_range / 8
    mag = 10 ** math.floor(math.log10(raw_step)) if raw_step > 0 else 1
    nice_steps = [1, 2, 2.5, 5, 10]
    x_step = mag * min(nice_steps, key=lambda s: abs(s * mag - raw_step))
    if x_step <= 0:
        x_step = mm_range / 6

    # Major + minor X ticks
    first_major = math.ceil(mm_min / x_step) * x_step
    mm_v = first_major
    while mm_v <= mm_max + x_step * 0.01:
        x = PAD_L + (mm_v - mm_min) / mm_range * pw
        if PAD_L <= x <= PAD_L + pw:
            # Major grid line
            tick_svg += (
                f'<line x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{PAD_T + ph}"'
                f' stroke="#e8ecf0" stroke-width="0.5"/>'
            )
            # Tick mark
            tick_svg += (
                f'<line x1="{x:.1f}" y1="{PAD_T + ph}" x2="{x:.1f}" y2="{PAD_T + ph + 4}"'
                f' stroke="#94a3b8" stroke-width="1"/>'
            )
            # Label
            label = f"{mm_v:.1f}" if x_step < 1 else f"{mm_v:.0f}"
            tick_svg += (
                f'<text x="{x:.1f}" y="{PAD_T + ph + 16}" text-anchor="middle"'
                f' fill="#475569" font-size="10" font-family="system-ui,sans-serif">{label}</text>'
            )
        # Minor ticks (half-step)
        mx = mm_v + x_step / 2
        if mx <= mm_max:
            mxp = PAD_L + (mx - mm_min) / mm_range * pw
            if PAD_L <= mxp <= PAD_L + pw:
                tick_svg += (
                    f'<line x1="{mxp:.1f}" y1="{PAD_T + ph}" x2="{mxp:.1f}" y2="{PAD_T + ph + 2.5}"'
                    f' stroke="#cbd5e1" stroke-width="0.5"/>'
                )
        mm_v += x_step

    # Y axis — 0 to 100 amplitude with ticks every 10, labels every 25
    for a in range(0, 101, 5):
        y = PAD_T + ph - (a / 100.0 * ph)
        if a % 25 == 0:
            # Major: grid line + label
            tick_svg += (
                f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{PAD_L + pw}" y2="{y:.1f}"'
                f' stroke="#e8ecf0" stroke-width="0.5"/>'
            )
            tick_svg += (
                f'<line x1="{PAD_L - 4}" y1="{y:.1f}" x2="{PAD_L}" y2="{y:.1f}"'
                f' stroke="#94a3b8" stroke-width="1"/>'
            )
            tick_svg += (
                f'<text x="{PAD_L - 7}" y="{y + 3.5:.1f}" text-anchor="end"'
                f' fill="#475569" font-size="10" font-family="system-ui,sans-serif">{a}</text>'
            )
        elif a % 10 == 0:
            # Medium: shorter tick, no label
            tick_svg += (
                f'<line x1="{PAD_L - 3}" y1="{y:.1f}" x2="{PAD_L}" y2="{y:.1f}"'
                f' stroke="#cbd5e1" stroke-width="0.5"/>'
            )
            tick_svg += (
                f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{PAD_L + pw}" y2="{y:.1f}"'
                f' stroke="#f1f5f9" stroke-width="0.3"/>'
            )
        else:
            # Minor: tiny tick only
            tick_svg += (
                f'<line x1="{PAD_L - 2}" y1="{y:.1f}" x2="{PAD_L}" y2="{y:.1f}"'
                f' stroke="#e2e8f0" stroke-width="0.5"/>'
            )

    # Axis titles
    tick_svg += (
        f'<text x="{PAD_L + pw / 2}" y="{H - 1}" text-anchor="middle"'
        f' fill="#94a3b8" font-size="10.5" font-family="system-ui,sans-serif">Depth (mm)</text>'
    )
    tick_svg += (
        f'<text x="9" y="{PAD_T + ph / 2}" text-anchor="middle"'
        f' fill="#94a3b8" font-size="10.5" font-family="system-ui,sans-serif"'
        f' transform="rotate(-90,9,{PAD_T + ph / 2})">Amplitude %</text>'
    )

    # Interactive crosshair elements (hidden until hover)
    crosshair_svg = (
        f'<line id="xh-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + ph}"'
        f' stroke="#94a3b8" stroke-width="0.5" stroke-dasharray="3,3" visibility="hidden"/>'
        f'<line id="xv-{uid}" x1="{PAD_L}" y1="0" x2="{PAD_L + pw}" y2="0"'
        f' stroke="#94a3b8" stroke-width="0.5" stroke-dasharray="3,3" visibility="hidden"/>'
        f'<circle id="xdot-{uid}" cx="0" cy="0" r="3" fill="#3b82f6" visibility="hidden"/>'
        f'<rect id="xtip-bg-{uid}" x="0" y="0" width="0" height="15" rx="3"'
        f' fill="rgba(30,41,59,.85)" visibility="hidden"/>'
        f'<text id="xtip-{uid}" x="0" y="0" fill="#fff" font-size="9.5"'
        f' font-family="system-ui,sans-serif" visibility="hidden"></text>'
    )

    # Readout — simple inline text, no card
    readout = (
        f'<div id="readout-{uid}" style="display:flex;gap:18px;align-items:center;'
        f'margin-top:8px;padding:0 2px;font-size:.87rem;font-family:system-ui,sans-serif;'
        f'color:#475569;flex-wrap:wrap">'
        f'<span><b style="color:#16a34a">Front:</b> '
        f'<span id="fval-{uid}">\u2014</span> mm</span>'
        f'<span><b style="color:#dc2626">Back:</b> '
        f'<span id="bval-{uid}">\u2014</span> mm</span>'
        f'<span style="color:#cbd5e1">|</span>'
        f'<span><b style="color:#1e40af">Thickness:</b> '
        f'<span id="tval-{uid}" style="font-weight:700;color:#1e40af">\u2014</span> mm</span>'
        f'</div>'
    )

    # Cursor values are on the <svg> from the start, so saving a review
    # before the cursor script has run still records the real positions.
    f_ns, b_ns = _initial_cursors_ns(ascan, init_front_ns, init_back_ns)
    thick = abs(_ns_to_mm(b_ns, vel) - _ns_to_mm(f_ns, vel))
    data_attrs = (f'data-front-ns="{f_ns:.2f}" data-back-ns="{b_ns:.2f}" '
                  f'data-thick-mm="{thick:.4f}"')

    return (
        f'<div id="ascan-wrap-{uid}" style="user-select:none">'
        f'<svg width="{W}" height="{H}" style="background:transparent;'
        f'cursor:crosshair;display:block" id="svg-{uid}" {data_attrs}>'
        f'{tick_svg}'
        # Plot area border — just L and bottom axis lines
        f'<line x1="{PAD_L}" y1="{PAD_T}" x2="{PAD_L}" y2="{PAD_T + ph}"'
        f' stroke="#94a3b8" stroke-width="1"/>'
        f'<line x1="{PAD_L}" y1="{PAD_T + ph}" x2="{PAD_L + pw}" y2="{PAD_T + ph}"'
        f' stroke="#94a3b8" stroke-width="1"/>'
        # Waveform
        f'<polyline points="{polyline_str}"'
        f' fill="none" stroke="#3b82f6" stroke-width="1.5" stroke-linejoin="round"/>'
        # Cursors
        f'<line id="front-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + ph}"'
        f' stroke="#16a34a" stroke-width="2" stroke-dasharray="6,3" style="cursor:ew-resize"/>'
        f'<text id="flbl-{uid}" x="0" y="{PAD_T - 3}" text-anchor="middle"'
        f' fill="#16a34a" font-size="10" font-weight="600" font-family="system-ui,sans-serif">Front</text>'
        f'<line id="back-{uid}" x1="0" y1="{PAD_T}" x2="0" y2="{PAD_T + ph}"'
        f' stroke="#dc2626" stroke-width="2" stroke-dasharray="6,3" style="cursor:ew-resize"/>'
        f'<text id="blbl-{uid}" x="0" y="{PAD_T - 3}" text-anchor="middle"'
        f' fill="#dc2626" font-size="10" font-weight="600" font-family="system-ui,sans-serif">Back</text>'
        # Crosshair overlay
        f'{crosshair_svg}'
        f'</svg>'
        f'{readout}'
        f'</div>'
    )


# ── Cursor JS ───────────────────────────────────────────────────────────────

def _build_cursor_js(uid: str, ascan: AScanData, init_front_ns, init_back_ns) -> str:
    """JS for interactive cursors + crosshair hover — works in mm coordinates."""
    W, H = 650, 275
    PAD_L = 48
    PAD_R = 12
    PAD_T = 12
    PAD_B = 40
    pw = W - PAD_L - PAD_R
    ph = H - PAD_T - PAD_B
    vel = ascan.header.velocity_mps
    t_min = ascan.time_axis_ns[0]
    t_max = ascan.time_axis_ns[-1]
    mm_min = _ns_to_mm(t_min, vel)
    mm_max = _ns_to_mm(t_max, vel)
    mm_range = mm_max - mm_min if mm_max > mm_min else 1
    t_range = t_max - t_min if t_max > t_min else 1
    n = len(ascan.amplitudes)

    init_front_ns, init_back_ns = _initial_cursors_ns(ascan, init_front_ns, init_back_ns)

    init_front_mm = _ns_to_mm(init_front_ns, vel)
    init_back_mm = _ns_to_mm(init_back_ns, vel)

    # Encode amplitude array as compact comma-separated string for JS
    amp_str = ",".join(f"{a:.1f}" for a in ascan.amplitudes)

    return (
        '(function init(n){'
        f'var U="{uid}",PL={PAD_L},PW={pw},PT={PAD_T},PH={ph},'
        f'MN={mm_min},MR={mm_range},VL={vel},'
        f'TN={t_min},TR={t_range},N={n};'
        f'var amps=[{amp_str}];'
        'var svg=document.getElementById("svg-"+U);'
        # The dialog may not be mounted yet: retry for up to 5 s
        'if(!svg){if(n<50)setTimeout(function(){init(n+1);},100);return;}'
        'var fl=document.getElementById("front-"+U),'
        'bl=document.getElementById("back-"+U),'
        'ft=document.getElementById("flbl-"+U),'
        'bt=document.getElementById("blbl-"+U),'
        'fv=document.getElementById("fval-"+U),'
        'bv=document.getElementById("bval-"+U),'
        'tv=document.getElementById("tval-"+U);'
        # Crosshair elements
        'var xh=document.getElementById("xh-"+U),'
        'xvl=document.getElementById("xv-"+U),'
        'xdot=document.getElementById("xdot-"+U),'
        'xtip=document.getElementById("xtip-"+U),'
        'xtbg=document.getElementById("xtip-bg-"+U);'
        f'var fM={init_front_mm},bM={init_back_mm},dr=null;'
        'function m2x(m){return PL+(m-MN)/MR*PW;}'
        'function x2m(x){return MN+(x-PL)/PW*MR;}'
        'function cl(x){return Math.max(PL,Math.min(PL+PW,x));}'
        'function mm2ns(m){return m*2e6/VL;}'
        # Get amplitude at mm position by interpolation
        'function ampAt(mm){'
        'var t=(mm-MN)/MR;'
        'var fi=t*(N-1);'
        'var i0=Math.floor(fi),i1=Math.min(i0+1,N-1);'
        'if(i0<0)return amps[0];if(i1>=N)return amps[N-1];'
        'var f=fi-i0;'
        'return amps[i0]*(1-f)+amps[i1]*f;'
        '}'
        'function upd(){'
        'var fx=m2x(fM),bx=m2x(bM);'
        'fl.setAttribute("x1",fx);fl.setAttribute("x2",fx);'
        'bl.setAttribute("x1",bx);bl.setAttribute("x2",bx);'
        'ft.setAttribute("x",fx);bt.setAttribute("x",bx);'
        'fv.textContent=fM.toFixed(2);'
        'bv.textContent=bM.toFixed(2);'
        'var th=Math.abs(bM-fM);'
        'tv.textContent=th.toFixed(3);'
        'svg.dataset.frontNs=mm2ns(fM).toFixed(2);'
        'svg.dataset.backNs=mm2ns(bM).toFixed(2);'
        'svg.dataset.thickMm=th.toFixed(4);'
        '}'
        'upd();'
        'function nr(cx,ln){'
        'var r=svg.getBoundingClientRect();'
        'return Math.abs(cx-r.left-parseFloat(ln.getAttribute("x1")))<12;'
        '}'
        # Crosshair hover
        'svg.addEventListener("mousemove",function(e){'
        'if(dr)return;'  # don't show crosshair while dragging
        'var r=svg.getBoundingClientRect();'
        'var mx=e.clientX-r.left,my=e.clientY-r.top;'
        'if(mx<PL||mx>PL+PW||my<PT||my>PT+PH){'
        'xh.setAttribute("visibility","hidden");'
        'xvl.setAttribute("visibility","hidden");'
        'xdot.setAttribute("visibility","hidden");'
        'xtip.setAttribute("visibility","hidden");'
        'xtbg.setAttribute("visibility","hidden");'
        'return;}'
        'var mm=x2m(mx);'
        'var amp=ampAt(mm);'
        'var ay=PT+PH-(amp/100*PH);'
        'xh.setAttribute("x1",mx);xh.setAttribute("x2",mx);'
        'xh.setAttribute("visibility","visible");'
        'xvl.setAttribute("y1",ay);xvl.setAttribute("y2",ay);'
        'xvl.setAttribute("visibility","visible");'
        'xdot.setAttribute("cx",mx);xdot.setAttribute("cy",ay);'
        'xdot.setAttribute("visibility","visible");'
        # Tooltip
        'var txt=mm.toFixed(1)+"mm  "+amp.toFixed(0)+"%";'
        'xtip.textContent=txt;'
        'var tw=txt.length*5.5+10;'
        'var tx=mx+8,ty=ay-12;'
        'if(tx+tw>PL+PW)tx=mx-tw-4;'
        'if(ty<PT+4)ty=ay+16;'
        'xtbg.setAttribute("x",tx-3);xtbg.setAttribute("y",ty-10);'
        'xtbg.setAttribute("width",tw);xtbg.setAttribute("height",15);'
        'xtbg.setAttribute("visibility","visible");'
        'xtip.setAttribute("x",tx);xtip.setAttribute("y",ty);'
        'xtip.setAttribute("visibility","visible");'
        '});'
        'svg.addEventListener("mouseleave",function(){'
        'xh.setAttribute("visibility","hidden");'
        'xvl.setAttribute("visibility","hidden");'
        'xdot.setAttribute("visibility","hidden");'
        'xtip.setAttribute("visibility","hidden");'
        'xtbg.setAttribute("visibility","hidden");'
        '});'
        # Cursor drag
        'svg.addEventListener("mousedown",function(e){'
        'if(nr(e.clientX,fl)){dr="f"}'
        'else if(nr(e.clientX,bl)){dr="b"}'
        'else{'
        'var r=svg.getBoundingClientRect();'
        'var mx=cl(e.clientX-r.left);'
        'var m=x2m(mx);'
        'if(Math.abs(m-fM)<Math.abs(m-bM)){fM=m;dr="f"}'
        'else{bM=m;dr="b"}'
        'upd();'
        '}'
        # Hide crosshair during drag
        'xh.setAttribute("visibility","hidden");'
        'xvl.setAttribute("visibility","hidden");'
        'xdot.setAttribute("visibility","hidden");'
        'xtip.setAttribute("visibility","hidden");'
        'xtbg.setAttribute("visibility","hidden");'
        'e.preventDefault();'
        '});'
        # Document-level drag handlers: replace the previous viewer's
        # handlers instead of piling up a new pair on every navigation.
        'if(window._ascanMove){'
        'document.removeEventListener("mousemove",window._ascanMove);'
        'document.removeEventListener("mouseup",window._ascanUp);}'
        'window._ascanMove=function(e){'
        'if(!dr||!document.body.contains(svg))return;'
        'var r=svg.getBoundingClientRect();'
        'var mx=cl(e.clientX-r.left);'
        'var m=x2m(mx);'
        'if(dr==="f")fM=m;else bM=m;'
        'upd();'
        '};'
        'window._ascanUp=function(){dr=null;};'
        'document.addEventListener("mousemove",window._ascanMove);'
        'document.addEventListener("mouseup",window._ascanUp);'
        '})(0);'
    )


# ── PNG export JS ───────────────────────────────────────────────────────────

def _png_download_js(uid: str, filename: str) -> str:
    """JS to convert SVG to PNG and trigger browser download."""
    return (
        '(function(){'
        f'var svg=document.getElementById("svg-{uid}");'
        'if(!svg)return;'
        'var xml=new XMLSerializer().serializeToString(svg);'
        'var blob=new Blob([xml],{type:"image/svg+xml;charset=utf-8"});'
        'var url=URL.createObjectURL(blob);'
        'var img=new Image();'
        'img.onload=function(){'
        'var c=document.createElement("canvas");'
        'c.width=svg.width.baseVal.value*2;'
        'c.height=svg.height.baseVal.value*2;'
        'var ctx=c.getContext("2d");'
        'ctx.fillStyle="#fff";'
        'ctx.fillRect(0,0,c.width,c.height);'
        'ctx.scale(2,2);'
        'ctx.drawImage(img,0,0);'
        'URL.revokeObjectURL(url);'
        'var a=document.createElement("a");'
        f'a.download="{filename}";'
        'a.href=c.toDataURL("image/png");'
        'a.click();'
        '};'
        'img.src=url;'
        '})();'
    )


# ── Main viewer ─────────────────────────────────────────────────────────────

def show_ascan_viewer(
    ascan: AScanData,
    cell,
    fa,
    on_review_change=None,
    all_cells=None,
    current_cell_idx=0,
    ascan_index=None,
    reviews=None,
):
    """Open A-scan viewer modal with navigation and export.

    ``reviews`` is the caller's {(row_idx, col_idx): review} dict; it is
    reloaded in place after every change so the caller sees it too.
    """
    nom_mm = fa.nominal_mm
    # The current cell's scan is looked up (in a worker thread) before the
    # view is redrawn; "error" says why there is no scan.
    nav = {"idx": current_cell_idx, "scan": ascan, "error": None}
    busy = {"saving": False}
    can_nav = all_cells is not None and len(all_cells) > 1
    if reviews is None:
        reviews = get_cell_reviews(fa.file_id) if fa.file_id else {}

    with new_dialog() as dlg, ui.card().style(
        "width:780px;max-width:95vw;padding:0;"
        "display:flex;flex-direction:column;overflow:hidden;border-radius:12px;"
        "box-shadow:0 20px 60px rgba(0,0,0,.18)"
    ):
        # ── Header — clean, minimal ─────────────────────────────
        with ui.element("div").style(
            "background:#1e293b;color:#fff;padding:12px 22px;"
            "display:flex;align-items:center;justify-content:space-between;"
            "flex-shrink:0;width:100%;box-sizing:border-box"
        ):
            _header_el = ui.html("")
            ui.button(icon="close", on_click=dlg.close).props(
                "flat dense round size=sm"
            ).style("color:rgba(255,255,255,.5)")

        # ── Content area ────────────────────────────────────────
        content_container = ui.element("div").style("width:100%")

        async def _reload_reviews():
            if fa.file_id:
                reviews.clear()
                reviews.update(get_cell_reviews(fa.file_id))
            if on_review_change:
                result = on_review_change()
                if inspect.isawaitable(result):
                    await result

        @ui.refreshable
        def _render_content():
            c_idx = nav["idx"]
            c_cell = all_cells[c_idx] if all_cells else cell
            c_rev = reviews.get((c_cell.row_idx, c_cell.col_idx))

            # Never fall back to another cell's waveform: if this cell's scan
            # cannot be found, say so and disable reviewing it.
            c_ascan, c_error = nav["scan"], nav["error"]

            c_uid = uuid.uuid4().hex[:8]
            c_init_front = c_rev.get("front_ns") if c_rev else None
            c_init_back = c_rev.get("back_ns") if c_rev else None

            # Update header
            _header_el.set_content(_header_html(
                c_cell, nom_mm, c_idx, len(all_cells) if all_cells else 0, c_ascan))

            # ── Graph area with nav arrows on sides ─────────────
            with ui.element("div").style(
                "display:flex;align-items:center;gap:0;"
                "padding:14px 8px 6px 8px;width:100%;box-sizing:border-box"
            ):
                # Left arrow
                if can_nav:
                    ui.button(icon="chevron_left",
                              on_click=lambda: _navigate(-1)).props(
                        "flat dense round size=md"
                    ).style(
                        "color:#94a3b8;flex-shrink:0"
                    ).tooltip("Previous cell")
                else:
                    ui.element("div").style("width:40px;flex-shrink:0")

                # Graph
                with ui.element("div").style("flex:1;min-width:0;display:flex;justify-content:center"):
                    if c_ascan is not None:
                        ui.html(_build_svg_html(c_ascan, c_uid, c_init_front, c_init_back))
                    else:
                        with ui.element("div").style(
                            "height:275px;display:flex;flex-direction:column;align-items:center;"
                            "justify-content:center;gap:8px;color:#991b1b;text-align:center;padding:0 30px"
                        ):
                            ui.icon("report_problem").style("font-size:34px")
                            ui.label(c_error or "No A-scan for this cell")

                # Right arrow
                if can_nav:
                    ui.button(icon="chevron_right",
                              on_click=lambda: _navigate(1)).props(
                        "flat dense round size=md"
                    ).style(
                        "color:#94a3b8;flex-shrink:0"
                    ).tooltip("Next cell")
                else:
                    ui.element("div").style("width:40px;flex-shrink:0")

            warnings = []
            if c_ascan is not None and not c_ascan.header.velocity_from_file:
                warnings.append(
                    f"Velocity not found in the A-scan file, using the default "
                    f"{c_ascan.header.velocity_mps:g} m/s. Thickness readings may be off.")
            if c_ascan is not None and c_ascan.header.timing_mismatch:
                warnings.append(c_ascan.header.timing_mismatch + ". Thickness readings may be off.")
            for w in warnings:
                with ui.element("div").style("padding:0 22px 6px 22px"):
                    ui.label(w).style("font-size:.8rem;color:#92400e")

            # Previous review — small badge
            if c_rev:
                is_r = c_rev["is_real"]
                status = "Real" if is_r else "Not Real"
                bg = "#dcfce7" if is_r else "#fee2e2"
                fg = "#166534" if is_r else "#991b1b"
                prev_t = c_rev.get("calc_thickness_mm")
                extra = f" · {prev_t:.3f} mm" if prev_t else ""
                who = c_rev.get("reviewer") or ""
                when = (c_rev.get("reviewed_at") or "")[:16].replace("T", " ")
                if who or when:
                    extra += f" · by {html.escape(who) or 'unknown'} on {when}"
                with ui.element("div").style("padding:0 22px 8px 22px"):
                    ui.html(
                        f'<span style="display:inline-block;padding:2px 10px;'
                        f'border-radius:4px;font-size:.8rem;font-weight:600;'
                        f'background:{bg};color:{fg}">'
                        f'Previously: {status}{extra}</span>'
                    )

            # ── Save review handler ─────────────────────────────
            async def _save_review(is_real: bool, s_uid=c_uid, s_cell=c_cell):
                if busy["saving"]:   # a double-click must not skip the next cell
                    return
                busy["saving"] = True
                try:
                    result = await ui.run_javascript(
                        f'(function(){{'
                        f'var s=document.getElementById("svg-{s_uid}");'
                        f'if(!s||!s.dataset.frontNs)return null;'
                        f'return{{'
                        f'front:parseFloat(s.dataset.frontNs),'
                        f'back:parseFloat(s.dataset.backNs),'
                        f'thickness:parseFloat(s.dataset.thickMm)'
                        f'}};'
                        f'}})()'
                    )
                    front_ns = result.get("front") if result else None
                    back_ns = result.get("back") if result else None
                    thickness = result.get("thickness") if result else None

                    upsert_cell_review(
                        file_id=fa.file_id,
                        row_idx=s_cell.row_idx,
                        col_idx=s_cell.col_idx,
                        row_label=s_cell.row_pos,
                        col_label=s_cell.col_pos,
                        cell_value=s_cell.value,
                        is_real=is_real,
                        front_ns=front_ns,
                        back_ns=back_ns,
                        calc_thickness_mm=thickness,
                        minimum_mm=fa.minimum_mm or None,
                    )
                    label = "Real" if is_real else "Not Real"
                    notify(f"Marked as {label}: ({s_cell.row_pos}, {s_cell.col_pos})")
                    await _reload_reviews()

                    if can_nav:
                        await _navigate(1)
                    else:
                        dlg.close()
                except Exception as e:
                    log.exception("Saving review failed")
                    notify(f"Error saving: {e}", "negative")
                finally:
                    busy["saving"] = False

            async def _clear_review(s_cell=c_cell):
                delete_cell_review(fa.file_id, s_cell.row_idx, s_cell.col_idx)
                notify(f"Review cleared: ({s_cell.row_pos}, {s_cell.col_pos})")
                await _reload_reviews()
                if not dlg.is_deleted:
                    _render_content.refresh()

            # ── Footer ──────────────────────────────────────────
            with ui.element("div").style(
                "border-top:1px solid #e2e8f0;padding:10px 22px;"
                "display:flex;align-items:center;gap:8px;"
                "width:100%;box-sizing:border-box"
            ):
                async def _save_png(a_uid=c_uid, a_cell=c_cell):
                    fn = safe_filename(f"ascan_{a_cell.row_pos}_{a_cell.col_pos}") + ".png"
                    await ui.run_javascript(_png_download_js(a_uid, fn))
                    notify(f"Downloading {fn}")

                png_btn = ui.button(icon="image", on_click=_save_png).props(
                    "flat dense round size=sm color=grey-7"
                ).tooltip("Save as PNG")

                if c_rev and fa.file_id:
                    ui.button("Clear review", icon="undo", on_click=_clear_review).props(
                        "flat no-caps size=sm color=grey-7"
                    ).tooltip("Remove the Real / Not Real marking for this cell")

                ui.element("div").style("flex:1")

                not_real_btn = ui.button("Not Real", icon="cancel",
                                         on_click=lambda: _save_review(False)).props(
                    "outline color=red no-caps size=md"
                ).style("font-size:.9rem;min-width:110px")

                real_btn = ui.button("Real", icon="check_circle",
                                     on_click=lambda: _save_review(True)).props(
                    "unelevated color=green no-caps size=md"
                ).style("font-size:.9rem;min-width:110px")

                if c_ascan is None:   # nothing to judge without the waveform
                    for b in (png_btn, not_real_btn, real_btn):
                        b.disable()

            # Inject cursor JS
            if c_ascan is not None:
                js_code = _build_cursor_js(c_uid, c_ascan, c_init_front, c_init_back)
                ui.timer(0.2, lambda jsc=js_code: ui.run_javascript(jsc), once=True)

        # Navigation: the next cell's scan is read off the UI thread
        async def _navigate(direction):
            if not all_cells:
                return
            new_idx = (nav["idx"] + direction) % len(all_cells)
            c = all_cells[new_idx]
            scan, error = None, None
            if new_idx == current_cell_idx:
                scan = ascan
            elif ascan_index is not None:
                try:
                    scan = await asyncio.to_thread(find_ascan_for_cell, ascan_index, c.row_pos, c.col_pos)
                except AScanLookupError as e:
                    error = str(e)
            nav.update(idx=new_idx, scan=scan, error=error)
            if not dlg.is_deleted:
                _render_content.refresh()

        with content_container:
            _render_content()

    dlg.open()


def _header_html(cell, nom_mm, idx, total, ascan=None):
    """Clean header: cell ID, value, counter, and which scan is shown."""
    from html import escape
    nav_txt = f'<span style="opacity:.5;margin-left:8px">{idx + 1} / {total}</span>' if total > 0 else ""
    scan_txt = (f' \u00B7 A-scan at X={ascan.x_pos:g}, Y={ascan.y_pos:g}'
                if ascan is not None else ' \u00B7 no A-scan')
    return (
        f'<div style="line-height:1.35">'
        f'<span style="font-size:1.05rem;font-weight:600">'
        f'Cell ({escape(str(cell.row_pos))}, {escape(str(cell.col_pos))})</span>'
        f'{nav_txt}'
        f'<div style="font-size:.8rem;opacity:.55;margin-top:1px">'
        f'Value: {cell.value:.3f} mm \u00B7 Nominal: {nom_mm:.1f} mm{scan_txt}</div>'
        f'</div>'
    )


# ── Batch export (to local folder) ─────────────────────────────────────────

def export_svgs_to_folder(fa, cells, index, reviews, folder):
    """Write one SVG per cell's A-scan into ``folder`` (runs in a worker thread).

    Returns (written, total).
    """
    written = 0
    used = set()
    for cell in cells:
        ascan = get_ascan_for_cell(index, cell.row_pos, cell.col_pos)
        if ascan is None:
            continue
        svg = _build_standalone_svg(ascan, cell, fa, reviews)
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


def _build_standalone_svg(ascan, cell, fa, reviews):
    """Build a standalone SVG with title text (and saved cursors) for batch export."""
    from html import escape
    vel = ascan.header.velocity_mps
    nom_mm = fa.nominal_mm
    amps = ascan.amplitudes
    times = ascan.time_axis_ns
    n = len(amps)

    W, H = 700, 340
    PAD_L, PAD_R, PAD_T, PAD_B = 55, 20, 45, 35
    pw = W - PAD_L - PAD_R
    ph = H - PAD_T - PAD_B

    t_min, t_max = times[0], times[-1]
    mm_min = _ns_to_mm(t_min, vel)
    mm_max = _ns_to_mm(t_max, vel)
    mm_range = mm_max - mm_min if mm_max > mm_min else 1

    def _x(mm_v):
        return PAD_L + (mm_v - mm_min) / mm_range * pw

    pts = []
    for i in range(n):
        y = PAD_T + ph - (amps[i] / 100.0 * ph)
        pts.append(f"{_x(_ns_to_mm(times[i], vel)):.1f},{y:.1f}")

    ticks = ""
    for i in range(7):
        mm_v = mm_min + i * mm_range / 6
        x = PAD_L + i * pw / 6
        ticks += f'<line x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{PAD_T + ph}" stroke="#e2e8f0" stroke-width="0.5"/>'
        ticks += f'<text x="{x:.1f}" y="{H - 5}" text-anchor="middle" fill="#94a3b8" font-size="11">{mm_v:.1f}</text>'
    for a in [0, 25, 50, 75, 100]:
        y = PAD_T + ph - (a / 100.0 * ph)
        ticks += f'<line x1="{PAD_L}" y1="{y:.1f}" x2="{PAD_L + pw}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="0.5"/>'
        ticks += f'<text x="{PAD_L - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#94a3b8" font-size="11">{a}</text>'

    title = f'Cell ({cell.row_pos}, {cell.col_pos})  |  Value: {cell.value:.3f} mm  |  Nominal: {nom_mm:.1f} mm'
    cursors = ""
    rev = (reviews or {}).get((cell.row_idx, cell.col_idx))
    if rev:
        status = "REAL" if rev["is_real"] else "NOT REAL"
        th = rev.get("calc_thickness_mm")
        title += f'  |  {status}'
        if th:
            title += f': {th:.3f} mm'
        for key, colour in (("front_ns", "#16a34a"), ("back_ns", "#dc2626")):
            if rev.get(key) is not None:
                x = min(max(_x(_ns_to_mm(rev[key], vel)), PAD_L), PAD_L + pw)
                cursors += (f'<line x1="{x:.1f}" y1="{PAD_T}" x2="{x:.1f}" y2="{PAD_T + ph}" '
                            f'stroke="{colour}" stroke-width="2" stroke-dasharray="6,3"/>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'style="background:#fff;font-family:sans-serif">'
        f'<rect width="{W}" height="{H}" fill="#fff"/>'
        f'<text x="{W/2}" y="18" text-anchor="middle" fill="#334155" font-size="13" font-weight="600">{escape(title)}</text>'
        f'{ticks}'
        f'<rect x="{PAD_L}" y="{PAD_T}" width="{pw}" height="{ph}" fill="none" stroke="#cbd5e1" stroke-width="1"/>'
        f'<polyline points="{" ".join(pts)}" fill="none" stroke="#3b82f6" stroke-width="1.5" stroke-linejoin="round"/>'
        f'{cursors}'
        f'<text x="{W/2}" y="{H}" text-anchor="middle" fill="#64748b" font-size="12">Depth (mm)</text>'
        f'<text x="12" y="{H/2}" text-anchor="middle" fill="#64748b" font-size="12" '
        f'transform="rotate(-90,12,{H/2})">Amplitude (%)</text>'
        f'</svg>'
    )
