"""
Manufacturer presets for NDT Inspector.

Stores nominal wall thicknesses per manufacturer / pipe-type / joint
combination.  Ships with three built-in manufacturers (MR-6, HMF, FT-H)
and supports user-defined custom manufacturers saved to disk.
"""

import json
import copy
import logging
from pathlib import Path
from typing import Dict, List, Optional
import re

log = logging.getLogger(__name__)


# ── Built-in defaults ────────────────────────────────────────────────────────

_DEFAULT_PRESETS: Dict = {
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
    from core.storage import get_data_dir
    return get_data_dir() / "presets.json"


def load_presets() -> Dict:
    """Load presets from disk, falling back to built-in defaults (deep copy)."""
    for path in (_presets_path(), _legacy_presets_path()):
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                log.warning("Could not read presets %s: %s", path, e)
    return copy.deepcopy(_DEFAULT_PRESETS)


def save_presets(presets: Dict) -> None:
    """Persist presets to disk."""
    path = _presets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(presets, f, indent=2)


# ── Queries ──────────────────────────────────────────────────────────────────

def get_manufacturers(presets: Dict) -> List[str]:
    return list(presets.keys())


def manufacturer_options(presets: Dict, current: Optional[str]) -> List[str]:
    """Dropdown options that always include ``current``, even if that model
    has since been removed from the presets (a dropdown whose value is not
    among its options fails to render)."""
    options = get_manufacturers(presets)
    if current and current not in options:
        options.append(current)
    return options


def get_pipe_types() -> List[str]:
    return ["Main Tube", "Choke/Kill Line", "Booster Line"]


def get_joint_types(pipe_type: str) -> List[str]:
    if pipe_type == "Main Tube":
        return ["Slick", "Buoyant"]
    return ["Standard"]


def get_nominal(
    presets: Dict,
    manufacturer: str,
    pipe_type: str,
    joint_type: Optional[str] = None,
) -> float:
    """Look up nominal wall thickness (inches) for a configuration."""
    if joint_type is None:
        joint_type = "Standard" if pipe_type != "Main Tube" else "Slick"
    try:
        return float(presets[manufacturer][pipe_type][joint_type]["nominal_wall_in"])
    except (KeyError, TypeError, ValueError):
        return 0.5 if pipe_type == "Booster Line" else 1.0


# ── Auto-detection ───────────────────────────────────────────────────────────

def _filename_tokens(filename: str) -> List[str]:
    """
    Split a filename stem into upper-case word tokens.

    "Joint12_BR-lock.csv" → JOINT, 12, BR, LOCK
    "MainTubeJoint7"      → MAINTUBEJOINT, MAIN, TUBE, JOINT, 7
    Whole alphabetic runs are kept alongside their camelCase parts so that
    patterns like "MainTube" still match.
    """
    stem = Path(filename).stem
    tokens: List[str] = []
    for run in re.findall(r"[A-Za-z]+|\d+", stem):
        tokens.append(run.upper())
        parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", run)
        if len(parts) > 1:
            tokens.extend(p.upper() for p in parts)
    return tokens


def detect_pipe_type(filename: str) -> Optional[str]:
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


def detect_joint_type(filename: str) -> Optional[str]:
    """Detect joint type from filename (Main Tube only)."""
    tokens = _filename_tokens(filename)
    if any(t.startswith("BUO") for t in tokens):
        return "Buoyant"
    if "SLICK" in tokens:
        return "Slick"
    return None


# ── Mutations ────────────────────────────────────────────────────────────────

def _default_manufacturer_data() -> Dict:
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


def add_manufacturer(presets: Dict, name: str) -> None:
    if name and name not in presets:
        presets[name] = _default_manufacturer_data()


def delete_manufacturer(presets: Dict, name: str) -> None:
    if name in presets and name not in BUILT_IN_MANUFACTURERS:
        del presets[name]
