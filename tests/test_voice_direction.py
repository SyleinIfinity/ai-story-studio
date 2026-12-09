"""Focused regression tests for the reusable Voice Direction Engine."""

from pathlib import Path
from types import SimpleNamespace

import numpy as np

from backend import media, voice_direction
from backend.models import Line, PhraseDirection, Segment, Voice, VoiceDirection
from backend.storage import Workspace


def _tone(seconds: float, sr: int = 48_000, amp: float = 0.2, freq: float = 220.0) -> np.ndarray:
    t = np.arange(int(seconds * sr), dtype=np.float32) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_capability_matrix_reports_unsupported_controls_honestly():
    vn = voice_direction.provider_capabilities("vieneu")
    assert "inline_nonverbal_cues" in vn["supported"]
    assert "temperature" in vn["supported"]
    assert "freeform_acting_instructions" in vn["unsupported"]
    assert "pitch_shift" in vn["unsupported"]
    assert vn["supported_cues"] == ["cười", "thở dài", "hắng giọng"]

    gm = voice_direction.provider_capabilities("free-tts")
    assert "freeform_acting_instructions" in gm["supported"]
    assert "inline_nonverbal_cues" in gm["unsupported"]

    pp = voice_direction.provider_capabilities("piper")
    assert "emotion_and_intensity" in pp["unsupported"]


def test_acting_instructions_and_unsupported_tags_are_never_spoken():
    # For VieNeu: verified cues survive; unsupported [thì thầm] / [sợ hãi] are stripped
    text_vn, dropped_vn = voice_direction.sanitize_spoken_text(
        "[thì thầm] [thở dài] Nương ơi, [sợ hãi] đừng mở cửa.", allow_vieneu_cues=True
    )
    assert text_vn == "[thở dài] Nương ơi, đừng mở cửa."
    assert dropped_vn == ["[thì thầm]", "[sợ hãi]"]

    # For Piper/local/free-tts: ALL bracketed tags are stripped from spoken text
    text_other, dropped_other = voice_direction.sanitize_spoken_text(
        "[thở dài] Nương ơi, [cười] đừng mở cửa.", allow_vieneu_cues=False
    )
    assert text_other == "Nương ơi, đừng mở cửa."
    assert dropped_other == ["[thở dài]", "[cười]"]


def test_compile_plan_separates_script_from_direction_and_flags_unsupported():
    direction = VoiceDirection(
        emotion="hoảng hốt",
        intensity=0.9,
        narrative_purpose="cao trào nhận ra ảo ảnh",
        delivery="gấp gáp, hụt hơi nhẹ nhưng không hét",
        emphasis=["miệng con mình nói"],
        cue="thở dài",
        speaking_rate=1.04,
        takes=3,
    )
    plan_vn = voice_direction.compile_plan(
        line_text="Nhưng rõ ràng tôi vừa nhìn thấy miệng con mình nói!",
        direction=direction,
        provider="vieneu",
    )
    assert plan_vn["canonical_text"] == "Nhưng rõ ràng tôi vừa nhìn thấy miệng con mình nói!"
    assert "gấp gáp" not in plan_vn["phrases"][0]["synth_input"]
    assert plan_vn["phrases"][0]["synth_input"].startswith("[thở dài] ")
    assert 0.84 <= plan_vn["phrases"][0]["sampling"]["temperature"] <= 0.90
    unsupported_keys = {u["control"] for u in plan_vn["unsupported_controls"]}
    assert "freeform_acting_instructions" in unsupported_keys
    assert "native_emphasis_tags" in unsupported_keys

    # Same direction compiled for Gemini TTS uses natural-language prompt without VieNeu bracket tag
    plan_gm = voice_direction.compile_plan(
        line_text="Nhưng rõ ràng tôi vừa nhìn thấy miệng con mình nói!",
        direction=direction,
        provider="free-tts",
    )
    assert "[thở dài]" not in plan_gm["phrases"][0]["synth_input"]
    assert "gấp gáp" in plan_gm["phrases"][0]["synth_input"]
    assert plan_gm["phrases"][0]["synth_input"].endswith(
        "Nhưng rõ ràng tôi vừa nhìn thấy miệng con mình nói!"
    )
    assert any(u["control"] == "inline_nonverbal_cues" for u in plan_gm["unsupported_controls"])


