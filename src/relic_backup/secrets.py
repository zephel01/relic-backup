"""秘密情報の扱い：除外するファイル名、キーを伏せたコピー、中身の検査。"""

from __future__ import annotations

import json
import re
from pathlib import Path

# ツールの定義に関係なく、絶対にバックアップしないファイル（restic の除外パターン）
SECRET_GLOBS = [
    "**/.credentials.json", "**/auth.json", "**/mcp-auth.json", "**/oauth_creds.json",
    "**/mcp-oauth-tokens.json", "**/google_accounts.json", "**/.env", "**/.env.*", "**/*.pem", "**/*.key",
    "**/id_rsa", "**/id_ecdsa", "**/id_ed25519", "**/*_ed25519", "**/credentials", "**/credentials.json",
    "**/token.json", "**/.netrc",
]

# キーの名前で判断する（値が文字列のときだけ伏せる。max_tokens のような数値は残る）
SECRET_KEY_RE = re.compile(
    r"(?i)(api[_-]?key|apikey|secret|password|passwd|passphrase|authorization|bearer|access[_-]?token|"
    r"refresh[_-]?token|id[_-]?token|auth[_-]?token|bot[_-]?token|session[_-]?token|private[_-]?key|"
    r"access[_-]?key|client[_-]?secret|^token$|_token$|-token$)"
)

