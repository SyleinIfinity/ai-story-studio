# Project status

AI Story Studio is a working local production application for Arch Linux. React and TypeScript provide the Vietnamese interface. A loopback FastAPI backend manages user-selected folders and compiles editable timelines into FFmpeg renders. JSON, Markdown and original media are the project records.

## Production and verification

| Area | Implemented and exercised |
| --- | --- |
| Story | OneShot and Series workspaces, manuscripts, profiles, story memory, segmentation, manual editing and review of agent proposals |
| Audio | Persistent speaker mappings, reusable speech files, local libraries, per-line regeneration, measured durations, mixing and editable subtitles |
| Video | Storyboards, static and moving illustrations, imported motion clips, editable tracks, render previews, H.264/AAC output and OTIO export |
| Project recovery | Atomic writes, snapshots, conflict detection, interrupted task recovery, moving and reopening workspaces |

The pre-publication frontend build succeeded and all 30 automated tests passed on Arch Linux. It covers a Chromium workflow through playback and reopening, real FFmpeg rendering, workspace portability, provider failure paths, local Flow asset matching and targeted regeneration. It uses temporary folders and provider fixtures. Run the build and tests using the commands in the [README](README.md#samples-and-verification).

A separate live acceptance run produced the 67.075-second Vietnamese OneShot *Chiếc thẻ thư viện* at 1920 × 1080 and 30 fps. It used two Codex images, four offline speech files and 19 captions. Editing a caption, rendering again and reading back the OTIO export succeeded. Generated workspaces and outputs are kept outside this source repository. The bundled demo JSON files and school illustration support the sample workflow and tests.

## Providers and costs

| Provider | Verified capability and limits |
| --- | --- |
| Codex CLI | ChatGPT sign-in, structured text, streaming progress, session continuation, cancellation and native PNG generation with a reference image. The adapter checks subscription quota before production. |
| Antigravity CLI | Replaced Gemini CLI for new sessions. Google sign-in status, quota checks, structured headless output, continuation and cancellation were exercised. Legacy Gemini session records remain readable. Native image generation returned HTTP 503 in the live check. Native video output remains unverified. |
| Google Flow | Manual browser generation with a local request queue. Batch estimates, approval, credit limits and matching downloaded media to shots are tested with local files. Live Flow generation and account balances were not tested. |
| eSpeak NG | Verified offline Vietnamese speech and word-start events. Voice quality is synthetic. |
| Gemini TTS Free Tier | Implemented a per-request check that the key belongs to a project with billing explicitly disabled. Blocking and PCM handling were tested with fixtures. Live synthesis remains unverified. |
| Piper and Faster-Whisper | Optional local voice and alignment adapters. No weights are bundled. Live Vietnamese quality and alignment accuracy still need evaluation. |
| Mock provider | Explicit development and demo mode. Production has no automatic mock fallback. |

Existing assets and local processing take precedence. Subscription use requires available quota. Flow credit-consuming batches require project allowance and approval. Missing or unverified free access stops the affected operation. The application blocks paid API generation and does not purchase credits or enable billing.

## Known issues and next review priorities

1. Verify native Antigravity image output after capacity returns and test Flow downloads with an explicitly approved batch.
2. Test Vietnamese Piper and verified-free Gemini voices. Compare local ASR timing against human annotations before claiming 200 ms alignment accuracy.
3. Review quota and retry handling, workspace path boundaries and long FFmpeg timelines. Very large compilations can hit memory or command-length limits.
4. OTIO is an export path. External editor round trips, Kdenlive effect equivalence, GPU rendering and Windows acceptance remain unverified.
