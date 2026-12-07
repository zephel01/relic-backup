"""定義に書けない場所を探す。

- プロジェクト内の AI 用ファイルのうち、Git に入っていないもの（CLAUDE.local.md、.claude/settings.local.json など）
- 設定から参照されているスクリプト（Claude Code の statusLine / hooks、Codex の notify）
- 入れているツールの一覧（brew / npm / uv / pipx など。中身は入れず、名前とバージョンだけ）
"""

from __future__ import annotations

import json
import os
import platform
import shlex
import shutil
import subprocess
import time
import tomllib
from pathlib import Path
from typing import Any

from . import paths as P

# プロジェクトの直下で探す AI 用ファイル。値は中身の種類（ITEM_KEYS）
PROJECT_FILES: dict[str, str] = {
    "CLAUDE.local.md": "instructions",
    "CLAUDE.md": "instructions",
    "AGENTS.md": "instructions",
    "GEMINI.md": "instructions",
    "QWEN.md": "instructions",
    ".cursorrules": "instructions",
    ".windsurfrules": "instructions",
    ".clinerules": "instructions",
    ".cursor/rules": "instructions",
    ".kiro/steering": "instructions",
    ".claude/skills": "skills",
    ".codex/skills": "skills",
    ".claude/agents": "agents",
    ".claude/commands": "agents",
    ".gemini/commands": "agents",
    ".opencode/command": "agents",
    ".opencode/agent": "agents",
    ".claude/hooks": "hooks",
    ".kiro/hooks": "hooks",
    ".kiro/specs": "settings",
    ".serena/project.yml": "settings",
    ".serena/memories": "settings",
    "opencode.json": "redact",
    ".mcp.json": "redact",
    ".claude/settings.json": "redact",
    ".claude/settings.local.json": "redact",
    ".cursor/mcp.json": "redact",
    ".gemini/settings.json": "redact",
    ".codex/config.toml": "redact",
    ".aider.conf.yml": "redact",
    ".aider.chat.history.md": "history",
}

# リポジトリを探すときに入らないフォルダ
SKIP_DIRS = {"node_modules", ".venv", "venv", ".git", "__pycache__", ".cache", "dist", "build", "target",
             ".next", ".tox", ".mypy_cache", ".pytest_cache", "Library", ".Trash"}


def _expand(p: str) -> Path:
    p = str(p).strip()
    if p.startswith("~"):
        p = str(P.home()) + p[1:]
    return Path(p)


def find_repos(roots: list[str], max_depth: int = 4) -> list[Path]:
    """roots の下（max_depth 階層まで）にある Git リポジトリ。リポジトリの中にはそれ以上入らない。"""
    out: list[Path] = []
    for r in roots:
        root = _expand(r)
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for cur, dirs, _files in os.walk(root):
            here = Path(cur)
            if (here / ".git").exists():
                out.append(here)
                dirs[:] = []
                continue
            if len(here.parts) - base_depth >= max_depth:
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not os.path.islink(os.path.join(cur, d)))
    return sorted(set(out))


def untracked_ai_files(repo: Path) -> dict[str, list[Path]]:
    """リポジトリの AI 用ファイルのうち、Git に入っていないもの（未追跡・gitignore されたもの）を種類ごとに返す。"""
    cands = [rel for rel in PROJECT_FILES if (repo / rel).exists()]
    out: dict[str, list[Path]] = {}
    if not cands or not shutil.which("git"):
        return out
    files: set[str] = set()
    for extra in ([], ["--ignored", "--exclude-standard"]):
        r = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--others", *extra, "--", *cands],
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            files.update(x for x in r.stdout.split("\0") if x)
    for rel in cands:
        kind = PROJECT_FILES[rel]
        hit = [f for f in files if f == rel or f.startswith(rel.rstrip("/") + "/")]
        if not hit:
            continue
        if kind == "redact":
            # 伏せるのはファイル単位
            out.setdefault(kind, []).extend(repo / f for f in sorted(hit))
        elif (repo / rel).is_dir():
            out.setdefault(kind, []).extend(repo / f for f in sorted(hit))
        else:
            out.setdefault(kind, []).append(repo / rel)
    return out


_cache: dict[tuple, tuple[float, dict[str, list[str]]]] = {}
CACHE_SECONDS = 60


def project_files(cfg: dict[str, Any], fresh: bool = False) -> dict[str, list[str]]:
    """設定の [projects] に従って探した結果（種類 → 絶対パスの一覧）。画面の更新で何度も呼ばれるので60秒覚えておく。"""
    pc = cfg.get("projects", {}) or {}
    roots = [str(x) for x in pc.get("roots", []) or [] if str(x).strip()]
    if not roots:
        return {}
    depth = int(pc.get("max_depth", 4) or 4)
    key = (str(P.home()), tuple(roots), depth)
    hit = _cache.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    out: dict[str, list[str]] = {}
    for repo in find_repos(roots, depth):
        for kind, ps in untracked_ai_files(repo).items():
            out.setdefault(kind, []).extend(str(p) for p in ps)
    _cache[key] = (time.monotonic(), out)
    return out


