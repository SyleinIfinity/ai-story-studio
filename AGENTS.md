# AI Story Studio — Agent Routing, Filmmaking Skills & Production Rules

## 1. Division of Responsibilities (AGY-First & Free-Only)

- **Antigravity (`agy` CLI / `provider="agy"`):** Primary creative production worker. Handles story writing, screenplay structure, dialogue, character development, visual direction, storyboarding, image generation, thumbnails, voice performance direction, and creative revisions. When the active session is already Antigravity, perform creative tasks directly rather than spawning unnecessary nested sessions.
- **Codex (`codex` CLI):** Technical orchestrator, software developer, pipeline troubleshooter, and independent quality reviewer. Reviews screenplays, dialogue, visual continuity, voice acting, and renders using the shared filmmaking skills, and builds reusable app features (Audio Studio, Video Studio, animation, QA). **Never** make Codex the default bulk content-generation worker merely because filmmaking skills are installed.
- **Local deterministic tools:** VieNeu-TTS v3 Turbo (CPU FP32), Faster-Whisper Small (CPU INT8), FFmpeg/FFprobe, Rhubarb Lip Sync (when integrated), Python, and workspace/timeline processing.

## 2. Subscription, Quota & Cost Safeguards

- Use subscription authentication with `useG1Credits=false`. Check current quota before dispatching AI production jobs.
- **Zero extra spend:** No paid APIs, no Google Cloud Billing activation, no purchased credits, no overage, no quota bypass, no silent provider fallback, and no mock/eSpeak substitution in real productions.
- Keep project limits, target IDs, attempt counters, accepted assets, and prior work intact. Record actual CLI results, usage, conversation IDs, and verified artifacts.
- If Antigravity is unavailable, quota is exhausted, or subscription-only execution cannot be verified, pause AI dispatches, complete independent local work, and record the blocker.

## 3. Shared Project-Level Filmmaking Skills (`.agents/skills/`)

Canonical shared directory for both **Antigravity CLI** and **Codex CLI** (repo-relative):

`.agents/skills/`

Full provenance, licenses, and validation status live in `docs/production/skills-registry.md`.

### Skill Categories & Task-Based Selection (Keep Context Bounded)

Load **only 1–3 skills** matching the current scene, character, shot, or stage. **Never** load all skills into a single request.

1. **Screenwriting (`story`):** `sw-story-structure`, `sw-scene-craft`, `sw-dialogue`, `sw-character-conflict`, `sw-format-adaptation`
   - *Use for:* story arcs, openings, climaxes, endings, scene turns, subtext, natural Vietnamese dialogue, character motivation, foreshadowing/payoff, folklore adaptation.
2. **Cinematic Direction & Continuity (`visual`):** `cinematic-shot-direction`, `storyboard-previsualization`, `character-design-continuity`, `editing-montage`, `lighting-direction`
   - *Use for:* narrative shot framing (establishing, close-up, OTS, shot/reverse-shot, reaction, active speaker focus), storyboarding, character/prop/lighting continuity, transitions.
3. **Voice Acting & Audio Production — P0 (`audio`):** `performance-direction`, `dialogue-editing-adr`, `sound-design-foley`, `audio-mixing-mastering`, `music-supervision-scoring`, `captions-media-accessibility`
   - *Use for:* expressive Vietnamese voice direction, semantic phrasing, intentional pauses, takes/ADR, Foley, spatial sound, dialogue-first mixing, restrained scoring, subtitle readability.
4. **2D Animation & Video Finishing (`visual` / `render`):** `2d-character-rig-animation`, `motion-design-craft`, `ffmpeg-media-finishing`, `remotion-programmatic-video`, `remotion-render`
   - *Use for:* limited 2D character animation, expressions, blinking, viseme lip-sync, kinetic titles, FFmpeg finishing, and optional Remotion compositions.
5. **Quality Assurance (`quality`):** `generated-media-qa`
   - *Use for:* semantic visual-narration alignment, character/prop/lighting continuity, A/V sync, speaker identification, subtitle readability, and storytelling QA.

### Headless vs. Interactive Discovery

- **Interactive `agy` and `codex`:** Discover `.agents/skills/*/SKILL.md` directly when invoked inside this repository.
- **Headless application turns (`backend/agents.py`):** Run in isolated workspaces with tool/plugin discovery disabled for security. `backend/skills.py` safely loads bounded, read-only excerpts of up to 3 role-matched skills from `.agents/skills/` into `prompts/{role}/director.txt` without executing third-party scripts or relaxing sandbox/auth safeguards.

## 4. Production Quality Standards

