# """
# NDT Data Quality Inspector v2.0

# Clean architecture — sessions, sortable table, preset management,
# detail dialogs, batch controls, export.
# """

# from nicegui import ui

# from ui_styles import CUSTOM_CSS
# from ui_common import VERSION  # re-exported for main.py
# from models import PageState
# from core.storage import list_sessions, migrate_json_sessions
# from views.sessions import sessions_view
# from views.inspector import inspector_view


# def create_page():
#     state = PageState()

#     # One-time migration from old JSON sessions
#     try:
#         n = migrate_json_sessions()
#         if n > 0:
#             print(f"Migrated {n} sessions from JSON to SQLite")
#     except Exception:
#         pass

#     # Auto-restore most recent session
#     sessions = list_sessions()
#     if sessions:
#         state.restore(sessions[0]["session_id"])
#         if state.files:
#             state.view = "inspector"

#     ui.html(CUSTOM_CSS)

#     @ui.refreshable
#     def body():
#         if state.view == "sessions":
#             sessions_view(state, body)
#         else:
#             inspector_view(state, body)

#     with ui.element("div").classes("page-wrap"):
#         with ui.element("div").classes("app-header"):
#             ui.icon("assessment").style("font-size:22px;opacity:.85")
#             ui.html('<span class="title">NDT Data Quality Inspector</span>')
#             ui.html(f'<span class="ver">v{VERSION}</span>')

#         body()


# def run():
#     @ui.page("/")
#     def index():
#         create_page()

#     ui.run(
#         title=f"NDT Inspector v{VERSION}",
#         port=8090,
#         reload=False,
#         show=False,
#         favicon="",
#         storage_secret="ndt-inspector-v2",
#     )











# # """
# # NDT Data Quality Inspector v2.0

# # Clean architecture — sessions, sortable table, preset management,
# # detail dialogs, batch controls, export.
# # """

# # from pathlib import Path
# # from datetime import datetime
# # from typing import List, Dict, Optional, Any
# # from dataclasses import dataclass, field
# # import tempfile

# # from nicegui import ui, events, app

# # from core import CleanlinessStats, calculate_cleanliness, calculate_stats_fast, GridFile, parse_file_bytes
# # from core.presets import (
# #     load_presets, save_presets, get_manufacturers, get_pipe_types,
# #     get_joint_types, get_nominal, detect_pipe_type, detect_joint_type,
# #     add_manufacturer, delete_manufacturer, PIPE_TYPE_CODES,
# #     BUILT_IN_MANUFACTURERS,
# # )
# # from core.storage import (
# #     create_session, get_session, list_sessions, delete_session,
# #     rename_session, update_session_meta,
# #     add_file, update_file, update_file_stats, delete_file, delete_files,
# #     load_session_files, load_session_meta, load_file_grid,
# #     migrate_json_sessions, get_data_dir,
# # )
# # from export import export_to_excel, export_to_pdf

# # VERSION = "2.0"


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # CSS
# # # ═══════════════════════════════════════════════════════════════════════════════

# # CUSTOM_CSS = """
# # <style>
# # * { box-sizing: border-box; }
# # :root {
# #     --c-primary: #1e3a5f;
# #     --c-primary-lt: #2a5a8f;
# #     --c-accent: #3b82f6;
# #     --c-good: #16a34a;
# #     --c-warn: #d97706;
# #     --c-fail: #dc2626;
# #     --c-bg: #f1f5f9;
# #     --c-card: #ffffff;
# #     --c-border: #e2e8f0;
# #     --c-text: #1e293b;
# #     --c-muted: #64748b;
# # }
# # body { background: var(--c-bg) !important; font-family: 'Inter', system-ui, sans-serif; }

# # /* ── Responsive container ───────────────────────── */
# # .page-wrap {
# #     width: 100%;
# #     max-width: 1100px;
# #     margin: 0 auto;
# #     padding: 16px 32px 16px;
# # }
# # @media (max-width: 768px)  { .page-wrap { padding: 12px 16px; } }
# # @media (min-width: 1600px) { .page-wrap { max-width: 1280px; } }

# # /* ── Header ─────────────────────────────────────── */
# # .app-header {
# #     background: var(--c-primary);
# #     color: #fff;
# #     padding: 0 28px;
# #     height: 46px;
# #     display: flex;
# #     align-items: center;
# #     gap: 10px;
# #     border-radius: 10px;
# #     box-shadow: 0 2px 12px rgba(30,58,95,.25);
# #     margin-bottom: 20px;
# #     box-sizing: border-box;
# # }
# # .app-header .title { font-size: .95rem; font-weight: 600; white-space: nowrap; letter-spacing: -.2px; }
# # .app-header .ver   { opacity: .45; font-size: .72rem; font-weight: 400; }

# # /* ── Card ───────────────────────────────────────── */
# # .card {
# #     background: var(--c-card);
# #     border: 1px solid var(--c-border);
# #     border-radius: 8px;
# #     box-shadow: 0 1px 3px rgba(0,0,0,.04);
# # }

# # /* ── Badges ─────────────────────────────────────── */
# # .badge {
# #     display: inline-block;
# #     padding: 1px 6px;
# #     border-radius: 99px;
# #     font-size: .6rem;
# #     font-weight: 700;
# #     letter-spacing: .2px;
# #     text-transform: uppercase;
# #     white-space: nowrap;
# # }
# # .badge-good { background: #dcfce7; color: #166534; }
# # .badge-warning { background: #fef3c7; color: #92400e; }
# # .badge-fail { background: #fee2e2; color: #991b1b; }

# # /* ── Stat box ───────────────────────────────────── */
# # .sbox {
# #     background: var(--c-bg);
# #     border: 1px solid var(--c-border);
# #     border-radius: 8px;
# #     padding: 10px 16px;
# #     text-align: center;
# #     min-width: 100px;
# # }
# # .sbox .sv { font-size: 1.4rem; font-weight: 700; }
# # .sbox .sl { font-size: .72rem; color: var(--c-muted); margin-top: 2px; }

# # /* ── Toolbar panels ─────────────────────────────── */
# # .toolbar-panel {
# #     background: var(--c-card);
# #     border: 1px solid var(--c-border);
# #     border-radius: 8px;
# #     padding: 8px 16px;
# # }
# # .toolbar-label {
# #     font-size: .78rem;
# #     font-weight: 600;
# #     color: var(--c-muted);
# #     white-space: nowrap;
# # }
# # .tb-select { min-width: 80px; max-width: 120px; }
# # .tb-select .q-field__native { font-size: .8rem !important; white-space: nowrap !important; }
# # .tb-select .q-field__control { height: 32px !important; min-height: 32px !important; }
# # .tb-select .q-field__native, .tb-select .q-field__prefix, .tb-select .q-field__append {
# #     align-self: center !important; padding-top: 0 !important; padding-bottom: 0 !important;
# # }
# # .tb-select-sm { min-width: 60px; max-width: 85px; }
# # .tb-select-sm .q-field__native { font-size: .8rem !important; white-space: nowrap !important; }
# # .tb-select-sm .q-field__control { height: 32px !important; min-height: 32px !important; }
# # .tb-select-sm .q-field__native, .tb-select-sm .q-field__append {
# #     align-self: center !important; padding-top: 0 !important; padding-bottom: 0 !important;
# # }
# # .tb-num { width: 56px; }
# # .tb-num input { font-size: .8rem !important; }
# # .tb-num .q-field__control { height: 32px !important; min-height: 32px !important; }
# # .toolbar-panel .q-btn { height: 32px !important; }
# # /* Fix Quasar label offset inside dense outlined fields */
# # .toolbar-panel .q-field--outlined .q-field__control { padding: 0 8px !important; }
# # .toolbar-panel .q-field--dense .q-field__marginal { height: 32px !important; }
# # .upload-btn {
# #     display: none !important;
# # }

# # /* ── Upload dialog ──────────────────────────────── */
# # .upload-dlg-widget { max-height: 72px; overflow: hidden; }
# # .upload-dlg-widget .q-uploader__list { display: none !important; }
# # .upload-dlg-widget .q-uploader__subtitle { display: none !important; }

# # /* ── Table ──────────────────────────────────────── */
# # .tbl-header {
# #     background: var(--c-primary);
# #     color: #fff;
# #     align-items: center;
# #     padding: 0 8px;
# #     height: 34px;
# #     column-gap: 4px;
# # }
# # .inline-min input {
# #     font-size: .7rem !important;
# #     text-align: center !important;
# #     padding: 2px 0 !important;
# # }
# # .inline-min .q-field__control { min-height: 0 !important; height: 24px !important; }

