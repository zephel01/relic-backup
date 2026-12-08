# Cloudflare R2 を保存先にする

relic-backup の保存先に Cloudflare R2 を使う手順。Cloudflare の画面でバケットとトークンを作り、relic に設定して、保存と取り出しのテストまで行う。

- 確認した環境：relic-backup v0.1.4〜、macOS、2026-12-08（保存・`relic check`・取り出しまで成功）
- 保存先の書き方の全体は [バックアップガイド](guide.md#cloudflare-r2)

## 目次

1. [料金の目安](#1-料金の目安)
2. [バケットを作る](#2-バケットを作る)
3. [トークンを作る](#3-トークンを作る)
4. [キーとパスワードを置く](#4-キーとパスワードを置く)
5. [relic に保存先を足す](#5-relic-に保存先を足す)
6. [テストする](#6-テストする)
7. [運用の注意](#7-運用の注意)
8. [困ったとき](#8-困ったとき)

---

## 1. 料金の目安

R2 には毎月の無料枠がある（ストレージ 10GB、Class A の操作 100 万回、Class B の操作 1,000 万回。取り出しの転送料はかからない）。無料枠は **Standard** のストレージクラスだけに付く。

AI ツールの設定と履歴は、多くの場合 1GB に届かない（筆者の Mac は履歴込みで約 0.5GB）。毎日保存しても、送るのは差分だけなので、無料枠に収まることが多い。料金の最新の条件は Cloudflare の [R2 の料金ページ](https://developers.cloudflare.com/r2/pricing/) で確かめる。

## 2. バケットを作る

ダッシュボードの **R2 オブジェクトストレージ** → **バケットを作成**。

| 項目 | 設定 |
|---|---|
| バケット名 | `relic-backup` など（小文字・数字・ハイフン、3〜63 文字。あとから変えられない） |
| 位置情報 | **自動**。「管轄を指定する」は選ばない（選ぶと接続先のアドレスが変わる） |
| デフォルトのストレージクラス | **Standard**（「アクセス頻度の低いもの」は無料枠の対象外で、取り出しに料金がかかる。restic は確認のたびに読む） |

作ったバケットは、パブリックアクセスが **無効** のままにする（中身は restic で暗号化されるが、公開する理由がない）。

## 3. トークンを作る

R2 オブジェクトストレージの概要ページ → 右側の **アカウント詳細** → **API トークンを管理** → **Account API トークンを作成する**。

> Cloudflare 全体の「アカウントの API トークン」（Edit zone DNS などのテンプレートが並ぶ画面）からではなく、R2 の画面から作る。R2 の画面から作ると、S3 互換のキー（アクセスキー ID とシークレットアクセスキー）がそのまま表示される。

| 項目 | 設定 |
|---|---|
| トークン名 | マシンごとに分ける（`relic-mac`、`relic-evox2` など）。漏れたときに 1 台分だけ取り消せる |
| アクセス許可 | **オブジェクト読み取りと書き込み**（「管理者読み取りと書き込み」は付けない。バケットの作成や削除までできてしまう） |
| バケットの指定 | **特定のバケットにのみ適用** → `relic-backup` |
| TTL | 1 年など。期限が来ると夜間の保存が失敗するので、更新日を 1Password などのリマインダーに入れる |
| クライアント IP アドレス フィルタリング | 空欄（自宅の IP が変わると保存が失敗するため） |

作成すると、**アクセスキー ID**、**シークレットアクセスキー**、**エンドポイント**（`https://<アカウント ID>.r2.cloudflarestorage.com`）が表示される。シークレットはこの画面でしか見られないので、すぐにパスワード管理ツールに保存する。チャットや issue に貼らない。

## 4. キーとパスワードを置く

設定ファイルには値を書かず、ファイルから読む（定期実行でも読めるように `file:` を使う。`op://` は 1Password にサインインしていないと読めない）。

```bash
mkdir -p ~/.config/relic && chmod 700 ~/.config/relic
# 入力が画面にもシェルの履歴にも残らない（zsh の書き方。bash は read -rsp "Access Key ID: " v）
read -rs "?Access Key ID: " v && print -r -- "$v" > ~/.config/relic/r2-id; echo
read -rs "?Secret Access Key: " v && print -r -- "$v" > ~/.config/relic/r2-secret; echo
unset v
# restic のパスワード（新しく作る場合）
openssl rand -base64 32 > ~/.config/relic/password
chmod 600 ~/.config/relic/{r2-id,r2-secret,password}
cat ~/.config/relic/password    # パスワード管理ツールに保存する。失くすとバックアップを戻せない
```

## 5. relic に保存先を足す

`~/.config/relic/config.toml` に足す（Web 画面 `relic ui` の「保存先」→「＋ S3 互換（R2 など）」でも同じ内容を入れられる）。

```toml
[[destinations]]
name = "r2"
type = "s3"
repository = "s3:https://<アカウント ID>.r2.cloudflarestorage.com/relic-backup/<マシン名>"
password = "file:~/.config/relic/password"
env = { AWS_ACCESS_KEY_ID = "file:~/.config/relic/r2-id", AWS_SECRET_ACCESS_KEY = "file:~/.config/relic/r2-secret", AWS_DEFAULT_REGION = "auto" }
enabled = true
```

- `repository` は、3 章のエンドポイントの前に `s3:` を付け、後ろに `/<バケット名>/<マシン名>` を付けたもの。
- マシンごとに `<マシン名>`（`mac`、`evox2` など）を分ける。
- R2 のリージョンは `auto`。

## 6. テストする

```bash
relic init --dest r2                    # 「リポジトリを用意した」と出れば接続できている
time relic save --dest r2               # 1 回目（全部送る）
time relic save --dest r2               # 2 回目（差分だけ。新規 0 になるはず）
relic snapshots --dest r2
relic check --dest r2                   # 整合性の確認と、ランダムなファイルの取り出しテスト
relic restore codex --target ~/restore-test --dest r2
diff -r ~/restore-test$HOME/.codex/skills ~/.codex/skills && echo "一致"
rm -rf ~/restore-test
```

筆者の Mac（2026-12-08、14 ツール）での結果：

| 手順 | 結果 |
|---|---|
| `relic init` | 成功 |
| 1 回目の `relic save` | 約 33 秒、新規 25,392 ファイル |
| 2 回目の `relic save` | 約 26 秒、新規 0・変更 16（時間の多くはツール一覧の取得とファイルの走査） |
| `relic check` | OK（取り出しテスト 10 件一致） |
| `relic restore` | 取り出したファイルが元と一致 |

Ubuntu Server 26.04（2026-12-09、Claude Code のみ、NAS と同時に保存）でも、1 回目 約 16 秒・2 回目 約 12 秒で、`relic check` と取り出しの照合が通った。systemd のタイマーからの実行も成功した。

**削除の権限の確認**（任意）：relic は保存のたびに古い世代を整理する（`restic forget --prune`）。トークンの説明は「読み取り、書き込み、一覧表示」なので、削除まで通るかを一度確かめておくと安心。

```bash
export RESTIC_REPOSITORY="s3:https://<アカウント ID>.r2.cloudflarestorage.com/relic-backup/<マシン名>"
export RESTIC_PASSWORD_FILE=~/.config/relic/password AWS_DEFAULT_REGION=auto
export AWS_ACCESS_KEY_ID=$(cat ~/.config/relic/r2-id) AWS_SECRET_ACCESS_KEY=$(cat ~/.config/relic/r2-secret)
restic forget <2 回目のスナップショット ID> --prune     # 403 なら削除の権限が足りない
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY RESTIC_REPOSITORY RESTIC_PASSWORD_FILE
```

テストが通ったら、毎日の実行にする：`relic schedule install`

## 7. 運用の注意

- **トークンの期限**：期限が来ると、夜間の保存が失敗するだけで目立たない。更新日をリマインダーに入れ、ときどき Web 画面の「ログ」を見る。
- **使用量**：R2 の概要ページの「使用量」で、ストレージと操作の回数を確かめられる。心配なら「予算アラートを追加」で通知を付ける。
- **消されないようにするには**：トークンから削除の権限を外すと relic の保存が失敗する。乗っ取られても消されないようにしたい場合は、R2 側のバケットロックなど、保存先の側で守る。
- **パスワード**：restic のパスワードを失くすと戻せない。パスワード管理ツールと、紙の緊急用キットで持っておく。
- **ほかのトークンの見直し**：同じ画面に、昔作った「すべてのバケット・管理者読み取りと書き込み」のトークンが残っていれば、使っていないものは削除しておく。

## 8. 困ったとき

| 表示 | 原因 | 対処 |
|---|---|---|
| `403`、`SignatureDoesNotMatch`、`InvalidAccessKeyId` | キーの写し間違い（前後の空白も含む）、トークンの対象が別のバケット | `r2-id`・`r2-secret` を作り直す。トークンの「適用先」を確かめる |
| `no such host` | アカウント ID の間違い、管轄付きのバケット | エンドポイントを R2 の画面からコピーし直す |
| `NoSuchBucket` | バケット名の間違い | `repository` のバケット名を確かめる |
| 保存は進むが最後に失敗する | 削除の権限がない（`forget --prune`） | 6 章の削除の確認を行い、トークンを作り直す |
| `リポジトリが初期化されていない` | 新しい保存先 | `relic init --dest r2` |
