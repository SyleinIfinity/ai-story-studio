"""Reusable Limited 2D Character Animation & Active Speaker Focus Compositor.

Renders genuine 2D limited-animation video clips (H.264/yuv420p) from approved 2D cartoon
source art, validated Rhubarb phonetic mouth cues, character-specific facial anchors,
blinking/breathing performance cycles, and cinematic active-speaker framing.

Key invariants:
- Mouth and eyelid layers are painted directly in source-image pixel space BEFORE any camera
  zoom/pan crop is applied, so camera movement NEVER displaces mouth layers (0 px drift).
- Skin tone and outline ink color are sampled directly from the approved character's face
  around the anchor (with soft feathered patch edges), preventing generic floating mouths.
- Active Speaker Focus uses cinematic framing + subtle directional lighting emphasis rather
  than distracting UI boxes or glowing borders.
- Strictly obeys `lipsync.should_animate_mouth()` so narration, off-screen speech,
  impersonations, and unconscious characters never animate erroneously.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import lipsync


def _sample_skin_and_ink(img: Image.Image, cx: float, cy: float, mw: float, mh: float) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Sample surrounding cheek/chin skin color and dark ink line color near the mouth anchor."""
    arr = np.asarray(img.convert("RGB"))
    h, w = arr.shape[:2]
    # Sample bright cheek ring around the mouth (avoiding dark chin shadow or moustache above)
    samples = []
    for dx, dy in [(-1.20, -0.15), (1.20, -0.15), (-0.85, 0.95), (0.85, 0.95), (0.0, 1.15)]:
        px = int(max(1, min(w - 2, round(cx + dx * mw * 0.5))))
        py = int(max(1, min(h - 2, round(cy + dy * mh * 0.55))))
        patch = arr[max(0, py - 2) : min(h, py + 3), max(0, px - 2) : min(w, px + 3)]
        if patch.size:
            samples.append(np.percentile(patch.reshape(-1, 3), 72, axis=0))
    if samples:
        skin_rgb = np.percentile(np.vstack(samples), 68, axis=0)
    else:
        skin_rgb = np.array([214, 185, 152], dtype=np.float32)

    # Sample darkest pixels inside the mouth box to match the artwork's ink outline color
    x0 = max(0, int(cx - mw * 0.7))
    x1 = min(w, int(cx + mw * 0.7))
    y0 = max(0, int(cy - mh * 0.7))
    y1 = min(h, int(cy + mh * 0.7))
    roi = arr[y0:y1, x0:x1].reshape(-1, 3)
    if roi.size:
        lum = roi[:, 0] * 0.299 + roi[:, 1] * 0.587 + roi[:, 2] * 0.114
        dark = roi[lum <= np.percentile(lum, 12)]
        ink_rgb = np.median(dark, axis=0) if len(dark) else np.array([34, 24, 22])
    else:
        ink_rgb = np.array([34, 24, 22])

    # Keep ink dark enough for clean cel-shaded outline without harsh pure black
    ink_rgb = np.clip(ink_rgb * 0.85, 18, 65)
    return tuple(int(v) for v in skin_rgb), tuple(int(v) for v in ink_rgb)


