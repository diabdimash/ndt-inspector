"""The guided tour: over the sample session's real screens, the page dims,
one part is outlined and a card explains it (Next / Back / Skip, arrow keys
and Esc). Started from the welcome page or Settings → Help & about, which
open ``/session/<sample>?tour=1``; the session screen then calls ``run``.

The tour runs in the browser: each step names the element to outline and,
for the file inspector, the element to click first.
"""

import json

from nicegui import ui

from services import sample as sample_service

STEPS = [
    {"sel": ".sidebar", "title": "Everything starts here",
     "text": "Your sessions, Settings and the recent sessions are always in this sidebar. "
             "The arrows at the top go back and forward."},
    {"sel": "section.stats", "title": "The session at a glance",
     "text": "Files, average quality, status, the thinnest valid reading and the cells below "
             "the threshold that still need a look."},
    {"sel": "table.files", "title": "Every file, scored",
     "text": "Quality is the share of cells holding a valid reading; the bar shows what the "
             "cells are. Tick rows to set the pipe type or threshold of several files at once."},
    {"sel": "[aria-label='Export Excel report']", "title": "Reports",
     "text": "Excel and PDF reports of the whole session, with each file's cell map, its thin "
             "areas and who reviewed which cell."},
    {"click": ".cell-name", "text_is": "Joint12_BR.csv", "sel": ".map-scroll", "title": "The cell map",
     "text": "Click a file to inspect it. Every square is one reading, the joint unrolled flat: "
             "along it to the right, around it downwards. Click a cell to read it; "
             "Shift + drag picks a block."},
    {"sel": ".rec-side", "title": "This file's settings",
     "text": "Pipe type, nominal wall, threshold and the A-scan file. Click a value to change it; "
             "the results update at once."},
    {"sel": ".panel-bar .btn-primary", "title": "Review on the A-scan",
     "text": "Cells below the threshold are checked one at a time on their waveform: "
             "R = real, N = not real. The review is saved with your name."},
    {"title": "That's the tour",
     "text": "Try anything on this sample session; your own sessions are not touched. "
             "Settings → Help & about starts the tour again."},
]

_JS = r"""
if (!window.ndtTour) window.ndtTour = (() => {
  let steps = [], i = 0, root = null, target = null, timer = null;
  const pick = s => [...document.querySelectorAll(s.click)].find(e => !s.text_is || e.textContent.trim() === s.text_is);
  const wait = sel => new Promise(done => {
    const t0 = Date.now();
    (function poll() {
      const el = sel && document.querySelector(sel);
      if (!sel || el || Date.now() - t0 > 6000) return done(el || null);
      setTimeout(poll, 100);
    })();
  });
  function place() {
    if (!root) return;
    const spot = root.querySelector('.tour-spot'), card = root.querySelector('.tour-card');
    const vw = innerWidth, vh = innerHeight, cw = card.offsetWidth, ch = card.offsetHeight, gap = 14;
    if (!target || !target.isConnected) {
      spot.className = 'tour-spot none';
      card.style.left = (vw - cw) / 2 + 'px'; card.style.top = (vh - ch) / 2 + 'px';
      return;
    }
    const r = target.getBoundingClientRect(), pad = 6;
    const box = {l: Math.max(r.left - pad, 4), t: Math.max(r.top - pad, 4)};
    box.w = Math.min(r.right + pad, vw - 4) - box.l; box.h = Math.min(r.bottom + pad, vh - 4) - box.t;
    spot.className = 'tour-spot';
    Object.assign(spot.style, {left: box.l + 'px', top: box.t + 'px', width: box.w + 'px', height: box.h + 'px'});
    let x, y;
    if (box.t + box.h + gap + ch < vh) { x = box.l; y = box.t + box.h + gap; }          // below
    else if (box.t - gap - ch > 0) { x = box.l; y = box.t - gap - ch; }                 // above
    else if (box.l + box.w + gap + cw < vw) { x = box.l + box.w + gap; y = box.t; }     // right
    else { x = box.l - gap - cw; y = box.t; }                                           // left
    card.style.left = Math.min(Math.max(x, 12), vw - cw - 12) + 'px';
    card.style.top = Math.min(Math.max(y, 12), vh - ch - 12) + 'px';
  }
  function render() {
    const s = steps[i], last = i === steps.length - 1, card = root.querySelector('.tour-card');
    card.innerHTML = '';
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
    card.append(el('div', 'tour-k', `Step ${i + 1} of ${steps.length}`), el('div', 'tour-t', s.title), el('div', 'tour-x', s.text));
    const row = el('div', 'tour-row'), dots = el('div', 'tour-dots');
    steps.forEach((_, k) => dots.append(el('i', k === i ? 'on' : '')));
    const btn = (label, cls, fn) => { const b = el('button', 'tour-btn ' + cls, label); b.onclick = fn; return b; };
    row.append(dots);
    if (!last) row.append(btn('Skip', 'ghost', close));
    if (i > 0) row.append(btn('Back', '', () => go(i - 1)));
    const next = btn(last ? 'Done' : 'Next', 'primary', () => go(i + 1));
    row.append(next);
    card.append(row);
    place();
    next.focus();
  }
  async function go(n) {
    if (n < 0 || !root) return;
    if (n >= steps.length) return close();
    i = n;
    const s = steps[i];
    if (s.click && !(s.sel && document.querySelector(s.sel))) { const c = pick(s); if (c) c.click(); }
    target = await wait(s.sel);
    if (!root) return;
    if (target) target.scrollIntoView({block: 'nearest'});
    render();
  }
  function key(e) {
    if (!root) return;
    const map = {Escape: close, ArrowRight: () => go(i + 1), ArrowLeft: () => go(i - 1)};
    if (map[e.key]) { e.preventDefault(); e.stopPropagation(); map[e.key](); }
  }
  function close() {
    if (root) root.remove();
    root = null; target = null; clearInterval(timer);
    document.removeEventListener('keydown', key, true);
  }
  return {
    start(list) {
      close();
      steps = list;
      root = document.createElement('div');
      root.className = 'tour';
      root.innerHTML = '<div class="tour-spot none"></div><div class="tour-card" role="dialog" aria-label="Tour"></div>';
      document.body.append(root);
      document.addEventListener('keydown', key, true);
      timer = setInterval(place, 250);    // follows screens that are still drawing or scrolling
      go(0);
    },
    close,
  };
})();
"""


def run() -> None:
    """Start the tour on the page now shown (the sample session's screen)."""
    ui.run_javascript(_JS + f"history.replaceState(history.state, '', location.pathname);"
                      f"window.ndtTour.start({json.dumps(STEPS)});")


def open_tour() -> None:
    """Open the sample session (made on first use) and start the tour on it."""
    ui.navigate.to(f"/session/{sample_service.open_or_create()}?tour=1")
