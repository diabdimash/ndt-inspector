"""Add files: drop grids, check what was detected, then add them."""

import asyncio
import logging

from nicegui import events, ui

from services import files as file_service
from services import presets as preset_service
from services.files import UploadPreview
from ui_common import badge, button, chip, div, field, marker, notify, span
from views.sessions import th
from views.state import PageState

log = logging.getLogger(__name__)

MAX_UPLOAD_MB = 200   # a long joint's grid is a few MB


def upload_view(state: PageState) -> None:
    if not state.session_id:
        with div("empty"):
            div("empty-title", text="Open a session first")
            button("Go to sessions", lambda: state.go("sessions"), kind="primary")
        return

    transfer = {"active": False, "adding": False}

    with div("topbar"):
        span("Sessions", "crumb").on("click", lambda: state.go("sessions")).mark("crumb-sessions")
        span("/", "crumb-sep")
        span(state.session_name or "Session", "crumb").on("click", lambda: state.go("session"))
        span("/", "crumb-sep")
        div("h1", text="Add files")

    with div("page", "wide"):
        with div("chip-row"):
            span("Model", "tb-label")
            chip(state.manufacturer)
            span("Pipe type is read from each file name; change it below if it is wrong.", "muted")

        reading: list[str] = []   # files being parsed right now

        async def _on_upload(e: events.UploadEventArguments):
            name = e.file.name
            reading.append(name)
            rows.refresh()
            try:
                content = await e.file.read()
                preview = await asyncio.to_thread(file_service.preview_upload, name, content)
            except Exception as ex:
                log.exception("Reading %s failed", name)
                preview = UploadPreview(filename=name, size_kb=0, sha256="", grid=None, error=str(ex)[:80])
            finally:
                reading.remove(name)
            state.uploads.append(preview)
            rows.refresh()

        def _transfer(active: bool):
            transfer["active"] = active
            footer.refresh()

        with div("dropzone"):
            ui.icon("upload").classes("muted")
            div("dropzone-title", text="Drop thickness grids here")
            div("muted", text="CSV or Excel (.xlsx) · nothing is added until you confirm below")
            uploader = ui.upload(on_upload=_on_upload, auto_upload=True, multiple=True,
                                 max_file_size=MAX_UPLOAD_MB * 1024 * 1024).props(
                'accept=".csv,.xlsx" hide-upload-btn flat aria-label="Upload grid files"')
            uploader.mark("uploader")
            uploader.on("start", lambda: _transfer(True))
            uploader.on("finish", lambda: _transfer(False))
            uploader.on("rejected", lambda: notify(
                f"Only .csv and .xlsx grid files up to {MAX_UPLOAD_MB} MB can be added", "warning"))
            button("Browse files", lambda: uploader.run_method("pickFiles"), icon="folder_open")

        @ui.refreshable
        def rows():
            if state.uploads or reading:
                with div("card tbl-wrap"), ui.element("table").classes("tbl uploads"):
                    with ui.element("thead"), ui.element("tr"):
                        for h in ("File", "Pipe type", "Grid", "Check", ""):
                            th(h)
                    with ui.element("tbody"):
                        for p in state.uploads:
                            _upload_row(state, p, rows)
                        for name in reading:
                            with ui.element("tr").classes("fade-in"):
                                with ui.element("td"):
                                    span(name, "text-weight-medium")
                                with ui.element("td").props("colspan=4"), div("inline-loading"):
                                    div("spinner")
                                    span("Reading the grid…")
            footer.refresh()

        @ui.refreshable
        def footer():
            ready = [p for p in state.uploads if p.ready]
            need = [p for p in state.uploads if p.ok and not p.ready]
            bad = [p for p in state.uploads if not p.ok]
            busy = transfer["active"] or transfer["adding"] or bool(reading)
            with div("upload-foot"):
                with div("chip-row"):
                    parts = [f"{len(ready)} ready"]
                    if need:
                        parts.append(f"{len(need)} need{'s' if len(need) == 1 else ''} a pipe type")
                    if bad:
                        parts.append(f"{len(bad)} will be skipped")
                    span(" · ".join(parts) if state.uploads else "No files yet", "muted")
                with div("dlg-actions"):
                    def _cancel():
                        state.uploads = []
                        state.go("session")
                    button("Cancel", _cancel, kind="ghost")

                    async def _add():
                        transfer["adding"] = True
                        footer.refresh()
                        added, failed = 0, 0
                        sid, model, presets = state.session_id, state.manufacturer, state.presets
                        for p in list(ready):
                            try:
                                fa = await asyncio.to_thread(file_service.add_preview, sid, p, model, presets)
                            except Exception:
                                log.exception("Adding %s failed", p.filename)
                                failed += 1
                                continue
                            if state.session_id == sid:
                                state.files.append(fa)
                            state.uploads.remove(p)
                            added += 1
                        transfer["adding"] = False
                        state.uploads = [p for p in state.uploads if p.ok and not p.ready]
                        notify(f"Added {added} file{'s' if added != 1 else ''}"
                               + (f", {failed} failed" if failed else ""), "positive" if not failed else "warning")
                        if not state.uploads:
                            state.go("session")
                        else:
                            rows.refresh()
                    label = "Please wait…" if busy else f"Add {len(ready)} file{'s' if len(ready) != 1 else ''}"
                    add = button(label, _add, kind="primary")
                    add.set_enabled(bool(ready) and not need and not busy)

        rows()
        footer()


def _upload_row(state: PageState, p: UploadPreview, rows) -> None:
    def _remove():
        state.uploads.remove(p)
        rows.refresh()

    cls = "" if p.ready else ("row-warn" if p.ok else "row-error")
    with ui.element("tr").classes(cls):
        with ui.element("td"):
            span(p.filename, "text-weight-medium")
            span(f"{p.size_kb:.1f} KB", "upload-sub")
        with ui.element("td"):
            if p.ok:
                options: dict[str | None, str] = {None: "Choose pipe type"}
                options.update({pt: pt for pt in preset_service.get_pipe_types()})
                sel = field(ui.select(options, value=p.pipe_type), "w-md")
                sel.props["aria-label"] = f"Pipe type for {p.filename}"   # a value, never parsed

                def _pt(e):
                    p.pipe_type = e.value
                    p.detected = False
                    p.joint_type = preset_service.get_joint_types(e.value)[0] if e.value else None
                    rows.refresh()
                sel.mark(marker("pt", p.filename))
                sel.on_value_change(_pt)
                if p.pipe_type == "Main Tube":
                    jt = field(ui.select(preset_service.get_joint_types("Main Tube"), value=p.joint_type), "w-sm")
                    jt.props["aria-label"] = f"Joint type for {p.filename}"
                    jt.on_value_change(lambda e: setattr(p, "joint_type", e.value))
                span("From the file name" if p.detected else
                     "Chosen by you" if p.pipe_type else "Could not tell from the name",
                     "upload-sub", "" if p.pipe_type else "c-warn")
            else:
                span("—", "faint")
        with ui.element("td"):
            span(p.grid.size_str if p.grid else "—", "num")
        with ui.element("td"):
            if not p.ok:
                badge(p.error or "Could not read", "fail")
                span("Will be skipped", "upload-sub")
            elif not p.ready:
                badge("Needs pipe type", "warning")
            else:
                badge("Ready", "good")
        with ui.element("td").classes("w-act"):
            remove = button(icon="close", kind="icon ghost", on_click=_remove, tooltip="Remove")
            remove.props["aria-label"] = f"Remove {p.filename}"
