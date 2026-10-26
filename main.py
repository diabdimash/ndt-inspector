"""
NDT Data Quality Inspector — Entry Point

Run (development): python main.py
Run (packaged):    double-click NDT Inspector.exe
Self-test:         NDT Inspector.exe --selftest   (used by build.py)
"""

import logging
import sys
import os
from multiprocessing import freeze_support

# When packaged by PyInstaller, set correct base path
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
    os.chdir(BASE_DIR)
    sys.path.insert(0, BASE_DIR)
    if hasattr(sys, '_MEIPASS'):
        sys.path.insert(0, sys._MEIPASS)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, BASE_DIR)


def selftest() -> int:
    """Exercise every bundled dependency without starting the UI."""
    import tempfile
    from pathlib import Path
    from core import parse_file, calculate_cleanliness
    from core import ascan, presets, storage  # noqa: F401  (import check)
    from models import FileAnalysis
    from export import export_to_excel, export_to_pdf

    base = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    gf = parse_file(str(base / "samples" / "sample_BR_issues.csv"))
    if not gf.is_valid:
        print(f"selftest: sample parse failed: {gf.error}")
        return 1
    fa = FileAnalysis(filename=gf.filename, grid_file=gf, manufacturer="MR-6",
                      pipe_type="Booster Line", joint_type="Standard", nominal_in=0.5,
                      minimum_mm=12.65)
    fa.stats = calculate_cleanliness(gf.grid_data, fa.nominal_mm, fa.minimum_mm,
                                     gf.row_labels, gf.col_labels)
    data = [fa.to_export_dict(include_cells=True)]
    with tempfile.TemporaryDirectory() as td:
        export_to_excel(data, Path(td) / "t.xlsx", session_name="selftest")
        export_to_pdf(data, Path(td) / "t.pdf", session_name="selftest <&>")

    # Update signatures: proves cryptography is bundled and working
    import base64
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    from core import updater
    key = Ed25519PrivateKey.generate()
    priv = base64.b64encode(key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())).decode()
    pub = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    signed = updater.sign_manifest({"version": "0.0.1"}, priv)
    assert updater.verify_manifest(signed, pub)["version"] == "0.0.1"

    from version import __version__
    print(f"selftest OK: v{__version__}, {gf.size_str} grid, quality {fa.stats.quality_pct}%")
    return 0


if __name__ == "__main__":
    freeze_support()  # MUST be first statement in main guard (NiceGUI docs)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if "--selftest" in sys.argv:
        sys.exit(selftest())

    from app import run, VERSION

    if not getattr(sys, 'frozen', False):
        print("=" * 60)
        print(f"  NDT Data Quality Inspector v{VERSION}")
        print("  Pipe Integrity Assessment Tool")
        print("=" * 60)
        print()
        print("Starting application...")
        print("Open http://localhost:8090 in your browser")
        print()
        print("Press Ctrl+C to stop the server.")
        print()
    run()
