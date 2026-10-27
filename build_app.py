"""
NDT Inspector — Build Script

Mirrors nicegui-pack exactly (which is confirmed working),
then adds Cython compilation for business logic protection, and wraps the
result in an installer (Inno Setup 6).

Usage:
  python build_app.py                         # Full protected build + installer
  python build_app.py --skip-compile          # No Cython (same as nicegui-pack)
  python build_app.py --no-installer          # Only the dist/NDT Inspector folder
  python build_app.py --installer             # Only (re)make the installer from dist
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import nicegui

from version import __version__ as VERSION

APP_NAME = "NDT Inspector"

ROOT = Path(__file__).parent
STAGING_DIR = ROOT / "_staging"

# Only compile business logic — UI files break with Cython
SOURCE_DIRS_COMPILE = ["core", "export", "services"]
SOURCE_FILES_COMPILE = ["models.py"]

COLLECT_ALL = ["openpyxl", "reportlab", "et_xmlfile", "cryptography"]


def hidden_imports() -> list[str]:
    """PyInstaller cannot see imports made from inside a compiled .pyd, so
    every compiled module and everything it imports is declared explicitly.
    Both are read from the source, so a new module can never be forgotten
    (the self-test would catch it, but only at the end of a build)."""
    import ast
    files = [ROOT / f for f in SOURCE_FILES_COMPILE]
    for d in SOURCE_DIRS_COMPILE:
        files += [p for p in (ROOT / d).glob("*.py") if p.name != "__init__.py"]
    names = {"version"}
    for f in files:
        rel = f.relative_to(ROOT).with_suffix("")
        names.add(".".join(rel.parts))
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module)
    # Frozen into PyInstaller's base library; naming it only logs a false "not found"
    names.discard("collections.abc")
    return sorted(names)


def _clean_dist(dist: Path) -> None:
    """Empty dist without ever deleting part of a running app.

    Windows refuses to delete a running .exe, so the executables go first:
    if one is in use, nothing else has been touched. An Explorer window
    showing the folder only keeps the folders themselves, which PyInstaller
    reuses."""
    for exe in sorted(dist.rglob("*.exe")):
        try:
            exe.unlink()
        except OSError:
            print(f"[clean] ERROR: {exe.name} is running. Close NDT Inspector, then build again. "
                  "Nothing was deleted.")
            sys.exit(1)
    shutil.rmtree(dist, ignore_errors=True)
    left = [p for p in dist.rglob("*") if p.is_file()] if dist.exists() else []
    if left:
        print(f"[clean] ERROR: {len(left)} files in dist could not be deleted (first: {left[0]}).")
        sys.exit(1)


def clean():
    dist = ROOT / "dist"
    if dist.exists():
        _clean_dist(dist)
    for d in [ROOT / "build", STAGING_DIR]:
        if d.exists():
            shutil.rmtree(d)
    for f in ROOT.glob("*.spec"):
        f.unlink()
    print("[clean] Done")


def cython_compile(source_dir):
    """Compile business logic .py -> .pyd in-place within source_dir."""
    print("[cython] Compiling business logic...")

    # Check compiler
    import tempfile
    td = Path(tempfile.mkdtemp())
    (td / "_t.py").write_text("def f(): return 1\n")
    (td / "setup.py").write_text(
        "from setuptools import setup\nfrom Cython.Build import cythonize\n"
        "setup(ext_modules=cythonize('_t.py', language_level='3'))\n"
    )
    r = subprocess.run([sys.executable, "setup.py", "build_ext", "--inplace"],
                       cwd=str(td), capture_output=True, text=True)
    shutil.rmtree(td)
    if r.returncode != 0:
        print("[cython] ERROR: C compiler not found!")
        print("  Install Visual Studio Build Tools -> 'Desktop development with C++'")
        sys.exit(1)

    # Collect files to compile
    py_files = []
    for f in SOURCE_FILES_COMPILE:
        if (source_dir / f).exists():
            py_files.append(f)
    for d in SOURCE_DIRS_COMPILE:
        dp = source_dir / d
        if dp.exists():
            for py in dp.glob("*.py"):
                if py.name != "__init__.py":
                    py_files.append(str(py.relative_to(source_dir)))

    if not py_files:
        print("[cython] No files to compile")
        return

    print(f"  Compiling {len(py_files)} files:")
    for f in py_files:
        print(f"    {f}")

    # Write setup.py
    lines = ["from setuptools import setup", "from Cython.Build import cythonize", "",
             "setup(ext_modules=cythonize(["]
    for f in py_files:
        lines.append(f"    {f!r},")
    lines += ["], language_level='3'), script_args=['build_ext', '--inplace'])"]
    (source_dir / "setup.py").write_text("\n".join(lines))

    result = subprocess.run([sys.executable, "setup.py"], cwd=str(source_dir))
    if result.returncode != 0:
        print("[cython] ERROR: Compilation failed!")
        sys.exit(1)

    # Clean: remove .c files and the readable .py sources (otherwise
    # PyInstaller may bundle the source next to the compiled module),
    # setup.py, build/
    for f in py_files:
        for suffix in (".c", ".py"):
            p = source_dir / Path(f).with_suffix(suffix)
            if p.exists():
                p.unlink()
        if not list((source_dir / Path(f).parent).glob(Path(f).stem + ".*.pyd")) and \
           not list((source_dir / Path(f).parent).glob(Path(f).stem + ".*.so")):
            print(f"[cython] ERROR: no compiled module for {f}")
            sys.exit(1)
    (source_dir / "setup.py").unlink(missing_ok=True)
    bt = source_dir / "build"
    if bt.exists():
        shutil.rmtree(bt)

    pyd = len(list(source_dir.rglob("*.pyd"))) + len(list(source_dir.rglob("*.so")))
    print(f"[cython] Done -- {pyd} native modules")


def prepare_staging():
    """Copy source to staging dir for Cython compilation."""
    if STAGING_DIR.exists():
        shutil.rmtree(STAGING_DIR)
    STAGING_DIR.mkdir()

    # Copy all source files
    for f in ["main.py", "app.py", "models.py", "ui_common.py", "version.py", "window_host.py"]:
        src = ROOT / f
        if src.exists():
            shutil.copy2(src, STAGING_DIR / f)

    for d in ["core", "services", "views", "export", "samples", "assets"]:
        src = ROOT / d
        if src.exists():
            shutil.copytree(src, STAGING_DIR / d,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    return STAGING_DIR


def build_exe(source_dir, app_name):
    """Run PyInstaller exactly like nicegui-pack does."""
    print("[build] Running PyInstaller (nicegui-pack method)...")

    entry = source_dir / "main.py"
    sep = os.pathsep
    nicegui_dir = str(Path(nicegui.__file__).parent)

    # What nicegui-pack generates, run with this interpreter's PyInstaller,
    # plus the imports hidden inside the Cython-compiled modules.
    cmd = [sys.executable, "-m", "PyInstaller"]
    cmd.extend([
        "--name", app_name,
        "--noconfirm",
        "--onedir",
        "--windowed",            # no console window; logs go to %LOCALAPPDATA%
        "--paths", str(source_dir),
        "--add-data", f"{nicegui_dir}{sep}nicegui",
        "--exclude-module", "Cython",
    ])
    for mod in hidden_imports():
        cmd.extend(["--hidden-import", mod])
    for pkg in COLLECT_ALL:
        cmd.extend(["--collect-all", pkg])

    # Sample grids (self-test) and the stylesheet
    for data_dir in ("samples", "assets"):
        if (source_dir / data_dir).exists():
            cmd.extend(["--add-data", f"{source_dir / data_dir}{sep}{data_dir}"])

    # Icon
    icon = ROOT / "assets" / "icon.ico"
    if icon.exists():
        cmd.extend(["--icon", str(icon)])

    # Entry point last (like nicegui-pack does)
    cmd.append(str(entry))

    print(f"  Command: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(source_dir))
    if result.returncode != 0:
        print("[build] ERROR: PyInstaller failed!")
        sys.exit(1)

    # PyInstaller outputs to source_dir/dist/ -- move to ROOT/dist/ if needed
    local_dist = source_dir / "dist" / app_name
    root_dist = ROOT / "dist" / app_name
    if local_dist.exists() and source_dir != ROOT:
        if root_dist.exists():
            shutil.rmtree(root_dist)
        (ROOT / "dist").mkdir(exist_ok=True)
        shutil.move(str(local_dist), str(root_dist))
        # Clean staging build artifacts
        for d in [source_dir / "dist", source_dir / "build"]:
            if d.exists():
                shutil.rmtree(d)
        for f in source_dir.glob("*.spec"):
            f.unlink()
        return root_dist

    return local_dist if local_dist.exists() else ROOT / "dist" / app_name


def add_legal_files(app_dir):
    """Licence of the app and the third-party notices its bundle requires,
    next to the exe (so they are in every release zip)."""
    shutil.copy2(ROOT / "LICENSE.txt", app_dir / "LICENSE.txt")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "third_party_notices.py"),
                        str(app_dir / "THIRD_PARTY_NOTICES.txt")])
    if r.returncode != 0:
        print("[legal] ERROR: could not write THIRD_PARTY_NOTICES.txt")
        sys.exit(1)


def selftest(app_dir, app_name):
    """Run the packaged exe with --selftest: parses a sample and writes an
    Excel and a PDF report, so missing bundled modules fail the build."""
    exe = app_dir / (app_name + (".exe" if os.name == "nt" else ""))
    out = Path(tempfile.mkdtemp()) / "selftest.txt"
    print(f"[selftest] {exe} --selftest")
    # The exe has no console (--windowed), so it writes its report to a file
    r = subprocess.run([str(exe), "--selftest", "--selftest-out", str(out)], timeout=300)
    report = out.read_text(encoding="utf-8").strip() if out.exists() else "(no output)"
    shutil.rmtree(out.parent, ignore_errors=True)
    print(report)
    if r.returncode != 0:
        print("[selftest] ERROR: packaged app failed its self-test")
        sys.exit(1)


def find_iscc() -> Path | None:
    """Inno Setup's command-line compiler: ISCC env var, PATH, or the
    default per-user / all-users install folders."""
    candidates = [os.environ.get("ISCC"), shutil.which("ISCC")]
    for base in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles"):
        root = os.environ.get(base)
        if root:
            sub = Path(root) / ("Programs" if base == "LOCALAPPDATA" else "")
            candidates.append(str(sub / "Inno Setup 6" / "ISCC.exe"))
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    return None


def build_installer(app_dir: Path) -> Path:
    """Compile installer/NDT Inspector.iss around app_dir into dist/."""
    iscc = find_iscc()
    if iscc is None:
        print("[installer] ERROR: Inno Setup 6 not found. Install it (winget install "
              "JRSoftware.InnoSetup) or set ISCC to the path of ISCC.exe.")
        sys.exit(1)
    if not (app_dir / f"{APP_NAME}.exe").is_file():
        print(f"[installer] ERROR: no build at {app_dir}. Run build_app.py first.")
        sys.exit(1)
    out = ROOT / "dist"
    setup = out / f"NDT-Inspector-{VERSION}-Setup.exe"
    setup.unlink(missing_ok=True)
    print(f"[installer] {iscc.name} -> {setup.name}")
    r = subprocess.run([str(iscc), "/Q", f"/DAppVersion={VERSION}", f"/DSourceDir={app_dir}",
                        f"/O{out}", str(ROOT / "installer" / f"{APP_NAME}.iss")])
    if r.returncode != 0 or not setup.is_file():
        print("[installer] ERROR: Inno Setup failed")
        sys.exit(1)
    return setup


def main():
    parser = argparse.ArgumentParser(description="Build NDT Inspector")
    parser.add_argument("--skip-compile", action="store_true")
    parser.add_argument("--name", default=APP_NAME)
    parser.add_argument("--no-clean", action="store_true")
    parser.add_argument("--no-installer", action="store_true", help="stop after the app folder")
    parser.add_argument("--installer", action="store_true",
                        help="only make the installer from the existing dist folder")
    args = parser.parse_args()

    if args.installer:
        print(f"[installer] {build_installer(ROOT / 'dist' / args.name)}")
        return

    from core.update_config import PUBLIC_KEY_B64
    if not PUBLIC_KEY_B64:
        print("WARNING: core/update_config.py has no PUBLIC_KEY_B64 -- this build will "
              "report new versions but cannot install them. Run tools/make_signing_key.py.\n")

    print(f"{'=' * 60}")
    print(f"  NDT Inspector Build v{VERSION}")
    print(f"  Protection: {'NONE' if args.skip_compile else 'Cython (core, export, services)'}")
    print(f"{'=' * 60}\n")

    if not args.no_clean:
        clean()

    if args.skip_compile:
        # Same as nicegui-pack -- build directly from source
        app_dir = build_exe(ROOT, args.name)
    else:
        # Stage -> compile -> build
        staging = prepare_staging()
        cython_compile(staging)
        app_dir = build_exe(staging, args.name)
        if STAGING_DIR.exists():
            shutil.rmtree(STAGING_DIR)

    add_legal_files(app_dir)
    selftest(app_dir, args.name)
    setup = None if args.no_installer else build_installer(app_dir)

    total_mb = sum(f.stat().st_size for f in app_dir.rglob("*") if f.is_file()) / 1024 / 1024
    print(f"\n{'=' * 60}")
    print(f"  BUILD COMPLETE -- {total_mb:.1f} MB")
    print(f"  App folder: {app_dir}")
    if setup:
        print(f"  Installer:  {setup} ({setup.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
