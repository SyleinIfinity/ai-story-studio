import json
import sys
import threading
import time
import wave

import pytest
from pydantic import ValidationError
from backend import captions, lifecycle, media, timeline, vieneu
from backend.models import Asset, Beat, Chapter, Clip, Line, Segment, Shot, Voice
from backend.storage import StudioError, Waiting, Workspace
from backend.tasks import Job


@pytest.fixture
def scene(tmp_path):
    path = tmp_path / "work"
    path.mkdir()
    w = Workspace(path)
    w.create("Điểm danh")
    cid = w.load()[0].chapters[0].id

    def setup(p, c):
        seg = Segment(
            id="hall",
            title="Đèn tắt",
            lines=[Line(id="a", text="Đèn tắt."), Line(id="b", text="Ai đó?")],
            beats=[
                Beat(id="first", purpose="Mất điện", line_ids=["a"]),
                Beat(id="next", purpose="Giọng nói", line_ids=["b"]),
            ],
        )
        c.chapters[cid].segments = [seg]
        c.voices["narrator"] = Voice(vieneu_voice="Thiện Minh")
        c.chapters[cid].storyboard = [
            Shot(
                id="s1",
                segment_id="hall",
                description="Cầu thang",
                beat_id="first",
                prompt="Empty stairs",
            ),
            Shot(
                id="s2",
                segment_id="hall",
                description="Phòng học",
                beat_id="next",
                prompt="Classroom",
            ),
        ]

    w.mutate(setup)
    return w, cid


def test_beat_ids_validate_and_legacy_segment_loads():
    old = Chapter(segments=[Segment(title="Cũ", lines=[Line(text="Chào")])])
    assert old.segments[0].beats == []
    invalid = old.model_dump()
    invalid["segments"][0]["beats"] = [
        {"id": "b", "purpose": "Mở cửa", "line_ids": ["missing"]}
    ]
    with pytest.raises(ValidationError):
        Chapter.model_validate(invalid)


def test_anchored_shots_and_trimmed_pauses(scene):
    w, cid = scene

    def build(p, c):
        ch = c.chapters[cid]
        for name, ms in [("a", 2000), ("b", 600)]:
            c.assets.append(
                Asset(
                    id=name,
                    title=name,
                    path="audio/" + name + ".wav",
                    category="narration",
                    kind="audio",
                    sha256="hash",
                    source="vieneu",
                    line_id=name,
                    chapter_id=cid,
                    duration_ms=ms,
                    parameters={"leading_ms": 200, "trailing_ms": 260},
                )
            )
        for shot in ch.storyboard:
            shot.asset_id = "picture"
        timeline.build(p, c, cid)
        clips = ch.timeline.clips
        audio = [cl for cl in clips if cl.track == "A1"]
        video = [cl for cl in clips if cl.track == "V1"]
        assert audio[0].source_in_ms == 100 and audio[0].duration_ms == 1770
        assert video[1].start_ms == audio[1].start_ms == 1770
        assert all(sh.timing == "line" for sh in ch.storyboard)
        video[1].manual_timing = True
        video[1].start_ms += 50
        video[1].duration_ms = 300
        timeline.build(p, c, cid)
        assert [
            (cl.start_ms, cl.duration_ms)
            for cl in ch.timeline.clips
            if cl.shot_id == "s2"
        ] == [(1820, 300)]

    w.mutate(build)


def test_word_anchor_uses_only_reliable_script():
    from backend.storage import fingerprint

    seg = Segment(title="Lớp", lines=[Line(id="l", text="Cửa mở.")])
    shots = [
        Shot(segment_id=seg.id),
        Shot(segment_id=seg.id, line_id="l", word_offset=4),
    ]
    clip = Clip(track="A1", duration_ms=2000, start_ms=200)
    asset = Asset(
        kind="audio",
        category="dialogue",
        path="a.wav",
        sha256="0",
        title="A",
        source="import",
        parameters={
            "alignment": {
                "script": fingerprint("Cửa mở."),
                "words": [dict(offset=4, start_ms=500)],
            }
        },
    )
    args = shots, seg, {"l": (clip, asset, "Cửa mở.")}, 0, 2200
    assert (
        timeline.shot_boundaries(*args) == [0, 700, 2200] and shots[1].timing == "word"
    )
    asset.parameters["alignment"]["differences"] = [{"type": "replace"}]
    assert (
        timeline.shot_boundaries(*args) == [0, 200, 2200]
        and shots[1].timing == "estimated"
    )


