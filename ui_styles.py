# """All CSS styles for the NDT Inspector UI."""

# CUSTOM_CSS = """
# <style>
# * { box-sizing: border-box; }
# :root {
#     --c-primary: #1e3a5f;
#     --c-primary-lt: #2a5a8f;
#     --c-accent: #3b82f6;
#     --c-good: #16a34a;
#     --c-warn: #d97706;
#     --c-fail: #dc2626;
#     --c-bg: #f1f5f9;
#     --c-card: #ffffff;
#     --c-border: #e2e8f0;
#     --c-text: #1e293b;
#     --c-muted: #64748b;
# }
# body { background: var(--c-bg) !important; font-family: 'Inter', system-ui, sans-serif; zoom: 1; }

# /* ── Responsive container ───────────────────────── */
# .page-wrap {
#     width: 100%;
#     max-width: 1100px;
#     margin: 0 auto;
#     padding: 16px 32px 16px;
# }
# @media (max-width: 768px)  { .page-wrap { padding: 12px 16px; } }
# @media (min-width: 1600px) { .page-wrap { max-width: 1280px; } }

# /* ── Header ─────────────────────────────────────── */
# .app-header {
#     background: var(--c-primary);
#     color: #fff;
#     padding: 0 28px;
#     height: 46px;
#     display: flex;
#     align-items: center;
#     gap: 10px;
#     border-radius: 10px;
#     box-shadow: 0 2px 12px rgba(30,58,95,.25);
#     margin-bottom: 20px;
#     box-sizing: border-box;
# }
# .app-header .title { font-size: .95rem; font-weight: 600; white-space: nowrap; letter-spacing: -.2px; }
# .app-header .ver   { opacity: .45; font-size: .72rem; font-weight: 400; }

# /* ── Card ───────────────────────────────────────── */
# .card {
#     background: var(--c-card);
#     border: 1px solid var(--c-border);
#     border-radius: 8px;
#     box-shadow: 0 1px 3px rgba(0,0,0,.04);
# }

# /* ── Badges ─────────────────────────────────────── */
# .badge {
#     display: inline-block;
#     padding: 1px 6px;
#     border-radius: 99px;
#     font-size: .6rem;
#     font-weight: 700;
#     letter-spacing: .2px;
#     text-transform: uppercase;
#     white-space: nowrap;
# }
# .badge-good { background: #dcfce7; color: #166534; }
# .badge-warning { background: #fef3c7; color: #92400e; }
# .badge-fail { background: #fee2e2; color: #991b1b; }

# /* ── Stat box ───────────────────────────────────── */
# .sbox {
#     background: var(--c-bg);
#     border: 1px solid var(--c-border);
#     border-radius: 8px;
#     padding: 10px 16px;
#     text-align: center;
#     min-width: 100px;
# }
# .sbox .sv { font-size: 1.4rem; font-weight: 700; }
# .sbox .sl { font-size: .72rem; color: var(--c-muted); margin-top: 2px; }

# /* ── Toolbar panels ─────────────────────────────── */
# .toolbar-panel {
#     background: var(--c-card);
#     border: 1px solid var(--c-border);
#     border-radius: 8px;
#     padding: 8px 16px;
# }
# .toolbar-label {
#     font-size: .78rem;
#     font-weight: 600;
#     color: var(--c-muted);
#     white-space: nowrap;
# }
# .tb-select { min-width: 80px; max-width: 120px; }
# .tb-select .q-field__native { font-size: .8rem !important; white-space: nowrap !important; }
# .tb-select .q-field__control { height: 32px !important; min-height: 32px !important; }
# .tb-select .q-field__native, .tb-select .q-field__prefix, .tb-select .q-field__append {
#     align-self: center !important; padding-top: 0 !important; padding-bottom: 0 !important;
# }
# .tb-select-sm { min-width: 60px; max-width: 85px; }
# .tb-select-sm .q-field__native { font-size: .8rem !important; white-space: nowrap !important; }
# .tb-select-sm .q-field__control { height: 32px !important; min-height: 32px !important; }
# .tb-select-sm .q-field__native, .tb-select-sm .q-field__append {
#     align-self: center !important; padding-top: 0 !important; padding-bottom: 0 !important;
# }
# .tb-num { width: 56px; }
# .tb-num input { font-size: .8rem !important; }
# .tb-num .q-field__control { height: 32px !important; min-height: 32px !important; }
# .dlg-input input { text-align: center !important; }
# .toolbar-panel .q-btn { height: 32px !important; }
# .toolbar-panel .q-field--outlined .q-field__control { padding: 0 8px !important; }
# .toolbar-panel .q-field--dense .q-field__marginal { height: 32px !important; }

