"""Reusable Limited 2D Character Animation & Active Speaker Focus Compositor (V2.1).

Renders genuine 2D limited-animation video clips (H.264/yuv420p) from approved 2D cartoon
source art, validated Rhubarb phonetic mouth cues, character-specific hand-drawn mouth
sprite packs, natural eyelid blinks, localized expression micro-motion, and cinematic
active-speaker framing.

Canonical V2.1 invariants:
- Default production method is ``sprite_expression`` (Method C): character-specific
  hand-drawn mouth sprites matched in local skin luminance/color with feathered alpha
  blending, genuine closed resting mouth plate support, natural eyelid blinks, and
  ZERO camera-shift breathing.
- ``forbid_procedural_fallback=True`` prevents silent degradation to rejected geometric
  PIL mouth ovals when a character sprite pack is missing.
- ``procedural_benchmark_only`` (Method A) is retained strictly for explicit benchmark
  comparison against V2 baseline.
- Facial layers are composited in source-image pixel space BEFORE any camera zoom/pan
  crop is applied, guaranteeing 0 px drift under camera movement.
- Strictly obeys ``lipsync.should_animate_mouth()`` so narration, off-screen speech,
  supernatural impersonation, and unconscious characters never animate erroneously.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import lipsync

ANIMATION_ENGINE_VERSION = "v2.1-sprite-expression-1"

VISEME_TO_SPRITE_STATE: dict[str, tuple[str, float, float]] = {
    # viseme -> (sprite_key, scale_x, scale_y)
    "X": ("closed", 1.00, 1.00),
    "A": ("closed", 0.98, 0.96),
    "B": ("narrow", 0.98, 0.98),
    "G": ("narrow", 0.96, 1.04),
    "C": ("open", 0.96, 1.02),
    "E": ("open", 0.94, 0.96),
    "H": ("open", 0.96, 1.06),
    "D": ("open", 0.94, 1.18),
    "F": ("round", 0.96, 1.04),
}


def _sample_skin_and_ink(
    img: Image.Image,
    cx: float,
    cy: float,
    mw: float,
    mh: float,
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Sample surrounding cheek/chin skin color and dark ink line color near the anchor."""
    arr = np.asarray(img.convert("RGB"))
    h, w = arr.shape[:2]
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

    ink_rgb = np.clip(ink_rgb * 0.85, 18, 65)
    return tuple(int(v) for v in skin_rgb), tuple(int(v) for v in ink_rgb)


def load_character_sprite_pack(
    sprite_dir: Path | str | None,
    character_id: str,
) -> dict[str, Any] | None:
    """Load a character's hand-drawn mouth sprite pack from ``sprite_dir/manifest.json``.

    Expected manifest layout:
    {
      "version": "v2.1-sprites-1",
      "characters": {
        "nuong": {
          "facing": "left",
          "preserve_upper_margin": false,
          "sprites": {
            "closed": "nuong_closed.png",
            "narrow": "nuong_narrow.png",
            "open": "nuong_open.png",
            "round": "nuong_round.png"
          }
        }
      }
    }
    """
    if not sprite_dir or not character_id:
        return None
    base = Path(sprite_dir)
    manifest_path = base / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    char_cfg = (manifest.get("characters") or {}).get(character_id)
    if not char_cfg:
        return None
    sprite_paths: dict[str, Path] = {}
    hashes: dict[str, str] = {}
    for key in ("closed", "narrow", "open", "round"):
        rel = (char_cfg.get("sprites") or {}).get(key)
        if not rel:
            return None
        p = (base / rel).resolve()
        if not p.is_file():
            return None
        sprite_paths[key] = p
        hashes[key] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    # Optional dedicated 'wide' emphatic sprite (e.g., Father's wide-open D viseme)
    wide_rel = (char_cfg.get("sprites") or {}).get("wide")
    if wide_rel:
        wp = (base / wide_rel).resolve()
        if wp.is_file():
            sprite_paths["wide"] = wp
            hashes["wide"] = hashlib.sha256(wp.read_bytes()).hexdigest()[:16]
    return {
        "character_id": character_id,
        "version": str(manifest.get("version") or "v2.1-sprites"),
        "facing": str(char_cfg.get("facing") or "front"),
        "has_moustache": bool(char_cfg.get("has_moustache", False)),
        "scale_boost": float(char_cfg.get("scale_boost", 1.0)),
        "y_bias": float(char_cfg.get("y_bias", 0.0)),
        "paths": sprite_paths,
        "hashes": hashes,
    }


