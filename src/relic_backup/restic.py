"""restic の呼び出し。パスワードと鍵はコマンドラインに出さず、環境変数で渡す。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


class ResticError(RuntimeError):
    pass


def resolve_secret(ref: str) -> str:
    """op://… は 1Password CLI、file:… はファイル、env:… は環境変数から読む。それ以外はそのまま。"""
    ref = str(ref)
    if ref.startswith("op://"):
        if not shutil.which("op"):
            raise ResticError("1Password CLI（op）が見つからない")
        r = subprocess.run(["op", "read", ref], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise ResticError(f"1Password から読めなかった: {ref}（op signin が必要かもしれない）")
        return r.stdout.strip()
    if ref.startswith("file:"):
        p = Path(os.path.expanduser(ref[5:]))
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError as e:
            raise ResticError(f"パスワードファイルを読めない: {p}") from e
    if ref.startswith("env:"):
        v = os.environ.get(ref[4:])
        if v is None:
            raise ResticError(f"環境変数がない: {ref[4:]}")
        return v
    return ref


class Repo:
    def __init__(self, dest: dict[str, Any]):
        self.dest = dest
        self.name = dest.get("name", "?")

    def env(self) -> dict[str, str]:
        if not shutil.which("restic"):
            raise ResticError("restic が見つからない（apt / brew で入れる）")
        e = dict(os.environ)
        e["RESTIC_REPOSITORY"] = str(self.dest["repository"])
        e["RESTIC_PASSWORD"] = resolve_secret(self.dest["password"])
        for k, v in (self.dest.get("env") or {}).items():
            e[str(k)] = resolve_secret(str(v))
        e.setdefault("RESTIC_CACHE_DIR", os.path.expanduser("~/.cache/relic/restic"))
        return e

    def available(self) -> tuple[bool, str]:
        """保存先に書けるかを、restic を動かす前に確かめる。"""
        marker = self.dest.get("marker")
        if marker and not Path(os.path.expanduser(marker)).exists():
            return False, f"目印ファイルが見えない: {marker}（未マウント？）"
        if self.dest.get("type") == "local":
            repo = Path(os.path.expanduser(str(self.dest["repository"])))
            if not repo.parent.exists():
                return False, f"保存先のフォルダがない: {repo.parent}"
        return True, ""

    def run(self, *args: str, check: bool = True, timeout: int | None = None) -> subprocess.CompletedProcess:
        r = subprocess.run(["restic", *args], env=self.env(), capture_output=True, text=True, timeout=timeout)
        if check and r.returncode not in (0, 3):
            msg = (r.stderr or r.stdout).strip().splitlines()[-3:]
            raise ResticError(f"restic {args[0]} が失敗 ({r.returncode}): " + " / ".join(msg))
        return r

    def is_initialized(self) -> bool:
        return self.run("cat", "config", check=False, timeout=120).returncode == 0

    def init(self) -> None:
        if not self.is_initialized():
            self.run("init")

    def backup(self, files_from: Path, exclude_from: Path, host: str, dry_run: bool = False) -> dict[str, Any]:
        args = ["backup", "--json", "--files-from", str(files_from), "--exclude-file", str(exclude_from),
                "--exclude-caches", "--tag", "relic", "--host", host]
        if dry_run:
            args.append("--dry-run")
        r = self.run(*args)
        summary: dict[str, Any] = {"exit": r.returncode}
        for line in r.stdout.splitlines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("message_type") == "summary":
                summary.update(o)
        return summary

    def forget(self, host: str, keep: dict[str, int]) -> None:
        self.run("forget", "--tag", "relic", "--host", host, "--keep-daily", str(keep.get("daily", 14)),
                 "--keep-weekly", str(keep.get("weekly", 8)), "--keep-monthly", str(keep.get("monthly", 12)), "--prune")

    def snapshots(self) -> list[dict[str, Any]]:
        r = self.run("snapshots", "--json", "--tag", "relic")
        return json.loads(r.stdout or "[]")

    def check(self, subset: str) -> str:
        return self.run("check", f"--read-data-subset={subset}").stdout

    def ls(self, snap: str) -> list[dict[str, Any]]:
        r = self.run("ls", "--json", snap)
        out = []
        for line in r.stdout.splitlines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("struct_type") == "node" or o.get("message_type") == "node":
                out.append(o)
        return out

    def dump(self, snap: str, path: str) -> bytes:
        r = subprocess.run(["restic", "dump", snap, path], env=self.env(), capture_output=True, timeout=600)
        if r.returncode != 0:
            raise ResticError(f"restic dump が失敗: {path}")
        return r.stdout

    def restore(self, snap: str, target: Path, includes: list[str]) -> None:
        args = ["restore", snap, "--target", str(target)]
        for i in includes:
            args += ["--include", i]
        self.run(*args)
