"""ツールごとの定義（profiles/*.toml）の読み込みと、実際のパスへの展開。"""

from __future__ import annotations

import fnmatch
import glob
import os
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from . import paths as P

CATEGORIES = ("config", "history")


@dataclass
class Profile:
    name: str
    title: str
    verified: bool = False
    note: str = ""
    home_env: str = ""
    home_default: str = ""
    raw: dict[str, list[str]] = field(default_factory=dict)

    def _expand(self, pattern: str) -> list[Path]:
        if "$HOME_DIR" in pattern:
            base = os.environ.get(self.home_env, "") if self.home_env else ""
            base = base or self.home_default
            pattern = pattern.replace("$HOME_DIR", base)
        if pattern.startswith("~"):
            pattern = str(P.home()) + pattern[1:]
        if any(c in pattern for c in "*?["):
            return [Path(p) for p in sorted(glob.glob(pattern))]
        return [Path(pattern)]

    def resolve(self, kind: str) -> list[Path]:
        """kind の対象のうち、実在するものだけを返す。"""
        out: list[Path] = []
        globs = [e for e in self.patterns("exclude") if any(c in e for c in "*?[")] if kind != "exclude" else []
        for pat in self.raw.get(kind, []):
            for p in self._expand(pat):
                if p.exists() and p not in out and not any(fnmatch.fnmatch(str(p), g) for g in globs):
                    out.append(p)
        return out

    def patterns(self, kind: str) -> list[str]:
        """除外パターンなど、存在しなくても使うもの（絶対パス）。"""
        out: list[str] = []
        for pat in self.raw.get(kind, []):
            if "$HOME_DIR" in pat:
                base = (os.environ.get(self.home_env, "") if self.home_env else "") or self.home_default
                pat = pat.replace("$HOME_DIR", base)
            if pat.startswith("~"):
                pat = str(P.home()) + pat[1:]
            out.append(pat)
        return out

    def installed(self) -> bool:
        return any(self.resolve(k) for k in ("config", "history", "redact", "secrets"))


def _from_toml(data: dict) -> Profile:
    return Profile(
        name=data["name"], title=data.get("title", data["name"]), verified=bool(data.get("verified")),
        note=data.get("note", ""), home_env=data.get("home_env", ""), home_default=data.get("home_default", ""),
        raw={k: list(v) for k, v in data.get("paths", {}).items()},
    )


def load_all(extra_dir: Path | None = None) -> dict[str, Profile]:
    """組み込みの定義と、~/.config/relic/profiles/*.toml（あれば上書き）を読む。"""
    out: dict[str, Profile] = {}
    pkg = resources.files("relic_backup") / "profiles"
    for entry in sorted(pkg.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".toml"):
            prof = _from_toml(tomllib.loads(entry.read_text(encoding="utf-8")))
            out[prof.name] = prof
    user_dir = extra_dir or (P.config_dir() / "profiles")
    if user_dir.is_dir():
        for f in sorted(user_dir.glob("*.toml")):
            prof = _from_toml(tomllib.loads(f.read_text(encoding="utf-8")))
            out[prof.name] = prof
    return out
