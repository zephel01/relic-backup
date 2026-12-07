"""定期実行の登録。Linux は systemd のユーザータイマー、macOS は launchd。"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from . import paths as P

LABEL = "com.relic-backup.save"


def relic_cmd() -> list[str]:
    exe = shutil.which("relic")
    return [exe, "save"] if exe else [sys.executable, "-m", "relic_backup", "save"]


def systemd_units(time_hhmm: str) -> dict[str, str]:
    cmd = " ".join(relic_cmd())
    service = f"""[Unit]
Description=relic-backup: AI ツールの設定と履歴をバックアップ
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart={cmd}
Nice=10
IOSchedulingClass=idle
"""
    timer = f"""[Unit]
Description=relic-backup を毎日実行

[Timer]
OnCalendar=*-*-* {time_hhmm}:00
RandomizedDelaySec=15min
Persistent=true

[Install]
WantedBy=timers.target
"""
    return {"relic-save.service": service, "relic-save.timer": timer}


def launchd_plist(time_hhmm: str) -> str:
    h, m = (int(x) for x in time_hhmm.split(":"))
    args = "".join(f"\n    <string>{a}</string>" for a in relic_cmd())
    log = P.state_dir() / "launchd.log"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>{args}
  </array>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>{h}</integer>
    <key>Minute</key><integer>{m}</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>{log}</string>
  <key>StandardErrorPath</key>
  <string>{log}</string>
  <key>LowPriorityIO</key>
  <true/>
</dict>
</plist>
"""


def _systemd_dir() -> Path:
    return P.home() / ".config" / "systemd" / "user"


def _launchd_path() -> Path:
    return P.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def install(time_hhmm: str, apply: bool = True) -> list[str]:
    """ファイルを書き、apply=True なら有効化する。書いたファイルとメッセージを返す。"""
    msgs: list[str] = []
    if P.is_macos():
        p = _launchd_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(launchd_plist(time_hhmm), encoding="utf-8")
        msgs.append(f"書いた: {p}")
        if apply:
            subprocess.run(["launchctl", "unload", str(p)], capture_output=True)
            r = subprocess.run(["launchctl", "load", str(p)], capture_output=True, text=True)
            msgs.append("launchd に登録した" if r.returncode == 0 else f"launchctl load が失敗: {r.stderr.strip()}")
    else:
        d = _systemd_dir()
        d.mkdir(parents=True, exist_ok=True)
        for name, body in systemd_units(time_hhmm).items():
            (d / name).write_text(body, encoding="utf-8")
            msgs.append(f"書いた: {d / name}")
        if apply:
            for args in (["daemon-reload"], ["enable", "--now", "relic-save.timer"]):
                r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)
                if r.returncode != 0:
                    msgs.append(f"systemctl --user {' '.join(args)} が失敗: {r.stderr.strip()}")
            msgs.append("ログアウト中も動かすには: sudo loginctl enable-linger $USER")
    msgs.append("注意: 定期実行では op signin できないので、パスワードは file:… か 1Password のサービスアカウントを使う")
    return msgs


def uninstall() -> list[str]:
    msgs = []
    if P.is_macos():
        p = _launchd_path()
        if p.exists():
            subprocess.run(["launchctl", "unload", str(p)], capture_output=True)
            p.unlink()
            msgs.append(f"消した: {p}")
    else:
        subprocess.run(["systemctl", "--user", "disable", "--now", "relic-save.timer"], capture_output=True)
        for name in ("relic-save.timer", "relic-save.service"):
            f = _systemd_dir() / name
            if f.exists():
                f.unlink()
                msgs.append(f"消した: {f}")
    return msgs or ["登録されていない"]


def status() -> str:
    if P.is_macos():
        return "登録済み" if _launchd_path().exists() else "未登録"
    return "登録済み" if (_systemd_dir() / "relic-save.timer").exists() else "未登録"
