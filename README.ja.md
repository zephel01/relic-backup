<p align="center">
  <img src="docs/assets/banner.svg" alt="relic-backup — Back up the settings and history of AI coding tools" width="100%">
</p>

<p align="center">
  <a href="https://github.com/zephel01/relic-backup/actions/workflows/ci.yml"><img src="https://github.com/zephel01/relic-backup/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/zephel01/relic-backup/releases"><img src="https://img.shields.io/github/v/release/zephel01/relic-backup?include_prereleases&sort=semver&color=fbbf24" alt="Release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/backend-restic-22d3ee" alt="restic">
  <img src="https://img.shields.io/badge/secrets-redacted-a78bfa" alt="Secrets redacted">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-fbbf24" alt="MIT License"></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <b>日本語</b>
</p>

---

**relic-backup** は、AI コーディングツール（Claude Code・Codex・Grok・Gemini CLI など）の**設定と会話の履歴**を、[restic](https://restic.net/) で暗号化してバックアップするツール。コマンドは `relic`。

開発機のディスクが壊れたとき、コードは GitHub に残っていても、エージェントへの指示（CLAUDE.md・スキル）、MCP やルーターの設定、セッションの履歴はホームディレクトリにしかない。relic はそれだけを拾って、NAS・外付け HDD・クラウドに残す。

> [!IMPORTANT]
> restic のパスワードを失くすと復元できません。パスワード管理ツールに控え、緊急用キットは紙で持っておいてください。

## 目次

- [特長](#特長)
- [しくみ](#しくみ)
- [入れ方](#入れ方)
- [使い方](#使い方)
- [画面](#画面)
- [対応しているツール](#対応しているツール)
- [注意](#注意)
- [ドキュメント](#ドキュメント)
- [開発](#開発)
- [ライセンス](#ライセンス)

## 特長

- **入っているツールを自動で見つける**：ツールごとに「設定」と「履歴」を選べ、さらに中身の種類（指示ファイル・スキル・エージェント・フック・プラグイン・その他の設定・キーを含む設定・履歴）ごとに外せる
- **プロジェクトの AI ファイル**：指定したフォルダの下の Git リポジトリから、Git に入っていない `CLAUDE.local.md`・`.claude/settings.local.json`・gitignore した `.mcp.json` などを集める
- **参照スクリプトとツール一覧**：Claude Code の statusLine・hooks、Codex の notify が呼ぶスクリプトを自動で対象にする。brew・npm・uv などで入れたツールの一覧も保存する
- **追加のパス**：ツールの定義にないファイルやフォルダ（自作スクリプト、定義のない AI ツールの設定など）を足せる。除外パターンも書ける
- **認証情報は保存しない**：`.credentials.json`・`auth.json`・OAuth のトークンなどは、選択に関係なく除外する
- **キーを伏せて保存**：API キーが混ざる設定ファイル（`~/.claude.json`、Grok の `user-settings.json` など）は、キーを `***REDACTED-BY-RELIC***` に置き換えたコピーを保存する。`max_tokens` のような数値や、`$ENV` / `op://` の参照は残す
- **残った秘密を警告**：保存するファイルの中に API キーらしい値が残っていれば、件数とファイル名だけを知らせる（値は表示しない）
- **保存先は複数**：ローカルのフォルダ・NAS・外付け HDD、S3 互換（Cloudflare R2 など）、Backblaze B2、SFTP。同じ内容を全部に送る
- **パスワードと鍵は参照で書く**：`op://`（1Password CLI）、`file:`、`env:`。設定ファイルに値を書かない
- **保存先が見えないときは止まる**：目印ファイルを置いておけば、NAS のマウント失敗に気づかずローカルに書く事故を防ぐ
- **取り出しは別のフォルダへ**：元の場所は上書きしない
- **設定画面が2つ**：Web（127.0.0.1 だけで待ち受け、起動ごとのトークン付き）と、ターミナル（TUI）。どちらも同じ設定ファイルを編集する
- **定期実行**：Linux は systemd のユーザータイマー、macOS は launchd
- **依存が少ない**：本体は Python の標準ライブラリと restic だけ。TUI を使うときだけ textual が要る

## しくみ

```mermaid
flowchart LR
    A["~/.claude, ~/.codex, ~/.grok, …"] -->|"relic scan"| B{"ツールを選ぶ<br/>設定 / 履歴"}
    B -->|"relic save"| C["作業用コピー<br/>認証情報は除外<br/>キーを伏せる<br/>秘密の検査"]
    C -->|"restic backup"| D["NAS / ローカル"]
    C -->|"restic backup"| E["S3 / R2 / B2 / SFTP"]
    D -->|"relic check"| F["整合性 + ランダム<br/>取り出しテスト"]
    E -->|"relic restore"| G["別のフォルダ"]
```

## 入れ方

```bash
# restic（必須）
sudo apt install restic        # Ubuntu
brew install restic            # macOS

# relic 本体（TUI も使うなら [tui] を付ける）
uv tool install "relic-backup[tui] @ git+https://github.com/zephel01/relic-backup@v0.1.7"
# または: pipx install "relic-backup[tui] @ git+https://github.com/zephel01/relic-backup@v0.1.7"

relic --version
```

タグを指定して入れた場合、`uv tool upgrade` では新しい版にならない。新しい版が出たら、同じコマンドのタグを変えて `uv tool install --force` で入れ直す。

## 使い方

```bash
relic scan -v          # 入っているツールと、対象になるパス・サイズ
relic ui               # Web の設定画面（ブラウザが開く）
relic tui              # ターミナルの設定画面
relic init             # 保存先の restic リポジトリを作る
relic save             # バックアップ（--dry-run で対象だけ確認）
relic check            # 整合性の確認と、ランダムに選んだファイルの取り出しテスト
relic snapshots        # スナップショットの一覧
relic restore codex --target ~/restore-codex   # ツール1つ分を別のフォルダに取り出す
relic schedule install # 定期実行を登録（Web / TUI で「毎日実行する」を保存しても登録される）
```

### 最初の設定（例：NAS と Cloudflare R2）

1. `relic ui` を開き、「保存先」で「＋ フォルダ・NAS・外付け HDD」と「＋ S3 互換」を追加する
2. パスワードは `op://Private/relic-backup/password` のように 1Password の参照で書く（`file:~/.config/relic/password` でもよい）
3. NAS には目印ファイルを作っておく：`touch /mnt/nas-backup/.relic-target`
4. 「設定を保存」→ 各保存先の「初期化」→「今すぐ保存」

設定ファイルは `~/.config/relic/config.toml`（手で編集してもよい）：

```toml
[schedule]
enabled = true
time = "03:45"

[tools.claude-code]
enabled = true
config = true
history = true
skip = ["plugins"]          # 外す中身の種類（任意）

[projects]                  # Git に入っていない AI 用ファイルを探す場所（任意）
roots = ["~/works"]

[[extra]]                   # 追加のパス（任意）
name = "scripts"
path = "~/scripts"
exclude = ["node_modules", "*.log"]
enabled = true

[[destinations]]
name = "nas"
type = "local"
repository = "/mnt/nas-backup/relic"
password = "op://Private/relic-backup/password"
marker = "/mnt/nas-backup/.relic-target"
enabled = true

[[destinations]]
name = "r2"
type = "s3"
repository = "s3:https://<account>.r2.cloudflarestorage.com/<bucket>/relic"
password = "op://Private/relic-backup/password"
env = { AWS_ACCESS_KEY_ID = "op://Private/R2 relic/access-key-id", AWS_SECRET_ACCESS_KEY = "op://Private/R2 relic/secret-access-key" }
enabled = true
```

### 別のマシンの設定画面を開く

Web の画面は 127.0.0.1 だけで待ち受ける。サーバーで動かしている場合は SSH トンネルを使う：

```bash
ssh -L 8765:127.0.0.1:8765 <サーバー>   # 手元で
relic ui --no-browser                    # サーバーで。表示された URL を手元のブラウザで開く
```

または、SSH のまま `relic tui` を使う。

## 画面

<p align="center">
  <img src="docs/img/web-tools.png" alt="Web の設定画面（ツール）" width="100%">
</p>

<p align="center">
  <img src="docs/img/web-destinations.png" alt="Web の設定画面（保存先）" width="49%">
  <img src="docs/img/tui-tools.png" alt="ターミナルの設定画面" width="49%">
</p>

## 対応しているツール

| ツール | 設定 | 履歴 | 備考 |
|---|---|---|---|
| Claude Code | settings.json、CLAUDE.md、agents、commands、skills、hooks | projects（セッション）、history.jsonl | `~/.claude.json` はキーを伏せて保存 |
| Claude Desktop | MCP の設定 | ― | 会話はサーバー側 |
| Codex CLI | config.toml、AGENTS.md、prompts、skills | sessions、history.jsonl | `CODEX_HOME` に対応 |
| Grok（Grok Build / grok-cli） | settings、skills、plugins | sessions | `GROK_HOME` に対応。user-settings.json と config.toml はキーを伏せる |
| Gemini CLI | GEMINI.md、commands、extensions | tmp（チャット） | settings.json はキーを伏せる |
| opencode | opencode.json、agent、command、plugin | opencode.db、storage | |
| claude-code-router（CCR） | plugins | ― | config.json はキーを伏せる |
| Aider | model settings | ― | `.aider.conf.yml` はキーを伏せる。履歴は各プロジェクト側 |
| Ollama | ― | CLI の入力履歴 | モデル本体は対象外 |
| CodeRouter | plugins | ― | `~/.coderouter/` の YAML・TOML・JSON はすべてキーを伏せる |
| Qwen Code・Kimi・Crush・Cursor・Cline・LM Studio | 〃 | 〃 | 場所は macOS で確認済み。`relic scan -v` で確かめて、違っていれば下の方法で直す |

ツールの定義は `src/relic_backup/profiles/*.toml`。`~/.config/relic/profiles/` に同じ名前の TOML を置くと上書きできる。

## 注意

- **動作を確認した環境**：macOS（Apple Silicon）と Ubuntu Server 26.04。保存先は NAS（TrueNAS、NFS）と Cloudflare R2。保存・`relic check`・取り出し・定期実行（launchd / systemd）まで確認（2026-12-08〜09）
- **定期実行では 1Password にサインインできない**。定期実行で使う保存先のパスワードは `file:`（権限 600）か、1Password のサービスアカウントで渡す
- **クラウドの鍵はバケット専用にする**：削除の権限は必要（保存のたびに古い世代を消すため）。乗っ取られても消されないようにするには、保存先の側で守る（NAS のスナップショット、S3 のバージョニング、R2 のバケットロック）
- **伏せたコピーは、そのまま戻すとキーが無い**：取り出したあと、キーだけ入れ直す
- 履歴には会話の中身がそのまま入る。保存先は自分だけが読める場所にする（restic のリポジトリは暗号化される）

## ドキュメント

| | 日本語 | English |
|---|---|---|
| バックアップガイド（保存先・鍵・定期実行・取り出し・困ったとき） | [guide.md](docs/ja/guide.md) | [guide.md](docs/en/guide.md) |
| Cloudflare R2 を保存先にする（バケット・トークンの作り方、テスト結果） | [cloudflare-r2.md](docs/ja/cloudflare-r2.md) | [cloudflare-r2.md](docs/en/cloudflare-r2.md) |

## 開発

```bash
pip install pytest ruff "textual>=0.80"
ruff check src tests
pytest -q          # restic が入っていれば、実際のバックアップと取り出しまでテストする
```

変更履歴: [CHANGELOG.md](CHANGELOG.md)

## ライセンス

[MIT](LICENSE)
