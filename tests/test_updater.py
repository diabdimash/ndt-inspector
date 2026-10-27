import base64
import hashlib
import json
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core import update_config, updater


@pytest.fixture
def keys(monkeypatch):
    key = Ed25519PrivateKey.generate()
    priv = base64.b64encode(key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())).decode()
    pub = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    monkeypatch.setattr(update_config, "PUBLIC_KEY_B64", pub)
    return priv, pub


def _release(tmp_path, priv, version="9.0.0", files=None, url=None, tamper=False, setup=None):
    """Write a zip (+ installer) + signed latest.json the way release.py does."""
    files = files or {"NDT Inspector/NDT Inspector.exe": b"exe",
                      "NDT Inspector/_internal/base_library.zip": b"lib"}
    zip_path = tmp_path / f"NDT-Inspector-{version}-win64.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    payload = {
        "version": version,
        "url": url if url is not None else zip_path.name,
        "sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
        "size": zip_path.stat().st_size,
        "notes": "Test release",
    }
    if setup is not None:
        exe = tmp_path / f"NDT-Inspector-{version}-Setup.exe"
        exe.write_bytes(setup)
        payload["setup"] = {"url": exe.name, "sha256": hashlib.sha256(setup).hexdigest(),
                            "size": len(setup)}
    manifest = updater.sign_manifest(payload, priv)
    if tamper:
        manifest["payload"]["url"] = "https://evil.example/x.zip"
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(manifest))
    return path


def test_versions():
    assert updater.parse_version("v2.10.1")[:3] == (2, 10, 1)
    assert updater.parse_version("2.1")[:3] == (2, 1, 0)
    assert updater.is_newer("2.10.0", "2.9.9")
    assert not updater.is_newer("2.1.0", "2.1")
    assert not updater.is_newer("2.0.9", "2.1.0")


def test_pre_releases_sort_before_their_release():
    assert updater.is_newer("2.2.0", "2.2.0-rc1")          # rc users get the release
    assert updater.is_newer("2.2.0-rc2", "2.2.0-rc1")
    assert updater.is_newer("2.2.0-rc1", "2.1.9")
    assert not updater.is_newer("2.2.0-rc1", "2.2.0")
    assert updater.is_newer("2.2.10", "2.2.9-beta3")       # digits are not glued together


def test_check_finds_newer_signed_release(tmp_path, keys):
    manifest = _release(tmp_path, keys[0])
    info = updater.check_for_update("2.1.0", str(manifest))
    assert info.version == "9.0.0"
    assert info.url == str(tmp_path / "NDT-Inspector-9.0.0-win64.zip")  # relative to manifest
    assert info.notes == "Test release"


def test_check_prefers_the_installer(tmp_path, keys):
    manifest = _release(tmp_path, keys[0], setup=b"setup")
    info = updater.check_for_update("2.1.0", str(manifest))
    assert info.setup
    assert info.url == str(tmp_path / "NDT-Inspector-9.0.0-Setup.exe")
    assert info.size == 5
    # Copies before 2.4 read only the top-level zip fields, still signed
    payload = json.loads(manifest.read_text())["payload"]
    assert payload["url"].endswith("-win64.zip")


def test_check_returns_none_when_current(tmp_path, keys):
    manifest = _release(tmp_path, keys[0], version="2.1.0")
    assert updater.check_for_update("2.1.0", str(manifest)) is None


def test_tampered_manifest_rejected(tmp_path, keys):
    manifest = _release(tmp_path, keys[0], tamper=True)
    with pytest.raises(updater.UpdateError, match="signature"):
        updater.check_for_update("2.1.0", str(manifest))


def test_manifest_signed_with_other_key_rejected(tmp_path, keys):
    other = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())
    manifest = _release(tmp_path, base64.b64encode(other).decode())
    with pytest.raises(updater.UpdateError):
        updater.check_for_update("2.1.0", str(manifest))


