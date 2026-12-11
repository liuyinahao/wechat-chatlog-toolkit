#!/usr/bin/env bash
set -euo pipefail

# One-click installer for the self-contained `wechat-chat-analyzer` Agent Skill.
# Default target: ~/.gemini/config/skills/wechat-chat-analyzer/
# Compatible with Antigravity and other agents following the skills/<name>/SKILL.md spec.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC="${SCRIPT_DIR}/skills/wechat-chat-analyzer"
SCRIPTS_SRC="${SCRIPT_DIR}/scripts"
TARGET_DIR="${HOME}/.gemini/config/skills/wechat-chat-analyzer"
LINK_BIN="0"

usage() {
  cat <<'EOF'
Usage:
  ./install_skill.sh [--target <dir>] [--link-bin]

Options:
  --target <dir>   Custom installation directory
                   (default: ~/.gemini/config/skills/wechat-chat-analyzer)
  --link-bin       If ./bin/chatlog-keeper-macos-arm64 exists locally, symlink it into
                   <target>/bin/ so the installed skill works from any workspace
  -h, --help       Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      TARGET_DIR="${2:-}"
      [[ -n "${TARGET_DIR}" ]] || { echo "[ERROR] --target requires a directory path." >&2; exit 2; }
      shift 2
      ;;
    --link-bin)
      LINK_BIN="1"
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

if [[ ! -f "${SKILL_SRC}/SKILL.md" ]]; then
  echo "[ERROR] Source SKILL.md not found at: ${SKILL_SRC}/SKILL.md" >&2
  exit 1
fi

for req in export_session.sh export_wechat.sh prepare_group_corpus.py; do
  if [[ ! -f "${SCRIPTS_SRC}/${req}" ]]; then
    echo "[ERROR] Required helper script missing: ${SCRIPTS_SRC}/${req}" >&2
    exit 1
  fi
done

echo "=== Installing wechat-chat-analyzer Skill ==="
echo "Source: ${SKILL_SRC}"
echo "Target: ${TARGET_DIR}"

mkdir -p "${TARGET_DIR}/references" "${TARGET_DIR}/scripts"

cp "${SKILL_SRC}/SKILL.md" "${TARGET_DIR}/SKILL.md"
cp -R "${SKILL_SRC}/references/." "${TARGET_DIR}/references/"

cp "${SCRIPTS_SRC}/export_session.sh" "${TARGET_DIR}/scripts/export_session.sh"
cp "${SCRIPTS_SRC}/export_wechat.sh" "${TARGET_DIR}/scripts/export_wechat.sh"
cp "${SCRIPTS_SRC}/prepare_group_corpus.py" "${TARGET_DIR}/scripts/prepare_group_corpus.py"
chmod +x \
  "${TARGET_DIR}/scripts/export_session.sh" \
  "${TARGET_DIR}/scripts/export_wechat.sh" \
  "${TARGET_DIR}/scripts/prepare_group_corpus.py"

LOCAL_BIN="${SCRIPT_DIR}/bin/chatlog-keeper-macos-arm64"
if [[ "${LINK_BIN}" == "1" && -x "${LOCAL_BIN}" ]]; then
  mkdir -p "${TARGET_DIR}/bin"
  ln -sf "${LOCAL_BIN}" "${TARGET_DIR}/bin/chatlog-keeper-macos-arm64"
  echo "[OK] Linked local chatlog-keeper binary -> ${TARGET_DIR}/bin/chatlog-keeper-macos-arm64"
fi

echo ""
echo "[OK] Installed self-contained skill to: ${TARGET_DIR}"
echo "Contents:"
find "${TARGET_DIR}" -maxdepth 2 -mindepth 1 | sort | sed 's/^/  - /'

if [[ "${LINK_BIN}" != "1" ]] && ! command -v chatlog-keeper >/dev/null 2>&1 && [[ ! -x "${TARGET_DIR}/bin/chatlog-keeper-macos-arm64" ]]; then
  echo ""
  echo "[NOTE] To let the installed skill find chatlog-keeper from any workspace, either:"
  echo "  1. Re-run with --link-bin (if ./bin/chatlog-keeper-macos-arm64 is present), OR"
  echo "  2. Put chatlog-keeper-macos-arm64 in ~/.local/bin/ or your PATH, OR"
  echo "  3. Set CHATLOG_KEEPER_BIN=/path/to/chatlog-keeper-macos-arm64."
fi