def test_tone_safe_filters_never_pitch_shift_vietnamese():
    filters = voice_direction.build_tone_safe_filters(
        speaking_rate=0.94, gain_db=-1.2, timbre="dark_presence"
    )
    joined = ",".join(filters)
    assert "atempo=0.9400" in joined
    assert "volume=-1.20dB" in joined
    assert "asetrate" not in joined
    assert "rubberband" not in joined


def test_measured_silence_stitching_avoids_double_counting_pauses():
    sr = 48_000
    # Phrase 1 ends with 200ms natural silence; phrase 2 starts with 100ms natural silence
    p1 = np.concatenate([_tone(0.3, sr), np.zeros(int(0.2 * sr), dtype=np.float32)])
    p2 = np.concatenate([np.zeros(int(0.1 * sr), dtype=np.float32), _tone(0.3, sr)])
    stitched, info = voice_direction.stitch_phrases([(p1, 0, 400), (p2, 0, 150)], sr)
    # Existing edge silence is ~300ms; target is 400ms -> should insert ~100ms, NOT 400ms!
    gap = info["measured_pauses_ms"][0]
    assert 270 <= gap["existing_edge_ms"] <= 330
    assert 70 <= gap["inserted_ms"] <= 130
    assert stitched.size > p1.size + p2.size


def test_backward_compatibility_and_preview_preserves_existing_audio(tmp_path):
    w = Workspace(tmp_path / "proj")
    w.root.mkdir()
    w.create("Kiểm thử giọng", "OneShot")
    cid = w.load()[0].chapters[0].id

    def setup(p, c):
        c.voices["narrator"] = Voice(vieneu_voice="Thiền Tâm Đức", name="Kore", speed=1.0)
        c.chapters[cid].segments = [
            Segment(
                id="s01",
                title="Mở đầu",
                lines=[
                    Line(id="l01", kind="narration", speaker="narrator", text="Trong buồng chỉ có một người.", pause_ms=200),
                    Line(id="l02", kind="narration", speaker="narrator", text="Hai cái nhấn.", pause_ms=250),
                ],
            )
        ]

    w.mutate(setup)
    _, c_before, _ = w.load()
    # Line without direction keeps identical dependency fingerprint to legacy schema
    deps_legacy = media.dependencies(c_before)

    # Previewing a directed multi-take sample must NOT mutate canonical line text or existing dependencies
    calls = []

    class FakeWorker:
        info = {"voices": {"Thiền Tâm Đức": "Nam · Bắc · kể chuyện"}, "version": "3.8.7", "backbone": "b", "codec": "c"}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def speak(self, path, text, voice, **opts):
            calls.append((text, voice, opts))
            wav = _tone(0.6, 48_000, amp=0.18 + 0.02 * len(calls))
            voice_direction.write_wav(Path(path), wav, 48_000)
            return {"voice": voice, "generation_s": 0.1}

    orig_worker = media.vieneu.Worker
    media.vieneu.Worker = lambda job: FakeWorker()
    try:
        job = SimpleNamespace(w=w, check=lambda: None, update=lambda *a, **kw: None)
        res = media.voice_sample(
            job,
            {
                "chapter_id": cid,
                "line_id": "l02",
                "provider": "vieneu",
                "takes": 2,
                "direction": {
                    "emotion": "lặng, hồi hộp",
                    "intensity": 0.8,
                    "delivery": "ngắt chậm, không vội",
                    "cue": "thở dài",
                    "speaking_rate": 0.94,
                    "phrases": [
                        {"text": "Hai cái nhấn.", "cue": "thở dài", "speaking_rate": 0.94, "pause_after_ms": 400}
                    ],
                },
            },
        )
    finally:
        media.vieneu.Worker = orig_worker

    assert len(res["takes"]) == 2
    assert len(calls) == 2
    assert calls[0][0] == "[thở dài] Hai cái nhấn."
    assert calls[0][2]["seed"] != calls[1][2]["seed"]
    assert "ngắt chậm" not in calls[0][0]
    assert any(u["control"] == "freeform_acting_instructions" for u in res["voice_direction"]["unsupported_controls"])

    _, c_after, _ = w.load()
    # Canonical line text untouched; existing dependencies untouched
    assert c_after.chapters[cid].segments[0].lines[1].text == "Hai cái nhấn."
    assert media.dependencies(c_after)[f"line:{cid}:l01"] == deps_legacy[f"line:{cid}:l01"]
    assert media.dependencies(c_after)[f"line:{cid}:l02"] == deps_legacy[f"line:{cid}:l02"]
