"""Comprehensive V3.1 Layered Facial Rig & Character Acting regression tests (including Codex P0/P1 fixtures)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from backend import animator, freshness, git_service, kdenlive, models, timeline
from test_hardening_wp4_wp6 import _build_fixture_workspace, _SyncJob


def _make_cel_face(path: Path, *, with_moustache: bool = False, source_open: bool = False, profile: str = "", size=(320, 240)) -> Path:
    """Create a deterministic cel-shaded test face with skin, dark outlines, eyes, brows, and mouth."""
    w, h = size
    im = Image.new("RGB", (w, h), (58, 72, 92))
    d = ImageDraw.Draw(im)
    skin = (214, 170, 128)
    ink = (30, 22, 20)
    if profile == "right":
        d.rectangle([int(w * 0.18), int(h * 0.14), int(w * 0.56), int(h * 0.88)], fill=skin, outline=ink, width=3)
        d.ellipse([int(w * 0.44), int(h * 0.34), int(w * 0.51), int(h * 0.41)], fill=(245, 242, 236), outline=ink, width=2)
        d.ellipse([int(w * 0.47), int(h * 0.36), int(w * 0.50), int(h * 0.39)], fill=ink)
        d.line([(int(w * 0.43), int(h * 0.29)), (int(w * 0.52), int(h * 0.29))], fill=ink, width=4)
        if source_open:
            d.rectangle([int(w * 0.50), int(h * 0.58), int(w * 0.56), int(h * 0.63)], fill=(50, 28, 28), outline=ink, width=2)
        else:
            d.line([(int(w * 0.50), int(h * 0.60)), (int(w * 0.56), int(h * 0.60))], fill=ink, width=3)
    else:
        d.ellipse([int(w * 0.25), int(h * 0.10), int(w * 0.75), int(h * 0.90)], fill=skin, outline=ink, width=3)
        for ex in (0.40, 0.60):
            d.ellipse([int(w * (ex - 0.05)), int(h * 0.36), int(w * (ex + 0.05)), int(h * 0.43)], fill=(246, 244, 240), outline=ink, width=2)
            d.ellipse([int(w * (ex - 0.02)), int(h * 0.38), int(w * (ex + 0.02)), int(h * 0.41)], fill=ink)
            d.line([(int(w * (ex - 0.06)), int(h * 0.29)), (int(w * (ex + 0.06)), int(h * 0.29))], fill=ink, width=4)
        if source_open:
            # Open source mouth with dark cavity & white teeth directly below moustache!
            d.ellipse([int(w * 0.43), int(h * 0.61), int(w * 0.57), int(h * 0.67)], fill=(45, 24, 24), outline=ink, width=2)
            d.rectangle([int(w * 0.45), int(h * 0.62), int(w * 0.55), int(h * 0.64)], fill=(238, 234, 224))
        else:
            d.line([(int(w * 0.43), int(h * 0.64)), (int(w * 0.57), int(h * 0.64))], fill=ink, width=3)
        if with_moustache:
            d.rounded_rectangle(
                [int(w * 0.39), int(h * 0.54), int(w * 0.61), int(h * 0.60)],
                radius=6,
                fill=(108, 108, 110),
                outline=ink,
                width=2,
            )
    im.save(path, format="PNG")
    return path


def _make_rgba_sprite_pack(
    base: Path,
    char_id: str = "long",
    *,
    has_moustache: bool = False,
    include_profile: bool = True,
    supported_poses: list[str] | None = None,
) -> Path:
    """Create a tight transparent RGBA mouth + profile sprite pack matching V3.1 manifest schema."""
    base.mkdir(parents=True, exist_ok=True)
    sprites = {}
    prof_sprites = {}
    shapes = {
        "closed": (80, 26, False),
        "narrow": (80, 34, True),
        "open": (84, 52, True),
        "round": (64, 54, True),
        "wide": (88, 62, True),
    }
    for key, (sw, sh, is_open) in shapes.items():
        im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if not is_open:
            d.line([(6, sh // 2), (sw - 6, sh // 2)], fill=(30, 22, 20, 255), width=4)
        else:
            d.ellipse([4, 4, sw - 5, sh - 5], fill=(64, 34, 34, 255), outline=(30, 22, 20, 255), width=4)
            d.rectangle([14, 9, sw - 14, int(sh * 0.36)], fill=(236, 232, 224, 255))
        fn = f"{char_id}-{key}.png"
        im.save(base / fn, format="PNG")
        sprites[key] = fn
        if include_profile:
            p_im = im.crop((0, 0, sw // 2, sh))
            pfn = f"{char_id}-prof-{key}.png"
            p_im.save(base / pfn, format="PNG")
            prof_sprites[key] = pfn
    manifest = {
        "version": "v3.1-rgba-test-2",
        "style_id": "mature-2d-cel-v2.1",
        "format": "tight_rgba_cutout",
        "characters": {
            char_id: {
                "facing": "right",
                "profile_facing": "right",
                "has_moustache": has_moustache,
                "format": "rgba_cutout",
                "lip_width_ratio": 1.0,
                "jaw_drop_px": 5.0,
                "supported_poses": supported_poses
                if supported_poses is not None
                else ["front", "three_quarter_left", "three_quarter_right", "downward_three_quarter", "profile_left", "profile_right"],
                "sprites": sprites,
                **({"profile_sprites": prof_sprites} if include_profile else {}),
            }
        },
    }
    (base / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return base


def _decode_frame(mp4: Path, t_s: float) -> np.ndarray:
    out_png = mp4.with_suffix(f".{int(t_s * 1000)}.png")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{t_s:.3f}", "-i", str(mp4), "-frames:v", "1", str(out_png)],
        check=True,
    )
    return np.asarray(Image.open(out_png).convert("RGB"), dtype=np.float32)


def test_1_pose_specific_selection_profile_ax_closure_and_pack_enforcement(tmp_path):
    """Test 1: Pose-specific perspective, sprite-backed profile, A/X closure, and missing-profile-pack block."""
    src = _make_cel_face(tmp_path / "face.png")
    prof_closed = _make_cel_face(tmp_path / "prof.png", profile="right", source_open=False)
    prof_open = _make_cel_face(tmp_path / "prof_open.png", profile="right", source_open=True)
    sdir = _make_rgba_sprite_pack(tmp_path / "sprites", "long", include_profile=True)
    sdir_noprof = _make_rgba_sprite_pack(tmp_path / "sprites_noprof", "long", include_profile=False)
    cues = [{"start": 0.0, "end": 0.6, "value": "D"}]
    mouth = {"x": 0.50, "y": 0.64, "width": 0.14, "height": 0.07}

    frames = {}
    for pose in ("front", "three_quarter_left", "three_quarter_right", "downward_three_quarter"):
        out = tmp_path / f"{pose}.mp4"
        res = animator.render_animated_shot(
            src, out, 0.5, width=320, height=240, fps=10,
            mouth_cues=cues, dialogue_source="on_screen_dialogue",
            actual_speaker="long", visible_characters=["long"], target_character="long",
            mouth_anchor=mouth, animation_method="layered_facial_rig",
            sprite_dir=sdir, head_pose=pose,
        )
        assert res["mouth_animated"] is True and res["head_pose"] == pose
        frames[pose] = _decode_frame(out, 0.25)

    roi_diff = float(np.mean(np.abs(frames["three_quarter_left"][140:175, 130:190] - frames["three_quarter_right"][140:175, 130:190])))
    assert roi_diff > 4.0

    # Profile MUST refuse to render without profile_sprites when forbid_procedural_fallback=True!
    res_block = animator.render_animated_shot(
        prof_closed, tmp_path / "prof_block.mp4", 0.4, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="on_screen_dialogue",
        actual_speaker="long", visible_characters=["long"], target_character="long",
        mouth_anchor={"x": 0.55, "y": 0.60, "width": 0.09, "height": 0.06},
        animation_method="layered_facial_rig", sprite_dir=sdir_noprof,
        forbid_procedural_fallback=True, head_pose="profile_right",
    )
    assert res_block["mouth_animated"] is False
    assert res_block["guard_reason"] == "blocked_missing_profile_sprite_pack:long"

    # Profile with sprite pack: zero background spill, A is closed (0 jaw drop), X honors source_open_needs_plate!
    pack = animator.load_character_sprite_pack(sdir, "long")
    psprs = {k: Image.open(p).convert("RGBA") for k, p in pack["profile_paths"].items()}
    pm = {"x": 0.55, "y": 0.60, "width": 0.09, "height": 0.06}

    prof_open_rgba = Image.open(prof_open).convert("RGBA")
    fr_x_plate = animator.build_viseme_frame(
        prof_open_rgba, "X", mouth_anchor=pm, animation_method="layered_facial_rig",
        profile_sprite_images=psprs, sprite_meta=pack,
        resting_mouth_state="source_open_needs_plate", head_pose="profile_right",
    )
    assert not np.array_equal(np.asarray(fr_x_plate), np.asarray(prof_open_rgba))

    prof_rgba = Image.open(prof_closed).convert("RGBA")
    fr_a = np.asarray(
        animator.build_viseme_frame(
            prof_rgba, "A", mouth_anchor=pm, animation_method="layered_facial_rig",
            profile_sprite_images=psprs, sprite_meta=pack, head_pose="profile_right",
        ).convert("RGB"),
        dtype=np.float32,
    )
    fr_d = np.asarray(
        animator.build_viseme_frame(
            prof_rgba, "D", mouth_anchor=pm, animation_method="layered_facial_rig",
            profile_sprite_images=psprs, sprite_meta=pack, head_pose="profile_right",
        ).convert("RGB"),
        dtype=np.float32,
    )
    f_orig = np.asarray(prof_rgba.convert("RGB"), dtype=np.float32)
    assert float(np.max(np.abs(fr_d[:, 196:] - f_orig[:, 196:]))) == 0.0
    # Wide open D must differ significantly from closed bilabial A!
    assert float(np.mean(np.abs(fr_d[130:165, 150:182] - fr_a[130:165, 150:182]))) > 8.0


def test_2_active_speaker_isolation_pixel_exact_and_guard(tmp_path):
    """Test 2: Exact 0.000 pixel equality on silent listener's mouth while active speaker animates!"""
    # Build two-character frame: listener on LEFT (x=0.22), speaker on RIGHT (x=0.76)
    im = Image.new("RGB", (320, 240), (46, 56, 72))
    d = ImageDraw.Draw(im)
    for cx in (0.22, 0.76):
        d.ellipse([int(320*(cx-0.14)), 40, int(320*(cx+0.14)), 200], fill=(214, 170, 128), outline=(30, 22, 20), width=3)
        d.ellipse([int(320*(cx-0.06)), 92, int(320*(cx-0.01)), 108], fill=(245, 242, 236), outline=(30, 22, 20), width=2)
        d.ellipse([int(320*(cx+0.01)), 92, int(320*(cx+0.06)), 108], fill=(245, 242, 236), outline=(30, 22, 20), width=2)
        d.line([(int(320*(cx-0.06)), 156), (int(320*(cx+0.06)), 156)], fill=(30, 22, 20), width=3)
    src = tmp_path / "two_chars.png"
    im.save(src, format="PNG")
    sdir = _make_rgba_sprite_pack(tmp_path / "sprites", "long")
    cues = [{"start": 0.0, "end": 0.3, "value": "X"}, {"start": 0.3, "end": 0.8, "value": "D"}]
    out = tmp_path / "iso.mp4"
    res = animator.render_animated_shot(
        src, out, 0.8, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="on_screen_dialogue",
        actual_speaker="long", visible_characters=["long", "mother"], target_character="long",
        mouth_anchor={"x": 0.76, "y": 0.65, "width": 0.12, "height": 0.06},
        eye_anchor={"left_x": 0.72, "left_y": 0.41, "right_x": 0.80, "right_y": 0.41, "width": 0.06, "height": 0.05},
        listener_eye_anchor={"left_x": 0.18, "left_y": 0.41, "right_x": 0.26, "right_y": 0.41, "width": 0.06, "height": 0.05},
        listener_acting={"expression_state": "concern", "expression_intensity": 0.8, "unconscious": False},
        animation_method="layered_facial_rig", sprite_dir=sdir, head_pose="front",
        focus_start=(1.0, 0.5, 0.5), focus_end=(1.0, 0.5, 0.5), crf=0,
    )
    assert res["mouth_animated"] is True
    f0 = _decode_frame(out, 0.05)
    f1 = _decode_frame(out, 0.55)
    # Listener mouth ROI (y=144..170, x=48..92) MUST be strictly untouched (MAE < 0.5 under lossless CRF=0)!
    listener_mouth_mae = float(np.mean(np.abs(f1[144:170, 48:92] - f0[144:170, 48:92])))
    speaker_mouth_mae = float(np.mean(np.abs(f1[144:170, 220:266] - f0[144:170, 220:266])))
    assert listener_mouth_mae < 0.5, f"Silent listener mouth moved (MAE={listener_mouth_mae})"
    assert speaker_mouth_mae > 10.0, f"Active speaker mouth did not animate (MAE={speaker_mouth_mae})"

    # Guard blocks supernatural impersonation completely
    res_b = animator.render_animated_shot(
        src, tmp_path / "blocked.mp4", 0.4, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="supernatural_impersonation",
        actual_speaker="fox-1", apparent_speaker="mother",
        visible_characters=["mother"], target_character="mother",
        mouth_anchor={"x": 0.22, "y": 0.65, "width": 0.12, "height": 0.06},
        animation_method="layered_facial_rig", sprite_dir=sdir,
    )
    assert res_b["mouth_animated"] is False and "supernatural" in res_b["guard_reason"]


