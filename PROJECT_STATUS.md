# Project status

AI Story Studio is a working local production application for Arch Linux. React and TypeScript provide the Vietnamese interface. A loopback FastAPI backend manages user-selected folders and compiles editable timelines into FFmpeg renders. JSON, Markdown and original media are the project records.

## Production and verification

| Area | Implemented and exercised |
| --- | --- |
| Story | OneShot and Series workspaces, manuscripts, profiles, story memory, segmentation, manual editing and review of agent proposals |
| Audio | Persistent speaker mappings, reusable speech files, local libraries, per-line regeneration, measured durations, mixing and editable subtitles |
| Video | Storyboards, static and moving illustrations, imported motion clips, editable tracks, render previews, H.264/AAC output and OTIO export |
| Project recovery | Atomic writes, snapshots, conflict detection, interrupted task recovery, moving and reopening workspaces |

The baseline frontend production build succeeded and all 38 baseline tests passed on Arch Linux. The suite covers a Chromium workflow through playback and reopening, real FFmpeg rendering, workspace portability, provider failure paths, local Flow asset matching and targeted regeneration. It uses temporary folders and provider fixtures. Run the build and tests using the commands in the [README](README.md#samples-and-verification).

A separate live acceptance run produced the 67.075-second Vietnamese OneShot *Chiếc thẻ thư viện* at 1920 × 1080 and 30 fps. It used two Codex images, four offline speech files and 19 captions. Editing a caption, rendering again and reading back the OTIO export succeeded. Generated workspaces and outputs are kept outside this source repository. The bundled demo JSON files and school illustration support the sample workflow and tests.

## Providers and costs

| Provider | Verified capability and limits |
| --- | --- |
| Codex CLI | ChatGPT sign-in, structured text, streaming progress, session continuation, cancellation and native PNG generation with a reference image. The adapter checks subscription quota before production. |
| Antigravity CLI | Replaced Gemini CLI for new sessions. Google sign-in status, quota checks, structured headless output, continuation and cancellation were exercised. Legacy Gemini session records remain readable. Native generation and reference variation both returned JPEGs through the production route in the December 8 retest. The earlier HTTP 503 explicitly reported no server capacity for `gemini-3.1-flash-image`. The successful turns did not identify an image model. Native video output remains unverified. |
| Google Flow | Manual browser generation with a local request queue. Batch estimates, approval, credit limits and matching downloaded media to shots are tested with local files. Live Flow generation and account balances were not tested. |
| eSpeak NG | Verified offline Vietnamese speech and word-start events. Voice quality is synthetic. |
| Gemini TTS Free Tier | Implemented a per-request check that the key belongs to a project with billing explicitly disabled. Blocking and PCM handling were tested with fixtures. Live synthesis remains unverified. |
| VieNeu v3 Turbo | Offline CPU FP32 production adapter with preset discovery, persistent voice assignment, preview, per-line caching and cancellation. Human listening review is open. |
| Piper | Optional local voice adapter. Vietnamese production quality remains unverified. |
| Faster-Whisper | Vietnamese CPU INT8 inference, script matching, cached alignment and partial regeneration verified with real eSpeak audio. See measurements below. |
| Mock provider | Explicit development and demo mode. Production has no automatic mock fallback. |

Existing assets and local processing take precedence. Subscription use requires available quota. Flow credit-consuming batches require project allowance and approval. Missing or unverified free access stops the affected operation. The application blocks paid API generation and does not purchase credits or enable billing.

## Real media acceptance, 8 December 2026

- The authenticated Antigravity 1.5.25 backend produced a corridor illustration and a fog variation using the first image as reference. Both decoded as 1376 × 768 JPEGs. Their workspace hashes matched the original CLI artifacts. The doors, arches and viewpoint were recognizable in both images. The earlier capacity error did not recur. Two image requests, zero application retries and zero paid API calls. The CLI reported positive quota and confirmed credit overages were off. Billing statements and per-request credit counts were unavailable.
- The backend stored both images on storyboard shots, rendered a 21.200 s H.264/AAC scene at 1280 × 720, reopened the workspace and rendered it again. Both outputs decoded fully. The local job runner reported image progress. Cancellation was exercised before image dispatch and against a running, read-only CLI process. Remote cancellation after submission and exhaustion of a live account quota remain unverified.
- Faster-Whisper 1.2.1 loaded the installed multilingual small model locally. CTranslate2 reported CPU `int8_float32`. PyAV 19.0.2 rejected the decoder argument used by this Faster-Whisper release. FFmpeg now supplies mono 16 kHz samples. The local speech detector, fixed-temperature decoding and word timestamps were exercised on an existing narration and five scene utterance versions.
- Across 35.201 s of synthetic Vietnamese speech, decoding and inference took 34.313 s (RTF 0.975), or 48.229 s including worker startup and model loading. Normalized word edit distance was 97 across 102 script tokens (95.1% WER). For example, the model heard “Mình ơi” for “Minh ơi”. Fourteen matched tokens had comparable eSpeak onset events. Twelve were within 200 ms and median absolute error was 55 ms. These are synthesizer reference events for matched words only. Human-annotated acoustic accuracy remains unmeasured.
- The final scene had four utterances and eight editable captions. One caption began at a matched Whisper timestamp. Seven had estimated starts, including interpolation from matched words. All were flagged for review and kept the script, punctuation and accents. All fit within two lines, 42 characters per line and 13.70 characters/s, with no overlap or speech-duration overrun. JSON/SRT/ASS export, manual editing, cache hits and regeneration of one changed line were exercised. eSpeak's own timing events remain preferable for its synthesized voices.

## Production quality upgrade, 8 December 2026

All 50 automated tests passed in 82.02 s. The production frontend built in 1.60 s. In a separate live Chromium run, Audio Studio reopened a copy of the new workspace, restored three assigned voices, listed 25 presets per speaker, played a newly generated voice preview, and displayed seven storyboard shots. The offline review page played and sought through all three MP4s and ten comparison WAVs.

On a Core i5-10300H (4C/8T, AVX2, 15 GiB RAM), the isolated Python 3.12 runtime used ONNX Runtime 1.24.4. The application kept its own ONNX Runtime 1.32.0 and Faster-Whisper 1.2.1. SDK revision `e5013a1`, v3 Turbo backbone `b5daee7`, codec `ceff0d0`. Full revisions are pinned in `scripts/install-vieneu.sh`. The CPU lacks the upstream INT8 VNNI target. The subsequent GTX 1650 benchmark is recorded below. The SDK, model and codec are Apache-2.0. Dependency notices are retained in the isolated installation, including ONNX Runtime (MIT) and soxr (LGPL-2.1-or-later). Offline generation was exercised in a network-isolated namespace.

Five identical Vietnamese inputs covered narration, two speakers, a climax and mixed spelling, digits and English. Error counts use Levenshtein distance on Unicode word-character runs, NFC case-folded, with punctuation excluded, accents and literal numerals retained. This approximates Vietnamese syllable error, and includes ASR errors.

| Engine | Generated seconds | Synthesis seconds | RTF | Peak RSS | Output | Edits / 114 |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| eSpeak NG | 35.72 | 0.26 | 0.007 | 56.6 MiB | 22.05 kHz, 1,575,564 bytes | 100 (87.7%) |
| VieNeu v3 Turbo | 30.96 | 23.12 | 0.747 | 1,422 MiB | 48 kHz, 2,972,380 bytes | 20 (17.5%) |

VieNeu startup added 3.12 s. eSpeak time includes per-utterance process startup. Both sets had zero full-scale clipped samples. VieNeu errors included 17 substitutions and three deletions. eSpeak had 94 substitutions, four deletions and two insertions. Clear natural-language VieNeu inputs scored 11/88 (12.5%). Names, regional dialogue and mixed spelling remain difficult. The sub-10% target is open. A larger multilingual Whisper checkpoint is a candidate for a future controlled ASR comparison. Sub-200 ms accuracy requires acoustic reference annotations. [Compatible medium model](https://huggingface.co/Systran/faster-whisper-medium)

| Scene | Duration | Script tokens/min | Shots / distinct images | Caption starts from Whisper | Uncertain captions |
| --- | ---: | ---: | --- | --- | --- |
| Preserved eSpeak baseline | 21.20 s | 161 | 2 / 2 | 1 of 8 | 8 |
| A, identical accepted lines | 14.41 s | 237 | 4 / 4 | 7 of 8 | 4 |
| B, new seven-beat scene | 35.40 s | 225 | 7 / 7 | 15 of 19 | 13 |

Both new renders were reopened, decoded and played in Chromium at 1080p30 H.264/AAC. A measured −15.88 LUFS / −1.47 dBTP. B measured −16.14 LUFS / −1.48 dBTP, with narration, dialogue, original school ambience, footsteps, hinge, chalk and suspense music on five editable tracks. The deliberately held opening in B lasts 7.24 s. Eight B captions exceed 17 characters/s. None overlap. With identical source WAVs, supplying the two local character names reduced B from 26/133 recognition edits to 20/133 (15.0%). The last line then began with the intended “Minh ơi”. Some names and the phrase “qua ô kính đi” remain misrecognized. In the chair shot the model composed the chairs in a corridor-like space. Check location continuity, regional diction, cue readability and subjective voice quality before release.

The live image run submitted one Antigravity turn (capacity HTTP 503) and eight Codex image turns (seven accepted PNGs, one missing artifact). No cloud speech calls, paid API calls or purchases. The separate acceptance folder contains `review.html`, both editable workspaces, raw comparison WAVs, recognized words, per-shot timings and JSON/SRT/ASS. Cached realignment, isolated voice preview, single-line regeneration with unrelated original hashes intact and terminating a live offline worker passed. Downloaded weights and acceptance media are outside Git.

## GTX 1650 benchmark

The final regression run passed all 57 tests in 73.23 s. The frontend production build completed in 2.58 s.

Arch Linux, i5-10300H (4C/8T), 15 GiB RAM, GTX 1650 (SM 7.5, 4096 MiB, 3724 MiB initially free), driver 620.73.04 and CUDA driver capability 13.5. The existing app venv lacked cuBLAS 12. A separate Python 3.12 environment supplied CUDA runtime 12.8.90, cuBLAS 12.8.4.1, cuDNN 9.10.2.21 and ONNX Runtime GPU 1.24.4. Faster-Whisper 1.2.1 used CTranslate2 4.9.2 and the existing multilingual Small weights. Installation pins are in `scripts/install-cuda.sh`. [ONNX Runtime CUDA requirements](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html) · [CTranslate2 installation](https://opennmt.net/CTranslate2/installation.html)

Each row includes one warm-up followed by three runs of five Vietnamese utterances. Load and first inference are separate. TTS timings cover new 48 kHz mono PCM takes. ASR timings use identical 29.92 s input per run. RSS is peak process memory over the short and sustained workloads. VRAM is sampled process memory. CPU utilization uses 100% per logical core. GPU utilization is device-wide. The error column counts normalized script-token edits across 342 tokens. TTS error includes the reference recognizer's errors.

| Engine and placement | Load / first (s) | Warm mean (s) | RTF | Speedup by RTF | Peak RSS / VRAM (MiB) | CPU mean / GPU peak | Edits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| VieNeu CPU FP32 | 4.20 / 12.70 | 51.50 | 1.699 | 1.00× | 1444 / 0 | 602% / — | 60 |
| VieNeu CUDA FP32 | 3.62 / 10.85 | 41.45 | 1.335 | 1.27× | 1097 / 1692 | 632% / 28% | 75 |
| VieNeu CPU backbone, CUDA codec | 3.99 / 13.97 | 46.53 | 1.486 | 1.14× | 1888 / 454 | 661% / 17% | 70 |
| Whisper CPU INT8 | 0.68 / 4.25 | 12.36 | 0.413 | 1.00× | 1446 / 0 | 400% / — | 63 |
| Whisper CUDA FP32 | 0.82 / 1.68 | 5.27 | 0.176 | 2.35× | 1271 / 1600 | 161% / 98% | 72 |
| Whisper CUDA FP16 | 0.39 / 4.58 | 16.04 | 0.536 | 0.77× | 938 / 930 | 120% / 100% | 72 |
| Whisper CUDA INT8_FLOAT16 | 0.73 / 1.60 | 5.07 | 0.169 | 2.44× | 969 / 610 | 164% / 99% | 66 |

- Stock VieNeu 3.8.7 with the ONNX CUDA device argument profiled 245,457 CPU kernels and zero CUDA kernels. Explicit CUDA placement produced 230,151 CUDA kernel events alongside 95,762 CPU events. Codec-only placement produced 6,180 CUDA events. The installed FP32 graphs have no supported FP16 selection. No new checkpoint was downloaded. [VieNeu SDK](https://github.com/pnnbao97/VieNeu-TTS) · [v3 Turbo model](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo)
- Sustained TTS produced 185.36 / 186.32 / 185.60 s of consecutive speech in 326.85 / 244.54 / 235.66 s (CPU / CUDA / codec-only). All completed. Short TTS recognition error was 17.54% / 21.93% / 20.47%. Across 15 WAVs per configuration, all had three deletions, with zero / one / two insertions and no detected adjacent repeats or full-scale clipping. Full CUDA exceeded the preselected three-percentage-point error tolerance. Codec-only missed the 1.15× short throughput threshold. Production retains CPU FP32. The earlier single CPU take at RTF 0.747 was not reproduced. Subjective quality needs a listening comparison.
- Sustained ASR used the same 185.36 s recording. CPU / CUDA FP32 / FP16 / INT8_FLOAT16 took 57.38 / 24.26 / 56.22 / 20.07 s, with 64 / 61 / 61 / 67 edits per 733 tokens. For the short matched words, all CUDA modes had median onset difference 0 ms and maximum 140 ms versus CPU. Absolute acoustic timing accuracy remains unmeasured.
- On seven identical original production WAVs, CPU and CUDA INT8_FLOAT16 took 26.24 and 18.96 s with 20 and 22 edits per 133 tokens. CUDA is available by explicit selection for drafts. Auto retains CPU here. Two separately resynthesized seven-shot scenes took 55.21 and 48.79 s for speech plus alignment. Both reopened, decoded, played and sought successfully at 1080p30 H.264/AAC with 19 editable captions. Six caption starts remained estimated in each render, with 13 and 15 uncertain captions.
- In a sequential GPU-only experiment, VieNeu and Whisper peaked at 1386 and 480 MiB on one dialogue line. Both released their allocation before the next stage. A live Whisper cancellation released the GPU process. A separate GPU initialization failure triggered one explicitly enabled CPU retry and a visible task notification. The production UI saved independent device settings. All media was generated locally using existing models and illustrations.
- On the test machine, `~/Personals/Video-gen/Story-Studio-GPU/review.html` plays both MP4s and compares WAVs. The adjacent `summary.json`, `shared-speech-*.json`, telemetry, transcripts and editable scene folders retain individual runs. Use `repeat.sh /new/output/directory` from that folder to repeat the isolated benchmarks.

## Voice Direction Engine (Audio Studio upgrade)

- Added a reusable Voice Direction Engine (`backend/voice_direction.py`, models `VoiceDirection` / `PhraseDirection` on `Line`, upgraded `backend/vieneu_worker.py`, `backend/vieneu.py`, `backend/media.py`, `backend/api.py`, and the existing Audio Studio UI in `frontend/src/Production.tsx`).
- Separates canonical script/subtitles (`Line.text`) from creative acting instructions (`delivery`, `emotion`, `intensity`, `narrative_purpose`, `emphasis`, semantic `phrases`, `cue`, `speaking_rate`, `pause_before_ms`, `pause_after_ms`, `gain_db`, `takes`, `phoneme_overrides`, `timbre`).
- Exposes an honest per-provider capability matrix (`GET /api/voice-direction/capabilities` and `/api/home` `media_policy.voice_direction`):
  - **VieNeu-TTS v3 Turbo (SDK 3.8.7, ONNX CPU FP32, Apache-2.0):** Empirically verified support for 25 presets, three inline non-verbal cues (`[cười]`, `[thở dài]`, `[hắng giọng]`), sampling controls (`temperature` calibrated default ceiling 0.88, `top_k`, `top_p`, `repetition_penalty`, `seed`), `phoneme_dict`, semantic phrase splitting, measured edge-silence pause stitching, and pitch-safe FFmpeg `atempo`/gain/EQ. Unsupported controls (free-form acting instructions, SSML, deprecated `style` token, pitch shifting) are explicitly flagged rather than silently faked; unsupported bracketed tags are stripped before synthesis so they are never spoken aloud.
  - **Gemini TTS (`free-tts`):** Maps natural-language delivery/emotion/emphasis instructions when an unbilled project key is verified via `gcloud`; flags VieNeu-only inline cues as unsupported.
  - **Piper / local eSpeak:** Explicitly report lack of emotion/delivery control.
- Supports multi-take preview and comparison (`voice-preview` with `line_id`, `direction`, `takes`) and selective single-line regeneration without modifying existing audio assets or breaking legacy workspaces (`Line.direction` defaults to `None`).
- Verified by `65 passed` in `.venv/bin/pytest -q` (including 6 new tests in `tests/test_voice_direction.py`) and clean `npm --prefix frontend run build`.

## Filmmaking Skills & Complementary Local Toolchain

- Installed **22 curated, audited filmmaking skills** into the canonical shared directory `.agents/skills/` (MIT + official `remotion-render`), with full provenance, pinned revisions, and licenses recorded in `docs/production/skills-registry.md` and routing/selection rules documented in `AGENTS.md`.
- Verified live discovery of all 22 skills in both **Antigravity CLI (`1.5.27`)** and **Codex CLI (`0.174.0`)**, plus bounded headless role-based injection via `backend/skills.py` (`<= 3` skills / `<= 4200` chars per turn in `backend/agents.py`, read-only `GET /api/skills`, zero script execution, all sandbox/auth/quota guards preserved).
- Verified all 4 bundled skill Python helper test suites (`measure_loudness`, `validate_captions`, `media_probe`, `normalize_qa_report`) and new `tests/test_skills_integration.py`.
- Evaluated complementary local tools:
  - **Rhubarb Lip Sync `v1.14.0` (MIT):** Installed in `~/.local/share/AIStoryStudio/providers/rhubarb-lip-sync/` and verified with `-r phonetic -f json` on a real 48 kHz Vietnamese dialogue WAV from *Then Cửa Giữ Hồn* (`21` timed viseme cues `X, A..F`).
  - **Remotion:** Verified free commercial license eligibility for individuals/teams ≤ 3 and compatibility with Node 26 / React / TS; kept optional alongside the primary FFmpeg renderer.
  - **ACE-Step 1.5 (MIT):** Evaluated for GTX 1650 4 GB VRAM (Tier 1 heavy CPU offload + INT8, multi-minute generation); not installed yet.
- Completed a read-only skills-driven production quality review and prioritized improvement plan for *Then Cửa Giữ Hồn* in `docs/production/then-cua-giu-hon-quality-review.md`.

## Cinematic Production Upgrade V2 (9 December 2026)

- **Headless Skill Excerpt Prioritization (`backend/skills.py`):** Upgraded `extract_excerpt()` to prioritize operational headings (checklists, diagnostics, constraints, workflows) within the bounded `<= 4200` char budget instead of naive prefix truncation.
- **Active Speaker Focus & Rhubarb Limited 2D Animation (`backend/lipsync.py`, `backend/animator.py`, `backend/models.py`, `backend/api.py`, `frontend/src/types.ts`):** Added backward-compatible speaker/focus/animation fields on `Line`, `Shot`, `Clip`, and `Timeline`; integrated local Rhubarb Lip Sync `v1.14.0` (`-r phonetic -f json`, SHA-256 cached, `GET /api/lipsync/status`, `POST /api/lipsync/analyze`) with strict `should_animate_mouth()` guards blocking narration, off-screen speech, impersonations, and wrong characters; built a PIL+FFmpeg 2D limited-animation compositor painting skin/ink-matched cel-shaded visemes, natural blinking, breathing, and directional speaker focus prior to camera cropping (`0 px` drift).
- **Cinematic Timing, Spatial Stereo Sound & Captions (`backend/timeline.py`, `backend/captions.py`):** Added pre-speech anticipation (`pause_before_ms`, `anticipation_ms`), intentional closing hold (`ending_hold_ms`), mono-compatible equal-power stereo panning (`pan`), acoustic perspective DSP (`outside_distant`, `bolt_resonance`, `room_close`), balanced 2-line caption wrapping preventing orphan single-word second lines, and `audit_cues()` CPS verification.
- **Verification:** **`75 passed`** in `.venv/bin/python -m pytest -q` (69 prior + 6 new tests in `tests/test_cinematic_v2.py`) and clean `npm --prefix frontend run build` (`tsc --noEmit && vite build`). Applied directly to *Then Cửa Giữ Hồn* V2 Pilot (Phases 0–11; full V2 speech replacement & render await human listening approval).

## Cinematic Refinement V2.1 — Autonomous QA, Hand-Drawn Sprite Animation & Independent Codex Review (9 December 2026)

- **Canonical Hand-Drawn 2D Sprite Animation (`backend/animator.py`, `backend/models.py`):** Replaced rejected V2 procedural PIL geometric mouth ovals with `AnimationProfile("v2.1-sprite-expression")` using character-specific hand-drawn mouth sprite packs (`closed`, `narrow`, `open`, `round`, optional `wide`), perimeter skin-lighting normalization, feathered alpha blending, genuine closed resting face plates (`resting_mouth_state="source_open_needs_plate"`), EMA-smoothed brow micro-expression, zero camera-shift breathing (`enable_camera_shift_breathing=False`), and strict `forbid_procedural_fallback=True` enforced at the production render entrypoint.
- **Full End-to-End Application Integration (`backend/timeline.py`, `backend/lipsync.py`, `backend/media.py`, `backend/voice_direction.py`, `frontend/src/Production.tsx`):**
  - Wired `_resolve_animated_shot_video()` with atomic SHA-256 derived animation caching directly into `timeline.compile_render()` / `timeline.render()`, supporting trimmed audio (`source_in_ms`), playback `speed`, multi-shot lines, partial shot renders, anticipation, full 3+ keyframes & FFmpeg editorial effects applied post-compositing (`0 px` mouth drift), and multi-chapter `(cid, id)` Series safety.
  - Wired `pause_before_ms`, `anticipation_ms`, `reaction_hold_ms`, `j_cut_ms`, `l_cut_ms`, `ending_hold_ms` (extending final `V1` clip + `tpad=stop_mode=clone` for zero blank `#11141a` last-frame flash), named spatial stereo presets (`room_door_left`/`room_bed_right`), `lipsync.resolve_dialogue_source()` (preserving explicit `"narration"` verbatim while safely resolving unset legacy dialogue), and `voice_direction.screen_take_technical()` separating objective technical screening from subjective performance (`NOT_ASSESSED_BY_TECHNICAL_SCREEN`).
  - Wired functional controls across existing Story/Audio/Video Studios in `frontend/src/Production.tsx` (preserving the 3-studio architecture; zero decorative stubs).
- **Permanent Autonomous QA Policy (`AGENTS.md`):** Codified the 7-step Autonomous QA Loop (Define → Produce → Self-Review → Independent Read-Only Codex Review → Resolve → Re-Evaluate → 15-Category Rubric) and versioned style/animation propagation rules.
- **Independent Codex Reviews & Verification:** Completed 4 independent read-only Codex CLI reviews (Screenplay #1, 400% Animation Crops #2, Technical Architecture #3, Pilot V2.1 Decoded Render #4), resolving all confirmed visual, narrative, timing, and technical findings across 3 pilot render iterations. **`79 passed`** in `.venv/bin/python -m pytest -q` (including real-fixture E2E `tests/test_v21_e2e.py`) and clean `npm --prefix frontend run build` (`1.91 s`). Pilot V2.1 (`121.90 s`, 1080p30) rendered 100% through `timeline.build()` → `timeline.render()`; full-movie Phase M speech replacement remains cleanly gated on human listening review.

## Workspace Architecture, Native Local Git & Editable Kdenlive Export Upgrade (9 December 2026)

- **Native Local Git Service & Automatic Version Management (`backend/git_service.py`, `backend/storage.py`, `backend/api.py`):**
  - Every new workspace initializes canonical directories (`story/`, `audio/`, `visual/`, `editing/`, `editing/compositions/`, `production/`, `qa/`, `review/`, `output/`, `.studio/`), `.gitignore`, `AGENTS.md`, `README.md`, and its own independent local Git repository on `main` (strictly local: no remotes, no Git LFS, sanitized Git environment with hooks/LFS filters disabled, worktree & parent-repo boundary detection).
  - Automatic meaningful checkpoints (`story:`, `audio:`, `visual:`, `editing:`, `release:`) across Story/Audio/Video workflows while preserving crash-safe autosave (`.studio/pending.json`) and bounding `.studio/versions` only on Git-managed workspaces (never pruning legacy non-Git snapshots).
  - Independent monotonic quota ledger (`.studio/quota-ledger.json`, excluded via both `.gitignore` and `.git/info/exclude`) guarantees Git `restore`, `revert`, `switch_branch`, and legacy `Workspace.restore()` NEVER reset consumed AI generation counters (`native_attempts` / `requests`).
- **Centralized Semantic File Naming (`backend/naming.py`, `backend/media.py`):** Generates ASCII Vietnamese hyphenated filenames `noi-dung-HHhMM-DD-MM-YYYY.ext` in `Asia/Ho_Chi_Minh` with lock-protected collision sequencing (`-02`, `-03` before timestamp) while keeping stable non-timestamped paths for current editable config files.
- **Mandatory 4-File Output Bundle & Editable Kdenlive 1.1 Exporter (`backend/kdenlive.py`, `backend/timeline.py`):**
  - Full renders produce synchronized `output/<stem>.{wav,srt,mp4,kdenlive}` + `output/bundle-manifest.json` from a single snapshot with pre-render `input_git_commit`, duration consistency checks (also fixed an FFmpeg 9.1 `adelay` non-monotonic DTS audio truncation bug via `asetpts=N/SR/TB`), and retained shot compositions in `editing/compositions/` for baked 2D character animation.
  - Exported `.kdenlive` uses portable file-relative media paths (verified by relocating a workspace and running `melt` from `/`), `xml_retain=1` on `main_bin`, multi-track audio/video/subtitle separation, and `kdenlive:docproperties.guides`. GUI Kdenlive opening remains distinct from headless MLT (`melt 7.42.0`) verification.
- **Shared Project History & Output Bundle UI (`frontend/src/HistoryPanel.tsx`, `frontend/src/App.tsx`, `frontend/src/Production.tsx`):** Added shared Vietnamese Project History modal (flushing pending browser drafts before Git actions; real remote/LFS detection; branch/tag/diff/restore/revert) and live 4-file Output Bundle card without adding a fourth studio.
- **Safe Workspace Migration (`backend/migration.py`) & *Then Cửa Giữ Hồn* Migration:**
  - Audited `/home/sylein/Personals/Video-gen/then-cua-giu-hon` (`8,695` files / `3,009.77 MiB` → `1,564` files / `2,016.01 MiB`, `320 → 0` UUID manifest assets, `48/80` quota preserved, `0` missing media) after creating a SHA-256-verified external backup (`then-cua-giu-hon-pre-migration-backup-09-12-2026`), preserving all unique `review/pilot-v2.1/` artifacts, initializing local Git (`baseline-v1`, `release-v1-bundle`), and validating the 8-track, 307-clip, 218-media 13:01.900s `.kdenlive` project with headless `melt` rendering from `/`.
- **Independent Codex Review & Verification:** Completed read-only Codex CLI architecture & migration-safety review (`codex exec -s read-only`), resolved all 4 P0 and 6 P1 findings, added dedicated regression tests, verified `86 passed` in `.venv/bin/python -m pytest -q`, and clean `npm --prefix frontend run build`.

## Known issues and next review priorities

1. Review live quota/error behavior when the account reaches its limit and test Flow downloads with an explicitly approved batch.
2. Test Vietnamese Piper and verified-free Gemini voices. Compare local ASR timing against human annotations before claiming 200 ms alignment accuracy.
3. Review quota and retry handling, workspace path boundaries and long FFmpeg timelines. Very large compilations can hit memory or command-length limits.
4. OTIO is an export path. External editor round trips, Kdenlive effect equivalence, GPU rendering and Windows acceptance remain unverified.
