# AI Story Studio

A Vietnamese, local-first, **general-purpose** desktop video production studio for creating narrative films, multi-episode series, educational/science explainers, documentaries, 9:16 vertical Shorts/Reels, and silent visual showcases — without export paywalls or cloud billing.

## Creator Mode (`Xưởng phim`) & Expert Mode (`Công cụ nâng cao`)

AI Story Studio opens by default in **Creator Mode (`Xưởng phim`)**, designed for non-technical creators to produce complete multi-genre videos independently:
- **Adaptive Home (`Phim của tôi`):** Start with 4 explicit intent modes (**`Từ ý tưởng`**, **`Từ kịch bản sẵn`**, **`Giải thích / Giáo dục`**, **`Video không lời`**) and native aspect ratios (**`16:9 Ngang`**, **`9:16 Dọc`**, **`1:1 Vuông`**), plus expandable style/narration/animation/duration controls. Idea prompts are stored cleanly for AI script development instead of being read aloud raw; educational briefs never invent fictional characters; silent videos skip TTS and lip-sync completely.
- **Independent Movie Workspace:** Film-strip scene outline on the left, aspect-aware Theater player in the center (`16:9` / `9:16` / `1:1`), inline line editing with active-take playback, dedicated **Thiết lập** (`FilmSettingsModal`), **Giọng đọc** (`VoicesModal` with per-speaker VieNeu preset & auditioning), **Nhạc nền** (`SoundtrackModal` with local import or ambient synth + ducking), contextual Shot/Line Inspector (with AI image generation, instant Vietnamese editorial graphics, and local file replacement), human-readable AI proposal cards with 1-click Undo, friendly dated save-point history (`Bản lưu`), and single-primary-CTA hierarchy.
- **Progressive Disclosure (`Công cụ nâng cao`):** One click switches cleanly to the full Expert Studio (Story, Audio, Video tabs, multitrack Timeline, facial rig controls, Google Flow queue, local Git tools, Kdenlive/OTIO export, and hardware diagnostics) while preserving active chapter and scene selection.

See [PRODUCT.md](PRODUCT.md), [DESIGN.md](DESIGN.md), [AGENTS.md](AGENTS.md), and [PROJECT_STATUS.md](PROJECT_STATUS.md) for product truth, visual system tokens, general-purpose adaptive architecture, verified provider capabilities, test coverage, and known limitations.

## Install and launch

The tested configuration is Arch Linux, Python 3.12, Node.js 26, Chromium, Zenity and FFmpeg 9.1. Building the frontend requires Node.js 22.12+ or 24+. Use a desktop session to display the native folder picker. FFmpeg and FFprobe must both be on PATH. The software renderer uses libx264, AAC, libass, zoompan, amix, sidechaincompress and loudnorm.

On Arch Linux, from the application source directory:

```sh
sudo pacman -S --needed uv nodejs npm ffmpeg zenity chromium
./scripts/setup.sh
./launch.sh
```

The setup script installs a Python environment and builds the bundled frontend. Network access is needed during installation. Subsequent local editing, speech synthesis, media imports and rendering can run offline. The launcher opens Chromium in app mode when available and falls back to the default browser. Close the launcher with Ctrl+C to stop its backend.