def test_no_key_configured_refuses(tmp_path, keys, monkeypatch):
    manifest = _release(tmp_path, keys[0])
    monkeypatch.setattr(update_config, "PUBLIC_KEY_B64", "")
    with pytest.raises(updater.UpdateError, match="not configured"):
        updater.check_for_update("2.1.0", str(manifest))


def test_download_verifies_and_stages(tmp_path, keys):
    info = updater.check_for_update("2.1.0", str(_release(tmp_path, keys[0])))
    seen = []
    app_dir = updater.download_update(info, lambda d, t: seen.append((d, t)))
    assert (app_dir / "NDT Inspector.exe").read_bytes() == b"exe"
    assert (app_dir / "_internal").is_dir()
    assert seen[-1] == (info.size, info.size)
    assert not list(updater.updates_dir().glob("*.zip"))  # zip removed after unpacking


def test_download_stages_the_installer_as_is(tmp_path, keys):
    info = updater.check_for_update("2.1.0", str(_release(tmp_path, keys[0], setup=b"setup")))
    staged = updater.download_update(info)
    assert staged.is_file() and staged.read_bytes() == b"setup"
    assert staged.parent.parent == updater.updates_dir()


def test_download_rejects_checksum_mismatch(tmp_path, keys):
    info = updater.check_for_update("2.1.0", str(_release(tmp_path, keys[0])))
    info.sha256 = "0" * 64
    with pytest.raises(updater.UpdateError, match="damaged"):
        updater.download_update(info)


def test_download_rejects_unsafe_paths(tmp_path, keys):
    manifest = _release(tmp_path, keys[0], files={
        "NDT Inspector/NDT Inspector.exe": b"exe",
        "NDT Inspector/_internal/x": b"x",
        "../../evil.txt": b"boom",
    })
    info = updater.check_for_update("2.1.0", str(manifest))
    with pytest.raises(updater.UpdateError, match="Unsafe path"):
        updater.download_update(info)


def test_download_rejects_archive_without_app(tmp_path, keys):
    manifest = _release(tmp_path, keys[0], files={"readme.txt": b"hi"})
    info = updater.check_for_update("2.1.0", str(manifest))
    with pytest.raises(updater.UpdateError, match="does not contain"):
        updater.download_update(info)


def test_install_refused_when_running_from_source():
    assert "packaged app" in updater.can_install()
    with pytest.raises(updater.UpdateError):
        updater.install_and_restart(updater.updates_dir())


def test_cancel_stops_download_and_cleans_up(tmp_path, keys):
    import threading
    info = updater.check_for_update("2.1.0", str(_release(tmp_path, keys[0])))
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(updater.UpdateError, match="cancelled"):
        updater.download_update(info, cancel=cancel)
    assert not list(updater.updates_dir().glob("*.zip"))


def test_only_one_download_at_a_time(tmp_path, keys):
    info = updater.check_for_update("2.1.0", str(_release(tmp_path, keys[0])))
    assert updater._DOWNLOAD_LOCK.acquire(blocking=False)
    try:
        with pytest.raises(updater.UpdateError, match="already"):
            updater.download_update(info)
    finally:
        updater._DOWNLOAD_LOCK.release()


