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
