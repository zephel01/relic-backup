"""偽のホームフォルダに各ツールのファイルを置き、scan → save → restore → check を通す。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

import pytest

from relic_backup import config, runner, schedule, secrets
from relic_backup.profiles import load_all
from relic_backup.restic import ResticError
from relic_backup.scan import scan_all

HAS_RESTIC = shutil.which("restic") is not None


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("RELIC_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("RELIC_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("GROK_HOME", raising=False)
    # テストでは実機のパッケージ管理を呼ばない（遅い・環境で変わる）
    monkeypatch.setattr("relic_backup.discover.INVENTORY_COMMANDS", [])
    # Claude Code
    (h / ".claude/projects/p1").mkdir(parents=True)
    (h / ".claude/projects/p1/s.jsonl").write_text('{"role":"user","text":"hello"}\n')
    (h / ".claude/settings.json").write_text('{"env":{"ANTHROPIC_BASE_URL":"http://127.0.0.1:8082"}}')
    (h / ".claude/CLAUDE.md").write_text("# rules\n")
    (h / ".claude/skills/x").mkdir(parents=True)
    (h / ".claude/skills/x/SKILL.md").write_text("skill\n")
    (h / ".claude/.credentials.json").write_text('{"accessToken":"secret-token-value"}')
    (h / ".claude/shell-snapshots").mkdir()
    (h / ".claude/shell-snapshots/a.sh").write_text("x")
    (h / ".claude.json").write_text(json.dumps({
        "numStartups": 3,
        "mcpServers": {"gh": {"command": "npx", "env": {"GITHUB_TOKEN": "ghp_" + "a" * 36, "REF": "$GH_TOKEN"}}},
    }))
    # Codex
    (h / ".codex/sessions/2026/12/07").mkdir(parents=True)
    (h / ".codex/sessions/2026/12/07/rollout-1.jsonl").write_text('{"x":1}\n')
    (h / ".codex/config.toml").write_text('model = "gpt"\n')
    (h / ".codex/history.jsonl").write_text('{"h":1}\n')
    (h / ".codex/auth.json").write_text('{"OPENAI_API_KEY":"sk-' + "b" * 40 + '"}')
    (h / ".codex/log").mkdir()
    (h / ".codex/log/codex-tui.log").write_text("log")
    # Grok
    (h / ".grok/sessions").mkdir(parents=True)
    (h / ".grok/sessions/s1.json").write_text("{}")
    (h / ".grok/user-settings.json").write_text(json.dumps({"apiKey": "xai-" + "c" * 40, "defaultModel": "grok-4",
                                                          "max_tokens": 4096, "telegram": {"botToken": "123:abcdefghij"}}))
    return h


def test_profiles_load():
    profs = load_all()
    for name in ("claude-code", "codex", "grok", "gemini-cli", "opencode"):
        assert name in profs


def test_scan_detects_installed(home):
    st = {s.name: s for s in scan_all()}
    assert st["claude-code"].installed and st["codex"].installed and st["grok"].installed
    assert not st["opencode"].installed
    # 除外したもの（shell-snapshots・log）はサイズに入らない
    assert all("shell-snapshots" not in p for it in st["claude-code"].items.values() for p, _ in it["paths"])
    assert str(home / ".claude/.credentials.json") in st["claude-code"].secrets_skipped


def test_redact_json_and_lines():
    red, n = secrets.redact_text(json.dumps({"apiKey": "xai-" + "c" * 40, "max_tokens": 4096, "model": "m",
                                             "env": {"A": "plain-value-123", "B": "$REF"}}), ".json")
    d = json.loads(red)
    assert d["apiKey"] == secrets.MASK and d["max_tokens"] == 4096 and d["model"] == "m"
    assert d["env"]["A"] == secrets.MASK and d["env"]["B"] == "$REF"
    assert n == 2
    red, n = secrets.redact_text('openai-api-key: sk-abcdefghijklmnopqrstuvwxyz\nmodel: gpt\n', ".yml")
    assert "sk-abc" not in red and "model: gpt" in red and n >= 1


def test_config_roundtrip(tmp_path):
    cfg = config.load(tmp_path / "none.toml")
    cfg["tools"]["claude-code"] = {"enabled": True, "config": True, "history": False}
    cfg["destinations"].append({"name": "nas", "type": "local", "repository": "/mnt/x", "password": "file:~/p",
                                "env": {"A": "op://v/i/f"}, "enabled": True})
    p = config.save(cfg, tmp_path / "c.toml")
    again = config.load(p)
    assert again["tools"]["claude-code"]["history"] is False
    assert again["destinations"][0]["env"]["A"] == "op://v/i/f"
    assert config.validate(again) == []
    bad = dict(again, destinations=[{"name": "x", "type": "ftp", "repository": "", "password": "plain"}])
    assert len(config.validate(bad)) == 3


def test_schedule_files(home):
    units = schedule.systemd_units("03:45")
    assert "OnCalendar=*-*-* 03:45:00" in units["relic-save.timer"]
    assert "Persistent=true" in units["relic-save.timer"]
    plist = schedule.launchd_plist("04:05")
    assert "<integer>4</integer>" in plist and "<integer>5</integer>" in plist


def _setup_dest(tmp_path) -> dict:
    (tmp_path / "pw").write_text("test-password\n")
    (tmp_path / "nas").mkdir()
    (tmp_path / "nas/.relic-target").write_text("")
    return {"name": "nas", "type": "local", "repository": str(tmp_path / "nas/relic"),
            "password": f"file:{tmp_path / 'pw'}", "marker": str(tmp_path / "nas/.relic-target"), "enabled": True}


@pytest.mark.skipif(not HAS_RESTIC, reason="restic がない")
def test_save_restore_check(home, tmp_path):
    cfg = config.load()
    cfg["destinations"] = [_setup_dest(tmp_path)]
    runner.init_dest(cfg, "nas")
    res = runner.save(cfg)
    assert res[0]["ok"], res
    from relic_backup.restic import Repo
    repo = Repo(cfg["destinations"][0])
    files = [n["path"] for n in repo.ls("latest") if n.get("type") == "file"]
    joined = "\n".join(files)
    assert "/.claude/projects/p1/s.jsonl" in joined
    assert "/.codex/sessions/2026/12/07/rollout-1.jsonl" in joined
    assert "/.grok/sessions/s1.json" in joined
    # 認証情報・除外・ログは入らない
    for bad in (".credentials.json", "auth.json", "shell-snapshots", "codex-tui.log"):
        assert bad not in joined, bad
    # 伏せたコピーにはキーが残っていない
    red = [f for f in files if f.endswith("user-settings.json")]
    assert red, files
    body = repo.dump("latest", red[0]).decode()
    assert "xai-" not in body and "abcdefghij" not in body and "grok-4" in body and "4096" in body
    cj = [f for f in files if f.endswith("/.claude.json")]
    body = repo.dump("latest", cj[0]).decode()
    assert "ghp_" not in body and "$GH_TOKEN" in body
    # ツール1つ分の取り出し（元の場所は上書きしない）
    out = tmp_path / "restored"
    runner.restore(cfg, "codex", out)
    got = [str(p) for p in out.rglob("*") if p.is_file()]
    assert any(p.endswith("rollout-1.jsonl") for p in got)
    assert not any(".claude/" in p for p in got)
    with pytest.raises(ResticError):
        runner.restore(cfg, "codex", out)   # 空でない取り出し先は拒否
    assert runner.check(cfg)
    assert runner.last_run()["results"][0]["ok"]


@pytest.mark.skipif(not HAS_RESTIC, reason="restic がない")
def test_save_refuses_missing_marker(home, tmp_path):
    cfg = config.load()
    d = _setup_dest(tmp_path)
    cfg["destinations"] = [d]
    runner.init_dest(cfg, "nas")
    Path(d["marker"]).unlink()
    res = runner.save(cfg)
    assert not res[0]["ok"] and "目印" in res[0]["error"]


def test_web_auth(home):
    from threading import Thread

    from relic_backup.web.server import make_server
    srv, token = make_server(0)
    port = srv.server_address[1]
    Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{port}"
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/api/state")
        assert e.value.code == 401
        req = urllib.request.Request(base + "/api/state", headers={"Cookie": f"relic_token={token}"})
        st = json.loads(urllib.request.urlopen(req).read())
        assert any(t["name"] == "codex" and t["installed"] for t in st["tools"])
        # X-Relic ヘッダーのない POST は拒否
        req = urllib.request.Request(base + "/api/config", data=b"{}", method="POST",
                                     headers={"Cookie": f"relic_token={token}", "Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 403
        # 不正な設定は保存しない
        req = urllib.request.Request(base + "/api/config", method="POST",
                                     data=json.dumps({"config": {**st["config"], "destinations": [{"name": "x"}]}}).encode(),
                                     headers={"Cookie": f"relic_token={token}", "X-Relic": "1"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 400
    finally:
        srv.shutdown()


def test_cli_scan(home):
    r = subprocess.run(["python3", "-m", "relic_backup", "scan", "-v"], capture_output=True, text=True,
                       env={**__import__("os").environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")})
    assert r.returncode == 0, r.stderr
    assert "Codex CLI" in r.stdout and "認証情報" in r.stdout


def test_scan_table_aligns_wide_titles(home, capsys):
    from relic_backup import cli
    from relic_backup.scan import fit, width
    # 全角を含む長い名前でも表示幅どおりに切って揃える
    assert width(fit("Cline（VS Code 拡張）", 30)) == 30
    cut = fit("Grok（Grok Build / grok-cli）とても長い名前のツール", 30)
    assert width(cut) == 30 and cut.rstrip().endswith("…")
    (home / ".config/Claude").mkdir(parents=True)
    (home / ".config/Claude/claude_desktop_config.json").write_text('{"mcpServers":{}}')
    assert cli.main(["scan"]) == 0
    table = capsys.readouterr().out.split("\n\n")[0]   # 表の部分（後ろの補足は除く）
    lines = [ln for ln in table.splitlines() if ln.strip()]
    for ln in lines:
        body = ln.split("  （")[0].rstrip() if "（場所は未確認）" in ln else ln
        if ln.startswith("ツール"):
            body = ln[: ln.rindex("  備考")]
        assert width(body.rstrip()) == 78, ln
    desktop = next(ln for ln in lines if ln.startswith("Claude Desktop"))
    assert "1 件 / 17 B" in desktop   # 伏せて保存するファイルのサイズも出す


def test_redact_lines_keeps_env_names_and_refs():
    src = ("providers:\n"
           "  - name: nim\n"
           "    api_key_env: NVIDIA_API_KEY\n"
           "    api_key: nvapi-" + "x" * 40 + "\n"
           "    base_api_key: ${OPENAI_API_KEY}\n"
           "    max_tokens: 4096\n")
    out, n = secrets.redact_text(src, ".yaml")
    assert n == 1
    assert "api_key_env: NVIDIA_API_KEY" in out and "${OPENAI_API_KEY}" in out and "max_tokens: 4096" in out
    assert "nvapi-" not in out and secrets.MASK in out


def test_plugin_cache_json_excluded(home):
    plugins = home / ".claude/plugins"
    plugins.mkdir(parents=True)
    (plugins / "installed_plugins.json").write_text("{}")
    (plugins / "plugin-catalog-cache.json").write_text("{}")
    (plugins / "plugin-directory-cache-v2.json").write_text("{}")
    cfg_paths = [p.name for p in load_all()["claude-code"].resolve("plugins")]
    assert "installed_plugins.json" in cfg_paths
    assert not any("cache" in n for n in cfg_paths)


def test_coderouter_and_grok_toml_are_redacted(home):
    (home / ".coderouter").mkdir()
    (home / ".coderouter/providers.yaml").write_text("api_key: sk-" + "d" * 40 + "\n")
    (home / ".grok/config.toml").write_text('api_key = "xai-' + "e" * 40 + '"\n')
    profs = load_all()
    assert [p.name for p in profs["coderouter"].resolve("redact")] == ["providers.yaml"]
    assert profs["coderouter"].resolve("settings") == []
    assert "config.toml" in [p.name for p in profs["grok"].resolve("redact")]
    assert "config.toml" not in [p.name for p in profs["grok"].resolve("settings")]


def test_dry_run_without_destination(home):
    logs: list[str] = []
    assert runner.save(config.load(), dry_run=True, echo=logs.append) == []
    assert any("伏せて保存:" in m for m in logs)
    assert any("保存先が未設定" in m for m in logs)
    with pytest.raises(ResticError):
        runner.save(config.load())


def test_profiles_use_item_kinds():
    from relic_backup.profiles import ITEM_KEYS
    for prof in load_all().values():
        assert "config" not in prof.raw, prof.name   # 旧形式は残っていない
        assert set(prof.items()) <= set(ITEM_KEYS)
    cc = load_all()["claude-code"]
    assert cc.items() == ["instructions", "skills", "agents", "hooks", "plugins", "settings", "redact", "history"]


def test_legacy_config_key_is_read_as_settings(tmp_path, home):
    d = tmp_path / "cfg/profiles"
    d.mkdir(parents=True)
    (d / "mytool.toml").write_text('name = "mytool"\n[paths]\nconfig = ["~/.mytool/conf.yml"]\n')
    (home / ".mytool").mkdir()
    (home / ".mytool/conf.yml").write_text("a: 1\n")
    prof = load_all()["mytool"]
    assert prof.items() == ["settings"] and prof.installed()


def test_skip_items_are_not_saved(home, tmp_path):
    cfg = config.load()
    cfg["tools"] = {"claude-code": {"enabled": True, "config": True, "history": False, "skip": ["skills"]}}
    profs = __import__("relic_backup.profiles", fromlist=["all_profiles"]).all_profiles(cfg)
    act = runner.active_items(profs["claude-code"], runner.tool_selection(cfg, profs)["claude-code"])
    assert "skills" not in act and "history" not in act and "instructions" in act
    plan = runner.build_plan(cfg, lambda m: None)
    inc = [str(p) for p in plan.includes]
    assert any(p.endswith("/.claude/CLAUDE.md") for p in inc)
    assert not any("/.claude/skills" in p for p in inc)
    assert not any("/.claude/projects" in p for p in inc)
    assert config.validate(cfg) == []
    cfg["tools"]["claude-code"]["skip"] = ["nope"]
    assert any("skip" in e for e in config.validate(cfg))


def test_extra_paths(home, tmp_path):
    (home / "scripts/sub/node_modules").mkdir(parents=True)
    (home / "scripts/run.sh").write_text("echo hi\n")
    (home / "scripts/sub/node_modules/big.js").write_text("x" * 1000)
    (home / ".coderouter").mkdir()
    (home / ".coderouter/extra.yaml").write_text("api_key: sk-" + "f" * 40 + "\n")
    cfg = config.load()
    cfg["extra"] = [
        {"name": "scripts", "path": "~/scripts", "exclude": ["node_modules"], "enabled": True},
        {"name": "keys", "path": "~/.coderouter/extra.yaml", "redact": True, "enabled": True},
    ]
    assert config.validate(cfg) == []
    st = {s.name: s for s in scan_all(cfg)}
    assert st["scripts"].extra and st["scripts"].sizes["config"] == len("echo hi\n")   # node_modules は数えない
    assert st["keys"].files["redact"] == 1
    plan = runner.build_plan(cfg, lambda m: None)
    assert any(str(p).endswith("/scripts") for p in plan.includes)
    assert any(e.endswith("/scripts/**/node_modules") for e in plan.excludes)
    assert not any(e == "node_modules" for e in plan.excludes)   # 他のツールを巻き込まない
    red = [(str(a), n) for a, _, n in plan.redacted]
    assert any(a.endswith("/.coderouter/extra.yaml") and n == 1 for a, n in red)
    # 設定ファイルに書いて読み戻せる
    config.save(cfg)
    assert config.load()["extra"] == cfg["extra"]


def test_extra_paths_validation(home):
    cfg = config.load()
    (home / "dir").mkdir()
    cfg["extra"] = [
        {"name": "", "path": "~/x"},
        {"name": "home", "path": "~"},
        {"name": "root", "path": "/"},
        {"name": "rel", "path": "scripts"},
        {"name": "codex", "path": "~/y"},
        {"name": "dirred", "path": "~/dir", "redact": True},
        {"name": "dup", "path": "~/a"},
        {"name": "dup", "path": "~/b"},
    ]
    errs = " / ".join(config.validate(cfg))
    for word in ("名前がない", "ホームフォルダ全体", "/ か ~ から", "ツールの名前", "ファイルだけ", "重複"):
        assert word in errs, word


@pytest.mark.skipif(not HAS_RESTIC, reason="restic が必要")
def test_restore_extra_path(home, tmp_path):
    (home / "scripts").mkdir()
    (home / "scripts/run.sh").write_text("echo hi\n")
    repo = tmp_path / "repo"
    pw = tmp_path / "pw"
    pw.write_text("test-password")
    cfg = config.load()
    cfg["destinations"] = [{"name": "t", "type": "local", "repository": str(repo), "password": f"file:{pw}"}]
    cfg["extra"] = [{"name": "scripts", "path": "~/scripts", "enabled": True}]
    runner.init_dest(cfg, "t")
    assert all(r["ok"] for r in runner.save(cfg))
    out = tmp_path / "out"
    runner.restore(cfg, "scripts", out)
    assert (out / str(home).lstrip("/") / "scripts/run.sh").read_text() == "echo hi\n"


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={**__import__("os").environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def _make_repo(home):
    repo = home / "works/app"
    (repo / ".claude").mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "CLAUDE.md").write_text("# tracked\n")
    (repo / ".gitignore").write_text(".mcp.json\n")
    _git(repo, "add", "CLAUDE.md", ".gitignore")
    _git(repo, "commit", "-q", "-m", "init")
    (repo / "CLAUDE.local.md").write_text("# local only\n")
    (repo / ".mcp.json").write_text(json.dumps({"mcpServers": {"x": {"env": {"API_KEY": "sk-" + "g" * 40}}}}))
    (repo / ".claude/settings.local.json").write_text('{"permissions":{"allow":["Bash(ls)"]}}')
    # node_modules の中のリポジトリは探さない
    nm = home / "works/web/node_modules/dep"
    nm.mkdir(parents=True)
    _git(nm, "init", "-q")
    (nm / "CLAUDE.local.md").write_text("x")
    return repo


def test_project_files_only_untracked(home):
    from relic_backup import discover
    repo = _make_repo(home)
    cfg = config.load()
    cfg["projects"] = {"roots": ["~/works"], "max_depth": 4}
    assert config.validate(cfg) == []
    found = discover.project_files(cfg, fresh=True)
    flat = {Path(p).relative_to(repo).as_posix() for ps in found.values() for p in ps if p.startswith(str(repo))}
    assert flat == {"CLAUDE.local.md", ".mcp.json", ".claude/settings.local.json"}   # Git に入っている CLAUDE.md は対象外
    assert all("node_modules" not in p for ps in found.values() for p in ps)
    assert {Path(p).name for p in found["redact"]} == {".mcp.json", "settings.local.json"}
    plan = runner.build_plan(cfg, lambda m: None)
    assert "projects" in plan.tools
    assert any(str(a).endswith("/.mcp.json") and n == 1 for a, _, n in plan.redacted)
    assert any(str(p).endswith("/CLAUDE.local.md") for p in plan.includes)
    cfg["projects"] = {"roots": ["works", "/"], "max_depth": 20}
    errs = " / ".join(config.validate(cfg))
    assert "/ か ~ から" in errs and "/ は指定できない" in errs and "深さ" in errs


def test_referenced_scripts(home):
    from relic_backup import discover
    (home / "bin").mkdir()
    (home / "bin/status.sh").write_text("#!/bin/sh\necho hi\n")
    (home / ".claude/hooks").mkdir(parents=True, exist_ok=True)
    (home / ".claude/hooks/pre.sh").write_text("#!/bin/sh\n")
    (home / ".claude/settings.json").write_text(json.dumps({
        "statusLine": {"type": "command", "command": "bash ~/bin/status.sh --short"},
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "$HOME/.claude/hooks/pre.sh"},
            {"type": "command", "command": "/usr/bin/true"}]}]},
    }))
    refs = discover.referenced_scripts("claude-code")
    assert str(home / "bin/status.sh") in refs and "/usr/bin/true" not in refs
    prof = __import__("relic_backup.profiles", fromlist=["all_profiles"]).all_profiles({})["claude-code"]
    hooks = [str(p) for p in prof.resolve("hooks")]
    assert str(home / "bin/status.sh") in hooks
    assert hooks.count(str(home / ".claude/hooks")) == 1 and str(home / ".claude/hooks/pre.sh") not in hooks


def test_inventory(home, monkeypatch):
    from relic_backup import discover
    monkeypatch.setattr(discover, "INVENTORY_COMMANDS", [("echo", ["echo", "pkg 1.0"]), ("missing", ["no-such-cmd-xyz"])])
    text = discover.inventory_text()
    assert "## echo\npkg 1.0" in text and "missing" not in text
    cfg = config.load()
    plan = runner.build_plan(cfg, lambda m: None)
    assert any(str(p).endswith("inventory.txt") for p in plan.includes)
    cfg["inventory"] = {"enabled": False}
    plan = runner.build_plan(cfg, lambda m: None)
    assert not any(str(p).endswith("inventory.txt") for p in plan.includes)


@pytest.mark.skipif(not HAS_RESTIC, reason="restic が必要")
def test_restore_projects_and_inventory(home, tmp_path, monkeypatch):
    from relic_backup import discover
    monkeypatch.setattr(discover, "INVENTORY_COMMANDS", [("echo", ["echo", "pkg 1.0"])])
    repo = _make_repo(home)
    pw = tmp_path / "pw"
    pw.write_text("test-password")
    cfg = config.load()
    cfg["destinations"] = [{"name": "t", "type": "local", "repository": str(tmp_path / "repo"), "password": f"file:{pw}"}]
    cfg["projects"] = {"roots": ["~/works"], "max_depth": 4}
    runner.init_dest(cfg, "t")
    assert all(r["ok"] for r in runner.save(cfg))
    out = tmp_path / "out"
    runner.restore(cfg, "projects", out)
    got = out / str(repo).lstrip("/")
    assert (got / "CLAUDE.local.md").read_text() == "# local only\n"
    assert not (got / "CLAUDE.md").exists()          # Git に入っているものは保存していない
    red = list(out.rglob(".mcp.json"))
    assert red and "sk-" not in red[0].read_text()   # キーを伏せたコピー
    out2 = tmp_path / "out2"
    runner.restore(cfg, "inventory", out2)
    assert "pkg 1.0" in next(out2.rglob("inventory.txt")).read_text()


def test_referenced_scripts_skip_apps_binaries_and_data(home):
    from relic_backup import discover
    app = home / "Apps/iTerm.app/Contents/Resources/utilities"
    app.mkdir(parents=True)
    (app / "cc-status").write_text("#!/bin/sh\necho status\n")
    (home / ".config/iterm2").mkdir(parents=True)
    (home / ".config/iterm2/cc-status").symlink_to(app / "cc-status")         # アプリの中を指すリンク → 入れない
    (home / "dotfiles").mkdir()
    (home / "dotfiles/notify.py").write_text("print('done')\n")
    (home / "bin").mkdir()
    (home / "bin/notify").symlink_to(home / "dotfiles/notify.py")             # 自作スクリプトへのリンク → 実体を入れる
    (home / "bin/tool").write_bytes(b"\xcf\xfa\xed\xfe" + b"\0" * 64)          # バイナリ → 入れない
    (home / ".agentdeck").mkdir()
    (home / ".agentdeck/daemon.json").write_text('{"port": 9120}')            # データ → 入れない
    (home / ".claude/settings.json").write_text(json.dumps({
        "statusLine": {"type": "command", "command": str(home / ".config/iterm2/cc-status")},
        "hooks": {"Stop": [{"hooks": [
            {"type": "command", "command": "~/bin/notify --done"},
            {"type": "command", "command": "~/bin/tool"},
            {"type": "command", "command": 'for F in "$HOME/.agentdeck/daemon.json"; do cat "$F"; done'}]}]},
    }))
    (home / ".codex").mkdir(exist_ok=True)
    big = home / ".codex/computer-use/Codex Computer Use.app/Contents/MacOS"
    big.mkdir(parents=True)
    (big / "Client").write_bytes(b"\0" * 2048)
    (home / ".codex/config.toml").write_text(f'notify = ["{big / "Client"}", "turn-ended"]\n')
    assert discover.referenced_scripts("claude-code") == [str((home / "dotfiles/notify.py").resolve())]
    assert discover.referenced_scripts("codex") == []


def test_scan_shows_dash_when_not_found(home, capsys):
    from relic_backup import cli
    (home / ".config/crush").mkdir(parents=True)
    (home / ".config/crush/crush.json").write_text("{}")     # 履歴（crush.db）は無い
    assert cli.main(["scan"]) == 0
    row = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("Crush"))
    assert "0 B" not in row and row.split()[2:4] == ["-", "-"]


def test_secret_scan_kinds_and_dummies(home, tmp_path):
    from relic_backup.secrets import is_dummy, scan_text_kinds
    real_aws = "AKIA" + "Q7XK2M9PZT4WN8RB"
    text = "\n".join([
        "aws_access_key_id = AKIAABCDEFGHIJKLMNOP",      # 連番のダミー
        "example: AKIAIOSFODNN7EXAMPLE",                # AWS ドキュメントの例
        "token = sk-ant-" + "x" * 30,                   # 同じ文字の繰り返し
        "key = sk-proj-YOUR_API_KEY_HERE_0000000000",   # 置き換え用の例
        "real = " + real_aws,
        "gh = ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7",
    ])
    kinds = scan_text_kinds(text)
    assert kinds == {"AWS アクセスキー ID": 1, "GitHub": 1}
    assert is_dummy("AKIAABCDEFGHIJKLMNOP") and not is_dummy(real_aws)
    # 保存時の警告に種類が出る
    (home / ".claude/projects/p").mkdir(parents=True)
    (home / ".claude/projects/p/s.jsonl").write_text(text)
    logs: list[str] = []
    plan = runner.build_plan(config.load(), logs.append)
    hit = [h for h in plan.secret_hits if h[0].name == "s.jsonl"]
    assert hit and hit[0][1] == 2 and hit[0][2]["GitHub"] == 1
    assert any("（GitHub 1、AWS アクセスキー ID 1）" in m for m in logs)


@pytest.mark.skipif(not HAS_RESTIC, reason="restic が必要")
def test_dry_run_does_not_save_or_record(home, tmp_path):
    (home / ".claude").mkdir(exist_ok=True)
    (home / ".claude/CLAUDE.md").write_text("# rules\n")
    pw = tmp_path / "pw"
    pw.write_text("test-password")
    cfg = config.load()
    cfg["destinations"] = [{"name": "t", "type": "local", "repository": str(tmp_path / "repo"), "password": f"file:{pw}"}]
    runner.init_dest(cfg, "t")
    assert all(r["ok"] for r in runner.save(cfg))
    before = runner.last_run()
    logs: list[str] = []
    res = runner.save(cfg, dry_run=True, echo=logs.append)
    assert res and res[0]["ok"] and res[0]["dry_run"] and res[0]["snapshot"] == ""
    assert any("確認だけ（保存しない）" in m for m in logs)
    assert not any("snapshot=" in m for m in logs)
    from relic_backup.restic import Repo
    assert len(Repo(cfg["destinations"][0]).snapshots()) == 1      # 増えていない
    assert runner.last_run() == before                              # 前回の記録も変えない


def test_local_repository_expands_tilde(home, tmp_path, monkeypatch):
    from relic_backup.restic import Repo, repo_location
    h = Path(os.environ["HOME"])
    assert repo_location({"type": "local", "repository": "~/nas/mac"}) == str(h / "nas/mac")
    assert repo_location({"type": "local", "repository": "local:~/nas/mac"}) == "local:" + str(h / "nas/mac")
    # ローカル以外はそのまま
    s3 = "s3:https://example.com/bucket/~x"
    assert repo_location({"type": "s3", "repository": s3}) == s3
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/" + name)
    pw = tmp_path / "pw"
    pw.write_text("secret")
    env = Repo({"name": "nas", "type": "local", "repository": "~/nas/mac", "password": f"file:{pw}"}).env()
    assert env["RESTIC_REPOSITORY"] == str(h / "nas/mac")


@pytest.mark.skipif(not HAS_RESTIC, reason="restic がない")
def test_save_to_tilde_repository_writes_under_home(home, tmp_path, monkeypatch):
    cfg = config.load()
    d = _setup_dest(tmp_path)
    h = Path(os.environ["HOME"])
    (h / "nas").mkdir()
    d["repository"] = "~/nas/mac"
    cfg["destinations"] = [d]
    monkeypatch.chdir(tmp_path)
    runner.init_dest(cfg, "nas")
    res = runner.save(cfg)
    assert res[0]["ok"], res
    assert (h / "nas/mac/config").exists()
    assert not (tmp_path / "~").exists()
