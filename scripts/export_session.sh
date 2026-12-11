#!/usr/bin/env bash
set -euo pipefail

# Targeted single-session WeChat 4.x export & optional corpus slicing helper for Apple Silicon Mac.
# Powered by upstream labazhou2024/chatlog-keeper (local-only, zero upload).
#
# Privacy-first design:
#   - Use --list to inspect conversation names & IDs without reading message bodies.
#   - Use --conversation <id> or --query <keyword> to export ONLY the target session,
#     never touching unrelated private chats or other groups.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_DATA_ROOT="${HOME}/Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"

MODE=""
ACCOUNT=""
CONVERSATION=""
QUERY=""
DAYS="365"
OUT_DIR=""
DATA_ROOT="${DEFAULT_DATA_ROOT}"
DO_SLICE="0"
SLICE_OUT=""
DOMAIN_KEYWORDS=""
FORCE_EXTRACT_KEY="0"
NO_EXTRACT_KEY="0"

usage() {
  cat <<'EOF'
Usage:
  export_session.sh --list [--account <id>] [--data-root <dir>]
  export_session.sh --conversation <conv_id> [--days <N>] [--out <dir>] [--account <id>] [--slice]
  export_session.sh --query <keyword> [--days <N>] [--out <dir>] [--account <id>] [--slice]

Options:
  --list                     List local WeChat accounts & conversations (metadata only; no message bodies read)
  --account <id>             Target WeChat account ID (optional; auto-detected when omitted)
  --conversation <id>        Exact conversation ID to export (e.g. <chatroom_id>@chatroom or contact id)
  --query <keyword>          Search conversation name/ID via directory metadata, then export the unique match
  --days <N>                 Lookback window in days (default: 365)
  --out <dir>                Export output directory (default: ./raw_export/<session>)
  --data-root <dir>          Override WeChat xwechat_files directory
  --slice                    After export, run prepare_group_corpus.py to build per-member sliced corpora
  --slice-out <dir>          Output directory for --slice (default: <out>/corpus)
  --domain-keywords <kw>     Comma-separated extra domain keywords forwarded to prepare_group_corpus.py
  --extract-key              Force running `extract-key --source wechat --method active`
  --no-extract-key           Do not auto-run extract-key if cached key is missing; exit with instructions
  -h, --help                 Show this help message

Notes:
  * Designed for Apple Silicon Mac (arm64) + Mac WeChat 4.x.
  * The prebuilt chatlog-keeper binary uses PyInstaller one-file packaging; cold start
    takes ~20-30 seconds to unpack on macOS. This is normal—please wait patiently.
  * Run from macOS Terminal with normal local file access; never bypass macOS permissions.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --list)
      MODE="list"
      shift
      ;;
    --account)
      ACCOUNT="${2:-}"
      [[ -n "${ACCOUNT}" ]] || { echo "[ERROR] --account requires a value." >&2; exit 2; }
      shift 2
      ;;
    --conversation)
      CONVERSATION="${2:-}"
      [[ -n "${CONVERSATION}" ]] || { echo "[ERROR] --conversation requires a value." >&2; exit 2; }
      MODE="${MODE:-export}"
      shift 2
      ;;
    --query)
      QUERY="${2:-}"
      [[ -n "${QUERY}" ]] || { echo "[ERROR] --query requires a value." >&2; exit 2; }
      MODE="${MODE:-export}"
      shift 2
      ;;
    --days)
      DAYS="${2:-}"
      [[ "${DAYS}" =~ ^[0-9]+$ ]] || { echo "[ERROR] --days must be a positive integer." >&2; exit 2; }
      shift 2
      ;;
    --out)
      OUT_DIR="${2:-}"
      [[ -n "${OUT_DIR}" ]] || { echo "[ERROR] --out requires a value." >&2; exit 2; }
      shift 2
      ;;
    --data-root)
      DATA_ROOT="${2:-}"
      [[ -n "${DATA_ROOT}" ]] || { echo "[ERROR] --data-root requires a value." >&2; exit 2; }
      shift 2
      ;;
    --slice)
      DO_SLICE="1"
      shift
      ;;
    --slice-out)
      SLICE_OUT="${2:-}"
      [[ -n "${SLICE_OUT}" ]] || { echo "[ERROR] --slice-out requires a value." >&2; exit 2; }
      DO_SLICE="1"
      shift 2
      ;;
    --domain-keywords)
      DOMAIN_KEYWORDS="${2:-}"
      [[ -n "${DOMAIN_KEYWORDS}" ]] || { echo "[ERROR] --domain-keywords requires a value." >&2; exit 2; }
      shift 2
      ;;
    --extract-key)
      FORCE_EXTRACT_KEY="1"
      shift
      ;;
    --no-extract-key)
      NO_EXTRACT_KEY="1"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "${MODE}" ]]; then
  echo "[ERROR] Please specify --list, --conversation <id>, or --query <keyword>." >&2
  echo "        (Single-session export refuses to dump all chats by default to protect privacy.)" >&2
  echo "" >&2
  usage >&2
  exit 2
