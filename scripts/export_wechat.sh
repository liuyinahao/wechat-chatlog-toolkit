#!/usr/bin/env bash
set -euo pipefail

# Full WeChat 4.x history export fallback helper for Apple Silicon Mac.
# Powered by upstream labazhou2024/chatlog-keeper (local-only, zero upload).
#
# Privacy tip:
#   If you only need a single group chat or friend conversation, prefer
#   `./scripts/export_session.sh --list` and `--conversation <id>` to avoid
#   exporting unrelated chats.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_DATA_ROOT="${HOME}/Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"

DAYS="365"
OUT_DIR="./raw_export"
DATA_ROOT="${DEFAULT_DATA_ROOT}"
ACCOUNT=""
FORCE_EXTRACT_KEY="0"

usage() {
  cat <<'EOF'
Usage:
  export_wechat.sh [DAYS] [--out <dir>] [--account <id>] [--data-root <dir>] [--extract-key]

Options:
  [DAYS] / --days <N>   Lookback window in days (default: 365)
  --out <dir>           Output directory for exported JSON + HTML (default: ./raw_export)
  --account <id>        Export a specific account ID (optional)
  --data-root <dir>     Override WeChat xwechat_files directory
  --extract-key         Force running `extract-key --source wechat --method active`
  -h, --help            Show this help message

Note:
  Prefer `./scripts/export_session.sh` for single-session targeted exports.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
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
    --account)
      ACCOUNT="${2:-}"
      [[ -n "${ACCOUNT}" ]] || { echo "[ERROR] --account requires a value." >&2; exit 2; }
      shift 2
      ;;
    --data-root)
      DATA_ROOT="${2:-}"
      [[ -n "${DATA_ROOT}" ]] || { echo "[ERROR] --data-root requires a value." >&2; exit 2; }
      shift 2
      ;;
    --extract-key)
      FORCE_EXTRACT_KEY="1"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      if [[ "$1" =~ ^[0-9]+$ ]]; then
        DAYS="$1"
        shift
      else
        echo "[ERROR] Unknown argument: $1" >&2
        usage >&2
        exit 2
      fi
      ;;
  esac
done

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
  echo "        Pass --data-root <path> if your WeChat data lives elsewhere." >&2
  exit 1
fi
echo "Data root:    ${DATA_ROOT}"

echo ""
echo "=== 2. Locate chatlog-keeper ==="
CMD=()
for cand in \
  "${CHATLOG_KEEPER_BIN:-}" \
  "${REPO_ROOT}/bin/chatlog-keeper-macos-arm64" \
  "${SCRIPT_DIR}/bin/chatlog-keeper-macos-arm64" \
  "${PWD}/bin/chatlog-keeper-macos-arm64" \
  "${HOME}/.local/bin/chatlog-keeper-macos-arm64"; do
  if [[ -n "${cand}" && -x "${cand}" ]]; then
    CMD=("${cand}")
    break
  fi
done

if [[ ${#CMD[@]} -eq 0 ]]; then
  if command -v chatlog-keeper >/dev/null 2>&1; then
    CMD=("chatlog-keeper")
  elif python3 -c "import chatlog_keeper" >/dev/null 2>&1; then
    CMD=("python3" "-m" "chatlog_keeper.cli")
  else
    cat >&2 <<EOF
[ERROR] chatlog-keeper executable not found.

Download from https://github.com/labazhou2024/chatlog-keeper/releases
Place chatlog-keeper-macos-arm64 and chatlog-keeper-macos-arm64.sha256 in:
  ${REPO_ROOT}/bin/
Then verify and mark executable:
  cd "${REPO_ROOT}/bin" && shasum -a 256 -c chatlog-keeper-macos-arm64.sha256 && chmod 755 chatlog-keeper-macos-arm64
EOF
    exit 1
  fi
fi
echo "Using binary: ${CMD[*]}"
echo "[INFO] Note: PyInstaller cold start takes ~20-30s on macOS. This is normal."
echo "[INFO] Reminder: for single-group privacy isolation, prefer ./scripts/export_session.sh."

echo ""
echo "=== 3. Probe Cached Key ==="
PROBE_OUT="$("${CMD[@]}" probe 2>&1 || true)"
echo "${PROBE_OUT}"

NEED_EXTRACT="${FORCE_EXTRACT_KEY}"
if [[ "${NEED_EXTRACT}" != "1" ]]; then
  if ! printf '%s' "${PROBE_OUT}" | grep -Eqi '(cached|verified|valid|ready|available|ok|present|found|true)' \
     || printf '%s' "${PROBE_OUT}" | grep -Eqi '(missing|no key|not found|expired|invalid|unavailable|false)'; then
    NEED_EXTRACT="1"
  fi
fi

if [[ "${NEED_EXTRACT}" == "1" ]]; then
  echo ""
  echo "=== 4. Extract WeChat Decryption Key (macOS active mode) ==="
  echo "[INFO] Does not modify original WeChat.app, requires no SIP disable, and keeps you logged in."
  "${CMD[@]}" extract-key --source wechat --method active --data-root "${DATA_ROOT}"
fi

echo ""
echo "=== 5. Export Last ${DAYS} Days (JSON + HTML) ==="
mkdir -p "${OUT_DIR}"
EXPORT_ARGS=(wechat --days "${DAYS}" --out "${OUT_DIR}" --data-root "${DATA_ROOT}")
if [[ -n "${ACCOUNT}" ]]; then
  EXPORT_ARGS+=(--account "${ACCOUNT}")
fi
"${CMD[@]}" "${EXPORT_ARGS[@]}"

echo ""
echo "[OK] Export complete -> ${OUT_DIR}"
echo "Next steps:"
echo "  1. List exported groups:"
echo "     python3 \"${SCRIPT_DIR}/prepare_group_corpus.py\" --input \"${OUT_DIR}\" --list-groups"
echo "  2. Slice a target group into per-member corpora:"
echo "     python3 \"${SCRIPT_DIR}/prepare_group_corpus.py\" --input \"${OUT_DIR}\" --target \"<group_name_or_id>\" --outdir ./output/corpus"
echo "  3. Delete raw exports after finishing analysis to protect privacy."