def _draw_mouth_viseme(
    base_rgba: Image.Image,
    viseme: str,
    anchor: dict[str, float],
    skin_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    emotion_valence: float = 0.0,
) -> Image.Image:
    """Composite an art-matched 2D cel-shaded mouth shape for Preston Blair visemes (A-H, X).

    - ``X`` / ``A``: closed neutral/pressed line (preserves bilabial closure & pauses)
    - ``B``: narrow slightly open teeth/consonant slit
    - ``C`` / ``E``: medium open vowel mouth
    - ``D``: wide open emphatic vowel (ah/a)
    - ``F``: rounded/pursed vowel or f/v lip contact
    - ``G``: upper teeth resting on lower lip
    - ``H``: open mouth with subtle tongue tip
    """
    w, h = base_rgba.size
    cx = float(anchor["x"]) * w
    cy = float(anchor["y"]) * h
    mw = max(10.0, float(anchor.get("width", 0.032)) * w)
    mh = max(6.0, float(anchor.get("height", 0.018)) * h)
    line_w = max(2, int(round(anchor.get("line_px", max(2.0, mw * 0.065)))))

    # When resting completely silent ('X'), keep the original hand-drawn artwork intact!
    if viseme == "X":
        return base_rgba

    out = base_rgba.copy()

    # 1. Soft skin-matched feathered patch tightly covering only the static painted mouth
    pad_w = mw * 0.58
    pad_h = mh * 0.62
    patch_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(patch_layer)
    pdraw.ellipse(
        [cx - pad_w, cy - pad_h, cx + pad_w, cy + pad_h],
        fill=(*skin_rgb, 245),
    )
    patch_layer = patch_layer.filter(ImageFilter.GaussianBlur(radius=max(1.2, mw * 0.06)))
    out.alpha_composite(patch_layer)

    # 2. Draw crisp 2D cel-shaded viseme matching the character's ink weight & warm palette
    mouth_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    mdraw = ImageDraw.Draw(mouth_layer)
    cavity = (max(20, int(ink_rgb[0] * 1.45)), max(14, int(ink_rgb[1] * 0.95)), max(14, int(ink_rgb[2] * 0.95)), 255)
    tongue = (158, 78, 72, 255)
    teeth = (232, 224, 210, 255)
    lip_tint = (
        int(max(0, min(255, skin_rgb[0] * 0.82 + 12))),
        int(max(0, min(255, skin_rgb[1] * 0.68))),
        int(max(0, min(255, skin_rgb[2] * 0.68))),
        255,
    )
    ink = (*ink_rgb, 255)
    curve = emotion_valence * mh * 0.28  # negative = tense/grief downturn, positive = gentle smile

    if viseme == "A":
        # Firm closed bilabial (m/b/p)
        pts = [
            (cx - mw * 0.44, cy + curve),
            (cx, cy - curve * 0.4),
            (cx + mw * 0.44, cy + curve),
        ]
        mdraw.line(pts, fill=ink, width=line_w, joint="curve")
    elif viseme == "B":
        # Slightly open consonant / clenched teeth
        rx, ry = mw * 0.44, mh * 0.36
        mdraw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry, fill=cavity, outline=ink, width=line_w)
        mdraw.line([(cx - rx * 0.72, cy), (cx + rx * 0.72, cy)], fill=teeth, width=max(1, int(ry * 0.75)))
    elif viseme in ("C", "E"):
        # Medium open vowel
        rx = mw * (0.48 if viseme == "C" else 0.42)
        ry = mh * (0.58 if viseme == "C" else 0.50)
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        # Subtle upper teeth bar + warm lower tongue
        mdraw.rectangle([cx - rx * 0.58, cy - ry * 0.82, cx + rx * 0.58, cy - ry * 0.35], fill=teeth)
        mdraw.chord([cx - rx * 0.68, cy - ry * 0.05, cx + rx * 0.68, cy + ry * 0.92], start=0, end=180, fill=tongue)
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=ink, width=line_w)
    elif viseme == "D":
        # Wide open emphatic vowel
        rx, ry = mw * 0.52, mh * 0.82
        mdraw.ellipse([cx - rx, cy - ry * 0.85, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.rectangle([cx - rx * 0.62, cy - ry * 0.72, cx + rx * 0.62, cy - ry * 0.25], fill=teeth)
        mdraw.chord([cx - rx * 0.70, cy + ry * 0.05, cx + rx * 0.70, cy + ry * 0.96], start=0, end=180, fill=tongue)
        mdraw.ellipse([cx - rx, cy - ry * 0.85, cx + rx, cy + ry], outline=ink, width=line_w)
    elif viseme == "F":
        # Rounded / pursed (o, u, f, v)
        rx, ry = mw * 0.29, mh * 0.46
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.arc([cx - rx * 1.15, cy - ry * 1.1, cx + rx * 1.15, cy + ry * 1.1], start=20, end=160, fill=lip_tint, width=max(1, line_w - 1))
    elif viseme == "G":
        # Upper teeth on lower lip
        rx, ry = mw * 0.42, mh * 0.40
        mdraw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry * 0.7, fill=cavity, outline=ink, width=line_w)
        mdraw.rectangle([cx - rx * 0.65, cy - ry * 0.78, cx + rx * 0.65, cy + ry * 0.1], fill=teeth)
        mdraw.line([(cx - rx * 0.8, cy + ry * 0.5), (cx + rx * 0.8, cy + ry * 0.5)], fill=ink, width=line_w)
    elif viseme == "H":
        # Open with visible tongue lift (l/n)
        rx, ry = mw * 0.46, mh * 0.62
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.chord([cx - rx * 0.62, cy - ry * 0.25, cx + rx * 0.62, cy + ry * 0.88], start=10, end=170, fill=tongue)
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=ink, width=line_w)

    out.alpha_composite(mouth_layer)
    return out


