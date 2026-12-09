# AI Story Studio — Curated Filmmaking Skills & Toolchain Registry

Canonical shared skill directory for both **Antigravity CLI (`1.5.27`)** and **Codex CLI (`0.174.0`)** (repo-relative):

```text
.agents/skills/
```

Every installed skill retains its `SKILL.md`, `references/`, audited helper scripts (if any), upstream `LICENSE` (+ `NOTICE` where applicable), and a machine-readable `PROVENANCE.json`.

---

## 1. Installed Skills (22 Curated Skills)

### Screenwriting (`story` — 5 skills)

Source: `https://github.com/jtydhr88/screenwriting-skills` · Pinned revision: `81110874ee98d4415f86efb8310e06b0e778e2d9` · License: **MIT** (skills; source book quotations governed by upstream `NOTICE`).

| Skill | Purpose | Local path | Dependencies | Agents / Environments | Stages | Validation |
|---|---|---|---|---|---|---|
| `sw-story-structure` | Story arcs, openings, climaxes, endings, pacing, beat sheets | `.agents/skills/sw-story-structure/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`story`) | Story outline, act pacing | **VERIFIED** |
| `sw-scene-craft` | Scene turns, suspense, delay, props, foreshadowing/payoff | `.agents/skills/sw-scene-craft/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`story`) | Scene design & revision | **VERIFIED** |
| `sw-dialogue` | Subtext, natural dialogue, character voice differentiation, anti-exposition | `.agents/skills/sw-dialogue/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`story`, `quality`) | Dialogue writing & polish | **VERIFIED** |
| `sw-character-conflict` | Character motivation, desire/misbelief, escalating conflict, consistency | `.agents/skills/sw-character-conflict/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`story`) | Character bible & arcs | **VERIFIED** |
| `sw-format-adaptation` | Folklore/literary adaptation, screenplay drafts, Asian/spec format | `.agents/skills/sw-format-adaptation/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`story`) | Folklore adaptation | **VERIFIED** |

*Known limitations:* Source theory references Western and Chinese dramaturgy; agents must adapt register and idioms to natural Vietnamese rather than translating dialogue literally.

---

### Cinematic Direction & Visual Continuity (`visual` — 5 skills)

Source: `https://github.com/calesthio/generative-media-skills` · Pinned revision: `8c85352d5d75d4dcbe58480bd138e37b9742bab1` · License: **MIT**.

| Skill | Purpose | Local path | Dependencies | Agents / Environments | Stages | Validation |
|---|---|---|---|---|---|---|
| `cinematic-shot-direction` | Shot framing (WS/MS/CU/OTS/SRS/reaction), active speaker focus, blocking | `.agents/skills/cinematic-shot-direction/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`visual`, `quality`) | Shot list & direction | **VERIFIED** |
| `storyboard-previsualization` | Shot-by-shot boards, animatic planning, prompt sheets, continuity checks | `.agents/skills/storyboard-previsualization/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`visual`) | Storyboarding & previs | **VERIFIED** |
| `character-design-continuity` | Recurring character face/costume/prop identity across multi-shot boards | `.agents/skills/character-design-continuity/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`visual`, `quality`) | Reference packs & image QA | **VERIFIED** |
| `editing-montage` | Narrative rhythm, J/L cuts, reaction cuts, transitions, montage theory | `.agents/skills/editing-montage/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`visual`) | Timeline pacing & editing | **VERIFIED** |
| `lighting-direction` | Motivated key/fill/practical light, color temperature, night readability | `.agents/skills/lighting-direction/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`visual`) | Visual look & continuity | **VERIFIED** |

*Known limitations:* Image generation itself (`backend/native.py`) runs with `--disable-slash-commands` and does not load skills directly; apply these skills upstream when authoring shot briefs and prompts.

---

### Voice Acting & Audio Production — P0 (`audio` — 6 skills)

Source: `https://github.com/calesthio/generative-media-skills` · Pinned revision: `8c85352d5d75d4dcbe58480bd138e37b9742bab1` · License: **MIT**.