fi

if [[ "${MODE}" == "export" && -n "${CONVERSATION}" && -n "${QUERY}" ]]; then
  echo "[ERROR] Please pass either --conversation OR --query, not both." >&2
  exit 2
fi

echo "=== 1. Environment Check ==="
ARCH="$(uname -m)"
echo "Architecture: ${ARCH}"
if [[ "${ARCH}" != "arm64" ]]; then
  echo "[WARN] Current architecture is '${ARCH}' (expected Apple Silicon arm64). Prebuilt arm64 binary may not run."
fi

if [[ -f "/Applications/WeChat.app/Contents/Info.plist" ]]; then
  WECHAT_VER="$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" /Applications/WeChat.app/Contents/Info.plist 2>/dev/null || echo "unknown")"
  WECHAT_BUILD="$(/usr/libexec/PlistBuddy -c "Print :CFBundleVersion" /Applications/WeChat.app/Contents/Info.plist 2>/dev/null || echo "unknown")"
  echo "Mac WeChat:   ${WECHAT_VER} (build ${WECHAT_BUILD})"
else
  echo "[WARN] /Applications/WeChat.app not detected."
fi

if [[ ! -d "${DATA_ROOT}" ]]; then
  echo "[ERROR] WeChat 4.x data root not found: ${DATA_ROOT}" >&2
  echo "        If you use a custom location, pass --data-root <path>." >&2
  echo "        If macOS blocks container access, run this script in macOS Terminal with appropriate file permissions." >&2
  exit 1
fi
if [[ ! -r "${DATA_ROOT}" ]]; then
  echo "[ERROR] Permission denied reading WeChat data root: ${DATA_ROOT}" >&2
  echo "        Please grant Terminal access in macOS System Settings -> Privacy & Security -> Full Disk Access." >&2
  exit 1
fi
echo "Data root:    ${DATA_ROOT}"

echo ""
echo "=== 2. Locate chatlog-keeper ==="
CMD=()
find_chatlog_keeper() {
  local candidates=(
    "${CHATLOG_KEEPER_BIN:-}"
    "${REPO_ROOT}/bin/chatlog-keeper-macos-arm64"
    "${SCRIPT_DIR}/bin/chatlog-keeper-macos-arm64"
    "${PWD}/bin/chatlog-keeper-macos-arm64"
    "${HOME}/.local/bin/chatlog-keeper-macos-arm64"
  )
  local cand
  for cand in "${candidates[@]}"; do
    if [[ -n "${cand}" && -x "${cand}" ]]; then
      CMD=("${cand}")
      return 0
    fi
  done
  if command -v chatlog-keeper >/dev/null 2>&1; then
    CMD=("chatlog-keeper")
    return 0
  fi
  if python3 -c "import chatlog_keeper" >/dev/null 2>&1; then
    CMD=("python3" "-m" "chatlog_keeper.cli")
    return 0
  fi
  return 1
}

if ! find_chatlog_keeper; then
  cat >&2 <<EOF
[ERROR] chatlog-keeper executable not found.

Install upstream labazhou2024/chatlog-keeper (choose one):

  Option A (Recommended — prebuilt arm64 binary):
    1. Visit https://github.com/labazhou2024/chatlog-keeper/releases
    2. Download:
         - chatlog-keeper-macos-arm64
         - chatlog-keeper-macos-arm64.sha256
    3. Place both files in:
         ${REPO_ROOT}/bin/
    4. Verify SHA-256 checksum & mark executable:
         cd "${REPO_ROOT}/bin" && shasum -a 256 -c chatlog-keeper-macos-arm64.sha256 && chmod 755 chatlog-keeper-macos-arm64

  Option B (Install from source):
    git clone https://github.com/labazhou2024/chatlog-keeper.git
    cd chatlog-keeper && python3 -m pip install .

  You can also set CHATLOG_KEEPER_BIN=/path/to/chatlog-keeper-macos-arm64.
EOF
  exit 1