- **Voice Acting (P0):** Distinguish speech intelligibility, Vietnamese lexical-tone accuracy, natural prosody, emotional performance, character voice consistency, and audio engineering quality. **Never** treat acceptable LUFS, WER, or clipping metrics as proof of convincing acting. Map every direction only to genuinely supported TTS controls (and never synthesize acting instructions as spoken text or pitch-shift Vietnamese tones).
- **Cinematic Direction:** Every shot must specify narrative purpose, visible characters, active speaker, focus subject, camera framing, character action, and continuity state rather than passively illustrating narration.
- **Visual Style:** Preserve each project's locked visual style (for *Then Cửa Giữ Hồn*: mature hand-drawn 2D cel-shaded cartoon style, clean outlines, adult proportions, zero embedded text). Preserve the three-studio architecture (Story Studio, Audio Studio, Video Studio).

## 5. Permanent Autonomous Quality Control Policy

Apply this mandatory 7-step improvement loop to every major production stage (screenplay, voice performance, visual style, character animation, storyboard/timing, application integration, and pilot/final renders):

1. **Define Quality Requirements:** State narrative/technical purpose, 1–3 relevant skills, continuity locks, and observable acceptance criteria before generating.
2. **Produce Candidate:** Never auto-accept the first generated output; isolate experimental variants outside canonical production paths.
3. **Evidence-Based Self-Review:** Inspect actual decoded frames, 400% facial crops, transcripts, timing data, and test results. Technical completion (exit code 0, passing unit tests, generated files) NEVER proves artistic quality.
4. **Independent Review (`codex exec -s read-only`):** Invoke Codex strictly read-only with bounded context and without anchoring bias for screenplay criticism, 400% animation/visual QA, technical architecture review, and pilot assessment. Never delegate bulk content generation to Codex or create AGY↔Codex loops.
5. **Resolve Findings:** Confirm root causes, implement fixes for valid findings, and justify rejected/deferred notes with concrete evidence.
6. **Re-Evaluate:** Re-render and inspect corrected outputs against the previous baseline within a bounded iteration budget (normally 2–3 substantive rounds). Never mark an unresolved P0 defect passed merely because iterations ended.
7. **Accept or Reject (15-Category 1–5 Rubric):** Score each category independently with evidence (`NOT ASSESSED` when agent tools cannot perceive a quality, e.g., subjective emotional speech listening). Zero unresolved P0 defects is mandatory.

### Versioned Style & Animation Propagation
- Lock `metadata.style_id` and `metadata.animation_profile` (`v2.1-sprite-expression`) in project metadata.
- Production rendering forbids silent fallback to rejected geometric procedural mouths (`forbid_procedural_fallback=True`).
- Whenever canonical visual or animation standards change, invalidate incompatible derived caches (`animated_shots/`), rebuild affected footage, and verify neighboring shots for consistency.
- Human review is a final creative gate (especially for subjective emotional speech), NEVER the primary defect discovery mechanism.

## 6. Permanent Workspace Architecture, Native Local Git & Kdenlive Output Bundle

These architectural rules apply to **every** AI Story Studio production workspace (not only *Then Cửa Giữ Hồn*):

### 6.1 Native Local Git (Mandatory, Local-Only)
- Every production workspace is its own independent local Git repository (`<workspace>/.git/`), strictly separate from the application source repository.
- **Strictly Prohibited:** `git lfs`, configuring `git remote` on production workspaces, pushing production data to GitHub or any remote server, modifying global `~/.gitconfig`, or auto-running `git reset --hard`, `git clean -fdx`, history rewrites, or forced branch deletes.
- **Automatic Checkpoints:** Group meaningful changes into descriptive local Git commits automatically (`story:`, `audio:`, `visual:`, `animation:`, `editing:`, `subtitles:`, `qa:`, `release:`). Never commit per keystroke; keep crash-safe autosave (`.studio/pending.json`) for uncommitted drafts.
- **Working Branch Policy:** `main` holds stable production state. Isolate significant creative, audio, animation, fix, experimental, or migration work on semantic working branches (`work/story/...`, `work/audio/...`, `work/video/...`, `fix/...`, `experiment/...`, `migration/...`) and merge into `main` only after quality checks pass. Never silently pick a binary asset version on merge conflict.
- **Safe Restoration & Quota Independence:** Restoring or reverting an older Git revision MUST be non-destructive (creating a protective checkpoint first when dirty) and MUST monotonically preserve `.studio/quota-ledger.json` (excluded from Git via `.gitignore` and `.git/info/exclude`) so rollback NEVER resets AI generation counters or quota history.

