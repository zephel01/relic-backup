"""設定ファイル（~/.config/relic/config.toml）の読み書き。

書き出しは標準ライブラリだけで行うため、この設定で使う形（表・表の配列・文字列・
数値・真偽値・文字列の配列・インラインの文字列表）だけに対応した最小の TOML 出力を持つ。
"""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path
from typing import Any

from . import paths

DEFAULT: dict[str, Any] = {
    "general": {"host_label": ""},
    "retention": {"daily": 14, "weekly": 8, "monthly": 12},
    "schedule": {"enabled": False, "time": "03:45"},
    "check": {"read_subset": "5%", "restore_test_files": 10},
    "projects": {"roots": [], "max_depth": 4},
    "inventory": {"enabled": True},
    "tools": {},
    "destinations": [],
    "extra": [],
}

DEST_TYPES = ("local", "sftp", "s3", "b2", "rest")


def load(path: Path | None = None) -> dict[str, Any]:
    path = path or paths.config_file()
    cfg = copy.deepcopy(DEFAULT)
    if path.exists():
        with path.open("rb") as f:
            data = tomllib.load(f)
        for k, v in data.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def save(cfg: dict[str, Any], path: Path | None = None) -> Path:
    path = path or paths.config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(dumps(cfg), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    return path


def validate(cfg: dict[str, Any]) -> list[str]:
    """設定の誤りを日本語のメッセージで返す。空なら問題なし。"""
    errs: list[str] = []
    names = set()
    for i, d in enumerate(cfg.get("destinations", [])):
        label = d.get("name") or f"#{i + 1}"
        if not d.get("name"):
            errs.append(f"保存先 {label}: 名前がない")
        elif d["name"] in names:
            errs.append(f"保存先 {label}: 名前が重複している")
        names.add(d.get("name"))
        if d.get("type") not in DEST_TYPES:
            errs.append(f"保存先 {label}: 種類は {', '.join(DEST_TYPES)} のどれか")
        if not d.get("repository"):
            errs.append(f"保存先 {label}: リポジトリの場所がない")
        pw = d.get("password", "")
        if not pw or not str(pw).startswith(("op://", "file:", "env:")):
            errs.append(f"保存先 {label}: パスワードは op://… / file:… / env:… で指定する")
    errs += _validate_tools(cfg)
    errs += _validate_extra(cfg)
    errs += _validate_projects(cfg)
    t = str(cfg.get("schedule", {}).get("time", ""))
    if len(t) != 5 or t[2] != ":" or not (t[:2].isdigit() and t[3:].isdigit()) or int(t[:2]) > 23 or int(t[3:]) > 59:
        errs.append("スケジュールの時刻は HH:MM で指定する")
    for k in ("daily", "weekly", "monthly"):
        v = cfg.get("retention", {}).get(k)
        if not isinstance(v, int) or v < 0:
            errs.append(f"世代数 {k} は 0 以上の整数")
    return errs


def _validate_tools(cfg: dict[str, Any]) -> list[str]:
    from .profiles import ITEM_KEYS
    errs = []
    for name, t in (cfg.get("tools") or {}).items():
        skip = t.get("skip", [])
        if not isinstance(skip, list) or any(x not in ITEM_KEYS for x in skip):
            errs.append(f"ツール {name}: skip は {', '.join(ITEM_KEYS)} の中から選ぶ")
    return errs


def _validate_extra(cfg: dict[str, Any]) -> list[str]:
    from .profiles import load_all
    errs: list[str] = []
    builtin = set(load_all())
    names: set[str] = set()
    home = str(paths.home()).rstrip("/")
    for i, e in enumerate(cfg.get("extra", []) or []):
        name = str(e.get("name", "")).strip()
        label = name or f"#{i + 1}"
        path = str(e.get("path", "")).strip()
        if not name:
            errs.append(f"追加のパス {label}: 名前がない")
        elif name in names:
            errs.append(f"追加のパス {label}: 名前が重複している")
        elif name in builtin or name in ("projects", "inventory"):
            errs.append(f"追加のパス {label}: ツールの名前（{name}）とは別の名前にする")
        names.add(name)
        if not path.startswith(("/", "~")):
            errs.append(f"追加のパス {label}: パスは / か ~ から書く")
        else:
            full = (home + path[1:] if path.startswith("~") else path).rstrip("/")
            if full in ("", home):
                errs.append(f"追加のパス {label}: / やホームフォルダ全体は指定できない（フォルダを絞る）")
            elif e.get("redact") and os.path.isdir(full):
                errs.append(f"追加のパス {label}: キーを伏せるのはファイルだけ（フォルダならワイルドカードで *.yaml などと書く）")
        exc = e.get("exclude", [])
        if not isinstance(exc, list) or not all(isinstance(x, str) for x in exc):
            errs.append(f"追加のパス {label}: 除外は文字列のリスト")
    return errs


def _validate_projects(cfg: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    pc = cfg.get("projects", {}) or {}
    roots = pc.get("roots", [])
    if not isinstance(roots, list) or not all(isinstance(x, str) for x in roots):
        return ["プロジェクトを探す場所は文字列のリスト"]
    for r in roots:
        r = r.strip()
        if not r.startswith(("/", "~")):
            errs.append(f"プロジェクトを探す場所 {r or '(空)'}: / か ~ から書く")
        elif r.rstrip("/") == "":
            errs.append("プロジェクトを探す場所に / は指定できない")
    d = pc.get("max_depth", 4)
    if not isinstance(d, int) or not 1 <= d <= 8:
        errs.append("プロジェクトを探す深さは 1〜8")
    return errs


# ---- 最小の TOML 出力 -------------------------------------------------------

def _q(s: str) -> str:
    out = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{out}"'


def _val(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return _q(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_val(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_val(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"TOML に書けない値: {v!r}")


def _key(k: str) -> str:
    return k if k.replace("-", "").replace("_", "").isalnum() and k.isascii() else _q(k)


def dumps(cfg: dict[str, Any]) -> str:
    lines = ["# relic-backup の設定。relic ui / relic tui からも編集できる", ""]
    for sect in ("general", "retention", "schedule", "check", "projects", "inventory"):
        if sect in cfg:
            lines.append(f"[{sect}]")
            for k, v in cfg[sect].items():
                lines.append(f"{_key(k)} = {_val(v)}")
            lines.append("")
    for name, t in sorted(cfg.get("tools", {}).items()):
        lines.append(f"[tools.{_key(name)}]")
        for k, v in t.items():
            lines.append(f"{_key(k)} = {_val(v)}")
        lines.append("")
    for arr in ("destinations", "extra"):
        for d in cfg.get(arr, []) or []:
            lines.append(f"[[{arr}]]")
            for k, v in d.items():
                lines.append(f"{_key(k)} = {_val(v)}")
            lines.append("")
    extra = {k: v for k, v in cfg.items()
             if k not in ("general", "retention", "schedule", "check", "projects", "inventory", "tools",
                          "destinations", "extra")}
    for k, v in extra.items():
        if isinstance(v, dict):
            lines.append(f"[{_key(k)}]")
            lines += [f"{_key(a)} = {_val(b)}" for a, b in v.items()]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"
