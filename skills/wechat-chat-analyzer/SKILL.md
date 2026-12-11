---
name: wechat-chat-analyzer
description: >-
  Guides local, privacy-isolated export, zero-dependency corpus cleaning, per-member
  slicing, and evidence-verified analysis of Mac WeChat 4.x group chats and 1-on-1
  conversations on Apple Silicon macOS (powered by upstream chatlog-keeper).
  Use when the user asks to list, export, clean, slice, summarize, or generate
  analytical reports (Markdown or PDF) from their own local Mac WeChat 4.x chat history.
  Do not use for non-macOS/Windows/mobile database extraction, non-WeChat chat apps,
  or any request involving bypassing macOS permissions, cracking passwords, or accessing
  another person's device or account.
---

# WeChat Chat Analyzer (Apple Silicon Mac + WeChat 4.x)

A privacy-first, single-session workflow for exporting a specific local Mac WeChat 4.x conversation, slicing it into clean per-member corpora with zero third-party Python dependencies, and producing timestamp-verified analytical reports.

> **Script locations**: When installed via `install_skill.sh`, all helper scripts live in `./scripts/` alongside this file. If invoked directly inside a repository checkout before installation, the same scripts live at `../../scripts/`.

---

## Non-Negotiable Red Lines

1. **Single-Session Isolation**: Always target only the exact group or conversation requested by the user (`--conversation <id>`). Never dump unrelated private chats or cross-reference other sessions.
2. **Permission Boundaries**: Never attempt to bypass macOS TCC permissions, SIP, sandboxes, or credentials. If macOS blocks reading `xwechat_files`, stop and guide the user to run the command in macOS Terminal with standard user permission.
3. **Zero Fabricated Quotes**: Every quote, count, and timestamp in a final report must be verified verbatim against `members/*_full.txt` or `group_overview.json`.
4. **Local-Only Privacy**: Never upload raw chat logs anywhere; always offer cleanup of raw exports and intermediate files at the end.

---

## Standard 5-Step Workflow

### Step 1: Environment & Key Probe

Verify Apple Silicon (`arm64`) + Mac WeChat 4.x (`~/Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files`) and check local `chatlog-keeper` + cached key status:

- **Version & Compatibility Check First**: Before running `extract-key` or exports, check `uname -m` (`arm64` required) and `/Applications/WeChat.app/Contents/Info.plist` (`CFBundleShortVersionString` / `CFBundleVersion`). Bundled `bin/chatlog-keeper-macos-arm64` (`v0.3.5`) officially supports Mac WeChat `4.1.11`–`4.1.15` (and is locally verified on `4.2.1` build `270688`); WeChat 3.x, Intel Macs (`x86_64`), and Windows/Linux are unsupported. If the environment is incompatible or `extract-key`/decryption fails after a WeChat auto-update, **do not blindly retry**—inform the user of the version mismatch and guide them to check [`labazhou2024/chatlog-keeper/releases`](https://github.com/labazhou2024/chatlog-keeper/releases) for an updated binary.
- [export_session.sh](./scripts/export_session.sh) automatically searches `CHATLOG_KEEPER_BIN`, `bin/chatlog-keeper-macos-arm64`, `~/.local/bin/`, `PATH`, and `python3 -m chatlog_keeper.cli`.
- **Cold-start warning**: The prebuilt `chatlog-keeper-macos-arm64` binary uses PyInstaller one-file packaging. Each invocation takes **~20–30 seconds** to unpack on macOS before printing output. Inform the user and wait patiently rather than interrupting it.
- Always run `probe` first (handled automatically by `export_session.sh`). Only invoke `extract-key --source wechat --method active` if the cached key is missing or invalid.
- If `xwechat_files` is unreadable due to macOS permissions, ask the user to run the command in macOS Terminal (granting Terminal Full Disk Access if prompted by macOS).

### Step 2: Targeted Single-Session Listing & Export

First list available conversations (**metadata only — zero message bodies read**):

```bash
./scripts/export_session.sh --list
```

Confirm the exact `conversation_id` with the user (or use `--query <keyword>` when the name is unique), then export **only that single conversation**:

```bash
# Recommended: exact conversation ID + automatic slicing
./scripts/export_session.sh \
  --conversation "<conv_id>" \
  --days 365 \
  --out "./raw_export/target_session" \
  --slice
```

Or resolve a unique name first:

```bash
./scripts/export_session.sh --query "<group_or_contact_keyword>" --days 365 --slice
```

**Validation**: Confirm the export directory contains the target session JSON and no unrelated conversations were exported. (Reserve [export_wechat.sh](./scripts/export_wechat.sh) strictly for cases where the user explicitly requests a full multi-session personal backup.)

### Step 3: Zero-Dependency Cleaning & Per-Member Slicing

If `--slice` was not passed during Step 2 (or if re-slicing an existing JSON export with custom keywords), run [prepare_group_corpus.py](./scripts/prepare_group_corpus.py):

```bash
# Inspect sessions inside an existing JSON export
python3 ./scripts/prepare_group_corpus.py --input "./raw_export" --list-groups

# Clean and slice a single target session (std-lib only, Python 3.9+)
python3 ./scripts/prepare_group_corpus.py \
  --input "./raw_export" \
  --target "<group_name_or_conv_id>" \
  --outdir "./output/corpus" \
  --domain-keywords "optional,domain,terms"
```

Outputs created in `./output/corpus/`:
- `group_overview.json` — structured metrics, time range, `discovered_aliases`, `filtered_pseudo_senders`, and `data_caveats`.
- `group_interactions.md` — directed & undirected interaction matrices, activity curves, top dates, and multi-party discussion highlights.
- `members/<rank>_<name>_full.txt` — complete chronological record per human member (ground truth for quote verification).
- `members/<rank>_<name>_digest.md` — curated high-signal excerpts across 4 dimensions + vocabulary features.

**Critical Accounting Check (`image / sticker / quote_reply`)**:
Always inspect `data_caveats` in `group_overview.json` before interpreting media stats. In Mac WeChat 4.x `chatlog-keeper` exports, `image`, `sticker`, and `quote_reply` counts can differ systematically between the exporting account (`is_self=true`) and non-self members (often showing `0` for non-self images/stickers). Never conclude "member X never sends images or stickers" when asymmetry is detected.

### Step 4: Isolated Analysis, Timestamp Verification & Tiered Delivery

Before writing any analytical report or profile, read [references/analysis-playbook.md](./references/analysis-playbook.md) for:
- Multi-dimensional analysis framework (activity rhythm, cognitive/expression patterns, social role, and strictly separating **aesthetics** vs. **personal preferences/hobbies**).
- Deliverable tiering (**Private Full Report** vs. **Group-Shareable Digest** tone and red lines).
- Quote & timestamp ground-truth verification workflow against `members/*_full.txt`.
- Handling `image / sticker / quote_reply` caveats in tables and charts.

**Verification Gate**: Before delivering a report, verify every cited quote and timestamp against `members/*_full.txt` and ensure all quantitative claims match `group_overview.json`.

### Step 5: Post-Analysis Privacy Cleanup Prompt

Raw chat JSONs and sliced member corpora contain sensitive personal conversations. As soon as the user confirms satisfaction with the final deliverable, **proactively ask** whether they want to delete the temporary raw exports and intermediate corpus directories (e.g., `raw_export/` and `output/corpus/`), keeping only the final report. Do not silently leave raw chat dumps behind without reminding the user.
