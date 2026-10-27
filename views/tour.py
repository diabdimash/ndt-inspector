"""The guided tour: over the sample session's real screens, the page dims,
one part is outlined and a card explains it (Next / Back / Skip, arrow keys
and Esc). Started from the welcome page or Settings → Help & about, which
open ``/session/<sample>?tour=1``; the session screen then calls ``run``.

The tour runs in the browser. Each step names the element to outline and
how to reach it: ``pre`` clicks always run first (e.g. a tab), ``go`` clicks
run only when the element is not on screen yet (open another screen), so
Back works as well as Next. A click is a selector plus the text the element
must contain.
"""

import json

from nicegui import ui

from services import sample as sample_service

_SESSION = {"click": ".sidebar .nav-item", "text": sample_service.NAME}
_SETTINGS = {"click": ".sidebar .nav-item", "text": "Settings"}


def _subnav(label: str) -> dict:
    return {"click": ".subnav .nav-item", "text": label}


STEPS = [
    # ── The session ──────────────────────────────────────────────────────
    {"sel": ".sidebar", "title": "Everything starts here",
     "text": "Your sessions, Settings and your recent sessions are always in this sidebar. The version "
             "at the bottom checks for updates when clicked."},
    {"sel": "section.stats", "go": [_SESSION], "title": "A session at a glance",
     "text": "A session is one inspection job. Its files, average quality, status, the thinnest valid "
             "reading and the cells below the threshold that still need a look."},
    {"sel": "table.files", "go": [_SESSION], "title": "Every file, scored",
     "text": "Quality is the share of cells holding a valid reading; the bar shows what the cells are "
             "(valid, empty, high, below the threshold). Click a column to sort, a file to inspect it."},
    {"sel": ".selbar", "go": [_SESSION, {"click": "table.files tbody .q-checkbox"}],
     "title": "Change many files at once",
     "text": "Tick files and this bar appears: set their pipe type or threshold together, review "
             "their cells, export them or delete them."},
    {"sel": "[aria-label='Export Excel report']", "pre": [{"click": ".selbar .q-btn:last-child"}],
     "go": [_SESSION], "title": "Reports",
     "text": "Excel: every file's figures as numbers, ready to sort and filter. PDF: a signed-off "
             "inspection record with each file's cell map, thin areas and reviewed cells."},
    {"sel": ".dropzone", "go": [_SESSION, {"click": ".topbar .q-btn", "text": "Add files"}],
     "title": "Adding files",
     "text": "Drop CSV or Excel thickness grids here. The pipe type is read from each file name (MT, CK, "
             "BR…); change it in the list if it is wrong. Nothing is stored until you press Add."},
    {"sel": ".tabs.flush", "go": [_SESSION], "title": "Files and Review",
     "text": "Files is the table you have seen. Review takes you through every cell below the threshold "
             "in this session, file by file."},
    # ── The file inspector ───────────────────────────────────────────────
    {"sel": ".map-scroll", "go": [_SESSION, {"click": ".cell-name", "text": "Joint12_BR.csv"}],
     "title": "The cell map",
     "text": "Every square is one reading, the joint unrolled flat: along it to the right, around it "
             "downwards. Thin areas are listed above, thinnest first. Click a cell to read it; "
             "Shift + drag picks a block to review."},
    {"sel": ".rec-side", "go": [_SESSION, {"click": ".cell-name", "text": "Joint12_BR.csv"}],
     "title": "This file's settings",
     "text": "Pipe type, nominal wall, threshold and the linked A-scan file. Click a value to change it; "
             "the results update at once."},
    {"sel": ".panel-body", "pre": [{"click": ".panel .tab", "text": "Profile"}],
     "go": [_SESSION, {"click": ".cell-name", "text": "Joint12_BR.csv"}], "title": "Profile",
     "text": "The wall along the joint: the thinnest reading around it, or one angle at a time. Hover "
             "to read position, angle and thickness."},
    {"sel": ".panel-body", "pre": [{"click": ".panel .tab", "text": "Cells"}],
     "go": [_SESSION, {"click": ".cell-name", "text": "Joint12_BR.csv"}], "title": "Cells",
     "text": "Every problem cell with its reading and its review, and the review log: who decided "
             "what, and when."},
    # ── The A-scan review ────────────────────────────────────────────────
    {"sel": ".wave-card",
     "go": [_SESSION, {"click": ".tabs.flush .tab", "text": "Review"}], "title": "The A-scan",
     "text": "Each cell below the threshold is checked on its waveform. The cursors sit on the front- and "
             "back-wall echoes; drag them, and the bracket gives the thickness measured on the A-scan "
             "next to the grid's reading."},
    {"sel": ".decide-row",
     "go": [_SESSION, {"click": ".tabs.flush .tab", "text": "Review"}], "title": "Real or not real",
     "text": "Decide with the buttons or the keys R and N; the review is saved with your name and the next "
             "open cell comes up. U undoes, J / K move without deciding. A confirmed real cell counts as "
             "valid data and is reported apart."},
    {"sel": ".queue",
     "go": [_SESSION, {"click": ".tabs.flush .tab", "text": "Review"}], "title": "The queue",
     "text": "Every cell to review, thinnest first, with its decision. Click one to jump to it. The file "
             "to review is picked in the header."},
    # ── Settings ─────────────────────────────────────────────────────────
    {"sel": ".models-list", "go": [_SETTINGS, _subnav("Models")], "pre": [_subnav("Models")],
     "title": "Models",
     "text": "Each riser model (MR-6, HMF, FT-H…) has its own nominal walls. A session uses one model. "
             "Built-in models can be adjusted and reset; add your own with New."},
    {"sel": ".model-pane", "go": [_SETTINGS, _subnav("Models")], "title": "Pipe presets",
     "text": "Nominal wall and outside diameter of every pipe type and joint of the model. These are what "
             "a file gets when it is added or its pipe type is set."},
    {"sel": ".settings .page", "go": [_SETTINGS], "pre": [_subnav("Display")], "title": "Display size",
     "text": "Auto draws the app larger on big screens. Pick a size here, or hold Ctrl and turn the mouse "
             "wheel anywhere in the app; the size is remembered."},
    {"sel": ".settings .page", "go": [_SETTINGS], "pre": [_subnav("Updates")], "title": "Updates",
     "text": "The app looks for a new version when it starts and every few hours. A banner offers it; "
             "Install & restart downloads it, checks its signature, installs and reopens - your data is "
             "kept. Click the version in the sidebar to check now."},
    {"sel": ".settings .page", "go": [_SETTINGS], "pre": [_subnav("Data")], "title": "Your data",
     "text": "Sessions, files and reviews are stored on this PC, with a backup before every upgrade. "
             "Open the folder from here."},
    {"sel": ".help-card", "go": [_SETTINGS], "pre": [_subnav("Help")], "title": "Help",
     "text": "Start this tour again or open the sample session from here; the licence and the open-source "
             "notices are here too."},
    {"title": "That's the tour",
     "text": "Try anything on the sample session; your own sessions are not touched. Close the window to "
             "quit - everything is saved. Alt + ← / → go back and forward."},
]

