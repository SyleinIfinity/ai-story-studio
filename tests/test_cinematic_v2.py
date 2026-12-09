"""Regression tests for Cinematic Production Upgrade V2 capabilities:
- Operational headless skill excerpt prioritization (backend.skills)
- Rhubarb Lip Sync phonetic analysis, caching & active-speaker guards (backend.lipsync)
- Limited 2D character animation & active speaker focus compositor (backend.animator)
- Cinematic timeline timing, stereo spatial panning & acoustic perspective (backend.timeline)
- Balanced 2-line captions & CPS accessibility audit (backend.captions)
"""
from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from backend import animator, captions, lipsync, media, skills, storage, timeline
from backend.models import Clip, Line, Segment, Shot, Timeline


def _make_speech_wav(path: Path, dur_s: float = 1.2, sr: int = 48000) -> Path:
    t = np.arange(int(dur_s * sr)) / sr
    # Modulated vowel-like tone burst with pause at start/end so Rhubarb detects X -> open -> X
    env = np.where((t >= 0.2) & (t <= 0.95), 0.5 + 0.5 * np.sin(2 * np.pi * 4.5 * t), 0.0)
    sig = env * (0.45 * np.sin(2 * np.pi * 220 * t) + 0.25 * np.sin(2 * np.pi * 660 * t))
    pcm = (np.clip(sig, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setparams((1, 2, sr, len(pcm), "NONE", ""))
        wf.writeframes(pcm.tobytes())
    return path


def _make_character_frame(path: Path) -> Path:
    im = Image.new("RGB", (640, 360), (36, 49, 61))
    d = ImageDraw.Draw(im)
    # Two characters: left (speaker) and right (listener)
    d.ellipse([150, 90, 260, 220], fill=(214, 184, 150), outline=(34, 24, 22), width=3)
    d.line([(185, 185), (225, 185)], fill=(34, 24, 22), width=3)
    d.ellipse([390, 90, 500, 220], fill=(208, 178, 146), outline=(34, 24, 22), width=3)
    im.save(path)
    return path


def test_skills_excerpt_prioritizes_operational_rules():
    body = (
        "# Sample Skill\n\n"
        "Long introductory background prose " + ("context " * 180) + "\n\n"
        "## QA Checklist\n"
        "- Never animate narration.\n"
        "- Preserve Vietnamese lexical tones.\n"
    )
    excerpt = skills.extract_excerpt(body, max_chars=450)
    assert "QA Checklist" in excerpt
    assert "Preserve Vietnamese lexical tones" in excerpt
    assert len(excerpt) <= 450


def test_lipsync_active_speaker_guards():
    # Narration MUST NEVER animate any character
    ok, reason = lipsync.should_animate_mouth("narration", "narrator", "narrator", ["nuong"], "nuong")
    assert not ok and "blocked_by_source" in reason

    # Off-screen supernatural impersonation (s01-l02 mother-mimic while real mother is outside) MUST NEVER animate mother
    ok, reason = lipsync.should_animate_mouth("supernatural_impersonation", "red", "mother", ["nuong", "mother"], "mother")
    assert not ok and "blocked_by_source" in reason

    # Off-screen dialogue (e.g. s08-l10 Red Fox behind bolt) MUST NEVER animate humans
    ok, reason = lipsync.should_animate_mouth("off_screen_dialogue", "red", "red", ["long", "mother"], "long")
    assert not ok

    # Visible on-screen speaker: ONLY the true speaker allowed, NEVER the listener
    ok_spk, _ = lipsync.should_animate_mouth("on_screen_dialogue", "mother", "mother", ["mother", "father"], "mother")
    ok_lst, _ = lipsync.should_animate_mouth("on_screen_dialogue", "mother", "mother", ["mother", "father"], "father")
    assert ok_spk and not ok_lst

    # Visible illusory performance (s08-l02 illusory Nương): allowed ONLY for apparent_speaker
    ok_ill, _ = lipsync.should_animate_mouth("illusory_visual_performance", "red", "nuong", ["nuong", "father"], "nuong")
    ok_ill_other, _ = lipsync.should_animate_mouth("illusory_visual_performance", "red", "nuong", ["nuong", "father"], "father")
    assert ok_ill and not ok_ill_other


def test_lipsync_rhubarb_analysis_and_caching(tmp_path: Path):
    st = lipsync.status()
    if not st["installed"]:
        pytest.skip("Rhubarb binary not installed on this host")
    wav = _make_speech_wav(tmp_path / "line.wav")
    cache_dir = tmp_path / "cache"
    r1 = lipsync.analyze_wav(wav, cache_dir=cache_dir, recognizer="phonetic", character_id="mother")
    assert not r1["cached"]
    assert r1["cue_count"] >= 2
    assert all(c["value"] in lipsync.VALID_VISEMES for c in r1["mouthCues"])

    r2 = lipsync.analyze_wav(wav, cache_dir=cache_dir, recognizer="phonetic", character_id="mother")
    assert r2["cached"]
    assert r2["wav_sha256"] == r1["wav_sha256"]

    # Mutating the speech take MUST invalidate the cache automatically
    _make_speech_wav(wav, dur_s=1.6)
    r3 = lipsync.analyze_wav(wav, cache_dir=cache_dir, recognizer="phonetic", character_id="mother")
    assert not r3["cached"]
    assert r3["wav_sha256"] != r1["wav_sha256"]


def _make_sprite_pack(tmp_path: Path, char_id: str = "mother") -> Path:
    sdir = tmp_path / "sprites"
    sdir.mkdir(exist_ok=True)
    sprites = {}
    for key, col in [("closed", (190, 140, 120)), ("narrow", (120, 60, 58)), ("open", (70, 26, 26)), ("round", (95, 42, 42))]:
        im = Image.new("RGB", (64, 48), (214, 184, 150))
        d = ImageDraw.Draw(im)
        if key == "closed":
            d.line([(16, 24), (48, 24)], fill=(34, 24, 22), width=3)
        elif key == "narrow":
            d.rectangle([18, 20, 46, 28], fill=col, outline=(34, 24, 22), width=2)
        elif key == "open":
            d.ellipse([16, 14, 48, 36], fill=col, outline=(34, 24, 22), width=2)
        else:
            d.ellipse([22, 16, 42, 34], fill=col, outline=(34, 24, 22), width=2)
        fn = f"{char_id}_{key}.png"
        im.save(sdir / fn)
        sprites[key] = fn
    import json
    (sdir / "manifest.json").write_text(
        json.dumps({"version": "test-sprites-1", "characters": {char_id: {"facing": "front", "sprites": sprites}}}),
        encoding="utf-8",
    )
    return sdir


def test_animator_renders_mouth_and_blocks_narration(tmp_path: Path):
    img = _make_character_frame(tmp_path / "frame.png")
    sdir = _make_sprite_pack(tmp_path, "mother")
    cues = [
        {"start": 0.0, "end": 0.15, "value": "X"},
        {"start": 0.15, "end": 0.45, "value": "D"},
        {"start": 0.45, "end": 0.70, "value": "F"},
        {"start": 0.70, "end": 1.0, "value": "X"},
    ]
    anchor = {"x": 0.32, "y": 0.51, "width": 0.06, "height": 0.04}
    eye_anchor = {"left_x": 0.29, "left_y": 0.40, "right_x": 0.35, "right_y": 0.40, "width": 0.025, "height": 0.015}

    # Canonical V2.1 mode with character sprite pack succeeds
    out_ok = tmp_path / "speaker.mp4"
    res = animator.render_animated_shot(
        img,
        out_ok,
        duration_s=0.9,
        width=640,
        height=360,
        fps=15,
        mouth_cues=cues,
        dialogue_source="on_screen_dialogue",
        actual_speaker="mother",
        apparent_speaker="mother",
        visible_characters=["mother", "father"],
        target_character="mother",
        mouth_anchor=anchor,
        eye_anchor=eye_anchor,
        animation_method="sprite_expression",
        sprite_dir=sdir,
        forbid_procedural_fallback=True,
        focus_start=(1.0, 0.35, 0.45),
        focus_end=(1.10, 0.35, 0.45),
        focus_lighting_strength=0.22,
    )
    assert res["mouth_animated"] is True
    assert res["animation_method"] == "sprite_expression"
    assert res["camera_shift_breathing"] is False
    assert "D" in res["visemes_used"] and "F" in res["visemes_used"]
    assert out_ok.is_file() and out_ok.stat().st_size > 1000

    # Missing sprite pack with forbid_procedural_fallback=True MUST NOT silently fall back to geometric ovals
    out_block = tmp_path / "blocked_fallback.mp4"
    res_b = animator.render_animated_shot(
        img,
        out_block,
        duration_s=0.4,
        width=640,
        height=360,
        fps=15,
        mouth_cues=cues,
        dialogue_source="on_screen_dialogue",
        actual_speaker="mother",
        apparent_speaker="mother",
        visible_characters=["mother"],
        target_character="mother",
        mouth_anchor=anchor,
        animation_method="sprite_expression",
        sprite_dir=None,
        forbid_procedural_fallback=True,
    )
    assert res_b["mouth_animated"] is False
    assert "blocked_missing_sprite_pack" in res_b["guard_reason"]

    # Narration MUST block mouth animation even if cues + anchor + sprite_dir are provided
    out_narr = tmp_path / "narr.mp4"
    res_n = animator.render_animated_shot(
        img,
        out_narr,
        duration_s=0.5,
        width=640,
        height=360,
        fps=15,
        mouth_cues=cues,
        dialogue_source="narration",
        actual_speaker="narrator",
        apparent_speaker="narrator",
        visible_characters=["mother"],
        target_character="mother",
        mouth_anchor=anchor,
        sprite_dir=sdir,
    )
    assert res_n["mouth_animated"] is False
    assert res_n["visemes_used"] == ["X"]


def test_timeline_spatial_pan_perspective_and_ending_hold(tmp_path: Path):
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    w = storage.Workspace(proj_dir)
    w.create("Spatial Test", "OneShot")
    p, c, rev = w.load()
    cid = p.chapters[0].id
    wav_path = _make_speech_wav(tmp_path / "voice.wav", dur_s=1.0)
    img_path = _make_character_frame(tmp_path / "pic.png")

    a_wav = media.register(w, wav_path, "dialogue", "L1", "test", chapter_id=cid, segment_id="s1", line_id="l1")
    a_img = media.register(w, img_path, "illustrations", "P1", "test", chapter_id=cid, segment_id="s1")

    def setup(proj, content):
        content.assets.extend([a_wav, a_img])
        ch = content.chapters[cid]
        ch.segments = [Segment(id="s1", title="S1", lines=[Line(id="l1", kind="dialogue", speaker="mother", text="Xin chào.", pause_before_ms=400, pause_ms=200)])]
        ch.storyboard = [Shot(id="sh1", segment_id="s1", line_id="l1", asset_id=a_img.id, active_speaker="mother", focus_subject="mother")]
        ch.timeline.ending_hold_ms = 1200

    p, c, rev = w.mutate(setup, rev)
    timeline.build(p, c, cid)
    ch = c.chapters[cid]
    speech_clip = next(cl for cl in ch.timeline.clips if cl.line_id == "l1" and cl.track == "A2")
    assert speech_clip.start_ms == 400
    speech_clip.pan = -0.55
    speech_clip.perspective = "bolt_resonance"
    args, total = timeline.compile_render(w, c, {"chapter_id": cid, "mix": True}, tmp_path)
    fc = args[args.index("-filter_complex") + 1]
    assert "pan=stereo|" in fc
    assert "aecho=0.85:0.7:28:0.16" in fc
    assert total >= 2600  # 400 pre + ~1000 speech + 200 pause + 1200 ending hold


def test_captions_balance_prevents_orphan_and_audits_cps():
    wrapped = captions.balance_two_lines("Nhưng rõ ràng tôi vừa thấy miệng con mình nói thật to rõ ràng nhé!", max_line=42)
    lines = wrapped.splitlines()
    assert len(lines) == 2
    assert len(lines[1].split()) >= 2  # No orphan single-word second line

    fast_clip = Clip(track="V4", line_id="s08-l07", start_ms=0, duration_ms=1500, text="Nhưng rõ ràng tôi vừa thấy miệng con mình nói!")
    ok_clip = Clip(track="V4", line_id="s08-l08", start_ms=1600, duration_ms=3000, text="Tôi cũng nghe!\nÔng nhìn tay tôi đây này.")
    rep = captions.audit_cues([fast_clip, ok_clip], target_cps=17.0, max_cps=20.0)
    assert rep["over_max_count"] == 1
    assert rep["over_max"][0]["line_id"] == "s08-l07"
    assert rep["orphan_line_count"] == 0
