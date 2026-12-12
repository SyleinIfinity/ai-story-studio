"""Editable Kdenlive (MLT XML 1.1) project exporter and validator for AI Story Studio.

Generates genuine multi-track editable `.kdenlive` projects compatible with
Kdenlive 24+/26+ (docversion 1.1) and MLT 7.x (`melt`), using portable workspace-
relative media references (`root=".."` when saved in `output/`).

Key invariants:
- NEVER flattens the movie into a single MP4 video track.
- Maps authoritative timeline clips to independently editable audio/video tracks
  (A1 Narration, A2 Dialogue, A3 Ambience, A4 Foley/SFX, A5 Music, V1 Main visual,
  V2 Overlays/Animation, V3 Titles/FX, SUB Subtitles).
- Preserves clip positions, durations, trim points (`source_in_ms`), loops, speed,
  volume, pan, audio fades, camera motion (`qtblend` animated `rect`), crossfades,
  and scene markers (`kdenlive:docproperties.guides`).
- Retains baked 2D character animation clips as individual shot compositions inside
  `editing/compositions/` (outside disposable caches) while preserving original source
  images in `visual/` and explicitly documenting baked effects.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from . import naming
from .storage import StudioError, atomic

TRACK_META: dict[str, tuple[str, str]] = {
    "A5": ("audio", "A5 — Nhạc nền"),
    "A4": ("audio", "A4 — Foley và âm thanh"),
    "A3": ("audio", "A3 — Âm thanh môi trường"),
    "A2": ("audio", "A2 — Lời thoại nhân vật"),
    "A1": ("audio", "A1 — Lời dẫn chuyện"),
    "V1": ("video", "V1 — Hình ảnh chính"),
    "V2": ("video", "V2 — Hoạt ảnh & lớp phủ"),
    "V3": ("video", "V3 — Tiêu đề & hiệu ứng"),
}

AUDIO_ORDER = ("A5", "A4", "A3", "A2", "A1")
VIDEO_ORDER = ("V1", "V2", "V3")


def inspect_environment() -> dict[str, Any]:
    """Inspect installed Kdenlive and MLT versions without side effects."""
    kdenlive_bin = shutil.which("kdenlive")
    melt_bin = shutil.which("melt")

    def _ver(cmd: list[str]) -> str:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            out = (proc.stdout or proc.stderr or "").strip().splitlines()
            for line in out:
                s = line.strip()
                if s and not s.startswith("kf.") and not s.startswith("qt."):
                    return s
            return out[0].strip() if out else ""
        except Exception:
            return ""

    return {
        "kdenlive_installed": bool(kdenlive_bin),
        "kdenlive_path": kdenlive_bin or "",
        "kdenlive_version": _ver([kdenlive_bin, "--version"]) if kdenlive_bin else "",
        "melt_installed": bool(melt_bin),
        "melt_path": melt_bin or "",
        "melt_version": _ver([melt_bin, "--version"]) if melt_bin else "",
        "doc_version": "1.1",
    }


def _ms_to_frames(ms: int | float, fps: int) -> int:
    return max(0, int(round(float(ms) * float(fps) / 1000.0)))


def _add_prop(parent: ET.Element, name: str, value: Any) -> ET.Element:
    el = ET.SubElement(parent, "property", {"name": str(name)})
    el.text = str(value)
    return el


def _frames_to_timecode(frames: int, fps: int) -> str:
    total_ms = round(frames * 1000.0 / max(1, fps))
    h, rem = divmod(total_ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _zoom_rect(width: int, height: int, zoom: float, fx: float, fy: float) -> str:
    z = max(1.0, float(zoom))
    rw = max(2, round(width * z))
    rh = max(2, round(height * z))
    rx = round(-(rw - width) * max(0.0, min(1.0, float(fx))))
    ry = round(-(rh - height) * max(0.0, min(1.0, float(fy))))
    return f"{rx} {ry} {rw} {rh} 1.000000"


def _qtblend_rect_expr(cl, shot, width: int, height: int, fps: int, dur_frames: int) -> str | None:
    """Translate clip keyframes, Ken Burns effect, or overlay placement into MLT qtblend rect."""
    last_f = max(1, dur_frames - 1)
    if cl.track in ("V2", "V3") and (cl.scale < 0.999 or cl.x > 0.001 or cl.y > 0.001):
        rw = max(2, round(width * cl.scale))
        rh = max(2, round(height * cl.scale))
        rx = round(cl.x * width)
        ry = round(cl.y * height)
        return f"0={rx} {ry} {rw} {rh} 1.000000"

    if getattr(cl, "keyframes", None):
        keys = sorted(cl.keyframes, key=lambda k: k.time_ms)
        parts = []
        for k in keys:
            kf = min(last_f, _ms_to_frames(k.time_ms, fps))
            parts.append(f"{kf}={_zoom_rect(width, height, k.zoom, k.x, k.y)}")
        return ";".join(parts) if parts else None

    fx = float(shot.speaker_focus_x) if (shot and shot.speaker_focus_x is not None) else 0.5
    fy = float(shot.speaker_focus_y) if (shot and shot.speaker_focus_y is not None) else 0.5
    eff = cl.effect
    if eff == "zoom-in":
        return f"0={_zoom_rect(width, height, 1.0, fx, fy)};{last_f}={_zoom_rect(width, height, 1.12, fx, fy)}"
    if eff == "zoom-out":
        return f"0={_zoom_rect(width, height, 1.12, fx, fy)};{last_f}={_zoom_rect(width, height, 1.0, fx, fy)}"
    if eff == "pan-left":
        return (
            f"0={_zoom_rect(width, height, 1.15, min(0.95, fx + 0.25), fy)};"
            f"{last_f}={_zoom_rect(width, height, 1.15, max(0.05, fx - 0.25), fy)}"
        )
    if eff == "pan-right":
        return (
            f"0={_zoom_rect(width, height, 1.15, max(0.05, fx - 0.25), fy)};"
            f"{last_f}={_zoom_rect(width, height, 1.15, min(0.95, fx + 0.25), fy)}"
        )
    if eff == "pan-up":
        return (
            f"0={_zoom_rect(width, height, 1.15, fx, min(0.95, fy + 0.25))};"
            f"{last_f}={_zoom_rect(width, height, 1.15, fx, max(0.05, fy - 0.25))}"
        )
    if eff == "pan-down":
        return (
            f"0={_zoom_rect(width, height, 1.15, fx, max(0.05, fy - 0.25))};"
            f"{last_f}={_zoom_rect(width, height, 1.15, fx, min(0.95, fy + 0.25))}"
        )
    return None


def _effective_pan(cl) -> float:
    pan_val = float(getattr(cl, "pan", 0.0) or 0.0)
    if abs(pan_val) < 0.02:
        persp = getattr(cl, "perspective", "")
        if persp == "room_door_left":
            pan_val = -0.38
        elif persp == "room_bed_right":
            pan_val = 0.38
    return max(-1.0, min(1.0, pan_val))


def _ensure_retained_composition(
    w,
    animated_cache_path: Path,
    shot,
    clip,
    dt=None,
) -> str:
    """Persist an animated shot composition into editing/compositions/ so Kdenlive never relies on disposable cache."""
    comp_dir = w.path("editing/compositions")
    comp_dir.mkdir(parents=True, exist_ok=True)
    # Content-addressed check: reuse existing composition with matching sha256 if already retained.
    from .media import filehash

    checksum = filehash(animated_cache_path)
    size = animated_cache_path.stat().st_size
    for existing in comp_dir.glob("*.mp4"):
        if existing.stat().st_size == size and filehash(existing) == checksum:
            return existing.relative_to(w.root).as_posix()

    fname = naming.semantic_filename(
        (shot.description if shot and shot.description else clip.shot_id or clip.id),
        ".mp4",
        dt=dt,
        directory=comp_dir,
        max_stem_len=64,
        fallback="shot-hoat-anh",
    )
    dest = comp_dir / fname
    shutil.copyfile(animated_cache_path, dest)
    return dest.relative_to(w.root).as_posix()


def _split_non_overlapping_lanes(clips: list[Any], fps: int) -> list[list[Any]]:
    """Split a track's clips into non-overlapping lanes (so overlapping SFX/crossfades never collide)."""
    lanes: list[tuple[int, list[Any]]] = []
    for cl in sorted(clips, key=lambda x: (x.start_ms, x.id)):
        s_f = _ms_to_frames(cl.start_ms, fps)
        d_f = max(1, _ms_to_frames(cl.duration_ms, fps))
        placed = False
        for idx, (end_f, items) in enumerate(lanes):
            if s_f >= end_f:
                items.append(cl)
                lanes[idx] = (s_f + d_f, items)
                placed = True
                break
        if not placed:
            lanes.append((s_f + d_f, [cl]))
    return [items for _, items in lanes]