def _match_sprite_lighting(
    sprite_rgb: np.ndarray,
    target_patch_rgb: np.ndarray,
    has_moustache: bool = False,
) -> np.ndarray:
    """Match a hand-drawn mouth sprite's skin luminance/color smoothly to target face lighting.

    Samples bright perimeter skin pixels (excluding dark ink/cavity/moustache) from both
    sprite and target face patch, then applies a bounded per-channel affine lighting gain
    so the sprite integrates cleanly into warm oil-lamp or cool dusk scenes without
    washing out dark ink outlines or interior tongue/teeth contrast.
    """
    h, w = sprite_rgb.shape[:2]
    # Perimeter ring mask (outer 22% excluding top edge if character has a moustache)
    yy, xx = np.mgrid[0:h, 0:w]
    nx = (xx / max(1, w - 1) - 0.5) * 2.0
    ny = (yy / max(1, h - 1) - 0.5) * 2.0
    ring = (nx * nx + ny * ny) >= 0.52
    if has_moustache:
        # Exclude top moustache band when estimating cheek/chin skin tone
        ring &= ny >= -0.05

    src_px = sprite_rgb[ring].astype(np.float32)
    dst_px = target_patch_rgb[ring].astype(np.float32)
    if src_px.size < 12 or dst_px.size < 12:
        return sprite_rgb

    # Select warm/bright skin percentiles (exclude dark outlines & creases)
    src_lum = src_px[:, 0] * 0.299 + src_px[:, 1] * 0.587 + src_px[:, 2] * 0.114
    dst_lum = dst_px[:, 0] * 0.299 + dst_px[:, 1] * 0.587 + dst_px[:, 2] * 0.114
    src_skin = src_px[src_lum >= np.percentile(src_lum, 55)]
    dst_skin = dst_px[dst_lum >= np.percentile(dst_lum, 55)]
    if src_skin.size < 6 or dst_skin.size < 6:
        return sprite_rgb

    src_med = np.median(src_skin, axis=0)
    dst_med = np.median(dst_skin, axis=0)
    gain = np.clip((dst_med + 8.0) / (src_med + 8.0), 0.72, 1.32)

    # Apply full lighting gain to mid/high luminance (skin/lips) and gentler gain to dark ink
    lum = (
        sprite_rgb[:, :, 0] * 0.299
        + sprite_rgb[:, :, 1] * 0.587
        + sprite_rgb[:, :, 2] * 0.114
    ) / 255.0
    weight = np.clip((lum - 0.16) / 0.34, 0.25, 1.0)[:, :, None]
    eff_gain = 1.0 + (gain[None, None, :] - 1.0) * weight
    matched = np.clip(sprite_rgb.astype(np.float32) * eff_gain, 0, 255).astype(np.uint8)
    return matched


