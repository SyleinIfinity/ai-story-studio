# AI Story Studio — Design System (`Creator Mode`)

## Visual World (Operate Mode — Screening-Room Film-Strip Workbench)
Built for Vietnamese creators working across `1024×768`–`1920×1080` laptops in evening/low-light environments so dark neutral slate surfaces stay quiet behind any visual style (2D illustration, realistic cinema stills, editorial infographics, or vertical 9:16 Shorts).

## Color Tokens (`frontend/src/creator/creator.css`)
| Role | Token | Value | Usage |
|---|---|---|---|
| Ground | `--cr-ground` | `#121316` | Page ground, inputs, theater frame surround |
| Surface | `--cr-surface` | `#1a1c21` | Topbar, scene rail, panels, cards, dialogs |
| Raised Surface | `--cr-surface-raised` | `#22252c` | Subtle buttons, selected rows, active tabs |
| Hover Surface | `--cr-surface-hover` | `#282c35` | Interactive hover elevation |
| Border | `--cr-border` | `#2c303a` | Structural panel & card dividers |
| Strong Border | `--cr-border-strong` | `#3d4352` | Input borders, subtle button outlines |
| Primary Ink | `--cr-ink` | `#f3efe6` | Headings, script copy, primary labels (contrast > 13:1 on ground) |
| Secondary Ink | `--cr-ink-secondary` | `#b9b2a6` | Helper text, metadata, ghost buttons (contrast > 7:1) |
| Muted Ink | `--cr-ink-muted` | `#8b857b` | Placeholders, timestamps, subtle counters |
| Primary Action Accent | `--cr-accent` | `#e5a94c` | Reserved strictly for ONE primary action per view & active playhead |
| Primary Action Ink | `--cr-accent-ink` | `#16130e` | Dark ink on amber primary buttons (contrast > 8.5:1) |
| Semantic Ready | `--cr-ok` | `#3fb984` | Approved/ready pills, active take badge |
| Semantic Changed | `--cr-warn` | `#e5a94c` | Draft changed (`Có sửa mới`), needs attention |
| Semantic Running | `--cr-info` | `#6ea8fe` | Active background processing |
| Semantic Error | `--cr-err` | `#e06c65` | Actionable errors & blockers |

## Typography & Rhythm
- **Font Family:** `Be Vietnam Pro` (bundled locally via `@fontsource/be-vietnam-pro`, full Vietnamese diacritics, weights `400`, `500`, `600`, `700`).
- **Tabular Numerals:** `font-variant-numeric: tabular-nums` enforced on all durations, scene counts, progress percentages, and timestamps.
- **Scale:** Home display heading `26px / 1.22` (`-0.025em`), section headings `17–18px`, workspace title `15px`, body & spoken lines `14px / 1.55`, compact metadata `12–12.5px`.
- **Radii:** Cards & stage `12px`, buttons/inputs `8px`, status pills `999px`.

## Layout & Progressive Disclosure Rules
- **Single 56px Topbar:** Replaces the legacy desktop menu bar (`Tệp/Chỉnh sửa/Agent`) and `UTF-8`/Git footer in Creator Mode.
- **Film-Strip Scene Rail (`268px`):** Miniature 16:9 scene thumbnails + duration + honest Vietnamese status.
- **On-Demand Contextual Drawers (`340px`):** `SceneInspector` and `CreatorAssistant` stay closed by default so `1366×768` breathes; on `<= 1120px` they slide over with focus trapping, `inert` background stage, and focus restoration on `Escape`/close.
- **Zero Engineering Leaks in Default Mode:** Raw JSON, Git hashes/branches, CUDA/FP32/INT8, FFmpeg flags, and rig coordinates are hidden behind `Cài đặt kỹ thuật (Nâng cao)` and `Công cụ nâng cao`.
