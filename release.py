"""
Package a finished build as an update release.

Run after build_app.py:
  python release.py --sign --notes "Fixes X"          (CI does this on a v* tag)

Writes into release/:
  NDT-Inspector-<version>-Setup.exe    the installer build_app.py made; new
                                        installs, and updates from 2.4 on
  NDT-Inspector-Setup.exe               the same installer under a fixed name, so
                                        .../releases/latest/download/NDT-Inspector-Setup.exe
                                        always gives the newest version (the link
                                        to hand out for a first install)
  NDT-Inspector-<version>-win64.zip    the dist/NDT Inspector folder; updates
                                        for copies older than 2.4
  latest.json                           signed manifest the app checks
  notes.md                              release notes for the release page

Signing key: the NDT_UPDATE_SIGNING_KEY environment variable (base64 raw
Ed25519 private key, made by tools/make_signing_key.py).
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from version import __version__ as VERSION

ROOT = Path(__file__).parent
DIST = ROOT / "dist" / "NDT Inspector"
OUT = ROOT / "release"
RELEASES_REPO = "diabdimash/ndt-inspector-releases"
STABLE_SETUP = "NDT-Inspector-Setup.exe"
DOWNLOAD_LINK = f"https://github.com/{RELEASES_REPO}/releases/latest/download/{STABLE_SETUP}"


def zip_build(version: str) -> Path:
    if not (DIST / "NDT Inspector.exe").exists():
        sys.exit(f"No build found at {DIST}. Run build_app.py first.")
    OUT.mkdir(exist_ok=True)
    zip_path = OUT / f"NDT-Inspector-{version}-win64.zip"
    zip_path.unlink(missing_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in sorted(DIST.rglob("*")):
            if f.is_file():
                zf.write(f, Path("NDT Inspector") / f.relative_to(DIST))
    return zip_path


def copy_setup(version: str) -> Path:
    src = ROOT / "dist" / f"NDT-Inspector-{version}-Setup.exe"
    if not src.is_file():
        sys.exit(f"No installer found at {src}. Run build_app.py (without --no-installer) first.")
    shutil.copy2(src, OUT / STABLE_SETUP)
    return Path(shutil.copy2(src, OUT / src.name))


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser(description="Package and sign an NDT Inspector release")
    p.add_argument("--sign", action="store_true", help="sign latest.json (required for installable updates)")
    p.add_argument("--notes", default="", help="release notes; the first line is shown in the app")
    p.add_argument("--url-base", default=None,
                   help="where the zip and installer will be downloadable; default: the GitHub release of this version. "
                        "Use '' for files next to latest.json (network share / local test)")
    args = p.parse_args()

    if OUT.exists():
        shutil.rmtree(OUT)
    zip_path = zip_build(VERSION)
    setup_path = copy_setup(VERSION)

    base = (f"https://github.com/{RELEASES_REPO}/releases/download/v{VERSION}/"
            if args.url_base is None else args.url_base)
    notes = args.notes.strip()
    # url/sha256/size are the zip, which copies before 2.4 install; "setup"
    # is what 2.4 and later run. Both are covered by the signature.
    payload = {
        "version": VERSION,
        "url": base + zip_path.name,
        "sha256": sha256_of(zip_path),
        "size": zip_path.stat().st_size,
        "setup": {
            "url": base + setup_path.name,
            "sha256": sha256_of(setup_path),
            "size": setup_path.stat().st_size,
        },
        "notes": notes.splitlines()[0] if notes else "",
        "published": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    if args.sign:
        key = os.environ.get("NDT_UPDATE_SIGNING_KEY", "").strip()
        if not key:
            sys.exit("--sign needs the NDT_UPDATE_SIGNING_KEY environment variable")
        from core.update_config import PUBLIC_KEY_B64
        from core.updater import sign_manifest, verify_manifest
        manifest = sign_manifest(payload, key)
        if not PUBLIC_KEY_B64:
            sys.exit("core/update_config.py has no PUBLIC_KEY_B64; installed apps could not verify this")
        verify_manifest(manifest, PUBLIC_KEY_B64)  # signing key matches the key built into the app
    else:
        print("WARNING: unsigned manifest -- installed apps will refuse to install it")
        manifest = {"payload": payload, "signature": ""}

    (OUT / "latest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (OUT / "notes.md").write_text(notes or f"NDT Inspector {VERSION}", encoding="utf-8")
    for f in (setup_path, zip_path):
        print(f"Release v{VERSION}: {f.name} ({f.stat().st_size / 1024 / 1024:.1f} MB)  sha256 {sha256_of(f)}")
    print(f"  {OUT / 'latest.json'}")


if __name__ == "__main__":
    main()