def _composite_mouth_sprite(
    base_rgba: Image.Image,
    sprite_img: Image.Image,
    viseme: str,
    anchor: dict[str, float],
    *,
    sprite_facing: str = "front",
    shot_facing: str = "",
    has_moustache: bool = False,
    scale_boost: float = 1.0,
    y_bias: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    expression_micro: bool = True,
) -> Image.Image:
    """Composite a hand-drawn character mouth sprite seamlessly onto ``base_rgba``."""
    bw, bh = base_rgba.size
    cx = float(anchor["x"]) * bw
    cy = float(anchor["y"]) * bh
    mw = max(14.0, float(anchor.get("width", 0.042)) * bw)
    mh = max(10.0, float(anchor.get("height", 0.026)) * bh)

    # Expand sprite patch generously around mouth so surrounding lip/chin shading blends seamlessly
    patch_w = max(18, int(round(mw * 1.85 * scale_boost * scale_x)))
    patch_h = max(14, int(round(mh * 1.95 * scale_boost * scale_y)))
    cy_adj = cy + y_bias * patch_h

    spr = sprite_img.convert("RGB")
    if shot_facing and sprite_facing in ("left", "right") and shot_facing in ("left", "right") and shot_facing != sprite_facing:
        spr = spr.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    spr_resized = spr.resize((patch_w, patch_h), Image.Resampling.LANCZOS)

    x0 = int(round(cx - patch_w / 2.0))
    y0 = int(round(cy_adj - patch_h / 2.0))
    x1 = x0 + patch_w
    y1 = y0 + patch_h

    # Clamp safely to frame bounds
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(bw, x1)
    dy1 = min(bh, y1)
    if dx1 <= dx0 or dy1 <= dy0:
        return base_rgba
    cw, ch = dx1 - dx0, dy1 - dy0

    base_rgb = np.asarray(base_rgba.convert("RGB"))
    dst_crop = base_rgb[dy0:dy1, dx0:dx1]
    spr_arr = np.asarray(spr_resized)[sy0 : sy0 + ch, sx0 : sx0 + cw]

    matched_spr = _match_sprite_lighting(spr_arr, dst_crop, has_moustache=has_moustache)

    # Smooth elliptical feather mask: solid core over mouth/lips, soft cosine falloff into cheek/chin skin
    yy, xx = np.mgrid[0:ch, 0:cw]
    nx = ((xx + sx0) / max(1, patch_w - 1) - 0.5) * 2.0
    ny = ((yy + sy0) / max(1, patch_h - 1) - 0.5) * 2.0
    # Slight asymmetric top feather when character has moustache so moustache hairs stay crisp
    if has_moustache:
        ny_eff = np.where(ny < 0, ny * 1.15, ny)
    else:
        ny_eff = ny
    r = np.sqrt(nx * nx + ny_eff * ny_eff)
    # Fully opaque inside r <= 0.56, smooth cosine fade to 0 at r >= 0.96
    alpha = np.clip((0.96 - r) / (0.96 - 0.56), 0.0, 1.0)
    alpha = 0.5 - 0.5 * np.cos(alpha * math.pi)

    blended = (
        matched_spr.astype(np.float32) * alpha[:, :, None]
        + dst_crop.astype(np.float32) * (1.0 - alpha[:, :, None])
    )

    # Subtle localized jaw/chin micro-shadow for Method C (expression_micro) on open vowels
    if expression_micro and viseme in ("C", "D", "E", "H", "F"):
        jaw_strength = {"D": 0.085, "C": 0.055, "H": 0.06, "E": 0.045, "F": 0.04}.get(viseme, 0.0)
        jaw_mask = np.clip((ny - 0.25) / 0.55, 0.0, 1.0) * np.clip(1.0 - np.abs(nx) * 1.15, 0.0, 1.0) * (1.0 - np.clip((r - 0.72) / 0.26, 0.0, 1.0))
        blended *= 1.0 - jaw_strength * jaw_mask[:, :, None]

    out_rgb = base_rgb.copy()
    out_rgb[dy0:dy1, dx0:dx1] = np.clip(blended, 0, 255).astype(np.uint8)
    return Image.fromarray(out_rgb, mode="RGB").convert("RGBA")


