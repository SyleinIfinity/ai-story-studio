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

## 7. Final Hardening Operational Policies (Permanent)

- **AGY Orchestrator · Codex-First Quota-Aware Technical Execution:** For technical architecture, backend/frontend development, refactoring, testing, and independent reviews, Antigravity remains the orchestrator responsible for final acceptance, while prioritizing Codex subscription allowance while limiting-window headroom remains comfortably above ~10%. When Codex approaches ~10% remaining or hits a confirmed limit, cleanly hand technical execution back to Antigravity without losing work, fabricating quota percentages, or allowing uncontrolled simultaneous writes. Preserve AGY-first routing for creative filmmaking & image generation.
- **Native Git Growth Accepted:** `.git/` growth on local production workspaces is explicitly accepted by the user. Never prune Git history to shrink storage and never spend effort reconstructing pre-Git history.
- **Promote & Replace Resource Lifecycle (`backend/lifecycle.py`):** Candidate assets stay isolated until explicitly promoted or rejected. Promoting verifies the previous asset is preserved in Git history (`git_service.file_in_history`), switches active references, and removes unreferenced superseded files cleanly from the active working tree while keeping full history recoverable through Git.
- **Dependency-Based Freshness vs. Integrity vs. Approval (`backend/freshness.py`):** Always evaluate and display Freshness (`CURRENT` / `STALE` / `UNKNOWN`), Integrity (`VALID` / `MISSING` / `MODIFIED` / `INVALID`), and Approval (`GENERATING` / `CANDIDATE` / `APPROVED` / `REJECTED` / `SUPERSEDED` / `FAILED`) independently. Exclude unrelated docs (`README.md`), Git tags/commits, quota ledger, and disabled clips from false-positive staleness; automatically reopen QA approvals (`REOPENED`) whenever reviewed inputs or output/sidecar hashes change; refuse approving QA for missing, invalid, modified, or stale bundles.