@pytest.mark.skipif(__import__("os").name != "nt", reason="Windows update script")
@pytest.mark.parametrize("folder", ["Tools 100%", "Ünïcødé & (x) ^y", "中文 - ü!%PATH%"])
def test_update_script_swaps_build_and_keeps_user_files(tmp_path, monkeypatch, folder):
    """Runs the real .cmd against dummy app folders (no app is started)."""
    import subprocess
    exe = "NDTTestApp.exe"   # nothing by this name runs, so the script does not wait
    dest, new = tmp_path / folder / "app", tmp_path / "new"
    for d, tag in ((dest, b"old"), (new, b"new")):
        (d / "_internal").mkdir(parents=True)
        (d / exe).write_bytes(tag)
        (d / "_internal" / "lib.bin").write_bytes(tag)
    (dest / "_internal" / "stale.bin").write_bytes(b"x")       # removed by the mirror
    (dest / "my notes.txt").write_text("keep")                  # user file, kept
    script = tmp_path / "apply.cmd"
    log_path = tmp_path / "update.log"
    updater.write_update_script(script)
    env = updater.update_script_env(999999, new, dest, tmp_path / "backup", log_path, exe=exe)
    env["NDT_UPDATE_NO_RESTART"] = "1"
    r = subprocess.run(["cmd.exe", "/c", str(script)], env=env, timeout=120)
    assert r.returncode == 0, log_path.read_text(encoding="utf-8", errors="replace")
    why = log_path.read_text(encoding="utf-8", errors="replace") + " FILES: " + repr(sorted(
        (str(p.relative_to(tmp_path)), p.read_bytes()) for p in tmp_path.rglob("*.exe")))
    assert (dest / exe).read_bytes() == b"new", why
    assert (dest / "_internal" / "lib.bin").read_bytes() == b"new", why
    assert not (dest / "_internal" / "stale.bin").exists()
    assert (dest / "my notes.txt").read_text() == "keep"
    assert (tmp_path / "backup" / exe).read_bytes() == b"old"
    assert updater.last_update_problem() is None


def test_failed_update_is_reported_once():
    log_path = updater.updates_dir() / "update.log"
    log_path.write_text("[x] Updating\n[y] UPDATE FAILED: NDT Inspector was still running, update cancelled\n")
    assert "still running" in updater.last_update_problem()
    assert updater.last_update_problem() is None


@pytest.mark.skipif(__import__("os").name != "nt", reason="Windows update script")
def test_update_script_waits_for_running_app_and_cancels_safely(tmp_path):
    """While a process with the app's name runs, nothing is replaced."""
    import os
    import subprocess
    import sys
    exe = os.path.basename(sys.executable)          # this test's own python.exe is running
    dest, new = tmp_path / "app", tmp_path / "new"
    for d, tag in ((dest, b"old"), (new, b"new")):
        (d / "_internal").mkdir(parents=True)
        (d / exe).write_bytes(tag)
    script = tmp_path / "apply.cmd"
    log_path = tmp_path / "update.log"
    updater.write_update_script(script)
    env = updater.update_script_env(os.getpid(), new, dest, tmp_path / "backup", log_path, exe=exe)
    env.update(NDT_UPDATE_NO_RESTART="1", NDT_UPDATE_WAIT_TRIES="2")
    r = subprocess.run(["cmd.exe", "/c", str(script)], env=env, timeout=60)
    assert r.returncode == 1
    assert (dest / exe).read_bytes() == b"old"
    assert "still running" in log_path.read_text(encoding="utf-8", errors="replace")


@pytest.mark.skipif(__import__("os").name != "nt", reason="Windows update script")
def test_failed_silent_install_restores_the_previous_version(tmp_path):
    """The installer runs in place of the copy; if it fails, the backup comes back."""
    import shutil
    import subprocess
    import sys
    exe = "NDTTestApp.exe"
    dest, stage = tmp_path / "Tools 100%" / "app", tmp_path / "v9"
    (dest / "_internal").mkdir(parents=True)
    (dest / exe).write_bytes(b"old")
    (dest / "_internal" / "lib.bin").write_bytes(b"old")
    stage.mkdir()
    # python.exe stands in for the installer: given "/VERYSILENT" as a script
    # name, it exits with an error, as a failed Setup would
    setup = Path(shutil.copy2(sys.executable, stage / "Setup.exe"))
    script = tmp_path / "apply.cmd"
    log_path = tmp_path / "update.log"
    updater.write_update_script(script)
    env = updater.update_script_env(999999, setup, dest, tmp_path / "backup", log_path, exe=exe)
    assert env["NDT_U_NEW"] == str(stage)
    env["NDT_UPDATE_NO_RESTART"] = "1"
    r = subprocess.run(["cmd.exe", "/c", str(script)], env=env, timeout=120,
                       capture_output=True)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    assert r.returncode == 1, text
    assert "could not be installed, previous version restored" in text
    assert (dest / exe).read_bytes() == b"old"
    assert (dest / "_internal" / "lib.bin").read_bytes() == b"old"