def _draw_eyelid_blink(
    base_rgba: Image.Image,
    eye_anchor: dict[str, float],
    blink_amount: float,
    skin_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
) -> Image.Image:
    """Paint subtle cel-shaded upper eyelid closure during natural blinks (0.0 open -> 1.0 closed)."""
    if blink_amount <= 0.05:
        return base_rgba
    w, h = base_rgba.size
    out = base_rgba.copy()
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    ew = max(8.0, float(eye_anchor.get("width", 0.022)) * w)
    eh = max(5.0, float(eye_anchor.get("height", 0.012)) * h)
    lid_rgb = (
        int(max(0, min(255, skin_rgb[0] * 0.90))),
        int(max(0, min(255, skin_rgb[1] * 0.87))),
        int(max(0, min(255, skin_rgb[2] * 0.85))),
        int(round(235 * blink_amount)),
    )
    ink = (*ink_rgb, int(round(255 * blink_amount)))
    line_w = max(2, int(round(ew * 0.09)))
    for kx, ky in (("left_x", "left_y"), ("right_x", "right_y")):
        if kx not in eye_anchor or ky not in eye_anchor:
            continue
        ex = float(eye_anchor[kx]) * w
        ey = float(eye_anchor[ky]) * h
        close_h = eh * blink_amount
        draw.ellipse([ex - ew * 0.56, ey - eh * 0.55, ex + ew * 0.56, ey - eh * 0.55 + close_h * 1.15], fill=lid_rgb)
        if blink_amount >= 0.72:
            draw.arc([ex - ew * 0.52, ey - eh * 0.15, ex + ew * 0.52, ey + eh * 0.55], start=15, end=165, fill=ink, width=line_w)
    out.alpha_composite(layer)
    return out


