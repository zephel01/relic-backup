"""入っているツールを見つけ、種類ごとのサイズを数える。"""

from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .profiles import CONFIG_ITEMS, Profile, all_profiles, is_excluded


def du(p: Path, excludes: list[str] | None = None) -> tuple[int, int]:
    """(バイト数, ファイル数)。リンクはたどらない。除外パターンに当たるものは数えない。"""
    excludes = excludes or []
    if p.is_symlink():
        return 0, 0
    if p.is_file():
        return p.stat().st_size, 1
    total = n = 0
    for root, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))
                   and not is_excluded(os.path.join(root, d), excludes)]
        for name in files:
            f = os.path.join(root, name)
            if os.path.islink(f) or is_excluded(f, excludes):
                continue
            try:
                total += os.stat(f).st_size
                n += 1
            except OSError:
                pass
    return total, n


@dataclass
class ToolStatus:
    name: str
    title: str
    verified: bool
    note: str
    installed: bool
    extra: bool = False
    # items[種類] = {"size": バイト, "files": 数, "paths": [[パス, バイト], ...]}
    items: dict[str, dict[str, Any]] = field(default_factory=dict)
    sizes: dict[str, int] = field(default_factory=dict)   # 集計: config / history / redact
    files: dict[str, int] = field(default_factory=dict)
    secrets_skipped: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()

    def size_of(self, keys: list[str]) -> int:
        return sum(self.items.get(k, {}).get("size", 0) for k in keys)


def status_of(prof: Profile) -> ToolStatus:
    st = ToolStatus(prof.name, prof.title, prof.verified, prof.note, prof.installed(), prof.extra)
    excludes = prof.patterns("exclude")
    for kind in prof.items():
        size = files = 0
        found = []
        for p in prof.resolve(kind):
            b, n = du(p, excludes)
            size += b
            files += n
            found.append([str(p), b])
        st.items[kind] = {"size": size, "files": files, "paths": found}
    plain = [k for k in CONFIG_ITEMS if k != "redact"]
    st.sizes = {"config": st.size_of(plain), "history": st.size_of(["history"]), "redact": st.size_of(["redact"])}
    st.files = {"config": sum(st.items.get(k, {}).get("files", 0) for k in plain),
                "history": st.items.get("history", {}).get("files", 0),
                "redact": st.items.get("redact", {}).get("files", 0)}
    st.secrets_skipped = [str(p) for p in prof.resolve("secrets")]
    return st


def selected_size(st: ToolStatus, active: list[str]) -> dict[str, int]:
    """選んでいる種類だけのサイズ（config / history / redact）。"""
    return {"config": st.size_of([k for k in active if k not in ("history", "redact")]),
            "history": st.size_of([k for k in active if k == "history"]),
            "redact": st.size_of([k for k in active if k == "redact"])}


def scan_all(cfg: dict[str, Any] | None = None) -> list[ToolStatus]:
    return [status_of(p) for p in all_profiles(cfg).values()]


def human(n: int) -> str:
    f = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if f < 1024 or unit == "TB":
            return f"{f:.0f} {unit}" if unit == "B" else f"{f:.1f} {unit}"
        f /= 1024
    return f"{n} B"


def width(s: str) -> int:
    """端末での表示幅（全角は2）。"""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def fit(s: str, w: int, align: str = "<") -> str:
    """表示幅 w に収め（はみ出す分は … で切る）、空白で埋める。"""
    if width(s) > w:
        out = ""
        for c in s:
            if width(out + c) > w - 1:
                break
            out += c
        s = out + "…"
    pad = " " * max(w - width(s), 0)
    return s + pad if align == "<" else pad + s


def redact_label(n: int, size: int) -> str:
    return f"{n} 件 / {human(size)}" if n else "-"