_JS = r"""
if (!window.ndtTour) window.ndtTour = (() => {
  let steps = [], i = 0, root = null, target = null, timer = null, run = 0;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const find = c => [...document.querySelectorAll(c.click)].find(e => !c.text || e.textContent.includes(c.text));
  const wait = (fn, ms = 6000) => new Promise(done => {
    const t0 = Date.now();
    (function poll() {
      const el = fn();
      if (el || Date.now() - t0 > ms) return done(el || null);
      setTimeout(poll, 100);
    })();
  });
  async function clicks(list, mine, patience) {
    for (const c of list || []) {
      const el = await wait(() => find(c), patience);
      if (mine !== run) return;
      if (el) { el.click(); await sleep(450); }
    }
  }
  function place() {
    if (!root) return;
    const spot = root.querySelector('.tour-spot'), card = root.querySelector('.tour-card');
    const vw = innerWidth, vh = innerHeight, cw = card.offsetWidth, ch = card.offsetHeight, gap = 14;
    if (!target || !target.isConnected) {
      const again = steps[i] && steps[i].sel && document.querySelector(steps[i].sel);
      if (again) target = again;
    }
    // While a screen is redrawing its element is briefly gone: keep the
    // outline and the card where they are rather than jumping to the centre
    if ((!target || !target.isConnected) && steps[i] && steps[i].sel) return;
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
    else if (box.l - gap - cw > 0) { x = box.l - gap - cw; y = box.t; }                 // left
    else { x = box.l + box.w - cw - 16; y = box.t + 16; }                               // inside
    card.style.left = Math.min(Math.max(x, 12), vw - cw - 12) + 'px';
    card.style.top = Math.min(Math.max(y, 12), vh - ch - 12) + 'px';
  }
  function render() {
    const s = steps[i], last = i === steps.length - 1, card = root.querySelector('.tour-card');
    card.innerHTML = '';
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
    card.append(el('div', 'tour-k', `Step ${i + 1} of ${steps.length}`), el('div', 'tour-t', s.title), el('div', 'tour-x', s.text));
    const row = el('div', 'tour-row'), bar = el('div', 'tour-bar'), fill = el('i');
    fill.style.width = ((i + 1) / steps.length * 100) + '%';
    bar.append(fill);
    const btn = (label, cls, fn) => { const b = el('button', 'tour-btn ' + cls, label); b.onclick = fn; return b; };
    row.append(bar);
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
    const mine = ++run, s = steps[i];
    root.classList.add('busy');
    await clicks(s.pre, mine, 600);         // only if it is there (a tab, a bar to close)
    if (s.sel && !document.querySelector(s.sel)) await clicks(s.go, mine, 4000);   // open its screen
    target = s.sel ? await wait(() => document.querySelector(s.sel)) : null;
    if (mine !== run || !root) return;
    root.classList.remove('busy');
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
    root = null; target = null; run++; clearInterval(timer);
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
