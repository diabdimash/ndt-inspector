"""
Create the Ed25519 key pair that signs update manifests.

  python tools/make_signing_key.py [private-key-file]

- writes the PUBLIC key into core/update_config.py (commit that change; it is
  compiled into every build so installed apps can verify updates)
- writes the PRIVATE key to a file outside the repository (default
  %USERPROFILE%\\ndt_inspector_update_signing_key.txt). Put its contents in
  the source repo's Actions secret NDT_UPDATE_SIGNING_KEY, keep a backup
  somewhere safe, and never commit it.

Replacing the key later means installed apps (which only trust the old
public key) must first be updated to a build that contains the new one.
"""

import base64
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "core" / "update_config.py"


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path.home() / "ndt_inspector_update_signing_key.txt"
    if out.exists():
        sys.exit(f"{out} already exists; refusing to overwrite an existing signing key")
    if ROOT in out.resolve().parents:
        sys.exit("Keep the private key outside the repository")

    key = Ed25519PrivateKey.generate()
    priv = base64.b64encode(key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())).decode()
    pub = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()

    text = CONFIG.read_text(encoding="utf-8")
    new, n = re.subn(r'^PUBLIC_KEY_B64 = ".*"$', f'PUBLIC_KEY_B64 = "{pub}"', text, flags=re.M)
    if n != 1:
        sys.exit(f"Could not find PUBLIC_KEY_B64 in {CONFIG}")

    out.write_text(priv + "\n", encoding="ascii")
    CONFIG.write_text(new, encoding="utf-8")
    print(f"Public key written to {CONFIG.relative_to(ROOT)}: {pub}")
    print(f"Private key written to {out}")
    print("Next: add the private key file's contents as the GitHub Actions secret "
          "NDT_UPDATE_SIGNING_KEY, back it up, then commit core/update_config.py.")


if __name__ == "__main__":
    main()
