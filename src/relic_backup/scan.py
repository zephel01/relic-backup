"""入っているツールを見つけ、種類ごとのサイズを数える。"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .profiles import Profile, load_all


def du(p: Path) -> tuple[int, int]:
    """(バイト数, ファイル数)。リンクはたどらない。"""
    if p.is_symlink():
        return 0, 0
    if p.is_file():
        return p.stat().st_size, 1
    total = n = 0
    for f in p.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                total += f.stat().st_size
                n += 1
        except OSError:
            pass
    return total, n


def _under_any(p: Path, excludes: list[str]) -> bool:
    s = str(p)
    return any(s == e or s.startswith(e.rstrip("/") + "/") for e in excludes if "*" not in e)


@dataclass
class ToolStatus:
    name: str
    title: str
    verified: bool
    note: str
    installed: bool
    sizes: dict[str, int] = field(default_factory=dict)   # config / history / redact
    files: dict[str, int] = field(default_factory=dict)
    secrets_skipped: list[str] = field(default_factory=list)
    paths: dict[str, list[str]] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def status_of(prof: Profile) -> ToolStatus:
    st = ToolStatus(prof.name, prof.title, prof.verified, prof.note, prof.installed())
    excludes = prof.patterns("exclude")
    for kind in ("config", "history", "redact"):
        total = files = 0
        found = []
        for p in prof.resolve(kind):
            if _under_any(p, excludes):
                continue
            b, n = du(p)
            if p.is_dir():
                for e in excludes:
                    ep = Path(e)
                    if "*" not in e and ep.exists() and str(ep).startswith(str(p) + "/"):
                        eb, en = du(ep)
                        b -= eb
                        n -= en
            total += b
            files += n
            found.append(str(p))
        st.sizes[kind] = max(total, 0)
        st.files[kind] = max(files, 0)
        st.paths[kind] = found
    st.secrets_skipped = [str(p) for p in prof.resolve("secrets")]
    return st


def scan_all() -> list[ToolStatus]:
    return [status_of(p) for p in load_all().values()]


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
