"""
Self-update for the packaged (Cython + PyInstaller) app.

Release layout (see release.py):
  latest.json               signed manifest, attached to every release
  NDT-Inspector-X.Y.Z-Setup.exe   the installer ("setup" in the manifest)
  NDT-Inspector-X.Y.Z-win64.zip   the whole onedir build, for copies before 2.4

Flow:
  1. check_for_update()  fetch latest.json, verify its Ed25519 signature,
                         compare versions; prefer the installer
  2. download_update()   download it, verify size + SHA-256; a zip is
                         unpacked into a staging folder next to the user's data
  3. install_and_restart() write a small .cmd script and start it detached;
                         the app then exits. The script waits for the app's
                         process to end (Windows locks loaded .pyd/.dll
                         files), backs up the install folder, runs the
                         installer silently into the same folder (or mirrors
                         the unpacked zip over it), rolls back if that
                         fails, and starts the app again.

The whole build is replaced each time: compiled .pyd modules are tied to the
bundled Python, so individual files are never patched. User data lives in
%LOCALAPPDATA%, outside the install folder, and is never touched.
"""

import base64
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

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
    setup: bool = False   # url is the installer, not the zip


# ── Versions ─────────────────────────────────────────────────────────────────

_VERSION_RE = re.compile(r"^\s*[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-.]?([A-Za-z]+)\.?(\d*))?")


def parse_version(v: str) -> tuple:
    """Sortable version key: 'v2.10.1' → (2, 10, 1, 1, 0).

    A pre-release ('2.2.0-rc1', '2.2.0b2') sorts before its release:
    '2.2.0-rc1' → (2, 2, 0, 0, 1). Unparseable versions sort lowest.
    """
    m = _VERSION_RE.match(v or "")
    if not m:
        return (0, 0, 0, 0, 0)
    major, minor, patch = (int(x) if x else 0 for x in m.group(1, 2, 3))
    pre_tag, pre_num = m.group(4), m.group(5)
    if pre_tag:
        return (major, minor, patch, 0, int(pre_num) if pre_num else 0)
    return (major, minor, patch, 1, 0)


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
        # http(s) for releases, file: for a network share; _is_url allows nothing else
        req = urllib.request.Request(loc, headers={"User-Agent": "NDT-Inspector-Updater"})  # noqa: S310
        return urllib.request.urlopen(req, timeout=_TIMEOUT)  # noqa: S310
    return open(loc, "rb")


def _resolve(base: str, ref: str) -> str:
    """Resolve the zip location relative to where the manifest came from."""
    if _is_url(ref) or os.path.isabs(ref):
        return ref
    if _is_url(base):
        return urllib.parse.urljoin(base, ref)
    return os.path.join(os.path.dirname(base), ref)


def check_for_update(current_version: str, location: str | None = None) -> UpdateInfo | None:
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
    package = payload.get("setup") or payload
    return UpdateInfo(
        version=payload["version"],
        url=_resolve(loc, package["url"]),
        sha256=package["sha256"].lower(),
        size=int(package["size"]),
        notes=payload.get("notes", ""),
        published=payload.get("published", ""),
        setup="setup" in payload,
    )


# ── Download + stage ─────────────────────────────────────────────────────────

def updates_dir() -> Path:
    d = get_data_dir() / "updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


_DOWNLOAD_LOCK = threading.Lock()


