"""
Configuration management for NDT Inspector.
Handles saving/loading user preferences to disk.
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, asdict


def _config_path() -> Path:
    local = Path("config.json")
    if local.exists():
        return local
    d = Path.home() / ".ndt_inspector"
    d.mkdir(exist_ok=True)
    return d / "config.json"


@dataclass
class AppConfig:
    auto_detect_pipe_type: bool = True
    default_pipe_type: str = "MT"
    default_nominal_in: float = 1.0
    remember_settings: bool = True
    threshold_good: float = 90.0
    threshold_warning: float = 80.0
    window_width: int = 1200
    window_height: int = 800
    last_directory: str = ""
    version: str = "1.4"
    last_used: str = ""

    def save(self, path: Optional[Path] = None):
        path = path or _config_path()
        self.last_used = datetime.now().isoformat()
        with open(path, "w") as f:
            json.dump(asdict(self), f, indent=2)

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        path = path or _config_path()
        if not path.exists():
            return cls()
        try:
            with open(path) as f:
                data = json.load(f)
            known = set(cls.__dataclass_fields__)
            return cls(**{k: v for k, v in data.items() if k in known})
        except Exception:
            return cls()


_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    global _config
    if _config is None:
        _config = AppConfig.load()
    return _config


def save_config():
    if _config is not None:
        _config.save()