# 値の形で判断する（キーの名前に関係なく伏せる・検出する）
# 値の形で見つける秘密（種類の名前, パターン）
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Anthropic", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI 系", re.compile(r"\bsk-(?:proj-|or-v1-)?[A-Za-z0-9_\-]{20,}")),
    ("xAI", re.compile(r"\bxai-[A-Za-z0-9]{20,}")),
    ("Google API", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}")),
    ("GitHub", re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("Hugging Face", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("NVIDIA", re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}")),
    ("Groq", re.compile(r"\bgsk_[A-Za-z0-9]{20,}")),
    ("AWS アクセスキー ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("Tailscale", re.compile(r"\btskey-[A-Za-z0-9\-]{20,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("秘密鍵", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
SECRET_VALUE_RES = [r for _, r in SECRET_PATTERNS]

# ドキュメントやテストでよく使われる、本物ではないキー（検査の件数に数えない）
KNOWN_DUMMIES = {
    "AKIAIOSFODNN7EXAMPLE",          # AWS のドキュメントの例
    "AKIAABCDEFGHIJKLMNOP",
    "AKIA0123456789ABCDEF",
}
_PREFIX_RE = re.compile(r"^(?:sk-ant-|sk-proj-|sk-or-v1-|sk-|xai-|AIza|ghp_|gho_|ghs_|ghu_|github_pat_|hf_|nvapi-|gsk_|AKIA|xox[baprs]-|tskey-)")
_DUMMY_WORDS = ("EXAMPLE", "DUMMY", "FAKE", "PLACEHOLDER", "REDACTED", "YOUR", "XXXXXXXX")


def is_dummy(value: str) -> bool:
    """例やテスト用と分かる値か（同じ文字の繰り返し、ABC… や 012… の連番、EXAMPLE などの語を含む）。"""
    if value in KNOWN_DUMMIES:
        return True
    up = value.upper()
    if any(w in up for w in _DUMMY_WORDS):
        return True
    body = _PREFIX_RE.sub("", value).replace("-", "").replace("_", "")
    if len(body) >= 8 and len(set(body.upper())) <= 2:
        return True
    for seq in ("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "0123456789", "abcdefghijklmnopqrstuvwxyz"):
        if len(body) >= 10 and body[:10] in seq * 2:
            return True
    return False


MASK = "***REDACTED-BY-RELIC***"


def _is_reference(v: str) -> bool:
    """環境変数や 1Password の参照は秘密ではないので残す。"""
    v = v.strip()
    # 環境変数の名前だけを書いた値（api_key_env = "NVIDIA_API_KEY" など）も参照として残す
    return v.startswith(("$", "op://", "env:", "file:", "os.environ/")) or v == "" or bool(_ENV_NAME_RE.fullmatch(v))


_ENV_NAME_RE = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")


def looks_secret_value(v: str) -> bool:
    return any(r.search(v) for r in SECRET_VALUE_RES)


def _redact_obj(o, count: list[int]):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if isinstance(v, str) and not _is_reference(v) and (SECRET_KEY_RE.search(str(k)) or looks_secret_value(v)):
                out[k] = MASK
                count[0] += 1
            elif isinstance(k, str) and k.lower() in ("env", "headers") and isinstance(v, dict):
                # MCP サーバーの env / headers は、値を全部伏せる（参照は残す）
                nv = {}
                for ek, ev in v.items():
                    if isinstance(ev, str) and not _is_reference(ev):
                        nv[ek] = MASK
                        count[0] += 1
                    else:
                        nv[ek] = ev
                out[k] = nv
            else:
                out[k] = _redact_obj(v, count)
        return out
    if isinstance(o, list):
        return [_redact_obj(x, count) for x in o]
    if isinstance(o, str) and not _is_reference(o) and looks_secret_value(o):
        count[0] += 1
        return MASK
    return o


_LINE_RE = re.compile(r"""^(\s*["']?([A-Za-z0-9_.\-]+)["']?\s*[:=]\s*)(["']?)(.*?)(["']?)(\s*,?\s*)$""")


def redact_text(text: str, suffix: str) -> tuple[str, int]:
    """ファイルの中身からキーを伏せる。(伏せた後の文字列, 伏せた数) を返す。"""
    count = [0]
    if suffix in (".json",):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if data is not None:
            return json.dumps(_redact_obj(data, count), ensure_ascii=False, indent=2) + "\n", count[0]
    # JSONC・YAML・TOML・ini などは行ごとに伏せる
    out = []
    for line in text.splitlines(keepends=True):
        m = _LINE_RE.match(line.rstrip("\n"))
        nl = "\n" if line.endswith("\n") else ""
        if m and m.group(4) and not _is_reference(m.group(4)) and \
                (SECRET_KEY_RE.search(m.group(2)) or looks_secret_value(m.group(4))) and \
                not re.fullmatch(r"-?\d+(\.\d+)?|true|false|null", m.group(4).strip()):
            out.append(f"{m.group(1)}{m.group(3)}{MASK}{m.group(5)}{m.group(6)}{nl}")
            count[0] += 1
            continue
        new = line
        for r in SECRET_VALUE_RES:
            new, n = r.subn(MASK, new)
            count[0] += n
        out.append(new)
    return "".join(out), count[0]


def write_redacted_copy(src: Path, staging_root: Path) -> tuple[Path, int]:
    """src のキーを伏せたコピーを staging_root/<元の絶対パス> に作る。"""
    dst = staging_root / str(src.resolve()).lstrip("/")
    dst.parent.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8", errors="replace")
    red, n = redact_text(text, src.suffix.lower())
    dst.write_text(red, encoding="utf-8")
    dst.chmod(0o600)
    return dst, n


def scan_file(p: Path, limit_bytes: int = 5 * 1024 * 1024) -> int:
    """ファイルの中の秘密らしい値の数（値そのものは返さない）。"""
    try:
        if p.stat().st_size > limit_bytes:
            return 0
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    return sum(scan_text_kinds(text).values())


def scan_text_kinds(text: str) -> dict[str, int]:
    """種類ごとの件数。例やテスト用と分かる値は数えない。値そのものは返さない。"""
    out: dict[str, int] = {}
    for kind, r in SECRET_PATTERNS:
        n = sum(1 for m in r.finditer(text) if not is_dummy(m.group(0)))
        if n:
            out[kind] = n
    return out


def scan_file_kinds(p: Path, limit_bytes: int = 5 * 1024 * 1024) -> dict[str, int]:
    try:
        if p.stat().st_size > limit_bytes:
            return {}
        return scan_text_kinds(p.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return {}


def scan_paths(roots: list[Path], max_files: int = 20000) -> list[tuple[Path, int, dict[str, int]]]:
    """roots 以下で秘密らしい値を含むファイルと、件数・種類ごとの件数。"""
    hits: list[tuple[Path, int, dict[str, int]]] = []
    seen = 0
    for root in roots:
        files = [root] if root.is_file() else [f for f in root.rglob("*") if f.is_file()]
        for f in files:
            seen += 1
            if seen > max_files:
                return hits
            kinds = scan_file_kinds(f)
            if kinds:
                hits.append((f, sum(kinds.values()), kinds))
    return hits