# # /* ── Session cards ──────────────────────────────── */
# # .sess-card {
# #     background: var(--c-card);
# #     border: 1px solid var(--c-border);
# #     border-radius: 8px;
# #     padding: 12px 20px;
# #     transition: border-color .15s, box-shadow .15s;
# #     margin-bottom: 8px;
# # }
# # .sess-card:hover {
# #     border-color: #94b8d8;
# #     box-shadow: 0 2px 8px rgba(0,0,0,.06);
# # }
# # .sess-card.active {
# #     border-color: var(--c-accent);
# #     border-width: 2px;
# #     padding: 11px 19px;          /* compensate 2px border */
# #     background: #f8fbff;
# # }

# # /* Session meta row */
# # .sess-meta {
# #     display: flex;
# #     align-items: center;
# #     gap: 16px;
# #     font-size: .82rem;
# #     color: var(--c-muted);
# # }
# # .sess-meta-item {
# #     display: flex;
# #     align-items: center;
# #     gap: 4px;
# # }
# # .sess-meta-item .q-icon { font-size: 16px !important; opacity: .6; }

# # /* Inline rename input */
# # .sess-name-input input {
# #     font-size: .95rem !important;
# #     font-weight: 600 !important;
# #     color: var(--c-text) !important;
# #     padding: 2px 0 !important;
# # }

# # /* Empty state */
# # .empty-state {
# #     padding: 80px 40px;
# #     text-align: center;
# # }
# # .empty-state .q-icon { opacity: .25; }

# # /* Sessions summary bar */
# # .sess-summary {
# #     display: flex;
# #     gap: 0;
# #     background: var(--c-card);
# #     border: 1px solid var(--c-border);
# #     border-radius: 8px;
# #     margin-bottom: 16px;
# #     overflow: hidden;
# # }
# # .sess-summary-item {
# #     display: flex;
# #     flex-direction: column;
# #     gap: 1px;
# #     padding: 16px 28px;
# #     border-right: 1px solid var(--c-border);
# #     min-width: 0;
# # }
# # .sess-summary-item:last-child { border-right: none; }
# # .sess-summary-item .val {
# #     font-size: 1.2rem;
# #     font-weight: 700;
# #     color: var(--c-primary);
# # }
# # .sess-summary-item .lbl {
# #     font-size: .7rem;
# #     color: var(--c-muted);
# #     text-transform: uppercase;
# #     letter-spacing: .5px;
# #     font-weight: 500;
# # }

# # /* Sessions toolbar */
# # .sess-toolbar {
# #     display: flex;
# #     align-items: center;
# #     gap: 12px;
# #     margin-bottom: 12px;
# # }

# # /* Footer hint */
# # .sess-footer {
# #     text-align: center;
# #     padding: 24px 0 8px;
# #     font-size: .78rem;
# #     color: var(--c-muted);
# #     opacity: .6;
# # }

# # /* ── Detail table ───────────────────────────────── */
# # .dtbl {
# #     width: 100%;
# #     border-collapse: collapse;
# #     font-size: .76rem;
# # }
# # .dtbl thead th {
# #     background: var(--c-bg);
# #     color: var(--c-primary);
# #     padding: 6px 10px;
# #     text-align: left;
# #     font-weight: 600;
# #     font-size: .7rem;
# #     border-bottom: 2px solid var(--c-border);
# #     white-space: nowrap;
# #     position: sticky; top: 0; z-index: 1;
# # }
# # .dtbl tbody td {
# #     padding: 4px 10px;
# #     border-bottom: 1px solid #f1f5f9;
# # }
# # .dtbl tbody tr:hover { background: #f0f5ff; }

# # /* ── Preset table ───────────────────────────────── */
# # .preset-tbl {
# #     width: 100%;
# #     border-collapse: collapse;
# #     font-size: .85rem;
# # }
# # .preset-tbl th {
# #     text-align: left;
# #     padding: 8px 12px;
# #     background: #f8fafc;
# #     border-bottom: 2px solid var(--c-border);
# #     font-weight: 600;
# #     color: var(--c-primary);
# # }
# # .preset-tbl td {
# #     padding: 8px 12px;
# #     border-bottom: 1px solid var(--c-border);
# # }
# # </style>
# # """


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Data model
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def _stats_to_dict(s: CleanlinessStats) -> Dict:
# #     """Convert CleanlinessStats to dict for DB storage."""
# #     return {
# #         "quality_pct": s.quality_pct, "total_cells": s.total_cells,
# #         "valid_cells": s.valid_cells, "empty_or_zero": s.empty_or_zero,
# #         "negative_values": s.negative_values, "above_threshold": s.above_threshold,
# #         "below_minimum": s.below_minimum, "below_80": s.below_80_nominal,
# #         "below_60": s.below_60_nominal, "below_40": s.below_40_nominal,
# #         "total_filtered": s.total_filtered,
# #         "min_value": s.min_value, "max_value": s.max_value,
# #         "mean_value": s.mean_value, "status": s.status,
# #     }


# # def _stats_from_db(d: Dict) -> CleanlinessStats:
# #     """Build a lightweight CleanlinessStats from DB row (no CellLocation lists)."""
# #     qp = d.get("quality_pct", 0)
# #     tc = d.get("total_cells", 0)
# #     return CleanlinessStats(
# #         total_cells=tc,
# #         valid_cells=d.get("valid_cells", 0),
# #         empty_or_zero=d.get("empty_or_zero", 0),
# #         negative_values=d.get("negative_values", 0),
# #         above_threshold=d.get("above_threshold", 0),
# #         below_minimum=d.get("below_minimum", 0),
# #         below_80_nominal=d.get("below_80", 0),
# #         below_60_nominal=d.get("below_60", 0),
# #         below_40_nominal=d.get("below_40", 0),
# #         total_filtered=d.get("total_filtered", 0),
# #         quality_pct=qp,
# #         min_value=d.get("min_value"),
# #         max_value=d.get("max_value"),
# #         mean_value=d.get("mean_value"),
# #         has_nominal=True,
# #     )


# # @dataclass
# # class FileAnalysis:
# #     filename: str
# #     grid_file: Optional[GridFile]  # None when loaded from DB meta (lazy)
# #     manufacturer: str
# #     pipe_type: str
# #     joint_type: str
# #     nominal_in: float
# #     minimum_mm: float = 0.0
# #     stats: Optional[CleanlinessStats] = None
# #     selected: bool = False
# #     file_id: Optional[int] = None

# #     def recalculate(self):
# #         """Full recalculate using grid data. Grid must be loaded."""
# #         if not self.grid_file:
# #             return
# #         nominal_mm = self.nominal_in * 25.4
# #         min_mm = self.minimum_mm if self.minimum_mm > 0 else None
# #         self.stats = calculate_stats_fast(
# #             self.grid_file.grid_data, nominal_mm, min_mm,
# #         )

# #     def recalculate_and_persist(self):
# #         """Recalculate stats and update DB."""
# #         self.recalculate()
# #         if self.stats and self.file_id:
# #             update_file_stats(self.file_id, _stats_to_dict(self.stats))

# #     def ensure_grid(self) -> bool:
# #         """Load grid from DB if not already loaded. Returns True if available."""
# #         if self.grid_file and self.grid_file.grid_data:
# #             return True
# #         if not self.file_id:
# #             return False
# #         data = load_file_grid(self.file_id)
# #         if not data:
# #             return False
# #         self.grid_file = GridFile(
# #             filename=data["filename"], filepath="",
# #             grid_data=data["grid_data"],
# #             rows=data["rows"], cols=data["cols"],
# #             file_size_kb=0,
# #             row_labels=data["row_labels"],
# #             col_labels=data["col_labels"],
# #         )
# #         return True

# #     def to_export_dict(self) -> Dict[str, Any]:
# #         s = self.stats
# #         gf = self.grid_file
# #         grid_size = gf.size_str if gf else f"{0}×{0}"
# #         return {
# #             "filename":              self.filename,
# #             "grid_size":             grid_size,
# #             "pipe_type":             PIPE_TYPE_CODES.get(self.pipe_type, self.pipe_type),
# #             "nominal_in":            self.nominal_in,
# #             "nominal_mm":            round(self.nominal_in * 25.4, 3),
# #             "quality_pct":           s.quality_pct    if s else 0,
# #             "status":                s.status         if s else "fail",
# #             "total_cells":           s.total_cells    if s else 0,
# #             "valid_cells":           s.valid_cells    if s else 0,
# #             "total_filtered":        s.total_filtered if s else 0,
# #             "empty_count":           s.empty_or_zero  if s else 0,
# #             "negative_count":        s.negative_values if s else 0,
# #             "above_threshold_count": s.above_threshold if s else 0,
# #             "below_minimum_count":   s.below_minimum  if s else 0,
# #             "min_value":             s.min_value      if s else None,
# #             "max_value":             s.max_value      if s else None,
# #             "mean_value":            s.mean_value     if s else None,
# #         }

# #     @property
# #     def size_str(self) -> str:
# #         if self.grid_file:
# #             return self.grid_file.size_str
# #         return "—"