def test_per_shot_batches_and_quality_status(scene):
    w, cid = scene
    params = dict(provider="mock", media="image", chapter_id=cid)
    assert len(timeline.blockers(w, w.load()[1], cid)) == 2
    result = media.generate(Job(w, "media", {}), params)
    assert len(result["assets"]) == 2
    _, c, _ = w.load()
    assert [s.asset_id for s in c.chapters[cid].storyboard] == result["assets"]
    assert not timeline.blockers(w, c, cid)
    w.mutate(lambda p, c: setattr(c.chapters[cid].storyboard[1], "prompt", "New chalk"))
    assert not media.generate(
        Job(w, "media", {}), {**params, "shot_filter": "missing"}
    )["assets"]
    assert (
        len(
            media.generate(Job(w, "media", {}), {**params, "shot_filter": "outdated"})[
                "assets"
            ]
        )
        == 1
    )


def test_quota_stops_whole_batch_before_dispatch(scene, monkeypatch):
    w, cid = scene
    w.mutate(lambda p, c: c.production.limits.update(images=1))
    with pytest.raises(Waiting, match="hạn mức"):
        media.generate(
            Job(w, "media", {}), dict(provider="agy", media="image", chapter_id=cid)
        )
    assert not w.load()[1].production.native_attempts


def test_speech_uses_project_mapping_and_cache(scene, monkeypatch):
    w, cid = scene
    calls = []
    monkeypatch.setattr(
        vieneu,
        "installed",
        lambda: {"version": "test", "voices": {"Thiện Minh": "Nam"}},
    )

    def speak(self, path, text, voice):
        calls.append(voice)
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", ""))
            f.writeframes(bytes(8000))
        return {"voice": voice}

    monkeypatch.setattr(vieneu.Worker, "speak", speak)
    req = dict(provider="vieneu", media="tts", chapter_id=cid)
    assert len(media.generate(Job(w, "media", {}), req)["assets"]) == 2
    assert not media.generate(Job(w, "media", {}), req)["assets"]
    w.mutate(
        lambda p, c: setattr(
            c.chapters[cid].segments[0].lines[1], "text", "Ai đang ở đó?"
        )
    )
    assert len(media.generate(Job(w, "media", {}), req)["assets"]) == 1
    assert calls == ["Thiện Minh"] * 3
    assert Workspace(w.root).load()[1].voices["narrator"].vieneu_voice == "Thiện Minh"


def test_missing_worker_and_voice_fail_closed(scene, tmp_path, monkeypatch):
    w, cid = scene
    monkeypatch.setenv("STORY_STUDIO_VIENEU_MODELS", str(tmp_path / "absent"))
    assert not vieneu.installed()
    with pytest.raises(Waiting):
        media.generate(
            Job(w, "media", {}), dict(provider="vieneu", media="tts", chapter_id=cid)
        )
    monkeypatch.setattr(
        vieneu, "installed", lambda: {"version": "test", "voices": {"Other": "Nam"}}
    )
    with pytest.raises(Waiting, match="gán giọng"):
        media.generate(
            Job(w, "media", {}), dict(provider="vieneu", media="tts", chapter_id=cid)
        )
    assert not w.load()[1].assets