def _srt_to_kdenlive_ass(srt_text: str, width: int, height: int) -> tuple[str, int]:
    """Convert UTF-8 SRT cues into Kdenlive 26.x native editable ASS format."""
    import re

    font = max(24, round(height * 0.048))
    header = [
        "[Script Info]",
        "; Script generated by AI Story Studio for Kdenlive 26.08.3",
        f"LayoutResX: {width}",
        f"LayoutResY: {height}",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "ScaledBorderAndShadow: yes",
        "ScriptType: v4.00+",
        "WrapStyle: 0",
        "YCbCr Matrix: None",
        "",
        "[Kdenlive Extradata]",
        "MaxLayer: 0",
        "DefaultStyles: Default",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,DejaVu Sans,{font:.2f},&H00FFFFFF,&H000000FF,&H000F1415,&H00000000,0,0,0,0,100.00,100.00,0.00,0.00,1,{max(1, round(font / 18)):.2f},0.00,2,{round(width * 0.06)},{round(width * 0.06)},{round(height * 0.06)},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    ts_re = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")

    def _ass_time(h: str, m: str, s: str, ms: str) -> str:
        return f"{int(h)}:{m}:{s}.{int(ms) // 10:02d}"

    blocks = re.split(r"\r?\n\r?\n+", srt_text.strip())
    cues = 0
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), -1)
        if ts_idx < 0:
            continue
        m = ts_re.search(lines[ts_idx])
        if not m:
            continue
        body_lines = lines[ts_idx + 1 :]
        if not body_lines:
            continue
        start_s = _ass_time(m.group(1), m.group(2), m.group(3), m.group(4))
        end_s = _ass_time(m.group(5), m.group(6), m.group(7), m.group(8))
        text = r"\N".join(
            ln.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
            for ln in body_lines
        )
        header.append(f"Dialogue: 0,{start_s},{end_s},Default,,0,0,0,,{text}")
        cues += 1
    return "\n".join(header) + "\n", cues