# # class PageState:
# #     def __init__(self):
# #         self.files: List[FileAnalysis] = []
# #         self.presets: Dict = load_presets()
# #         self.manufacturer: str = get_manufacturers(self.presets)[0] if self.presets else "MR-6"
# #         self.sort_col: str = "filename"
# #         self.sort_asc: bool = True
# #         self.session_id: str = ""
# #         self.session_name: str = ""
# #         self.view: str = "sessions"

# #     def restore(self, session_id: str) -> bool:
# #         """Load a session from SQLite. Reads only metadata + cached stats (no grids)."""
# #         meta = get_session(session_id)
# #         if not meta:
# #             return False
# #         self.session_id = session_id
# #         self.session_name = meta.get("name", "")
# #         self.manufacturer = meta.get("manufacturer", self.manufacturer)
# #         self.files.clear()

# #         file_rows = load_session_meta(session_id)
# #         for fd in file_rows:
# #             # Build lightweight GridFile with no grid data (lazy loaded)
# #             gf = GridFile(
# #                 filename=fd["filename"], filepath="",
# #                 grid_data=[],  # empty — loaded on demand
# #                 rows=fd["rows"], cols=fd["cols"],
# #                 file_size_kb=fd["file_size_kb"],
# #                 row_labels=fd.get("row_labels", []),
# #                 col_labels=fd.get("col_labels", []),
# #             )
# #             fa = FileAnalysis(
# #                 filename=fd["filename"], grid_file=gf,
# #                 manufacturer=fd.get("manufacturer", self.manufacturer),
# #                 pipe_type=fd.get("pipe_type", "Main Tube"),
# #                 joint_type=fd.get("joint_type", "Slick"),
# #                 nominal_in=fd.get("nominal_in", 1.0),
# #                 minimum_mm=fd.get("minimum_mm", 0.0),
# #                 file_id=fd["file_id"],
# #                 stats=_stats_from_db(fd),
# #             )
# #             self.files.append(fa)
# #         return True

# #     def sorted_files(self) -> List[FileAnalysis]:
# #         rev = not self.sort_asc
# #         def key(fa):
# #             s = fa.stats
# #             m = {
# #                 "filename": fa.filename.lower(),
# #                 "pipe_type": fa.pipe_type,
# #                 "nominal":  fa.nominal_in,
# #                 "quality":  s.quality_pct if s else 0,
# #                 "status":   (0 if (s and s.status=="good") else 1 if (s and s.status=="warning") else 2),
# #                 "total":    s.total_cells if s else 0,
# #                 "valid":    s.valid_cells if s else 0,
# #                 "empty":    s.empty_or_zero if s else 0,
# #                 "above":    s.above_threshold if s else 0,
# #                 "below_min": s.below_minimum if s else 0,
# #                 "min_val":  s.min_value if s and s.min_value else 0,
# #                 "max_val":  s.max_value if s and s.max_value else 0,
# #                 "min_thres": fa.minimum_mm,
# #             }
# #             return m.get(self.sort_col, fa.filename.lower())
# #         return sorted(self.files, key=key, reverse=rev)

# #     @property
# #     def sel_count(self): return sum(1 for f in self.files if f.selected)
# #     @property
# #     def sel_files(self): return [f for f in self.files if f.selected]
# #     @property
# #     def all_sel(self): return len(self.files) > 0 and all(f.selected for f in self.files)


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Helpers
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def _notify(msg, type_="positive"):
# #     try: ui.notify(msg, type=type_, position="bottom", close_button=True)
# #     except RuntimeError: pass

# # def _badge(status):
# #     c = {"good": "badge-good", "warning": "badge-warning"}.get(status, "badge-fail")
# #     label = {"good": "GOOD", "warning": "WARN", "fail": "FAIL"}.get(status, status.upper())
# #     return f'<span class="badge {c}">{label}</span>'

# # def _qcolor(pct):
# #     if pct >= 90: return "var(--c-good)"
# #     if pct >= 80: return "var(--c-warn)"
# #     return "var(--c-fail)"

# # def _sep():
# #     ui.element("div").style("width:1px;height:24px;background:var(--c-border);flex-shrink:0")

# # def _gap(h=8):
# #     ui.element("div").style(f"height:{h}px")


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Page entry
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def create_page():
# #     state = PageState()

# #     # One-time migration from old JSON sessions
# #     try:
# #         n = migrate_json_sessions()
# #         if n > 0:
# #             print(f"Migrated {n} sessions from JSON to SQLite")
# #     except Exception:
# #         pass

# #     # Auto-restore most recent session
# #     sessions = list_sessions()
# #     if sessions:
# #         state.restore(sessions[0]["session_id"])
# #         if state.files:
# #             state.view = "inspector"

# #     ui.html(CUSTOM_CSS)

# #     # Body
# #     @ui.refreshable
# #     def body():
# #         if state.view == "sessions":
# #             _sessions_view(state, body)
# #         else:
# #             _inspector_view(state, body)

# #     with ui.element("div").classes("page-wrap"):
# #         # Header inside page-wrap = identical width
# #         with ui.element("div").classes("app-header"):
# #             ui.icon("assessment").style("font-size:22px;opacity:.85")
# #             ui.html('<span class="title">NDT Data Quality Inspector</span>')
# #             ui.html(f'<span class="ver">v{VERSION}</span>')

# #         body()


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Sessions View
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def _sessions_view(state, body_refresh):
# #     all_sessions = list_sessions()

# #     # ── Page header row ──────────────────────────────────────────────

# #     with ui.row().classes("w-full items-center justify-between"):
# #         with ui.row().classes("items-center gap-3"):
# #             ui.icon("folder_open").style("font-size:26px;color:var(--c-primary);opacity:.65")
# #             ui.label("Sessions").style(
# #                 "font-size:1.35rem;font-weight:700;color:var(--c-primary);letter-spacing:-.3px"
# #             )
# #         with ui.row().classes("gap-2"):
# #             ui.button("Manage Presets", icon="settings",
# #                       on_click=lambda: _show_presets_dialog(state)).props(
# #                 "outline dense color=grey-8 no-caps"
# #             ).style("min-width:148px")
# #             def _new():
# #                 with ui.dialog() as new_dlg, ui.card().style(
# #                     "padding:24px;min-width:380px"
# #                 ):
# #                     ui.label("New Session").style(
# #                         "font-size:1rem;font-weight:600;color:var(--c-text)"
# #                     )
# #                     _gap(8)
# #                     new_name = ui.input(
# #                         label="Session name",
# #                         value=f"Session {datetime.now().strftime('%b %d %H:%M')}",
# #                     ).props("dense outlined").style("width:100%")
# #                     _gap(4)
# #                     new_mfr = ui.select(
# #                         get_manufacturers(state.presets),
# #                         value=state.manufacturer,
# #                         label="Manufacturer",
# #                     ).props("dense outlined").style("width:100%")
# #                     _gap(12)
# #                     with ui.row().classes("w-full justify-end gap-2"):
# #                         ui.button("Cancel", on_click=new_dlg.close).props("flat dense no-caps")
# #                         def _create():
# #                             name = new_name.value.strip() or f"Session {datetime.now().strftime('%b %d %H:%M')}"
# #                             mfr = new_mfr.value
# #                             state.files.clear()
# #                             state.manufacturer = mfr
# #                             state.session_id = create_session(name, mfr)
# #                             state.session_name = name
# #                             state.view = "inspector"
# #                             new_dlg.close()
# #                             body_refresh.refresh()
# #                         ui.button("Create", icon="add", on_click=_create).props(
# #                             "unelevated dense color=primary no-caps"
# #                         )
# #                 new_dlg.open()
# #             ui.button("New Session", icon="add", on_click=_new).props(
# #                 "unelevated dense color=primary no-caps"
# #             ).style("min-width:148px")

# #     _gap(16)

# #     # ── Summary bar ──────────────────────────────────────────────────

# #     if all_sessions:
# #         total_files = sum(s["file_count"] for s in all_sessions)
# #         mfrs = set(s["manufacturer"] for s in all_sessions if s["manufacturer"])

# #         with ui.element("div").classes("sess-summary"):
# #             for val, lbl in [
# #                 (str(len(all_sessions)), "Sessions"),
# #                 (str(total_files), "Total Files"),
# #                 (", ".join(sorted(mfrs)) if mfrs else "—", "Manufacturers"),
# #             ]:
# #                 with ui.element("div").classes("sess-summary-item"):
# #                     ui.html(f'<span class="val">{val}</span>')
# #                     ui.html(f'<span class="lbl">{lbl}</span>')

# #     # ── Empty state ──────────────────────────────────────────────────

# #     if not all_sessions:
# #         with ui.element("div").classes("card empty-state"):
# #             ui.icon("content_paste_search", size="56px").style("color:var(--c-muted)")
# #             _gap(12)
# #             ui.label("No sessions yet").style(
# #                 "font-size:1.05rem;font-weight:600;color:var(--c-text)"
# #             )
# #             ui.label(
# #                 "Create a new session to start uploading and analysing UT scan data."
# #             ).style("font-size:.9rem;color:var(--c-muted);max-width:360px;margin:4px auto 0")
# #         return