### 6.2 Standardized Workspace Structure & Centralized Naming
- Canonical layout: `story/`, `audio/`, `visual/`, `editing/` (including retained `editing/compositions/`), `production/`, `qa/`, `review/`, `output/`, `.studio/`, plus root `project.json`, `.gitignore`, `AGENTS.md`, `README.md`.
- Do not create full-project version directories (`v2/`, `v2.1/`), nested permanent workspaces under `review/`, or copies of application scripts inside `production/`.
- New media files MUST use centralized semantic naming (`backend/naming.py`): `noi-dung-HHhMM-DD-MM-YYYY.ext` (ASCII Vietnamese without diacritics, lowercase, hyphenated, 24h `Asia/Ho_Chi_Minh`, collision sequence `-02` before timestamp). Current editable config documents (`project.json`, `story/manuscript.md`, `editing/timeline.json`, etc.) keep stable non-timestamped paths.

### 6.3 Mandatory 4-File Final Output Bundle (`output/`) & Editable Kdenlive Export
- Every completed movie export MUST deliver all four validated files together in `output/` sharing one semantic stem and export timestamp, plus `output/bundle-manifest.json` (v2, recording pre-render `input_git_commit`, deterministic `input_fingerprints`, output & sidecar SHA-256 hashes, non-zero durations, and Kdenlive validation results):
  1. `<stem>-HHhMM-DD-MM-YYYY.wav` (lossless master audio mix matching video duration)
  2. `<stem>-HHhMM-DD-MM-YYYY.srt` (complete UTF-8 synchronized Vietnamese subtitles)
  3. `<stem>-HHhMM-DD-MM-YYYY.mp4` (final rendered video)
  4. `<stem>-HHhMM-DD-MM-YYYY.kdenlive` (genuinely editable multi-track Kdenlive 1.1 / MLT XML project with portable file-relative paths, `xml_retain=1` bin, independent audio/video/subtitle tracks, populated native editable `<stem>.kdenlive{<seq_uuid>}.ass` sidecar, and retained shot compositions in `editing/compositions/` for any baked 2D character animation — NEVER a single flattened MP4)
- **Single Current Bundle & Staged Atomic Publication:** Stage all deliverables first, validate Kdenlive (`melt` from `/`) and non-zero durations before atomic swap via sibling temp files + `os.replace`, roll back byte-for-byte on failure, protect externally modified files (auto-checkpointing external edits and blocking silent overwrite unless `force_replace_external=True`), and remove superseded bundle files from `output/` ONLY after verifying they are safely preserved in Git history.
- Clearly distinguish headless MLT (`melt`) verification from interactive Kdenlive GUI verification, and verify real decoded RGB frame + audio RMS equivalence (`kdenlive.compare_render_equivalence`).

## 7. Permanent Visual Standardization, Compact Naming & 5% Quota Policy

- **AGY Orchestrator · Codex-First Quota-Aware Execution (5% Threshold):** For technical architecture, backend/frontend development, asset inventory, filename normalization, relinking, refactoring, testing, and independent reviews, Antigravity remains the orchestrator responsible for final acceptance, while prioritizing Codex subscription allowance whenever all applicable limiting quota windows remain **`>= 5%`**.
  - Check real provider quota before substantial work, at work-package boundaries, and after quota errors — NEVER fabricate remaining percentages.
  - When Codex remaining allowance falls **`< 5%`**, preserve completed changes, create the appropriate checkpoint, record exact remaining quota + reset time + unfinished work, and **ask the user in concise Vietnamese** whether another independently authorized Codex account is available or whether to continue with AGY — pausing equivalent AGY execution until the user responds. The user authenticates through the official CLI workflow; never request passwords/tokens or auto-rotate accounts.
  - When executing on AGY, inspect actual AGY model pool limits; if the current model pool falls **`< 5%`**, switch only to another suitable authorized pool with independent remaining allowance (`useG1Credits=false`); if all suitable pools are nearly exhausted, checkpoint safely and stop with exact resume instructions.
  - Preserve AGY-first routing for creative filmmaking, visual QA, and image generation (`provider="agy"`, `useG1Credits=false`).