def export_project(
    w,
    p,
    c,
    req: dict[str, Any],
    out_path: Path,
    *,
    subtitle_relpath: str | None = None,
    subtitle_source_path: Path | None = None,
    final_parent_dir: Path | None = None,
    animated_shot_map: dict[str, Path] | None = None,
    dt=None,
) -> dict[str, Any]:
    """Export the authoritative timeline into a genuinely editable multi-track `.kdenlive` project.

    Args:
        w: Workspace instance.
        p: Project model.
        c: Content model.
        req: Render/collection scope dict (`chapter_id` / `chapter_ids`, optional `segment_id`/`shot_id`).
        out_path: Target `.kdenlive` file path inside workspace (typically `output/<stem>.kdenlive`).
        subtitle_relpath: Optional workspace-relative path to synchronized `.srt` or `.ass`.
        animated_shot_map: Optional mapping `{clip.id: Path(animated_mp4)}` of baked character-animation shots
            to retain permanently in `editing/compositions/`.
        dt: Optional datetime for naming retained shot compositions.

    Returns:
        Summary dict with relative path, tracks, bin count, markers, baked effects, and referenced media list.
    """
    from . import timeline as tl_mod

    clips, total_ms, _norm, _duck = tl_mod.collect(c, req)
    setting = c.render
    width, height, fps = int(setting.width), int(setting.height), int(setting.fps)
    total_frames = max(1, _ms_to_frames(total_ms, fps))
    last_frame = total_frames - 1

    from .media import usable_in_draft
    assets_by_id = {a.id: a for a in c.assets if usable_in_draft(a)}
    chapter_ids = req.get("chapter_ids") or [req["chapter_id"]]
    shots_by_id = {}
    segments_by_id = {}
    for cid in chapter_ids:
        ch = c.chapters[cid]
        for sh in ch.storyboard:
            shots_by_id[sh.id] = sh
        for seg in ch.segments:
            segments_by_id[seg.id] = seg

    # Resolve any baked animated shot clips into retained workspace assets (never disposable cache!)
    retained_compositions: dict[str, str] = {}
    baked_effects_doc: list[dict[str, str]] = []
    if animated_shot_map:
        for cl in clips:
            if cl.id in animated_shot_map:
                anim_path = Path(animated_shot_map[cl.id])
                if anim_path.is_file():
                    shot = shots_by_id.get(cl.shot_id)
                    rel_comp = _ensure_retained_composition(w, anim_path, shot, cl, dt=dt)
                    retained_compositions[cl.id] = rel_comp
                    src_asset = assets_by_id.get(cl.asset_id)
                    baked_effects_doc.append(
                        {
                            "clip_id": cl.id,
                            "shot_id": cl.shot_id,
                            "composition_path": rel_comp,
                            "source_image_path": src_asset.path if src_asset else "",
                            "animation_profile": c.metadata.animation_profile.version,
                            "note": "Baked 2D sprite lip-sync & facial expression shot composition; source artwork preserved.",
                        }
                    )

    # Use portable paths relative to final_parent_dir (or out_path.parent) so staged exports
    # remain 100% valid after atomic move into output/ AND from any launch cwd (`/`).
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    path_base = Path(final_parent_dir).resolve() if final_parent_dir is not None else out_path.parent
    rel_root = ""

    def _xml_rel(ws_rel: str) -> str:
        return os.path.relpath(w.path(ws_rel), path_base).replace(os.sep, "/")

    mlt = ET.Element(
        "mlt",
        {
            "LC_NUMERIC": "C",
            "producer": "main_bin",
            "version": "7.42.0",
        },
    )

    gcd = math.gcd(width, height)
    ET.SubElement(
        mlt,
        "profile",
        {
            "description": f"AI Story Studio {width}x{height} {fps}fps",
            "width": str(width),
            "height": str(height),
            "progressive": "1",
            "sample_aspect_num": "1",
            "sample_aspect_den": "1",
            "display_aspect_num": str(width // gcd),
            "display_aspect_den": str(height // gcd),
            "frame_rate_num": str(fps),
            "frame_rate_den": "1",
            "colorspace": "709",
        },
    )

    # 1. Build Project Bin producers/chains (deduplicated by (rel_path, speed_key))
    # Each unique source resource gets a clean bin entry; timeline instances reference bin producers or speed chains.
    bin_entries: list[dict[str, Any]] = []
    bin_key_to_id: dict[tuple[str, str], str] = {}
    referenced_relpaths: set[str] = set()
    next_kdenlive_id = 2  # 1 reserved for sequence

    def register_media(rel_path: str, kind: str, title: str, dur_frames: int, speed: float = 1.0) -> str:
        nonlocal next_kdenlive_id
        # Verify asset actually exists in workspace (never emit broken or temp path!)
        abs_path = w.path(rel_path)
        if not abs_path.is_file():
            raise StudioError(f"Thiếu tệp tài nguyên khi xuất dự án Kdenlive: {rel_path}")
        referenced_relpaths.add(rel_path)
        spd_key = f"{speed:.4f}" if abs(speed - 1.0) >= 0.005 else "1.0000"
        key = (rel_path, spd_key)
        if key in bin_key_to_id:
            # Extend image producer length if a longer clip uses the same still
            pid = bin_key_to_id[key]
            for item in bin_entries:
                if item["id"] == pid and item["kind"] == "image":
                    item["length"] = max(item["length"], dur_frames)
            return pid

        kid = str(next_kdenlive_id)
        next_kdenlive_id += 1
        pid = f"producer_{kid}" if kind == "image" else f"chain_{kid}"
        bin_key_to_id[key] = pid
        bin_entries.append(
            {
                "id": pid,
                "kdenlive_id": kid,
                "rel_path": rel_path,
                "kind": kind,
                "title": title or Path(rel_path).name,
                "length": max(1, dur_frames),
                "speed": float(speed),
                "spd_key": spd_key,
            }
        )
        return pid

    # Pre-register all used media (plus original source images of baked compositions so bin stays complete!)
    clip_producer: dict[str, str] = {}
    for cl in clips:
        if cl.track == "V4":
            continue
        if cl.id in retained_compositions:
            rel_comp = retained_compositions[cl.id]
            d_f = max(1, _ms_to_frames(cl.duration_ms, fps))
            shot = shots_by_id.get(cl.shot_id)
            title = (shot.description if shot and shot.description else cl.id) + " (Hoạt ảnh)"
            clip_producer[cl.id] = register_media(rel_comp, "video", title, d_f, speed=1.0)
            # Also include original artwork in bin for user reference/replacement
            src_asset = assets_by_id.get(cl.asset_id)
            if src_asset and w.asset_path(src_asset).is_file():
                register_media(src_asset.path, src_asset.kind, src_asset.title + " (Ảnh gốc)", d_f, speed=1.0)
            continue

        a = assets_by_id.get(cl.asset_id)
        if not a:
            raise StudioError(f"Thiếu tài nguyên cho clip {cl.id} khi xuất Kdenlive.")
        src_frames = max(
            1,
            _ms_to_frames(
                max(a.duration_ms, cl.source_in_ms + round(cl.duration_ms * cl.speed))
                if a.kind != "image"
                else max(cl.duration_ms, 5000),
                fps,
            ),
        )
        eff_speed = cl.speed if a.kind != "image" else 1.0
        clip_producer[cl.id] = register_media(a.path, a.kind, a.title, src_frames, speed=eff_speed)

    # Emit XML elements for all bin media
    for item in bin_entries:
        if item["kind"] == "image":
            el = ET.SubElement(
                mlt,
                "producer",
                {
                    "id": item["id"],
                    "in": "0",
                    "out": str(max(0, item["length"] - 1)),
                },
            )
            _add_prop(el, "length", item["length"])
            _add_prop(el, "eof", "pause")
            _add_prop(el, "resource", _xml_rel(item["rel_path"]))
            _add_prop(el, "ttl", "1")
            _add_prop(el, "aspect_ratio", "1")
            _add_prop(el, "mlt_service", "qimage")
            _add_prop(el, "kdenlive:id", item["kdenlive_id"])
            _add_prop(el, "kdenlive:clipname", item["title"])
            _add_prop(el, "kdenlive:clip_type", "2")
        else:
            use_timewarp = item["spd_key"] != "1.0000"
            xml_res = _xml_rel(item["rel_path"])
            if use_timewarp:
                el = ET.SubElement(
                    mlt,
                    "producer",
                    {
                        "id": item["id"],
                        "in": "0",
                        "out": str(max(0, item["length"] - 1)),
                    },
                )
                _add_prop(el, "length", item["length"])
                _add_prop(el, "eof", "pause")
                _add_prop(el, "resource", f"{item['speed']:.4f}:{xml_res}")
                _add_prop(el, "mlt_service", "timewarp")
                _add_prop(el, "warp_speed", f"{item['speed']:.4f}")
                _add_prop(el, "warp_resource", xml_res)
                _add_prop(el, "warp_pitch", "0")
            else:
                el = ET.SubElement(
                    mlt,
                    "chain",
                    {
                        "id": item["id"],
                        "in": "0",
                        "out": str(max(0, item["length"] - 1)),
                    },
                )
                _add_prop(el, "length", item["length"])
                _add_prop(el, "eof", "pause")
                _add_prop(el, "resource", xml_res)
                _add_prop(el, "mlt_service", "avformat")
            _add_prop(el, "kdenlive:id", item["kdenlive_id"])
            _add_prop(el, "kdenlive:clipname", item["title"])
            _add_prop(el, "kdenlive:clip_type", "1" if item["kind"] == "audio" else "0")

    # 2. Black background producer matching timeline.py's 0x11141a matte
    black = ET.SubElement(
        mlt, "producer", {"id": "black_track", "in": "0", "out": str(last_frame)}
    )
    _add_prop(black, "length", total_frames)
    _add_prop(black, "eof", "pause")
    _add_prop(black, "resource", "0x11141aff")
    _add_prop(black, "aspect_ratio", "1")
    _add_prop(black, "mlt_service", "color")
    _add_prop(black, "mlt_image_format", "rgba")

    # 3. Build individual audio and video track tractors (each with editable playlists + clip filters)
    track_specs: list[dict[str, Any]] = []
    # Audio tracks (only create tracks that actually have clips; keep A1 & A2 if present)
    for t_id in AUDIO_ORDER:
        t_clips = [cl for cl in clips if cl.track == t_id]
        if not t_clips:
            continue
        lanes = _split_non_overlapping_lanes(t_clips, fps)
        for lane_idx, lane_clips in enumerate(lanes):
            suffix = "" if lane_idx == 0 else f" ({lane_idx + 1})"
            tid_key = f"{t_id}_{lane_idx}" if lane_idx > 0 else t_id
            track_specs.append(
                {
                    "id": tid_key,
                    "base_track": t_id,
                    "kind": "audio",
                    "name": TRACK_META[t_id][1] + suffix,
                    "clips": lane_clips,
                }
            )

    # Video tracks (always include V1; include V2/V3 when they have clips)
    for t_id in VIDEO_ORDER:
        t_clips = [cl for cl in clips if cl.track == t_id]
        if not t_clips and t_id != "V1":
            continue
        lanes = _split_non_overlapping_lanes(t_clips, fps) if t_clips else [[]]
        for lane_idx, lane_clips in enumerate(lanes):
            suffix = "" if lane_idx == 0 else f" ({lane_idx + 1})"
            tid_key = f"{t_id}_{lane_idx}" if lane_idx > 0 else t_id
            track_specs.append(
                {
                    "id": tid_key,
                    "base_track": t_id,
                    "kind": "video",
                    "name": TRACK_META[t_id][1] + suffix,
                    "clips": lane_clips,
                }
            )

    filter_seq = 1

    def next_filter_id() -> str:
        nonlocal filter_seq
        fid = f"filter_{filter_seq}"
        filter_seq += 1
        return fid

    for spec in track_specs:
        tid = spec["id"]
        is_audio = spec["kind"] == "audio"
        pl_a = ET.SubElement(mlt, "playlist", {"id": f"playlist_{tid}_a"})
        if is_audio:
            _add_prop(pl_a, "kdenlive:audio_track", "1")
        pl_b = ET.SubElement(mlt, "playlist", {"id": f"playlist_{tid}_b"})
        if is_audio:
            _add_prop(pl_b, "kdenlive:audio_track", "1")

        cursor = 0
        for cl in sorted(spec["clips"], key=lambda x: x.start_ms):
            start_f = _ms_to_frames(cl.start_ms, fps)
            dur_f = max(1, _ms_to_frames(cl.duration_ms, fps))
            if start_f > cursor:
                ET.SubElement(pl_a, "blank", {"length": str(start_f - cursor)})
                cursor = start_f
            elif start_f < cursor:
                # Guard against rounding overlap of 1 frame
                trim_overlap = cursor - start_f
                if trim_overlap >= dur_f:
                    continue
                dur_f -= trim_overlap
                start_f = cursor

            pid = clip_producer[cl.id]
            asset = assets_by_id.get(cl.asset_id)
            is_image = (cl.id not in retained_compositions) and bool(asset and asset.kind == "image")

            if is_audio and cl.loop and asset and asset.duration_ms > 0:
                # Expand looped audio cleanly into consecutive editable entries
                src_total_f = max(1, _ms_to_frames(asset.duration_ms / max(0.5, cl.speed), fps))
                remaining = dur_f
                first_chunk = True
                while remaining > 0:
                    in_f = _ms_to_frames(cl.source_in_ms / max(0.5, cl.speed), fps) if first_chunk else 0
                    avail = max(1, src_total_f - in_f)
                    chunk = min(remaining, avail)
                    entry = ET.SubElement(
                        pl_a,
                        "entry",
                        {
                            "producer": pid,
                            "in": str(in_f),
                            "out": str(in_f + chunk - 1),
                        },
                    )
                    _attach_audio_filters(
                        entry,
                        cl,
                        in_f,
                        chunk,
                        fps,
                        next_filter_id,
                        apply_fade_in=first_chunk,
                        apply_fade_out=(remaining <= chunk),
                    )
                    remaining -= chunk
                    first_chunk = False
                cursor += dur_f
                continue

            if is_image or cl.id in retained_compositions:
                in_f = 0
                out_f = dur_f - 1
            else:
                in_f = _ms_to_frames(cl.source_in_ms / max(0.5, cl.speed), fps)
                out_f = in_f + dur_f - 1
                if asset and asset.duration_ms > 0:
                    max_f = max(0, _ms_to_frames(asset.duration_ms / max(0.5, cl.speed), fps) - 1)
                    if in_f > max_f:
                        raise StudioError(
                            f"Điểm cắt đầu (source_in_ms={cl.source_in_ms}) của clip {cl.id} vượt thời lượng nguồn ({asset.duration_ms}ms)."
                        )
                    if out_f > max_f:
                        out_f = max_f

            entry = ET.SubElement(
                pl_a,
                "entry",
                {
                    "producer": pid,
                    "in": str(in_f),
                    "out": str(max(in_f, out_f)),
                },
            )
            _add_prop(entry, "kdenlive:id", next((b["kdenlive_id"] for b in bin_entries if b["id"] == pid), "2"))
            if cl.shot_id:
                _add_prop(entry, "studio:shot_id", cl.shot_id)
            if cl.line_id:
                _add_prop(entry, "studio:line_id", cl.line_id)

            actual_len = max(1, out_f - in_f + 1)
            if is_audio:
                _attach_audio_filters(entry, cl, in_f, actual_len, fps, next_filter_id)
            else:
                shot = shots_by_id.get(cl.shot_id)
                _attach_video_filters(entry, cl, shot, in_f, actual_len, width, height, fps, next_filter_id)
            cursor += actual_len

        tractor = ET.SubElement(
            mlt,
            "tractor",
            {
                "id": f"tractor_{tid}",
                "in": "0",
                "out": str(last_frame),
            },
        )
        _add_prop(tractor, "kdenlive:track_name", spec["name"])
        if is_audio:
            _add_prop(tractor, "kdenlive:audio_track", "1")
            _add_prop(tractor, "kdenlive:trackheight", "64")
        else:
            _add_prop(tractor, "kdenlive:trackheight", "72")
        ET.SubElement(tractor, "track", {"hide": "video" if is_audio else "audio", "producer": f"playlist_{tid}_a"})
        ET.SubElement(tractor, "track", {"hide": "video" if is_audio else "audio", "producer": f"playlist_{tid}_b"})

    # 4. Main sequence tractor (combines black_track + all audio tracks + all video tracks + subtitle filter)
    seq_uuid = "{" + str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{p.id}:{','.join(chapter_ids)}")) + "}"
    seq_tractor = ET.SubElement(
        mlt,
        "tractor",
        {
            "id": "tractor_main",
            "in": "0",
            "out": str(last_frame),
        },
    )
    _add_prop(seq_tractor, "kdenlive:uuid", seq_uuid)
    _add_prop(seq_tractor, "kdenlive:clipname", p.title)
    _add_prop(seq_tractor, "kdenlive:duration", _frames_to_timecode(total_frames, fps))
    _add_prop(seq_tractor, "kdenlive:sequenceproperties.hasAudio", "1")
    _add_prop(seq_tractor, "kdenlive:sequenceproperties.hasVideo", "1")
    _add_prop(seq_tractor, "kdenlive:sequenceproperties.activeTrack", "0")
    _add_prop(seq_tractor, "kdenlive:sequenceproperties.documentuuid", seq_uuid)

    # Scene boundary guides / markers
    guides = []
    seen_segs: set[str] = set()
    for cl in sorted(clips, key=lambda x: x.start_ms):
        if cl.segment_id and cl.segment_id not in seen_segs:
            seen_segs.add(cl.segment_id)
            seg = segments_by_id.get(cl.segment_id)
            guides.append(
                {
                    "comment": seg.title if seg else cl.segment_id,
                    "pos": _ms_to_frames(cl.start_ms, fps),
                    "type": 0,
                }
            )
    guides_json = json.dumps(guides, ensure_ascii=False)
    _add_prop(seq_tractor, "kdenlive:sequenceproperties.guides", guides_json)

    # Tracks inside sequence tractor
    ET.SubElement(seq_tractor, "track", {"producer": "black_track"})
    for spec in track_specs:
        hide_attr = "video" if spec["kind"] == "audio" else "audio"
        ET.SubElement(
            seq_tractor,
            "track",
            {"hide": hide_attr, "producer": f"tractor_{spec['id']}"},
        )

    # Transitions: mix every audio track into track 0; composite every video track onto track 0 with qtblend
    trans_seq = 1
    for idx, spec in enumerate(track_specs, start=1):
        tr = ET.SubElement(seq_tractor, "transition", {"id": f"transition_{trans_seq}"})
        trans_seq += 1
        _add_prop(tr, "a_track", "0")
        _add_prop(tr, "b_track", str(idx))
        if spec["kind"] == "audio":
            _add_prop(tr, "mlt_service", "mix")
            _add_prop(tr, "kdenlive_id", "mix")
            _add_prop(tr, "always_active", "1")
            _add_prop(tr, "accepts_blanks", "1")
            _add_prop(tr, "sum", "1")
            _add_prop(tr, "internal_added", "237")
        else:
            _add_prop(tr, "mlt_service", "qtblend")
            _add_prop(tr, "kdenlive_id", "qtblend")
            _add_prop(tr, "compositing", "0")
            _add_prop(tr, "distort", "0")
            _add_prop(tr, "rotate_center", "1")
            _add_prop(tr, "always_active", "1")
            _add_prop(tr, "internal_added", "237")

    # Native editable Subtitle Track for Kdenlive 26.08.3 (`<name>.kdenlive{<seq_uuid>}.ass`)
    # plus MLT `avfilter.subtitles` so BOTH Kdenlive GUI editing AND `melt` rendering preserve all cues!
    sub_attached = ""
    native_ass_path: Path | None = None
    native_ass_cues = 0
    sub_src_abs = (
        Path(subtitle_source_path).resolve()
        if subtitle_source_path is not None
        else (w.path(subtitle_relpath) if subtitle_relpath else None)
    )
    if sub_src_abs is not None:
        if not sub_src_abs.is_file():
            raise StudioError(f"Thiếu tệp phụ đề khi xuất dự án Kdenlive: {subtitle_relpath or sub_src_abs}")
        sub_text = sub_src_abs.read_text(encoding="utf-8", errors="replace")
        has_srt_cues = "-->" in sub_text
        has_ass_cues = "Dialogue:" in sub_text
        if has_srt_cues or has_ass_cues:
            ass_name = f"{out_path.name}{seq_uuid}.ass"
            native_ass_path = out_path.parent / ass_name
            if has_srt_cues:
                ass_content, native_ass_cues = _srt_to_kdenlive_ass(sub_text, width, height)
                atomic(native_ass_path, ass_content.encode("utf-8"))
            else:
                native_ass_cues = sum(1 for ln in sub_text.splitlines() if ln.startswith("Dialogue:"))
                atomic(native_ass_path, sub_text.encode("utf-8"))
            sub_xml_rel = ass_name
            sub_attached = (
                (path_base / ass_name).relative_to(w.root).as_posix()
                if (path_base / ass_name).is_relative_to(w.root)
                else ass_name
            )
            referenced_relpaths.add(sub_attached)
            if subtitle_relpath:
                referenced_relpaths.add(subtitle_relpath)
            sub_f = ET.SubElement(
                seq_tractor,
                "filter",
                {"id": next_filter_id(), "in": "0", "out": str(last_frame)},
            )
            _add_prop(sub_f, "mlt_service", "avfilter.subtitles")
            _add_prop(sub_f, "kdenlive_id", "avfilter.subtitles")
            _add_prop(sub_f, "av.filename", sub_xml_rel)
            _add_prop(sub_f, "internal_added", "237")
            _add_prop(
                seq_tractor,
                "kdenlive:sequenceproperties.subtitlesList",
                json.dumps(
                    [{"file": sub_xml_rel, "id": 0, "name": "SUB — Phụ đề tiếng Việt"}],
                    ensure_ascii=False,
                ),
            )

    # 5. Project Bin (`main_bin`) with Kdenlive 1.1 docproperties & `xml_retain`
    profile_name_map = {
        (1920, 1080, 30): "atsc_1080p_30",
        (1920, 1080, 24): "atsc_1080p_24",
        (1920, 1080, 25): "atsc_1080p_25",
        (1280, 720, 30): "atsc_720p_30",
        (1280, 720, 24): "atsc_720p_24",
        (1280, 720, 25): "atsc_720p_25",
        (1080, 1080, 30): "square_1080p_30",
    }
    kd_profile = profile_name_map.get((width, height, fps), "atsc_1080p_30")
    main_bin = ET.SubElement(mlt, "playlist", {"id": "main_bin"})
    _add_prop(main_bin, "xml_retain", "1")
    _add_prop(main_bin, "kdenlive:docproperties.version", "1.1")
    _add_prop(main_bin, "kdenlive:docproperties.kdenliveversion", "26.08.3")
    _add_prop(main_bin, "kdenlive:docproperties.profile", kd_profile)
    _add_prop(main_bin, "kdenlive:docproperties.decimalPoint", ".")
    _add_prop(main_bin, "kdenlive:docproperties.activetimeline", seq_uuid)
    _add_prop(main_bin, "kdenlive:docproperties.documentid", p.id)
    _add_prop(main_bin, "kdenlive:docproperties.guides", guides_json)
    _add_prop(main_bin, "kdenlive:docproperties.enableproxy", "0")
    _add_prop(main_bin, "kdenlive:docproperties.generateproxy", "0")
    _add_prop(main_bin, "kdenlive:docproperties.studio_project_id", p.id)
    _add_prop(main_bin, "kdenlive:docproperties.studio_animation_profile", c.metadata.animation_profile.version)
    studio_notes = []
    if _norm:
        studio_notes.append("Master loudnorm (-16 LUFS) applied in FFmpeg master WAV/MP4; raw track levels preserved in Kdenlive for editing.")
    if _duck:
        studio_notes.append("Sidechain music ducking applied in FFmpeg master mix; edit A5 volume keyframes in Kdenlive if adjusting music.")
    if studio_notes:
        _add_prop(main_bin, "kdenlive:docproperties.studio_notes", json.dumps(studio_notes, ensure_ascii=False))
    if baked_effects_doc:
        _add_prop(
            main_bin,
            "kdenlive:docproperties.studio_baked_effects",
            json.dumps(baked_effects_doc, ensure_ascii=False),
        )
    ET.SubElement(main_bin, "entry", {"producer": "tractor_main", "in": "0", "out": str(last_frame)})
    for item in bin_entries:
        ET.SubElement(
            main_bin,
            "entry",
            {"producer": item["id"], "in": "0", "out": str(max(0, item["length"] - 1))},
        )

    # 6. Top-level project tractor (required as final tractor for melt default playback & Kdenlive 1.1)
    top_tractor = ET.SubElement(
        mlt,
        "tractor",
        {"id": "tractor_project", "in": "0", "out": str(last_frame)},
    )
    _add_prop(top_tractor, "kdenlive:projectTractor", "1")
    ET.SubElement(
        top_tractor,
        "track",
        {"in": "0", "out": str(last_frame), "producer": "tractor_main"},
    )

    ET.indent(mlt, space="  ")
    xml_bytes = b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(
        mlt, encoding="utf-8", xml_declaration=False
    ) + b"\n"
    atomic(out_path, xml_bytes)

    return {
        "path": (
            out_path.relative_to(w.root).as_posix()
            if out_path.is_relative_to(w.root)
            else str(out_path)
        ),
        "root_attr": rel_root,
        "sequence_uuid": seq_uuid,
        "profile": {"width": width, "height": height, "fps": fps},
        "duration_ms": total_ms,
        "duration_frames": total_frames,
        "tracks": [
            {"id": s["id"], "kind": s["kind"], "name": s["name"], "clips": len(s["clips"])}
            for s in track_specs
        ],
        "subtitle_track": sub_attached,
        "native_subtitle_ass": str(native_ass_path) if native_ass_path else "",
        "native_subtitle_cues": native_ass_cues,
        "bin_items": len(bin_entries),
        "scene_markers": len(guides),
        "referenced_media": sorted(referenced_relpaths),
        "baked_effects": baked_effects_doc,
    }


def _attach_audio_filters(
    entry: ET.Element,
    cl,
    in_f: int,
    dur_f: int,
    fps: int,
    next_fid,
    *,
    apply_fade_in: bool = True,
    apply_fade_out: bool = True,
) -> None:
    if abs(float(cl.volume) - 1.0) >= 0.01:
        db = -60.0 if cl.volume <= 0.001 else max(-60.0, min(24.0, 20.0 * math.log10(float(cl.volume))))
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "volume")
        _add_prop(f, "kdenlive_id", "volume")
        _add_prop(f, "level", f"{db:.2f}")

    pan = _effective_pan(cl)
    if abs(pan) >= 0.02:
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "panner")
        _add_prop(f, "kdenlive_id", "audiopan")
        _add_prop(f, "start", f"{(pan + 1.0) / 2.0:.3f}")

    if apply_fade_in and cl.fade_in_ms:
        fi = min(dur_f, max(1, _ms_to_frames(cl.fade_in_ms, fps)))
        f = ET.SubElement(
            entry, "filter", {"id": next_fid(), "in": str(in_f), "out": str(in_f + fi - 1)}
        )
        _add_prop(f, "mlt_service", "volume")
        _add_prop(f, "kdenlive_id", "fadein")
        _add_prop(f, "gain", "0")
        _add_prop(f, "end", "1")

    if apply_fade_out and cl.fade_out_ms:
        fo = min(dur_f, max(1, _ms_to_frames(cl.fade_out_ms, fps)))
        end_f = in_f + dur_f - 1
        f = ET.SubElement(
            entry, "filter", {"id": next_fid(), "in": str(max(in_f, end_f - fo + 1)), "out": str(end_f)}
        )
        _add_prop(f, "mlt_service", "volume")
        _add_prop(f, "kdenlive_id", "fadeout")
        _add_prop(f, "gain", "1")
        _add_prop(f, "end", "0")


