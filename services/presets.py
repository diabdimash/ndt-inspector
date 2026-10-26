"""Models (manufacturers) and their nominal wall thicknesses."""

from core import presets as core_presets
from core import storage
from core.presets import (
    BUILT_IN_MANUFACTURERS,
    PIPE_TYPE_CODES,
    get_joint_types,
    get_manufacturers,
    get_pipe_types,
    manufacturer_options,
)

__all__ = [
    "BUILT_IN_MANUFACTURERS",
    "PIPE_TYPE_CODES",
    "add_model",
    "delete_model",
    "detection_words",
    "get_joint_types",
    "get_manufacturers",
    "get_pipe_types",
    "load",
    "manufacturer_options",
    "model_usage",
    "reset_model",
    "update_entry",
]


def load() -> dict:
    """The shared presets object (built-ins plus the user's own values)."""
    return core_presets.load_presets()


def model_usage(name: str) -> int:
    """How many sessions use a model."""
    return storage.manufacturer_usage(name)


def add_model(presets: dict, name: str) -> str | None:
    """Add a model with default values. Returns an error message or None."""
    name = (name or "").strip()
    if not name:
        return "Enter a name"
    if name in presets:
        return f"{name} already exists"
    core_presets.add_manufacturer(presets, name)
    core_presets.save_presets(presets)
    return None


def delete_model(presets: dict, name: str) -> str | None:
    """Delete one of the user's models. Returns an error message or None."""
    if name in BUILT_IN_MANUFACTURERS:
        return f"{name} is built in and cannot be deleted"
    used = model_usage(name)
    if used:
        return f"{name} is used by {used} session{'s' if used != 1 else ''} and cannot be deleted"
    core_presets.delete_manufacturer(presets, name)
    core_presets.save_presets(presets)
    return None


def reset_model(presets: dict, name: str) -> None:
    core_presets.reset_manufacturer(presets, name)
    core_presets.save_presets(presets)


def update_entry(presets: dict, model: str, pipe_type: str, joint_type: str,
                 nominal_in: float | None, diameter_in: float | None) -> str | None:
    """Change one pipe/joint entry. Returns an error message or None."""
    if not nominal_in or nominal_in <= 0:
        return "Nominal wall must be greater than 0"
    if diameter_in is not None and diameter_in <= 0:
        return "Outside diameter must be greater than 0"
    entry = presets[model][pipe_type][joint_type]
    new = {"nominal_wall_in": float(nominal_in),
           "external_diameter_in": float(diameter_in or entry.get("external_diameter_in", 0))}
    if all(entry.get(k) == v for k, v in new.items()):
        return None
    entry.update(new)
    core_presets.save_presets(presets)
    return None


def detection_words() -> dict[str, list[str]]:
    """File-name words that set each pipe type."""
    return {pt: list(words) for pt, words in core_presets._PIPE_TYPE_PATTERNS.items()}
