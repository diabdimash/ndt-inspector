"""
Manufacturer presets for NDT Inspector.

Stores nominal wall thicknesses per manufacturer / pipe-type / joint
combination.  Ships with three built-in manufacturers (MR-6, HMF, FT-H)
and supports user-defined custom manufacturers saved to disk.
"""

import json
import copy
from pathlib import Path
from typing import Dict, List, Optional
import re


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

# Filename patterns for auto-detection (checked case-insensitively)
_PIPE_TYPE_PATTERNS = {
    "Main Tube":       ["MT", "Main", "Tube", "MainTube", "Slick", "Buoyant"],
    "Choke/Kill Line": ["CK", "KL", "Choke", "Kill", "ChokeKill"],
    "Booster Line":    ["BR", "BL", "Booster", "Riser"],
}


# ── Persistence ──────────────────────────────────────────────────────────────

def _presets_path() -> Path:
    return Path.home() / ".ndt_inspector" / "presets.json"


def load_presets() -> Dict:
    """Load presets from disk, falling back to built-in defaults (deep copy)."""
    path = _presets_path()
    if path.exists():
        try:
            with open(path, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return copy.deepcopy(_DEFAULT_PRESETS)


def save_presets(presets: Dict) -> None:
    """Persist presets to disk."""
    path = _presets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(presets, f, indent=2)


# ── Queries ──────────────────────────────────────────────────────────────────

def get_manufacturers(presets: Dict) -> List[str]:
    return list(presets.keys())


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

def detect_pipe_type(filename: str) -> Optional[str]:
    """Detect pipe type from filename using pattern matching."""
    upper = filename.upper()
    for pipe_type, patterns in _PIPE_TYPE_PATTERNS.items():
        for pattern in patterns:
            if re.search(rf"[_\-.\s]?{pattern.upper()}[_\-.\s]?", upper):
                return pipe_type
    return None


def detect_joint_type(filename: str) -> Optional[str]:
    """Detect joint type from filename (Main Tube only)."""
    upper = filename.upper()
    if "BUOYANT" in upper or "BUO" in upper:
        return "Buoyant"
    if "SLICK" in upper:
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