| Skill | Purpose | Local path | Dependencies | Agents / Environments | Stages | Validation |
|---|---|---|---|---|---|---|
| `performance-direction` | Acting beats, objective/obstacle, emotional delivery, prosody, takes | `.agents/skills/performance-direction/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`audio`, `quality`) | Voice direction (P0) | **VERIFIED** |
| `dialogue-editing-adr` | Dialogue prep, room tone, take comping, breath/pause timing, ADR cueing | `.agents/skills/dialogue-editing-adr/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`audio`) | Dialogue comping & timing | **VERIFIED** |
| `sound-design-foley` | Foley, ambience, spatial cues, emotional sound design | `.agents/skills/sound-design-foley/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`audio`) | Ambience & SFX spotting | **VERIFIED** |
| `audio-mixing-mastering` | Dialogue-first mixing, ducking, LUFS/true-peak checks (`scripts/measure_loudness.py`) | `.agents/skills/audio-mixing-mastering/` | Python 3.12 + `ffmpeg` | Interactive `agy` + `codex`; headless `backend/agents.py` (`audio`, `quality`) | Mix & master QA | **VERIFIED** (`11/11` script tests passed) |
| `music-supervision-scoring` | Score spotting, restraint vs silence, cue sheets, rights-aware audio | `.agents/skills/music-supervision-scoring/` | None (Markdown) | Interactive `agy` + `codex`; headless `backend/agents.py` (`audio`) | Music & tension spotting | **VERIFIED** |
| `captions-media-accessibility` | Subtitle readability, CPS, line length, SRT/VTT validator (`scripts/validate_captions.py`) | `.agents/skills/captions-media-accessibility/` | Python 3.12 stdlib | Interactive `agy` + `codex`; headless `backend/agents.py` (`audio`, `quality`) | Subtitle QA | **VERIFIED** (`13/13` tests + live SRT check passed) |

*Known limitations:* Always map voice direction strictly to verified TTS controls (see `backend/voice_direction.py` capability matrix); never treat LUFS or WER metrics alone as proof of convincing Vietnamese acting.

---

### 2D Animation, Motion & Video Finishing (`visual` / `render` — 5 skills)

| Skill | Purpose | Source & Revision | Local path | License | Dependencies | Validation |
|---|---|---|---|---|---|---|
| `2d-character-rig-animation` | Layered 2D character rigs, expressions, blinking, viseme lip-sync, acting cycles | `calesthio/generative-media-skills` @ `8c85352d` | `.agents/skills/2d-character-rig-animation/` | MIT | None (Markdown) | **VERIFIED** |
| `ffmpeg-media-finishing` | FFmpeg encoding, scaling, concat, color/loudness finishing (`scripts/media_probe.py`) | `calesthio/generative-media-skills` @ `8c85352d` | `.agents/skills/ffmpeg-media-finishing/` | MIT | Python 3.12 + `ffprobe` | **VERIFIED** (`12/12` tests + live MP4 probe passed) |
| `motion-design-craft` | Easing, springs, read time for on-screen text, beat grids, anti-slop timing | `iamaanahmad/agents-video-editing-skills` @ `46b6dc3e` | `.agents/skills/motion-design-craft/` | MIT | None (Markdown) | **VERIFIED** |
| `remotion-programmatic-video` | Deterministic React/TS video compositions, sequences, audio sync | `iamaanahmad/agents-video-editing-skills` @ `46b6dc3e` | `.agents/skills/remotion-programmatic-video/` | MIT | Optional Node/Remotion | **VERIFIED** |
| `remotion-render` | Exporting Remotion videos, stills, and OpenTimelineIO timelines | `remotion-dev/skills` @ `95b307d6` | `.agents/skills/remotion-render/` | Remotion License (free for individuals / teams ≤ 3) | Optional Node/Remotion | **VERIFIED** |

---

### Quality Assurance (`quality` — 1 skill)

| Skill | Purpose | Source & Revision | Local path | License | Dependencies | Validation |
|---|---|---|---|---|---|---|
| `generated-media-qa` | Semantic visual-narration QA, continuity, A/V sync, report normalizer (`scripts/normalize_qa_report.py`) | `calesthio/generative-media-skills` @ `8c85352d` | `.agents/skills/generated-media-qa/` | MIT | Python 3.12 stdlib | **VERIFIED** (`7/7` script tests passed) |

---

## 2. Candidate Repositories Audited & Excluded Items

| Repository | Revision | Decision | Reason |
|---|---|---|---|
| `jtydhr88/screenwriting-skills` | `81110874ee98d4415f86efb8310e06b0e778e2d9` | **PARTIAL (5/27 installed)** | Installed core narrative/scene/dialogue/character/adaptation skills; excluded opera, sitcom, TV writers-room, and industry-business skills to keep context lean. |
| `calesthio/generative-media-skills` | `8c85352d5d75d4dcbe58480bd138e37b9742bab1` | **PARTIAL (14/153 installed)** | Installed provider-independent creative/audio/2D/FFmpeg/QA skills; excluded paid-API provider wrappers (`elevenlabs-*`, `suno-*`, `kling-*`, `sync-labs-*`) and 3D pipelines. |
| `iamaanahmad/agents-video-editing-skills` | `46b6dc3e4f8a5e2104d18ac13190d0d8a2fea932` | **PARTIAL (2/14 installed)** | Installed `motion-design-craft` and `remotion-programmatic-video` (MIT); skipped overlapping FFmpeg/mixing/QA skills already covered cleanly by `generative-media-skills`. |
| `remotion-dev/skills` | `95b307d6c8b2de01548b5c8f8a1e396c18c83bbd` | **PARTIAL (1/14 installed)** | Installed clean `remotion-render`; excluded `remotion-best-practices` mega-bundle (129 files including Stripe `remotion-license` checkout and Cesium/MapTiler API-key map skills). |
| `cajias/agentic-video-skills` | `204cefd08bbb87fd4681f1f2b0dccbc444a978c1` | **NOT INSTALLED** | Vendored plugin aggregator; `ai-video-storyboard` has no upstream license per `NOTICE`, and `cinematic-director` duplicates MIT `generative-media-skills`. |

---

## 3. Execution Environment Support Matrix

| Environment | Discovery mechanism | Support status | Notes |
|---|---|---|---|
| **Interactive Antigravity CLI (`agy 1.5.27`)** | Native upward scan of `.agents/skills/*/SKILL.md` | **VERIFIED** | Confirmed all 22 skills discovered (conversation `0a792b14-e332-4f64-8d83-e0101d748762`, `useG1Credits=false`). |
| **Interactive Codex CLI (`codex 0.174.0`)** | Native upward scan of `.agents/skills/*/SKILL.md` | **VERIFIED** | Confirmed all 22 skills discovered (session `01a258d8-79e2-7372-abdf-a76d245da530`, read-only sandbox). |
| **Headless App Agents (`backend/agents.py`)** | `backend/skills.py` bounded read-only loader (`1–3` role-matched skills, `<= 4200` chars) | **VERIFIED** | Runs in isolated `DATA/runs/<project>/<role>` with CLI tools/plugins disabled; safe loader injects audited skill excerpts without executing scripts or relaxing sandbox/auth/quota guards. Exposed via `GET /api/skills`. |
| **Headless Native Image (`backend/native.py`)** | Disabled (`--disable-slash-commands`, isolated temp dir) | **NOT SUPPORTED (INTENTIONAL)** | Image generation receives pre-authored shot prompts from storyboard/visual direction stages; keeps image turns single-call and strictly bounded. |

---

## 4. Complementary Local Tools & MCP Policy

### Rhubarb Lip Sync — P0 (**INSTALLED & VERIFIED**)
- **Source & Version:** `DanielSWolf/rhubarb-lip-sync` **`v1.14.0`** (MIT License).
- **Install path:** `~/.local/share/AIStoryStudio/providers/rhubarb-lip-sync/rhubarb` (isolated user data dir, zero system/venv impact).
- **Live Vietnamese WAV test:** Verified with `rhubarb -r phonetic -f json` on authorized dialogue WAV `s08-l05` (*Then Cửa Giữ Hồn*, 48 kHz, `2.64 s`) → produced **21 timed phonetic mouth cues** (`X, A, B, C, D, E, F`) matching speech onset/offset (`0.06s`–`2.59s`).
- **Distinction:** Verified output is **phonetic viseme cue timing** (superior to amplitude flapping), NOT yet animated character footage (requires layered 2D mouth/eye sprites composited at 30 fps in a future Video Studio layer).

### Remotion — P1 (**EVALUATED — NOT INSTALLED IN APP RUNTIME**)
- **License:** Free for individuals and for-profit organizations with **≤ 3 total headcount** (all features unlocked, no watermark); paid Company License required at 4+ headcount.
- **Compatibility:** Compatible with local Node `v26.13.1`, npm `12.2.3`, React + TypeScript stack, and CPU rendering (uses bundled headless Chromium).
- **Recommendation:** Keep **FFmpeg** as the primary deterministic video renderer (low RAM, proven 1080p30 chunked pipeline). Use Remotion selectively in an isolated composition package ONLY when adding layered React-driven 2D character rigs, kinetic title sequences, or viseme-driven mouth overlays (skills `remotion-programmatic-video` and `remotion-render` are already installed).

### ACE-Step 1.5 — P2 (**EVALUATED — NOT INSTALLED**)
- **Source & License:** `ACE-Music/ACE-Step-1.5` (**MIT License**).
- **Hardware fit (`GTX 1650 4 GB VRAM`, `15 GiB RAM`):** Falls in Tier 1 (`≤ 4 GB VRAM`); XL (4B) DiT is unsupported. Standard/turbo requires aggressive CPU+DiT offload + INT8 quantization, batch size 1, taking several minutes per track over PCIe.
- **Recommendation:** **NOT INSTALLED** at this stage; avoid multi-GB model downloads until custom AI scoring is explicitly prioritized over restrained procedural ambience/Foley.

### MCP & Plugin Policy (**VERIFIED — NO NEW THIRD-PARTY MCP ADDED**)
- Both `agy` and `codex` already expose local headless `playwright` MCP.
- No additional third-party MCP servers were enabled: local CLI binaries (`ffmpeg`, `ffprobe`, `rhubarb`, `vieneu`, `faster-whisper`) and audited Python skill scripts already provide deterministic media inspection, loudness, caption validation, and lip-sync without expanding filesystem/shell/OAuth attack surface.