# /* ── Upload dialog ──────────────────────────────── */
# .upload-dlg-widget { max-height: 72px; overflow: hidden; }
# .upload-dlg-widget .q-uploader__list { display: none !important; }
# .upload-dlg-widget .q-uploader__subtitle { display: none !important; }

# /* ── Table ──────────────────────────────────────── */
# .tbl-header {
#     background: var(--c-primary);
#     color: #fff;
#     align-items: center;
#     padding: 0 8px;
#     height: 34px;
#     column-gap: 4px;
# }
# .inline-min input {
#     font-size: .7rem !important;
#     text-align: center !important;
#     padding: 2px 0 !important;
# }
# .inline-min .q-field__control { min-height: 0 !important; height: 24px !important; }

# /* ── Session cards ──────────────────────────────── */
# .sess-card {
#     background: var(--c-card);
#     border: 1px solid var(--c-border);
#     border-radius: 8px;
#     padding: 12px 20px;
#     transition: border-color .15s, box-shadow .15s;
#     margin-bottom: 8px;
# }
# .sess-card:hover {
#     border-color: #94b8d8;
#     box-shadow: 0 2px 8px rgba(0,0,0,.06);
# }
# .sess-card.active {
#     border-color: var(--c-accent);
#     border-width: 2px;
#     padding: 11px 19px;
#     background: #f8fbff;
# }
# .sess-meta {
#     display: flex;
#     align-items: center;
#     gap: 16px;
#     font-size: .82rem;
#     color: var(--c-muted);
# }
# .sess-meta-item {
#     display: flex;
#     align-items: center;
#     gap: 4px;
# }
# .sess-meta-item .q-icon { font-size: 16px !important; opacity: .6; }
# .sess-name-input input {
#     font-size: .95rem !important;
#     font-weight: 600 !important;
#     color: var(--c-text) !important;
#     padding: 2px 0 !important;
# }
# .empty-state {
#     padding: 80px 40px;
#     text-align: center;
# }
# .empty-state .q-icon { opacity: .25; }
# .sess-summary {
#     display: flex;
#     gap: 0;
#     background: var(--c-card);
#     border: 1px solid var(--c-border);
#     border-radius: 8px;
#     margin-bottom: 16px;
#     overflow: hidden;
# }
# .sess-summary-item {
#     display: flex;
#     flex-direction: column;
#     gap: 1px;
#     padding: 16px 28px;
#     border-right: 1px solid var(--c-border);
#     min-width: 0;
# }
# .sess-summary-item:last-child { border-right: none; }
# .sess-summary-item .val {
#     font-size: 1.2rem;
#     font-weight: 700;
#     color: var(--c-primary);
# }
# .sess-summary-item .lbl {
#     font-size: .7rem;
#     color: var(--c-muted);
#     text-transform: uppercase;
#     letter-spacing: .5px;
#     font-weight: 500;
# }
# .sess-toolbar {
#     display: flex;
#     align-items: center;
#     gap: 12px;
#     margin-bottom: 12px;
# }
# .sess-footer {
#     text-align: center;
#     padding: 24px 0 8px;
#     font-size: .78rem;
#     color: var(--c-muted);
#     opacity: .6;
# }

