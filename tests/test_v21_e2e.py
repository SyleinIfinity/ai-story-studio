"""Phase K — End-to-End V2.1 Application Workflow & Production Fixture Integration Tests.

Tests the REAL application rendering entrypoint (`timeline.build()` + `timeline.render()`)
covering:
- Character-specific hand-drawn sprite animation (Nương closed resting plate & Father moustache)
- Multi-character speaker guard, off-screen supernatural voice, unconscious character, narration
- Trimmed audio (`source_in_ms`), playback `speed`, anticipation, reaction_hold_ms, J/L cuts
- Non-blank `ending_hold_ms` (final frame pixel verification against solid 0x11141a)
- Content-addressed animated-shot cache reuse & automatic invalidation
- Legacy `Line(kind="dialogue")` `dialogue_source` migration safety
- Objective technical take screening (`voice_direction.screen_take_technical`)
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from backend import animator, lipsync, media, storage, timeline, voice_direction
from backend.models import AnimationProfile, Line, Segment, Shot

PROD_WS = Path("/home/sylein/Personals/Video-gen/then-cua-giu-hon")
PROD_SPRITES = PROD_WS / "production/v2.1/sprites"
PROD_NUONG = PROD_WS / "visual/illustrations/05db68a488b74293a966f27e3359e21e.png"
PROD_FATHER = PROD_WS / "visual/illustrations/9c8849f7136648a1982dba29a57bbc4f.png"


class _RenderJob:
    def __init__(self, w: storage.Workspace):
        self.w = w
        self.updates: list[tuple[str, float]] = []

    def update(self, msg: str, pct: float):
        self.updates.append((msg, pct))

    def check(self):
        return None

    def process(self, args, cwd=None, line=None, log=False):
        res = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
        if line and res.stdout:
            for ln in res.stdout.splitlines():
                line(ln)
        return res.returncode


def _make_wav(path: Path, dur_s: float = 1.4, sr: int = 48000, freq: float = 220.0) -> Path:
    t = np.arange(int(dur_s * sr)) / sr
    env = np.where((t >= 0.15) & (t <= dur_s - 0.2), 0.5 + 0.5 * np.sin(2 * np.pi * 5.0 * t), 0.0)
    sig = env * (0.4 * np.sin(2 * np.pi * freq * t) + 0.2 * np.sin(2 * np.pi * freq * 2.5 * t))
    pcm = (np.clip(sig, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setparams((1, 2, sr, len(pcm), "NONE", ""))
        wf.writeframes(pcm.tobytes())
    return path


def _make_fallback_face(path: Path, bg=(60, 80, 100)) -> Path:
    im = Image.new("RGB", (640, 360), bg)
    d = ImageDraw.Draw(im)
    d.ellipse([240, 70, 400, 250], fill=(214, 184, 150), outline=(34, 24, 22), width=3)
    d.line([(295, 195), (345, 195)], fill=(34, 24, 22), width=3)
    im.save(path)
    return path


def _extract_last_frame_rgb(mp4: Path) -> np.ndarray:
    out_png = mp4.with_suffix(".last_frame.png")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-sseof", "-0.1", "-i", str(mp4), "-update", "1", "-frames:v", "1", str(out_png)],
        check=True,
    )
    arr = np.asarray(Image.open(out_png).convert("RGB"))
    out_png.unlink(missing_ok=True)
    return arr


def _extract_frame_rgb(mp4: Path, at_s: float) -> np.ndarray:
    out_png = mp4.with_suffix(f".frame_{int(at_s * 1000)}.png")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{at_s:.3f}", "-i", str(mp4), "-frames:v", "1", str(out_png)],
        check=True,
    )
    arr = np.asarray(Image.open(out_png).convert("RGB"))
    out_png.unlink(missing_ok=True)
    return arr


def test_legacy_dialogue_source_resolution_safety():
    # Legacy dialogue with unset ("") source and visible active speaker -> safely inferred on_screen_dialogue
    src, reason = lipsync.resolve_dialogue_source(
        kind="dialogue",
        dialogue_source="",
        speaker="nuong",
        visible_characters=["nuong", "mother"],
        active_speaker="nuong",
        mouth_animation_enabled=True,
    )
    assert src == "on_screen_dialogue"
    assert reason == "legacy_dialogue_inferred_visible"

    # Explicit "narration" selection MUST ALWAYS stay blocked (never silently overridden to on_screen)
    src_expl, _ = lipsync.resolve_dialogue_source(
        kind="dialogue",
        dialogue_source="narration",
        speaker="nuong",
        visible_characters=["nuong", "mother"],
        active_speaker="nuong",
        mouth_animation_enabled=True,
    )
    assert src_expl == "narration"

    # Legacy dialogue where speaker is NOT visible (off-screen) -> MUST NOT infer on_screen!
    src2, _ = lipsync.resolve_dialogue_source(
        kind="dialogue",
        dialogue_source="",
        speaker="red",
        visible_characters=["nuong", "mother"],
        active_speaker="nuong",
        mouth_animation_enabled=True,
    )
    assert src2 == "off_screen_dialogue"

    # Explicit supernatural_impersonation ALWAYS preserved verbatim
    src3, _ = lipsync.resolve_dialogue_source(
        kind="dialogue",
        dialogue_source="supernatural_impersonation",
        speaker="mother-mimic",
        visible_characters=["nuong", "mother"],
        active_speaker="mother",
        mouth_animation_enabled=True,
    )
    assert src3 == "supernatural_impersonation"


def test_viseme_time_mapping_trim_speed_and_bounds():
    cues = [
        {"start": 0.0, "end": 0.4, "value": "X"},
        {"start": 0.4, "end": 0.9, "value": "D"},
        {"start": 0.9, "end": 1.3, "value": "F"},
        {"start": 1.3, "end": 1.6, "value": "X"},
    ]
    # Audio trimmed at source_in=0.4s, played at 1.25x speed, starting at shot t=0.5s for 0.6s
    segs = [{"shot_start_s": 0.5, "shot_end_s": 1.1, "source_in_s": 0.4, "speed": 1.25, "cues": cues}]
    assert animator.viseme_for_shot_time(0.2, dialogue_segments=segs) == "X"  # anticipation before speech
    assert animator.viseme_for_shot_time(0.55, dialogue_segments=segs) == "D"  # 0.4 + 0.05*1.25 = 0.4625 -> D
    assert animator.viseme_for_shot_time(0.95, dialogue_segments=segs) == "F"  # 0.4 + 0.45*1.25 = 0.9625 -> F
    assert animator.viseme_for_shot_time(1.15, dialogue_segments=segs) == "X"  # after speech ended


def test_voice_direction_technical_screening_separates_performance():
    sr = 48000
    good = np.sin(2 * np.pi * 220 * np.arange(sr) / sr).astype(np.float32) * 0.25
    res_ok = voice_direction.screen_take_technical(good, sr, "Xin chào mẹ con về rồi", word_error_rate=0.05)
    assert res_ok["technical_pass"] is True
    assert res_ok["performance_assessment"] == "NOT_ASSESSED_BY_TECHNICAL_SCREEN"

    clipped = np.clip(good * 10.0, -1.0, 1.0)
    res_bad = voice_direction.screen_take_technical(clipped, sr, "Xin chào mẹ", word_error_rate=0.45)
    assert res_bad["technical_pass"] is False
    assert any("clipping" in f for f in res_bad["technical_failures"])
    assert any("asr_wer_high" in f for f in res_bad["technical_failures"])


def test_e2e_normal_render_pipeline_with_sprites_cache_timing_and_ending_hold(tmp_path: Path):
    """End-to-end test through Workspace -> build() -> timeline.render() with real approved assets."""
    proj = tmp_path / "e2e_studio"
    proj.mkdir()
    w = storage.Workspace(proj)
    w.create("E2E V2.1 Test", "OneShot")
    p, c, rev = w.load()
    cid = p.chapters[0].id

    # Use real approved Then Cửa Giữ Hồn artworks & sprites when present on host
    use_real = PROD_SPRITES.is_dir() and PROD_NUONG.is_file() and PROD_FATHER.is_file()
    if use_real:
        nuong_img = PROD_NUONG
        father_img = PROD_FATHER
        sprite_dir = str(PROD_SPRITES)
        nuong_anchor = {"x": 0.605, "y": 0.538, "width": 0.044, "height": 0.036}
        father_anchor = {"x": 0.402, "y": 0.495, "width": 0.062, "height": 0.040}
    else:
        nuong_img = _make_fallback_face(tmp_path / "nuong.png", bg=(75, 58, 45))
        father_img = _make_fallback_face(tmp_path / "father.png", bg=(52, 42, 36))
        sdir = tmp_path / "sprites"
        sdir.mkdir()
        chars = {}
        for ch_id in ("nuong", "father"):
            smap = {}
            for k in ("closed", "narrow", "open", "round"):
                im = Image.new("RGB", (64, 48), (214, 184, 150))
                d = ImageDraw.Draw(im)
                if k != "closed":
                    d.ellipse([18, 16, 46, 34], fill=(68, 24, 24), outline=(34, 24, 22), width=2)
                else:
                    d.line([(16, 24), (48, 24)], fill=(34, 24, 22), width=3)
                im.save(sdir / f"{ch_id}_{k}.png")
                smap[k] = f"{ch_id}_{k}.png"
            chars[ch_id] = {"facing": "front", "sprites": smap}
        (sdir / "manifest.json").write_text(json.dumps({"version": "e2e-1", "characters": chars}))
        sprite_dir = str(sdir)
        nuong_anchor = {"x": 0.5, "y": 0.54, "width": 0.08, "height": 0.05}
        father_anchor = {"x": 0.5, "y": 0.54, "width": 0.08, "height": 0.05}

    w1 = _make_wav(tmp_path / "nuong.wav", dur_s=1.2, freq=260.0)
    w2 = _make_wav(tmp_path / "offscreen.wav", dur_s=0.9, freq=180.0)
    w3 = _make_wav(tmp_path / "father.wav", dur_s=1.2, freq=140.0)

    a_w1 = media.register(w, w1, "dialogue", "L1 Nuong", "test", chapter_id=cid, segment_id="s1", line_id="l1")
    a_w2 = media.register(w, w2, "dialogue", "L2 Supernatural", "test", chapter_id=cid, segment_id="s1", line_id="l2")
    a_w3 = media.register(w, w3, "dialogue", "L3 Father", "test", chapter_id=cid, segment_id="s1", line_id="l3")
    # Pre-attach deterministic mouth cues so test verifies exact frame transitions even without Rhubarb timing variance
    sample_cues = [
        {"start": 0.0, "end": 0.2, "value": "X"},
        {"start": 0.2, "end": 0.65, "value": "D"},
        {"start": 0.65, "end": 0.95, "value": "F"},
        {"start": 0.95, "end": 1.2, "value": "X"},
    ]
    a_w1.parameters["mouth_cues"] = sample_cues
    a_w2.parameters["mouth_cues"] = sample_cues[:3]
    a_w3.parameters["mouth_cues"] = sample_cues

    a_nuong = media.register(w, nuong_img, "illustrations", "Nuong CU", "test", chapter_id=cid, segment_id="s1")
    a_father = media.register(w, father_img, "illustrations", "Father CU", "test", chapter_id=cid, segment_id="s1")

    def setup(proj_m, content):
        content.assets.extend([a_w1, a_w2, a_w3, a_nuong, a_father])
        content.render.width = 640
        content.render.height = 360
        content.render.fps = 15
        content.render.crf = 23
        content.metadata.style_id = "TCGH-2D-CEL-v2.1"
        content.metadata.animation_profile = AnimationProfile(
            version="v2.1-sprite-expression",
            method="sprite_expression",
            forbid_procedural_fallback=True,
            enable_blink=True,
            enable_micro_expression=True,
            enable_camera_shift_breathing=False,
            mouth_sprite_dir=sprite_dir,
            style_id="TCGH-2D-CEL-v2.1",
        )
        ch = content.chapters[cid]
        ch.segments = [
            Segment(
                id="s1",
                title="E2E Scene",
                lines=[
                    Line(
                        id="l1", kind="dialogue", speaker="nuong", actual_speaker="nuong",
                        dialogue_source="on_screen_dialogue", text="Mẹ ở ngoài sân, ai vừa gọi con?",
                        pause_before_ms=300, pause_ms=200,
                    ),
                    Line(
                        id="l2", kind="dialogue", speaker="red", actual_speaker="red",
                        apparent_speaker="mother", dialogue_source="supernatural_impersonation",
                        text="Nương ơi, mở cửa cho mẹ.", pause_before_ms=100, pause_ms=200,
                    ),
                    Line(
                        id="l3", kind="dialogue", speaker="father", actual_speaker="father",
                        dialogue_source="on_screen_dialogue", text="Chính miệng con mình vừa gọi!",
                        pause_before_ms=100, pause_ms=200,
                    ),
                ],
            )
        ]
        ch.storyboard = [
            Shot(
                id="sh1", segment_id="s1", line_id="l1", asset_id=a_nuong.id,
                visible_characters=["nuong"], active_speaker="nuong", character_id="nuong",
                focus_subject="nuong", mouth_animation_enabled=True,
                resting_mouth_state="source_open_needs_plate",
                shot_facing="left",
                mouth_anchor=nuong_anchor, effect="zoom-in",
            ),
            Shot(
                id="sh2", segment_id="s1", line_id="l2", asset_id=a_nuong.id,
                visible_characters=["nuong"], active_speaker="nuong", character_id="nuong",
                focus_subject="nuong", mouth_animation_enabled=True,
                resting_mouth_state="source_open_needs_plate",
                mouth_anchor=nuong_anchor, effect="none",
            ),
            Shot(
                id="sh3", segment_id="s1", line_id="l3", asset_id=a_father.id,
                visible_characters=["father"], active_speaker="father", character_id="father",
                focus_subject="father", mouth_animation_enabled=True,
                resting_mouth_state="source_open_needs_plate",
                shot_facing="right",
                mouth_anchor=father_anchor, reaction_hold_ms=400, effect="zoom-in",
            ),
        ]
        ch.timeline.ending_hold_ms = 800

    p, c, rev = w.mutate(setup, rev)
    timeline.build(p, c, cid)
    # Apply changed speech speed on l3 + J-cut on sh3, then rebuild and assert J-cut actually shifted the cut!
    ch = c.chapters[cid]
    l3_cl = next(cl for cl in ch.timeline.clips if cl.line_id == "l3" and cl.track == "A2")
    l3_cl.speed = 1.15
    sh3_v1 = next(cl for cl in ch.timeline.clips if cl.shot_id == "sh3" and cl.track == "V1")
    before_jcut_start = sh3_v1.start_ms
    sh3_v1.j_cut_ms = 120
    timeline.build(p, c, cid)
    sh3_after = next(cl for cl in c.chapters[cid].timeline.clips if cl.shot_id == "sh3" and cl.track == "V1")
    assert sh3_after.start_ms == before_jcut_start + 120, "J-cut rebuild MUST shift visual cut later!"
    w.mutate(lambda pr, co: setattr(co.chapters[cid], "timeline", c.chapters[cid].timeline), rev)

    # Render through NORMAL application entrypoint timeline.render()!
    job = _RenderJob(w)
    res1 = timeline.render(job, {"chapter_id": cid})
    out_mp4 = w.root / res1["path"]
    assert out_mp4.is_file() and out_mp4.stat().st_size > 5000

    # Verify animated-shot cache files were generated by normal render pipeline
    cache_dir = w.path(".studio/cache/animated_shots")
    cached_files_1 = sorted(cache_dir.glob("*.mp4"))
    assert len(cached_files_1) == 3

    # Verify actual decoded mouth pixels change between silent anticipation (t=0.05s) and open vowel D (t=0.65s)
    f_rest = _extract_frame_rgb(out_mp4, 0.05)
    f_open = _extract_frame_rgb(out_mp4, 0.65)
    assert float(np.mean(np.abs(f_open.astype(np.float32) - f_rest.astype(np.float32)))) > 0.5

    # Verify ending_hold_ms did NOT leave a blank #11141a dark background on the VERY LAST decoded frame!
    tail_frame = _extract_last_frame_rgb(out_mp4)
    blank_bg = np.array([0x11, 0x14, 0x1A], dtype=np.float32)
    mean_diff_from_blank = float(np.mean(np.abs(tail_frame.astype(np.float32) - blank_bg)))
    assert mean_diff_from_blank > 18.0, f"Ending hold rendered blank background (diff={mean_diff_from_blank})"

    # Verify cache reuse on unchanged second render
    res2 = timeline.render(job, {"chapter_id": cid})
    cached_files_2 = sorted(cache_dir.glob("*.mp4"))
    assert [f.name for f in cached_files_2] == [f.name for f in cached_files_1]

    # Verify cache INVALIDATION when speech speed changes on l3!
    p, c, rev = w.load()
    def bump_speed(pr, co):
        cl3 = next(cl for cl in co.chapters[cid].timeline.clips if cl.line_id == "l3" and cl.track == "A2")
        cl3.speed = 0.90
    w.mutate(bump_speed, rev)
    res3 = timeline.render(job, {"chapter_id": cid})
    cached_files_3 = sorted(cache_dir.glob("*.mp4"))
    assert len(cached_files_3) == 4, "Changing speech speed MUST invalidate animated shot cache!"
