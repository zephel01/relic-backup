"""save / check / restore の本体。CLI・Web・TUI はここを呼ぶ。"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import random
import shutil
import socket
import tempfile
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import discover
from . import paths as P
from .profiles import ITEM_KEYS, PROJECTS, Profile, all_profiles
from .restic import Repo, ResticError
from .secrets import SECRET_GLOBS, scan_paths, write_redacted_copy

Log = Callable[[str], None]


def _log_to_file(msg: str) -> None:
    P.state_dir().mkdir(parents=True, exist_ok=True)
    with P.log_file().open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


def make_logger(echo: Log | None = None) -> Log:
    def log(msg: str) -> None:
        _log_to_file(msg)
        if echo:
            echo(msg)
    return log


@contextlib.contextmanager
def run_lock() -> Iterator[None]:
    P.state_dir().mkdir(parents=True, exist_ok=True)
    f = (P.state_dir() / "run.lock").open("w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as e:
        raise ResticError("別の relic が実行中") from e
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


def host_label(cfg: dict[str, Any]) -> str:
    return cfg.get("general", {}).get("host_label") or socket.gethostname()


def tool_selection(cfg: dict[str, Any], profiles: dict[str, Profile]) -> dict[str, dict[str, Any]]:
    """設定に無いツールは「入っていれば対象・中身は全部」とみなす。
    config / history は大きなスイッチ、skip は外す中身の種類（ITEM_KEYS）。"""
    extras = {str(e.get("name", "")): e for e in cfg.get("extra", []) or []}
    out: dict[str, dict[str, Any]] = {}
    for name, prof in profiles.items():
        if prof.extra:
            out[name] = {"enabled": bool(extras.get(name, {}).get("enabled", True)), "config": True,
                         "history": False, "skip": []}
            continue
        t = cfg.get("tools", {}).get(name)
        if t is None:
            out[name] = {"enabled": prof.installed(), "config": True, "history": True, "skip": []}
        else:
            out[name] = {"enabled": bool(t.get("enabled", True)), "config": bool(t.get("config", True)),
                         "history": bool(t.get("history", True)),
                         "skip": [x for x in t.get("skip", []) if x in ITEM_KEYS]}
    return out


def active_items(prof: Profile, s: dict[str, Any]) -> list[str]:
    """選択に従って、保存する中身の種類を返す。"""
    if not s.get("enabled"):
        return []
    skip = set(s.get("skip", []))
    return [k for k in prof.items()
            if k not in skip and (s.get("history") if k == "history" else s.get("config"))]


@dataclass
class Plan:
    includes: list[Path] = field(default_factory=list)
    excludes: list[str] = field(default_factory=list)
    redacted: list[tuple[Path, Path, int]] = field(default_factory=list)   # (元, コピー, 伏せた数)
    secret_hits: list[tuple[Path, int, dict[str, int]]] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)


def build_plan(cfg: dict[str, Any], log: Log, only: list[str] | None = None) -> Plan:
    profiles = all_profiles(cfg, fresh=True)
    sel = tool_selection(cfg, profiles)
    staging = P.staging_dir()
    if staging.exists():
        shutil.rmtree(staging)
    (staging / "redacted").mkdir(parents=True)
    plan = Plan(excludes=list(SECRET_GLOBS))
    for name, prof in profiles.items():
        s = sel[name]
        if not s["enabled"] or (only and name not in only):
            continue
        plan.tools.append(name)
        for kind in active_items(prof, s):
            if kind != "redact":
                plan.includes += prof.resolve(kind)
                continue
            for src in prof.resolve("redact"):
                if src.is_dir():
                    log(f"注意: フォルダはキーを伏せられないので除外した: {src}")
                    continue
                dst, n = write_redacted_copy(src, staging / "redacted")
                plan.redacted.append((src, dst, n))
        plan.excludes += prof.patterns("exclude")
        plan.excludes += prof.patterns("secrets")
    if plan.redacted:
        plan.includes.append(staging / "redacted")
    if (cfg.get("inventory", {}) or {}).get("enabled", True) and not only:
        inv = staging / "inventory.txt"
        inv.write_text(discover.inventory_text(), encoding="utf-8")
        plan.includes.append(inv)
        log("入れているツールの一覧を保存する（inventory.txt）")
    manifest = {
        "host": host_label(cfg), "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tools": plan.tools,
        "redacted": [{"source": str(a), "masked": n} for a, _, n in plan.redacted],
    }
    (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    plan.includes.append(staging / "manifest.json")
    # 対象に入る（伏せていない）ファイルの中に秘密らしい値が残っていないか
    plain = [p for p in plan.includes if staging not in p.parents and p != staging]
    plan.secret_hits = scan_paths(plain)
    log(f"対象: {len(plan.tools)} ツール、{len(plan.includes)} パス（キーを伏せたコピー {len(plan.redacted)} 件）")
    for path, n, kinds in plan.secret_hits[:20]:
        detail = "、".join(f"{k} {v}" for k, v in kinds.items())
        log(f"注意: 秘密らしい値が {n} 件ある（{detail}）: {path}")
    return plan


def _dests(cfg: dict[str, Any], names: list[str] | None) -> list[dict[str, Any]]:
    ds = [d for d in cfg.get("destinations", []) if d.get("enabled", True)]
    if names:
        ds = [d for d in cfg.get("destinations", []) if d.get("name") in names]
    return ds


def save(cfg: dict[str, Any], dests: list[str] | None = None, only: list[str] | None = None,
         dry_run: bool = False, echo: Log | None = None) -> list[dict[str, Any]]:
    log = make_logger(echo)
    results: list[dict[str, Any]] = []
    with run_lock():
        targets = _dests(cfg, dests)
        if not targets and not dry_run:
            raise ResticError("保存先が1つもない（relic ui で追加する）")
        plan = build_plan(cfg, log, only)
        if dry_run:
            for src, _, n in plan.redacted:
                log(f"伏せて保存: {src}（伏せた値 {n} 件）")
        if not targets:
            log("保存先が未設定なので、対象の確認だけ行った（relic ui で保存先を追加する）")
            shutil.rmtree(P.staging_dir(), ignore_errors=True)
            return results
        tmp = Path(tempfile.mkdtemp(prefix="relic-"))
        try:
            files_from = tmp / "files.txt"
            files_from.write_text("\n".join(str(p) for p in plan.includes) + "\n", encoding="utf-8")
            exclude_from = tmp / "exclude.txt"
            exclude_from.write_text("\n".join(plan.excludes) + "\n", encoding="utf-8")
            host = host_label(cfg)
            for d in targets:
                repo = Repo(d)
                res: dict[str, Any] = {"name": repo.name, "ok": False, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
                ok, why = repo.available()
                if not ok:
                    res["error"] = why
                    log(f"[{repo.name}] 止めた: {why}")
                    results.append(res)
                    continue
                try:
                    if not repo.is_initialized():
                        raise ResticError("リポジトリが初期化されていない（relic init で作る）")
                    log(f"[{repo.name}] " + ("確認だけ（保存しない）" if dry_run else "バックアップ開始"))
                    summ = repo.backup(files_from, exclude_from, host, dry_run=dry_run)
                    # restic は --dry-run でもスナップショット ID を返すが、保存はしていないので出さない
                    res.update(ok=True, snapshot="" if dry_run else summ.get("snapshot_id", "")[:8],
                               dry_run=dry_run, files_new=summ.get("files_new"),
                               files_changed=summ.get("files_changed"), bytes_added=summ.get("data_added"),
                               partial=summ.get("exit") == 3)
                    if not dry_run:
                        repo.forget(host, cfg.get("retention", {}))
                    if dry_run:
                        log(f"[{repo.name}] 確認だけ: 保存するなら 新規={res['files_new']} 変更={res['files_changed']}"
                            f"（スナップショットは作っていない）")
                    else:
                        log(f"[{repo.name}] 完了 snapshot={res['snapshot']} 新規={res['files_new']} 変更={res['files_changed']}")
                except ResticError as e:
                    res["error"] = str(e)
                    log(f"[{repo.name}] 失敗: {e}")
                results.append(res)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.rmtree(P.staging_dir(), ignore_errors=True)
        if not dry_run:   # 確認だけの実行は「前回の保存」として記録しない
            _write_last_run(results, plan)
    return results


def _write_last_run(results: list[dict[str, Any]], plan: Plan) -> None:
    data = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results, "tools": plan.tools,
            "secret_warnings": [{"path": str(p), "count": n, "kinds": k} for p, n, k in plan.secret_hits]}
    P.state_dir().mkdir(parents=True, exist_ok=True)
    P.last_run_file().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def last_run() -> dict[str, Any]:
    try:
        return json.loads(P.last_run_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def init_dest(cfg: dict[str, Any], name: str, echo: Log | None = None) -> None:
    log = make_logger(echo)
    d = next((x for x in cfg.get("destinations", []) if x.get("name") == name), None)
    if not d:
        raise ResticError(f"保存先がない: {name}")
    repo = Repo(d)
    ok, why = repo.available()
    if not ok:
        raise ResticError(why)
    repo.init()
    log(f"[{name}] リポジトリを用意した: {d['repository']}")


def test_dest(d: dict[str, Any]) -> tuple[bool, str]:
    repo = Repo(d)
    try:
        ok, why = repo.available()
        if not ok:
            return False, why
        if not repo.is_initialized():
            return False, "つながったが、リポジトリが初期化されていない（初期化ボタンか relic init）"
        n = len(repo.snapshots())
        return True, f"OK（スナップショット {n} 件）"
    except ResticError as e:
        return False, str(e)


def check(cfg: dict[str, Any], dests: list[str] | None = None, echo: Log | None = None) -> bool:
    """整合性の確認と、ランダムに選んだファイルの取り出しテスト。"""
    log = make_logger(echo)
    all_ok = True
    with run_lock():
        for d in _dests(cfg, dests):
            repo = Repo(d)
            try:
                ok, why = repo.available()
                if not ok:
                    raise ResticError(why)
                repo.check(cfg.get("check", {}).get("read_subset", "5%"))
                n = int(cfg.get("check", {}).get("restore_test_files", 10))
                nodes = [x for x in repo.ls("latest") if x.get("type") == "file" and 0 < x.get("size", 0) <= 20 << 20]
                picked = random.sample(nodes, min(n, len(nodes)))
                tmp = Path(tempfile.mkdtemp(prefix="relic-check-"))
                try:
                    repo.restore("latest", tmp, [x["path"] for x in picked])
                    bad = 0
                    for x in picked:
                        a = hashlib.sha256((tmp / x["path"].lstrip("/")).read_bytes()).hexdigest()
                        b = hashlib.sha256(repo.dump("latest", x["path"])).hexdigest()
                        bad += a != b
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
                if bad:
                    raise ResticError(f"取り出しテストで {bad} 件が一致しなかった")
                log(f"[{repo.name}] check OK（取り出しテスト {len(picked)} 件一致）")
            except ResticError as e:
                all_ok = False
                log(f"[{repo.name}] check 失敗: {e}")
    return all_ok


def restore(cfg: dict[str, Any], tool: str, target: Path, dest: str | None = None, snapshot: str = "latest",
            echo: Log | None = None) -> Path:
    """ツール1つ分を target に取り出す。元の場所には書き戻さない。"""
    log = make_logger(echo)
    profiles = all_profiles(cfg)
    if tool not in profiles and tool != "inventory":
        hint = "（プロジェクト内のファイルは、設定の [projects] roots を書いてから）" if tool == PROJECTS else ""
        raise ResticError(f"知らないツール: {tool}{hint}")
    prof = profiles.get(tool)
    ds = _dests(cfg, [dest] if dest else None)
    if not ds:
        raise ResticError("保存先がない")
    repo = Repo(ds[0])
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ResticError(f"取り出し先が空ではない: {target}")
    staging_red = str(P.staging_dir() / "redacted")
    if tool == "inventory":
        inc = [str(P.staging_dir() / "inventory.txt")]
    elif tool == PROJECTS:
        # 新しいマシンではファイルが無いので、探す場所ごと取り出す（スナップショットには AI 用ファイルしか入っていない）
        roots = [str(P.home()) + r[1:] if r.startswith("~") else r
                 for r in (cfg.get("projects", {}) or {}).get("roots", [])]
        inc = roots + [staging_red + "/" + r.lstrip("/") for r in roots]
    else:
        assert prof is not None
        inc = [p for k in ITEM_KEYS if k != "redact" for p in prof.patterns(k)]
        inc += [staging_red + "/" + p.lstrip("/") for p in prof.patterns("redact")]
    repo.restore(snapshot, target, inc)
    log(f"[{repo.name}] {tool} を {target} に取り出した（キーを伏せたコピーは {target}{staging_red} の下）")
    return target
