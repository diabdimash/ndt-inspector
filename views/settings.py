"""Settings: models and pipe types, updates, data folder, help & about."""

import html
import os

from nicegui import ui

from core.cleanliness import MM_PER_INCH
from services import presets as preset_service
from services import sample as sample_service
from services import system
from ui_common import button, chip, confirm, div, field, marker, new_dialog, notify, span
from version import __version__ as VERSION
from views import lifecycle, tour
from views.sessions import th
from views.state import PageState
from views.updates import check_now

_SECTIONS = [("models", "Models & pipe types"), ("display", "Display"), ("updates", "Updates"),
             ("data", "Data"), ("about", "Help & about")]
_ZOOMS: dict = {"auto": "Auto - fits the screen", 0.9: "90 %", 1.0: "100 %", 1.1: "110 %", 1.25: "125 %",
                1.5: "150 %"}


def settings_view(state: PageState) -> None:
    with div("topbar"):
        ui.icon("settings").classes("muted")
        div("h1", text="Settings")

    with div("settings"):
        with div("subnav"):
            for key, label in _SECTIONS:
                def _go(k=key):
                    state.settings_tab = k
                    state.go("settings")
                with div("nav-item" + (" active" if state.settings_tab == key else "")).on(
                        "click", _go).mark(f"settings-{key}"):
                    span(label, "nav-label")
        with div("page"):
            {"models": _models, "display": _display, "updates": _updates, "data": _data,
             "about": _about}.get(state.settings_tab, _models)(state)


# ── Models ───────────────────────────────────────────────────────────────────

def _models(state: PageState) -> None:
    presets = state.presets
    sel = {"model": state.manufacturer if state.manufacturer in presets else next(iter(presets), None)}
    with div():
        div("page-title", text="Models & pipe types")
        div("page-sub", text="Nominal wall thickness and outside diameter for each riser model. "
                             "Built-in models can be adjusted and reset; your own models can be "
                             "deleted when no session uses them.")

    @ui.refreshable
    def content():
        with div("split"):
            with div("card", "models-list").props('aria-label="Models"'):
                with div("models-head"):
                    span(f"{len(presets)} models", "muted")
                    div("spacer")
                    button("New", lambda: _new_model_dialog(state, sel, content), kind="ghost", icon="add")
                for name in presets:
                    def _pick(n=name):
                        sel["model"] = n
                        content.refresh()
                    with div("m-item" + (" current" if name == sel["model"] else "")).on(
                            "click", _pick).mark(marker("model", name)):
                        span(name)
                        if name in preset_service.BUILT_IN_MANUFACTURERS:
                            chip("Built-in")
            model = sel["model"]
            if model is not None and model in presets:
                _model_pane(state, model, sel, content)

    content()


def _new_model_dialog(state: PageState, sel: dict, content) -> None:
    with new_dialog(state.dialog_host) as dlg, ui.card().classes("dlg wide"):
        div("dlg-title", text="New model")
        div("dlg-text", text="It starts with the standard values; change them after adding it.")
        name = field(ui.input(placeholder="Model name"), "w-full", "fld-lg").mark("new-model-name")
        with div("dlg-actions").classes("q-mt-md"):
            button("Cancel", dlg.close, kind="ghost")

            def _add():
                error = preset_service.add_model(state.presets, name.value)
                if error:
                    notify(error, "warning")
                    return
                sel["model"] = name.value.strip()
                dlg.close()
                content.refresh()
                notify(f"Added {sel['model']}")
            button("Add", _add, kind="primary")
    dlg.open()


def _model_pane(state: PageState, model: str, sel: dict, content) -> None:
    presets = state.presets
    builtin = model in preset_service.BUILT_IN_MANUFACTURERS
    with div("model-pane"):
        with div("model-head"):
            ui.html(f"<h3>{html.escape(model)}</h3>")
            if builtin:
                chip("Built-in")
            used = preset_service.model_usage(model)
            span(f"Used by {used} session{'s' if used != 1 else ''}", "muted")
            div("spacer")
            if builtin:
                def _reset():
                    preset_service.reset_model(presets, model)
                    content.refresh()
                    notify(f"{model} reset to its standard values")
                button("Reset to defaults", lambda: confirm(
                    state.dialog_host, f"Reset {model}", "Put every value of this model back to "
                    "the values it ships with?", "Reset", _reset, danger=False), kind="ghost")
            else:
                def _delete():
                    error = preset_service.delete_model(presets, model)
                    if error:
                        notify(error, "warning")
                        return
                    sel["model"] = next(iter(presets), None)
                    content.refresh()
                    notify(f"Deleted {model}")
                button(f"Delete {model}", lambda: confirm(
                    state.dialog_host, f"Delete {model}", "Delete this model and its values?",
                    "Delete", _delete), kind="ghost danger")

        with div("card", "tbl-wrap"), ui.element("table").classes("tbl compact"):
            with ui.element("thead"), ui.element("tr"):
                for h, cls in [("Pipe type", ""), ("Joint", ""), ("Code", ""), ("Nominal wall (in)", "r"),
                               ("mm", "r"), ("Outside diameter (in)", "r")]:
                    th(h, cls)
            with ui.element("tbody"):
                for pt, joints in presets[model].items():
                    for jt, values in joints.items():
                        _entry_row(presets, model, pt, jt, values)

        with div("note"):
            ui.icon("info")
            with div():
                div("note-title", text="File-name detection")
                words = preset_service.detection_words()
                div("muted", text=" · ".join(f"{pt}: {', '.join(w)}" for pt, w in words.items())
                    + ". Whole words only, any case.")
        div("muted", text="Changes apply when a preset is applied or a file is added; files keep "
                          "the values they were scored with until then.")