def _draw_mouth_viseme_procedural(
    base_rgba: Image.Image,
    viseme: str,
    anchor: dict[str, float],
    skin_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    emotion_valence: float = 0.0,
) -> Image.Image:
    """LEGACY V2 BASELINE ONLY (Method A): procedural PIL geometric mouth shapes.

    Retained strictly for controlled A/B/C benchmark comparison. Must NOT be used as a
    silent fallback in canonical V2.1 production mode.
    """
    w, h = base_rgba.size
    cx = float(anchor["x"]) * w
    cy = float(anchor["y"]) * h
    mw = max(10.0, float(anchor.get("width", 0.032)) * w)
    mh = max(6.0, float(anchor.get("height", 0.018)) * h)
    line_w = max(2, int(round(anchor.get("line_px", max(2.0, mw * 0.065)))))

    if viseme == "X":
        return base_rgba

    out = base_rgba.copy()
    pad_w = mw * 0.58
    pad_h = mh * 0.62
    patch_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(patch_layer)
    pdraw.ellipse([cx - pad_w, cy - pad_h, cx + pad_w, cy + pad_h], fill=(*skin_rgb, 245))
    patch_layer = patch_layer.filter(ImageFilter.GaussianBlur(radius=max(1.2, mw * 0.06)))
    out.alpha_composite(patch_layer)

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
    curve = emotion_valence * mh * 0.28

    if viseme == "A":
        pts = [(cx - mw * 0.44, cy + curve), (cx, cy - curve * 0.4), (cx + mw * 0.44, cy + curve)]
        mdraw.line(pts, fill=ink, width=line_w, joint="curve")
    elif viseme == "B":
        rx, ry = mw * 0.44, mh * 0.36
        mdraw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry, fill=cavity, outline=ink, width=line_w)
        mdraw.line([(cx - rx * 0.72, cy), (cx + rx * 0.72, cy)], fill=teeth, width=max(1, int(ry * 0.75)))
    elif viseme in ("C", "E"):
        rx = mw * (0.48 if viseme == "C" else 0.42)
        ry = mh * (0.58 if viseme == "C" else 0.50)
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.rectangle([cx - rx * 0.58, cy - ry * 0.82, cx + rx * 0.58, cy - ry * 0.35], fill=teeth)
        mdraw.chord([cx - rx * 0.68, cy - ry * 0.05, cx + rx * 0.68, cy + ry * 0.92], start=0, end=180, fill=tongue)
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=ink, width=line_w)
    elif viseme == "D":
        rx, ry = mw * 0.52, mh * 0.82
        mdraw.ellipse([cx - rx, cy - ry * 0.85, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.rectangle([cx - rx * 0.62, cy - ry * 0.72, cx + rx * 0.62, cy - ry * 0.25], fill=teeth)
        mdraw.chord([cx - rx * 0.70, cy + ry * 0.05, cx + rx * 0.70, cy + ry * 0.96], start=0, end=180, fill=tongue)
        mdraw.ellipse([cx - rx, cy - ry * 0.85, cx + rx, cy + ry], outline=ink, width=line_w)
    elif viseme == "F":
        rx, ry = mw * 0.29, mh * 0.46
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.arc([cx - rx * 1.15, cy - ry * 1.1, cx + rx * 1.15, cy + ry * 1.1], start=20, end=160, fill=lip_tint, width=max(1, line_w - 1))
    elif viseme == "G":
        rx, ry = mw * 0.42, mh * 0.40
        mdraw.rounded_rectangle([cx - rx, cy - ry, cx + rx, cy + ry], radius=ry * 0.7, fill=cavity, outline=ink, width=line_w)
        mdraw.rectangle([cx - rx * 0.65, cy - ry * 0.78, cx + rx * 0.65, cy + ry * 0.1], fill=teeth)
        mdraw.line([(cx - rx * 0.8, cy + ry * 0.5), (cx + rx * 0.8, cy + ry * 0.5)], fill=ink, width=line_w)
    elif viseme == "H":
        rx, ry = mw * 0.46, mh * 0.62
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=cavity, outline=ink, width=line_w)
        mdraw.chord([cx - rx * 0.62, cy - ry * 0.25, cx + rx * 0.62, cy + ry * 0.88], start=10, end=170, fill=tongue)
        mdraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=ink, width=line_w)

    out.alpha_composite(mouth_layer)
    return out


# Keep backward-compatible alias for unit tests referencing `_draw_mouth_viseme`
_draw_mouth_viseme = _draw_mouth_viseme_procedural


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
        int(max(0, min(255, skin_rgb[0] * 0.94))),
        int(max(0, min(255, skin_rgb[1] * 0.91))),
        int(max(0, min(255, skin_rgb[2] * 0.89))),
        255 if blink_amount >= 0.65 else int(round(245 * blink_amount)),
    )
    ink = (*ink_rgb, int(round(255 * blink_amount)))
    line_w = max(2, int(round(ew * 0.08)))
    for kx, ky in (("left_x", "left_y"), ("right_x", "right_y")):
        if kx not in eye_anchor or ky not in eye_anchor:
            continue
        ex = float(eye_anchor[kx]) * w
        ey = float(eye_anchor[ky]) * h
        close_h = eh * blink_amount
        # Opaque full-eye cover prevents pupils from bleeding through during blink
        draw.ellipse(
            [ex - ew * 0.65, ey - eh * 0.85, ex + ew * 0.65, ey - eh * 0.85 + close_h * 1.70],
            fill=lid_rgb,
        )
        if blink_amount >= 0.72:
            draw.arc(
                [ex - ew * 0.54, ey - eh * 0.15, ex + ew * 0.54, ey + eh * 0.45],
                start=15,
                end=165,
                fill=ink,
                width=line_w,
            )
    out.alpha_composite(layer)
    return out


