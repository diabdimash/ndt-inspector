"""The welcome page: shown instead of an empty session list on first start.
Four cards say what the app does, in order; the sample session lets every
feature be tried without one's own data, and the tour shows it."""

from nicegui import ui

from services import sample as sample_service
from ui_common import button, div
from views import tour
from views.state import PageState

# Small drawings for the four cards (inline SVG, the app's colours)
_ADD = ('<svg width="44" height="44" viewBox="0 0 40 40"><rect x="8" y="5" width="22" height="28" rx="3" '
        'fill="#fff" stroke="#9DB8F2" stroke-width="2"/><path d="M13 14h12M13 19h12M13 24h8" stroke="#9DB8F2" '
        'stroke-width="2" stroke-linecap="round"/><circle cx="30" cy="30" r="7" fill="#1961ED"/><path '
        'd="M30 27v6M27 30h6" stroke="#fff" stroke-width="2" stroke-linecap="round"/></svg>')
_MAP = ('<svg width="60" height="44" viewBox="0 0 56 40">' + "".join(
    f'<rect x="{4 + (i % 8) * 6}" y="{4 + (i // 8) * 6}" width="5" height="5" rx="1" fill="{c}"/>'
    for i, c in enumerate(["#3BA55C"] * 18 + ["#D92D20"] * 2 + ["#3BA55C"] * 6 + ["#D92D20"]
                          + ["#3BA55C"] * 9 + ["#E3E3E3"] + ["#3BA55C"] * 11)) + "</svg>")
_SCAN = ('<svg width="68" height="44" viewBox="0 0 64 40"><polyline points="4,28 14,28 17,6 20,32 23,25 26,28 '
         '36,28 39,14 42,31 44,28 60,28" fill="none" stroke="#1961ED" stroke-width="2" stroke-linejoin="round"/>'
         '<path d="M17 36v-3M39 36v-3M17 36h22" stroke="#FF7A66" stroke-width="2" stroke-linecap="round"/></svg>')
_REPORT = ('<svg width="44" height="44" viewBox="0 0 40 40"><rect x="9" y="5" width="22" height="28" rx="3" '
           'fill="#fff" stroke="#9DB8F2" stroke-width="2"/><rect x="13" y="11" width="14" height="6" rx="1" '
           'fill="#DCE6FB"/><path d="M13 21h14M13 25h10" stroke="#9DB8F2" stroke-width="2" stroke-linecap="round"/>'
           '<circle cx="30" cy="30" r="7" fill="#16683A"/><path d="M27 30l2 2 4-4" fill="none" stroke="#fff" '
           'stroke-width="2" stroke-linecap="round"/></svg>')

STEPS = [
    (_ADD, "1 · Add grids", "Drop CSV or Excel thickness grids; the pipe type is read from each file name."),
    (_MAP, "2 · See every cell", "Quality per file and a map of the whole joint, thin areas first."),
    (_SCAN, "3 · Review on the A-scan", "One cell at a time on its waveform: Real or Not real, R / N."),
    (_REPORT, "4 · Export", "Excel and PDF reports with every review and who made it."),
]


def welcome_view(state: PageState, new_session) -> None:
    """``new_session`` opens the New session dialog."""
    def _sample():
        ui.navigate.to(f"/session/{sample_service.open_or_create()}")

    with div("welcome"):
        div("welcome-title", text="Check UT thickness data before it leaves the site")
        div("welcome-text", text="NDT Inspector reads the thickness grids from your scanner, scores how "
                                 "much of each joint holds a valid reading, and helps you confirm thin "
                                 "spots on the A-scan — then writes the report.")
        with div("welcome-steps"):
            for art, title, text in STEPS:
                with div("welcome-step"):
                    ui.html(art).classes("welcome-art")
                    div("welcome-step-title", text=title)
                    div("muted", text=text)
        with div("chip-row"):
            button("Open the sample session", _sample, kind="primary", icon="science").mark("welcome-sample")
            button("Start with my own files", new_session, icon="add").mark("welcome-new")
            button("Take the 1-minute tour", tour.open_tour, kind="ghost", icon="tour").mark("welcome-tour")
