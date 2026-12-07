"""Web の設定画面。標準ライブラリだけで動く。127.0.0.1 だけで待ち受け、起動ごとのトークンで守る。"""

from __future__ import annotations

import hmac
import json
import secrets as pysecrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import __version__, config, runner, schedule
from .. import paths as P
from ..profiles import ITEMS, all_profiles
from ..restic import ResticError
from ..scan import human, scan_all, selected_size

_job: dict[str, Any] = {"running": False, "kind": "", "lines": [], "result": None}
_job_lock = threading.Lock()


def _start_job(kind: str, fn) -> bool:
    with _job_lock:
        if _job["running"]:
            return False
        _job.update(running=True, kind=kind, lines=[], result=None)

    def echo(msg: str) -> None:
        with _job_lock:
            _job["lines"].append(msg)

    def work() -> None:
        try:
            res = fn(echo)
        except ResticError as e:
            echo(f"エラー: {e}")
            res = {"error": str(e)}
        except Exception as e:  # noqa: BLE001  画面に出して止める
            echo(f"想定外のエラー: {e!r}")
            res = {"error": repr(e)}
        with _job_lock:
            _job.update(running=False, result=res)

    threading.Thread(target=work, daemon=True).start()
    return True


def state() -> dict[str, Any]:
    cfg = config.load()
    profs = all_profiles(cfg)
    sel = runner.tool_selection(cfg, profs)
    tools = []
    for st in scan_all(cfg):
        d = st.as_dict()
        d["selection"] = sel[st.name]
        d["human"] = {k: human(v) for k, v in st.sizes.items()}
        for it in d["items"].values():
            it["human"] = human(it["size"])
        d["selected_human"] = {k: human(v) for k, v in
                               selected_size(st, runner.active_items(profs[st.name], sel[st.name])).items()}
        tools.append(d)
    with _job_lock:
        job = {k: (list(v) if isinstance(v, list) else v) for k, v in _job.items()}
    return {"version": __version__, "config": cfg, "tools": tools, "items": [list(x) for x in ITEMS], "last_run": runner.last_run(),
            "schedule_status": schedule.status(), "job": job, "config_path": str(P.config_file()),
            "errors": config.validate(cfg)}


class Handler(BaseHTTPRequestHandler):
    token: str = ""
    server_version = "relic"

    def log_message(self, fmt: str, *args) -> None:  # アクセスログは出さない
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: Any, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _authed(self) -> bool:
        cookie = self.headers.get("Cookie", "")
        got = ""
        for part in cookie.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "relic_token":
                got = v
        return bool(got) and hmac.compare_digest(got, self.token)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/" and q.get("token", [""])[0]:
            if not hmac.compare_digest(q["token"][0], self.token):
                return self._send(403, "トークンが違う".encode(), "text/plain; charset=utf-8")
            return self._send(302, b"", "text/plain", {
                "Set-Cookie": f"relic_token={self.token}; HttpOnly; SameSite=Strict; Path=/", "Location": "/"})
        if not self._authed():
            return self._send(401, "relic ui が表示した URL（トークン付き）から開いてください".encode(),
                              "text/plain; charset=utf-8")
        static = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if u.path in static:
            name, ctype = static[u.path]
            body = (resources.files("relic_backup.web") / "static" / name).read_bytes()
            return self._send(200, body, ctype)
        if u.path == "/api/state":
            return self._json(state())
        return self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        if not self._host_ok() or not self._authed():
            return self._send(403, b"forbidden", "text/plain")
        if self.headers.get("X-Relic") != "1":   # 別サイトからのフォーム送信を防ぐ
            return self._send(403, b"forbidden", "text/plain")
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json({"error": "JSON が読めない"}, 400)
        path = urlparse(self.path).path
        cfg = config.load()
        if path == "/api/config":
            new = body.get("config")
            if not isinstance(new, dict):
                return self._json({"error": "config がない"}, 400)
            errs = config.validate(new)
            if errs:
                return self._json({"error": "設定に誤りがある", "details": errs}, 400)
            old_sched = cfg.get("schedule", {})
            config.save(new)
            msgs = apply_schedule(old_sched, new.get("schedule", {}))
            return self._json({"ok": True, "messages": msgs})
        if path == "/api/save":
            ok = _start_job("save", lambda echo: runner.save(cfg, dry_run=bool(body.get("dry_run")), echo=echo))
            return self._json({"ok": ok, "error": None if ok else "別の処理が実行中"})
        if path == "/api/check":
            ok = _start_job("check", lambda echo: runner.check(cfg, echo=echo))
            return self._json({"ok": ok, "error": None if ok else "別の処理が実行中"})
        if path == "/api/test-dest":
            ok, msg = runner.test_dest(body.get("dest") or {})
            return self._json({"ok": ok, "message": msg})
        if path == "/api/init-dest":
            name = body.get("name", "")
            ok = _start_job("init", lambda echo: runner.init_dest(cfg, name, echo=echo))
            return self._json({"ok": ok})
        if path == "/api/schedule":
            action = body.get("action")
            msgs = schedule.install(cfg["schedule"]["time"]) if action == "install" else schedule.uninstall()
            return self._json({"ok": True, "messages": msgs})
        return self._send(404, b"not found", "text/plain")


def apply_schedule(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """「毎日実行する」と時刻の変更を、systemd / launchd の登録に反映する。"""
    if old == new:
        return []
    if new.get("enabled"):
        return schedule.install(str(new.get("time", "03:45")))
    if old.get("enabled"):
        return schedule.uninstall()
    return []


def make_server(port: int = 8765) -> tuple[ThreadingHTTPServer, str]:
    token = pysecrets.token_urlsafe(24)
    handler = type("H", (Handler,), {"token": token})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    return srv, token


def serve(port: int = 8765, open_browser: bool = True) -> None:
    srv, token = make_server(port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?token={token}"
    print("relic の設定画面:")
    print(f"  {url}")
    print("  別のマシンから開くとき: ssh -L {0}:127.0.0.1:{0} <このマシン> のあと、上の URL を開く".format(srv.server_address[1]))
    print("  終了は Ctrl+C")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
