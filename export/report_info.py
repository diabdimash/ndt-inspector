"""Facts every report states, so a printed report can be traced and read
correctly on its own."""

from version import __version__


def provenance(generated_by: str = "") -> str:
    who = f" by {generated_by}" if generated_by else ""
    return f"NDT Inspector v{__version__}, generated{who}"

