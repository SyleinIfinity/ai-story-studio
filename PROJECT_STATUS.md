# Project status

AI Story Studio is a working local production application for Arch Linux. React and TypeScript provide the Vietnamese interface. A loopback FastAPI backend manages user-selected folders and compiles editable timelines into FFmpeg renders. JSON, Markdown and original media are the project records.

## Production and verification

| Area | Implemented and exercised |
| --- | --- |
| Story | OneShot and Series workspaces, manuscripts, profiles, story memory, segmentation, manual editing and review of agent proposals |
| Audio | Persistent speaker mappings, reusable speech files, local libraries, per-line regeneration, measured durations, mixing and editable subtitles |
| Video | Storyboards, static and moving illustrations, imported motion clips, editable tracks, render previews, H.264/AAC output and OTIO export |
| Project recovery | Atomic writes, snapshots, conflict detection, interrupted task recovery, moving and reopening workspaces |

The current frontend production build succeeded and all 38 automated tests passed in 75.50 seconds on Arch Linux. The suite covers a Chromium workflow through playback and reopening, real FFmpeg rendering, workspace portability, provider failure paths, local Flow asset matching and targeted regeneration. It uses temporary folders and provider fixtures. Run the build and tests using the commands in the [README](README.md#samples-and-verification).

A separate live acceptance run produced the 67.075-second Vietnamese OneShot *Chiếc thẻ thư viện* at 1920 × 1080 and 30 fps. It used two Codex images, four offline speech files and 19 captions. Editing a caption, rendering again and reading back the OTIO export succeeded. Generated workspaces and outputs are kept outside this source repository. The bundled demo JSON files and school illustration support the sample workflow and tests.

## Providers and costs

| Provider | Verified capability and limits |
| --- | --- |
| Codex CLI | ChatGPT sign-in, structured text, streaming progress, session continuation, cancellation and native PNG generation with a reference image. The adapter checks subscription quota before production. |
| Antigravity CLI | Replaced Gemini CLI for new sessions. Google sign-in status, quota checks, structured headless output, continuation and cancellation were exercised. Legacy Gemini session records remain readable. Native generation and reference variation both returned JPEGs through the production route in the December 8 retest. The earlier HTTP 503 explicitly reported no server capacity for `gemini-3.1-flash-image`. The successful turns did not identify an image model. Native video output remains unverified. |
| Google Flow | Manual browser generation with a local request queue. Batch estimates, approval, credit limits and matching downloaded media to shots are tested with local files. Live Flow generation and account balances were not tested. |
| eSpeak NG | Verified offline Vietnamese speech and word-start events. Voice quality is synthetic. |
| Gemini TTS Free Tier | Implemented a per-request check that the key belongs to a project with billing explicitly disabled. Blocking and PCM handling were tested with fixtures. Live synthesis remains unverified. |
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

## Known issues and next review priorities

1. Review live quota/error behavior when the account reaches its limit and test Flow downloads with an explicitly approved batch.
2. Test Vietnamese Piper and verified-free Gemini voices. Compare local ASR timing against human annotations before claiming 200 ms alignment accuracy.
3. Review quota and retry handling, workspace path boundaries and long FFmpeg timelines. Very large compilations can hit memory or command-length limits.
4. OTIO is an export path. External editor round trips, Kdenlive effect equivalence, GPU rendering and Windows acceptance remain unverified.