fi
echo "Using binary: ${CMD[*]}"
echo "[INFO] Note: PyInstaller cold start takes ~20-30s per invocation on macOS. This is normal."
echo "[INFO] Privacy mode: single-session targeting — zero contact with unrelated conversations."

echo ""
echo "=== 3. Probe Cached Decryption Key ==="
PROBE_OUT="$("${CMD[@]}" probe 2>&1 || true)"
echo "${PROBE_OUT}"

key_looks_ready() {
  python3 - "$1" <<'PY'
import json, re, sys
txt = sys.argv[1].strip()
if not txt:
    sys.exit(1)
# Try JSON parse first
try:
    obj = json.loads(txt)
    flat = json.dumps(obj, ensure_ascii=False).lower()
    if any(k in flat for k in ('"key_status": "ok"', '"key_status": "cached"', '"has_key": true', '"cached": true', '"key_cached": true', '"ready": true')):
        sys.exit(0)
    if any(k in flat for k in ('"has_key": false', '"cached": false', '"key_cached": false', '"missing"')):
        sys.exit(1)
except Exception:
    pass
low = txt.lower()
# Look for explicit negative signals near wechat/key
wechat_lines = [ln for ln in low.splitlines() if "wechat" in ln or "key" in ln]
scope = "\n".join(wechat_lines) if wechat_lines else low
if re.search(r"\b(missing|no key|not found|none|expired|invalid|unavailable|false|0 key)\b", scope):
    sys.exit(1)
if re.search(r"\b(cached|verified|valid|ready|available|ok|present|found|true)\b", scope):
    sys.exit(0)
sys.exit(1)
PY
}

NEED_EXTRACT="0"
if [[ "${FORCE_EXTRACT_KEY}" == "1" ]]; then
  NEED_EXTRACT="1"
elif ! key_looks_ready "${PROBE_OUT}"; then
  NEED_EXTRACT="1"
fi

if [[ "${NEED_EXTRACT}" == "1" ]]; then
  if [[ "${NO_EXTRACT_KEY}" == "1" ]]; then
    echo "" >&2
    echo "[ERROR] Cached WeChat decryption key appears missing or unverified, and --no-extract-key was set." >&2
    echo "        Run manually in macOS Terminal (with WeChat running):" >&2
    echo "        ${CMD[*]} extract-key --source wechat --method active --data-root \"${DATA_ROOT}\"" >&2
    exit 1
  fi
  echo ""
  echo "=== 3b. Extract WeChat Key (macOS active mode) ==="
  echo "[INFO] Does not modify original WeChat.app, requires no SIP disable, and keeps you logged in."
  "${CMD[@]}" extract-key --source wechat --method active --data-root "${DATA_ROOT}"
else
  echo "[OK] Cached local key detected; skipping extract-key."
fi

run_directory() {
  local dir_args=(directory --source wechat --data-root "${DATA_ROOT}")
  if [[ -n "${ACCOUNT}" ]]; then
    dir_args+=(--account "${ACCOUNT}")
  fi
  "${CMD[@]}" "${dir_args[@]}"
}

if [[ "${MODE}" == "list" ]]; then
  echo ""
  echo "=== 4. Local WeChat Conversations (Metadata Only — No Message Bodies Read) ==="
  run_directory
  exit 0
fi

# Resolve --query -> exact --conversation ID via directory metadata
if [[ -n "${QUERY}" ]]; then
  echo ""
  echo "=== 4. Search Conversation Metadata for Query: '${QUERY}' ==="
  DIR_RAW="$(run_directory)"
  RESOLVED_CONV="$(
    python3 - "${QUERY}" <<'PY' <<< "${DIR_RAW}"
import json, re, sys

query = sys.argv[1].strip()
q_low = query.lower()
raw = sys.stdin.read()

entries = []

def add_entry(cid, name, acc=""):
    cid = (cid or "").strip()
    name = (name or "").strip()
    if cid:
        entries.append((cid, name, acc))

def walk_json(obj, acc=""):
    if isinstance(obj, dict):
        cur_acc = str(obj.get("account_id") or obj.get("account") or acc or "")
        # Check if this dict represents a conversation
        cid = obj.get("conversation_id") or obj.get("conv_id") or obj.get("chat_id") or obj.get("username") or obj.get("talker")
        name = obj.get("display_name") or obj.get("name") or obj.get("title") or obj.get("nickname") or obj.get("remark") or ""
        if isinstance(cid, str) and cid and any(k in obj for k in ("conversation_id", "conv_id", "chat_id", "talker", "display_name", "message_count", "last_timestamp")):
            add_entry(cid, str(name), cur_acc)
        for v in obj.values():
            walk_json(v, cur_acc)
    elif isinstance(obj, list):
        for item in obj:
            walk_json(item, acc)

