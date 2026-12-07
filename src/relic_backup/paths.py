"""OS ごとの置き場所と、relic 自身の設定・状態の置き場所。"""

from __future__ import annotations

import os
import platform
from pathlib import Path


def is_macos() -> bool:
    return platform.system() == "Darwin"


def home() -> Path:
    return Path(os.environ.get("HOME", str(Path.home())))


def config_dir() -> Path:
    base = os.environ.get("RELIC_CONFIG_DIR")
    if base:
        return Path(base)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else home() / ".config") / "relic"


def state_dir() -> Path:
    base = os.environ.get("RELIC_STATE_DIR")
    if base:
        return Path(base)
    xdg = os.environ.get("XDG_STATE_HOME")
    return (Path(xdg) if xdg else home() / ".local" / "state") / "relic"


def config_file() -> Path:
    return config_dir() / "config.toml"


def staging_dir() -> Path:
    return state_dir() / "staging"


def log_file() -> Path:
    return state_dir() / "relic.log"


def last_run_file() -> Path:
    return state_dir() / "last-run.json"
