"""
Manufacturer presets for NDT Inspector.

Stores nominal wall thicknesses per manufacturer / pipe-type / joint
combination.  Ships with three built-in manufacturers (MR-6, HMF, FT-H)
and supports user-defined custom manufacturers saved to disk.
"""

import copy
import json
import logging
import os
import re
from pathlib import Path

from core.paths import get_data_dir

log = logging.getLogger(__name__)


# ── Built-in defaults ────────────────────────────────────────────────────────

_DEFAULT_PRESETS: dict = {
    "MR-6": {
        "Main Tube": {
            "Slick":   {"nominal_wall_in": 1.000, "external_diameter_in": 21.25},
            "Buoyant": {"nominal_wall_in": 1.000, "external_diameter_in": 21.25},
        },
        "Choke/Kill Line": {
            "Standard": {"nominal_wall_in": 1.000, "external_diameter_in": 6.5},
        },
        "Booster Line": {
            "Standard": {"nominal_wall_in": 0.500, "external_diameter_in": 5.0},
        },
    },
    "HMF": {
        "Main Tube": {
            "Slick":   {"nominal_wall_in": 1.000, "external_diameter_in": 21.25},
            "Buoyant": {"nominal_wall_in": 0.875, "external_diameter_in": 21.25},
        },
        "Choke/Kill Line": {
            "Standard": {"nominal_wall_in": 1.000, "external_diameter_in": 6.5},
        },
        "Booster Line": {
            "Standard": {"nominal_wall_in": 0.500, "external_diameter_in": 5.0},
        },
    },
    "FT-H": {
        "Main Tube": {
            "Slick":   {"nominal_wall_in": 1.000, "external_diameter_in": 21.25},
            "Buoyant": {"nominal_wall_in": 1.000, "external_diameter_in": 21.25},
        },
        "Choke/Kill Line": {
            "Standard": {"nominal_wall_in": 1.000, "external_diameter_in": 6.5},
        },
        "Booster Line": {
            "Standard": {"nominal_wall_in": 0.500, "external_diameter_in": 5.0},
        },
    },
}

BUILT_IN_MANUFACTURERS = frozenset(_DEFAULT_PRESETS.keys())

# Short display codes
PIPE_TYPE_CODES = {
    "Main Tube":       "MT",
    "Choke/Kill Line": "CK",
    "Booster Line":    "BR",
}

# Filename tokens for auto-detection (matched as whole words, case-insensitively).
# "Riser" is deliberately absent: every joint is a riser joint, so it says
# nothing about the line type.
_PIPE_TYPE_PATTERNS = {
    "Main Tube":       ["MT", "Main", "Tube", "MainTube", "Slick", "Buoyant", "Buo"],
    "Choke/Kill Line": ["CK", "KL", "Choke", "Kill", "ChokeKill"],
    "Booster Line":    ["BR", "BL", "Booster"],
}


# ── Persistence ──────────────────────────────────────────────────────────────

def _legacy_presets_path() -> Path:
    return Path.home() / ".ndt_inspector" / "presets.json"


def _presets_path() -> Path:
    # Lives next to the database so all app data is in one place.
    return get_data_dir() / "presets.json"


def _merge_over_defaults(user: dict) -> dict:
    """Built-in models with the user's values layered on top.

    Built-in models and pipe/joint entries that a newer release adds (or
    corrects and the user never edited) therefore reach existing installs,
    while every value the user changed is kept.
    """
    merged = copy.deepcopy(_DEFAULT_PRESETS)
    for mfr, pipes in (user or {}).items():
        if not isinstance(pipes, dict):
            continue
        target = merged.setdefault(mfr, {})
        for pipe, joints in pipes.items():
            if not isinstance(joints, dict):
                continue
            tp = target.setdefault(pipe, {})
            for joint, values in joints.items():
                if isinstance(values, dict):
                    tp.setdefault(joint, {}).update(values)
    return merged


# One presets object per data folder, shared by every browser tab, so a
# save in one tab cannot drop models another tab added.
_SHARED: dict[str, dict] = {}


def load_presets() -> dict:
    """The shared presets (built-ins plus the user's file)."""
    key = str(_presets_path())
    if key not in _SHARED:
        user: dict = {}
        for path in (_presets_path(), _legacy_presets_path()):
            if path.exists():
                try:
                    with open(path, encoding="utf-8") as f:
                        user = json.load(f)
                    break
                except (OSError, ValueError) as e:
                    log.warning("Could not read presets %s: %s", path, e)
        _SHARED[key] = _merge_over_defaults(user)
    return _SHARED[key]