- **One Canonical Visual Style & Consistent Animation:** Lock one canonical `style_id` (e.g. `mature-2d-cel-v2.1`) and `animation_profile` (`v2.1-sprite-expression`) per production (`visual/style.json` + `visual/style-bible.md`). Enforce positive + prohibited negative style rules and reference provenance in `backend/media.py` / `backend/flow.py` / `prompts/visual/director.txt`. Never mix painterly/photorealistic/3D/chibi styles or reintroduce procedural oval mouths.
- **Compact Semantic Filenames & Canonical Visual Library (`backend/naming.py`, `backend/lifecycle.py`, `backend/relink.py`):** Format `short-content-HHhMM-DD-MM-YYYY.ext` (2–5 Vietnamese ASCII words, `<= 45` chars basename budget including timestamp/extension/collision suffix, preserving original creation timestamps; stripping directory/category/project/prompt/model/UUID/`v2`/`new`/`fixed` noise while keeping stable non-timestamped config docs and Kdenlive `.kdenlive{uuid}.ass` sidecars). Organize active visual assets under `visual/characters/<name>/`, `visual/backgrounds/`, `visual/props/`, `visual/scenes/<sXX>/`, `visual/animation/{mouth-sprites,facial-expressions}/`, `visual/thumbnails/`, and `editing/compositions/`. Use `lifecycle.reorganize_assets()` so renaming/moving preserves Asset IDs, SHA-256, Kdenlive/review links, and audio freshness.
- **Native Git Growth Accepted & Promote/Replace Resource Lifecycle (`backend/lifecycle.py`):** `.git/` growth on local production workspaces is explicitly accepted; never prune Git history. Regenerating replacements for already-assigned slots creates isolated `candidate` assets (`Generate → Candidate → Visual QA → Promote → Replace → Commit`); promoting verifies Git history preservation (`git_service.file_in_history`) before removing unreferenced superseded files from the active working tree.
- **Dependency-Based Freshness vs. Integrity vs. Approval (`backend/freshness.py`):** Always pass `root=w.root` to `build_fingerprints()` / `bundle_input_fingerprints()` and hash sprite packs location-independently so pure path renames never cause false animation/audio staleness. Evaluate Freshness (`CURRENT` / `STALE` / `UNKNOWN`), Integrity (`VALID` / `MISSING` / `MODIFIED` / `INVALID`), and Approval (`GENERATING` / `CANDIDATE` / `APPROVED` / `REJECTED` / `SUPERSEDED` / `FAILED`) independently; automatically reopen QA approvals (`REOPENED`) when reviewed inputs or outputs/sidecars change; refuse approving QA for missing, invalid, modified, or stale bundles.


## 8. Permanent General-Purpose Video Production & Continuous Improvement Rules

1. **General-Purpose, Non-Hardcoded Architecture:** AI Story Studio is a multi-genre, multi-style, multi-format video production platform — NEVER hardcode assumptions from *Then Cửa Giữ Hồn* (2D cel style, horror genre, 16:9 framing, character lip-sync, or character names) as global defaults. Always separate application rules, genre/style presets, project settings (`Metadata` + `resolve_production_profile`), scene requirements, and user choices.
2. **Adaptive Production Pipeline:** Only execute stages that serve the project's intent:
   - `input_mode="idea"` stores the idea cleanly and offers AI script expansion (`develop_idea`) instead of speaking the user's raw prompt aloud.
   - `content_type="explainer"` / `"documentary"` preserves factual narration without inventing fictional characters or facial lip-sync, and supports clean local editorial graphics (`backend/visual_cards.py`) alongside AI visuals.
   - `narration_mode="none"` / `content_type="visual_only"` skips TTS and Whisper completely, builds timed visual beats with aspect-safe captions (`max_line_for_canvas` = `24` for `9:16`, `32` for `1:1`, `42` for `16:9`), and renders synced silent/music videos cleanly.
3. **Independent Creator Mode & Single-Primary-Action Hierarchy:** Normal creators must be able to complete an entire real video inside Creator Mode (`Thiết lập`, `Giọng đọc`, `Nhạc nền`, `SceneInspector` AI/editorial/local visuals, `Trợ lý AI`, `Bản lưu`) without being forced into Expert Mode. Reserve `.cr-btn-primary` strictly for ONE primary action per active surface.
4. **Honest Evidence & Anti-Regression Verification:**
   - Never treat unit tests, 4-second clips, or placeholder slates as proof of final end-user video quality.
   - Historical export status (`draft_placeholders`, `integrity`, `freshness`) must strictly reflect the exported manifest, never mutated by later working-draft edits.
   - `kdenlive.validate_project()` must report explicit `melt_load_ok` and `melt_render_status` (`not_run` / `passed` / `failed`), and `bundle-manifest.json` must record dirty working trees (`<sha>-dirty-<hash>`) and relative `output/...` paths only.
   - Workspace lock conflicts (`filelock.Timeout`) must report a clear "already open in another window" message and NEVER fall into corrupt-project repair flows.
   - Follow the Continuous Improvement Loop (Experience → Inspect → Diagnose → Prioritize → Fix → Re-verify → Independent Adversarial Review) across multiple personas and viewports (`1366×768` and `1024×768`), keeping human acceptance explicitly separate from agent verification.
