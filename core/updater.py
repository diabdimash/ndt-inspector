"""
Self-update for the packaged (Cython + PyInstaller) app.

Release layout (see release.py):
  latest.json               signed manifest, attached to every release
  NDT-Inspector-X.Y.Z-win64.zip   the whole onedir build

Flow:
  1. check_for_update()  fetch latest.json, verify its Ed25519 signature,
                         compare versions
  2. download_update()   download the zip, verify size + SHA-256, unpack it
                         into a staging folder next to the user's data
  3. install_and_restart() write a small .cmd script and start it detached;
                         the app then exits. The script waits for the app's
                         process to end (Windows locks loaded .pyd/.dll
                         files), backs up the install folder, mirrors the new
                         build over it, rolls back if that fails, and starts
                         the app again.

The whole build is replaced each time: compiled .pyd modules are tied to the
bundled Python, so individual files are never patched. User data lives in
%LOCALAPPDATA%, outside the install folder, and is never touched.
"""

import base64
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from core import update_config

from core.paths import get_data_dir

log = logging.getLogger(__name__)

APP_EXE = "NDT Inspector.exe"
_TIMEOUT = 15


class UpdateError(Exception):
    """An update could not be checked, downloaded or installed."""


@dataclass
class UpdateInfo:
    version: str
    url: str          # absolute URL or local path of the zip
    sha256: str
    size: int
    notes: str = ""
    published: str = ""


# ── Versions ─────────────────────────────────────────────────────────────────

def parse_version(v: str) -> tuple:
    """'v2.10.1' → (2, 10, 1). Non-numeric parts sort as 0."""
    parts = []
    for p in v.strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


# ── Manifest signing ─────────────────────────────────────────────────────────

def canonical_payload(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_manifest(manifest: dict, public_key_b64: str) -> dict:
    """Return the manifest payload if its signature is valid, else raise."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        payload = manifest["payload"]
        signature = base64.b64decode(manifest["signature"])
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
    except Exception as e:
        raise UpdateError(f"Malformed update manifest: {e}") from e
    try:
        key.verify(signature, canonical_payload(payload))
    except InvalidSignature as e:
        raise UpdateError("Update manifest signature is invalid") from e
    return payload


def sign_manifest(payload: dict, private_key_b64: str) -> dict:
    """Used by release.py. Returns {'payload': ..., 'signature': ...}."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_key_b64))
    sig = key.sign(canonical_payload(payload))
    return {"payload": payload, "signature": base64.b64encode(sig).decode("ascii")}


# ── Fetching ─────────────────────────────────────────────────────────────────

def manifest_location() -> str:
    return os.environ.get(update_config.MANIFEST_ENV) or update_config.MANIFEST_URL


def _is_url(loc: str) -> bool:
    return urllib.parse.urlparse(loc).scheme in ("http", "https", "file")


def _open(loc: str):
    if _is_url(loc):
        req = urllib.request.Request(loc, headers={"User-Agent": "NDT-Inspector-Updater"})
        return urllib.request.urlopen(req, timeout=_TIMEOUT)
    return open(loc, "rb")


def _resolve(base: str, ref: str) -> str:
    """Resolve the zip location relative to where the manifest came from."""
    if _is_url(ref) or os.path.isabs(ref):
        return ref
    if _is_url(base):
        return urllib.parse.urljoin(base, ref)
    return os.path.join(os.path.dirname(base), ref)


def check_for_update(current_version: str, location: Optional[str] = None) -> Optional[UpdateInfo]:
    """Return info about a newer release, or None if this version is current.

    Raises UpdateError when the manifest cannot be read or is not signed
    with the app's key.
    """
    loc = location or manifest_location()
    try:
        with _open(loc) as r:
            manifest = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        raise UpdateError(f"Could not read update information: {e}") from e

    if not update_config.PUBLIC_KEY_B64:
        raise UpdateError("Updates are not configured in this build (no signing key)")
    payload = verify_manifest(manifest, update_config.PUBLIC_KEY_B64)

    if not is_newer(payload["version"], current_version):
        return None
    return UpdateInfo(
        version=payload["version"],
        url=_resolve(loc, payload["url"]),
        sha256=payload["sha256"].lower(),
        size=int(payload["size"]),
        notes=payload.get("notes", ""),
        published=payload.get("published", ""),
    )


# ── Download + stage ─────────────────────────────────────────────────────────

def updates_dir() -> Path:
    d = get_data_dir() / "updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def download_update(
    info: UpdateInfo,
    progress: Optional[Callable[[int, int], None]] = None,
) -> Path:
    """Download, verify and unpack a release. Returns the staged app folder."""
    work = updates_dir()
    for old in work.iterdir():  # leftovers from earlier updates
        shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)

    zip_path = work / f"NDT-Inspector-{info.version}.zip"
    h = hashlib.sha256()
    done = 0
    try:
        with _open(info.url) as src, open(zip_path, "wb") as dst:
            while True:
                chunk = src.read(1024 * 256)
                if not chunk:
                    break
                dst.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, info.size)
    except Exception as e:
        raise UpdateError(f"Download failed: {e}") from e

    if done != info.size or h.hexdigest() != info.sha256:
        zip_path.unlink(missing_ok=True)
        raise UpdateError("Downloaded file is damaged (size or checksum mismatch)")

    # Kept short: the bundle's deepest files are ~110 characters below this
    # folder and Windows paths are limited to 260 characters.
    stage = work / f"v{info.version}"
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for name in zf.namelist():  # refuse paths that escape the folder
                target = (stage / name).resolve()
                if stage.resolve() not in target.parents and target != stage.resolve():
                    raise UpdateError(f"Unsafe path in update archive: {name}")
            zf.extractall(stage)
    except zipfile.BadZipFile as e:
        raise UpdateError(f"Update archive is not a valid zip: {e}") from e
    finally:
        zip_path.unlink(missing_ok=True)

    app_dir = _find_app_dir(stage)
    if app_dir is None:
        raise UpdateError(f"Update archive does not contain {APP_EXE}")
    return app_dir