# #     # ── Search + Sort toolbar ────────────────────────────────────────

# #     search_term = {"val": ""}
# #     sort_key = {"val": "newest"}

# #     @ui.refreshable
# #     def session_list():
# #         # Filter
# #         term = search_term["val"].strip().lower()
# #         filtered = all_sessions
# #         if term:
# #             filtered = [
# #                 s for s in all_sessions
# #                 if term in (s.get("name") or s["session_id"]).lower()
# #                 or term in s.get("manufacturer", "").lower()
# #             ]

# #         # Sort
# #         sk = sort_key["val"]
# #         if sk == "newest":
# #             filtered = sorted(filtered, key=lambda s: s["saved_at"] or "", reverse=True)
# #         elif sk == "oldest":
# #             filtered = sorted(filtered, key=lambda s: s["saved_at"] or "")
# #         elif sk == "name":
# #             filtered = sorted(filtered, key=lambda s: (s.get("name") or s["session_id"]).lower())
# #         elif sk == "files":
# #             filtered = sorted(filtered, key=lambda s: s["file_count"], reverse=True)

# #         if not filtered:
# #             ui.label("No sessions match your search.").style(
# #                 "color:var(--c-muted);padding:24px 0;font-size:.9rem"
# #             )
# #             return

# #         for sess in filtered[:30]:
# #             sid = sess["session_id"]
# #             name = sess.get("name") or f"Session {sid[:8]}"
# #             ts_raw = sess["saved_at"][:16].replace("T", " ") if sess["saved_at"] else ""
# #             fc = sess["file_count"]
# #             mfr = sess["manufacturer"]
# #             is_cur = sid == state.session_id

# #             with ui.element("div").classes("sess-card" + (" active" if is_cur else "")):
# #                 with ui.row().classes("w-full items-center justify-between"):

# #                     # Left: name + badge
# #                     with ui.row().classes("items-center gap-2").style("flex:1;min-width:0"):
# #                         name_inp = ui.input(value=name).props(
# #                             "dense borderless"
# #                         ).classes("sess-name-input").style("max-width:280px;flex:0 1 auto")

# #                         def _on_rename(s=sid, inp=name_inp):
# #                             new_name = inp.value.strip()
# #                             if new_name:
# #                                 rename_session(s, new_name)
# #                                 if s == state.session_id:
# #                                     state.session_name = new_name
# #                         name_inp.on("blur", lambda _, s=sid, inp=name_inp: _on_rename(s, inp))

# #                         if is_cur:
# #                             ui.html(
# #                                 '<span class="badge" style="background:var(--c-accent);'
# #                                 'color:#fff;font-size:.58rem;padding:2px 8px">ACTIVE</span>'
# #                             )

# #                     # Center: meta
# #                     with ui.element("div").classes("sess-meta"):
# #                         with ui.element("span").classes("sess-meta-item"):
# #                             ui.icon("description").style("font-size:15px")
# #                             ui.label(f"{fc} file{'s' if fc != 1 else ''}")
# #                         with ui.element("span").classes("sess-meta-item"):
# #                             ui.icon("precision_manufacturing").style("font-size:15px")
# #                             ui.label(mfr)
# #                         with ui.element("span").classes("sess-meta-item"):
# #                             ui.icon("schedule").style("font-size:15px")
# #                             ui.label(ts_raw)

# #                     # Right: actions
# #                     with ui.row().classes("gap-1 items-center").style("flex-shrink:0"):
# #                         def _open(s=sid):
# #                             if state.restore(s):
# #                                 state.view = "inspector"
# #                                 body_refresh.refresh()
# #                             else:
# #                                 _notify("Failed to load session", "negative")
# #                         ui.button("Open", icon="login", on_click=_open).props(
# #                             "flat dense color=primary no-caps"
# #                         )

# #                         def _confirm_del(s=sid, n=name, cur=is_cur):
# #                             with ui.dialog() as confirm_dlg, ui.card().style(
# #                                 "padding:24px;min-width:340px"
# #                             ):
# #                                 ui.label("Delete Session").style(
# #                                     "font-size:1rem;font-weight:600;color:var(--c-text)"
# #                                 )
# #                                 ui.label(f'Permanently delete "{n}"?').style(
# #                                     "font-size:.88rem;color:var(--c-muted);margin:8px 0 16px"
# #                                 )
# #                                 with ui.row().classes("w-full justify-end gap-2"):
# #                                     ui.button("Cancel", on_click=confirm_dlg.close).props(
# #                                         "flat dense no-caps"
# #                                     )
# #                                     def _do_del(ss=s, cc=cur):
# #                                         delete_session(ss)
# #                                         if cc:
# #                                             state.files.clear()
# #                                             state.session_id = ""
# #                                             state.session_name = ""
# #                                         confirm_dlg.close()
# #                                         body_refresh.refresh()
# #                                         _notify("Session deleted", "info")
# #                                     ui.button("Delete", icon="delete", on_click=_do_del).props(
# #                                         "flat dense color=red no-caps"
# #                                     )
# #                             confirm_dlg.open()

# #                         ui.button(icon="delete_outline", on_click=_confirm_del).props(
# #                             "flat dense round color=grey-6"
# #                         ).tooltip("Delete session")

# #         # Footer
# #         ui.html(
# #             '<div class="sess-footer">'
# #             'Click a session name to rename it · Data stored in '
# #             f'{get_data_dir()}</div>'
# #         )

# #     with ui.element("div").classes("sess-toolbar"):
# #         search_input = ui.input(placeholder="Search sessions...").props(
# #             'dense outlined clearable'
# #         ).style("flex:1;max-width:320px")
# #         def _on_search(e):
# #             search_term["val"] = (e.args if isinstance(e.args, str) else "") or ""
# #             session_list.refresh()
# #         search_input.on("update:model-value", _on_search)

# #         ui.element("div").style("flex:1")

# #         ui.label("Sort:").style("font-size:.82rem;color:var(--c-muted)")
# #         sort_select = ui.select(
# #             {"newest": "Newest first", "oldest": "Oldest first", "name": "Name", "files": "Most files"},
# #             value="newest",
# #         ).props("dense outlined").style("min-width:130px")
# #         def _on_sort(e):
# #             sort_key["val"] = e.args if isinstance(e.args, str) else (e.value if hasattr(e, 'value') else "newest")
# #             session_list.refresh()
# #         sort_select.on("update:model-value", _on_sort)

# #     session_list()


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Inspector View
# # # ═══════════════════════════════════════════════════════════════════════════════


# # def _inspector_view(state, body_refresh):

# #     @ui.refreshable
# #     def table_area():
# #         _render_table(state, table_area)

# #     # ── Row 1: Back + Session name + Mfr ─────────────────────────────

# #     with ui.row().classes("w-full items-center"):
# #         def _back():
# #             state.view = "sessions"
# #             body_refresh.refresh()
# #         ui.button(icon="arrow_back", on_click=_back).props("flat dense round")

# #         name_input = ui.input(
# #             value=state.session_name or f"Session {state.session_id[:8]}",
# #         ).props("dense borderless").style(
# #             "font-size:1.1rem;font-weight:600;color:var(--c-primary);min-width:200px;max-width:450px;flex:1"
# #         )
# #         def _save_name():
# #             state.session_name = name_input.value
# #             if state.session_id:
# #                 rename_session(state.session_id, name_input.value)
# #         name_input.on("blur", lambda _: _save_name())

# #         ui.element("div").style("flex:1")

# #         # Manufacturer (session-level, always visible)
# #         ui.label("Manufacturer").classes("toolbar-label")
# #         mfr_sel = ui.select(
# #             get_manufacturers(state.presets), value=state.manufacturer,
# #         ).props("dense outlined").classes("tb-select")
# #         def _mfr_change(e):
# #             state.manufacturer = e.value
# #             if state.session_id:
# #                 update_session_meta(state.session_id, manufacturer=e.value)
# #         mfr_sel.on_value_change(_mfr_change)

# #     _gap(8)

# #     # ── Toolbar ──────────────────────────────────────────────────────

# #     with ui.element("div").classes("toolbar-panel"):
# #         with ui.row().classes("w-full items-center gap-2 flex-wrap"):
# #             # Upload button
# #             def _open_upload_dlg():
# #                 _show_upload_dialog(state, body_refresh)
# #             ui.button("Upload", icon="upload_file", on_click=_open_upload_dlg).props(
# #                 "unelevated color=primary no-caps size=sm"
# #             )

# #             _sep()