def _attach_video_filters(
    entry: ET.Element,
    cl,
    shot,
    in_f: int,
    dur_f: int,
    width: int,
    height: int,
    fps: int,
    next_fid,
) -> None:
    rect = _qtblend_rect_expr(cl, shot, width, height, fps, dur_f)
    if rect:
        f = ET.SubElement(
            entry, "filter", {"id": next_fid(), "in": str(in_f), "out": str(in_f + dur_f - 1)}
        )
        _add_prop(f, "mlt_service", "qtblend")
        _add_prop(f, "kdenlive_id", "qtblend")
        _add_prop(f, "rect", rect)
        _add_prop(f, "compositing", "0")
        _add_prop(f, "distort", "0")
        _add_prop(f, "rotate_center", "1")

    eff = getattr(cl, "effect", "none")
    if eff == "fade":
        ff = min(dur_f // 2, max(1, _ms_to_frames(400, fps)))
        f_in = ET.SubElement(
            entry, "filter", {"id": next_fid(), "in": str(in_f), "out": str(in_f + ff - 1)}
        )
        _add_prop(f_in, "mlt_service", "brightness")
        _add_prop(f_in, "kdenlive_id", "fade_from_black")
        _add_prop(f_in, "level", f"0=0;{max(1, ff - 1)}=1")
        end_f = in_f + dur_f - 1
        f_out = ET.SubElement(
            entry, "filter", {"id": next_fid(), "in": str(max(in_f, end_f - ff + 1)), "out": str(end_f)}
        )
        _add_prop(f_out, "mlt_service", "brightness")
        _add_prop(f_out, "kdenlive_id", "fade_to_black")
        _add_prop(f_out, "level", f"0=1;{max(1, ff - 1)}=0")
    elif eff == "blur":
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "avfilter.gblur")
        _add_prop(f, "av.sigma", "3")
    elif eff == "vignette":
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "avfilter.vignette")
    elif eff == "bright":
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "avfilter.eq")
        _add_prop(f, "av.brightness", "0.08")
    elif eff == "warm":
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "avfilter.colorbalance")
        _add_prop(f, "av.rs", "0.12")
        _add_prop(f, "av.bs", "-0.08")
    elif eff == "flashback":
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "avfilter.hue")
        _add_prop(f, "av.s", "0.2")
    elif eff == "dream":
        f1 = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f1, "mlt_service", "avfilter.gblur")
        _add_prop(f1, "av.sigma", "1.5")
        f2 = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f2, "mlt_service", "avfilter.eq")
        _add_prop(f2, "av.brightness", "0.06")
    elif eff == "horror":
        f = ET.SubElement(entry, "filter", {"id": next_fid()})
        _add_prop(f, "mlt_service", "avfilter.eq")
        _add_prop(f, "av.saturation", "0.5")
        _add_prop(f, "av.brightness", "-0.06")

    if cl.transition == "crossfade" and cl.transition_ms:
        tf = min(dur_f, max(1, _ms_to_frames(cl.transition_ms, fps)))
        f = ET.SubElement(
            entry, "filter", {"id": next_fid(), "in": str(in_f), "out": str(in_f + tf - 1)}
        )
        _add_prop(f, "mlt_service", "brightness")
        _add_prop(f, "kdenlive_id", "fade_from_black")
        _add_prop(f, "level", f"0=0;{max(1, tf - 1)}=1")