def _apply_brow_micro_expression(
    base_rgba: Image.Image,
    eye_anchor: dict[str, float],
    intensity: float,
    ink_rgb: tuple[int, int, int],
) -> Image.Image:
    """Apply subtle localized brow-shadow micro-expression on emphatic vowels (Method C)."""
    if intensity <= 0.02:
        return base_rgba
    w, h = base_rgba.size
    arr = np.asarray(base_rgba.convert("RGB"), dtype=np.float32)
    ew = max(8.0, float(eye_anchor.get("width", 0.022)) * w)
    eh = max(5.0, float(eye_anchor.get("height", 0.012)) * h)
    yy, xx = np.mgrid[0:h, 0:w]
    dark_mask = np.zeros((h, w), dtype=np.float32)
    for kx, ky in (("left_x", "left_y"), ("right_x", "right_y")):
        if kx not in eye_anchor or ky not in eye_anchor:
            continue
        ex = float(eye_anchor[kx]) * w
        ey = float(eye_anchor[ky]) * h - eh * 1.05
        dx = (xx - ex) / max(4.0, ew * 0.65)
        dy = (yy - ey) / max(2.5, eh * 0.45)
        blob = np.exp(-0.5 * (dx * dx + dy * dy))
        dark_mask = np.maximum(dark_mask, blob)
    arr *= 1.0 - (0.06 * intensity) * dark_mask[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")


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


def viseme_for_shot_time(
    t_shot: float,
    *,
    mouth_cues: list[dict[str, Any]] | None = None,
    dialogue_offset_s: float = 0.0,
    audio_source_in_s: float = 0.0,
    audio_speed: float = 1.0,
    dialogue_duration_s: float | None = None,
    dialogue_segments: list[dict[str, Any]] | None = None,
) -> str:
    """Resolve exact viseme at shot-local time ``t_shot`` handling trim, speed, and multi-segments."""
    if dialogue_segments:
        for seg in dialogue_segments:
            st = float(seg.get("shot_start_s", 0.0))
            en = float(seg.get("shot_end_s", 1e9))
            if st <= t_shot < en:
                spd = max(0.25, float(seg.get("speed", 1.0)))
                src_in = float(seg.get("source_in_s", 0.0))
                t_wav = src_in + (t_shot - st) * spd
                return lipsync.viseme_at(seg.get("cues") or [], t_wav)
        return "X"
    if not mouth_cues:
        return "X"
    local_t = t_shot - dialogue_offset_s
    if local_t < 0.0:
        return "X"
    if dialogue_duration_s is not None and local_t >= dialogue_duration_s:
        return "X"
    t_wav = audio_source_in_s + local_t * max(0.25, float(audio_speed))
    return lipsync.viseme_at(mouth_cues, t_wav)


def fit_source_canvas(image_path: Path, width: int, height: int) -> Image.Image:
    """Load source artwork and center-crop/resize cleanly to target aspect ratio."""
    with Image.open(image_path) as raw:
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
        return src_rgba.resize((width, height), Image.Resampling.LANCZOS)


def build_viseme_frame(
    src_rgba: Image.Image,
    viseme: str,
    *,
    mouth_anchor: dict[str, float],
    animation_method: str = "sprite_expression",
    sprite_images: dict[str, Image.Image] | None = None,
    sprite_meta: dict[str, Any] | None = None,
    resting_mouth_state: str = "closed",
    skin_rgb: tuple[int, int, int] = (210, 180, 150),
    ink_rgb: tuple[int, int, int] = (34, 24, 22),
    emotion_valence: float = 0.0,
    shot_facing: str = "",
) -> Image.Image:
    """Render a single viseme frame according to the selected animation method."""
    if animation_method == "procedural_benchmark_only":
        return _draw_mouth_viseme_procedural(
            src_rgba, viseme, mouth_anchor, skin_rgb, ink_rgb, emotion_valence
        )

    if not sprite_images:
        return src_rgba

    # On silent resting ('X'): preserve clean original hand-drawn closed mouth unless the source
    # frame itself had an open painted mouth (in which case apply genuine closed resting plate!).
    if viseme == "X" and resting_mouth_state == "closed":
        return src_rgba

    sprite_key, sx, sy = VISEME_TO_SPRITE_STATE.get(viseme, ("closed", 1.0, 1.0))
    meta = sprite_meta or {}
    if viseme == "D" and "wide" in sprite_images:
        sprite_key, sx, sy = ("wide", 0.94, 1.02)
    elif viseme == "F" and meta.get("has_moustache"):
        # Narrow Father's rounded 'F' opening horizontally so it reads distinctly rounder than D
        sx, sy = (0.76, 1.06)
    if animation_method == "character_sprite":
        # Method B: pure character-specific mouth sprites without micro-scale or jaw expression
        sx, sy = 1.0, 1.0
    spr_img = sprite_images.get(sprite_key) or sprite_images["closed"]
    return _composite_mouth_sprite(
        src_rgba,
        spr_img,
        viseme,
        mouth_anchor,
        sprite_facing=str(meta.get("facing") or "front"),
        shot_facing=shot_facing or str(mouth_anchor.get("facing") or ""),
        has_moustache=bool(meta.get("has_moustache", False)),
        scale_boost=float(meta.get("scale_boost", 1.0)),
        y_bias=float(meta.get("y_bias", 0.0)),
        scale_x=sx,
        scale_y=sy,
        expression_micro=(animation_method == "sprite_expression"),
    )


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
    audio_source_in_s: float = 0.0,
    audio_speed: float = 1.0,
    dialogue_duration_s: float | None = None,
    dialogue_segments: list[dict[str, Any]] | None = None,
    dialogue_source: str = "narration",
    actual_speaker: str = "",
    apparent_speaker: str = "",
    visible_characters: list[str] | None = None,
    target_character: str = "",
    mouth_anchor: dict[str, float] | None = None,
    eye_anchor: dict[str, float] | None = None,
    listener_eye_anchor: dict[str, float] | None = None,
    animation_method: str = "sprite_expression",
    sprite_dir: Path | str | None = None,
    forbid_procedural_fallback: bool = True,
    resting_mouth_state: str = "closed",
    shot_facing: str = "",
    enable_blink: bool = True,
    enable_breathing: bool = False,
    enable_micro_expression: bool = True,
    emotion_valence: float = 0.0,
    focus_start: tuple[float, float, float] = (1.0, 0.5, 0.5),
    focus_end: tuple[float, float, float] = (1.06, 0.5, 0.5),
    focus_lighting_strength: float = 0.0,
    crf: int = 19,
) -> dict[str, Any]:
    """Render a limited-2D-animated shot to H.264/yuv420p MP4 via piped FFmpeg rawvideo."""
    image_path = Path(image_path)
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    allowed, reason = lipsync.should_animate_mouth(
        dialogue_source=dialogue_source,
        actual_speaker=actual_speaker,
        apparent_speaker=apparent_speaker,
        visible_characters=visible_characters or [],
        target_character=target_character,
    )
    has_cues = bool(mouth_cues or dialogue_segments)
    use_mouth = bool(allowed and has_cues and mouth_anchor)

    sprite_pack = None
    sprite_images: dict[str, Image.Image] | None = None
    effective_method = animation_method
    if use_mouth and animation_method in ("sprite_expression", "character_sprite"):
        sprite_pack = load_character_sprite_pack(sprite_dir, target_character)
        if sprite_pack:
            sprite_images = {k: Image.open(p).convert("RGB") for k, p in sprite_pack["paths"].items()}
        elif forbid_procedural_fallback:
            use_mouth = False
            reason = f"blocked_missing_sprite_pack:{target_character}"
        else:
            effective_method = "procedural_benchmark_only"

    src_rgba = fit_source_canvas(image_path, width, height)

    skin_rgb, ink_rgb = ((210, 180, 150), (34, 24, 22))
    if mouth_anchor:
        skin_rgb, ink_rgb = _sample_skin_and_ink(
            src_rgba,
            mouth_anchor["x"] * width,
            mouth_anchor["y"] * height,
            max(10.0, mouth_anchor.get("width", 0.032) * width),
            max(6.0, mouth_anchor.get("height", 0.018) * height),
        )
    elif eye_anchor and "left_x" in eye_anchor and "left_y" in eye_anchor:
        skin_rgb, ink_rgb = _sample_skin_and_ink(
            src_rgba,
            eye_anchor["left_x"] * width,
            eye_anchor["left_y"] * height,
            width * 0.03,
            height * 0.02,
        )

    listener_skin_rgb, listener_ink_rgb = skin_rgb, ink_rgb
    if listener_eye_anchor and "left_x" in listener_eye_anchor and "left_y" in listener_eye_anchor:
        listener_skin_rgb, listener_ink_rgb = _sample_skin_and_ink(
            src_rgba,
            listener_eye_anchor["left_x"] * width,
            listener_eye_anchor["left_y"] * height,
            width * 0.03,
            height * 0.02,
        )

    # Pre-cache static viseme bases for fast frame rendering
    viseme_cache: dict[str, Image.Image] = {}
    if use_mouth and mouth_anchor:
        all_cues = list(mouth_cues or [])
        for seg in (dialogue_segments or []):
            all_cues.extend(seg.get("cues") or [])
        used_visemes = {c["value"] for c in all_cues} | {"X"}
        for v in used_visemes:
            viseme_cache[v] = build_viseme_frame(
                src_rgba,
                v,
                mouth_anchor=mouth_anchor,
                animation_method=effective_method,
                sprite_images=sprite_images,
                sprite_meta=sprite_pack,
                resting_mouth_state=resting_mouth_state,
                skin_rgb=skin_rgb,
                ink_rgb=ink_rgb,
                emotion_valence=emotion_valence,
                shot_facing=shot_facing,
            )
    else:
        # Even when not speaking, honor resting closed plate if source artwork has an open mouth!
        if resting_mouth_state == "source_open_needs_plate" and mouth_anchor and sprite_dir and target_character:
            pack = sprite_pack or load_character_sprite_pack(sprite_dir, target_character)
            if pack:
                closed_spr = {"closed": Image.open(pack["paths"]["closed"]).convert("RGB")}
                viseme_cache["X"] = build_viseme_frame(
                    src_rgba,
                    "X",
                    mouth_anchor=mouth_anchor,
                    animation_method="sprite_expression",
                    sprite_images=closed_spr,
                    sprite_meta=pack,
                    resting_mouth_state="source_open_needs_plate",
                    shot_facing=shot_facing,
                )
            else:
                viseme_cache["X"] = src_rgba
        else:
            viseme_cache["X"] = src_rgba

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

    blink_times = [t for t in np.arange(1.3, duration_s + 0.5, 3.6)] if (enable_blink and eye_anchor) else []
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
    smooth_brow = 0.0

    try:
        for fi in range(total_frames):
            t = fi / fps
            u = fi / max(1, total_frames - 1)
            ease = u * u * (3.0 - 2.0 * u)
            z = z0 + (z1 - z0) * ease
            fx = fx0 + (fx1 - fx0) * ease
            fy = fy0 + (fy1 - fy0) * ease

            v = (
                viseme_for_shot_time(
                    t,
                    mouth_cues=mouth_cues,
                    dialogue_offset_s=dialogue_offset_s,
                    audio_source_in_s=audio_source_in_s,
                    audio_speed=audio_speed,
                    dialogue_duration_s=dialogue_duration_s,
                    dialogue_segments=dialogue_segments,
                )
                if use_mouth
                else "X"
            )
            visemes_used.add(v)
            frame_rgba = viseme_cache.get(v, viseme_cache["X"])

            if (
                enable_micro_expression
                and effective_method == "sprite_expression"
                and eye_anchor
            ):
                target_brow = 0.85 if v == "D" else (0.45 if v in ("C", "H") else 0.0)
                # Smooth temporal EMA prevents brow-shadow popping across rapid viseme transitions
                smooth_brow = smooth_brow * 0.78 + target_brow * 0.22
                if smooth_brow > 0.04:
                    frame_rgba = _apply_brow_micro_expression(frame_rgba, eye_anchor, smooth_brow, ink_rgb)

            if eye_anchor:
                bv = blink_val(t, blink_times)
                if bv > 0.05:
                    frame_rgba = _draw_eyelid_blink(frame_rgba, eye_anchor, bv, skin_rgb, ink_rgb)
            if listener_eye_anchor:
                lbv = blink_val(t, listener_blinks)
                if lbv > 0.05:
                    frame_rgba = _draw_eyelid_blink(frame_rgba, listener_eye_anchor, lbv, listener_skin_rgb, listener_ink_rgb)

            # V2.1: camera-shift breathing defaults to False (never fake body breathing with camera wobble!)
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
        "animation_method": effective_method,
        "engine_version": ANIMATION_ENGINE_VERSION,
        "sprite_pack_version": sprite_pack["version"] if sprite_pack else "",
        "mouth_animated": use_mouth,
        "guard_reason": reason,
        "visemes_used": sorted(visemes_used),
        "blink_enabled": bool(blink_times or listener_blinks),
        "camera_shift_breathing": bool(enable_breathing),
        "focus_lighting_strength": focus_lighting_strength,
    }
