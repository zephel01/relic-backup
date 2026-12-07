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
from .profiles import load_all
from .restic import ResticError
from .scan import human, redact_label, scan_all

DEST_TYPES = [(t, t) for t in config.DEST_TYPES]


class RelicTUI(App):
    TITLE = "relic"
    SUB_TITLE = "AI ツールの設定と履歴のバックアップ"
    CSS = """
    Screen { background: #0a1330; }
    DataTable { height: 1fr; }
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
        self.statuses = {s.name: s for s in scan_all()}
        self.dest_index = 0

    # ---- 画面 ----
    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("", id="status")
        with TabbedContent():
            with TabPane("ツール", id="tab-tools"):
                yield Static("↑↓で選び、space=対象 / c=設定 / h=履歴 を切り替え。認証情報は選択に関係なく保存しない。", classes="hint")
                yield DataTable(id="tools", cursor_type="row", zebra_stripes=True)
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
        self.refresh_all()

    # ---- 表示の更新 ----
    def sel(self, name: str) -> dict:
        tools = self.cfg.setdefault("tools", {})
        if name not in tools:
            tools[name] = dict(runner.tool_selection(self.cfg, load_all())[name])
        return tools[name]

    def refresh_all(self) -> None:
        self.refresh_tools()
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
        sel_all = runner.tool_selection(self.cfg, load_all())
        for name, st in self.statuses.items():
            if not st.installed:
                continue
            s = self.cfg.get("tools", {}).get(name, sel_all[name])
            yes = lambda b: "●" if b else "・"  # noqa: E731
            note = ("" if st.verified else "場所は未確認 ") + st.note
            t.add_row(st.title, yes(s["enabled"]), yes(s["config"]), yes(s["history"]),
                      human(st.sizes["config"]), human(st.sizes["history"]), redact_label(st.files["redact"], st.sizes["redact"]), note[:40], key=name)
        if row is not None and t.row_count:
            t.move_cursor(row=min(row, t.row_count - 1))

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
