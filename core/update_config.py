"""
Where the app looks for updates, and the key that release manifests must be
signed with. Compiled with Cython in the protected build.

PUBLIC_KEY_B64 is written by tools/make_signing_key.py. While it is empty
the app still reports new versions but refuses to install them.
"""

# latest.json attached to the newest release of the public releases-only repo
MANIFEST_URL = (
    "https://github.com/diabdimash/ndt-inspector-releases/releases/latest/download/latest.json"
)

# Shown to users who cannot install in place (e.g. read-only app folder)
RELEASES_PAGE = "https://github.com/diabdimash/ndt-inspector-releases/releases/latest"

# How often a running app re-checks (the check also runs at every start)
CHECK_INTERVAL_HOURS = 6

# Raw Ed25519 public key, base64. The matching private key is the
# NDT_UPDATE_SIGNING_KEY secret of the private source repo.
PUBLIC_KEY_B64 = "t33K1VLAxMysK6t/BdWfPpbgh0eS2ee8JAsDKmRY0/M="

# Environment variable that overrides MANIFEST_URL (a URL, or a path to a
# latest.json on a network share). Used for testing and offline sites.
MANIFEST_ENV = "NDT_UPDATE_MANIFEST"