def _apply_cinematic_focus(
    frame_rgb: Image.Image,
    focus_x: float,
    focus_y: float,
    strength: float = 0.24,
) -> Image.Image:
    """Apply subtle cinematic directional falloff toward the active speaker (NO highlight boxes)."""
    if strength <= 0.01:
        return frame_rgb
    arr = np.asarray(frame_rgb, dtype=np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    dx = (xx / max(1, w - 1) - focus_x) * 1.15
    dy = (yy / max(1, h - 1) - focus_y) * 1.45
    dist = np.sqrt(dx * dx + dy * dy)
    # Soft natural pool of lamp light around focus subject; gently dims distant non-speaker side
    falloff = np.clip((dist - 0.26) / 0.72, 0.0, 1.0)
    gain = 1.0 - strength * (falloff * falloff)
    out = np.clip(arr * gain[:, :, None], 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGB")


def _crop_camera(
    img: Image.Image,
    zoom: float,
    focus_x: float,
    focus_y: float,
    out_w: int,
    out_h: int,
    breath_y_px: float = 0.0,
) -> Image.Image:
    """Apply smooth camera zoom/pan AFTER facial layers are composited -> 0 px mouth drift."""
    iw, ih = img.size
    zoom = max(1.0, float(zoom))
    crop_w = iw / zoom
    crop_h = ih / zoom
    cx = focus_x * iw
    cy = focus_y * ih + breath_y_px
    x0 = max(0.0, min(iw - crop_w, cx - crop_w / 2.0))
    y0 = max(0.0, min(ih - crop_h, cy - crop_h / 2.0))
    box = (x0, y0, x0 + crop_w, y0 + crop_h)
    return img.crop(box).resize((out_w, out_h), Image.Resampling.LANCZOS)


def render_animated_shot(
    image_path: Path,
    out_mp4: Path,
    duration_s: float,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    mouth_cues: list[dict[str, Any]] | None = None,
    dialogue_offset_s: float = 0.0,
    dialogue_source: str = "narration",
    actual_speaker: str = "",
    apparent_speaker: str = "",
    visible_characters: list[str] | None = None,
    target_character: str = "",
    mouth_anchor: dict[str, float] | None = None,
    eye_anchor: dict[str, float] | None = None,
    listener_eye_anchor: dict[str, float] | None = None,
    enable_blink: bool = True,
    enable_breathing: bool = True,
    emotion_valence: float = 0.0,
    focus_start: tuple[float, float, float] = (1.0, 0.5, 0.5),
    focus_end: tuple[float, float, float] = (1.08, 0.5, 0.5),
    focus_lighting_strength: float = 0.0,
    crf: int = 19,
) -> dict[str, Any]:
    """Render a limited-2D-animated shot to H.264/yuv420p MP4 via piped FFmpeg rawvideo.

    Returns an audit dictionary confirming whether mouth animation was permitted or blocked
    by the active-speaker guard, total frames rendered, and exact animation parameters.
    """
    image_path = Path(image_path)
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Enforce active-speaker / dialogue-source mouth animation safety guard
    allowed, reason = lipsync.should_animate_mouth(
        dialogue_source=dialogue_source,
        actual_speaker=actual_speaker,
        apparent_speaker=apparent_speaker,
        visible_characters=visible_characters or [],
        target_character=target_character,
    )
    use_mouth = bool(allowed and mouth_cues and mouth_anchor)

    with Image.open(image_path) as raw:
        # Fit base artwork to clean 16:9 canvas so normalized anchors are deterministic
        src_rgba = raw.convert("RGBA")
        sw, sh = src_rgba.size
        target_ratio = width / height
        src_ratio = sw / sh
        if abs(src_ratio - target_ratio) > 0.02:
            if src_ratio > target_ratio:
                nw = int(round(sh * target_ratio))
                left = (sw - nw) // 2
                src_rgba = src_rgba.crop((left, 0, left + nw, sh))
            else:
                nh = int(round(sw / target_ratio))
                top = (sh - nh) // 2
                src_rgba = src_rgba.crop((0, top, sw, top + nh))
        src_rgba = src_rgba.resize((width, height), Image.Resampling.LANCZOS)

    skin_rgb, ink_rgb = ((210, 180, 150), (34, 24, 22))
    if mouth_anchor:
        skin_rgb, ink_rgb = _sample_skin_and_ink(
            src_rgba,
            mouth_anchor["x"] * width,
            mouth_anchor["y"] * height,
            max(10.0, mouth_anchor.get("width", 0.032) * width),
            max(6.0, mouth_anchor.get("height", 0.018) * height),
        )
    elif eye_anchor:
        skin_rgb, ink_rgb = _sample_skin_and_ink(
            src_rgba,
            eye_anchor["left_x"] * width,
            eye_anchor["left_y"] * height,
            width * 0.03,
            height * 0.02,
        )

    listener_skin_rgb, listener_ink_rgb = skin_rgb, ink_rgb
    if listener_eye_anchor:
        listener_skin_rgb, listener_ink_rgb = _sample_skin_and_ink(
            src_rgba,
            listener_eye_anchor["left_x"] * width,
            listener_eye_anchor["left_y"] * height,
            width * 0.03,
            height * 0.02,
        )

    # Pre-cache static viseme bases for fast frame rendering!
    viseme_cache: dict[str, Image.Image] = {"X": src_rgba}
    if use_mouth:
        used_visemes = {c["value"] for c in mouth_cues} | {"X"}
        for v in used_visemes:
            if v != "X":
                viseme_cache[v] = _draw_mouth_viseme(src_rgba, v, mouth_anchor, skin_rgb, ink_rgb, emotion_valence)

    total_frames = max(1, int(round(duration_s * fps)))
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps),
        "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    # Deterministic natural blink schedule (every ~3.6s, 140ms blink; listener offset by 1.9s)
    blink_times = [t for t in np.arange(1.4, duration_s + 0.5, 3.6)] if (enable_blink and eye_anchor) else []
    listener_blinks = [t for t in np.arange(2.1, duration_s + 0.5, 4.1)] if (enable_blink and listener_eye_anchor) else []

    def blink_val(t_s: float, schedule: list[float]) -> float:
        for bt in schedule:
            dt = abs(t_s - bt)
            if dt < 0.085:
                return max(0.0, 1.0 - (dt / 0.085) ** 2)
        return 0.0

    z0, fx0, fy0 = focus_start
    z1, fx1, fy1 = focus_end
    visemes_used = set()

    try:
        for fi in range(total_frames):
            t = fi / fps
            u = fi / max(1, total_frames - 1)
            # Smooth ease-in-out camera transition
            ease = u * u * (3.0 - 2.0 * u)
            z = z0 + (z1 - z0) * ease
            fx = fx0 + (fx1 - fx0) * ease
            fy = fy0 + (fy1 - fy0) * ease

            v = lipsync.viseme_at(mouth_cues, t - dialogue_offset_s) if use_mouth else "X"
            visemes_used.add(v)
            frame_rgba = viseme_cache.get(v, src_rgba)

            if eye_anchor:
                bv = blink_val(t, blink_times)
                if bv > 0.05:
                    frame_rgba = _draw_eyelid_blink(frame_rgba, eye_anchor, bv, skin_rgb, ink_rgb)
            if listener_eye_anchor:
                lbv = blink_val(t, listener_blinks)
                if lbv > 0.05:
                    frame_rgba = _draw_eyelid_blink(frame_rgba, listener_eye_anchor, lbv, listener_skin_rgb, listener_ink_rgb)

            breath_px = (math.sin(2.0 * math.pi * t / 4.2) * 1.8) if enable_breathing else 0.0
            rgb = frame_rgba.convert("RGB")
            if focus_lighting_strength > 0.01:
                rgb = _apply_cinematic_focus(rgb, fx, fy, strength=focus_lighting_strength)
            cropped = _crop_camera(rgb, z, fx, fy, width, height, breath_y_px=breath_px)
            proc.stdin.write(cropped.tobytes())
    finally:
        proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg animated shot render failed (rc={rc}) for {out_mp4}")

    return {
        "out_mp4": str(out_mp4),
        "frames": total_frames,
        "duration_s": round(total_frames / fps, 3),
        "mouth_animated": use_mouth,
        "guard_reason": reason,
        "visemes_used": sorted(visemes_used),
        "blink_enabled": bool(blink_times or listener_blinks),
        "focus_lighting_strength": focus_lighting_strength,
    }
