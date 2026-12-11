# WeChat Chat Analysis Playbook

Reference manual for `wechat-chat-analyzer`. Load this guide during **Step 4** (analysis & report generation) after `prepare_group_corpus.py` has produced `group_overview.json`, `group_interactions.md`, and `members/*_{full.txt,digest.md}`.

---

## 1. Multi-Dimensional Analysis Framework

Whether analyzing a multi-person group chat or a 1-on-1 conversation, ground every qualitative observation in both quantitative metrics (`group_overview.json` / `group_interactions.md`) and verbatim behavioral evidence (`members/*_digest.md` + `members/*_full.txt`).

### Dimension A: Structural Rhythm & Social Footprint
- **Activity cadence**: Total messages, active days, average messages per active day, monthly/weekly bursts vs. steady presence.
- **Circadian profile**: Daytime vs. late-night (`23:00–05:59`) ratio and peak hours.
- **Interaction topology**: Directed vs. undirected interaction scores (`quote_reply × 3 + @mention × 2 + fast_reply(≤3 min) × 1`). Distinguish:
  - *Initiators* (start topics, ask questions, share links),
  - *Responders / Connectors* (high quote-reply and fast-reply reciprocity across multiple peers),
  - *Pairwise duos* (disproportionately high two-way exchange with one specific partner).
- **Group role archetype**: e.g., Atmosphere Engine, Technical Anchor, Quiet Sniper, Debater, Curator, Night-Owl Companion.

### Dimension B: Cognitive, Logical & Expression Style
- **Message length & density**: Average/median character length, long-form (`≥50` chars) ratio, structured multi-sentence reasoning vs. rapid-fire short bursts.
- **Problem-solving & domain depth**: Use Section 4 of `_digest.md` (`tech_qa`) + `--domain-keywords` hits to evaluate how a member frames questions, debugs issues, shares knowledge, or synthesizes trade-offs.
- **Linguistic fingerprint**: Distinctive catchphrases (lift-scored vs. rest of group), inline WeChat emojis, punctuation intensity (`?` / `!`), humor mechanics, and self-correction/revoke habits.

### Dimension C: Personality & Interpersonal Dynamics
- **Conflict & banter handling**: How the member reacts to teasing, disagreement, or awkward silences (self-deprecation, deadpan wit, earnest explanation, topic redirection, or silence).
- **Emotional bandwidth**: Supportiveness when others vent, celebration of others' milestones, and willingness to show vulnerability.
- **Evolution over time**: Compare early / mid / late slices in Section 6 (`timeline_baseline`) to note shifts in tone, familiarity, or participation.

### Dimension D: Strictly Separating Aesthetics vs. Personal Preferences

> **Critical Analytical Rule**: Never conflate **Aesthetics (审美取向)** with **Personal Preferences / Hobbies (个人偏好与兴趣嗜好)**.

| Concept | What It Covers | Example Evidence |
| --- | --- | --- |
| **Aesthetics (审美)** | Judgment of form, beauty, design, taste, atmosphere, visual/auditory style, composition, or elegance | Comments on photography, UI/typography, cinematography, music arrangement, architecture, visual style, character design quality |
| **Preferences / Hobbies (偏好与嗜好)** | What they consume, play, follow, joke about, or indulge in | Favorite games, anime/novels, food/coffee, sports, fandoms, memes, casual banter topics, lifestyle habits |

- Always analyze these as **distinct sub-dimensions** (or separate paragraphs).
- If a member talks frequently about a hobby (preference) without articulating design/visual standards (aesthetics), say so explicitly instead of extrapolating aesthetic taste from hobby frequency.
- Avoid over-psychologizing playful group banter; treat recurring jokes as *communicative register* unless corroborated by earnest statements.

---

## 2. Deliverable Tiering (Audience-Appropriate Calibration)

Before drafting, confirm the target audience with the user and calibrate tone, evidence density, and privacy sensitivity accordingly:

### Tier 1: Private Full Report (私藏完整版 — Markdown & Optional Full PDF)
- **Audience**: The exporting user only (personal archive / deep reflection).
- **Depth**: Comprehensive macro statistics, interaction matrices, circadian charts, multi-dimensional member profiles, subtle strengths & blind spots, and curated turning points / highlight scenes.
- **Evidence**: Rich verbatim quotes with exact `YYYY-MM-DD HH:MM:SS` timestamps verified against `members/*_full.txt`.
- **Recommended Structure**:
  1. Executive Overview & Methodology (time span, message volume, data caveats)
  2. Group Macro Rhythm & Activity Trends (monthly/weekly/hourly curves, peak dates)
  3. Social Graph & Interaction Chemistry (pairwise matrix, top duos, pat/quote dynamics)
  4. Individual Member Profiles (ranked by activity; structured metrics + 4-dimension synthesis + representative quotes)
  5. Memorable Multi-Party Highlights & Closing Reflections

### Tier 2: Group-Shareable Digest (发群精简版 — 4–6 Page PDF / Concise Markdown)
- **Audience**: Friends/colleagues inside the same group chat.
- **Tone**: Witty, warm, sharp, and entertaining — punchy archetypes, memorable one-liners, and playful awards rather than clinical psychoanalysis.
- **Hard Red Lines for Group-Shareable Versions**:
  - **Do NOT** dump raw embarrassing transcripts, sensitive personal confessions, or exhaustive timestamped receipts.
  - **Do NOT** expose overly raw clinical flaws or private speculations that could cause real-world awkwardness.
  - **DO** balance sharpness with affection: every member gets recognizable highlights, clever framing, and respectful boundaries.
  - **DO** double-check if any specific member should be excluded or anonymized per the user's explicit instruction before generating the shareable edition.

---

## 3. Ground-Truth Quote & Timestamp Verification Checklist

Zero fabricated quotes or approximate timestamps are permitted. Before finalizing any deliverable, run through every item below:

1. **Verbatim Quote Audit**:
   - Search each cited quote directly inside `members/<rank>_<name>_full.txt` (e.g., via `grep -F` or a Python check script).
   - Confirm exact wording, speaker attribution, and `YYYY-MM-DD HH:MM:SS` timestamp.
   - If shortening a long message, mark omissions explicitly with `……` or `[节选]`; never stitch two separate messages into one fake quote.
2. **Numerical Consistency Audit**:
   - Cross-check all headline totals (total messages, human messages, active days, member counts, night ratios, interaction scores) against `group_overview.json`.
3. **Alias & Pseudo-Sender Audit**:
   - Inspect `discovered_aliases` in `group_overview.json` so nickname changes are properly acknowledged rather than misattributed.
   - Inspect `filtered_pseudo_senders` to verify system notices, pat cards, and revoke notices were cleanly excluded from human member rankings.
4. **PDF / Print Verification (when generating PDF)**:
   - Run a two-pass build if rendering a Table of Contents so every TOC page number matches actual rendered pages 100%.
   - Inspect rendered pages (especially TOC, dense tables, and chapter endings) for orphan lines, clipped tables, or overflow.

---

## 4. Exporting-Account `image / sticker / quote_reply` Accounting Pitfall Guide

In Mac WeChat 4.x exports produced by `chatlog-keeper`, local SQLite message tables and XML payloads do **not** always attribute rich media uniformly across the exporting account (`is_self=true`) and other group members (`is_self=false`).

### What Commonly Happens
- Non-self group members may show `image_count = 0` and/or `sticker_count = 0`, even when they actively send photos and stickers in the group, while the exporting account (`is_self=true`) shows non-zero counts (or vice versa).
- Similarly, `quote_reply_count` can occasionally skew between self and non-self depending on WeChat client version and XML storage format.

### Mandatory Analyst Guardrails
1. **Inspect `data_caveats` first**: Always read `overview["data_caveats"]` in `group_overview.json` (specifically `observed_media_asymmetry`, `observed_quote_asymmetry`, and `counts_by_role`).
2. **Never make false behavioral claims**: If `observed_media_asymmetry` is `true` (or non-self `image + sticker == 0`), **never** write "Member X never uses stickers" or "Member Y only communicates in text without images."
3. **Exclude skewed fields from rankings**: Do not rank members on "Meme King" or "Photo Sharer" using `sticker_count` / `image_count` unless both self and non-self accounts show reliable non-zero media attribution. Use inline WeChat emojis (`top_inline_emojis`, e.g., `[捂脸]`, `[旺柴]`), text catchphrases, and verified text interactions instead.
4. **Add an explicit footnote**: Whenever a report includes a stats table displaying `image`, `sticker`, or `quote_reply` columns, attach a concise note explaining the Mac WeChat 4.x exporting-account accounting caveat.