parsed_json = False
try:
    data = json.loads(raw)
    walk_json(data)
    parsed_json = bool(entries)
except Exception:
    pass

if not parsed_json:
    # Fallback line parser for tabular / plain-text directory output
    for line in raw.splitlines():
        s = line.strip()
        if not s:
            continue
        m_id = re.search(r"([A-Za-z0-9._-]+@chatroom|wxid_[A-Za-z0-9_-]+|gh_[A-Za-z0-9_-]+)", s)
        if m_id:
            cid = m_id.group(1)
            rest = (s[:m_id.start()] + " " + s[m_id.end():]).strip(" \t|-:")
            add_entry(cid, rest)

# Deduplicate preserving order
dedup = []
seen = set()
for cid, name, acc in entries:
    if cid not in seen:
        seen.add(cid)
        dedup.append((cid, name, acc))

exact = [e for e in dedup if e[0].lower() == q_low or (e[1] and e[1].lower() == q_low)]
matches = exact if len(exact) == 1 else [
    e for e in dedup if q_low in e[0].lower() or q_low in e[1].lower()
]

if not matches:
    print(f"[ERROR] No conversation matched query '{query}'.", file=sys.stderr)
    print("        Run `./scripts/export_session.sh --list` to view available conversation IDs.", file=sys.stderr)
    sys.exit(3)

if len(matches) > 1:
    print(f"[ERROR] Multiple conversations matched query '{query}':", file=sys.stderr)
    for cid, name, acc in matches[:20]:
        acc_note = f" (account={acc})" if acc else ""
        print(f"  - {name or '(unnamed)'} | id={cid}{acc_note}", file=sys.stderr)
    print("        Please re-run with an exact `--conversation <id>` or a more specific `--query`.", file=sys.stderr)
    sys.exit(4)

cid, name, acc = matches[0]
print(f"[OK] Matched single conversation: {name or '(unnamed)'} (id={cid})", file=sys.stderr)
print(cid)
PY
  )"
  CONVERSATION="${RESOLVED_CONV}"
fi

if [[ -z "${OUT_DIR}" ]]; then
  SAFE_SLUG="$(printf '%s' "${CONVERSATION}" | tr -cs 'A-Za-z0-9._-' '_' | sed 's/^_//; s/_$//')"
  OUT_DIR="./raw_export/${SAFE_SLUG:-session}"
fi

echo ""
echo "=== 5. Targeted Single-Session Export ==="
echo "Conversation: ${CONVERSATION}"
echo "Days:         ${DAYS}"
echo "Output dir:   ${OUT_DIR}"
mkdir -p "${OUT_DIR}"

EXPORT_ARGS=(wechat --days "${DAYS}" --out "${OUT_DIR}" --data-root "${DATA_ROOT}" --conversation "${CONVERSATION}")
if [[ -n "${ACCOUNT}" ]]; then
  EXPORT_ARGS+=(--account "${ACCOUNT}")
fi

"${CMD[@]}" "${EXPORT_ARGS[@]}"
echo "[OK] Single-session export completed -> ${OUT_DIR}"

if [[ "${DO_SLICE}" == "1" ]]; then
  echo ""
  echo "=== 6. Corpus Cleaning & Per-Member Slicing ==="
  PREP_SCRIPT="${SCRIPT_DIR}/prepare_group_corpus.py"
  if [[ ! -f "${PREP_SCRIPT}" ]]; then
    echo "[ERROR] prepare_group_corpus.py not found at: ${PREP_SCRIPT}" >&2
    exit 1
  fi
  SLICE_TARGET_DIR="${SLICE_OUT:-${OUT_DIR}/corpus}"
  SLICE_ARGS=(python3 "${PREP_SCRIPT}" --input "${OUT_DIR}" --outdir "${SLICE_TARGET_DIR}")
  if [[ -n "${DOMAIN_KEYWORDS}" ]]; then
    SLICE_ARGS+=(--domain-keywords "${DOMAIN_KEYWORDS}")
  fi
  "${SLICE_ARGS[@]}"
  echo "[OK] Corpus ready -> ${SLICE_TARGET_DIR}"
fi

echo ""
echo "=== Privacy Reminder ==="
echo "When your analysis is complete, remember to delete raw exported JSON and intermediate corpus files:"
echo "  rm -rf \"${OUT_DIR}\""
