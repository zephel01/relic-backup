"""ターミナルの設定画面（textual）。Web の画面と同じ設定ファイルを編集する。"""

from __future__ import annotations

import copy
import json

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    RichLog,
    Select,
    Static,
    TabbedContent,
    TabPane,
)

from . import config, runner, schedule
from .profiles import ITEM_LABELS, all_profiles
from .restic import ResticError
from .scan import human, redact_label, scan_all, selected_size

DEST_TYPES = [(t, t) for t in config.DEST_TYPES]


class RelicTUI(App):
    TITLE = "relic"
    SUB_TITLE = "AI ツールの設定と履歴のバックアップ"
    CSS = """
    Screen { background: #0a1330; }
    DataTable { height: 1fr; }
    #items { height: 11; border: round #3aa0d8; }
    #extra-form { height: auto; border: round #3aa0d8; padding: 0 1; }
    #extra-form Input { width: 1fr; }
    #dest-form { height: auto; border: round #3aa0d8; padding: 0 1; }
    #dest-form Input, #dest-form Select { width: 1fr; }
    .row { height: auto; }
    .hint { color: #9fb0d6; padding: 0 1; }
    #status { color: #ffd166; padding: 0 1; }
    RichLog { height: 1fr; border: round #3aa0d8; }
    Button { margin: 0 1 0 0; }
    """
    BINDINGS = [
        Binding("space", "toggle('enabled')", "対象", show=True),
        Binding("c", "toggle('config')", "設定"),
        Binding("h", "toggle('history')", "履歴"),
        Binding("ctrl+s", "save_config", "設定を保存"),
        Binding("r", "run_save", "今すぐ保存"),
        Binding("q", "quit", "終了"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.cfg = config.load()
        self.saved = json.dumps(self.cfg, sort_keys=True)
        self.statuses = {s.name: s for s in scan_all(self.cfg)}
        self.dest_index = 0
        self.extra_index = 0
        self.current_tool = ""

    # ---- 画面 ----
    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("", id="status")
        with TabbedContent():
            with TabPane("ツール", id="tab-tools"):
                yield Static("↑↓で選び、space=対象 / c=設定 / h=履歴。下の表（Tab で移動）で中身を選び、space か Enter で切り替え。"
                             "認証情報は選択に関係なく保存しない。", classes="hint")
                yield DataTable(id="tools", cursor_type="row", zebra_stripes=True)
                yield DataTable(id="items", cursor_type="row")
            with TabPane("追加のパス", id="tab-extra"):
                yield Static("ツールの定義にないファイルやフォルダを追加する。/ やホーム全体は不可。"
                             "除外は node_modules, *.log のようにカンマ区切り。", classes="hint")
                yield DataTable(id="extras", cursor_type="row")
                with Vertical(id="extra-form"):
                    with Horizontal(classes="row"):
                        yield Input(placeholder="名前（例: scripts）", id="e-name")
                        yield Checkbox("使う", id="e-enabled", value=True)
                        yield Checkbox("キーを伏せる（ファイルだけ）", id="e-redact", value=False)
                    yield Input(placeholder="パス（~/scripts、~/.kiro/skills、~/.coderouter/*.yaml など）", id="e-path")
                    yield Input(placeholder="除外（カンマ区切り）", id="e-exclude")
                    with Horizontal(classes="row"):
                        yield Button("追加", id="e-add")
                        yield Button("この内容で更新", id="e-update")
                        yield Button("削除", id="e-del", variant="error")
                yield Static("プロジェクト内の AI ファイル（Git に入っていないもの）を探す場所。カンマ区切り。例: ~/works",
                             classes="hint")
                with Horizontal(classes="row"):
                    yield Input(placeholder="~/works, ~/workspace", id="p-roots")
                    yield Input(placeholder="深さ 4", id="p-depth")
                    yield Checkbox("入れているツールの一覧も保存", id="inv-enabled", value=True)
            with TabPane("保存先", id="tab-dests"):
                yield Static("パスワードと鍵は op://… / file:… / env:… で参照する。", classes="hint")
                yield DataTable(id="dests", cursor_type="row")
                with Vertical(id="dest-form"):
                    with Horizontal(classes="row"):
                        yield Input(placeholder="名前", id="d-name")
                        yield Select(DEST_TYPES, id="d-type", allow_blank=False, value="local")
                        yield Checkbox("使う", id="d-enabled", value=True)
                    yield Input(placeholder="リポジトリ（/mnt/nas-backup/relic、s3:…、b2:…）", id="d-repo")
                    yield Input(placeholder="パスワード（op://… / file:… / env:…）", id="d-pass")
                    yield Input(placeholder="目印ファイル（任意）", id="d-marker")
                    yield Input(placeholder="環境変数（KEY=参照 をカンマ区切り）", id="d-env")
                    with Horizontal(classes="row"):
                        yield Button("追加", id="d-add")
                        yield Button("この内容で更新", id="d-update")
                        yield Button("削除", id="d-del", variant="error")
                        yield Button("接続テスト", id="d-test")
                        yield Button("初期化", id="d-init")
            with TabPane("スケジュールと世代", id="tab-sched"):
                yield Checkbox("毎日実行する", id="s-enabled")
                yield Label("時刻（HH:MM）")
                yield Input(id="s-time")
                yield Label("世代：日次 / 週次 / 月次")
                with Horizontal(classes="row"):
                    yield Input(id="k-daily")
                    yield Input(id="k-weekly")
                    yield Input(id="k-monthly")
                with Horizontal(classes="row"):
                    yield Button("定期実行を登録", id="s-install")
                    yield Button("登録を外す", id="s-uninstall")
                yield Static("", id="s-status", classes="hint")
            with TabPane("実行", id="tab-run"):
                with Horizontal(classes="row"):
                    yield Button("今すぐ保存", id="run-save", variant="warning")
                    yield Button("対象を確認（dry-run）", id="run-dry")
                    yield Button("整合性を確認", id="run-check")
                yield RichLog(id="log", wrap=True, markup=False)
        yield Footer()

    def on_mount(self) -> None:
        t = self.query_one("#tools", DataTable)
        t.add_columns("ツール", "対象", "設定", "履歴", "設定のサイズ", "履歴のサイズ", "伏せて保存", "備考")
        d = self.query_one("#dests", DataTable)
        d.add_columns("名前", "種類", "使う", "リポジトリ")
        self.query_one("#items", DataTable).add_columns("中身", "保存", "サイズ", "パス")
        self.query_one("#extras", DataTable).add_columns("名前", "使う", "伏せる", "パス", "サイズ", "除外")
        self.refresh_all()

    # ---- 表示の更新 ----
    def sel(self, name: str) -> dict:
        tools = self.cfg.setdefault("tools", {})
        if name not in tools:
            tools[name] = copy.deepcopy(runner.tool_selection(self.cfg, all_profiles(self.cfg))[name])
        tools[name].setdefault("skip", [])
        return tools[name]

    def refresh_all(self) -> None:
        self.refresh_tools()
        self.refresh_extras()
        self.refresh_projects()
        self.refresh_dests()
        self.refresh_sched()
        self.refresh_status()

    def refresh_status(self) -> None:
        lr = runner.last_run()
        dirty = json.dumps(self.cfg, sort_keys=True) != self.saved
        text = f"前回: {lr.get('time', 'なし')}"
        if lr.get("results"):
            text += "（成功）" if all(r.get("ok") for r in lr["results"]) else "（失敗あり）"
        if dirty:
            text += "　＊未保存の変更あり（Ctrl+S で保存）"
        self.query_one("#status", Static).update(text)

    def refresh_tools(self) -> None:
        t = self.query_one("#tools", DataTable)
        row = t.cursor_row
        t.clear()
        profs = all_profiles(self.cfg)
        sel_all = runner.tool_selection(self.cfg, profs)
        for name, st in self.statuses.items():
            if not st.installed or st.extra or name not in profs:
                continue
            s = self.cfg.get("tools", {}).get(name, sel_all[name])
            act = runner.active_items(profs[name], {**sel_all[name], **s})
            sz = selected_size(st, act)
            found = [k for k in act if st.items.get(k, {}).get("paths")]
            yes = lambda b: "●" if b else "・"  # noqa: E731
            skipped = [ITEM_LABELS[k] for k in st.items if k not in act] if s["enabled"] else []
            note = ("" if st.verified else "場所は未確認 ") + ("外す: " + "・".join(skipped) + " " if skipped else "") + st.note
            t.add_row(st.title, yes(s["enabled"]), yes(s["config"]), yes(s["history"]),
                      human(sz["config"]) if any(k not in ("history", "redact") for k in found) else "-",
                      human(sz["history"]) if "history" in found else "-",
                      redact_label(st.files["redact"], sz["redact"]) if "redact" in found else "-", note[:48], key=name)
        if row is not None and t.row_count:
            t.move_cursor(row=min(row, t.row_count - 1))
        self.refresh_items()

    def refresh_items(self) -> None:
        it = self.query_one("#items", DataTable)
        row = it.cursor_row
        it.clear()
        name = self.current_tool
        if name not in self.statuses:
            return
        st = self.statuses[name]
        profs = all_profiles(self.cfg)
        s = {**runner.tool_selection(self.cfg, profs)[name], **self.cfg.get("tools", {}).get(name, {})}
        act = runner.active_items(profs[name], s)
        for k, info in st.items.items():
            paths = ", ".join(p for p, _ in info["paths"]) or "（見つからない）"
            it.add_row(ITEM_LABELS[k], "●" if k in act else "・", human(info["size"]), paths[:80], key=k)
        if row is not None and it.row_count:
            it.move_cursor(row=min(row, it.row_count - 1))

    @on(DataTable.RowHighlighted, "#tools")
    def tool_highlighted(self, ev: DataTable.RowHighlighted) -> None:
        if ev.row_key is not None and ev.row_key.value != self.current_tool:
            self.current_tool = ev.row_key.value
            self.refresh_items()

    @on(DataTable.RowSelected, "#items")
    def item_selected(self, ev: DataTable.RowSelected) -> None:
        self._toggle_item(ev.row_key.value)

    def _toggle_item(self, kind: str) -> None:
        if not self.current_tool:
            return
        s = self.sel(self.current_tool)
        if kind in s["skip"]:
            s["skip"].remove(kind)
        else:
            s["skip"].append(kind)
        self.refresh_tools()
        self.refresh_status()

    # ---- 追加のパス ----
    def refresh_extras(self) -> None:
        t = self.query_one("#extras", DataTable)
        t.clear()
        for i, x in enumerate(self.cfg.get("extra", []) or []):
            st = self.statuses.get(x.get("name", ""))
            size = human(sum(v["size"] for v in st.items.values())) if st and st.extra and st.installed else "-"
            t.add_row(x.get("name", ""), "●" if x.get("enabled", True) else "・", "●" if x.get("redact") else "・",
                      x.get("path", ""), size, ", ".join(x.get("exclude", []) or []), key=str(i))

    def refresh_projects(self) -> None:
        pc = self.cfg.setdefault("projects", {"roots": [], "max_depth": 4})
        self.query_one("#p-roots", Input).value = ", ".join(pc.get("roots", []))
        self.query_one("#p-depth", Input).value = str(pc.get("max_depth", 4))
        self.query_one("#inv-enabled", Checkbox).value = (self.cfg.get("inventory", {}) or {}).get("enabled", True)

    @on(Checkbox.Changed, "#inv-enabled")
    def inv_changed(self, ev: Checkbox.Changed) -> None:
        self.cfg.setdefault("inventory", {})["enabled"] = ev.value
        self.refresh_status()

    def _extra_form(self) -> dict:
        exc = [v.strip() for v in self.query_one("#e-exclude", Input).value.split(",") if v.strip()]
        return {"name": self.query_one("#e-name", Input).value.strip(), "path": self.query_one("#e-path", Input).value.strip(),
                "redact": self.query_one("#e-redact", Checkbox).value, "exclude": exc,
                "enabled": self.query_one("#e-enabled", Checkbox).value}

    @on(DataTable.RowHighlighted, "#extras")
    def extra_highlighted(self, ev: DataTable.RowHighlighted) -> None:
        if ev.row_key is None:
            return
        self.extra_index = int(ev.row_key.value)
        x = self.cfg["extra"][self.extra_index]
        self.query_one("#e-name", Input).value = x.get("name", "")
        self.query_one("#e-path", Input).value = x.get("path", "")
        self.query_one("#e-exclude", Input).value = ", ".join(x.get("exclude", []) or [])
        self.query_one("#e-redact", Checkbox).value = bool(x.get("redact"))
        self.query_one("#e-enabled", Checkbox).value = x.get("enabled", True)

    @on(Button.Pressed, "#e-add")
    def extra_add(self) -> None:
        self.cfg.setdefault("extra", []).append(self._extra_form())
        self.refresh_extras()
        self.refresh_status()

    @on(Button.Pressed, "#e-update")
    def extra_update(self) -> None:
        if self.cfg.get("extra"):
            self.cfg["extra"][self.extra_index] = self._extra_form()
            self.refresh_extras()
            self.refresh_status()

    @on(Button.Pressed, "#e-del")
    def extra_del(self) -> None:
        if self.cfg.get("extra"):
            del self.cfg["extra"][self.extra_index]
            self.extra_index = 0
            self.refresh_extras()
            self.refresh_status()

    def refresh_dests(self) -> None:
        d = self.query_one("#dests", DataTable)
        d.clear()
        for i, x in enumerate(self.cfg.get("destinations", [])):
            d.add_row(x.get("name", ""), x.get("type", ""), "●" if x.get("enabled", True) else "・",
                      x.get("repository", ""), key=str(i))

    def refresh_sched(self) -> None:
        self.query_one("#s-enabled", Checkbox).value = bool(self.cfg["schedule"].get("enabled"))
        self.query_one("#s-time", Input).value = self.cfg["schedule"].get("time", "03:45")
        for k in ("daily", "weekly", "monthly"):
            self.query_one(f"#k-{k}", Input).value = str(self.cfg["retention"].get(k, 0))
        self.query_one("#s-status", Static).update(f"定期実行: {schedule.status()}")

    # ---- ツール ----
    def action_toggle(self, key: str) -> None:
        t = self.query_one("#tools", DataTable)
        if not t.row_count or self.query_one(TabbedContent).active != "tab-tools":
            return
        items = self.query_one("#items", DataTable)
        if key == "enabled" and self.focused is items:
            if items.row_count:
                self._toggle_item(items.coordinate_to_cell_key(items.cursor_coordinate).row_key.value)
            return
        name = t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value
        s = self.sel(name)
        s[key] = not s[key]
        self.refresh_tools()
        self.refresh_status()

    # ---- 保存先 ----
    def _form(self) -> dict:
        env = {}
        for part in self.query_one("#d-env", Input).value.split(","):
            k, _, v = part.partition("=")
            if k.strip():
                env[k.strip()] = v.strip()
        d = {"name": self.query_one("#d-name", Input).value.strip(), "type": self.query_one("#d-type", Select).value,
             "enabled": self.query_one("#d-enabled", Checkbox).value,
             "repository": self.query_one("#d-repo", Input).value.strip(),
             "password": self.query_one("#d-pass", Input).value.strip()}
        if self.query_one("#d-marker", Input).value.strip():
            d["marker"] = self.query_one("#d-marker", Input).value.strip()
        if env:
            d["env"] = env
        return d

    @on(DataTable.RowHighlighted, "#dests")
    def dest_selected(self, ev: DataTable.RowHighlighted) -> None:
        if ev.row_key is None:
            return
        self.dest_index = int(ev.row_key.value)
        d = self.cfg["destinations"][self.dest_index]
        self.query_one("#d-name", Input).value = d.get("name", "")
        self.query_one("#d-type", Select).value = d.get("type", "local")
        self.query_one("#d-enabled", Checkbox).value = d.get("enabled", True)
        self.query_one("#d-repo", Input).value = d.get("repository", "")
        self.query_one("#d-pass", Input).value = d.get("password", "")
        self.query_one("#d-marker", Input).value = d.get("marker", "")
        self.query_one("#d-env", Input).value = ", ".join(f"{k}={v}" for k, v in (d.get("env") or {}).items())

    @on(Button.Pressed, "#d-add")
    def dest_add(self) -> None:
        self.cfg.setdefault("destinations", []).append(self._form())
        self.refresh_dests()
        self.refresh_status()

    @on(Button.Pressed, "#d-update")
    def dest_update(self) -> None:
        if self.cfg.get("destinations"):
            self.cfg["destinations"][self.dest_index] = self._form()
            self.refresh_dests()
            self.refresh_status()

    @on(Button.Pressed, "#d-del")
    def dest_del(self) -> None:
        if self.cfg.get("destinations"):
            del self.cfg["destinations"][self.dest_index]
            self.dest_index = 0
            self.refresh_dests()
            self.refresh_status()

    @on(Button.Pressed, "#d-test")
    def dest_test(self) -> None:
        ok, msg = runner.test_dest(self._form())
        self.notify(msg, severity="information" if ok else "error")

    @on(Button.Pressed, "#d-init")
    def dest_init(self) -> None:
        if not self._clean():
            return
        self._run(lambda echo: runner.init_dest(self.cfg, self._form()["name"], echo=echo))

    # ---- スケジュール ----
    @on(Checkbox.Changed, "#s-enabled")
    def sched_enabled(self, ev: Checkbox.Changed) -> None:
        self.cfg["schedule"]["enabled"] = ev.value
        self.refresh_status()

    @on(Input.Changed)
    def input_changed(self, ev: Input.Changed) -> None:
        if ev.input.id == "s-time":
            self.cfg["schedule"]["time"] = ev.value
        elif ev.input.id == "p-roots":
            self.cfg.setdefault("projects", {})["roots"] = [v.strip() for v in ev.value.split(",") if v.strip()]
        elif ev.input.id == "p-depth":
            try:
                self.cfg.setdefault("projects", {})["max_depth"] = int(ev.value)
            except ValueError:
                return
        elif ev.input.id and ev.input.id.startswith("k-"):
            try:
                self.cfg["retention"][ev.input.id[2:]] = int(ev.value)
            except ValueError:
                return
        else:
            return
        self.refresh_status()

    @on(Button.Pressed, "#s-install")
    def sched_install(self) -> None:
        if self._clean():
            self.notify(" / ".join(schedule.install(self.cfg["schedule"]["time"])))
            self.refresh_sched()

    @on(Button.Pressed, "#s-uninstall")
    def sched_uninstall(self) -> None:
        self.notify(" / ".join(schedule.uninstall()))
        self.refresh_sched()

    # ---- 保存と実行 ----
    def _clean(self) -> bool:
        if json.dumps(self.cfg, sort_keys=True) != self.saved:
            self.notify("先に Ctrl+S で設定を保存してください", severity="warning")
            return False
        return True

    def action_save_config(self) -> None:
        errs = config.validate(self.cfg)
        if errs:
            self.notify(" / ".join(errs), severity="error", timeout=8)
            return
        old = json.loads(self.saved).get("schedule", {})
        config.save(self.cfg)
        self.saved = json.dumps(self.cfg, sort_keys=True)
        from .web.server import apply_schedule
        msgs = apply_schedule(old, self.cfg.get("schedule", {}))
        self.notify("設定を保存した" + ("：" + " / ".join(msgs) if msgs else ""))
        self.statuses = {s.name: s for s in scan_all(self.cfg)}
        self.refresh_tools()
        self.refresh_extras()
        self.refresh_sched()
        self.refresh_status()

    def action_run_save(self) -> None:
        if self._clean():
            self.query_one(TabbedContent).active = "tab-run"
            self._run(lambda echo: runner.save(copy.deepcopy(self.cfg), echo=echo))

    @on(Button.Pressed, "#run-save")
    def run_save_btn(self) -> None:
        self.action_run_save()

    @on(Button.Pressed, "#run-dry")
    def run_dry(self) -> None:
        if self._clean():
            self._run(lambda echo: runner.save(copy.deepcopy(self.cfg), dry_run=True, echo=echo))

    @on(Button.Pressed, "#run-check")
    def run_check(self) -> None:
        if self._clean():
            self._run(lambda echo: runner.check(copy.deepcopy(self.cfg), echo=echo))

    @work(thread=True, exclusive=True)
    def _run(self, fn) -> None:
        log = self.query_one("#log", RichLog)
        echo = lambda m: self.call_from_thread(log.write, m)  # noqa: E731
        try:
            fn(echo)
        except ResticError as e:
            echo(f"エラー: {e}")
        self.call_from_thread(self.refresh_status)


def run() -> None:
    RelicTUI().run()