On Windows, install Python 3.12 with Tcl/Tk, Node.js with npm, a browser and a full FFmpeg build on PATH. From PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
.\launch.bat
```

Windows packaging, file dialogs, CLI login and media output still need on-device acceptance testing. On Linux, use Zenity or a Python installation with working Tk. The local speech engine is supplied by espeakng-loader.

## Open a workspace

Use the local `workspace_parent` in application settings as the parent for new production, sample and benchmark workspaces. The native folder picker opens there when that directory exists. On this installation the parent is `~/Personals/Video-gen`.

1. Choose **Tạo dự án mới**, select an empty local directory, enter a title, choose OneShot or Series and a language. Select the subdirectory checkbox to create a named child inside a nonempty directory.
2. **Mở dự án** validates an existing workspace. The welcome screen also lists recently opened roots and their timestamps. The app starts without creating a project.
3. In **Sáng tác truyện**, import a licensed UTF-8 TXT/Markdown manuscript, write manually or review an agent proposal. Narration and dialogue are independently editable under **Phân đoạn**. Create Series chapters in the project explorer.
4. In **Tạo âm thanh**, assign voices, audition local speech and generate lines. Under **Thư viện tài nguyên**, import narration, dialogue, ambience, effects and music. Link imported speech to its production line, or place a file directly on a track. **Dựng rãnh âm** measures speech timing and creates captions.
5. In **Tạo video**, generate or import illustrations. Select an existing shot to generate its image individually. Reference images can be assigned to a character or location profile. **Dựng timeline** fits storyboard shots to the measured audio. A scene needs a visual asset and each scripted line needs recorded or synthesized speech.
6. Select a clip in **Timeline** to edit placement, source trim, speed, gain, fades, camera motion, scale and visibility as applicable. Set resolution, FPS and CRF under **Kết xuất**. Render a shot, segment, chapter, selected chapters or the complete story. Output files receive unique names. Open the result in the asset library or the operating system file manager.
7. Ctrl+S and Ctrl+Shift+S save the workspace. The **Chỉnh sửa** menu offers version recovery. External edits cause a conflict when a local draft is dirty. Reloading discards the local draft only after confirmation. If opening a damaged project fails and snapshots exist, the app offers a choice of recovery versions.

After changing dialogue, regenerate the affected line, then rebuild timing. **Tạo lại cả tài nguyên còn hiệu lực** explicitly regenerates the selected scope. Prior media files remain available. Render again directly for changes limited to the timeline or encoding settings.

## Agents and free-only operation

Start Codex with `codex login` (ChatGPT authentication). Start the official `agy` CLI and sign in with a personal Google account. In **Kết nối AI Agent**, check the connection and save the preferred agent. Local disconnect leaves the shared account signed in. Logout needs confirmation. Existing Gemini CLI session records remain readable. Start a new Antigravity session to continue from project files. [Codex CLI](https://developers.openai.com/codex/noninteractive/) · [Antigravity CLI](https://antigravity.google/docs/cli/reference/)

Codex 0.174.0 uses JSONL and workspace-bound thread IDs. Before production the app reads the official App Server account limits. It pauses on unknown or exhausted quota and on accounts where additional credits can be spent. The image adapter accepts reference images, verifies the PNG in the new thread's artifact directory and copies it into the project. Terminal, plugins and web tools are disabled. Antigravity 1.5.25 uses `agy usage --json`, schema-constrained headless events and explicit conversation IDs. Per-session settings turn off credit overages, the Gemini API-key provider and filesystem/command tools. Neither adapter changes account-wide billing. [Codex App Server](https://developers.openai.com/codex/app-server/) · [Antigravity headless mode](https://antigravity.google/docs/cli/headless/) · [Antigravity account limits](https://antigravity.google/docs/plans/)

For Antigravity images, select **Ảnh Antigravity · hạn mức thuê bao** in the video studio. Each request checks the Gemini quota and runs one headless CLI turn with credit overages disabled. The app checks the newly opened conversation directories for a decodable generated image, preserves its bytes and records the provider, conversation, references, dimensions and format in the manifest. Use a selected shot to attach the result directly. A capacity or quota error puts the task on hold. [Native image tool](https://antigravity.google/docs/changelog/?tab=cli) · [CLI credit setting](https://antigravity.google/docs/settings/?app=cli)

Each project keeps independent story, audio, visual and review sessions. The assistant sends bounded project context and a role-specific output schema. When the previous turn reports 32,000 or more input tokens, the next turn starts a fresh session from project files. Production can reuse assets and resume valid sessions. Local editing, mixing, subtitles, timing and rendering use no agent. Test fixtures require the explicitly selected **Mô phỏng kiểm thử** agent in the application.

## Google Flow

Open **Tạo video → Tạo hình ảnh → Google Flow**. Select a chapter, segment, shot or profile and an image or video. Review project allowances, names, references, estimated credits per output and maximum attempts. Prepare the batch, copy its prompts, open Flow and download the outputs yourself. **Nhận tệp tải về** verifies the media, copies it and attaches it to the selected target. Rejection still counts as an attempt. Enter the actual charge if known. A blank charge retains the estimate. The project budget and optional manually entered account balance are local records. Refunds and spending in other applications require reconciliation. Asset IDs, estimates and results travel with the workspace.

Public documentation reviewed on 8 December 2026 describes browser generation and download. No official remote Flow API/CLI/MCP using personal plan credits was identified. The Google Flow Agent runs inside Flow. Third-party browser-session and private-endpoint bridges are excluded. Use image references, choose the aspect ratio and check the price displayed in Flow before each batch. [Flow Agent](https://support.google.com/labs/answer/17093911) · [Video creation](https://support.google.com/flow/answer/16353334) · [Asset downloads](https://support.google.com/flow/answer/16935308)

On the review date Google listed 50 daily Flow credits and 1,000 additional monthly credits for Pro. Direct image generation used daily model limits, with up to 100 Nano Banana Pro images and a shared limit of up to 1,000 across Nano Banana 2.1 and 2 Lite. Omni Flash 1.2 video up to ten seconds cost 1 credit/s at 360p or 3/s at 720p. Veo 3.1 Lite listed 10 credits per standard Pro output. Prices, region, aspect ratios and limits depend on the selected feature. Studio does not use these example numbers as a price schedule. [Image limits](https://support.google.com/flow/answer/16729550) · [Credit rules](https://support.google.com/flow/answer/16526234)

## Vietnamese production audio and shot timing

Install the optional local neural voice runtime once, then start Studio. The benchmark requires Faster-Whisper in the application environment and the previously downloaded multilingual small model. Install the library with `uv pip install --python .venv/bin/python faster-whisper==1.2.1` if needed.

```sh
./scripts/install-vieneu.sh
./launch.sh
# Reproduce the ten comparison WAVs, two speed auditions and ASR report in a NEW directory
.venv/bin/python scripts/benchmark_voices.py "$HOME/Personals/Video-gen/VieNeu-comparison-01"
```

The installer uses the upstream locked SDK 3.8.7, the FP32 v3 Turbo ONNX graph and the OpenMOSS codec. It uses about 912 MiB for the runtime and 540 MiB for weights in the tested installation. Default paths are `~/.local/share/AIStoryStudio/providers/vieneu-tts` and `~/.local/share/AIStoryStudio/models/vieneu-tts`. Overrides are in `.env.example`. Each local job starts one offline CPU worker, loads the model once and releases it on completion, cancellation or timeout. No service or account is needed. The upstream model card authorizes monetized output with its bundled presets. Retain distribution notices when redistributing the runtime or weights. [SDK](https://github.com/pnnbao97/VieNeu-TTS) · [Model and preset licensing](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo) · [Codec](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX)

In **Tạo âm thanh**, choose VieNeu, assign a preset to each speaker and audition actual script lines. The installed SDK exposes 25 presets across three Vietnamese regions. Natural delivery comes from the preset. Speed is editable FFmpeg playback on the timeline. Changes preserve the generated 48 kHz WAV. Vietnamese automatic selection requires an installed runtime and a chosen narrator preset. Set any missing character assignments before generation. eSpeak remains available for explicit diagnostics and demo mode.

In **Sáng tác truyện**, add a beat with its narrative purpose and select the relevant production lines. **Tạo video** can bind each shot to a beat, line or manual time. Word offsets use verified script matches where available. Missing anchors interpolate between neighboring boundaries. Shot image generation supports individual shots and batches of missing or outdated artwork. Explicitly assigned reusable artwork is preserved. Rebuild timing after speech changes. Manual video clip placement and duration remain editable. The quality panel flags missing assets, unmatched speech, long holds, repeated artwork, uncovered beats and subtitle timing. The original script remains authoritative.

## Optional NVIDIA compute on Arch Linux

`./scripts/install-cuda.sh` installs user-space CUDA 12 libraries and ONNX Runtime GPU in a separate Python 3.12 environment. The measured installation occupies about 2.7 GiB. It reuses the existing VieNeu and Whisper model files. The NVIDIA system driver and the application's CPU environments are managed separately.

Open **Cài đặt → Công cụ cục bộ** to select the speech and subtitle devices independently. On the tested GTX 1650, **Tự chọn** uses VieNeu CPU FP32 and Whisper CPU INT8. For a fast subtitle draft, set **Thiết bị căn phụ đề → NVIDIA CUDA**. The locally qualified precision is `int8_float16`. Processing seven identical lines fell from 26.24 s to 18.96 s, with two additional recognition edits. The TTS CUDA experiments did not meet the production criteria. See the [GPU comparison](PROJECT_STATUS.md#gtx-1650-benchmark).

On another machine or after changing drivers, run calibration using an existing workspace with at least three short recorded lines.

```sh
.venv/bin/python scripts/calibrate_whisper.py "/path/to/workspace" --apply
```

Calibration reads the first chapter, runs each candidate once for warm-up and three times for measurement, and saves qualifying choices in the application data directory. A calibration that finds a throughput gain of at least 15% and no additional script edits on that chapter can enable automatic CUDA selection there. GPU library paths apply only to child processes. Each worker exits when its stage finishes. A checked CPU fallback option allows one retry with the same engine and records the switch in the task log. Existing speech WAVs can be reused across devices. Subtitle alignment caches distinguish CUDA precisions and preserve prior CPU cache compatibility.

## Speech, libraries and subtitles

- **eSpeak NG** runs offline and reports word positions during synthesis. The manifest stores word starts and script offsets. Voice mappings are persistent, and matching speech can share original files.
- **Piper** is optional. Supply a local `piper` executable and set `STORY_STUDIO_PIPER_DIR` to an absolute folder with paired `.onnx` and `.onnx.json` files. Choose the model filename stem for each voice. The Vietnamese VAIS1000 medium voice is about 63 MB plus the CPU runtime. The dataset carries attribution obligations. Audition names, tone and dialect before production. No voice weights are bundled. [Vietnamese voice and model card](https://huggingface.co/rhasspy/piper-voices/tree/main/vi/vi_VN/vais1000/medium)
- **Gemini TTS Free Tier** uses standard, single-utterance Gemini 3.8 Flash TTS. Google lists free standard input/output and supports Vietnamese, multiple voices and expressive directions. Quotas are specific to the AI Studio project. For optional use, inject `STORY_STUDIO_FREE_TTS_KEY` for an unbilled project and authenticate `gcloud` with permission to look up that key and read its project's billing status. Each synthesis checks the key's project and requires explicit disabled billing with no linked billing account. A failed read, free quota exhaustion or missing configuration stops the request. No batch API, billing setup or retry to another provider is implemented. The client accepts PCM audio and stores WAV. Free-tier data use and commercial-use conditions are subject to Google's terms. [Pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Speech](https://ai.google.dev/gemini-api/docs/speech-generation) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Terms](https://ai.google.dev/gemini-api/terms) · [Key lookup](https://cloud.google.com/api-keys/docs/reference/rest/v2/keys/lookupKey) · [Billing status](https://cloud.google.com/billing/docs/reference/rest/v1/projects/getBillingInfo)
- **Local libraries** are configured in **Thư viện tài nguyên → Thư viện trên máy**. Import individual authorized images, clips, ambience, sound effects and music, record their source/license and place them on tracks. The library root stays in application settings. The project contains its own copies. The browser lists up to 2,000 files.
- **Faster-Whisper** is optional for recorded/imported audio. Install its Python package in the app environment separately, place the multilingual small model in `~/.local/share/AIStoryStudio/models/whisper-small` or set `STORY_STUDIO_WHISPER_MODEL` to an absolute model directory. An invalid explicit setting appears in Settings and blocks alignment. Select a subtitle clip and **Căn lại bằng Faster-Whisper**. Rebuild audio timing after alignment. FFmpeg decodes mono 16 kHz audio for local CPU INT8 inference. Recognition can use up to eight character names from the selected segment. The alignment cache includes those names. The manifest retains observed words, times and mismatches. A multilingual small model is approximately 0.5 GB plus runtime and working memory. Recognition is matched to the original script and mismatches are flagged. No words are replaced in the manuscript. [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) · [Multilingual model](https://huggingface.co/Systran/faster-whisper-small)
- The timeline stores editable phrase captions. A render with subtitles also writes JSON, SRT and ASS. Measured eSpeak timing, offline ASR and estimated timing are labeled separately. Manual caption edits survive rebuilds for unchanged utterances. Two lines of around 42 characters and 17 characters/s are targets. Sub-200 ms accuracy has not been measured against human annotations.

## Files and interoperability

| Location | Contents |
| --- | --- |
| project.json | Schema version 1, project ID, title, language, ordered chapter IDs |
| story/ | Markdown manuscripts, outline, segment and line IDs, character and background profiles, accepted story memory |
| audio/ | Voice profiles, original recordings and imports, mixes, plan and audio timeline |
| visual/ | Original generated and imported visual assets grouped by category |
| editing/ | Storyboard, visual timeline, asset manifest, production requests and allowances, render settings, JSON/SRT/ASS captions and OTIO exports |
| output/ | Timestamp-independent unique MP4 exports |
| .studio/ | Editor state, job records, render logs, non-secret session references, recovery journal and snapshots |

Series use chapter ID directories under story, audio and editing. Shared media carry chapter and segment IDs. Time is represented in integer milliseconds. The Pydantic models in `backend/models.py` define the document format. The asset manifest records relative paths, SHA-256 hashes, duration, source, license, generation settings and dependencies. JSON and Markdown writes use temporary files, atomic replacement, a journal and file locks.

Close the project before moving the entire folder. Reopen it in the new location. ZIP exports include editable files and original assets. Extract the ZIP before opening it. Application settings and recent paths use the OS application data directory (normally `~/.local/share/AIStoryStudio` on Linux). The launcher binds to 127.0.0.1 and exchanges a single-use URL fragment for a window key and an HttpOnly cookie. Sensitive routes validate the window key and reject foreign hosts and origins. Filesystem selection uses native-dialog grants.

**Xuất OpenTimelineIO** writes relative media references, tracks, gaps and source ranges. Studio-specific effects, transforms, captions, clip gains and speed settings are included in clip metadata for inspection. The canonical format is the Studio JSON. Kdenlive documents native OTIO import/export since 25.04. Native Kdenlive playback equivalence and round-trip import into Studio have not been verified. Preserve the entire workspace when transferring a project. [Kdenlive interoperability](https://kdenlive.org/news/releases/25.04.0/)

## Samples and verification

The welcome screen can initialize either original Vietnamese sample in a folder you select. To create fully produced sample workspaces, use a new destination outside the source tree:

```sh
.venv/bin/python scripts/samples.py "$HOME/Personals/Video-gen/Story Studio demos" --render
```

The command creates a school horror OneShot and a two-chapter mystery Series, assigns voices, generates local audio, creates mock visuals, builds editable timelines and renders previews. Nonempty destination projects are refused.

```sh
uv pip install --python .venv/bin/python -r requirements-dev.txt
npm --prefix frontend run build
.venv/bin/python -m pytest -q
```

The Chromium test drives the production build and substitutes a temporary directory for the native folder picker. Other tests exercise file recovery, conflict detection, mock sessions, interruption, provider error handling, actual FFmpeg/FFprobe operations, targeted changes, OTIO parsing and portable project reopening. External account mutation and billable media requests are excluded from the automated suite.

## Voice Direction Engine

Audio Studio includes a reusable Voice Direction layer (`backend/voice_direction.py`) attached optionally to each spoken line (`Line.direction`). It separates canonical script/subtitle text from acting direction (`emotion`, `intensity`, `narrative_purpose`, `delivery`, `emphasis`, semantic `phrases`, pauses, tone-safe speaking rate, dynamics, inline VieNeu cues `[cười]` / `[thở dài]` / `[hắng giọng]`, and multi-take previews). Each provider reports both supported and unsupported controls explicitly via `/api/voice-direction/capabilities`, strips unsupported bracketed tags so acting notes are never spoken aloud, measures isolated speech edge silence before inserting pauses, and avoids pitch shifting to preserve Vietnamese lexical tones.

## Filmmaking Skills & Multi-Agent Toolchain

AI Story Studio ships a curated, audited collection of **22 project-level filmmaking skills** in `.agents/skills/` shared natively by both **Antigravity CLI** (`agy`) and **Codex CLI** (`codex`), documented with pinned revisions and licenses in [docs/production/skills-registry.md](docs/production/skills-registry.md).

- **Skill categories:** Screenwriting (`sw-*`), cinematic direction & continuity (`cinematic-shot-direction`, `storyboard-previsualization`, `character-design-continuity`, `editing-montage`, `lighting-direction`), voice acting & audio production (`performance-direction`, `dialogue-editing-adr`, `sound-design-foley`, `audio-mixing-mastering`, `music-supervision-scoring`, `captions-media-accessibility`), 2D animation & video finishing (`2d-character-rig-animation`, `motion-design-craft`, `ffmpeg-media-finishing`, `remotion-programmatic-video`, `remotion-render`), and QA (`generated-media-qa`).
- **Role separation:** Antigravity is the primary creative worker (`provider="agy"`, `useG1Credits=false`); Codex handles orchestration, development, troubleshooting, and independent QA review; local tools handle deterministic speech, alignment, lip-sync cueing, and rendering (see [AGENTS.md](AGENTS.md)).
- **Headless integration:** Because headless agent turns in `backend/agents.py` run in isolated workspaces with CLI tool/plugin discovery disabled for security, `backend/skills.py` safely injects bounded read-only excerpts of 1–3 role-matched skills per turn (prioritizing operational rules, checklists, and diagnostics over intro text) without executing third-party scripts or weakening sandbox/auth/quota guards. Inspect active skills via `GET /api/skills`.

## Cinematic V2 Capabilities (Active Speaker Focus, Rhubarb 2D Animation & Spatial Audio)

- **Rhubarb Lip Sync & Active-Speaker Guard (`backend/lipsync.py`, `GET /api/lipsync/status`, `POST /api/lipsync/analyze`):** Runs local `rhubarb -r phonetic -f json` strictly on isolated dialogue WAVs with SHA-256 + config-version caching (auto-invalidating when a speech take changes) and enforces narrative guards (`should_animate_mouth()`) so narration, off-screen dialogue, internal thoughts, and supernatural impersonations never animate the wrong character.
- **Limited 2D Character Animation & Active Speaker Focus (`backend/animator.py`):** Composites art-matched 2D cel-shaded mouth visemes (`A..H, X`, sampled from surrounding cheek skin tone and ink outlines), natural blinking, subtle breathing, and directional lamp-focus lighting directly in source pixel space BEFORE camera zoom/pan cropping (`0 px` mouth drift on camera motion), retaining FFmpeg as the primary 1080p/30fps renderer.
- **Cinematic Timing, Spatial Audio & Accessible Captions (`backend/timeline.py`, `backend/captions.py`, `backend/models.py`):** Supports backward-compatible `Line.pause_before_ms`, `Shot.anticipation_ms`, `Shot.reaction_hold_ms`, `Timeline.ending_hold_ms`, mono-compatible equal-power stereo `Clip.pan` (`-1.0..+1.0`), acoustic `Clip.perspective` (`outside_distant`, `bolt_resonance`, `room_close`), balanced two-line subtitle wrapping preventing orphan single-word second lines, and `captions.audit_cues()` reading-speed diagnostics.

## Workspace Architecture, Native Local Git & Editable Kdenlive Output Bundle

Every new AI Story Studio workspace is initialized with a standardized canonical layout (`story/`, `audio/`, `visual/`, `editing/`, `production/`, `qa/`, `review/`, `output/`, `.studio/`), `.gitignore`, `AGENTS.md`, `README.md`, and its own independent **Native Local Git** repository on branch `main` (strictly local: no remotes, no GitHub push, no Git LFS).

- **Automatic Version Management & Promote/Replace Lifecycle (`backend/git_service.py`, `backend/lifecycle.py`):** Centralized fail-closed policy preflight guards every Git mutation; manual editing sessions group changes and flush automatically on module switch, task start, restore, close, or `POST /api/work/git/flush`; production tasks isolate work on semantic working branches (`work/story/...`, `work/audio/...`, `work/video/...`) and checkpoint partial progress if interrupted. Replacement media candidates stay isolated until explicitly promoted (`POST /api/work/assets/{id}/promote`) or rejected (`POST /api/work/assets/{id}/reject`), removing unreferenced superseded files from the active tree only after verifying Git history preservation. Safe restore/revert preserves `.studio/quota-ledger.json` monotonically so rolling back history never resets AI generation counters.
- **Dependency-Based Freshness, Integrity & QA Gates (`backend/freshness.py`):** Evaluates Freshness (`CURRENT`/`STALE`/`UNKNOWN`), Integrity (`VALID`/`MISSING`/`MODIFIED`/`INVALID`), and Approval (`GENERATING`/`CANDIDATE`/`APPROVED`/`REJECTED`/`SUPERSEDED`/`FAILED`) independently, builds incremental regeneration plans (`GET /api/work/freshness/{cid}`), and guards QA sign-off (`POST /api/work/qa/approve`) with automatic `REOPENED` invalidation when reviewed inputs or outputs change.
- **Shared Project History UI (`frontend/src/HistoryPanel.tsx`):** Accessible from the sidebar, `Chỉnh sửa → Lịch sử dự án (Git)`, and the status bar without adding a fourth studio. Displays current branch, commit, edit-session flush, honest observed agent quota, pending files, diff previews, branch creation/switching/safe merge, milestone tags, safe restore/revert, and the 4-file Output Bundle + Freshness + QA card.
- **Centralized Compact Semantic Naming & Safe Reorganization (`backend/naming.py`, `backend/lifecycle.py`, `backend/relink.py`):** New media assets, `editing/compositions/`, `editing/subtitles/`, `.otio`, and `.zip` exports use compact Vietnamese ASCII filenames `short-content-HHhMM-DD-MM-YYYY.ext` (2–5 meaningful words, `<= 45` chars basename budget, `Asia/Ho_Chi_Minh`, collision suffix before timestamp, stripping directory/prompt/model/UUID/`v2`/`new`/`fixed` noise) organized into canonical `visual/{characters,backgrounds,props,scenes,animation,thumbnails}/` directories. `lifecycle.reorganize_assets()` renames/moves files safely while preserving Asset IDs, SHA-256 hashes, Kdenlive/review links, and audio freshness. Current editable configuration files (`project.json`, `story/manuscript.md`, `editing/timeline.json`, `visual/style.json`, etc.) keep stable non-timestamped paths.
- **Mandatory Single-Bundle 4-File Output & Editable Kdenlive Project (`backend/kdenlive.py`, `backend/timeline.py`):** Full movie exports stage and atomically publish synchronized `.wav` (lossless master), `.srt` (UTF-8 Vietnamese subtitles), `.mp4` (final H.264/AAC), and `.kdenlive` (multi-track editable Kdenlive 1.1 / MLT XML with portable file-relative paths, `xml_retain=1`, populated native editable `.kdenlive{<seq_uuid>}.ass` subtitle sidecar, visual look filter mapping, scene markers, and retained `editing/compositions/` for baked 2D animation shots) together in `output/` alongside v2 `output/bundle-manifest.json`, protecting external edits and keeping one active current bundle in `output/`. See [docs/architecture/workspace-git-kdenlive-architecture.md](docs/architecture/workspace-git-kdenlive-architecture.md).

## Current limitations

- The timeline editor uses clip selection and numerical properties. Previewing the actual composite or mix requires a preview render. Software H.264/AAC is the supported final encoder.
- Sound effects, ambience and music come from local imports. Per-shot methods support static images, FFmpeg motion and imported AI clips.
- The mock story fixtures are Vietnamese. Real agent instructions pass the chosen project language. Local eSpeak voices sound synthetic and voice/language coverage varies by platform.
- Codex streams lifecycle events and completed message items. Antigravity streams step progress and structured results. There is no interactive grant for shell or external tools. The app reviews structured creative changes.
- Quality checks combine structural checks, source-file checks, audio peak measurements and optional agent review. A model's continuity assessment still requires human review.
- Render jobs build a single FFmpeg graph. Very long compilations can reach OS argument-length, memory or input-stream limits. GPU acceleration and incremental render caching are pending. Smaller chapter or segment scopes are available.
- Cancelling an already submitted cloud request can stop local delivery while provider processing finishes. Unfinished local jobs are marked interrupted on reopening. A Flow batch only reserves a local estimate. The operator controls actual generations in Flow.

## Acceptance results on Arch Linux

The automated suite and live provider checks are reported separately in [PROJECT_STATUS.md](PROJECT_STATUS.md#production-and-verification). Sample inputs are bundled with the source. Generated workspaces, downloaded models, local credentials and rendered videos stay on the user's machine.