def validate_project(
    kdenlive_path: Path | str,
    *,
    render_sample_mp4: Path | None = None,
    sample_frames: int = 45,
    run_melt: bool = True,
) -> dict[str, Any]:
    """Validate an exported `.kdenlive` project structurally and via headless MLT (`melt`).

    Runs `melt` from `/` (external working directory) and fails on any `failed to load`
    or `invalid` producer error in MLT stderr (even if `melt` exits 0).
    Clearly distinguishes static XML checks, headless MLT verification, and GUI verification.
    """
    path = Path(kdenlive_path).resolve()
    if not path.is_file():
        return {"valid": False, "errors": [f"Không tìm thấy tệp Kdenlive: {path}"]}

    errors: list[str] = []
    warnings: list[str] = []
    try:
        tree = ET.parse(path)
        root_el = tree.getroot()
    except ET.ParseError as exc:
        return {"valid": False, "errors": [f"XML Kdenlive không hợp lệ: {exc}"]}

    if root_el.tag != "mlt":
        errors.append(f"Phần tử gốc không phải <mlt>: {root_el.tag}")

    root_attr = root_el.attrib.get("root", "")
    if root_attr and Path(root_attr).is_absolute():
        base_dir = Path(root_attr).resolve()
    elif root_attr:
        base_dir = (path.parent / root_attr).resolve()
    else:
        base_dir = path.parent.resolve()

    # Verify main_bin has xml_retain=1 (required by Kdenlive bin loader)
    main_bin_el = next(
        (pl for pl in root_el.findall("playlist") if pl.attrib.get("id") == "main_bin"),
        None,
    )
    if main_bin_el is None:
        errors.append("Thiếu playlist `main_bin` trong dự án Kdenlive.")
    else:
        bin_props = {p.attrib.get("name", ""): (p.text or "").strip() for p in main_bin_el.findall("property")}
        if bin_props.get("xml_retain") != "1":
            errors.append("Playlist `main_bin` thiếu thuộc tính `xml_retain=1`.")

    profile_el = root_el.find("profile")
    profile = dict(profile_el.attrib) if profile_el is not None else {}
    if not profile:
        errors.append("Thiếu thẻ <profile> trong tệp Kdenlive.")

    # Verify every external media resource and subtitle file exists relative to `root`
    media_checked: list[str] = []
    missing_media: list[str] = []
    for tag in ("producer", "chain"):
        for el in root_el.findall(tag):
            props = {p.attrib.get("name", ""): (p.text or "").strip() for p in el.findall("property")}
            svc = props.get("mlt_service", "")
            if svc in ("color", "noise", "tone", ""):
                continue
            res = props.get("warp_resource") if svc == "timewarp" else props.get("resource", "")
            if not res:
                continue
            resolved = (base_dir / res).resolve() if not Path(res).is_absolute() else Path(res)
            media_checked.append(res)
            if not resolved.is_file():
                missing_media.append(res)
            elif ".studio/cache/" in res:
                warnings.append(f"Tham chiếu tệp cache tạm (cần di chuyển vào tài nguyên bền vững): {res}")

    subtitle_files: list[str] = []
    subtitle_cue_count = 0

    def _inspect_sub(sf: str) -> None:
        nonlocal subtitle_cue_count
        if not sf or sf in subtitle_files:
            return
        subtitle_files.append(sf)
        resolved_sf = (base_dir / sf).resolve() if not Path(sf).is_absolute() else Path(sf)
        if not resolved_sf.is_file():
            # Also check sequence-bound sibling `.kdenlive{uuid}.ass` next to path
            missing_media.append(sf)
        else:
            txt = resolved_sf.read_text(encoding="utf-8", errors="replace")
            cues = sum(1 for ln in txt.splitlines() if ln.startswith("Dialogue:") or "-->" in ln)
            subtitle_cue_count = max(subtitle_cue_count, cues)
            if cues == 0:
                errors.append(f"Tệp phụ đề không có dòng thoại (0 cues): {sf}")

    for flt in root_el.findall(".//filter"):
        props = {p.attrib.get("name", ""): (p.text or "").strip() for p in flt.findall("property")}
        if props.get("mlt_service") == "avfilter.subtitles":
            _inspect_sub(props.get("av.filename", ""))

    for prop in root_el.findall(".//property"):
        if prop.attrib.get("name") == "kdenlive:sequenceproperties.subtitlesList" and prop.text:
            try:
                rows = json.loads(prop.text)
                if isinstance(rows, list):
                    for row in rows:
                        if isinstance(row, dict) and row.get("file"):
                            _inspect_sub(str(row["file"]))
            except json.JSONDecodeError:
                errors.append("Thuộc tính kdenlive:sequenceproperties.subtitlesList không phải JSON hợp lệ.")

    if missing_media:
        errors.append(f"Thiếu {len(missing_media)} tệp media tham chiếu: {', '.join(missing_media[:5])}")

    # Count tracks & editable timeline entries (supports both Studio IDs and Kdenlive GUI-resaved IDs!)
    def _tractor_props(t: ET.Element) -> dict[str, str]:
        return {p.attrib.get("name", ""): (p.text or "").strip() for p in t.findall("property")}

    all_tractors = root_el.findall("tractor")
    track_tractors = []
    top_tr = None
    for t in all_tractors:
        tid = t.attrib.get("id", "")
        tprops = _tractor_props(t)
        if tprops.get("kdenlive:projectTractor") == "1" or tid == "tractor_project":
            top_tr = t
            continue
        if tid == "tractor_main" or tprops.get("kdenlive:uuid"):
            continue
        if (
            tid.startswith("tractor_")
            or "kdenlive:track_name" in tprops
            or "kdenlive:audio_track" in tprops
            or "kdenlive:trackheight" in tprops
        ):
            track_tractors.append(t)

    if top_tr is None and all_tractors:
        top_tr = all_tractors[-1]

    active_playlist_ids = {
        tr.attrib.get("producer", "")
        for t in track_tractors
        for tr in t.findall("track")
        if tr.attrib.get("producer")
    }
    playlists = [
        pl
        for pl in root_el.findall("playlist")
        if pl.attrib.get("id", "") != "main_bin"
        and (not active_playlist_ids or pl.attrib.get("id", "") in active_playlist_ids)
    ]
    timeline_clip_entries = sum(len(pl.findall("entry")) for pl in playlists)

    if len(track_tractors) < 1 or timeline_clip_entries < 1:
        errors.append("Dự án Kdenlive không có rãnh hoặc clip chỉnh sửa độc lập.")

    # Parse top tractor duration (handles integer frames OR HH:MM:SS.mmm timecode saved by Kdenlive GUI!)
    fps = int(profile.get("frame_rate_num", "30") or 30)
    out_raw = (top_tr.attrib.get("out", "0") if top_tr is not None else "0").strip()
    if ":" in out_raw:
        parts = out_raw.split(":")
        try:
            sec = float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
            out_frames = max(1, int(round(sec * fps)) + 1)
        except (ValueError, IndexError):
            out_frames = 0
    else:
        try:
            out_frames = int(out_raw) + 1
        except ValueError:
            out_frames = 0
    duration_ms = round(out_frames * 1000.0 / max(1, fps))

    # Headless MLT (`melt`) verification — run from `/` to prove launch-directory independence!
    melt_bin = shutil.which("melt") if run_melt else None
    melt_checked = False
    melt_load_ok = False
    melt_render_ok = False
    melt_render_status = "not_run"
    melt_render_duration_ms = 0
    melt_log = ""
    if melt_bin and not errors:
        probe_proc = subprocess.run(
            [melt_bin, str(path), "in=0", f"out={min(max(0, out_frames - 1), 2)}", "-consumer", "null"],
            cwd="/",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        raw_err = probe_proc.stderr or ""
        load_failures = [
            ln.strip()
            for ln in raw_err.splitlines()
            if (
                "failed to load" in ln.lower()
                or "unable to open" in ln.lower()
                or "[producer_xml]" in ln.lower()
            )
            and "dlopen" not in ln.lower()
        ]
        melt_checked = (probe_proc.returncode == 0) and (len(load_failures) == 0)
        melt_load_ok = melt_checked
        melt_log = (raw_err or probe_proc.stdout or "")[-800:]
        if not melt_checked:
            detail = "; ".join(load_failures[:3]) if load_failures else f"exit={probe_proc.returncode}"
            errors.append(f"MLT (`melt`) gặp lỗi tải dự án Kdenlive từ thư mục ngoài: {detail}")

        # 2) Optional representative MP4 render via melt from `/` to prove real visual+audio rendering!
        if melt_checked and render_sample_mp4 is not None:
            melt_render_status = "failed"
            render_sample_mp4 = Path(render_sample_mp4).resolve()
            render_sample_mp4.parent.mkdir(parents=True, exist_ok=True)
            end_f = min(max(0, out_frames - 1), max(1, int(sample_frames) - 1))
            rproc = subprocess.run(
                [
                    melt_bin,
                    str(path),
                    "in=0",
                    f"out={end_f}",
                    "-consumer",
                    f"avformat:{render_sample_mp4}",
                    "vcodec=libx264",
                    "acodec=aac",
                    "ar=48000",
                    "channels=2",
                    "preset=ultrafast",
                    "crf=23",
                ],
                cwd="/",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            r_failures = [
                ln.strip()
                for ln in (rproc.stderr or "").splitlines()
                if ("failed to load" in ln.lower() or "unable to open" in ln.lower())
                and "dlopen" not in ln.lower()
            ]
            if rproc.returncode == 0 and not r_failures and render_sample_mp4.is_file() and render_sample_mp4.stat().st_size > 1024:
                melt_render_ok = True
                melt_render_status = "passed"
                ffprobe = shutil.which("ffprobe")
                if ffprobe:
                    fp = subprocess.run(
                        [
                            ffprobe,
                            "-v",
                            "error",
                            "-show_entries",
                            "format=duration",
                            "-of",
                            "default=noprint_wrappers=1:nokey=1",
                            str(render_sample_mp4),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    if fp.returncode == 0 and fp.stdout.strip():
                        melt_render_duration_ms = round(float(fp.stdout.strip()) * 1000)
            else:
                errors.append(
                    f"Kết xuất kiểm thử bằng MLT thất bại (exit={rproc.returncode}): {('; '.join(r_failures[:2]) or (rproc.stderr or '')[-250:])}"
                )

    return {
        "valid": len(errors) == 0,
        "verification_mode": "headless_mlt" if melt_checked else "xml_static",
        "gui_verified": False,
        "path": str(path),
        "root_attr": root_attr,
        "profile": profile,
        "duration_frames": out_frames,
        "duration_ms": duration_ms,
        "track_count": len(track_tractors),
        "editable_clip_count": timeline_clip_entries,
        "media_checked_count": len(media_checked),
        "missing_media": missing_media,
        "subtitle_files": subtitle_files,
        "subtitle_cue_count": subtitle_cue_count,
        "melt_checked": melt_checked,
        "melt_load_ok": melt_load_ok,
        "melt_render_ok": melt_render_ok,
        "melt_render_status": melt_render_status,
        "melt_render_duration_ms": melt_render_duration_ms,
        "warnings": warnings,
        "errors": errors,
        "melt_log_tail": melt_log,
    }


def compare_render_equivalence(
    ffmpeg_mp4: Path | str,
    mlt_mp4: Path | str,
    *,
    sample_times_s: list[float] | None = None,
    max_frame_mae: float = 28.0,
    max_audio_rms_diff_db: float = 6.0,
) -> dict[str, Any]:
    """Compare decoded frames and audio RMS levels between an FFmpeg render and an MLT/Kdenlive render."""
    import numpy as np
    from PIL import Image
    import io

    ff_path = Path(ffmpeg_mp4).resolve()
    mlt_path = Path(mlt_mp4).resolve()
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        raise StudioError("Cần ffmpeg và ffprobe để so sánh tương đương kết xuất.")

    def _dur_s(p: Path) -> float:
        r = subprocess.run(
            [ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(p)],
            capture_output=True, text=True, timeout=15,
        )
        return float(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else 0.0

    def _frame_rgb(p: Path, t: float) -> np.ndarray | None:
        r = subprocess.run(
            [ffmpeg_bin, "-v", "error", "-ss", f"{t:.3f}", "-i", str(p), "-frames:v", "1", "-vf", "scale=160:90", "-f", "image2pipe", "-vcodec", "png", "-"],
            capture_output=True, timeout=20,
        )
        if r.returncode != 0 or not r.stdout:
            return None
        with Image.open(io.BytesIO(r.stdout)) as im:
            return np.asarray(im.convert("RGB"), dtype=np.float32)

    def _audio_rms_db(p: Path, limit_s: float) -> float | None:
        r = subprocess.run(
            [ffmpeg_bin, "-v", "error", "-t", f"{limit_s:.3f}", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
            capture_output=True, timeout=20,
        )
        if r.returncode != 0 or not r.stdout:
            return None
        samples = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size == 0:
            return None
        rms = float(np.sqrt(np.mean(samples * samples)))
        return round(20.0 * math.log10(max(rms, 1e-6)), 2)

    d_ff = _dur_s(ff_path)
    d_mlt = _dur_s(mlt_path)
    overlap = max(0.2, min(d_ff, d_mlt))
    times = sample_times_s or [round(overlap * f, 3) for f in (0.15, 0.5, 0.85)]

    valid_times = [t for t in times if t < overlap]
    frame_diffs = []
    decode_failures = 0
    for t in valid_times:
        fa = _frame_rgb(ff_path, t)
        fb = _frame_rgb(mlt_path, t)
        if fa is not None and fb is not None and fa.shape == fb.shape:
            mae = round(float(np.mean(np.abs(fa - fb))), 2)
            frame_diffs.append({"time_s": t, "mae_rgb": mae, "within_tolerance": mae <= max_frame_mae})
        else:
            decode_failures += 1

    rms_ff = _audio_rms_db(ff_path, overlap)
    rms_mlt = _audio_rms_db(mlt_path, overlap)
    rms_diff = round(abs(rms_ff - rms_mlt), 2) if (rms_ff is not None and rms_mlt is not None) else None

    frames_ok = (
        bool(frame_diffs)
        and decode_failures == 0
        and len(frame_diffs) == len(valid_times)
        and all(f["within_tolerance"] for f in frame_diffs)
    )
    # If FFmpeg render has audio, MLT render MUST also produce measurable audio within tolerance
    if rms_ff is not None:
        audio_ok = rms_diff is not None and rms_diff <= max_audio_rms_diff_db
    else:
        audio_ok = rms_mlt is None or rms_mlt <= -55.0
    return {
        "equivalent": frames_ok and audio_ok,
        "ffmpeg_duration_s": round(d_ff, 3),
        "mlt_duration_s": round(d_mlt, 3),
        "compared_window_s": round(overlap, 3),
        "decode_failures": decode_failures,
        "frame_samples": frame_diffs,
        "ffmpeg_audio_rms_db": rms_ff,
        "mlt_audio_rms_db": rms_mlt,
        "audio_rms_diff_db": rms_diff,
        "tolerances": {"max_frame_mae": max_frame_mae, "max_audio_rms_diff_db": max_audio_rms_diff_db},
    }