# #             # Preset: Pipe + Joint → Apply
# #             ui.label("Preset").classes("toolbar-label")
# #             pt_sel = ui.select(get_pipe_types(), value="Main Tube").props("dense outlined").classes("tb-select")
# #             jt_sel = ui.select(get_joint_types("Main Tube"), value="Slick").props("dense outlined").classes("tb-select-sm")
# #             jt_sel.set_visibility(len(get_joint_types(pt_sel.value)) > 1)
# #             def _pt_change(e):
# #                 jts = get_joint_types(e.value)
# #                 jt_sel.options = jts
# #                 jt_sel.value = jts[0]
# #                 jt_sel.set_visibility(len(jts) > 1)
# #             pt_sel.on_value_change(_pt_change)

# #             def _apply():
# #                 targets = state.sel_files if state.sel_count > 0 else state.files
# #                 if not targets: _notify("No files", "warning"); return
# #                 pt, jt = pt_sel.value, jt_sel.value
# #                 nom = get_nominal(state.presets, state.manufacturer, pt, jt)
# #                 for fa in targets:
# #                     fa.pipe_type, fa.joint_type, fa.nominal_in = pt, jt, nom
# #                     fa.manufacturer = state.manufacturer
# #                     if fa.file_id:
# #                         update_file(fa.file_id, pipe_type=pt, joint_type=jt,
# #                                     nominal_in=nom, manufacturer=state.manufacturer)
# #                     fa.ensure_grid()
# #                     fa.recalculate_and_persist()
# #                 table_area.refresh()
# #                 _notify(f"Applied to {len(targets)} files")
# #             ui.button("Apply", icon="check", on_click=_apply).props(
# #                 "unelevated color=primary no-caps size=sm"
# #             ).tooltip("Apply to selected files (or all if none selected)")

# #             _sep()

# #             # Bulk min threshold
# #             ui.label("Bulk Min").classes("toolbar-label")
# #             min_inp = ui.number(value=0, step=0.1, min=0).props("dense outlined").classes("tb-num")
# #             def _set_min():
# #                 targets = state.sel_files if state.sel_count > 0 else state.files
# #                 if not targets: return
# #                 val = min_inp.value or 0.0
# #                 for fa in targets:
# #                     fa.minimum_mm = val
# #                     if fa.file_id:
# #                         update_file(fa.file_id, minimum_mm=val)
# #                     fa.ensure_grid()
# #                     fa.recalculate_and_persist()
# #                 table_area.refresh()
# #                 _notify(f"Min set to {val}mm for {len(targets)} files")
# #             ui.button("Set", on_click=_set_min).props("unelevated color=primary no-caps size=sm"
# #             ).tooltip("Set min threshold for selected files (or all)")

# #             # Spacer
# #             ui.element("div").style("flex:1")

# #             # Actions
# #             def _del_sel():
# #                 if state.sel_count == 0: _notify("Nothing selected", "warning"); return
# #                 n = state.sel_count
# #                 ids_to_del = [f.file_id for f in state.files if f.selected and f.file_id]
# #                 state.files = [f for f in state.files if not f.selected]
# #                 if ids_to_del:
# #                     delete_files(ids_to_del)
# #                 table_area.refresh()
# #                 body_refresh.refresh()
# #                 _notify(f"Deleted {n} files")
# #             ui.button("Delete", icon="delete", on_click=_del_sel).props(
# #                 "flat color=red no-caps size=sm"
# #             ).tooltip("Delete selected files")

# #             _sep()

# #             def _exp_xl():
# #                 if not state.files: _notify("No files", "warning"); return
# #                 data = [fa.to_export_dict() for fa in state.files]
# #                 out = Path(tempfile.mkdtemp()) / "ndt_report.xlsx"
# #                 export_to_excel(data, out)
# #                 ui.download(str(out), "ndt_report.xlsx")
# #             def _exp_pdf():
# #                 if not state.files: _notify("No files", "warning"); return
# #                 data = [fa.to_export_dict() for fa in state.files]
# #                 out = Path(tempfile.mkdtemp()) / "ndt_report.pdf"
# #                 export_to_pdf(data, out)
# #                 ui.download(str(out), "ndt_report.pdf")
# #             ui.button("Excel", icon="table_chart", on_click=_exp_xl).props("outline no-caps size=sm")
# #             ui.button("PDF", icon="picture_as_pdf", on_click=_exp_pdf).props("outline no-caps size=sm")

# #             _sep()

# #             ui.button("Presets", icon="tune",
# #                       on_click=lambda: _show_presets_dialog(state)).props("outline no-caps size=sm")

# #     _gap(8)

# #     # ── Table or empty state ─────────────────────────────────────────

# #     if not state.files:
# #         with ui.element("div").classes("card empty-state"):
# #             ui.icon("upload_file", size="48px").style("color:var(--c-muted)")
# #             _gap(8)
# #             ui.label("Upload CSV or Excel files to begin analysis").style(
# #                 "font-size:.92rem;color:var(--c-muted)"
# #             )
# #     else:
# #         # Summary line
# #         n = len(state.files)
# #         avg_q = sum((f.stats.quality_pct if f.stats else 0) for f in state.files) / n
# #         good = sum(1 for f in state.files if f.stats and f.stats.status == "good")
# #         warn = sum(1 for f in state.files if f.stats and f.stats.status == "warning")
# #         fail_ = sum(1 for f in state.files if f.stats and f.stats.status == "fail")
# #         sel_txt = f" · <b>{state.sel_count}</b> selected" if state.sel_count else ""
# #         ui.html(
# #             f'<div style="padding:4px 0;font-size:.82rem;color:var(--c-muted)">'
# #             f'<b>{n}</b> files · '
# #             f'Avg <b style="color:{_qcolor(avg_q)}">{avg_q:.1f}%</b> · '
# #             f'<span style="color:var(--c-good)">✓ {good}</span> · '
# #             f'<span style="color:var(--c-warn)">⚠ {warn}</span> · '
# #             f'<span style="color:var(--c-fail)">✗ {fail_}</span>'
# #             f'{sel_txt}</div>'
# #         )

# #         table_area()


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # File Table
# # # ═══════════════════════════════════════════════════════════════════════════════

# # # Cell style shorthand
# # _CS = "font-size:.72rem;text-align:center"

# # # Balanced grid columns with gap
# # _COLS = (
# #     "30px 24px "              # ☐  #
# #     "minmax(60px,1fr) "       # Filename (proportional, not dominant)
# #     "36px 52px "              # Type  Nom
# #     "52px 64px "              # Quality  Status (wider for WARNING)
# #     "50px 48px 44px 42px "    # Total Valid Empty High
# #     "38px "                   # <Min
# #     "42px 42px "              # Min  Max
# #     "50px "                   # Thres (editable)
# #     "28px"                    # eye
# # )
# # _COL_GAP = "column-gap:4px;"
# # _HDRS = [
# #     ("Filename",  "filename"),
# #     ("Type",      "pipe_type"),
# #     ("Nom",       "nominal"),
# #     ("Quality",   "quality"),
# #     ("Status",    "status"),
# #     ("Total",     "total"),
# #     ("Valid",     "valid"),
# #     ("Empty",     "empty"),
# #     ("High",      "above"),
# #     ("<Min",      "below_min"),
# #     ("Min",       "min_val"),
# #     ("Max",       "max_val"),
# #     ("Thres",     "min_thres"),
# # ]


# # def _render_table(state, tbl_refresh):
# #     if not state.files:
# #         return

# #     files = state.sorted_files()

# #     with ui.element("div").classes("card").style("padding:0;overflow:hidden"):

# #         # ── Header ───────────────────────────────────────────────────
# #         with ui.element("div").classes("tbl-header").style(
# #             f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
# #         ):
# #             def _toggle_all(e):
# #                 for f in state.files: f.selected = e.value
# #                 tbl_refresh.refresh()
# #             ui.checkbox(value=state.all_sel, on_change=_toggle_all).props("dark dense")
# #             ui.label("#").style("font-size:.68rem;text-align:center;font-weight:600")

# #             for label, cid in _HDRS:
# #                 arrow = ""
# #                 if state.sort_col == cid:
# #                     arrow = " ▲" if state.sort_asc else " ▼"
# #                 def _sort(c=cid):
# #                     if state.sort_col == c: state.sort_asc = not state.sort_asc
# #                     else: state.sort_col = c; state.sort_asc = True
# #                     tbl_refresh.refresh()
# #                 ui.label(f"{label}{arrow}").style(
# #                     "font-size:.68rem;font-weight:600;cursor:pointer;text-align:center;"
# #                     "user-select:none;white-space:nowrap"
# #                 ).on("click", _sort)

# #             ui.label("")  # eye placeholder

# #         # ── Body rows ────────────────────────────────────────────────
# #         for idx, fa in enumerate(files):
# #             s = fa.stats
# #             q = s.quality_pct if s else 0
# #             status = s.status if s else "fail"
# #             bg = "#eff6ff" if fa.selected else ("#f8fafc" if idx % 2 else "#fff")