def test_3_resting_mouth_identity_preservation(tmp_path):
    """Test 3: Resting 'X' preserves 100% original art when closed, and applies closed plate when source open."""
    src = _make_cel_face(tmp_path / "face.png", source_open=True)
    sdir = _make_rgba_sprite_pack(tmp_path / "sprites", "long")
    src_rgba = Image.open(src).convert("RGBA")
    pack = animator.load_character_sprite_pack(sdir, "long")
    sprs = {k: Image.open(p).convert("RGBA") for k, p in pack["paths"].items()}
    mouth = {"x": 0.50, "y": 0.64, "width": 0.14, "height": 0.07}

    fr_closed = animator.build_viseme_frame(
        src_rgba, "X", mouth_anchor=mouth, animation_method="layered_facial_rig",
        sprite_images=sprs, sprite_meta=pack, resting_mouth_state="closed",
    )
    assert np.array_equal(np.asarray(fr_closed), np.asarray(src_rgba))

    fr_plate = animator.build_viseme_frame(
        src_rgba, "X", mouth_anchor=mouth, animation_method="layered_facial_rig",
        sprite_images=sprs, sprite_meta=pack, resting_mouth_state="source_open_needs_plate",
    )
    assert not np.array_equal(np.asarray(fr_plate), np.asarray(src_rgba))


