import base64
import hashlib
import json
import zipfile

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


def _release(tmp_path, priv, version="9.0.0", files=None, url=None, tamper=False):
    """Write a zip + signed latest.json the way release.py does."""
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
    manifest = updater.sign_manifest(payload, priv)
    if tamper:
        manifest["payload"]["url"] = "https://evil.example/x.zip"
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(manifest))
    return path


def test_versions():
    assert updater.parse_version("v2.10.1") == (2, 10, 1)
    assert updater.parse_version("2.1") == (2, 1, 0)
    assert updater.is_newer("2.10.0", "2.9.9")
    assert not updater.is_newer("2.1.0", "2.1")
    assert not updater.is_newer("2.0.9", "2.1.0")


def test_check_finds_newer_signed_release(tmp_path, keys):
    manifest = _release(tmp_path, keys[0])
    info = updater.check_for_update("2.1.0", str(manifest))
    assert info.version == "9.0.0"
    assert info.url == str(tmp_path / "NDT-Inspector-9.0.0-win64.zip")  # relative to manifest
    assert info.notes == "Test release"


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