# #             with ui.element("div").style(
# #                 f"display:grid;grid-template-columns:{_COLS};{_COL_GAP}"
# #                 f"align-items:center;padding:0 8px;min-height:32px;"
# #                 f"border-bottom:1px solid var(--c-border);background:{bg}"
# #             ):
# #                 def _tog(f=fa):
# #                     def cb(e): f.selected = e.value; tbl_refresh.refresh()
# #                     return cb
# #                 ui.checkbox(value=fa.selected, on_change=_tog(fa)).props("dense")
# #                 ui.label(str(idx+1)).style("font-size:.7rem;color:var(--c-muted);text-align:center")

# #                 # Filename → detail
# #                 def _det(f=fa):
# #                     def go(): _show_detail(f, state)
# #                     return go
# #                 ui.label(fa.filename).style(
# #                     "font-size:.74rem;font-weight:500;cursor:pointer;color:var(--c-accent);"
# #                     "overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
# #                 ).on("click", _det(fa))

# #                 ui.label(PIPE_TYPE_CODES.get(fa.pipe_type, "?")).style(_CS)
# #                 ui.label(f'{fa.nominal_in:.3f}"').style(_CS)
# #                 ui.label(f"{q:.1f}%").style(
# #                     f"font-size:.74rem;font-weight:700;text-align:center;color:{_qcolor(q)}"
# #                 )
# #                 ui.html(_badge(status)).style("text-align:center")

# #                 # Numeric columns
# #                 for v in [s.total_cells if s else 0, s.valid_cells if s else 0,
# #                           s.empty_or_zero if s else 0, s.above_threshold if s else 0]:
# #                     ui.label(str(v)).style(_CS)

# #                 # Below Min count (highlighted when >0)
# #                 bm = s.below_minimum if s else 0
# #                 ui.label(str(bm)).style(
# #                     _CS + (";color:var(--c-fail);font-weight:600" if bm > 0 else "")
# #                 )

# #                 # Grid Min / Max
# #                 for v in [s.min_value if s else None, s.max_value if s else None]:
# #                     ui.label(f"{v:.1f}" if v is not None else "—").style(_CS)

# #                 # Inline editable min threshold per file
# #                 min_inp = ui.number(
# #                     value=fa.minimum_mm if fa.minimum_mm > 0 else None,
# #                     placeholder="—",
# #                 ).props("dense borderless").style(
# #                     "width:100%;font-size:.7rem;text-align:center"
# #                 ).classes("inline-min")
# #                 def _min_commit(f=fa, inp=min_inp):
# #                     val = inp.value or 0.0
# #                     if val == f.minimum_mm:
# #                         return
# #                     f.minimum_mm = val
# #                     if f.file_id:
# #                         update_file(f.file_id, minimum_mm=val)
# #                     f.ensure_grid()
# #                     f.recalculate_and_persist()
# #                     tbl_refresh.refresh()
# #                 min_inp.on("blur", lambda _, f=fa, inp=min_inp: _min_commit(f, inp))
# #                 min_inp.on("keydown.enter", lambda _, f=fa, inp=min_inp: _min_commit(f, inp))

# #                 # Detail button
# #                 ui.button(icon="visibility", on_click=_det(fa)).props(
# #                     "flat dense round size=xs color=primary"
# #                 )

# #         # ── Footer ───────────────────────────────────────────────────
# #         with ui.element("div").style(
# #             "display:flex;align-items:center;gap:8px;padding:5px 10px;"
# #             "background:#f8fafc;border-top:1px solid var(--c-border)"
# #         ):
# #             def _sa():
# #                 for f in state.files: f.selected = True
# #                 tbl_refresh.refresh()
# #             def _sn():
# #                 for f in state.files: f.selected = False
# #                 tbl_refresh.refresh()
# #             ui.button("All", on_click=_sa).props("flat dense size=sm no-caps")
# #             ui.button("None", on_click=_sn).props("flat dense size=sm no-caps")
# #             ui.label(f"{state.sel_count} of {len(state.files)} selected").style(
# #                 "font-size:.74rem;color:var(--c-muted)"
# #             )

# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Upload Dialog — Robust multi-file upload in isolated dialog
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def _show_upload_dialog(state, body_refresh):
# #     """Separate dialog for file upload. The upload widget lives here so
# #     body_refresh never destroys it mid-upload. Files are collected,
# #     processed, and only then the main view refreshes once."""

# #     upload_log = []  # [(filename, status, message)]

# #     with ui.dialog().props("persistent") as dlg, ui.card().style(
# #         "width:560px;max-width:95vw;padding:20px"
# #     ):
# #         ui.label("Upload Files").style(
# #             "font-size:1rem;font-weight:600;color:var(--c-text)"
# #         )
# #         ui.label(
# #             "Select CSV or Excel files. Files are auto-processed on upload."
# #         ).style("font-size:.82rem;color:var(--c-muted);margin-bottom:12px")

# #         @ui.refreshable
# #         def log_area():
# #             if upload_log:
# #                 with ui.element("div").style(
# #                     "max-height:340px;overflow-y:auto;border:1px solid var(--c-border);"
# #                     "border-radius:6px;padding:8px 12px;margin-top:10px;width:100%"
# #                 ):
# #                     for fname, status, msg in upload_log:
# #                         if status == "ok":
# #                             icon, color = "check_circle", "var(--c-good)"
# #                         elif status == "error":
# #                             icon, color = "error", "var(--c-fail)"
# #                         else:
# #                             icon, color = "hourglass_empty", "var(--c-muted)"
# #                         with ui.element("div").style(
# #                             "display:flex;align-items:center;gap:8px;width:100%;"
# #                             "padding:4px 0;border-bottom:1px solid #f0f0f0"
# #                         ):
# #                             ui.icon(icon).style(f"font-size:16px;color:{color};flex-shrink:0")
# #                             ui.label(fname).style(
# #                                 "font-size:.8rem;flex:1;overflow:hidden;"
# #                                 "text-overflow:ellipsis;white-space:nowrap"
# #                             )
# #                             ui.label(msg).style(
# #                                 f"font-size:.75rem;color:{color};flex-shrink:0;min-width:60px;text-align:right"
# #                             )

# #                 ok_count = sum(1 for _, s, _ in upload_log if s == "ok")
# #                 err_count = sum(1 for _, s, _ in upload_log if s == "error")
# #                 summary = f"{ok_count} loaded"
# #                 if err_count:
# #                     summary += f", {err_count} errors"
# #                 ui.label(summary).style(
# #                     "font-size:.78rem;color:var(--c-muted);margin-top:6px"
# #                 )

# #         async def _on_upload(e: events.UploadEventArguments):
# #             fname = e.name
# #             try:
# #                 content = e.content.read()
# #                 gf = parse_file_bytes(fname, content)
# #                 if not gf.is_valid:
# #                     upload_log.append((fname, "error", gf.error or "Parse error"))
# #                     log_area.refresh()
# #                     return

# #                 pt = detect_pipe_type(fname) or "Main Tube"
# #                 jt = detect_joint_type(fname) or ("Standard" if pt != "Main Tube" else "Slick")
# #                 nom = get_nominal(state.presets, state.manufacturer, pt, jt)

# #                 nominal_mm = nom * 25.4
# #                 stats = calculate_stats_fast(gf.grid_data, nominal_mm, None)
# #                 stats_d = _stats_to_dict(stats)

# #                 fid = add_file(
# #                     state.session_id, fname, gf.grid_data,
# #                     gf.row_labels, gf.col_labels, gf.rows, gf.cols,
# #                     gf.file_size_kb, manufacturer=state.manufacturer,
# #                     pipe_type=pt, joint_type=jt, nominal_in=nom,
# #                     stats=stats_d,
# #                 )

# #                 fa = FileAnalysis(
# #                     filename=fname, grid_file=gf,
# #                     manufacturer=state.manufacturer,
# #                     pipe_type=pt, joint_type=jt, nominal_in=nom,
# #                     file_id=fid, stats=stats,
# #                 )
# #                 state.files.append(fa)
# #                 upload_log.append((fname, "ok", f"{gf.rows}×{gf.cols}"))
# #             except Exception as ex:
# #                 upload_log.append((fname, "error", str(ex)[:60]))

# #             log_area.refresh()

# #         ui.upload(
# #             on_upload=_on_upload, auto_upload=True, multiple=True,
# #         ).props(
# #             'accept=".csv,.xlsx,.xls" color=primary label="Choose Files" flat'
# #         ).style("width:100%").classes("upload-dlg-widget")

# #         log_area()

# #         _gap(12)