def _entry_row(presets: dict, model: str, pt: str, jt: str, values: dict) -> None:
    with ui.element("tr"):
        with ui.element("td"):
            span(pt, "text-weight-medium")
        with ui.element("td"):
            span(jt)
        with ui.element("td"):
            chip(preset_service.PIPE_TYPE_CODES.get(pt, pt))
        with ui.element("td").classes("r"):
            nom = field(ui.number(value=values.get("nominal_wall_in"), min=0, step=0.001, format="%.3f"),
                        "w-sm", "num-right")
            nom.props["aria-label"] = f"{model} {pt} {jt} nominal wall, inches"   # a value, never parsed
            nom.mark(marker("nom", preset_service.PIPE_TYPE_CODES.get(pt, pt), jt))
        with ui.element("td").classes("r"):
            mm = span(f"{(values.get('nominal_wall_in') or 0) * MM_PER_INCH:.2f}", "muted")
        with ui.element("td").classes("r"):
            od = field(ui.number(value=values.get("external_diameter_in"), min=0, step=0.01, format="%.2f"),
                       "w-sm", "num-right")
            od.props["aria-label"] = f"{model} {pt} {jt} outside diameter, inches"

    def _save():
        error = preset_service.update_entry(presets, model, pt, jt, nom.value, od.value)
        if error:
            notify(error, "warning")
            nom.value = values.get("nominal_wall_in")
            od.value = values.get("external_diameter_in")
            return
        mm.text = f"{(nom.value or 0) * MM_PER_INCH:.2f}"
    for inp in (nom, od):
        inp.on("blur", lambda _: _save())
        inp.on("keydown.enter", lambda _: _save())


# ── Updates, data, about ─────────────────────────────────────────────────────

def _updates(state: PageState) -> None:
    with div():
        div("page-title", text="Updates")
        div("page-sub", text="NDT Inspector checks for a new version when it starts and every few hours. "
                             "A new version is only installed when you click Install.")
    with div("card", "card-pad"), div("kv"):
        span("Installed version", "k")
        span(VERSION)
    button("Check for updates now", lambda: check_now(state.banner), icon="system_update")


def _display(state: PageState) -> None:
    with div():
        div("page-title", text="Display")
        div("page-sub", text="How large the app is drawn. Auto makes it larger on big screens.")
    current = system.window_zoom()
    options = dict(_ZOOMS)
    if current not in options:      # set with Ctrl + mouse wheel
        options[current] = f"{float(current) * 100:.0f} %"

    def _set(e):
        system.set_window_zoom(e.value)
        notify("Display size saved" if lifecycle.in_window() else
               "Saved for the app window; in a browser use Ctrl + / Ctrl −")
    with div("card", "card-pad"), div("kv"):
        span("Size", "k")
        field(ui.select(options, value=current, on_change=_set), "w-lg").mark("display-zoom")
        span("Zoom", "k")
        span("Ctrl + mouse wheel zooms too; the app remembers the size.", "muted")


def _data(state: PageState) -> None:
    folder = system.data_dir()
    with div():
        div("page-title", text="Data")
        div("page-sub", text="Sessions, reviews and model values are kept on this PC only.")
    with div("card", "card-pad"), div("kv"):
        span("Data folder", "k")
        span(str(folder), "mono")
        span("Database", "k")
        span("data.db (a backup is made in backups\\ before every upgrade)")
        span("Signed in as", "k")
        span(system.current_user())
    if hasattr(os, "startfile"):
        button("Open data folder", lambda: os.startfile(folder),  # noqa: S606  (opens Explorer)
               icon="folder_open")


def _about(state: PageState) -> None:
    with div():
        div("page-title", text="Help & about")
        div("page-sub", text=f"NDT Inspector {VERSION}. Scores ultrasonic thickness grids and keeps a "
                             "record of every A-scan review.")

    with div("card", "card-pad", "help-card"):
        div("help-title", text="Getting started")
        div("muted", text="The tour walks through a session, the cell map and the review in a minute, on "
                          "the sample session (made on first use; your own sessions are not touched).")
        with div("chip-row"):
            button("Take the tour", tour.open_tour, kind="primary", icon="tour").mark("help-tour")
            button("Open the sample session",
                   lambda: ui.navigate.to(f"/session/{sample_service.open_or_create()}"),
                   icon="science").mark("help-sample")

    def _licence():
        path = system.legal_file("LICENSE.txt")
        with new_dialog() as dlg, ui.card().classes("dlg wide"):
            div("dlg-title", text="Licence")
            div("licence-text", text=path.read_text(encoding="utf-8") if path else "LICENSE.txt is missing.")
            with div("dlg-actions"):
                button("Close", dlg.close, kind="primary")
        dlg.open()

    notices = system.legal_file("THIRD_PARTY_NOTICES.txt")
    with div("card", "card-pad", "help-card"):
        div("help-title", text="Licences")
        with div("kv"):
            span("NDT Inspector", "k")
            with div():
                span("Proprietary licence. ", "muted")
                span("View", "link").on("click", _licence).mark("help-licence")
            span("Open-source software", "k")
            with div():
                span("Notices of the open-source packages built into the app. ", "muted")
                if notices and hasattr(os, "startfile"):
                    span("Open", "link").on(
                        "click", lambda: os.startfile(notices))  # noqa: S606  (opens Notepad)
                else:
                    span("THIRD_PARTY_NOTICES.txt is next to the program in the installed app.", "faint")