# /* ── Detail / Preset tables ─────────────────────── */
# /* Remove Quasar section padding inside detail dialog */
# .detail-dlg-card > .q-card__section { padding: 0 !important; }
# .detail-dlg-card .q-tab-panels { width: 100% !important; overflow: hidden !important; }
# .detail-dlg-card .q-tab-panel { width: 100% !important; box-sizing: border-box !important; overflow: hidden !important; }
# .detail-dlg-card .q-panel.scroll { overflow: hidden !important; }
# .detail-dlg-card .q-tab-panels .q-panel-parent { overflow: hidden !important; }
# .detail-dlg-card .q-tabs { width: 100% !important; }
# .detail-dlg-card .q-expansion-item { width: 100% !important; overflow: hidden !important; }
# .detail-dlg-card .dtbl { table-layout: fixed; }
# /* Kill tab transition animation that causes width flicker */
# .detail-dlg-card .q-tab-panels--animated .q-panel,
# .detail-dlg-card .q-tab-panel { transition: none !important; transform: none !important; }
# .dtbl {
#     width: 100%;
#     border-collapse: collapse;
#     font-size: .76rem;
# }
# .dtbl thead th {
#     background: var(--c-bg);
#     color: var(--c-primary);
#     padding: 6px 10px;
#     text-align: left;
#     font-weight: 600;
#     font-size: .7rem;
#     border-bottom: 2px solid var(--c-border);
#     white-space: nowrap;
#     position: sticky; top: 0; z-index: 1;
# }
# .dtbl tbody td {
#     padding: 4px 10px;
#     border-bottom: 1px solid #f1f5f9;
# }
# .dtbl tbody tr:hover { background: #f0f5ff; }
# .pg-btn {
#     border: none; background: none; cursor: pointer;
#     padding: 2px 4px; font-size: 14px; color: var(--c-primary);
#     border-radius: 4px;
# }
# .pg-btn:hover { background: var(--c-bg); }
# .preset-tbl {
#     width: 100%;
#     border-collapse: collapse;
#     font-size: .85rem;
# }
# .preset-tbl th {
#     text-align: left;
#     padding: 8px 12px;
#     background: #f8fafc;
#     border-bottom: 2px solid var(--c-border);
#     font-weight: 600;
#     color: var(--c-primary);
# }
# .preset-tbl td {
#     padding: 8px 12px;
#     border-bottom: 1px solid var(--c-border);
# }
# </style>
# """

















































"""All CSS styles for the NDT Inspector UI."""

