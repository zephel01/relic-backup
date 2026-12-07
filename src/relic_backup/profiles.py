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

# ツールの中身の種類。profiles/*.toml の [paths] のキー（旧形式の config は settings として読む）
ITEMS: list[tuple[str, str]] = [
    ("instructions", "指示ファイル"),
    ("skills", "スキル"),
    ("agents", "エージェント・コマンド"),
    ("hooks", "フック・スクリプト"),
    ("plugins", "プラグイン・拡張"),
    ("settings", "その他の設定"),
    ("redact", "キーを含む設定（伏せて保存）"),
    ("history", "履歴"),
]
ITEM_KEYS = [k for k, _ in ITEMS]
ITEM_LABELS = dict(ITEMS)
CONFIG_ITEMS = [k for k in ITEM_KEYS if k != "history"]   # 「設定」のスイッチで一緒に切り替わるもの


def is_excluded(path: str, patterns: list[str]) -> bool:
    """restic の除外パターンに近い判定。/ を含まないパターンは、パスのどこかの名前に当たれば除外。"""
    parts = path.split("/")
    for pat in patterns:
        if "/" not in pat:
            if any(fnmatch.fnmatchcase(c, pat) for c in parts):
                return True
            continue
        base = pat.rstrip("/")
        if path == base or path.startswith(base + "/") or fnmatch.fnmatchcase(path, pat):
            return True
    return False


@dataclass
class Profile:
    name: str
    title: str
    verified: bool = False
    note: str = ""
    home_env: str = ""
    home_default: str = ""
    raw: dict[str, list[str]] = field(default_factory=dict)
    extra: bool = False   # 設定ファイルの [[extra]] から作った「追加のパス」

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
        excl = self.patterns("exclude") if kind != "exclude" else []
        for pat in self.raw.get(kind, []):
            for p in self._expand(pat):
                if p.exists() and p not in out and not is_excluded(str(p), excl):
                    out.append(p)
        return out

    def items(self) -> list[str]:
        """この定義にある中身の種類（ITEM_KEYS の順）。"""
        return [k for k in ITEM_KEYS if self.raw.get(k)]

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
        return any(self.resolve(k) for k in [*ITEM_KEYS, "secrets"])


def _from_toml(data: dict) -> Profile:
    raw = {k: list(v) for k, v in data.get("paths", {}).items()}
    if "config" in raw:   # 旧形式
        raw["settings"] = raw.pop("config") + raw.get("settings", [])
    return Profile(
        name=data["name"], title=data.get("title", data["name"]), verified=bool(data.get("verified")),
        note=data.get("note", ""), home_env=data.get("home_env", ""), home_default=data.get("home_default", ""),
        raw=raw,
    )


def extra_profiles(cfg: dict) -> dict[str, Profile]:
    """設定ファイルの [[extra]]（追加のパス）を、ツールの定義と同じ形にする。"""
    out: dict[str, Profile] = {}
    for e in cfg.get("extra", []) or []:
        name, path = str(e.get("name", "")).strip(), str(e.get("path", "")).strip()
        if not name or not path:
            continue
        kind = "redact" if e.get("redact") else "settings"
        # / や ~ で始まらない除外は、このパスの下だけに効かせる（他のツールを巻き込まない）
        base = path.rstrip("/")
        if any(c in base for c in "*?["):
            base = os.path.dirname(base.split("*")[0].split("?")[0].split("[")[0].rstrip("/")) or base
        excl: list[str] = []
        for x in e.get("exclude", []) or []:
            x = str(x).strip()
            if not x:
                continue
            excl += [x] if x.startswith(("/", "~")) else [f"{base}/{x.lstrip('./')}", f"{base}/**/{x.lstrip('./')}"]
        out[name] = Profile(name=name, title=f"追加: {name}", verified=True, note=path,
                            raw={kind: [path], "exclude": excl}, extra=True)
    return out


PROJECTS = "projects"


def all_profiles(cfg: dict | None = None, fresh: bool = False) -> dict[str, Profile]:
    """組み込み・ユーザーの定義に、設定から参照されているスクリプト、プロジェクト内の AI 用ファイル、追加のパスを足す。"""
    from . import discover
    cfg = cfg or {}
    out = load_all()
    for name in ("claude-code", "codex"):
        prof = out.get(name)
        if not prof:
            continue
        home_dir = None
        if prof.home_env and os.environ.get(prof.home_env):
            home_dir = Path(os.environ[prof.home_env])
        refs = [r for r in discover.referenced_scripts(name, home_dir) if not any(
            r == p or r.startswith(p.rstrip("/") + "/") for k in prof.items() for p in prof.patterns(k))]
        if refs:
            prof.raw["hooks"] = list(prof.raw.get("hooks", [])) + refs
    pc = cfg.get("projects", {}) or {}
    if pc.get("roots"):
        found = discover.project_files(cfg, fresh=fresh)
        out[PROJECTS] = Profile(
            name=PROJECTS, title="プロジェクトの AI ファイル", verified=True,
            note="Git に入っていないものだけ。探す場所: " + ", ".join(str(x) for x in pc.get("roots", [])),
            raw={k: v for k, v in found.items() if v} or {"instructions": []})
    for name, prof in extra_profiles(cfg).items():
        out.setdefault(name, prof)
    return out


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