# #         with ui.row().classes("w-full justify-end"):
# #             def _close():
# #                 dlg.close()
# #                 if upload_log:
# #                     ok_count = sum(1 for _, s, _ in upload_log if s == "ok")
# #                     err_count = sum(1 for _, s, _ in upload_log if s == "error")
# #                     msg = f"Added {ok_count} files"
# #                     if err_count:
# #                         msg += f", {err_count} errors"
# #                     _notify(msg, "positive" if err_count == 0 else "warning")
# #                 body_refresh.refresh()
# #             ui.button("Done", on_click=_close).props(
# #                 "unelevated color=primary no-caps"
# #             ).style("min-width:80px")

# #     dlg.open()


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Detail Dialog — Problem Cells + Breakdown (no grid tab)
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def _show_detail(fa, state):
# #     s = fa.stats
# #     if not s:
# #         _notify("No data", "warning"); return

# #     # Load grid and do full calculation (with CellLocations) for detail view
# #     if not fa.ensure_grid():
# #         _notify("Could not load grid data", "negative"); return

# #     nominal_mm = fa.nominal_in * 25.4
# #     min_mm = fa.minimum_mm if fa.minimum_mm > 0 else None
# #     full_stats = calculate_cleanliness(
# #         fa.grid_file.grid_data, nominal_mm, min_mm,
# #         fa.grid_file.row_labels, fa.grid_file.col_labels,
# #     )
# #     s = full_stats

# #     with ui.dialog() as dlg, ui.card().style(
# #         "width:920px;max-width:95vw;max-height:90vh;padding:0;overflow:hidden;"
# #         "display:flex;flex-direction:column"
# #     ):
# #         # ── Header ───────────────────────────────────────────────────
# #         with ui.element("div").style(
# #             "background:var(--c-primary);color:#fff;padding:14px 20px;"
# #             "display:flex;align-items:center;justify-content:space-between;flex-shrink:0"
# #         ):
# #             with ui.column().classes("gap-0"):
# #                 ui.label(fa.filename).style("font-size:1rem;font-weight:600")
# #                 meta_parts = [
# #                     PIPE_TYPE_CODES.get(fa.pipe_type, fa.pipe_type),
# #                     f'{fa.nominal_in:.3f}" ({nominal_mm:.1f}mm)',
# #                     fa.size_str,
# #                 ]
# #                 if fa.minimum_mm > 0:
# #                     meta_parts.append(f"Min: {fa.minimum_mm:.1f}mm")
# #                 ui.label(" · ".join(meta_parts)).style(
# #                     "font-size:.78rem;opacity:.7"
# #                 )
# #             ui.button(icon="close", on_click=dlg.close).props("flat dense round dark")

# #         # ── Scrollable body ──────────────────────────────────────────
# #         with ui.scroll_area().style("flex:1;padding:16px 20px"):

# #             # Stats grid
# #             stats_data = [
# #                 ("Quality",    f"{s.quality_pct:.1f}%", _qcolor(s.quality_pct)),
# #                 ("Total",      f"{s.total_cells:,}",    "var(--c-primary)"),
# #                 ("Valid",      f"{s.valid_cells:,}",     "var(--c-good)"),
# #                 ("Filtered",   f"{s.total_filtered:,}",  "var(--c-fail)"),
# #                 ("Empty",      f"{s.empty_or_zero:,}",   "var(--c-muted)"),
# #                 ("Negative",   f"{s.negative_values:,}", "var(--c-warn)"),
# #                 ("Above Max",  f"{s.above_threshold:,}", "var(--c-warn)"),
# #                 ("Below Min",  f"{s.below_minimum:,}",   "var(--c-fail)"),
# #             ]
# #             if s.min_value is not None:
# #                 stats_data.extend([
# #                     ("Min Value",  f"{s.min_value:.2f}",  "var(--c-text)"),
# #                     ("Max Value",  f"{s.max_value:.2f}",  "var(--c-text)"),
# #                     ("Mean",       f"{s.mean_value:.2f}", "var(--c-text)"),
# #                 ])

# #             with ui.element("div").style(
# #                 "display:grid;grid-template-columns:repeat(auto-fill,minmax(90px,1fr));"
# #                 "gap:8px;margin-bottom:16px"
# #             ):
# #                 for lbl, val, clr in stats_data:
# #                     with ui.element("div").style(
# #                         "background:var(--c-bg);border:1px solid var(--c-border);"
# #                         "border-radius:6px;padding:8px 6px;text-align:center"
# #                     ):
# #                         ui.label(val).style(
# #                             f"font-size:1.05rem;font-weight:700;color:{clr}"
# #                         )
# #                         ui.label(lbl).style(
# #                             "font-size:.65rem;color:var(--c-muted);margin-top:1px"
# #                         )

# #             # Tabs
# #             with ui.tabs().props("dense inline-label no-caps active-color=primary indicator-color=primary").classes("w-full") as tabs:
# #                 t_prob = ui.tab("Problems", icon="warning")
# #                 t_break = ui.tab("Breakdown", icon="analytics")

# #             with ui.tab_panels(tabs, value=t_prob).classes("w-full"):
# #                 with ui.tab_panel(t_prob).style("padding:12px 0"):
# #                     _tab_problems(s)
# #                 with ui.tab_panel(t_break).style("padding:12px 0"):
# #                     _tab_breakdown(fa, s)

# #     dlg.open()


# # def _tab_problems(s):
# #     if not s.problem_cells:
# #         with ui.element("div").style("text-align:center;padding:32px"):
# #             ui.icon("check_circle", size="40px").style("color:var(--c-good)")
# #             ui.label("No problem cells found").style(
# #                 "color:var(--c-muted);margin-top:6px;font-size:.88rem"
# #             )
# #         return

# #     groups = {}
# #     for pc in s.problem_cells:
# #         groups.setdefault(pc.issue, []).append(pc)

# #     labels_map = {
# #         "empty":     ("Empty / Zero",     "var(--c-muted)",  "radio_button_unchecked"),
# #         "negative":  ("Negative Values",  "var(--c-warn)",   "remove_circle_outline"),
# #         "above":     ("Above Max (>120%)", "var(--c-warn)",  "arrow_upward"),
# #         "below_min": ("Below Minimum",    "var(--c-fail)",   "arrow_downward"),
# #     }

# #     # Summary chips
# #     with ui.element("div").style(
# #         "display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px"
# #     ):
# #         for k, (lbl, clr, ico) in labels_map.items():
# #             cnt = len(groups.get(k, []))
# #             if cnt == 0:
# #                 continue
# #             with ui.element("div").style(
# #                 f"display:flex;align-items:center;gap:4px;padding:4px 10px;"
# #                 f"background:var(--c-bg);border:1px solid var(--c-border);border-radius:6px"
# #             ):
# #                 ui.icon(ico).style(f"font-size:16px;color:{clr}")
# #                 ui.label(f"{cnt}").style(f"font-size:.85rem;font-weight:700;color:{clr}")
# #                 ui.label(lbl).style("font-size:.75rem;color:var(--c-muted)")

# #     # Expandable sections
# #     for k, (lbl, clr, ico) in labels_map.items():
# #         cells = groups.get(k, [])
# #         if not cells:
# #             continue
# #         with ui.expansion(
# #             f"{lbl} ({len(cells)})", icon=ico,
# #         ).classes("w-full mb-1").props(
# #             "dense header-class=text-weight-medium"
# #             + (" default-opened" if k != "empty" else "")
# #         ):
# #             _cell_table(cells)


# # def _cell_table(cells):
# #     h = ['<div style="max-height:260px;overflow:auto"><table class="dtbl"><thead><tr>',
# #          '<th>Row</th><th>Col</th><th>Value (mm)</th><th>Issue</th>',
# #          '</tr></thead><tbody>']
# #     for c in cells[:500]:
# #         v = f"{c.value:.3f}" if c.value else "—"
# #         h.append(f"<tr><td>{c.row_pos}</td><td>{c.col_pos}</td><td>{v}</td><td>{c.issue}</td></tr>")
# #     if len(cells) > 500:
# #         h.append(f'<tr><td colspan="4" style="text-align:center;color:var(--c-muted);padding:8px">…{len(cells)-500} more</td></tr>')
# #     h.append("</tbody></table></div>")
# #     ui.html("".join(h))


# # def _tab_breakdown(fa, s):
# #     nom = fa.nominal_in * 25.4
# #     if not s.has_nominal or nom <= 0:
# #         ui.label("Set nominal thickness to see breakdown").style(
# #             "color:var(--c-muted);padding:20px;font-size:.88rem"
# #         )
# #         return

# #     # Breakdown chips
# #     with ui.element("div").style(
# #         "display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px"
# #     ):
# #         for lbl, cnt, clr in [
# #             ("<80% nominal", s.below_80_nominal, "var(--c-warn)"),
# #             ("<60% nominal", s.below_60_nominal, "var(--c-fail)"),
# #             ("<40% nominal", s.below_40_nominal, "#991b1b"),
# #         ]:
# #             pct = f" ({cnt/s.valid_cells*100:.1f}%)" if s.valid_cells else ""
# #             with ui.element("div").style(
# #                 f"display:flex;align-items:center;gap:6px;padding:6px 12px;"
# #                 f"background:var(--c-bg);border:1px solid var(--c-border);border-radius:6px"
# #             ):
# #                 ui.label(f"{cnt:,}").style(f"font-size:.95rem;font-weight:700;color:{clr}")
# #                 ui.label(f"{lbl}{pct}").style("font-size:.78rem;color:var(--c-muted)")

