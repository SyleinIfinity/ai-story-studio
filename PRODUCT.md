# AI Story Studio — Product Truth

## Mission
AI Story Studio is a local-first, zero-paywall **general-purpose** Vietnamese video production application.
Creators produce multi-genre videos — narrative short films, multi-episode series, educational/science explainers, documentaries, 9:16 vertical Shorts/Reels, and silent visual showcases — without learning Git, JSON, FFmpeg, model IDs, or developer studio workflows.

## Primary User & Context
- **Audience:** Non-technical Vietnamese creators, educators, storytellers, and short-form video makers (from 20-second vertical Shorts to 15-minute episodes).
- **Environment:** Laptop screens (`1024×768`, `1366×768`, `1440×900+`), often in dim/evening lighting, running locally on consumer hardware (Arch Linux / desktop, CPU or 4 GB VRAM GPU) with zero cloud subscription billing or export paywalls.
- **Core Rule:** *"I want to make a video. I do not want to learn how the system makes a video."*
- **General-Purpose & Adaptive Principle:** No single project (including *Then Cửa Giữ Hồn*) is allowed to dictate global defaults for visual style, aspect ratio, genre, character casting, narration, or lip-sync animation. Only stages useful to the chosen video type run.

## Core Product Architecture ("Make the Movie the Workspace")
1. **Home (`Phim của tôi`):**
   - Intent-aware starter with 4 explicit entry modes (**`Từ ý tưởng`**, **`Từ kịch bản sẵn`**, **`Giải thích / Giáo dục`**, **`Video không lời`**) so an idea prompt is never read aloud as raw narration, educational headings never become fictional characters, and silent videos skip TTS/lip-sync completely.
   - Native aspect-ratio selection (**`16:9 Ngang`**, **`9:16 Dọc`**, **`1:1 Vuông`**) plus expandable **Tùy chỉnh thêm** (visual style preset, narration mode, animation mode, target duration).
   - Recent projects shown as visual movie cards with cache-safe thumbnails, honest export status (**"Đã xuất · 13:02"**), and single-primary-CTA hierarchy.
2. **Unified Movie Workspace (`Xưởng phim` — Independent Default Creator Mode):**
   - **Independent Creator Controls (No forced trip to Expert Mode):**
     - **Thiết lập (`FilmSettingsModal`):** Content type, aspect ratio (`16:9`/`9:16`/`1:1`/custom), visual style preset, narration mode, animation mode, target duration.
     - **Giọng đọc (`VoicesModal`):** Per-speaker VieNeu-TTS v3 Turbo preset picker, speaking speed, and real speaker-specific voice auditioning (hidden automatically for silent videos).
     - **Nhạc nền (`SoundtrackModal`):** Import local audio file or synthesize a clean local ambient music bed (`Êm dịu`, `Điện ảnh`, `Huyền bí`, `Tươi sáng`), adjust volume with auto-ducking, or remove.
     - **Shot & Line Inspector (`SceneInspector`):** Edit text/speaker/voice/emotion/pause, re-record & promote takes, generate AI artwork (`provider="agy"`), generate instant Vietnamese editorial graphics (`visual_cards.py`), or replace images from disk.
   - **Aspect-Aware Theater & Single-Primary-Action Rule:** Displays `16:9`, `9:16`, and `1:1` natively; strictly one primary amber CTA per active surface; historical export status (`draft_placeholders`, `integrity`, `freshness`) is isolated to the exported manifest and never mutated by later working-draft edits.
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