def download_update(
    info: UpdateInfo,
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Download, verify and stage a release. Returns the installer, or the
    unpacked app folder for a zip.

    Only one download runs at a time (a second call raises UpdateError
    instead of wiping the first one's files); setting ``cancel`` stops it.
    """
    if not _DOWNLOAD_LOCK.acquire(blocking=False):
        raise UpdateError("An update is already being downloaded")
    try:
        return _download_locked(info, progress, cancel)
    finally:
        _DOWNLOAD_LOCK.release()


def _download_locked(info, progress, cancel) -> Path:
    work = updates_dir()
    for old in work.iterdir():  # leftovers from earlier updates
        shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)

    # Kept short: the bundle's deepest files are ~110 characters below this
    # folder and Windows paths are limited to 260 characters.
    stage = work / f"v{info.version}"
    if info.setup:
        stage.mkdir()
        zip_path = stage / f"NDT-Inspector-{info.version}-Setup.exe"
    else:
        zip_path = work / f"NDT-Inspector-{info.version}.zip"
    h = hashlib.sha256()
    done = 0
    try:
        with _open(info.url) as src, open(zip_path, "wb") as dst:
            while True:
                if cancel is not None and cancel.is_set():
                    raise UpdateError("Download cancelled")
                chunk = src.read(1024 * 256)
                if not chunk:
                    break
                dst.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, info.size)
    except UpdateError:
        zip_path.unlink(missing_ok=True)
        raise
    except Exception as e:
        zip_path.unlink(missing_ok=True)
        raise UpdateError(f"Download failed: {e}") from e

    if done != info.size or h.hexdigest() != info.sha256:
        zip_path.unlink(missing_ok=True)
        raise UpdateError("Downloaded file is damaged (size or checksum mismatch)")
    if info.setup:
        return zip_path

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


def _find_app_dir(root: Path) -> Path | None:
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


def can_install() -> str | None:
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
# user keeps in the app folder is left alone. robocopy runs with /IS /IT so
# every file is copied, never skipped as "same" because its size and
# timestamp happen to match. "ping" is the delay because
# "timeout" needs an interactive console. Windows tools are called by full
# path: another "find" (e.g. Git's) may come first on PATH.
#
# The script text is pure ASCII and every path reaches it through an
# environment variable: cmd reads batch files in chunks and can garble a
# UTF-8 path at a chunk boundary, and "%" in a path written into the file
# would be expanded as a variable. Environment values are Unicode and are
# expanded only once.
_SCRIPT = r"""@echo off
"%SystemRoot%\System32\chcp.com" 65001 >nul
setlocal
set "SYS=%SystemRoot%\System32"
echo [%date% %time%] Updating "%NDT_U_DEST%" from "%NDT_U_NEW%" > "%NDT_U_LOG%"

rem Wait (max ~2 minutes) until this copy and any other running copy of the
rem app have exited: their open files would block the copy.
set /a TRIES=0
if not defined NDT_UPDATE_WAIT_TRIES set "NDT_UPDATE_WAIT_TRIES=120"
:wait
"%SYS%\tasklist.exe" /FI "PID eq %NDT_U_PID%" /NH 2>nul | "%SYS%\find.exe" /I "%NDT_U_EXE%" >nul
if not errorlevel 1 goto still_running
"%SYS%\tasklist.exe" /FI "IMAGENAME eq %NDT_U_EXE%" /FI "USERNAME eq %USERDOMAIN%\%USERNAME%" /NH 2>nul | "%SYS%\find.exe" /I "%NDT_U_EXE%" >nul
if errorlevel 1 goto go
:still_running
set /a TRIES+=1
if %TRIES% GEQ %NDT_UPDATE_WAIT_TRIES% goto timeout
"%SYS%\PING.EXE" -n 2 127.0.0.1 >nul
goto wait

:go
"%SYS%\robocopy.exe" "%NDT_U_DEST%\_internal" "%NDT_U_BACKUP%\_internal" /MIR /IS /IT /R:3 /W:1 /NFL /NDL /NJH /NJS /NP >> "%NDT_U_LOG%"
if errorlevel 8 goto fail_backup
copy /Y "%NDT_U_DEST%\%NDT_U_EXE%" "%NDT_U_BACKUP%\%NDT_U_EXE%" >> "%NDT_U_LOG%"
if errorlevel 1 goto fail_backup
if defined NDT_U_SETUP goto run_setup

"%SYS%\robocopy.exe" "%NDT_U_NEW%\_internal" "%NDT_U_DEST%\_internal" /MIR /IS /IT /R:10 /W:1 /NFL /NDL /NJH /NJS /NP >> "%NDT_U_LOG%"
if errorlevel 8 goto rollback
copy /Y "%NDT_U_NEW%\%NDT_U_EXE%" "%NDT_U_DEST%\%NDT_U_EXE%" >> "%NDT_U_LOG%"
if errorlevel 1 goto rollback
goto installed

rem Silent installer into the same folder (Inno Setup; exit code 0 = done)
:run_setup
"%NDT_U_SETUP%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /SP- /DIR="%NDT_U_DEST%" /LOG="%NDT_U_SETUP_LOG%"
if errorlevel 1 goto rollback

:installed
echo [%date% %time%] Update installed >> "%NDT_U_LOG%"
call :restart
rmdir /S /Q "%NDT_U_NEW%" 2>nul
exit /b 0

:rollback
echo [%date% %time%] UPDATE FAILED: the new version could not be installed, previous version restored >> "%NDT_U_LOG%"
"%SYS%\robocopy.exe" "%NDT_U_BACKUP%\_internal" "%NDT_U_DEST%\_internal" /MIR /IS /IT /R:10 /W:1 /NFL /NDL /NJH /NJS /NP >> "%NDT_U_LOG%"
copy /Y "%NDT_U_BACKUP%\%NDT_U_EXE%" "%NDT_U_DEST%\%NDT_U_EXE%" >> "%NDT_U_LOG%"
call :restart
exit /b 1

:fail_backup
echo [%date% %time%] UPDATE FAILED: could not back up the current version, update cancelled >> "%NDT_U_LOG%"
call :restart
exit /b 1

:timeout
echo [%date% %time%] UPDATE FAILED: NDT Inspector was still running, update cancelled >> "%NDT_U_LOG%"
call :restart
exit /b 1

:restart
if not defined NDT_UPDATE_NO_RESTART start "" "%NDT_U_DEST%\%NDT_U_EXE%"
exit /b 0
"""


def update_script_env(pid: int, new: Path, dest: Path, backup: Path, log_path: Path,
                      exe: str = APP_EXE) -> dict:
    """Environment for the update script (paths travel as Unicode values).

    ``new`` is the unpacked app folder, or the installer to run silently."""
    env = dict(os.environ)
    env.pop("NDT_U_SETUP", None)
    if new.is_file():
        env.update(NDT_U_SETUP=str(new), NDT_U_SETUP_LOG=str(log_path.with_name("setup.log")))
        new = new.parent   # removed after a successful update
    env.update({
        "NDT_U_PID": str(pid), "NDT_U_NEW": str(new), "NDT_U_DEST": str(dest),
        "NDT_U_BACKUP": str(backup), "NDT_U_LOG": str(log_path), "NDT_U_EXE": exe,
    })
    return env


def write_update_script(path: Path) -> Path:
    path.write_bytes(_SCRIPT.replace("\n", "\r\n").encode("ascii"))
    return path


def tidy_updates_dir() -> None:
    """At start-up no update is running (the update script waits for the app
    to exit), so the previous version's backup (~110 MB) and staged downloads
    are no longer needed. The logs are kept."""
    for p in updates_dir().iterdir():
        if p.is_dir() and (p.name == "previous-version" or p.name.startswith("v")):
            shutil.rmtree(p, ignore_errors=True)


def last_update_problem() -> str | None:
    """If the last update attempt failed, its message (reported only once)."""
    log_path = updates_dir() / "update.log"
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    failed = [ln for ln in lines if "UPDATE FAILED:" in ln]
    if not failed:
        return None
    try:
        log_path.replace(log_path.with_name("update.last.log"))
    except OSError:
        pass
    return failed[-1].split("UPDATE FAILED:", 1)[1].strip()


def install_and_restart(staged: Path) -> Path:
    """Start the detached update script for what download_update() staged.
    The caller must exit the app right after.

    Returns the path of the log the script writes.
    """
    reason = can_install()
    if reason:
        raise UpdateError(reason)
    work = updates_dir()
    log_path = work / "update.log"
    script = write_update_script(work / "apply_update.cmd")
    env = update_script_env(os.getpid(), staged, install_dir(),
                            work / "previous-version", log_path)

    flags = 0
    if os.name == "nt":
        # Hidden console of its own, independent of the app's process
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    cmd = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")
    subprocess.Popen(  # noqa: S603 - runs the script this function just wrote
        [cmd, "/c", str(script)],
        cwd=tempfile.gettempdir(),   # never hold a handle on the install folder
        env=env,
        creationflags=flags,
        close_fds=True,
    )
    log.info("Update script started: %s (log: %s)", script, log_path)
    return log_path
