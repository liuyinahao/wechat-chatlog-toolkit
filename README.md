# WeChat Chatlog Toolkit & Agent Skill

A privacy-first open-source toolkit and standard **Agent Skill** (`wechat-chat-analyzer`) for **Apple Silicon Mac + Mac WeChat 4.x**. It enables single-session targeted chat export (powered by upstream [`labazhou2024/chatlog-keeper`](https://github.com/labazhou2024/chatlog-keeper)), zero-dependency corpus cleaning and per-member slicing (Python 3.9+ standard library only), and structured, timestamp-verified analysis workflows.

---

## Scope & Requirements

- **Platform**: macOS on Apple Silicon (`arm64`)
- **WeChat Client**: Mac WeChat **4.x** (default data directory: `~/Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files`)
- **Python**: Python 3.9+ (**zero third-party Python dependencies** for `prepare_group_corpus.py`)
- **Upstream Decryption Engine**: [`labazhou2024/chatlog-keeper`](https://github.com/labazhou2024/chatlog-keeper) (MIT License; prebuilt macOS `arm64` binary bundled in `bin/chatlog-keeper-macos-arm64`)

---

## Security & Privacy Principles

1. **Local-Only Processing**: All decryption, export, cleaning, and slicing run strictly on your local Mac. Nothing is uploaded to any external server.
2. **Single-Session Isolation by Default**: `scripts/export_session.sh` lists conversation metadata (`--list`) without reading message bodies and exports **only** the single conversation you choose (`--conversation` or `--query`), leaving unrelated private chats untouched.
3. **No Permission Bypass**: This toolkit never modifies `WeChat.app`, never disables SIP, and never bypasses macOS privacy controls. Run scripts from macOS Terminal with standard user-granted permissions.
4. **No Chat Logs in Git**: `.gitignore` strictly excludes `raw_export/`, `output/`, `_process/`, `corpus/`, `exports/`, `*.json`, `*.jsonl`, `*.db`, `*.sqlite*`, `*.html`, and `*.pdf`.
5. **Cleanup Reminder**: Delete raw exported JSONs and intermediate sliced corpora (`raw_export/`, `output/`) once your analysis is complete.

---

## Repository Structure

```text
wechat_chatlog_toolkit/
├── README.md
├── LICENSE                              # MIT License (Copyright 2026 liuyinahao)
├── .gitignore                           # Excludes exports, corpora, DBs, JSON/HTML/PDF
├── install_skill.sh                     # One-click self-contained Agent Skill installer
├── scripts/
│   ├── export_session.sh                # Targeted single-session export & optional slicing
│   ├── export_wechat.sh                 # Full-history export fallback script
│   └── prepare_group_corpus.py          # Zero-dependency cleaning, stats & per-member slicing
├── skills/
│   └── wechat-chat-analyzer/
│       ├── SKILL.md                     # Standard Antigravity / Agent Skill (5-step SOP)
│       └── references/
│           └── analysis-playbook.md     # Analysis dimensions, tiering & caveat playbook
└── bin/
    ├── chatlog-keeper-macos-arm64       # Bundled upstream prebuilt binary (MIT)
    └── chatlog-keeper-macos-arm64.sha256
```

---

## 1. Bundled `chatlog-keeper` & First-Time Setup

This repository bundles the prebuilt `chatlog-keeper-macos-arm64` binary and its `.sha256` checksum in `./bin/`, so you can run the toolkit immediately after `git clone`.

### Verify the Bundled Binary (Optional)

```bash
cd bin
shasum -a 256 -c chatlog-keeper-macos-arm64.sha256
chmod 755 chatlog-keeper-macos-arm64
cd ..
```

### Third-Party Binary Attribution

- **Upstream Project**: [`labazhou2024/chatlog-keeper`](https://github.com/labazhou2024/chatlog-keeper)
- **License**: `MIT`
- **Upstream Releases**: <https://github.com/labazhou2024/chatlog-keeper/releases>
- **Bundled Files**: `bin/chatlog-keeper-macos-arm64` and `bin/chatlog-keeper-macos-arm64.sha256` (taken unmodified from upstream Releases)
- **SHA-256**: `3f101c148dd0216ee9f5e34f2264a03df7faebe6b708c9ce8126864583088905`

If you prefer to re-download the binary directly from upstream Releases or build from source:

```bash
git clone https://github.com/labazhou2024/chatlog-keeper.git
cd chatlog-keeper && python3 -m pip install .
```

> **First-Time Key Extraction Note**: On a new Mac, before an AI Agent or script can export chats automatically, open macOS **Terminal** while **Mac WeChat 4.x is running and logged in**, and run `./scripts/export_session.sh --list` once. This extracts and caches the local decryption key into `~/Library/Application Support/chatlog-keeper/secrets/`, after which Agents/GPTs can invoke exports directly.

> **Cold-Start Note**: The prebuilt `chatlog-keeper-macos-arm64` binary uses PyInstaller one-file packaging. Each invocation takes **~20–30 seconds** on macOS to unpack before producing output. This is normal—please let it finish.

---

## 2. Quick Start: Single-Session Export & Slicing

### Step 1: List Conversations (Metadata Only)

Inspect available group chats and contact conversation IDs without reading any message bodies:

```bash
./scripts/export_session.sh --list
```

`export_session.sh` automatically runs `probe` to check for a cached local decryption key and only runs `extract-key --source wechat --method active` if the cached key is missing or expired (keeping WeChat logged in and unmodified).

### Step 2: Export One Session & Slice into Member Corpora

Export by exact `conversation_id` (recommended):

```bash
./scripts/export_session.sh \
  --conversation "<chatroom_id>@chatroom" \
  --days 365 \
  --out "./raw_export/my_group" \
  --slice
```

Or search by a unique group/contact keyword first:

```bash
./scripts/export_session.sh \
  --query "Project Alpha" \
  --days 365 \
  --slice \
  --domain-keywords "Rust,Kubernetes,benchmark"
```

Useful flags on `export_session.sh`:
- `--account <id>`: target a specific discovered WeChat account (optional; auto-detected by default).
- `--slice` / `--slice-out <dir>`: automatically run `prepare_group_corpus.py` after export (defaults to `<out>/corpus`).
- `--domain-keywords <kw>`: comma-separated keywords to boost domain/technical excerpt curation.
- `--extract-key` / `--no-extract-key`: force key refresh or forbid automatic key extraction.

### Step 3: Standalone Corpus Cleaning & Slicing

If you already have an exported JSON/JSONL file or directory, run `prepare_group_corpus.py` directly (zero third-party dependencies):

```bash
# 1. List groups inside an existing export
python3 scripts/prepare_group_corpus.py --input ./raw_export --list-groups

# 2. Clean and slice a target group (omit --target if the export has only one session)
python3 scripts/prepare_group_corpus.py \
  --input ./raw_export \
  --target "Project Alpha" \
  --outdir ./output/corpus \
  --domain-keywords "LLM,Eval,Agent"
```

Generated files under `./output/corpus/`:
- `group_overview.json`: structured group & per-member statistics, `discovered_aliases` (inferred from quote-reply `svrid` chains), `filtered_pseudo_senders` (system/pat/revoke notices), and `data_caveats`.
- `group_interactions.md`: directed & undirected interaction matrices, monthly/weekly/24h curves, top active dates, and multi-party discussion highlights.
- `members/<rank>_<name>_full.txt`: complete chronological transcript per human member (ground truth for quote/timestamp verification).
- `members/<rank>_<name>_digest.md`: high-density curated excerpts across 4 dimensions + personal catchphrases and distinctive vocabulary.

> **Accounting Caveat (`image / sticker / quote_reply`)**: In Mac WeChat 4.x exports via `chatlog-keeper`, `image`, `sticker`, and `quote_reply` counts can be attributed asymmetrically between the exporting account (`is_self=true`) and non-self members (for instance, non-self members may show `image=0` and `sticker=0`). Both `group_overview.json` (`data_caveats`) and the generated Markdown reports automatically annotate this caveat so analysts do not misinterpret `0` as "never sends images/stickers."

### Optional: Full-History Export Fallback

If you intentionally want a full multi-session personal backup rather than a single session:

```bash
./scripts/export_wechat.sh --days 365 --out ./raw_export
```

---

## 3. One-Click Agent Skill Installation

This repository ships a standard, self-contained **Antigravity Skill** (`wechat-chat-analyzer`) following the `skills/<name>/SKILL.md` specification (compatible with Antigravity and other agents supporting progressive-disclosure skills).

Install globally for Antigravity (`~/.gemini/config/skills/wechat-chat-analyzer/`):

```bash
./install_skill.sh
```

To also link the bundled `bin/chatlog-keeper-macos-arm64` so the globally installed skill finds it automatically from any workspace:

```bash
./install_skill.sh --link-bin
```

Install into a custom directory (e.g., workspace-local `.agents/skills/`):

```bash
./install_skill.sh --target ./.agents/skills/wechat-chat-analyzer
```

Once installed, the skill packages `SKILL.md`, `references/analysis-playbook.md`, and executable `scripts/` together so your AI agent can guide the entire 5-step workflow: key probe → single-session listing & export → zero-dependency slicing → timestamp-verified analysis & tiered delivery → post-analysis privacy cleanup prompt.

---

## Disclaimer & License

- **Personal Use Only**: Use this toolkit **only** on your own WeChat account and your own device for personal backup, archival, and reflection. Respect the privacy and consent of everyone in your chats—never publish or redistribute private conversations without explicit permission.
- **Upstream Attribution**: Decryption and native Mac WeChat 4.x database extraction are powered by [`labazhou2024/chatlog-keeper`](https://github.com/labazhou2024/chatlog-keeper). Please review and comply with upstream licensing and release instructions.
- **License**: Released under the [MIT License](./LICENSE) © 2026 `liuyinahao`.