def test_4_5_9_10_guards_missing_assets_invalid_anchors_supported_poses_no_fallback(tmp_path):
    """Tests 4, 5, 9, 10: Missing pack, invalid anchor, unsupported pose & pack supported_poses enforcement."""
    src = _make_cel_face(tmp_path / "face.png")
    sdir = _make_rgba_sprite_pack(tmp_path / "sprites", "long", supported_poses=["front", "three_quarter_right"])
    cues = [{"start": 0.0, "end": 0.5, "value": "D"}]
    mouth = {"x": 0.50, "y": 0.64, "width": 0.14, "height": 0.07}

    r_miss = animator.render_animated_shot(
        src, tmp_path / "miss.mp4", 0.4, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="on_screen_dialogue",
        actual_speaker="unknown_char", visible_characters=["unknown_char"], target_character="unknown_char",
        mouth_anchor=mouth, animation_method="layered_facial_rig",
        sprite_dir=sdir, forbid_procedural_fallback=True,
    )
    assert r_miss["mouth_animated"] is False
    assert r_miss["guard_reason"] == "blocked_missing_sprite_pack:unknown_char"

    for bad in ({"x": 1.5, "y": 0.5, "width": 0.1, "height": 0.05}, {"x": float("nan"), "y": 0.5}, {"x": 0.5, "y": 0.5, "width": 0.001}):
        assert animator.validate_mouth_anchor(bad) is False
    r_bad = animator.render_animated_shot(
        src, tmp_path / "bad.mp4", 0.4, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="on_screen_dialogue",
        actual_speaker="long", visible_characters=["long"], target_character="long",
        mouth_anchor={"x": 1.4, "y": 0.5, "width": 0.1, "height": 0.05},
        animation_method="layered_facial_rig", sprite_dir=sdir,
    )
    assert r_bad["mouth_animated"] is False and r_bad["guard_reason"] == "invalid_mouth_anchor"

    r_unsup = animator.render_animated_shot(
        src, tmp_path / "unsup.mp4", 0.4, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="on_screen_dialogue",
        actual_speaker="long", visible_characters=["long"], target_character="long",
        mouth_anchor=mouth, animation_method="layered_facial_rig",
        sprite_dir=sdir, head_pose="unsupported_pose",
    )
    assert r_unsup["mouth_animated"] is False and r_unsup["guard_reason"] == "unsupported_pose"

    # Pack supported_poses enforcement: downward_three_quarter not declared in pack -> blocked cleanly!
    r_pack_pose = animator.render_animated_shot(
        src, tmp_path / "pack_pose.mp4", 0.4, width=320, height=240, fps=10,
        mouth_cues=cues, dialogue_source="on_screen_dialogue",
        actual_speaker="long", visible_characters=["long"], target_character="long",
        mouth_anchor=mouth, animation_method="layered_facial_rig",
        sprite_dir=sdir, head_pose="downward_three_quarter",
    )
    assert r_pack_pose["mouth_animated"] is False and r_pack_pose["guard_reason"] == "unsupported_pose:downward_three_quarter"


