# AI Story Studio — Product Truth

## Mission
AI Story Studio is a local-first, zero-paywall Vietnamese story-to-video creation application.
Creators write or refine a story, hear natural Vietnamese character voices, review illustrated scenes, and export a complete playable and editable movie — without learning Git, JSON, FFmpeg, model IDs, or developer studio workflows.

## Primary User & Context
- **Audience:** Non-technical Vietnamese storytellers and independent creators making illustrated short films and multi-scene stories (from 30-second shorts to 15-minute episodes).
- **Environment:** Laptop screens (`1366×768` and `1440×900+`), often in dim/evening lighting, running locally on consumer hardware (Arch Linux / desktop, CPU or 4 GB VRAM GPU) with zero cloud subscription billing or export paywalls.
- **Core Rule:** *"I want to make a video. I do not want to learn how the system makes a video."*

## Core Product Architecture ("Make the Movie the Workspace")
1. **Home (`Phim của tôi`):**
   - Immediate single-field idea starter (**"Tạo phim mới"**) plus secondary **"Mở thư mục dự án"** and **"Dùng phim mẫu"**.
   - Recent projects shown as visual movie cards with real thumbnail, title, honest export status (**"Bản xuất gần nhất · 13:02"** with 1-click **"Xem phim"**), and draft-change indicator when edits exist after the last export.
2. **Unified Movie Workspace (`Xưởng phim` — Default Creator Mode):**
   - **Left Scene Rail (`Cảnh phim`):** Named scenes with miniature 16:9 frame thumbnails, spoken duration, and clear plain-Vietnamese status.
   - **Center Theater & Scene Stage:** Manifest-backed video player that explicitly identifies what is playing (**"Bản phim đã xuất"** vs **"Xem thử cảnh"**), paired with one primary guide-driven action bar (`Tạo kịch bản` → `Hoàn thiện tự động` → `Cập nhật phần đã sửa` → `Chọn bản dùng` → `Xem và duyệt phim` → `Xem phim`).
   - **Inline Scene Script & Shot Strip:** Edit dialogue/narration directly in place, play the active approved voice take, re-record a single line, or inspect/replace shots without switching studios.
   - **Contextual Inspector & Human-Readable AI Assistant:** Review AI suggestions as plain Vietnamese before/after cards with impact summary, 1-click Apply, and 1-click Undo — zero raw JSON in normal flows.
   - **Friendly Version History (`Lịch sử bản lưu`):** Dated plain-Vietnamese save points and 1-click restore with automatic safety backup, backed by independent native local Git.
3. **Progressive Disclosure (`Công cụ nâng cao`):**
   - Preserves 100% of the existing Expert Studio (Story, Audio, Video tabs, multitrack Timeline, facial rig & animation parameters, Asset Library, manual Google Flow, provider/model settings, Git operations, task logs, and Kdenlive/OTIO export) with round-trip chapter/scene selection preserved.

## Non-Negotiable Technical & Safety Invariants
- **Local-First & Zero Extra Spend:** No paid APIs, no cloud billing, no credit purchases; `useG1Credits=false`; offline VieNeu-TTS v3 Turbo + Faster-Whisper + FFmpeg; honest subscription allowance checks before AI image/script runs.
- **Native Local Git per Workspace:** Independent `.git/` inside each production workspace; no Git LFS, no production remotes; monotonic `.studio/quota-ledger.json` independent of Git rollback.
- **Asset Safety & Freshness:** Candidate isolation and explicit promotion; dependency-based incremental freshness (`freshness.py`); unchanged approved voices/visuals are never unnecessarily regenerated.
- **Four-File Output Bundle (`output/`):** One current same-stem `.wav`, `.srt`, `.mp4`, and editable `.kdenlive` (with native `.ass` subtitle sidecar and relative paths) plus `bundle-manifest.json` (v2).
- **Full Backward Compatibility:** Zero breaking changes to existing workspaces (`then-cua-giu-hon`), existing API contracts, or existing automated tests.

## Visual World Direction (Operate Mode)
- **Physical Scene:** A quiet evening screening room and editing desk designed so dark neutral slate surfaces stay calm behind vibrant 2D illustrated artwork.
- **Palette Role:** Deep warm-charcoal ground (`#121316`), lifted slate work panels (`#1a1c21`), hairline borders (`#2b2f38`), warm lantern-amber primary action & playhead (`#e5a94c`), crisp cream-white primary text (`#f3efe6`), warm stone secondary text (`#b5aea2`), semantic states (emerald ready `#3fb984`, amber changed `#e5a94c`, coral error `#e06c65`).
- **Typography:** `Be Vietnam Pro` for clean Vietnamese diacritics across UI and script copy, with `tabular-nums` for durations, counts, and timestamps.
- **Banned Clutter:** No IDE top menu bar in Creator Mode, no `01/02/03` decorative cards, no eyebrows/kickers above headings, no raw filesystem paths, no `UTF-8` / Git SHA footers, and no raw JSON textareas in standard creator flows.
