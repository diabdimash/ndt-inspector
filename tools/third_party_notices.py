"""
Write THIRD_PARTY_NOTICES.txt for the packaged app.

Lists every third-party package the app bundles (the runtime requirements
and everything they depend on, as installed in the build environment) with
its version, licence and full licence/notice texts, plus the Python runtime
itself. Redistributing the exe requires shipping these notices.

  python tools/third_party_notices.py OUTPUT_FILE
"""

import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LICENSE_FILE = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _top_level_requirements() -> list[str]:
    names = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            names.append(re.split(r"[\s<>=!~;\[]", line, maxsplit=1)[0])
    return names


def _runtime_closure() -> list[metadata.Distribution]:
    """Runtime requirements plus their (non-extra) dependencies, installed."""
    seen: dict[str, metadata.Distribution] = {}
    todo = list(_top_level_requirements())
    while todo:
        name = _norm(todo.pop())
        if name in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        seen[name] = dist
        for req in dist.requires or []:
            if "extra ==" in req:
                continue
            marker_ok = True
            if ";" in req:
                try:
                    from packaging.markers import Marker
                    marker_ok = Marker(req.split(";", 1)[1]).evaluate()
                except (ImportError, ValueError):   # no packaging, or bad marker
                    marker_ok = True
            if marker_ok:
                todo.append(re.split(r"[\s<>=!~;\[(]", req.strip(), maxsplit=1)[0])
    return sorted(seen.values(), key=lambda d: _norm(d.metadata["Name"]))


def _licence(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or []
                   if c.startswith("License ::")]
    if classifiers:
        return ", ".join(classifiers)
    lic = (md.get("License") or "").strip()
    return lic.splitlines()[0] if lic else "see licence text below"


def _licence_texts(dist: metadata.Distribution) -> list[tuple[str, str]]:
    texts = []
    for f in dist.files or []:
        if LICENSE_FILE.search(Path(str(f)).name):
            try:
                texts.append((str(f), Path(str(dist.locate_file(f))).read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
    return texts


def build_notices() -> str:
    out = [
        "NDT Inspector - third-party software notices",
        "=" * 60,
        "",
        "NDT Inspector includes the following third-party software. Each is",
        "distributed under its own licence, reproduced below.",
        "",
    ]
    dists = _runtime_closure()
    for d in dists:
        md = d.metadata
        out.append(f"- {md['Name']} {d.version}  ({_licence(d)})")
    out.append(f"- Python {sys.version.split()[0]}  (PSF License)")
    out.append("")
    for d in dists:
        md = d.metadata
        out += ["", "#" * 60, f"{md['Name']} {d.version}", f"Licence: {_licence(d)}"]
        home = md.get("Home-page") or next(
            (u.split(",", 1)[1].strip() for u in md.get_all("Project-URL") or []), "")
        if home:
            out.append(f"Home: {home}")
        for path, text in _licence_texts(d):
            out += ["", f"--- {path} ---", text.rstrip()]
    py_licence = Path(sys.base_prefix) / "LICENSE.txt"
    out += ["", "#" * 60, f"Python {sys.version.split()[0]}", "Licence: PSF License"]
    if py_licence.exists():
        out += ["", py_licence.read_text(encoding="utf-8", errors="replace").rstrip()]
    return "\n".join(out) + "\n"


def main():
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "THIRD_PARTY_NOTICES.txt"
    text = build_notices()
    target.write_text(text, encoding="utf-8")
    count = text.count("\n- ")
    print(f"Wrote {target} ({count} components)")


if __name__ == "__main__":
    main()