def _find_app_dir(root: Path) -> Optional[Path]:
    def ok(d: Path) -> bool:
        return (d / APP_EXE).is_file() and (d / "_internal").is_dir()
    if ok(root):
        return root
    for child in root.iterdir():
        if child.is_dir() and ok(child):
            return child
    return None


# ── Install ──────────────────────────────────────────────────────────────────

def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    return Path(sys.executable).resolve().parent


def can_install() -> Optional[str]:
    """None if this copy can update itself, else the reason it cannot."""
    if not is_frozen():
        return "Updates install only in the packaged app (running from source)"
    d = install_dir()
    try:
        probe = d / ".ndt_update_write_test"
        probe.write_text("x")
        probe.unlink()
    except OSError:
        return (f"The app folder {d} is not writable. Move the app to a folder "
                "you own (for example Documents) or ask IT to update it.")
    return None


# Only the exe and its _internal folder are replaced, so anything else a
# user keeps in the app folder is left alone. "ping" is the delay because
# "timeout" needs an interactive console.
_SCRIPT = r"""@echo off
chcp 65001 >nul
setlocal
set "PID={pid}"
set "NEW={new}"
set "DEST={dest}"
set "BACKUP={backup}"
set "LOG={log}"
echo [%date% %time%] Updating "%DEST%" from "%NEW%" > "%LOG%"

rem Wait (max ~2 minutes) for the running app to exit
set /a TRIES=0
:wait
tasklist /FI "PID eq %PID%" /NH 2>nul | find /I "{exe}" >nul
if errorlevel 1 goto go
set /a TRIES+=1
if %TRIES% GEQ 120 goto timeout
ping -n 2 127.0.0.1 >nul
goto wait

:go
robocopy "%DEST%\_internal" "%BACKUP%\_internal" /MIR /R:3 /W:1 /NFL /NDL /NJH /NJS /NP >> "%LOG%"
if errorlevel 8 goto fail_backup
copy /Y "%DEST%\{exe}" "%BACKUP%\{exe}" >> "%LOG%"
if errorlevel 1 goto fail_backup

robocopy "%NEW%\_internal" "%DEST%\_internal" /MIR /R:10 /W:1 /NFL /NDL /NJH /NJS /NP >> "%LOG%"
if errorlevel 8 goto rollback
copy /Y "%NEW%\{exe}" "%DEST%\{exe}" >> "%LOG%"
if errorlevel 1 goto rollback

echo [%date% %time%] Update installed >> "%LOG%"
start "" "%DEST%\{exe}"
rmdir /S /Q "%NEW%" 2>nul
exit /b 0

:rollback
echo [%date% %time%] Copy failed, restoring backup >> "%LOG%"
robocopy "%BACKUP%\_internal" "%DEST%\_internal" /MIR /R:10 /W:1 /NFL /NDL /NJH /NJS /NP >> "%LOG%"
copy /Y "%BACKUP%\{exe}" "%DEST%\{exe}" >> "%LOG%"
start "" "%DEST%\{exe}"
exit /b 1

:fail_backup
echo [%date% %time%] Could not back up the current version, update cancelled >> "%LOG%"
start "" "%DEST%\{exe}"
exit /b 1

:timeout
echo [%date% %time%] App did not exit, update cancelled >> "%LOG%"
exit /b 1
"""


def install_and_restart(staged_app_dir: Path) -> Path:
    """Start the detached swap script. The caller must exit the app right after.

    Returns the path of the log the script writes.
    """
    reason = can_install()
    if reason:
        raise UpdateError(reason)
    work = updates_dir()
    log_path = work / "update.log"
    script = work / "apply_update.cmd"
    script.write_text(_SCRIPT.format(
        pid=os.getpid(),
        new=str(staged_app_dir),
        dest=str(install_dir()),
        backup=str(work / "previous-version"),
        log=str(log_path),
        exe=APP_EXE,
    ), encoding="utf-8")

    flags = 0
    if os.name == "nt":
        # Hidden console of its own, independent of the app's process
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    subprocess.Popen(
        ["cmd.exe", "/c", str(script)],
        cwd=tempfile.gettempdir(),   # never hold a handle on the install folder
        creationflags=flags,
        close_fds=True,
    )
    log.info("Update script started: %s (log: %s)", script, log_path)
    return log_path
