"""Reusable Layered 2D Facial Rig & Character Acting Compositor (V3).

Renders convincing, visually integrated 2D character acting (H.264/yuv420p) from approved
mature cel-shaded artwork, validated Rhubarb phonetic mouth cues, tightly-matted
transparent RGBA character mouth sprites, shot-native clean face reconstruction,
foreground occlusion layers (e.g. moustache & face silhouette), pose-aware perspective
projection, and coordinated anatomical 2D mesh deformation (jaw/chin drop, cheek coupling,
screenplay-driven eyebrow expressions, shot-native eyelid contour blinks, and listener
reaction acting).

Canonical V3 invariants:
- Default production method is ``layered_facial_rig`` (V3):
  - Layer 0: Shot-native clean face base (2D linear RGB skin-plane reconstruction strictly
    inside the original mouth contour) eliminates duplicate/overlapping original lips.
  - Layer 1: Shot-native foreground occlusion extraction (preserves the shot's own crisp
    drawn moustache on top of the animated mouth, plus face-silhouette edge clipping).
  - Layer 2: Tightly-matted transparent RGBA character mouth cutouts scaled to exact 1.0x
    anatomical width with pose-aware perspective foreshortening & head-roll alignment, OR
    dedicated side-profile jaw-hinge + silhouette lip-parting rig for 90-degree profiles
    (NEVER pasting a frontal mouth onto a side profile!).
  - Layer 3: Localized pure-NumPy 2D inverse-warp mesh deformation driving coordinated
    jaw/chin drop, cheek coupling, screenplay-driven eyebrow/eye expressions
    (``expression_keyframes``), shot-native upper-eyelid contour blinks (ZERO PIL ovals),
    and contextual listener reaction acting.
- ``forbid_procedural_fallback=True`` strictly blocks silent fallback to legacy PIL
  geometric mouth ovals or PIL oval eyelid covers.
- ``sprite_expression`` (V2.1), ``character_sprite``, and ``procedural_benchmark_only``
  are retained strictly for backward compatibility and controlled before/after benchmarks.
- Strictly obeys ``lipsync.should_animate_mouth()`` and ``unsupported_pose`` / anchor
  validation guards so silent, unconscious, offscreen, narrator, or unsupported-angle
  characters never move their mouths erroneously.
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

ANIMATION_ENGINE_VERSION = "v3.1-layered-facial-rig-2"

VISEME_TO_SPRITE_STATE: dict[str, tuple[str, float, float]] = {
    # Legacy V2.1 viseme -> (sprite_key, scale_x, scale_y)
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

# V3 anatomical scale factors for tightly-matted RGBA mouth cutouts (1.00 == exact drawn mw)
V3_VISEME_TABLE: dict[str, tuple[str, float, float, float, float]] = {
    # viseme -> (sprite_key, width_scale, height_scale, jaw_openness, cheek_purse)
    "X": ("closed", 0.96, 0.95, 0.00, 0.00),
    "A": ("closed", 0.94, 0.92, 0.00, 0.00),
    "B": ("narrow", 0.92, 0.92, 0.22, 0.00),
    "G": ("narrow", 0.90, 0.98, 0.26, 0.05),
    "E": ("open",   0.92, 0.94, 0.48, 0.00),
    "C": ("open",   0.96, 1.02, 0.68, 0.00),
    "H": ("open",   0.95, 1.06, 0.72, 0.00),
    "F": ("round",  0.64, 1.02, 0.56, 0.75),
    "D": ("wide",   1.00, 1.12, 1.00, -0.15),
}

# Screenplay emotion -> (inner_brow_dy, outer_brow_dy, eye_open_delta, cheek_lift)
# Negative dy lifts upward; positive dy lowers/relaxes or furrows downward (scaled to eye height eh).
EXPRESSION_PRESETS: dict[str, tuple[float, float, float, float]] = {
    "":              ( 0.00,  0.00,  0.00,  0.00),
    "neutral":       ( 0.00,  0.00,  0.00,  0.00),
    "fear":          (-0.36,  0.10,  0.16,  0.00),
    "concern":       (-0.30,  0.08,  0.04,  0.00),
    "sadness":       (-0.36,  0.16, -0.06,  0.00),
    "pleading":      (-0.38,  0.12,  0.08,  0.04),
    "anger":         ( 0.36, -0.10, -0.14,  0.04),
    "determination": ( 0.26, -0.06, -0.10,  0.00),
    "suspicion":     ( 0.28,  0.02, -0.18,  0.02),
    "urgency":       ( 0.24, -0.08,  0.08,  0.00),
    "surprise":      (-0.38, -0.30,  0.20,  0.00),
    "disbelief":     (-0.26, -0.18,  0.14,  0.00),
    "relief":        ( 0.34, -0.12, -0.22,  0.34),
    "warmth":        ( 0.28, -0.10, -0.20,  0.38),
}


def validate_mouth_anchor(anchor: dict[str, Any] | None) -> bool:
    """Return True iff mouth_anchor has finite, anatomically plausible normalized bounds."""
    if not isinstance(anchor, dict):
        return False
    try:
        x = float(anchor["x"])
        y = float(anchor["y"])
        w = float(anchor.get("width", 0.036))
        h = float(anchor.get("height", 0.020))
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(v) for v in (x, y, w, h)):
        return False
    return (0.01 <= x <= 0.99) and (0.01 <= y <= 0.99) and (0.005 <= w <= 0.45) and (0.004 <= h <= 0.35)


def resolve_head_pose(
    head_pose: str = "",
    shot_facing: str = "",
    mouth_anchor: dict[str, Any] | None = None,
) -> str:
    """Resolve canonical head pose category from explicit field or facing metadata."""
    hp = (head_pose or "").strip().lower()
    if hp in (
        "front",
        "three_quarter_left",
        "three_quarter_right",
        "downward_three_quarter",
        "profile_left",
        "profile_right",
        "unsupported_pose",
    ):
        return hp
    facing = (shot_facing or (mouth_anchor or {}).get("facing") or "").strip().lower()
    if facing == "left":
        return "three_quarter_left"
    if facing == "right":
        return "three_quarter_right"
    return "front"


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
    """Load a character's hand-drawn mouth sprite pack from ``sprite_dir/manifest.json``."""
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
    wide_rel = (char_cfg.get("sprites") or {}).get("wide")
    if wide_rel:
        wp = (base / wide_rel).resolve()
        if wp.is_file():
            sprite_paths["wide"] = wp
            hashes["wide"] = hashlib.sha256(wp.read_bytes()).hexdigest()[:16]
    profile_paths: dict[str, Path] = {}
    for pkey, prel in (char_cfg.get("profile_sprites") or {}).items():
        if not prel:
            continue
        pp = (base / prel).resolve()
        if pp.is_file():
            profile_paths[pkey] = pp
            hashes[f"profile:{pkey}"] = hashlib.sha256(pp.read_bytes()).hexdigest()[:16]
    return {
        "character_id": character_id,
        "version": str(manifest.get("version") or "v2.1-sprites"),
        "format": str(char_cfg.get("format") or manifest.get("format") or "rgb_patch"),
        "facing": str(char_cfg.get("facing") or "front"),
        "profile_facing": str(char_cfg.get("profile_facing") or "right"),
        "has_moustache": bool(char_cfg.get("has_moustache", False)),
        "lip_width_ratio": float(char_cfg.get("lip_width_ratio", 1.0)),
        "jaw_drop_px": float(char_cfg.get("jaw_drop_px", 4.0)),
        "scale_boost": float(char_cfg.get("scale_boost", 1.0)),
        "y_bias": float(char_cfg.get("y_bias", 0.0)),
        "supported_poses": list(char_cfg.get("supported_poses") or []),
        "paths": sprite_paths,
        "profile_paths": profile_paths,
        "hashes": hashes,
    }


# ---------------------------------------------------------------------------
# V3 LAYERED FACIAL RIG CORE (Layers 0, 1, 2, 3)
# ---------------------------------------------------------------------------

def _bilinear_sample_rgb(arr: np.ndarray, map_y: np.ndarray, map_x: np.ndarray) -> np.ndarray:
    """Pure-NumPy vectorized bilinear sampler for HxWxC float32/uint8 arrays."""
    h, w = arr.shape[:2]
    x = np.clip(map_x, 0.0, max(0.0, w - 1.001))
    y = np.clip(map_y, 0.0, max(0.0, h - 1.001))
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    wx = (x - x0)[:, :, None]
    wy = (y - y0)[:, :, None]
    f = arr.astype(np.float32)
    top = f[y0, x0] * (1.0 - wx) + f[y0, x1] * wx
    bot = f[y1, x0] * (1.0 - wx) + f[y1, x1] * wx
    return top * (1.0 - wy) + bot * wy