# ---- 設定から参照されているスクリプト -------------------------------------

def _paths_in_command(cmd: str) -> list[Path]:
    """コマンド文字列から、実在するファイルのパスを拾う。"""
    home = str(P.home())
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        tokens = cmd.split()
    out = []
    for t in tokens:
        t = t.replace("${HOME}", home).replace("$HOME", home)
        if t.startswith("~"):
            t = home + t[1:]
        if t.startswith("/") and os.path.isfile(t):
            out.append(Path(t))
    return out


def _walk_commands(o: Any) -> list[str]:
    if isinstance(o, dict):
        cmds = [o["command"]] if isinstance(o.get("command"), str) else []
        return cmds + [c for v in o.values() for c in _walk_commands(v)]
    if isinstance(o, list):
        return [c for v in o for c in _walk_commands(v)]
    return []


def referenced_scripts(tool: str, home_dir: Path | None = None) -> list[str]:
    """ツールの設定が呼び出しているスクリプト（バイナリやシステムのコマンドは除く）。"""
    home = P.home()
    found: list[Path] = []
    try:
        if tool == "claude-code":
            for name in ("settings.json", "settings.local.json"):
                f = home / ".claude" / name
                if f.is_file():
                    data = json.loads(f.read_text(encoding="utf-8"))
                    found += [p for c in _walk_commands(data.get("statusLine", {})) for p in _paths_in_command(c)]
                    found += [p for c in _walk_commands(data.get("hooks", {})) for p in _paths_in_command(c)]
        elif tool == "codex":
            f = (home_dir or home / ".codex") / "config.toml"
            if f.is_file():
                data = tomllib.loads(f.read_text(encoding="utf-8"))
                notify = data.get("notify")
                if isinstance(notify, list):
                    found += _paths_in_command(" ".join(shlex.quote(str(x)) for x in notify))
    except (OSError, ValueError):
        return []
    out = []
    for p in found:
        real = script_target(p)
        if real and real not in out:
            out.append(real)
    return out


SCRIPT_EXTS = {".sh", ".bash", ".zsh", ".fish", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".lua", ".ps1"}
SKIP_PREFIXES = ("/usr/", "/bin/", "/sbin/", "/opt/", "/System/", "/Library/", "/Applications/", "/nix/", "/snap/")
MAX_SCRIPT = 1 << 20


def script_target(p: Path) -> str | None:
    """保存する価値のある自作スクリプトなら実体のパスを返す。

    リンクは実体をたどる。アプリの中（.app）・システムやパッケージ管理の下・バイナリ・大きなファイル・
    スクリプトでないデータ（JSON など）は入れない（入れ直せば戻るもの、または設定ではないもの）。
    """
    try:
        real = Path(os.path.realpath(p))
        if not real.is_file():
            return None
        s = str(real)
        if s.startswith(SKIP_PREFIXES) or ".app/" in s or "/node_modules/" in s or "/site-packages/" in s:
            return None
        if real.stat().st_size > MAX_SCRIPT:
            return None
        with real.open("rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if b"\0" in head:   # バイナリ（Mach-O・ELF など）
        return None
    if head.startswith(b"#!") or real.suffix.lower() in SCRIPT_EXTS:
        return s
    return None


# ---- 入れているツールの一覧 ------------------------------------------------

INVENTORY_COMMANDS: list[tuple[str, list[str]]] = [
    ("brew (formula)", ["brew", "list", "--formula", "--versions"]),
    ("brew (cask)", ["brew", "list", "--cask", "--versions"]),
    ("npm -g", ["npm", "ls", "-g", "--depth=0"]),
    ("pnpm -g", ["pnpm", "ls", "-g", "--depth=0"]),
    ("bun -g", ["bun", "pm", "ls", "-g"]),
    ("uv tool", ["uv", "tool", "list"]),
    ("pipx", ["pipx", "list", "--short"]),
    ("cargo install", ["cargo", "install", "--list"]),
    ("apt (manual)", ["apt-mark", "showmanual"]),
    ("snap", ["snap", "list"]),
    ("VS Code extensions", ["code", "--list-extensions", "--show-versions"]),
    ("Cursor extensions", ["cursor", "--list-extensions", "--show-versions"]),
    ("ollama models", ["ollama", "list"]),
]


def inventory_text(timeout: int = 60) -> str:
    """入れているツールの名前とバージョンの一覧（再インストールの手がかり）。"""
    lines = [f"# relic-backup inventory  {time.strftime('%Y-%m-%d %H:%M:%S%z')}",
             f"# {platform.system()} {platform.release()} {platform.machine()}", ""]
    for title, cmd in INVENTORY_COMMANDS:
        if not shutil.which(cmd[0]):
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            lines += [f"## {title}", "(取得できなかった)", ""]
            continue
        body = r.stdout.strip() if r.returncode == 0 else "(取得できなかった)"
        lines += [f"## {title}", body or "(なし)", ""]
    return "\n".join(lines) + "\n"