def save_presets(presets: dict) -> None:
    """Persist presets atomically (a crash mid-save keeps the old file)."""
    path = _presets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(presets, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ── Queries ──────────────────────────────────────────────────────────────────

def get_manufacturers(presets: dict) -> list[str]:
    return list(presets.keys())


def manufacturer_options(presets: dict, current: str | None) -> list[str]:
    """Dropdown options that always include ``current``, even if that model
    has since been removed from the presets (a dropdown whose value is not
    among its options fails to render)."""
    options = get_manufacturers(presets)
    if current and current not in options:
        options.append(current)
    return options


def get_pipe_types() -> list[str]:
    return ["Main Tube", "Choke/Kill Line", "Booster Line"]


def get_joint_types(pipe_type: str) -> list[str]:
    if pipe_type == "Main Tube":
        return ["Slick", "Buoyant"]
    return ["Standard"]


def get_nominal(
    presets: dict,
    manufacturer: str,
    pipe_type: str,
    joint_type: str | None = None,
) -> float:
    """Look up nominal wall thickness (inches) for a configuration."""
    if joint_type is None:
        joint_type = "Standard" if pipe_type != "Main Tube" else "Slick"
    try:
        return float(presets[manufacturer][pipe_type][joint_type]["nominal_wall_in"])
    except (KeyError, TypeError, ValueError):
        return 0.5 if pipe_type == "Booster Line" else 1.0


# ── Auto-detection ───────────────────────────────────────────────────────────

def _filename_tokens(filename: str) -> list[str]:
    """
    Split a filename stem into upper-case word tokens.

    "Joint12_BR-lock.csv" → JOINT, 12, BR, LOCK
    "MainTubeJoint7"      → MAINTUBEJOINT, MAIN, TUBE, JOINT, 7
    Whole alphabetic runs are kept alongside their camelCase parts so that
    patterns like "MainTube" still match.
    """
    stem = Path(filename).stem
    tokens: list[str] = []
    for run in re.findall(r"[A-Za-z]+|\d+", stem):
        tokens.append(run.upper())
        parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", run)
        if len(parts) > 1:
            tokens.extend(p.upper() for p in parts)
    return tokens


def detect_pipe_type(filename: str) -> str | None:
    """Detect pipe type from whole-word tokens in the filename.

    The first token (left to right) that names a pipe type wins, so
    "BR_CHECK_01" is a Booster Line even though "CHECK" contains "CK".
    """
    lookup = {
        p.upper(): pipe_type
        for pipe_type, patterns in _PIPE_TYPE_PATTERNS.items()
        for p in patterns
    }
    for tok in _filename_tokens(filename):
        if tok in lookup:
            return lookup[tok]
    return None


def detect_joint_type(filename: str) -> str | None:
    """Detect joint type from filename (Main Tube only)."""
    tokens = _filename_tokens(filename)
    if any(t.startswith("BUO") for t in tokens):
        return "Buoyant"
    if "SLICK" in tokens:
        return "Slick"
    return None


# ── Mutations ────────────────────────────────────────────────────────────────

def _default_manufacturer_data() -> dict:
    """Template for a new custom manufacturer."""
    return {
        "Main Tube": {
            "Slick":   {"nominal_wall_in": 1.0, "external_diameter_in": 21.25},
            "Buoyant": {"nominal_wall_in": 1.0, "external_diameter_in": 21.25},
        },
        "Choke/Kill Line": {
            "Standard": {"nominal_wall_in": 1.0, "external_diameter_in": 6.5},
        },
        "Booster Line": {
            "Standard": {"nominal_wall_in": 0.5, "external_diameter_in": 5.0},
        },
    }


def add_manufacturer(presets: dict, name: str) -> None:
    if name and name not in presets:
        presets[name] = _default_manufacturer_data()


def delete_manufacturer(presets: dict, name: str) -> None:
    if name in presets and name not in BUILT_IN_MANUFACTURERS:
        del presets[name]


def reset_manufacturer(presets: dict, name: str) -> None:
    """Put a built-in model back to the values it ships with."""
    if name in BUILT_IN_MANUFACTURERS:
        presets[name] = copy.deepcopy(_DEFAULT_PRESETS[name])