def test_cancel_voice_worker(scene, tmp_path, monkeypatch):
    w, cid = scene
    worker = tmp_path / "backend"
    worker.mkdir()
    (worker / "vieneu_worker.py").write_text("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(vieneu, "APP", tmp_path)
    monkeypatch.setattr(vieneu, "paths", lambda: (sys.executable, tmp_path))
    monkeypatch.setattr(vieneu, "installed", lambda: {"voices": {"Thiện Minh": "Nam"}})
    j = Job(w, "media", {})
    t = threading.Thread(
        target=j.execute,
        args=(
            lambda j: media.generate(
                j, dict(provider="vieneu", media="tts", chapter_id=cid)
            ),
        ),
    )
    t.start()
    for _ in range(200):
        if j.proc:
            break
        time.sleep(0.005)
    assert j.proc
    j.cancel()
    t.join(3)
    assert not t.is_alive() and j.data["status"] == "cancelled" and j.proc is None


def test_unrelated_beat_retains_accepted_illustration(scene):
    w, cid = scene
    req = dict(provider="mock", media="image", chapter_id=cid)
    first = media.generate(Job(w, "media", {}), req)["assets"]

    def revise(p, c):
        seg = c.chapters[cid].segments[0]
        seg.manuscript = "Cô quay lại."
        seg.beats[1].purpose = "Quay lại"
        seg.lines[1].text = "Cậu gọi tớ à?"

    w.mutate(revise)
    result = media.generate(Job(w, "media", {}), {**req, "shot_filter": "outdated"})
    assert len(result["assets"]) == 1
    assert [s.asset_id for s in w.load()[1].chapters[cid].storyboard] == first
    lifecycle.promote_candidate(w, result["assets"][0])
    _, c, _ = w.load()
    assert [s.asset_id for s in c.chapters[cid].storyboard] == [
        first[0],
        result["assets"][0],
    ]


def test_preflight_includes_legacy_segments_in_a_mixed_batch(scene):
    w, cid = scene

    def mix(p, c):
        c.chapters[cid].segments.append(Segment(id="stairs", title="Cầu thang"))
        c.production.limits["images"] = 2

    w.mutate(mix)
    with pytest.raises(Waiting, match="hạn mức"):
        media.generate(
            Job(w, "media", {}), dict(provider="codex", media="image", chapter_id=cid)
        )
    assert not w.load()[1].production.native_attempts


def test_local_asr_uses_only_names_in_segment_and_invalidates_its_cache(
    scene, tmp_path, monkeypatch
):
    from backend.models import Profile

    w, cid = scene
    model = tmp_path / "model.bin"
    model.write_bytes(b"fixture")
    monkeypatch.setattr(captions, "whisper_model", lambda: str(tmp_path))
    path = w.path("audio/narration/line.wav")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"test-input")

    def assign(p, c):
        c.characters = [
            Profile(id="lan", name="Lan"),
            Profile(id="elsewhere", name="An"),
        ]
        c.chapters[cid].segments[0].characters = ["lan"]
        c.assets.append(
            Asset(
                title="Lời",
                path="audio/narration/line.wav",
                source="import",
                kind="audio",
                category="narration",
                sha256=media.filehash(path),
                duration_ms=1000,
                chapter_id=cid,
                line_id="a",
            )
        )

    w.mutate(assign)
    j = Job(w, "align", {})
    seen = []

    def observe(args, *, cwd, stdin, line):
        params = json.loads(stdin)
        seen.append(params["names"])
        line(json.dumps(captions.match_script(params["text"], [])))
        return 0

    monkeypatch.setattr(j, "process", observe)
    req = dict(chapter_id=cid, line_id="a")
    assert not captions.align(j, req)["cached"]
    w.mutate(lambda p, c: setattr(c.characters[1], "name", "Anh"))
    assert captions.align(j, req)["cached"]
    w.mutate(lambda p, c: setattr(c.characters[0], "name", "Lan Anh"))
    assert not captions.align(j, req)["cached"]
    assert seen == [["Lan"], ["Lan Anh"]]


def test_shot_prompt_keeps_only_anchored_speech_and_matching_profiles(scene):
    from backend.models import Profile

    w, cid = scene
    _, c, _ = w.load()
    ch = c.chapters[cid]
    seg = ch.segments[0]
    seg.characters = ["lan"]
    c.characters = [
        Profile(id="lan", name="Lan", traits={"coat": "yellow"}),
        Profile(id="other", name="Unrelated"),
    ]
    result = media.shot_prompt(c, ch, seg, ch.storyboard[0])
    assert all(
        value in result for value in ["Empty stairs", "Mất điện", "Đèn tắt.", "yellow"]
    )
    assert "Ai đó?" not in result and "Unrelated" not in result
