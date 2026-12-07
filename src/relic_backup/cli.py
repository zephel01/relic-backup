"""relic コマンド。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, config, runner, schedule
from .restic import ResticError
from .scan import fit, human, redact_label, scan_all, selected_size


def cmd_scan(args, cfg) -> int:
    from .profiles import ITEM_LABELS, all_profiles
    profs = all_profiles(cfg)
    sel = runner.tool_selection(cfg, profs)
    print(f"{fit('ツール', 32)}{fit('状態', 6)}{fit('設定', 11, '>')}{fit('履歴', 11, '>')}{fit('伏せて保存', 18, '>')}  備考")
    for st in scan_all(cfg):
        if not st.installed and not args.all:
            continue
        s = sel[st.name]
        active = runner.active_items(profs[st.name], s)
        state = ("対象" if s["enabled"] else "除外") if st.installed else "なし"
        mark = "" if st.verified else "（場所は未確認）"
        skipped = [k for k in st.items if k not in active] if s["enabled"] else []
        if skipped and s["enabled"]:
            mark += "（外している: " + "・".join(ITEM_LABELS[k] for k in skipped) + "）"
        sz = selected_size(st, active)
        found = [k for k in active if st.items.get(k, {}).get("paths")]   # 実際に見つかった種類だけ
        cfgsz = human(sz["config"]) if any(k not in ("history", "redact") for k in found) else "-"
        hissz = human(sz["history"]) if "history" in found else "-"
        red = redact_label(st.files["redact"], sz["redact"]) if "redact" in found else "-"
        print(f"{fit(st.title, 32)}{fit(state, 6)}{fit(cfgsz, 11, '>')}{fit(hissz, 11, '>')}{fit(red, 18, '>')}  {mark}".rstrip())
        if args.verbose:
            for k, it in st.items.items():
                on = "" if k in active else "（外す）"
                for path, size in it["paths"]:
                    print(f"    {fit('path' if st.extra else k, 13)}{fit(human(size), 10, '>')}  {path}{on}")
            for p in st.secrets_skipped:
                print(f"    {fit('除外', 13)}{fit('', 10)}  {p}（認証情報）")
    roots = (cfg.get("projects", {}) or {}).get("roots", [])
    print()
    print("プロジェクト内の AI ファイル: " + ("探す場所 " + ", ".join(roots) if roots else "探さない（[projects] roots で指定）"))
    print("入れているツールの一覧: " + ("保存する" if (cfg.get("inventory", {}) or {}).get("enabled", True) else "保存しない"))
    return 0


def cmd_save(args, cfg) -> int:
    res = runner.save(cfg, dests=args.dest or None, only=args.tool or None, dry_run=args.dry_run, echo=print)
    if args.dry_run and not res:
        return 0
    return 0 if res and all(r.get("ok") for r in res) else 1


def cmd_check(args, cfg) -> int:
    return 0 if runner.check(cfg, dests=args.dest or None, echo=print) else 1


def cmd_restore(args, cfg) -> int:
    runner.restore(cfg, args.tool, Path(args.target).expanduser(), dest=args.dest, snapshot=args.snapshot, echo=print)
    return 0


def cmd_snapshots(args, cfg) -> int:
    from .restic import Repo
    for d in cfg.get("destinations", []):
        if args.dest and d.get("name") not in args.dest:
            continue
        print(f"== {d['name']}")
        for s in Repo(d).snapshots()[-args.n:]:
            print(f"  {s.get('short_id')}  {s.get('time', '')[:19]}  {s.get('hostname')}")
    return 0


def cmd_init(args, cfg) -> int:
    for name in args.dest or [d["name"] for d in cfg.get("destinations", [])]:
        runner.init_dest(cfg, name, echo=print)
    return 0


def cmd_schedule(args, cfg) -> int:
    if args.action == "install":
        for m in schedule.install(cfg["schedule"]["time"]):
            print(m)
    elif args.action == "uninstall":
        for m in schedule.uninstall():
            print(m)
    else:
        print(schedule.status())
    return 0


def cmd_ui(args, cfg) -> int:
    from .web.server import serve
    serve(port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_tui(args, cfg) -> int:
    try:
        from .tui import run
    except ImportError:
        print("TUI には textual が要る: pip install 'relic-backup[tui]'", file=sys.stderr)
        return 2
    run()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="relic", description="AI ツールの設定と履歴をバックアップする")
    ap.add_argument("--version", action="version", version=f"relic-backup {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan", help="入っているツールと、対象になるサイズを表示する")
    p.add_argument("-a", "--all", action="store_true", help="入っていないツールも表示する")
    p.add_argument("-v", "--verbose", action="store_true", help="パスも表示する")
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("save", help="バックアップする")
    p.add_argument("--dest", action="append", help="保存先の名前（複数可。省略で有効な保存先すべて）")
    p.add_argument("--tool", action="append", help="このツールだけ（複数可）")
    p.add_argument("-n", "--dry-run", action="store_true")
    p.set_defaults(fn=cmd_save)

    p = sub.add_parser("check", help="整合性の確認と取り出しテスト")
    p.add_argument("--dest", action="append")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("restore", help="ツール1つ分を別のフォルダに取り出す（元の場所は上書きしない）")
    p.add_argument("tool")
    p.add_argument("--target", required=True)
    p.add_argument("--dest")
    p.add_argument("--snapshot", default="latest")
    p.set_defaults(fn=cmd_restore)

    p = sub.add_parser("snapshots", help="スナップショットの一覧")
    p.add_argument("--dest", action="append")
    p.add_argument("-n", type=int, default=10)
    p.set_defaults(fn=cmd_snapshots)

    p = sub.add_parser("init", help="保存先の restic リポジトリを作る")
    p.add_argument("--dest", action="append")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("schedule", help="定期実行（systemd / launchd）")
    p.add_argument("action", choices=["install", "uninstall", "status"])
    p.set_defaults(fn=cmd_schedule)

    p = sub.add_parser("ui", help="Web の設定画面（127.0.0.1）")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.set_defaults(fn=cmd_ui)

    p = sub.add_parser("tui", help="ターミナルの設定画面")
    p.set_defaults(fn=cmd_tui)

    args = ap.parse_args(argv)
    cfg = config.load()
    try:
        return args.fn(args, cfg)
    except ResticError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