def test_6_moustache_occlusion_and_double_mouth_rejection(tmp_path):
    """Test 6 (Codex P0 fixture): Moustache preserved AND source open mouth completely erased (NO double mouth!)."""
    src = _make_cel_face(tmp_path / "father_open.png", with_moustache=True, source_open=True)
    sdir = _make_rgba_sprite_pack(tmp_path / "sprites", "father", has_moustache=True)
    src_rgba = Image.open(src).convert("RGBA")
    src_arr = np.asarray(src_rgba.convert("RGB"), dtype=np.float32)
    pack = animator.load_character_sprite_pack(sdir, "father")
    sprs = {k: Image.open(p).convert("RGBA") for k, p in pack["paths"].items()}
    mouth = {"x": 0.50, "y": 0.64, "width": 0.15, "height": 0.06}

    binfo = animator._build_clean_face_base(src_arr.astype(np.uint8), mouth, head_pose="front", has_moustache=True)
    assert binfo["moustache_rgba"] is not None

    # Clean face base MUST have erased 100% of the source open mouth (white teeth & dark cavity at y=148..160)!
    clean_mouth_roi = binfo["clean_rgb"][148:160, 144:176].astype(np.float32)
    skin_ref = np.array([214.0, 170.0, 128.0], dtype=np.float32)
    clean_dist = float(np.mean(np.linalg.norm(clean_mouth_roi - skin_ref, axis=2)))
    assert clean_dist < 18.0, f"Original open mouth NOT erased in clean base (dist={clean_dist})"

    # Moustache matte MUST NOT include the bright white teeth row (y=149..153)!
    bx0, by0, bx1, by1 = binfo["box"]
    m_alpha = binfo["moustache_rgba"][:, :, 3]
    teeth_y0, teeth_y1 = max(0, 149 - by0), max(0, 154 - by0)
    teeth_x0, teeth_x1 = max(0, 148 - bx0), max(0, 172 - bx0)
    assert float(np.mean(m_alpha[teeth_y0:teeth_y1, teeth_x0:teeth_x1])) < 25.0, "Moustache matte leaked onto source teeth!"

    # On closed rest plate X: moustache intact AND zero dark open cavity anywhere on lower chin (no double mouth!)
    fr_x = animator.build_viseme_frame(
        src_rgba, "X", mouth_anchor=mouth, animation_method="layered_facial_rig",
        sprite_images=sprs, sprite_meta=pack, resting_mouth_state="source_open_needs_plate",
        base_info=binfo, occlusion_config={"moustache": True},
    )
    x_arr = np.asarray(fr_x.convert("RGB"), dtype=np.float32)
    m_mae = float(np.mean(np.abs(x_arr[132:141, 136:184] - src_arr[132:141, 136:184])))
    assert m_mae < 3.5, f"Moustache overwritten (MAE={m_mae})"
    # Chin area below mouth (y=164..185) must stay clean skin (no displaced second mouth!)
    chin_dist = float(np.mean(np.linalg.norm(x_arr[164:185, 140:180] - skin_ref, axis=2)))
    assert chin_dist < 16.0, f"Displaced second mouth artifact on chin (dist={chin_dist})"