CUSTOM_CSS = """
<style>
* { box-sizing: border-box; }
:root {
    --c-primary: #1e3a5f;
    --c-primary-lt: #2a5a8f;
    --c-accent: #3b82f6;
    --c-good: #16a34a;
    --c-warn: #d97706;
    --c-fail: #dc2626;
    --c-bg: #f1f5f9;
    --c-card: #ffffff;
    --c-border: #e2e8f0;
    --c-text: #1e293b;
    --c-muted: #64748b;
}
body { background: var(--c-bg) !important; font-family: 'Inter', system-ui, sans-serif; }

/* ── Responsive container ───────────────────────── */
.page-wrap {
    width: 100%;
    max-width: 1375px;
    margin: 0 auto;
    padding: 20px 40px 20px;
}
@media (max-width: 768px)  { .page-wrap { padding: 15px 20px; } }
@media (min-width: 1600px) { .page-wrap { max-width: 1600px; } }

/* ── Header ─────────────────────────────────────── */
.app-header {
    background: var(--c-primary);
    color: #fff;
    padding: 0 35px;
    height: 58px;
    display: flex;
    align-items: center;
    gap: 12px;
    border-radius: 12px;
    box-shadow: 0 2px 12px rgba(30,58,95,.25);
    margin-bottom: 25px;
    box-sizing: border-box;
}
.app-header .title { font-size: 1.19rem; font-weight: 600; white-space: nowrap; letter-spacing: -.2px; }
.app-header .ver   { opacity: .45; font-size: .9rem; font-weight: 400; }

/* ── Card ───────────────────────────────────────── */
.card {
    background: var(--c-card);
    border: 1px solid var(--c-border);
    border-radius: 10px;
    box-shadow: 0 1px 3px rgba(0,0,0,.04);
}

/* ── Badges ─────────────────────────────────────── */
.badge {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 99px;
    font-size: .75rem;
    font-weight: 700;
    letter-spacing: .2px;
    text-transform: uppercase;
    white-space: nowrap;
}
.badge-good { background: #dcfce7; color: #166534; }
.badge-warning { background: #fef3c7; color: #92400e; }
.badge-fail { background: #fee2e2; color: #991b1b; }

/* ── Stat box ───────────────────────────────────── */
.sbox {
    background: var(--c-bg);
    border: 1px solid var(--c-border);
    border-radius: 10px;
    padding: 12px 20px;
    text-align: center;
    min-width: 125px;
}
.sbox .sv { font-size: 1.75rem; font-weight: 700; }
.sbox .sl { font-size: .9rem; color: var(--c-muted); margin-top: 3px; }

/* ── Toolbar panels ─────────────────────────────── */
.toolbar-panel {
    background: var(--c-card);
    border: 1px solid var(--c-border);
    border-radius: 10px;
    padding: 10px 20px;
}
.toolbar-label {
    font-size: .98rem;
    font-weight: 600;
    color: var(--c-muted);
    white-space: nowrap;
}
.tb-select { min-width: 100px; max-width: 150px; }
.tb-select .q-field__native { font-size: 1rem !important; white-space: nowrap !important; }
.tb-select .q-field__control { height: 40px !important; min-height: 40px !important; }
.tb-select .q-field__native, .tb-select .q-field__prefix, .tb-select .q-field__append {
    align-self: center !important; padding-top: 0 !important; padding-bottom: 0 !important;
}
.tb-select-sm { min-width: 75px; max-width: 106px; }
.tb-select-sm .q-field__native { font-size: 1rem !important; white-space: nowrap !important; }
.tb-select-sm .q-field__control { height: 40px !important; min-height: 40px !important; }
.tb-select-sm .q-field__native, .tb-select-sm .q-field__append {
    align-self: center !important; padding-top: 0 !important; padding-bottom: 0 !important;
}
.tb-num { width: 70px; }
.tb-num input { font-size: 1rem !important; }
.tb-num .q-field__control { height: 40px !important; min-height: 40px !important; }
.dlg-input input { text-align: center !important; }
.toolbar-panel .q-btn { height: 40px !important; }
.toolbar-panel .q-btn .q-btn__content { font-size: .95rem !important; }
.toolbar-panel .q-btn .q-icon { font-size: 1.1rem !important; }
.toolbar-panel .q-field--outlined .q-field__control { padding: 0 10px !important; }
.toolbar-panel .q-field--dense .q-field__marginal { height: 40px !important; }

/* ── Upload dialog ──────────────────────────────── */
.upload-dlg-widget { max-height: 90px; overflow: hidden; }
.upload-dlg-widget .q-uploader__list { display: none !important; }
.upload-dlg-widget .q-uploader__subtitle { display: none !important; }

/* ── Table ──────────────────────────────────────── */
.tbl-header {
    background: var(--c-primary);
    color: #fff;
    align-items: center;
    padding: 0 10px;
    height: 50px;
    column-gap: 5px;
}
.inline-min input {
    font-size: 1rem !important;
    text-align: center !important;
    padding: 3px 0 !important;
}
.inline-min .q-field__control { min-height: 0 !important; height: 34px !important; }

/* ── Session cards ──────────────────────────────── */
.sess-card {
    background: var(--c-card);
    border: 1px solid var(--c-border);
    border-radius: 10px;
    padding: 15px 25px;
    transition: border-color .15s, box-shadow .15s;
    margin-bottom: 10px;
}
.sess-card:hover {
    border-color: #94b8d8;
    box-shadow: 0 2px 8px rgba(0,0,0,.06);
}
.sess-card.active {
    border-color: var(--c-accent);
    border-width: 2px;
    padding: 14px 24px;
    background: #f8fbff;
}
.sess-meta {
    display: flex;
    align-items: center;
    gap: 20px;
    font-size: 1.03rem;
    color: var(--c-muted);
}
.sess-meta-item {
    display: flex;
    align-items: center;
    gap: 5px;
}
.sess-meta-item .q-icon { font-size: 20px !important; opacity: .6; }
.sess-name-input input {
    font-size: 1.19rem !important;
    font-weight: 600 !important;
    color: var(--c-text) !important;
    padding: 3px 0 !important;
}
.empty-state {
    padding: 100px 50px;
    text-align: center;
}
.empty-state .q-icon { opacity: .25; }
.sess-summary {
    display: flex;
    gap: 0;
    background: var(--c-card);
    border: 1px solid var(--c-border);
    border-radius: 10px;
    margin-bottom: 20px;
    overflow: hidden;
}
.sess-summary-item {
    display: flex;
    flex-direction: column;
    gap: 1px;
    padding: 20px 35px;
    border-right: 1px solid var(--c-border);
    min-width: 0;
}
.sess-summary-item:last-child { border-right: none; }
.sess-summary-item .val {
    font-size: 1.5rem;
    font-weight: 700;
    color: var(--c-primary);
}
.sess-summary-item .lbl {
    font-size: .88rem;
    color: var(--c-muted);
    text-transform: uppercase;
    letter-spacing: .5px;
    font-weight: 500;
}
.sess-toolbar {
    display: flex;
    align-items: center;
    gap: 15px;
    margin-bottom: 15px;
}
.sess-footer {
    text-align: center;
    padding: 30px 0 10px;
    font-size: .98rem;
    color: var(--c-muted);
    opacity: .6;
}

/* ── Detail / Preset tables ─────────────────────── */
.detail-dlg-card > .q-card__section { padding: 0 !important; }
.detail-dlg-card .q-tab-panels { width: 100% !important; overflow: hidden !important; }
.detail-dlg-card .q-tab-panel { width: 100% !important; box-sizing: border-box !important; overflow: hidden !important; }
.detail-dlg-card .q-panel.scroll { overflow: hidden !important; }
.detail-dlg-card .q-tab-panels .q-panel-parent { overflow: hidden !important; }
.detail-dlg-card .q-tabs { width: 100% !important; }
.detail-dlg-card .q-expansion-item { width: 100% !important; overflow: hidden !important; }
.preset-exp .q-expansion-item__container .q-item { padding-top: 12px !important; padding-bottom: 12px !important; min-height: 52px !important; }
.detail-dlg-card .dtbl { table-layout: fixed; }
/* Kill tab transition animation that causes width flicker */
.detail-dlg-card .q-tab-panels--animated .q-panel,
.detail-dlg-card .q-tab-panel { transition: none !important; transform: none !important; }
.dtbl {
    width: 100%;
    border-collapse: collapse;
    font-size: .95rem;
}
.dtbl thead th {
    background: var(--c-bg);
    color: var(--c-primary);
    padding: 8px 12px;
    text-align: left;
    font-weight: 600;
    font-size: .88rem;
    border-bottom: 2px solid var(--c-border);
    white-space: nowrap;
    position: sticky; top: 0; z-index: 1;
}
.dtbl tbody td {
    padding: 5px 12px;
    border-bottom: 1px solid #f1f5f9;
}
.dtbl tbody tr:hover { background: #f0f5ff; }
.pg-btn {
    border: none; background: none; cursor: pointer;
    padding: 3px 5px; font-size: 18px; color: var(--c-primary);
    border-radius: 5px;
}
.pg-btn:hover { background: var(--c-bg); }
.preset-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 1.06rem;
}
.preset-tbl th {
    text-align: left;
    padding: 10px 15px;
    background: #f8fafc;
    border-bottom: 2px solid var(--c-border);
    font-weight: 600;
    color: var(--c-primary);
}
.preset-tbl td {
    padding: 10px 15px;
    border-bottom: 1px solid var(--c-border);
}
</style>
"""