def _fit_skin_plane(
    roi_rgb: np.ndarray,
    cx_loc: float,
    cy_loc: float,
    mw: float,
    mh: float,
    *,
    has_moustache: bool = False,
    face_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Fit a smooth 2D linear RGB skin plane (a + b*x + c*y) from the clean skin ring around the mouth."""
    h, w = roi_rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - cx_loc) / max(4.0, mw * 0.62)
    ny = (yy - cy_loc) / max(3.0, mh * 0.72)
    r = np.sqrt(nx * nx + ny * ny)
    ring = (r >= 1.02) & (r <= 1.65)
    if has_moustache:
        # Exclude upper-lip moustache band when estimating cheek/chin skin
        ring &= ny >= 0.05
    if face_mask is not None:
        ring &= face_mask > 0.65

    lum = roi_rgb[:, :, 0] * 0.299 + roi_rgb[:, :, 1] * 0.587 + roi_rgb[:, :, 2] * 0.114
    ring_px = roi_rgb[ring]
    if ring_px.shape[0] < 16:
        med = np.median(roi_rgb.reshape(-1, 3), axis=0).astype(np.float32)
        plane = np.broadcast_to(med[None, None, :], (h, w, 3)).copy()
        return plane, med

    # Keep warm/bright skin pixels (reject dark outlines, wrinkles, shadows, beard, hair on small faces)
    rlum = lum[ring]
    lo, hi = np.percentile(rlum, [62, 96])
    good = ring & (lum >= lo) & (lum <= hi)
    if np.count_nonzero(good) < 12:
        good = ring

    gx = (xx[good] - cx_loc) / max(1.0, mw)
    gy = (yy[good] - cy_loc) / max(1.0, mh)
    A = np.stack([np.ones_like(gx), gx, gy], axis=1)
    Y = roi_rgb[good].astype(np.float32)
    # Regularized least squares for smooth stable lighting gradient
    reg = np.diag([1e-3, 1.5, 1.5]).astype(np.float32)
    coeffs = np.linalg.solve(A.T @ A + reg, A.T @ Y)  # (3, 3)
    # Clamp slope so extreme lighting edges don't overshoot inside the mouth
    coeffs[1] = np.clip(coeffs[1], -18.0, 18.0)
    coeffs[2] = np.clip(coeffs[2], -18.0, 18.0)

    nx_all = (xx - cx_loc) / max(1.0, mw)
    ny_all = (yy - cy_loc) / max(1.0, mh)
    plane = (
        coeffs[0][None, None, :]
        + coeffs[1][None, None, :] * nx_all[:, :, None]
        + coeffs[2][None, None, :] * ny_all[:, :, None]
    )
    plane = np.clip(plane, 0.0, 255.0)
    skin_med = np.median(Y, axis=0).astype(np.float32)
    return plane, skin_med


def _extract_face_silhouette_mask(
    roi_rgb: np.ndarray,
    cx_loc: float,
    cy_loc: float,
    mw: float,
    mh: float,
    head_pose: str,
    skin_ref: np.ndarray,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Compute a smooth inside-face clip mask & optional profile edge x_edge(y) for 3/4 and profile poses.

    Scans outward from the interior cheek toward the facing side to find the dark ink
    cheek/lip silhouette contour separating face skin from background. Guarantees ZERO
    mouth or clean-base spill past the character's drawn face outline.
    """
    h, w = roi_rgb.shape[:2]
    if head_pose == "front":
        return np.ones((h, w), dtype=np.float32), None

    facing_left = head_pose in ("three_quarter_left", "profile_left")
    facing_right = head_pose in ("three_quarter_right", "profile_right")
    if head_pose == "downward_three_quarter":
        # Detect facing direction from skin brightness on left vs right of mouth
        left_x = max(0, int(cx_loc - mw * 0.9))
        right_x = min(w - 1, int(cx_loc + mw * 0.9))
        cy_i = max(0, min(h - 1, int(cy_loc)))
        ld = float(np.linalg.norm(roi_rgb[cy_i, left_x].astype(np.float32) - skin_ref))
        rd = float(np.linalg.norm(roi_rgb[cy_i, right_x].astype(np.float32) - skin_ref))
        facing_left = ld > rd
        facing_right = not facing_left

    if not (facing_left or facing_right):
        return np.ones((h, w), dtype=np.float32), None

    lum = roi_rgb[:, :, 0] * 0.299 + roi_rgb[:, :, 1] * 0.587 + roi_rgb[:, :, 2] * 0.114
    skin_lum = float(skin_ref[0] * 0.299 + skin_ref[1] * 0.587 + skin_ref[2] * 0.114)
    cdist = np.linalg.norm(roi_rgb.astype(np.float32) - skin_ref[None, None, :], axis=2)

    is_profile = head_pose in ("profile_left", "profile_right")
    edge_x = np.full(h, -1.0 if facing_left else float(w), dtype=np.float32)
    step = -1 if facing_left else 1

    if is_profile:
        # On 2D cel profiles, a crisp dark ink profile outline ALWAYS marks the exact lip/chin silhouette
        # even when the background wall has similar warmth to skin! Search tightly around cx_loc for the
        # outermost dark ink silhouette pixel on each row, confirming skin exists inward (checking ±4px
        # vertically so the dark horizontal mouth slit itself never causes the outer lip edge to be skipped!).
        search_in = int(round(mw * 0.38))
        search_out = int(round(mw * 0.62))
        for y in range(h):
            found = None
            y_lo, y_hi = max(0, y - 5), min(h, y + 6)
            for d_i in range(search_out, -search_in - 1, -1):
                x = int(round(cx_loc + step * d_i))
                if x <= 1 or x >= w - 2:
                    continue
                if lum[y, x] < skin_lum * 0.66:
                    in_xs = [max(0, min(w - 1, x - step * k)) for k in (3, 6, 9)]
                    # Check 75th percentile luminance in ±5px vertical strip inward -> ignores narrow mouth slit!
                    in_patch = lum[y_lo:y_hi, in_xs]
                    if float(np.percentile(in_patch, 75)) > skin_lum * 0.72:
                        found = float(x)
                        break
            if found is not None:
                edge_x[y] = found
    else:
        # Scan OUTSIDE-IN (from exterior background toward the cheek) so we NEVER stop on the mouth's own dark line!
        max_travel = int(round(mw * 1.85))
        min_stop = int(round(mw * 0.72))
        for y in range(h):
            outer_x = max(0, min(w - 1, int(round(cx_loc + step * max_travel))))
            if cdist[y, outer_x] < 28.0:
                continue
            found = None
            for dist_i in range(max_travel, min_stop - 1, -1):
                x = int(round(cx_loc + step * dist_i))
                if x <= 1 or x >= w - 2:
                    continue
                if cdist[y, x] < 32.0 and lum[y, x] > skin_lum * 0.55:
                    inward_xs = [max(0, min(w - 1, x - step * k)) for k in (2, 4, 6)]
                    if float(np.median([cdist[y, ix] for ix in inward_xs])) < 38.0:
                        found = float(x)
                        break
            if found is not None:
                edge_x[y] = found

    # Median-smooth detected silhouette curve vertically across rows where an edge was found
    valid = (edge_x > 0.5) if facing_left else (edge_x < w - 1.5)
    if np.count_nonzero(valid) >= 4:
        ys_v = np.where(valid)[0].astype(np.float32)
        xs_v = edge_x[valid]
        # Interpolate missing rows & gentle rolling median
        interp_x = np.interp(np.arange(h, dtype=np.float32), ys_v, xs_v)
        # 5-tap median filter
        padded = np.pad(interp_x, 2, mode="edge")
        smooth_x = np.median(
            np.stack([padded[i : i + h] for i in range(5)], axis=0), axis=0
        ).astype(np.float32)
    else:
        return np.ones((h, w), dtype=np.float32), None

    xx = np.arange(w, dtype=np.float32)[None, :]
    # Keep mask strictly inside the dark cheek outline (1.5 px inward safety margin on 3/4)
    margin = 0.8 if is_profile else 2.0
    if facing_left:
        dist_inside = xx - (smooth_x[:, None] + margin)
    else:
        dist_inside = (smooth_x[:, None] - margin) - xx
    mask = np.clip(dist_inside / 2.5, 0.0, 1.0).astype(np.float32)
    return mask, smooth_x


def _build_clean_face_base(
    src_rgb: np.ndarray,
    anchor: dict[str, Any],
    *,
    head_pose: str = "front",
    has_moustache: bool = False,
) -> dict[str, Any]:
    """Layer 0 + Layer 1: Reconstruct clean mouth-free lower face and extract foreground occlusion."""
    h, w = src_rgb.shape[:2]
    cx = float(anchor["x"]) * w
    cy = float(anchor["y"]) * h
    mw = max(14.0, float(anchor.get("width", 0.036)) * w)
    mh = max(8.0, float(anchor.get("height", 0.020)) * h)

    # Local ROI around mouth & lower face
    pad_x = int(round(max(mw * 1.9, 52)))
    pad_y = int(round(max(mh * 2.4, 48)))
    x0 = max(0, int(round(cx)) - pad_x)
    y0 = max(0, int(round(cy)) - pad_y)
    x1 = min(w, int(round(cx)) + pad_x)
    y1 = min(h, int(round(cy)) + pad_y)
    roi = src_rgb[y0:y1, x0:x1].copy()
    rh, rw = roi.shape[:2]
    cx_loc = cx - x0
    cy_loc = cy - y0

    # Preliminary skin estimate for silhouette detection
    _, skin_est = _fit_skin_plane(roi, cx_loc, cy_loc, mw, mh, has_moustache=has_moustache)
    face_mask, profile_edge = _extract_face_silhouette_mask(
        roi, cx_loc, cy_loc, mw, mh, head_pose, skin_est
    )
    skin_plane, skin_med = _fit_skin_plane(
        roi, cx_loc, cy_loc, mw, mh, has_moustache=has_moustache, face_mask=face_mask
    )

    # Extract shot-native foreground moustache layer (Layer 1) BEFORE erasing mouth.
    # Strictly exclude the actual mouth cavity & bright teeth below the moustache arch so an open
    # source mouth can NEVER be protected as moustache and cause double mouths!
    moustache_rgba = None
    moustache_bottom_y = cy_loc - mh * 0.45
    if has_moustache:
        yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
        mx = (xx - cx_loc) / max(6.0, mw * 1.08)
        # Moustache arch sits ABOVE the mouth center: center bottom at cy_loc - 0.36*mh, drooping gently at outer corners
        arch_bot = cy_loc - mh * 0.36 + (mh * 0.34) * np.minimum(1.2, mx * mx)
        my = (yy - (cy_loc - mh * 0.92)) / max(4.0, mh * 0.85)
        m_env = np.sqrt(mx * mx + ((my - 0.22 * mx * mx) / 0.98) ** 2)
        in_band = (m_env <= 1.08) & (yy <= arch_bot) & (yy >= cy_loc - mh * 2.15)
        diff = np.linalg.norm(roi.astype(np.float32) - skin_plane, axis=2)
        roi_lum = roi[:, :, 0] * 0.299 + roi[:, :, 1] * 0.587 + roi[:, :, 2] * 0.114
        plane_lum = skin_plane[:, :, 0] * 0.299 + skin_plane[:, :, 1] * 0.587 + skin_plane[:, :, 2] * 0.114
        sat = np.max(roi, axis=2).astype(np.float32) - np.min(roi, axis=2).astype(np.float32)
        skin_sat = float(np.max(skin_med) - np.min(skin_med))
        # Reject bright white teeth & warm skin; keep grey/dark moustache hairs only!
        not_teeth = roi_lum < plane_lum * 0.90
        m_score = np.maximum(
            (plane_lum - roi_lum) * 1.15,
            (skin_sat - sat) * 1.15 + diff * 0.35,
        )
        m_alpha = np.clip((m_score - 16.0) / 18.0, 0.0, 1.0) * np.clip((1.08 - m_env) / 0.18, 0.0, 1.0)
        m_alpha = np.where(in_band & not_teeth, m_alpha, 0.0)
        ma_img = Image.fromarray(np.clip(m_alpha * 255.0, 0, 255).astype(np.uint8), mode="L")
        m_alpha = np.asarray(ma_img.filter(ImageFilter.GaussianBlur(radius=0.7)), dtype=np.float32) / 255.0
        m_alpha *= face_mask
        if np.max(m_alpha) > 0.25:
            moustache_rgba = np.zeros((rh, rw, 4), dtype=np.uint8)
            moustache_rgba[:, :, :3] = roi
            moustache_rgba[:, :, 3] = np.clip(m_alpha * 255.0, 0, 255).astype(np.uint8)
            # Measure moustache arch bottom strictly at central philtrum column (NOT droopy side tips!)
            mid_cols = slice(max(0, int(cx_loc - mw * 0.18)), min(rw, int(cx_loc + mw * 0.18) + 1))
            m_ys = np.where(np.max(m_alpha[:, mid_cols], axis=1) > 0.45)[0]
            if len(m_ys):
                moustache_bottom_y = float(np.max(m_ys))

    # Build clean face base by erasing original mouth contour with exact local skin plane
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    # Tighter erase envelope on small medium-shot faces so we never reach chin/hair outlines
    rx_mul = 0.64 if mw < 56.0 else 0.78
    ry_mul = 0.76 if mw < 56.0 else 0.90
    ex = (xx - cx_loc) / max(4.0, mw * rx_mul)
    ey = (yy - cy_loc) / max(3.0, mh * ry_mul)
    er = np.sqrt(ex * ex + ey * ey)
    erase_alpha = np.clip((1.06 - er) / (1.06 - 0.72), 0.0, 1.0)
    erase_alpha = 0.5 - 0.5 * np.cos(erase_alpha * math.pi)
    erase_alpha *= face_mask
    if has_moustache and moustache_rgba is not None:
        # Preserve original moustache pixels cleanly (never erase moustache!)
        m_keep = moustache_rgba[:, :, 3].astype(np.float32) / 255.0
        erase_alpha *= (1.0 - m_keep * 0.98)

    clean_roi = (
        skin_plane * erase_alpha[:, :, None]
        + roi.astype(np.float32) * (1.0 - erase_alpha[:, :, None])
    )
    clean_rgb = src_rgb.copy()
    clean_rgb[y0:y1, x0:x1] = np.clip(clean_roi, 0, 255).astype(np.uint8)

    # Sample local ink inside ROI for exact line harmonization
    roi_flat = roi.reshape(-1, 3)
    rl = roi_flat[:, 0] * 0.299 + roi_flat[:, 1] * 0.587 + roi_flat[:, 2] * 0.114
    dark = roi_flat[rl <= np.percentile(rl, 10)]
    ink_med = np.clip(np.median(dark, axis=0) * 0.90, 16, 62) if len(dark) else np.array([32, 24, 22], dtype=np.float32)

    return {
        "clean_rgb": clean_rgb,
        "box": (x0, y0, x1, y1),
        "cx_loc": cx_loc,
        "cy_loc": cy_loc,
        "mw": mw,
        "mh": mh,
        "skin_med": skin_med,
        "ink_med": ink_med.astype(np.float32),
        "face_mask": face_mask,
        "profile_edge": profile_edge,
        "moustache_rgba": moustache_rgba,
        "moustache_bottom_y": moustache_bottom_y,
    }


def _warp_mouth_perspective_rgba(
    spr_rgba: Image.Image,
    target_w: int,
    target_h: int,
    *,
    head_pose: str = "front",
    roll_deg: float = 0.0,
) -> Image.Image:
    """Apply pose-aware 3/4 perspective horizontal foreshortening and head roll rotation."""
    resized = spr_rgba.resize((max(6, target_w), max(4, target_h)), Image.Resampling.LANCZOS)
    arr = np.asarray(resized, dtype=np.float32)
    h, w = arr.shape[:2]

    # Genuine 3/4 horizontal perspective compression (compresses the far side of the mouth!)
    k = 0.0
    if head_pose == "three_quarter_left":
        k = -0.22  # left side is further away -> compressed
    elif head_pose == "three_quarter_right":
        k = 0.22   # right side is further away -> compressed
    elif head_pose == "downward_three_quarter":
        k = -0.16

    if abs(k) > 0.01:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = xx / max(1.0, w - 1.0)
        # Monotonic smooth quadratic perspective warp u -> u + k*u*(1-u)
        u_src = np.clip(u + k * u * (1.0 - u), 0.0, 1.0)
        map_x = u_src * (w - 1.0)
        # Subtle vertical taper on the far perspective side (12% shorter on far corner)
        v = yy / max(1.0, h - 1.0) - 0.5
        taper = 1.0 + (0.12 if k < 0 else -0.12) * (0.5 - u)
        map_y = (v / np.clip(taper, 0.82, 1.18) + 0.5) * (h - 1.0)
        warped = _bilinear_sample_rgb(arr, map_y, map_x)
        resized = Image.fromarray(np.clip(warped, 0, 255).astype(np.uint8), mode="RGBA")

    if abs(roll_deg) > 0.5:
        resized = resized.rotate(roll_deg, resample=Image.Resampling.BICUBIC, expand=True)
    return resized


def _harmonize_rgba_mouth_lighting(
    spr_rgba_arr: np.ndarray,
    dst_skin_rgb: np.ndarray,
    dst_ink_rgb: np.ndarray,
    ref_skin_rgb: np.ndarray = np.array([212.0, 162.0, 116.0], dtype=np.float32),
) -> np.ndarray:
    """Harmonize a transparent RGBA mouth cutout's lighting, saturation, and outline ink to match the shot."""
    out = spr_rgba_arr.astype(np.float32).copy()
    rgb = out[:, :, :3]
    lum = (rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114) / 255.0

    # Lighting ratio between target shot skin and reference portrait skin (clamped to preserve contrast)
    gain = np.clip((dst_skin_rgb + 10.0) / (ref_skin_rgb + 10.0), 0.72, 1.28)
    mid_w = np.clip((lum - 0.18) / 0.35, 0.15, 1.0)[:, :, None]
    lit = rgb * (1.0 + (gain[None, None, :] - 1.0) * mid_w)

    # Match chroma saturation gently when shot skin is cooler/more desaturated (e.g. night moonlight)
    ref_sat = float(np.max(ref_skin_rgb) - np.min(ref_skin_rgb))
    dst_sat = float(np.max(dst_skin_rgb) - np.min(dst_skin_rgb))
    if ref_sat > 10.0 and dst_sat < ref_sat * 0.85:
        sat_scale = max(0.52, min(1.0, (dst_sat / ref_sat) * 1.12))
        lit_lum = (lit[:, :, 0] * 0.299 + lit[:, :, 1] * 0.587 + lit[:, :, 2] * 0.114)[:, :, None]
        lit = lit_lum + (lit - lit_lum) * sat_scale

    # Gently pull dark outline pixels toward the shot's exact ink color
    ink_w = np.clip((0.24 - lum) / 0.16, 0.0, 1.0)[:, :, None] * 0.58
    lit = lit * (1.0 - ink_w) + dst_ink_rgb[None, None, :] * ink_w

    out[:, :, :3] = np.clip(lit, 0.0, 255.0)
    return out


def _render_profile_mouth_v3(
    src_rgb: np.ndarray,
    base_info: dict[str, Any],
    viseme: str,
    anchor: dict[str, Any],
    *,
    head_pose: str,
    profile_sprite_rgba: Image.Image | None = None,
    profile_facing: str = "right",
    resting_mouth_state: str = "closed",
) -> np.ndarray:
    """Sprite-backed 2D anime side-profile lip-sync rig (ZERO procedural polygon wedges!).

    1. Strictly honors closed rest ('X') and closed bilabial ('A'), AND applies closed profile
       rest plate on 'X' when ``resting_mouth_state == 'source_open_needs_plate'``.
    2. Hinges/warps the actual drawn lower lip + chin profile smoothly downward proportional
       to viseme openness.
    3. Composites the character's hand-drawn transparent RGBA side-profile mouth sprite flush
       against the exact outer lip edge x_edge(y), clipped strictly inside the face silhouette!
    """
    sp_key, v_sx, v_sy, open_amt, _ = V3_VISEME_TABLE.get(viseme, ("closed", 0.96, 0.95, 0.0, 0.0))
    if viseme == "X" and resting_mouth_state == "closed":
        return src_rgb.copy()
    if profile_sprite_rgba is None:
        return src_rgb.copy()

    x0, y0, x1, y1 = base_info["box"]
    roi = src_rgb[y0:y1, x0:x1].copy()
    rh, rw = roi.shape[:2]
    cx_loc = base_info["cx_loc"]
    cy_loc = base_info["cy_loc"]
    mw = base_info["mw"]
    mh = base_info["mh"]
    profile_edge = base_info["profile_edge"]
    facing_right = head_pose == "profile_right"
    inward = -1.0 if facing_right else 1.0

    cy_i = max(0, min(rh - 1, int(round(cy_loc))))
    if profile_edge is not None:
        lip_edge_x = float(profile_edge[cy_i])
    else:
        lip_edge_x = cx_loc + (-inward) * mw * 0.28

    # Step 1: Erase the narrow original mouth slit strictly inside the cheek behind lip_edge_x
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    dist_from_edge = (xx - lip_edge_x) * inward  # positive inside face, negative outside in background
    in_erase = (
        np.clip((dist_from_edge - 1.2) / 2.2, 0.0, 1.0)
        * np.clip((mw * 0.85 - dist_from_edge) / max(3.0, mw * 0.24), 0.0, 1.0)
        * np.exp(-0.5 * ((yy - cy_loc) / max(2.8, mh * 0.48)) ** 2)
    )
    skin_plane = base_info["clean_rgb"][y0:y1, x0:x1].astype(np.float32)
    roi_clean = np.clip(
        skin_plane * in_erase[:, :, None] + roi.astype(np.float32) * (1.0 - in_erase[:, :, None]),
        0,
        255,
    ).astype(np.uint8)

    # Step 2: Smoothly hinge lower lip & chin profile downward proportionally to viseme openness (0 for A/X!)
    if open_amt > 0.02:
        drop_px = min(5.5, mh * 0.36 * open_amt)
        below = np.clip((yy - (cy_loc - 0.5)) / max(2.5, mh * 0.38), 0.0, 1.0)
        chin_fade = np.clip((cy_loc + mh * 2.2 - yy) / max(4.0, mh * 0.9), 0.0, 1.0)
        horiz = np.exp(-0.5 * ((dist_from_edge - mw * 0.15) / max(4.0, mw * 0.85)) ** 2)
        edge_allow = np.clip((dist_from_edge + 6.0) / 4.0, 0.0, 1.0)
        dy_field = drop_px * below * chin_fade * horiz * edge_allow
        warped_roi = np.clip(_bilinear_sample_rgb(roi_clean, yy - dy_field, xx), 0, 255).astype(np.uint8)
    else:
        warped_roi = roi_clean

    # Step 3: Composite the hand-drawn side-profile RGBA mouth sprite flush against lip_edge_x!
    spr = profile_sprite_rgba.convert("RGBA")
    target_facing = "right" if facing_right else "left"
    if profile_facing in ("left", "right") and profile_facing != target_facing:
        spr = spr.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    # Anatomical side-profile sizing (distinct widths & heights across closed/narrow/open/round/wide!)
    prof_w = max(8, int(round(mw * (0.48 if viseme == "F" else 0.62) * v_sx)))
    nat_aspect = spr.size[1] / max(1.0, spr.size[0])
    prof_h = max(6, int(round(min(mh * (0.72 + 0.68 * open_amt), max(mh * 0.55, prof_w * nat_aspect * 0.88)))))
    if viseme in ("X", "A"):
        prof_h = min(prof_h, max(6, int(round(mh * 0.68))))
    spr_rs = spr.resize((prof_w, prof_h), Image.Resampling.LANCZOS)
    sw, sh = spr_rs.size

    # Flush outer lip edge alignment: right edge sits at lip_edge_x for profile_right; left edge for profile_left
    if facing_right:
        px0 = int(round(lip_edge_x - sw + 1.5))
    else:
        px0 = int(round(lip_edge_x - 1.5))
    py0 = int(round(cy_loc + open_amt * mh * 0.14 - sh * 0.45))
    px1, py1 = px0 + sw, py0 + sh

    sx0, sy0 = max(0, -px0), max(0, -py0)
    dx0, dy0 = max(0, px0), max(0, py0)
    dx1, dy1 = min(rw, px1), min(rh, py1)
    if dx1 > dx0 and dy1 > dy0:
        cw, ch = dx1 - dx0, dy1 - dy0
        spr_crop = np.asarray(spr_rs)[sy0 : sy0 + ch, sx0 : sx0 + cw]
        spr_lit = _harmonize_rgba_mouth_lighting(spr_crop, base_info["skin_med"], base_info["ink_med"])
        # Strict silhouette clip: 0 pixels spill outside lip_edge_x into background!
        clip_sub = np.clip((dist_from_edge[dy0:dy1, dx0:dx1] + 0.6) / 1.8, 0.0, 1.0)
        alpha = (spr_lit[:, :, 3] / 255.0) * clip_sub
        dst = warped_roi[dy0:dy1, dx0:dx1].astype(np.float32)
        blended = spr_lit[:, :, :3] * alpha[:, :, None] + dst * (1.0 - alpha[:, :, None])
        warped_roi[dy0:dy1, dx0:dx1] = np.clip(blended, 0, 255).astype(np.uint8)

    out = src_rgb.copy()
    out[y0:y1, x0:x1] = warped_roi
    return out


def _composite_rgba_mouth_v3(
    base_info: dict[str, Any],
    sprite_rgba: Image.Image,
    viseme: str,
    anchor: dict[str, Any],
    *,
    sprite_facing: str = "front",
    head_pose: str = "front",
    has_moustache: bool = False,
    lip_width_ratio: float = 1.0,
    y_bias: float = 0.0,
) -> np.ndarray:
    """Layer 2 + Layer 1 composition: place pose-warped transparent RGBA mouth onto Clean Face Base."""
    clean_rgb = base_info["clean_rgb"].copy()
    bh, bw = clean_rgb.shape[:2]
    cx = float(anchor["x"]) * bw
    cy = float(anchor["y"]) * bh
    mw = base_info["mw"]
    mh = base_info["mh"]

    _, v_sx, v_sy, open_amt, _ = V3_VISEME_TABLE.get(viseme, ("closed", 0.96, 0.95, 0.0, 0.0))

    # Pose width adjustment: 3/4 faces have slightly foreshortened horizontal mouth width
    pose_w_mul = 0.94 if head_pose in ("three_quarter_left", "three_quarter_right", "downward_three_quarter") else 1.0
    target_w = max(12, int(round(mw * v_sx * lip_width_ratio * pose_w_mul)))
    # Preserve sprite's natural aspect ratio while respecting anatomical height bounds
    nat_aspect = sprite_rgba.size[1] / max(1.0, sprite_rgba.size[0])
    target_h_nat = target_w * nat_aspect
    # Blend natural sprite aspect with shot mh so mouths never become flat sausages or giant holes
    target_h = max(8, int(round((target_h_nat * 0.62 + mh * v_sy * 1.12 * 0.38))))
    # Cap height cleanly for narrow/closed states and small-face medium shots
    if viseme in ("X", "A"):
        target_h = min(target_h, max(8, int(round(mh * 1.00))))
    elif viseme in ("B", "G"):
        target_h = min(target_h, max(10, int(round(mh * 1.18))))
    elif mw < 58.0:
        target_h = min(target_h, max(10, int(round(mh * (1.32 if open_amt > 0.55 else 1.12)))))

    spr = sprite_rgba.convert("RGBA")
    target_facing = (
        "left" if head_pose in ("three_quarter_left", "profile_left")
        else ("right" if head_pose in ("three_quarter_right", "profile_right") else "")
    )
    if target_facing and sprite_facing in ("left", "right") and target_facing != sprite_facing:
        spr = spr.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    roll_deg = float(anchor.get("roll_deg", 0.0))
    if abs(roll_deg) < 0.1 and head_pose == "downward_three_quarter":
        roll_deg = -6.0 if target_facing != "right" else 6.0

    spr_warped = _warp_mouth_perspective_rgba(spr, target_w, target_h, head_pose=head_pose, roll_deg=roll_deg)
    sw, sh = spr_warped.size

    # Anchor upper lip steadily right at cy while lower lip drops naturally on open vowels!
    jaw_shift_y = open_amt * mh * 0.14 + y_bias * mh
    cy_adj = cy + jaw_shift_y
    if has_moustache:
        # Gentle tuck beneath central moustache arch WITHOUT shoving mouth down onto chin!
        _, by0, _, _ = base_info["box"]
        m_bot_global = by0 + base_info["moustache_bottom_y"]
        min_cy = m_bot_global + sh * 0.10
        cy_adj = max(cy_adj, min(min_cy, cy + mh * 0.25))

    x0 = int(round(cx - sw / 2.0))
    y0 = int(round(cy_adj - sh / 2.0))
    x1 = x0 + sw
    y1 = y0 + sh

    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(bw, x1)
    dy1 = min(bh, y1)
    if dx1 <= dx0 or dy1 <= dy0:
        return clean_rgb
    cw, ch = dx1 - dx0, dy1 - dy0

    spr_crop = np.asarray(spr_warped)[sy0 : sy0 + ch, sx0 : sx0 + cw]
    spr_lit = _harmonize_rgba_mouth_lighting(spr_crop, base_info["skin_med"], base_info["ink_med"])
    alpha = spr_lit[:, :, 3] / 255.0

    # Clip cleanly against the face silhouette mask (Layer 1)
    bx0, by0, bx1, by1 = base_info["box"]
    fmask = base_info["face_mask"]
    ix0, iy0 = max(dx0, bx0), max(dy0, by0)
    ix1, iy1 = min(dx1, bx1), min(dy1, by1)
    if ix1 > ix0 and iy1 > iy0:
        clip_sub = fmask[iy0 - by0 : iy1 - by0, ix0 - bx0 : ix1 - bx0]
        alpha[iy0 - dy0 : iy1 - dy0, ix0 - dx0 : ix1 - dx0] *= clip_sub

    dst = clean_rgb[dy0:dy1, dx0:dx1].astype(np.float32)
    blended = spr_lit[:, :, :3] * alpha[:, :, None] + dst * (1.0 - alpha[:, :, None])
    clean_rgb[dy0:dy1, dx0:dx1] = np.clip(blended, 0, 255).astype(np.uint8)

    # Composite shot-native foreground moustache layer ON TOP of the animated mouth (Layer 1)!
    if has_moustache and base_info.get("moustache_rgba") is not None:
        m_rgba = base_info["moustache_rgba"]
        ma = m_rgba[:, :, 3].astype(np.float32) / 255.0
        roi_dst = clean_rgb[by0:by1, bx0:bx1].astype(np.float32)
        roi_comp = m_rgba[:, :, :3].astype(np.float32) * ma[:, :, None] + roi_dst * (1.0 - ma[:, :, None])
        clean_rgb[by0:by1, bx0:bx1] = np.clip(roi_comp, 0, 255).astype(np.uint8)

    return clean_rgb


def _interpolate_expression(
    t_s: float,
    *,
    expression_state: str = "",
    expression_intensity: float = 0.6,
    expression_keyframes: list[dict[str, Any]] | None = None,
) -> tuple[float, float, float, float]:
    """Interpolate screenplay-driven (inner_brow_dy, outer_brow_dy, eye_open_delta, cheek_lift) at time t_s."""
    if not expression_keyframes:
        preset = EXPRESSION_PRESETS.get(expression_state or "neutral", (0.0, 0.0, 0.0, 0.0))
        inten = float(max(0.0, min(1.0, expression_intensity)))
        return tuple(v * inten for v in preset)

    kfs = sorted(expression_keyframes, key=lambda k: float(k.get("time_s", 0.0)))

    def vec(kf: dict[str, Any]) -> tuple[float, float, float, float]:
        p = EXPRESSION_PRESETS.get(str(kf.get("state") or "neutral"), (0.0, 0.0, 0.0, 0.0))
        inten = float(max(0.0, min(1.0, kf.get("intensity", 0.6))))
        return tuple(v * inten for v in p)

    if t_s <= float(kfs[0].get("time_s", 0.0)):
        return vec(kfs[0])
    if t_s >= float(kfs[-1].get("time_s", 0.0)):
        return vec(kfs[-1])
    for i in range(len(kfs) - 1):
        t0 = float(kfs[i].get("time_s", 0.0))
        t1 = float(kfs[i + 1].get("time_s", 0.0))
        if t0 <= t_s <= t1:
            u = (t_s - t0) / max(1e-4, t1 - t0)
            u = u * u * (3.0 - 2.0 * u)  # smoothstep transition
            v0, v1 = vec(kfs[i]), vec(kfs[i + 1])
            return tuple(a + (b - a) * u for a, b in zip(v0, v1))
    return vec(kfs[-1])


def _compute_natural_blink_schedule(
    duration_s: float,
    mouth_cues: list[dict[str, Any]] | None = None,
    dialogue_segments: list[dict[str, Any]] | None = None,
    *,
    offset_seed: float = 0.0,
) -> list[float]:
    """Place natural contextual blinks near phrase boundaries / thought pauses (not robotic metronomes)."""
    # Collect silence/pause boundaries where natural human blinks occur
    candidates: list[float] = []
    if dialogue_segments:
        for seg in dialogue_segments:
            st = float(seg.get("shot_start_s", 0.0))
            en = float(seg.get("shot_end_s", 0.0))
            if st > 0.25:
                candidates.append(st - 0.08)
            for c in (seg.get("cues") or []):
                if c.get("value") == "X" and (float(c["end"]) - float(c["start"])) >= 0.14:
                    spd = max(0.25, float(seg.get("speed", 1.0)))
                    src_in = float(seg.get("source_in_s", 0.0))
                    bt = st + (float(c["start"]) - src_in) / spd + 0.05
                    if 0.25 < bt < duration_s - 0.25:
                        candidates.append(bt)
            if en < duration_s - 0.30:
                candidates.append(en + 0.12)
    elif mouth_cues:
        for c in mouth_cues:
            if c.get("value") == "X" and (float(c["end"]) - float(c["start"])) >= 0.14:
                bt = float(c["start"]) + 0.05
                if 0.25 < bt < duration_s - 0.25:
                    candidates.append(bt)

    # Filter with minimum human inter-blink gap (1.8s) and fill long gaps (> 3.6s) organically
    selected: list[float] = []
    for bt in sorted(candidates):
        if not selected or (bt - selected[-1]) >= 1.9:
            selected.append(bt)
    if not selected and duration_s >= 1.4:
        t = 0.85 + offset_seed
        while t < duration_s - 0.30:
            selected.append(t)
            t += 2.9 + (0.4 if len(selected) % 2 else 0.0)
    return selected


def _asymmetric_blink_curve(t_s: float, schedule: list[float]) -> float:
    """Asymmetric organic blink curve: fast close (~65ms), brief hold (~35ms), smooth open (~105ms)."""
    best = 0.0
    for bt in schedule:
        dt = t_s - bt
        if -0.065 <= dt < 0.0:
            u = (dt + 0.065) / 0.065
            val = u * u * (3.0 - 2.0 * u)
        elif 0.0 <= dt <= 0.035:
            val = 1.0
        elif 0.035 < dt <= 0.140:
            u = 1.0 - (dt - 0.035) / 0.105
            val = u * u * (3.0 - 2.0 * u)
        else:
            val = 0.0
        if val > best:
            best = val
    return best


def _apply_facial_rig_warp(
    frame_rgb: np.ndarray,
    *,
    mouth_anchor: dict[str, Any] | None = None,
    eye_anchor: dict[str, Any] | None = None,
    brow_anchor: dict[str, Any] | None = None,
    jaw_anchor: dict[str, Any] | None = None,
    jaw_open: float = 0.0,
    jaw_drop_px: float = 4.0,
    cheek_purse: float = 0.0,
    expr_vec: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    blink_amount: float = 0.0,
    enable_jaw: bool = True,
    enable_expression: bool = True,
) -> np.ndarray:
    """Layer 3: Fast localized pure-NumPy 2D anatomical inverse-warp inside the character's head ROI.

    Coordinated deformations on the artist's ACTUAL drawn features:
    - Jaw/chin drop & subtle cheek coupling synchronized with mouth openness.
    - Eyebrow inner/outer lift or furrow driven by screenplay emotion keyframes.
    - Subtle eye widening/narrowing & Duchenne lower-lid warmth.
    - Shot-native upper-eyelid contour blink (warps the character's OWN upper lid & lash
      line downward over the iris — ZERO floating PIL ovals!).
    """
    inner_brow, outer_brow, eye_open, cheek_lift = expr_vec
    has_jaw = enable_jaw and mouth_anchor is not None and (jaw_open > 0.02 or abs(cheek_purse) > 0.02)
    has_expr = enable_expression and eye_anchor is not None and (
        abs(inner_brow) > 0.01 or abs(outer_brow) > 0.01 or abs(eye_open) > 0.01 or abs(cheek_lift) > 0.01
    )
    has_blink = eye_anchor is not None and blink_amount > 0.02
    if not (has_jaw or has_expr or has_blink):
        return frame_rgb

    fh, fw = frame_rgb.shape[:2]
    # Compute tight bounding ROI covering all active facial anchors for blazing-fast CPU warp!
    xs_pts: list[float] = []
    ys_pts: list[float] = []
    pad = 85.0
    if mouth_anchor:
        mx, my = float(mouth_anchor["x"]) * fw, float(mouth_anchor["y"]) * fh
        mw = max(14.0, float(mouth_anchor.get("width", 0.036)) * fw)
        mh = max(8.0, float(mouth_anchor.get("height", 0.020)) * fh)
        xs_pts.extend([mx - mw * 1.4, mx + mw * 1.4])
        ys_pts.extend([my - mh * 1.2, my + mh * 3.0])
        pad = max(pad, mw * 1.2)
    if eye_anchor:
        ew = max(8.0, float(eye_anchor.get("width", 0.022)) * fw)
        eh = max(5.0, float(eye_anchor.get("height", 0.012)) * fh)
        for kx, ky in (("left_x", "left_y"), ("right_x", "right_y")):
            if kx in eye_anchor and ky in eye_anchor:
                ex, ey = float(eye_anchor[kx]) * fw, float(eye_anchor[ky]) * fh
                xs_pts.extend([ex - ew * 1.8, ex + ew * 1.8])
                ys_pts.extend([ey - eh * 3.2, ey + eh * 2.2])
        pad = max(pad, ew * 1.5)
    if not xs_pts:
        return frame_rgb

    rx0 = max(0, int(math.floor(min(xs_pts) - 16)))
    ry0 = max(0, int(math.floor(min(ys_pts) - 16)))
    rx1 = min(fw, int(math.ceil(max(xs_pts) + 16)))
    ry1 = min(fh, int(math.ceil(max(ys_pts) + 16)))
    if rx1 <= rx0 + 4 or ry1 <= ry0 + 4:
        return frame_rgb

    roi = frame_rgb[ry0:ry1, rx0:rx1]
    rh, rw = roi.shape[:2]
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    # Inverse warp offsets: output(y, x) samples input(y - disp_y, x - disp_x)
    disp_x = np.zeros((rh, rw), dtype=np.float32)
    disp_y = np.zeros((rh, rw), dtype=np.float32)

    # 1) Jaw / chin drop & cheek coupling
    if has_jaw and mouth_anchor:
        mx = float(mouth_anchor["x"]) * fw - rx0
        my = float(mouth_anchor["y"]) * fh - ry0
        mw = max(14.0, float(mouth_anchor.get("width", 0.036)) * fw)
        mh = max(8.0, float(mouth_anchor.get("height", 0.020)) * fh)
        if jaw_anchor and "x" in jaw_anchor and "y" in jaw_anchor:
            jx = float(jaw_anchor["x"]) * fw - rx0
            jy = float(jaw_anchor["y"]) * fh - ry0
        else:
            jx = mx
            jy = my + mh * 1.35
        # Only displace below lower lip so we don't stretch the mouth interior itself
        below_lip = np.clip((yy - (my + mh * 0.42)) / max(3.0, mh * 0.45), 0.0, 1.0)
        dx_j = (xx - jx) / max(10.0, mw * 0.95)
        dy_j = (yy - jy) / max(8.0, mh * 1.25)
        jaw_bell = np.exp(-0.5 * (dx_j * dx_j + dy_j * dy_j)) * below_lip
        eff_drop = min(max(2.0, mh * 0.36), jaw_drop_px) * jaw_open
        disp_y += eff_drop * jaw_bell

        if abs(cheek_purse) > 0.05:
            # Pull cheeks gently inward toward mouth center on rounded 'F'
            cx_d = (xx - mx) / max(8.0, mw * 1.15)
            cy_d = (yy - my) / max(6.0, mh * 1.15)
            ring = np.exp(-0.5 * ((np.abs(cx_d) - 0.85) ** 2 / 0.25 + cy_d * cy_d))
            disp_x += (-np.sign(xx - mx)) * (mw * 0.032 * cheek_purse) * ring

    # 2) Screenplay-driven Eyebrow & Eye Expression Warp + Shot-Native Eyelid Blink
    if eye_anchor and (has_expr or has_blink):
        ew = max(8.0, float(eye_anchor.get("width", 0.022)) * fw)
        eh = max(5.0, float(eye_anchor.get("height", 0.012)) * fh)
        eyes: list[tuple[str, float, float]] = []
        for side, (kx, ky) in (("left", ("left_x", "left_y")), ("right", ("right_x", "right_y"))):
            if kx in eye_anchor and ky in eye_anchor:
                eyes.append((side, float(eye_anchor[kx]) * fw - rx0, float(eye_anchor[ky]) * fh - ry0))

        # Midpoint between eyes identifies inner vs outer brow corner
        if len(eyes) == 2:
            mid_x = 0.5 * (eyes[0][1] + eyes[1][1])
        elif len(eyes) == 1:
            mid_x = eyes[0][1] + (ew * 0.7 if eyes[0][0] == "left" else -ew * 0.7)
        else:
            mid_x = rw * 0.5

        for side, ex, ey in eyes:
            if has_expr:
                # Brow center sits ~1.15*eh above eye center (or explicit brow_anchor)
                bx = ex
                by = ey - eh * 1.25
                if brow_anchor and f"{side}_x" in brow_anchor and f"{side}_y" in brow_anchor:
                    bx = float(brow_anchor[f"{side}_x"]) * fw - rx0
                    by = float(brow_anchor[f"{side}_y"]) * fh - ry0
                # Inner corner faces mid_x; outer corner faces away from mid_x
                inner_dir = 1.0 if mid_x > bx else -1.0
                # Inner brow lobe
                ibx = bx + inner_dir * ew * 0.36
                dx_ib = (xx - ibx) / max(4.0, ew * 0.55)
                dy_ib = (yy - by) / max(3.0, eh * 0.65)
                ib_bell = np.exp(-0.5 * (dx_ib * dx_ib + dy_ib * dy_ib))
                disp_y += (inner_brow * eh * 0.75) * ib_bell
                # Outer brow lobe
                obx = bx - inner_dir * ew * 0.38
                dx_ob = (xx - obx) / max(4.0, ew * 0.55)
                dy_ob = (yy - by) / max(3.0, eh * 0.65)
                ob_bell = np.exp(-0.5 * (dx_ob * dx_ob + dy_ob * dy_ob))
                disp_y += (outer_brow * eh * 0.65) * ob_bell

                # Subtle eye-opening or squint/Duchenne lower-lid lift
                if abs(eye_open) > 0.01:
                    dx_e = (xx - ex) / max(4.0, ew * 0.62)
                    dy_u = (yy - (ey - eh * 0.48)) / max(2.5, eh * 0.42)
                    disp_y += (-eye_open * eh * 0.45) * np.exp(-0.5 * (dx_e * dx_e + dy_u * dy_u))
                if abs(cheek_lift) > 0.01:
                    dx_c = (xx - ex) / max(5.0, ew * 0.80)
                    dy_c = (yy - (ey + eh * 0.85)) / max(3.0, eh * 0.60)
                    disp_y += (-cheek_lift * eh * 0.55) * np.exp(-0.5 * (dx_c * dx_c + dy_c * dy_c))

            # 3) Shot-Native Upper-Eyelid Contour Blink (warps ACTUAL drawn upper lash downward!)
            if has_blink:
                # Inside the eye aperture, pull pixels downward from the upper-eyelid & lash contour!
                # At full blink (1.0), the upper lash line moves down by ~0.92 * eh to meet the lower lid,
                # while the skin above the upper lash smoothly stretches down to cover the sclera/iris.
                dx_b = (xx - ex) / max(4.0, ew * 0.62)
                # Vertical band covering upper lid -> lower lash line
                y_top_lid = ey - eh * 0.85
                y_bot_lid = ey + eh * 0.42
                v_u = (yy - y_top_lid) / max(3.0, y_bot_lid - y_top_lid)
                # Bell peaks inside eye aperture (0 < v_u < 1) and fades smoothly above/below
                horiz_b = np.clip(1.0 - dx_b * dx_b, 0.0, 1.0)
                horiz_b = horiz_b * horiz_b * (3.0 - 2.0 * horiz_b)
                vert_b = np.where(
                    (v_u > 0.0) & (v_u < 1.15),
                    np.sin(np.clip(v_u / 1.15, 0.0, 1.0) * math.pi),
                    0.0,
                )
                # Shift downward: samples from higher y (the native upper eyelid & lash contour!)
                lid_travel = (eh * 0.96) * blink_amount
                disp_y += lid_travel * horiz_b * vert_b

    warped_roi = _bilinear_sample_rgb(roi, yy - disp_y, xx - disp_x)
    out = frame_rgb.copy()
    out[ry0:ry1, rx0:rx1] = np.clip(warped_roi, 0, 255).astype(np.uint8)
    return out


# ---------------------------------------------------------------------------
# LEGACY V2.1 / BENCHMARK HELPERS (Preserved for controlled A/B comparison & tests)
# ---------------------------------------------------------------------------

def _match_sprite_lighting(
    sprite_rgb: np.ndarray,
    target_patch_rgb: np.ndarray,
    has_moustache: bool = False,
) -> np.ndarray:
    """Legacy V2.1 RGB sprite perimeter lighting match."""
    h, w = sprite_rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    nx = (xx / max(1, w - 1) - 0.5) * 2.0
    ny = (yy / max(1, h - 1) - 0.5) * 2.0
    ring = (nx * nx + ny * ny) >= 0.52
    if has_moustache:
        ring &= ny >= -0.05

    src_px = sprite_rgb[ring].astype(np.float32)
    dst_px = target_patch_rgb[ring].astype(np.float32)
    if src_px.size < 12 or dst_px.size < 12:
        return sprite_rgb

    src_lum = src_px[:, 0] * 0.299 + src_px[:, 1] * 0.587 + src_px[:, 2] * 0.114
    dst_lum = dst_px[:, 0] * 0.299 + dst_px[:, 1] * 0.587 + dst_px[:, 2] * 0.114
    src_skin = src_px[src_lum >= np.percentile(src_lum, 55)]
    dst_skin = dst_px[dst_lum >= np.percentile(dst_lum, 55)]
    if src_skin.size < 6 or dst_skin.size < 6:
        return sprite_rgb

    src_med = np.median(src_skin, axis=0)
    dst_med = np.median(dst_skin, axis=0)
    gain = np.clip((dst_med + 8.0) / (src_med + 8.0), 0.72, 1.32)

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
    """Legacy V2.1 RGB sprite compositor (retained for backward compatibility & V2.2 vs V3 benchmarks)."""
    bw, bh = base_rgba.size
    cx = float(anchor["x"]) * bw
    cy = float(anchor["y"]) * bh
    mw = max(14.0, float(anchor.get("width", 0.042)) * bw)
    mh = max(10.0, float(anchor.get("height", 0.026)) * bh)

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

    yy, xx = np.mgrid[0:ch, 0:cw]
    nx = ((xx + sx0) / max(1, patch_w - 1) - 0.5) * 2.0
    ny = ((yy + sy0) / max(1, patch_h - 1) - 0.5) * 2.0
    ny_eff = np.where(ny < 0, ny * 1.15, ny) if has_moustache else ny
    r = np.sqrt(nx * nx + ny_eff * ny_eff)
    alpha = np.clip((0.96 - r) / (0.96 - 0.56), 0.0, 1.0)
    alpha = 0.5 - 0.5 * np.cos(alpha * math.pi)

    blended = (
        matched_spr.astype(np.float32) * alpha[:, :, None]
        + dst_crop.astype(np.float32) * (1.0 - alpha[:, :, None])
    )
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
    """LEGACY V2 BASELINE ONLY (Method A): procedural PIL geometric mouth shapes."""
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


_draw_mouth_viseme = _draw_mouth_viseme_procedural


def _draw_eyelid_blink(
    base_rgba: Image.Image,
    eye_anchor: dict[str, float],
    blink_amount: float,
    skin_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
) -> Image.Image:
    """Legacy procedural PIL eyelid blink (blocked whenever forbid_procedural_fallback=True)."""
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
    """Legacy V2.1 brow-shadow darkening (retained for sprite_expression compatibility)."""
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
    """Apply subtle cinematic directional falloff toward the active speaker."""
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
    if zoom <= 1.0001 and abs(breath_y_px) < 0.05 and iw == out_w and ih == out_h:
        return img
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
    profile_sprite_images: dict[str, Image.Image] | None = None,
    sprite_meta: dict[str, Any] | None = None,
    resting_mouth_state: str = "closed",
    skin_rgb: tuple[int, int, int] = (210, 180, 150),
    ink_rgb: tuple[int, int, int] = (34, 24, 22),
    emotion_valence: float = 0.0,
    shot_facing: str = "",
    head_pose: str = "",
    base_info: dict[str, Any] | None = None,
    occlusion_config: dict[str, Any] | None = None,
) -> Image.Image:
    """Render a single viseme frame according to the selected animation method."""
    if animation_method == "procedural_benchmark_only":
        return _draw_mouth_viseme_procedural(
            src_rgba, viseme, mouth_anchor, skin_rgb, ink_rgb, emotion_valence
        )

    if animation_method == "layered_facial_rig":
        eff_pose = resolve_head_pose(head_pose, shot_facing, mouth_anchor)
        if eff_pose == "unsupported_pose":
            return src_rgba
        if viseme == "X" and resting_mouth_state == "closed":
            return src_rgba
        src_rgb = np.asarray(src_rgba.convert("RGB"))
        meta = sprite_meta or {}
        has_m = bool(
            (occlusion_config or {}).get("moustache", meta.get("has_moustache", False))
        )
        binfo = base_info or _build_clean_face_base(
            src_rgb, mouth_anchor, head_pose=eff_pose, has_moustache=has_m
        )
        # Sprite-backed side-profile rig for 90-degree profiles (ZERO procedural polygon bypass!)
        if eff_pose in ("profile_left", "profile_right"):
            if not profile_sprite_images:
                return src_rgba
            sp_key = V3_VISEME_TABLE.get(viseme, ("closed", 0.96, 0.95, 0.0, 0.0))[0]
            if sp_key == "closed":
                pspr = profile_sprite_images.get("closed")
                if pspr is None:
                    return src_rgba
            else:
                pspr = profile_sprite_images.get(sp_key) or profile_sprite_images.get("open") or profile_sprite_images.get("closed")
            out_rgb = _render_profile_mouth_v3(
                src_rgb,
                binfo,
                viseme,
                mouth_anchor,
                head_pose=eff_pose,
                profile_sprite_rgba=pspr,
                profile_facing=str(meta.get("profile_facing") or "right"),
                resting_mouth_state=resting_mouth_state,
            )
            return Image.fromarray(out_rgb, mode="RGB").convert("RGBA")

        if not sprite_images:
            return src_rgba
        sp_key = V3_VISEME_TABLE.get(viseme, ("closed", 0.96, 0.95, 0.0, 0.0))[0]
        spr_img = sprite_images.get(sp_key) or sprite_images.get("open") or sprite_images["closed"]
        out_rgb = _composite_rgba_mouth_v3(
            binfo,
            spr_img,
            viseme,
            mouth_anchor,
            sprite_facing=str(meta.get("facing") or "front"),
            head_pose=eff_pose,
            has_moustache=has_m,
            lip_width_ratio=float(meta.get("lip_width_ratio", 1.0)),
            y_bias=float(meta.get("y_bias", 0.0)),
        )
        return Image.fromarray(out_rgb, mode="RGB").convert("RGBA")

    # Legacy V2.1 path (sprite_expression / character_sprite)
    if not sprite_images:
        return src_rgba
    if viseme == "X" and resting_mouth_state == "closed":
        return src_rgba

    sprite_key, sx, sy = VISEME_TO_SPRITE_STATE.get(viseme, ("closed", 1.0, 1.0))
    meta = sprite_meta or {}
    if viseme == "D" and "wide" in sprite_images:
        sprite_key, sx, sy = ("wide", 0.94, 1.02)
    elif viseme == "F" and meta.get("has_moustache"):
        sx, sy = (0.76, 1.06)
    if animation_method == "character_sprite":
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
    brow_anchor: dict[str, float] | None = None,
    jaw_anchor: dict[str, float] | None = None,
    listener_eye_anchor: dict[str, float] | None = None,
    animation_method: str = "sprite_expression",
    sprite_dir: Path | str | None = None,
    forbid_procedural_fallback: bool = True,
    resting_mouth_state: str = "closed",
    shot_facing: str = "",
    head_pose: str = "",
    expression_state: str = "",
    expression_intensity: float = 0.6,
    expression_keyframes: list[dict[str, Any]] | None = None,
    occlusion_config: dict[str, Any] | None = None,
    listener_acting: dict[str, Any] | None = None,
    enable_blink: bool = True,
    enable_breathing: bool = False,
    enable_micro_expression: bool = True,
    enable_jaw_deformation: bool = True,
    emotion_valence: float = 0.0,
    focus_start: tuple[float, float, float] = (1.0, 0.5, 0.5),
    focus_end: tuple[float, float, float] = (1.06, 0.5, 0.5),
    focus_lighting_strength: float = 0.0,
    crf: int = 19,
) -> dict[str, Any]:
    """Render an animated 2D character shot to H.264/yuv420p MP4 via piped FFmpeg rawvideo."""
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
    eff_pose = resolve_head_pose(head_pose, shot_facing, mouth_anchor)
    has_cues = bool(mouth_cues or dialogue_segments)
    valid_anchor = validate_mouth_anchor(mouth_anchor)
    use_mouth = bool(allowed and has_cues and valid_anchor)

    if allowed and has_cues and mouth_anchor and not valid_anchor:
        use_mouth = False
        reason = "invalid_mouth_anchor"
    elif use_mouth and eff_pose == "unsupported_pose":
        use_mouth = False
        reason = "unsupported_pose"

    sprite_pack = None
    sprite_images: dict[str, Image.Image] | None = None
    profile_sprite_images: dict[str, Image.Image] | None = None
    effective_method = animation_method
    needs_sprite_pack = (
        use_mouth
        and animation_method in ("layered_facial_rig", "sprite_expression", "character_sprite")
    )
    if needs_sprite_pack:
        sprite_pack = load_character_sprite_pack(sprite_dir, target_character)
        if sprite_pack:
            # Enforce pack's declared supported_poses when non-empty!
            sup_poses = sprite_pack.get("supported_poses") or []
            if animation_method == "layered_facial_rig" and sup_poses and eff_pose not in sup_poses:
                use_mouth = False
                reason = f"unsupported_pose:{eff_pose}"
            else:
                mode = "RGBA" if animation_method == "layered_facial_rig" else "RGB"
                sprite_images = {k: Image.open(p).convert(mode) for k, p in sprite_pack["paths"].items()}
                if sprite_pack.get("profile_paths"):
                    profile_sprite_images = {k: Image.open(p).convert("RGBA") for k, p in sprite_pack["profile_paths"].items()}
                # Profile poses in V3 strictly require complete profile sprite pack (including closed!) when forbid_procedural_fallback=True!
                if (
                    animation_method == "layered_facial_rig"
                    and eff_pose in ("profile_left", "profile_right")
                    and (not profile_sprite_images or "closed" not in profile_sprite_images)
                    and forbid_procedural_fallback
                ):
                    use_mouth = False
                    reason = f"blocked_missing_profile_sprite_pack:{target_character}"
        elif forbid_procedural_fallback:
            use_mouth = False
            reason = f"blocked_missing_sprite_pack:{target_character}"
        else:
            effective_method = "procedural_benchmark_only"

    src_rgba = fit_source_canvas(image_path, width, height)
    src_rgb_arr = np.asarray(src_rgba.convert("RGB"))

    skin_rgb, ink_rgb = ((210, 180, 150), (34, 24, 22))
    if valid_anchor and mouth_anchor:
        skin_rgb, ink_rgb = _sample_skin_and_ink(
            src_rgba,
            mouth_anchor["x"] * width,
            mouth_anchor["y"] * height,
            max(10.0, mouth_anchor.get("width", 0.036) * width),
            max(6.0, mouth_anchor.get("height", 0.020) * height),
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

    # Pre-compute Layer 0 Clean Face Base & Layer 1 Occlusions ONCE per shot!
    has_moustache = bool(
        (occlusion_config or {}).get(
            "moustache", (sprite_pack or {}).get("has_moustache", False)
        )
    )
    base_info = None
    if effective_method == "layered_facial_rig" and valid_anchor and mouth_anchor and eff_pose != "unsupported_pose":
        if use_mouth or resting_mouth_state == "source_open_needs_plate":
            base_info = _build_clean_face_base(
                src_rgb_arr, mouth_anchor, head_pose=eff_pose, has_moustache=has_moustache
            )

    # Pre-cache static viseme bases (RGB arrays for V3, RGBA PIL for legacy)
    viseme_cache_rgb: dict[str, np.ndarray] = {}
    viseme_cache_rgba: dict[str, Image.Image] = {}
    if use_mouth and mouth_anchor:
        all_cues = list(mouth_cues or [])
        for seg in (dialogue_segments or []):
            all_cues.extend(seg.get("cues") or [])
        used_visemes = {c["value"] for c in all_cues} | {"X"}
        for v in used_visemes:
            fr = build_viseme_frame(
                src_rgba,
                v,
                mouth_anchor=mouth_anchor,
                animation_method=effective_method,
                sprite_images=sprite_images,
                profile_sprite_images=profile_sprite_images,
                sprite_meta=sprite_pack,
                resting_mouth_state=resting_mouth_state,
                skin_rgb=skin_rgb,
                ink_rgb=ink_rgb,
                emotion_valence=emotion_valence,
                shot_facing=shot_facing,
                head_pose=eff_pose,
                base_info=base_info,
                occlusion_config=occlusion_config,
            )
            viseme_cache_rgba[v] = fr
            viseme_cache_rgb[v] = np.asarray(fr.convert("RGB"))
    else:
        # Honor closed resting plate even when character is silent if source had an open mouth
        if (
            resting_mouth_state == "source_open_needs_plate"
            and valid_anchor
            and mouth_anchor
            and eff_pose != "unsupported_pose"
            and sprite_dir
            and target_character
        ):
            pack = sprite_pack or load_character_sprite_pack(sprite_dir, target_character)
            if pack:
                mode = "RGBA" if effective_method == "layered_facial_rig" else "RGB"
                closed_spr = {"closed": Image.open(pack["paths"]["closed"]).convert(mode)}
                closed_prof = (
                    {"closed": Image.open(pack["profile_paths"]["closed"]).convert("RGBA")}
                    if pack.get("profile_paths") and "closed" in pack["profile_paths"]
                    else None
                )
                fr0 = build_viseme_frame(
                    src_rgba,
                    "X",
                    mouth_anchor=mouth_anchor,
                    animation_method=effective_method if effective_method != "procedural_benchmark_only" else "layered_facial_rig",
                    sprite_images=closed_spr,
                    profile_sprite_images=closed_prof,
                    sprite_meta=pack,
                    resting_mouth_state="source_open_needs_plate",
                    shot_facing=shot_facing,
                    head_pose=eff_pose,
                    base_info=base_info,
                    occlusion_config=occlusion_config,
                )
                viseme_cache_rgba["X"] = fr0
                viseme_cache_rgb["X"] = np.asarray(fr0.convert("RGB"))
            else:
                viseme_cache_rgba["X"] = src_rgba
                viseme_cache_rgb["X"] = src_rgb_arr
        else:
            viseme_cache_rgba["X"] = src_rgba
            viseme_cache_rgb["X"] = src_rgb_arr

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

    # Blink configuration:
    # - Legacy methods: PIL ovals only when NOT forbid_procedural_fallback
    # - V3 layered_facial_rig: shot-native upper-eyelid contour warp (ZERO PIL ovals!)
    is_v3 = effective_method == "layered_facial_rig"
    procedural_blink = (not is_v3) and enable_blink and not forbid_procedural_fallback
    native_blink = is_v3 and enable_blink

    if native_blink:
        blink_times = _compute_natural_blink_schedule(duration_s, mouth_cues, dialogue_segments) if eye_anchor else []
        l_cfg = listener_acting or {}
        listener_conscious = not bool(l_cfg.get("unconscious", False))
        listener_blinks = (
            _compute_natural_blink_schedule(duration_s, mouth_cues, dialogue_segments, offset_seed=0.45)
            if (listener_eye_anchor and listener_conscious and l_cfg.get("enable_blink", True))
            else []
        )
    elif procedural_blink:
        blink_times = np.arange(1.3, duration_s + 0.5, 3.6).tolist() if eye_anchor else []
        listener_blinks = np.arange(2.1, duration_s + 0.5, 4.1).tolist() if listener_eye_anchor else []
    else:
        blink_times = []
        listener_blinks = []

    def legacy_blink_val(t_s: float, schedule: list[float]) -> float:
        for bt in schedule:
            dt = abs(t_s - bt)
            if dt < 0.085:
                return max(0.0, 1.0 - (dt / 0.085) ** 2)
        return 0.0

    jaw_drop_px = float((sprite_pack or {}).get("jaw_drop_px", 4.0))
    if occlusion_config and "jaw_drop_px" in occlusion_config:
        jaw_drop_px = float(occlusion_config["jaw_drop_px"])

    z0, fx0, fy0 = focus_start
    z1, fx1, fy1 = focus_end
    visemes_used = set()
    smooth_brow = 0.0
    smooth_jaw = 0.0
    smooth_purse = 0.0

    # Prepare listener expression config
    l_cfg = listener_acting or {}
    listener_conscious = not bool(l_cfg.get("unconscious", False))
    listener_expr_state = str(l_cfg.get("expression_state") or "")
    listener_expr_intensity = float(l_cfg.get("expression_intensity", 0.45))
    listener_expr_kfs = l_cfg.get("expression_keyframes")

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

            if is_v3:
                frame_arr = viseme_cache_rgb.get(v, viseme_cache_rgb["X"])
                _, _, _, target_open, target_purse = V3_VISEME_TABLE.get(v, ("closed", 1.0, 1.0, 0.0, 0.0))
                if not use_mouth:
                    target_open, target_purse = 0.0, 0.0
                # Smooth temporal EMA for organic jaw/cheek motion without frame-to-frame chatter
                smooth_jaw = smooth_jaw * 0.58 + target_open * 0.42
                smooth_purse = smooth_purse * 0.62 + target_purse * 0.38

                expr_vec = (0.0, 0.0, 0.0, 0.0)
                if enable_micro_expression and eye_anchor:
                    base_expr = _interpolate_expression(
                        t,
                        expression_state=expression_state,
                        expression_intensity=expression_intensity,
                        expression_keyframes=expression_keyframes,
                    )
                    # Add very gentle phrasing accent ONLY as a small modulation of the active screenplay emotion
                    accent = 1.0 + 0.14 * smooth_jaw
                    expr_vec = tuple(val * accent for val in base_expr)

                bv = _asymmetric_blink_curve(t, blink_times) if blink_times else 0.0
                # Apply coordinated jaw, brow, eye, and native eyelid warp on active speaker
                frame_arr = _apply_facial_rig_warp(
                    frame_arr,
                    mouth_anchor=mouth_anchor if (use_mouth and eff_pose not in ("profile_left", "profile_right")) else None,
                    eye_anchor=eye_anchor,
                    brow_anchor=brow_anchor,
                    jaw_anchor=jaw_anchor,
                    jaw_open=smooth_jaw,
                    jaw_drop_px=jaw_drop_px,
                    cheek_purse=smooth_purse,
                    expr_vec=expr_vec,
                    blink_amount=bv,
                    enable_jaw=enable_jaw_deformation and use_mouth,
                    enable_expression=enable_micro_expression,
                )

                # Apply listener reaction acting (strictly eyes/brows ONLY — ZERO listener mouth movement!)
                if listener_eye_anchor and listener_conscious:
                    lbv = _asymmetric_blink_curve(t, listener_blinks) if listener_blinks else 0.0
                    l_expr = (0.0, 0.0, 0.0, 0.0)
                    if enable_micro_expression and (listener_expr_state or listener_expr_kfs):
                        l_expr = _interpolate_expression(
                            t,
                            expression_state=listener_expr_state,
                            expression_intensity=listener_expr_intensity,
                            expression_keyframes=listener_expr_kfs,
                        )
                    frame_arr = _apply_facial_rig_warp(
                        frame_arr,
                        mouth_anchor=None,  # GUARANTEED 0 px listener mouth movement!
                        eye_anchor=listener_eye_anchor,
                        expr_vec=l_expr,
                        blink_amount=lbv,
                        enable_jaw=False,
                        enable_expression=enable_micro_expression,
                    )
                rgb = Image.fromarray(frame_arr, mode="RGB")
            else:
                frame_rgba = viseme_cache_rgba.get(v, viseme_cache_rgba["X"])
                if (
                    enable_micro_expression
                    and effective_method == "sprite_expression"
                    and eye_anchor
                ):
                    target_brow = 0.85 if v == "D" else (0.45 if v in ("C", "H") else 0.0)
                    smooth_brow = smooth_brow * 0.78 + target_brow * 0.22
                    if smooth_brow > 0.04:
                        frame_rgba = _apply_brow_micro_expression(frame_rgba, eye_anchor, smooth_brow, ink_rgb)

                if blink_times:
                    bv = legacy_blink_val(t, blink_times)
                    if bv > 0.05:
                        frame_rgba = _draw_eyelid_blink(frame_rgba, eye_anchor, bv, skin_rgb, ink_rgb)
                if listener_blinks:
                    lbv = legacy_blink_val(t, listener_blinks)
                    if lbv > 0.05:
                        frame_rgba = _draw_eyelid_blink(frame_rgba, listener_eye_anchor, lbv, listener_skin_rgb, listener_ink_rgb)
                rgb = frame_rgba.convert("RGB")

            breath_px = (math.sin(2.0 * math.pi * t / 4.2) * 1.8) if enable_breathing else 0.0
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
        "head_pose": eff_pose,
        "mouth_animated": use_mouth,
        "guard_reason": reason,
        "visemes_used": sorted(visemes_used),
        "has_moustache_occlusion": bool(has_moustache and base_info and base_info.get("moustache_rgba") is not None),
        "jaw_deformation_enabled": bool(is_v3 and enable_jaw_deformation and use_mouth),
        "expression_state": expression_state,
        "expression_keyframes_count": len(expression_keyframes or []),
        "blink_enabled": bool(blink_times or listener_blinks),
        "native_eyelid_blink_enabled": bool(native_blink and (blink_times or listener_blinks)),
        "procedural_blink_suppressed": bool(enable_blink and forbid_procedural_fallback and (eye_anchor or listener_eye_anchor)),
        "camera_shift_breathing": bool(enable_breathing),
        "focus_lighting_strength": focus_lighting_strength,
    }