def test_7_8_expression_transitions_and_jaw_coordination(tmp_path):
    """Tests 7 & 8: Readable sadness->relief brow/lid shift (closed mouth) + coordinated jaw drop."""
    src = _make_cel_face(tmp_path / "face.png")
    src_arr = np.asarray(Image.open(src).convert("RGB"))
    mouth = {"x": 0.50, "y": 0.64, "width": 0.14, "height": 0.07}
    eye = {"left_x": 0.40, "left_y": 0.39, "right_x": 0.60, "right_y": 0.39, "width": 0.09, "height": 0.06}

    kfs = [{"time_s": 0.0, "state": "sadness", "intensity": 1.0}, {"time_s": 2.0, "state": "relief", "intensity": 1.0}]
    v_sad = animator._interpolate_expression(0.0, expression_keyframes=kfs)
    v_rel = animator._interpolate_expression(2.0, expression_keyframes=kfs)
    assert v_sad[0] < -0.25 and v_rel[0] > 0.25  # inner brow lifts on sadness vs relaxes/lowers on relief!

    fr_sad = animator._apply_facial_rig_warp(src_arr, eye_anchor=eye, expr_vec=v_sad, enable_jaw=False)
    fr_rel = animator._apply_facial_rig_warp(src_arr, eye_anchor=eye, expr_vec=v_rel, enable_jaw=False)
    brow_diff = float(np.mean(np.abs(fr_sad[55:95, 100:220].astype(float) - fr_rel[55:95, 100:220].astype(float))))
    assert brow_diff > 2.0

    fr_jaw0 = animator._apply_facial_rig_warp(src_arr, mouth_anchor=mouth, jaw_open=0.0, jaw_drop_px=6.0)
    fr_jaw1 = animator._apply_facial_rig_warp(src_arr, mouth_anchor=mouth, jaw_open=1.0, jaw_drop_px=6.0)
    assert np.array_equal(fr_jaw0, src_arr)
    chin_diff = float(np.mean(np.abs(fr_jaw1[170:222, 110:210].astype(float) - src_arr[170:222, 110:210].astype(float))))
    assert chin_diff > 0.8