# #     # Expandable tables
# #     for lbl, cells, thresh, opened in [
# #         ("<80%", s.cells_below_80, nom * .8, False),
# #         ("<60%", s.cells_below_60, nom * .6, False),
# #         ("<40%", s.cells_below_40, nom * .4, True),
# #     ]:
# #         if not cells:
# #             continue
# #         with ui.expansion(
# #             f"{lbl} nominal: {len(cells)} cells (< {thresh:.2f}mm)",
# #             icon="analytics",
# #         ).classes("w-full mb-1").props(
# #             "dense header-class=text-weight-medium"
# #             + (" default-opened" if opened else "")
# #         ):
# #             h = ['<div style="max-height:260px;overflow:auto"><table class="dtbl"><thead><tr>',
# #                  '<th>Row</th><th>Col</th><th>Value (mm)</th><th>% of Nominal</th>',
# #                  '</tr></thead><tbody>']
# #             for c in cells[:500]:
# #                 pct = c.value / nom * 100
# #                 h.append(
# #                     f"<tr><td>{c.row_pos}</td><td>{c.col_pos}</td>"
# #                     f"<td>{c.value:.3f}</td>"
# #                     f'<td style="color:{_qcolor(pct)};font-weight:600">{pct:.1f}%</td></tr>'
# #                 )
# #             if len(cells) > 500:
# #                 h.append(f'<tr><td colspan="4" style="text-align:center;color:var(--c-muted);padding:8px">…{len(cells)-500} more</td></tr>')
# #             h.append("</tbody></table></div>")
# #             ui.html("".join(h))


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Presets Management Dialog
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def _show_presets_dialog(state):
# #     with ui.dialog() as dlg, ui.card().style(
# #         "width:700px;max-width:95vw;max-height:90vh;overflow:auto;padding:20px"
# #     ):
# #         @ui.refreshable
# #         def content():
# #             ui.label("Manage Presets").style("font-size:1.1rem;font-weight:700;color:var(--c-primary)")
# #             ui.label(
# #                 "Edit manufacturer nominal wall thicknesses. Built-in manufacturers cannot be deleted."
# #             ).style("font-size:.82rem;color:var(--c-muted);margin-bottom:12px")

# #             # Add new
# #             with ui.row().classes("items-center gap-2 mb-3"):
# #                 new_name = ui.input(placeholder="New manufacturer name").props("dense outlined").style("min-width:180px")
# #                 def _add():
# #                     name = new_name.value.strip()
# #                     if not name: _notify("Enter a name", "warning"); return
# #                     if name in state.presets: _notify("Already exists", "warning"); return
# #                     add_manufacturer(state.presets, name)
# #                     save_presets(state.presets)
# #                     content.refresh()
# #                     _notify(f"Added {name}")
# #                 ui.button("Add", icon="add", on_click=_add).props("dense unelevated color=primary size=sm")

# #             # Each manufacturer
# #             for mfr_name in list(state.presets.keys()):
# #                 mfr_data = state.presets[mfr_name]
# #                 is_builtin = mfr_name in BUILT_IN_MANUFACTURERS

# #                 with ui.expansion(
# #                     mfr_name + (" (built-in)" if is_builtin else ""), icon="factory"
# #                 ).classes("w-full mb-2").props("dense"):

# #                     # Current values table
# #                     p = ['<table class="preset-tbl"><thead><tr>',
# #                          '<th>Pipe Type</th><th>Joint</th><th>Nominal (in)</th><th>Ext Dia (in)</th>',
# #                          '</tr></thead><tbody>']
# #                     for pt_name, joints in mfr_data.items():
# #                         for jt_name, vals in joints.items():
# #                             p.append(
# #                                 f"<tr><td>{pt_name}</td><td>{jt_name}</td>"
# #                                 f"<td>{vals.get('nominal_wall_in','?')}</td>"
# #                                 f"<td>{vals.get('external_diameter_in','?')}</td></tr>"
# #                             )
# #                     p.append("</tbody></table>")
# #                     ui.html("".join(p))

# #                     _gap()

# #                     # Edit fields
# #                     ui.label("Edit").style("font-size:.82rem;font-weight:600;color:var(--c-primary)")
# #                     for pt_name in list(mfr_data.keys()):
# #                         for jt_name in list(mfr_data[pt_name].keys()):
# #                             cur = mfr_data[pt_name][jt_name]
# #                             with ui.row().classes("items-center gap-2 mb-1"):
# #                                 ui.label(f"{PIPE_TYPE_CODES.get(pt_name, pt_name)} / {jt_name}").style(
# #                                     "font-size:.82rem;min-width:100px"
# #                                 )
# #                                 ni = ui.number(value=cur.get("nominal_wall_in", 1.0),
# #                                                step=0.001, min=0, label="Nom").props("dense outlined").style("width:100px")
# #                                 di = ui.number(value=cur.get("external_diameter_in", 21.25),
# #                                                step=0.01, min=0, label="Dia").props("dense outlined").style("width:100px")
# #                                 def _sv(m=mfr_name, p2=pt_name, j=jt_name, n=ni, d=di):
# #                                     state.presets[m][p2][j]["nominal_wall_in"] = n.value
# #                                     state.presets[m][p2][j]["external_diameter_in"] = d.value
# #                                     save_presets(state.presets)
# #                                     _notify(f"Saved {m} {PIPE_TYPE_CODES.get(p2,p2)}/{j}")
# #                                 ui.button(icon="save", on_click=_sv).props("flat dense round size=sm color=primary")

# #                     if not is_builtin:
# #                         _gap()
# #                         def _del_mfr(m=mfr_name):
# #                             delete_manufacturer(state.presets, m)
# #                             save_presets(state.presets)
# #                             content.refresh()
# #                             _notify(f"Deleted {m}")
# #                         ui.button(f"Delete {mfr_name}", icon="delete", on_click=_del_mfr).props(
# #                             "flat dense color=red size=sm"
# #                         )

# #         content()
# #         _gap(12)
# #         with ui.row().classes("w-full justify-end"):
# #             ui.button("Close", on_click=dlg.close).props("flat dense")

# #     dlg.open()


# # # ═══════════════════════════════════════════════════════════════════════════════
# # # Entry point
# # # ═══════════════════════════════════════════════════════════════════════════════

# # def run():
# #     @ui.page("/")
# #     def index():
# #         create_page()

# #     ui.run(
# #         title=f"NDT Inspector v{VERSION}",
# #         port=8090,
# #         reload=False,
# #         show=False,
# #         favicon="",
# #         storage_secret="ndt-inspector-v2",
# #     )










"""
NDT Data Quality Inspector v2.0

Clean architecture — sessions, sortable table, preset management,
detail dialogs, batch controls, export.
"""

import sys
from nicegui import ui

from ui_styles import CUSTOM_CSS
from ui_common import VERSION  # re-exported for main.py
from models import PageState
from core.storage import list_sessions, migrate_json_sessions
from views.sessions import sessions_view
from views.inspector import inspector_view


def create_page():
    state = PageState()

    # One-time migration from old JSON sessions
    try:
        n = migrate_json_sessions()
        if n > 0:
            print(f"Migrated {n} sessions from JSON to SQLite")
    except Exception:
        pass

    # Auto-restore most recent session
    sessions = list_sessions()
    if sessions:
        state.restore(sessions[0]["session_id"])
        if state.files:
            state.view = "inspector"

    ui.html(CUSTOM_CSS)

    @ui.refreshable
    def body():
        if state.view == "sessions":
            sessions_view(state, body)
        else:
            inspector_view(state, body)

    with ui.element("div").classes("page-wrap"):
        with ui.element("div").classes("app-header"):
            ui.icon("assessment").style("font-size:28px;opacity:.85")
            ui.html('<span class="title">NDT Data Quality Inspector</span>')
            ui.html(f'<span class="ver">v{VERSION}</span>')

        body()


def run():
    @ui.page("/")
    def index():
        create_page()

    is_frozen = getattr(sys, 'frozen', False)

    if is_frozen:
        # Packaged exe — follow NiceGUI's official recommendation
        from nicegui import native
        ui.run(
            title=f"NDT Inspector v{VERSION}",
            port=native.find_open_port(),
            reload=False,
            show=True,
            favicon="",
            storage_secret="ndt-inspector-v2",
        )
    else:
        # Development mode
        ui.run(
            title=f"NDT Inspector v{VERSION}",
            port=8090,
            reload=False,
            show=False,
            favicon="",
            storage_secret="ndt-inspector-v2",
        )