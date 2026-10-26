"""Facts every report states, so a printed report can be traced and read
correctly on its own."""

from core.cleanliness import THRESHOLD_GOOD, THRESHOLD_WARNING, UPPER_THRESHOLD_MULTIPLIER
from version import __version__


def provenance(generated_by: str = "") -> str:
    who = f" by {generated_by}" if generated_by else ""
    return f"NDT Inspector v{__version__}, generated{who}"


def method_note() -> str:
    return (
        f"Quality = share of cells holding a valid reading (data quality, not a pipe-integrity "
        f"verdict). GOOD \u2265 {THRESHOLD_GOOD:g}%, WARNING \u2265 {THRESHOLD_WARNING:g}%, "
        f"otherwise FAIL. Filtered: empty/zero, negative, above "
        f"{UPPER_THRESHOLD_MULTIPLIER * 100:g}% of nominal, and below the minimum unless "
        f"confirmed real on the A-scan."
    )