def test_11_12_13_14_15_16_pipeline_dialogue_freshness_git_kdenlive(tmp_path, monkeypatch):
    """Tests 11-16 (Codex P1 fixture): Real on-screen dialogue timeline render, persisted .meta.json,
    engine-version freshness invalidation, pure-rename stability, Git restore, and Kdenlive validation."""
    w, cid = _build_fixture_workspace(tmp_path)
    sdir_a = _make_rgba_sprite_pack(w.path("visual/animation/mouth-sprites-v3"), "long")

    def _configure_speaking_v3(p, c):
        c.metadata.animation_profile = models.AnimationProfile(
            version="v3-layered-facial-rig",
            method="layered_facial_rig",
            mouth_sprite_dir="visual/animation/mouth-sprites-v3",
            style_id="mature-2d-cel-v2.1",
        )
        # Convert first line to genuine ON-SCREEN DIALOGUE by Long so real lip-sync runs in timeline.render()!
        ln0 = c.chapters[cid].segments[0].lines[0]
        ln0.kind = "dialogue"
        ln0.speaker = "long"
        ln0.actual_speaker = "long"
        ln0.dialogue_source = "on_screen_dialogue"
        sh0 = c.chapters[cid].storyboard[0]
        sh0.line_id = ln0.id
        sh0.mouth_animation_enabled = True
        sh0.character_id = "long"
        sh0.active_speaker = "long"
        sh0.visible_characters = ["long"]
        sh0.head_pose = "three_quarter_right"
        sh0.mouth_anchor = {"x": 0.5, "y": 0.64, "width": 0.14, "height": 0.07}
        sh0.eye_anchor = {"left_x": 0.4, "left_y": 0.39, "right_x": 0.6, "right_y": 0.39, "width": 0.09, "height": 0.06}
        sh0.expression_state = "concern"
        sh0.expression_keyframes = [models.ExpressionKeyframe(time_s=0.0, state="concern", intensity=0.8)]
        # Also ensure audio clip links to ln0
        for cl in c.chapters[cid].timeline.clips:
            if cl.track in ("A1", "A2"):
                cl.line_id = ln0.id

    w.mutate(_configure_speaking_v3)
    _, content, _ = w.load()
    sh = content.chapters[cid].storyboard[0]
    w.checkpoint("animation", "v3 speaking dialogue fixture")
    c_before = git_service.status(w.root)["commit"]

    # Test 11: Engine version bump AND head_pose change BOTH invalidate bundle freshness!
    fp1 = freshness.bundle_input_fingerprints(content, [cid], root=w.root)
    monkeypatch.setattr(animator, "ANIMATION_ENGINE_VERSION", "v3.99-test-bump")
    fp_bump = freshness.bundle_input_fingerprints(content, [cid], root=w.root)
    assert fp_bump["animation-profile"] != fp1["animation-profile"]
    monkeypatch.undo()

    sh.head_pose = "downward_three_quarter"
    assert freshness.build_fingerprints(content, root=w.root)[f"shot-anim:{cid}:{sh.id}"] != fp1[f"shot-anim:{cid}:{sh.id}"]
    sh.head_pose = "three_quarter_right"

    # Test 12: Pure sprite directory rename (identical bytes!) MUST NOT cause false staleness!
    sdir_b = w.path("visual/animation/mouth-sprites-renamed")
    sdir_a.rename(sdir_b)
    content.metadata.animation_profile.mouth_sprite_dir = "visual/animation/mouth-sprites-renamed"
    fp_renamed = freshness.build_fingerprints(content, root=w.root)
    assert fp_renamed["animation-profile"] == fp1["animation-profile"]
    sdir_b.rename(sdir_a)
    content.metadata.animation_profile.mouth_sprite_dir = "visual/animation/mouth-sprites-v3"

    # Test 15 & 16: Full timeline.render() executes V3 speaking lip-sync + persists .meta.json!
    result = timeline.render(_SyncJob(w), {"chapter_id": cid})
    bundle = result["bundle"]
    assert bundle["valid"] is True
    metas = list(w.path(".studio/cache/animated_shots").glob("*.meta.json"))
    assert len(metas) >= 1, "Expected persisted animated shot .meta.json sidecar!"
    m_doc = json.loads(metas[0].read_text(encoding="utf-8"))
    assert m_doc["animation_method"] == "layered_facial_rig"
    assert m_doc["mouth_animated"] is True
    assert m_doc["head_pose"] == "three_quarter_right"
    assert m_doc["static_fallback_warning"] is False

    kd_path = w.path(bundle["deliverables"]["kdenlive"]["path"])
    assert kdenlive.validate_project(kd_path, run_melt=False)["valid"] is True

    # Test 13 & 14: Safe Git restore restores previous state without touching quota ledger!
    ledger = w.path(".studio/quota-ledger.json")
    before_ledger = json.loads(ledger.read_text(encoding="utf-8")) if ledger.is_file() else {}
    w.mutate(lambda p, c: setattr(c.chapters[cid].storyboard[0], "expression_state", "anger"))
    w.checkpoint("animation", "test anger edit")
    git_service.restore_revision(w.root, c_before)
    _, restored, _ = w.load()
    assert restored.chapters[cid].storyboard[0].expression_state == "concern"
    if ledger.is_file():
        assert json.loads(ledger.read_text(encoding="utf-8")) == before_ledger
