import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image
from backend import agents, captions, flow, free_tts, media, native, timeline
from backend.models import Clip, Line, Segment, Shot
from backend.storage import Workspace, StudioError, Waiting
from backend.tasks import Job


def test_codex_reference_attachments_are_isolated(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    runs.mkdir()
    monkeypatch.setattr(native, "DATA", runs)
    monkeypatch.setattr(agents, "inspect_agent", lambda provider: {"ready": True})
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    originals = []
    for color in ("red", "blue"):
        source = tmp_path / f"{color}.png"
        Image.new("RGB", (12, 8), color).save(source)
        originals.append(source)
    thread = str(uuid4())

    def process(args, *, cwd, stdin, line, **options):
        paths = [Path(args[i + 1]) for i, item in enumerate(args) if item == "--image"]
        assert len(paths) == len(originals)
        for isolated, original in zip(paths, originals):
            assert isolated.parent == Path(cwd)
            assert isolated.read_bytes() == original.read_bytes()
        assert "num_last_images_to_include" in stdin
        line(json.dumps({"type": "thread.started", "thread_id": thread}))
        directory = tmp_path / "codex" / "generated_images" / thread
        directory.mkdir(parents=True)
        Image.new("RGB", (16, 9), "green").save(directory / "result.png")
        return 0

    job = SimpleNamespace(process=process, update=lambda *args: None)
    output = tmp_path / "result.png"
    result = native.image(job, output, "A lamp.", originals)
    assert result["thread_id"] == thread and result["width"] == 16
    assert output.is_file() and all(source.is_file() for source in originals)
    assert not list(runs.iterdir())


@pytest.fixture
def scene(tmp_path):
    w = Workspace(tmp_path / "portable")
    w.root.mkdir()
    w.create("Thẻ thư viện", "OneShot")
    cid = w.load()[0].chapters[0].id

    def draft(p, c):
        c.chapters[cid].segments = [
            Segment(
                id="hall",
                title="Cuối hành lang",
                lines=[Line(id="speech", text="Ở thư viện, Chi mở chiếc thẻ.")],
            )
        ]
        c.chapters[cid].storyboard = [
            Shot(id="desk", segment_id="hall", prompt="A watercolor library.")
        ]

    w.mutate(draft)
    return w, cid


def test_flow_approval_accounting_and_matching(scene, tmp_path):
    w, cid = scene

    def batch(**options):
        rev = w.load()[2]
        req = flow.Batch(revision=rev, chapter_id=cid, **options)
        w.mutate(lambda p, c: flow.prepare(w, c, req), rev)

    w.mutate(
        lambda p, c: setattr(
            c.production, "limits", flow.Limits(credits=5, motion=2).model_dump()
        )
    )
    with pytest.raises(StudioError, match="duyệt"):
        batch(medium="video", estimate=3)
    with pytest.raises(StudioError, match="tín dụng"):
        batch(medium="video", estimate=6, approved=True)
    batch(medium="video", estimate=3, approved=True, approved_budget=3)
    with pytest.raises(StudioError, match="yêu cầu mới"):
        batch(medium="video", estimate=3, approved=True, approved_budget=3)
    row = w.load()[1].production.requests[0]
    png = tmp_path / "still.png"
    Image.new("RGB", (64, 48)).save(png)
    with pytest.raises(StudioError, match="khớp"):
        w.mutate(lambda p, c: flow.settle(w, c, row["id"], 2, png))
    assert not w.load()[1].assets
    movie = tmp_path / "moving.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=green:s=64x48:d=0.5",
            "-c:v",
            "libx264",
            str(movie),
        ],
        check=True,
    )
    w.mutate(
        lambda p, c: flow.settle(w, c, row["id"], 2, movie, "Original test footage")
    )
    ch = w.load()[1].chapters[cid]
    assert ch.storyboard[0].method == "video"
    assert w.load()[1].assets[0].id == ch.storyboard[0].asset_id
    assert flow.spent(w.load()[1].production.requests) == 2
    with pytest.raises(StudioError):
        w.mutate(lambda p, c: flow.settle(w, c, row["id"], 2, movie))
    batch(medium="image")
    ident = w.load()[1].production.requests[-1]["id"]
    w.mutate(lambda p, c: flow.settle(w, c, ident, 0, png))
    settled_asset = w.load()[1].assets[-1]
    assert settled_asset.kind == "image"
    # If settled into candidate isolation over an already-assigned slot, promote it before re-checking.
    if settled_asset.parameters.get("lifecycle_status") == "candidate":
        from backend import lifecycle
        lifecycle.promote_candidate(w, settled_asset.id, remove_superseded=False)
    # The accepted still is reusable after a project move.
    moved = w.root.rename(tmp_path / "moved")
    w = Workspace(moved)
    assert all(w.asset_path(a).is_file() for a in w.load()[1].assets)
    with pytest.raises(StudioError, match="yêu cầu mới"):
        batch(medium="image")


def test_free_tts_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("STORY_STUDIO_FREE_TTS_KEY", "fixture")
    monkeypatch.setattr(free_tts, "configured", lambda: True)
    monkeypatch.setattr(
        free_tts.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=b"fixture", returncode=0),
    )
    for response in [
        {"billingEnabled": True},
        {"name": "projects/test/billingInfo"},
        {
            "name": "projects/test/billingInfo",
            "billingEnabled": False,
            "billingAccountName": "linked",
        },
    ]:
        calls = []

        def service(url, *args):
            calls.append(url.split("?")[0])
            if len(calls) == 1:
                return {
                    "parent": "projects/123/locations/global",
                    "name": "projects/123/locations/global/keys/test",
                }
            return response

        monkeypatch.setattr(free_tts, "request", service)
        with pytest.raises(Waiting):
            free_tts.synthesize(tmp_path / "audio.wav", "Thử", "Kore")
        assert len(calls) == 2
        assert all("generativelanguage" not in url for url in calls)


def test_codex_paid_credit_and_quota_gates():
    data = {
        "primary": {"usedPercent": 95},
        "credits": {"hasCredits": False, "unlimited": False},
    }
    native.check_quota(data)
    for override in [
        {"primary": {"usedPercent": 96}},
        {"primary": {"usedPercent": 100}},
        {"credits": None},
        {"credits": {"hasCredits": True}},
        {"rateLimitReachedType": "quota"},
    ]:
        with pytest.raises(Waiting):
            native.check_quota({**data, **override})


def test_measured_captions_and_targeted_cache(scene):
    w, cid = scene

    def set_voice(p, c):
        s = c.chapters[cid].segments[0]
        s.lines.append(Line(id="repeat", text=s.lines[0].text))

    w.mutate(set_voice)
    req = {"chapter_id": cid, "provider": "local", "media": "tts"}
    media.generate(Job(w, "media", req), req)
    p, c, _ = w.load()
    first, second = c.assets
    assert first.id != second.id and first.path == second.path
    events = first.parameters["alignment"]["words"]
    assert len(events) >= 7 and events[-1]["start_ms"] > events[0]["start_ms"]
    timeline.build(p, c, cid, True)
    subs = [x for x in c.chapters[cid].timeline.clips if x.track == "V4"]
    assert subs and all(x.caption_source == "espeak" for x in subs)
    subs[0].text = "Lời biên tập."
    timeline.build(p, c, cid, True)
    assert any(x.text == "Lời biên tập." for x in c.chapters[cid].timeline.clips)
    assert not media.generate(Job(w, "media", req), req)["assets"]


def test_alignment_preserves_script_and_flags_missing_words():
    text = "Hà chào bà. Bà mở cửa."
    heard = [
        dict(text=w, start_ms=i * 450, end_ms=(i + 1) * 450)
        for i, w in enumerate("Hà chào chào bà mở".split())
    ]
    aligned = captions.match_script(text, heard)
    cues = captions.cues(text, aligned, Clip(track="A1", duration_ms=3800), 3800)
    assert aligned["differences"] and any(q[-1] for q in cues)
    assert " ".join(q[2].replace("\n", " ") for q in cues) == text
    assert all(a[0] + a[1] <= b[0] for a, b in zip(cues, cues[1:]))
    assert (
        captions.cues(text, {}, Clip(track="A1", duration_ms=3800), 3800)[0][3]
        == "estimated"
    )


def test_agy_wire_protocol_and_restoration(scene, monkeypatch, tmp_path):
    w, cid = scene
    monkeypatch.setattr(agents, "DATA", tmp_path / "settings")
    monkeypatch.setattr(agents, "inspect_agent", lambda *_: {"ready": True})
    monkeypatch.setattr(agents, "agy_quota", lambda: [{"group": "Gemini Models", "remaining": 0.5}])
    calls = []

    def reply(self, args, **kw):
        calls.append(args)
        settings = json.loads(args[args.index("--settings") + 1])
        assert (
            settings["useG1Credits"] is False
            and "command(*)" in settings["permissions"]["deny"]
        )
        assert json.loads(kw["stdin"])["event"] == "user"
        for e in [
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": "abc",
                    "step_type": "agent_response",
                },
            },
            {
                "event": "result",
                "result": {
                    "status": "SUCCESS",
                    "conversation_id": "abc",
                    "structured_output": {"reply": "Đã đọc."},
                },
            },
        ]:
            kw["line"](json.dumps(e))
        return 0

    monkeypatch.setattr(Job, "process", reply)
    for i in range(2):
        project = Workspace(w.root)
        result = agents.execute(
            Job(project, "agent", {}),
            dict(role="quality", provider="agy", chapter_id=cid, instruction="Đọc"),
        )
        assert result["proposal"]["reply"] == "Đã đọc."
    assert "--conversation" not in calls[0] and "abc" in calls[1]


def test_legacy_workspace_and_no_mock_default(scene):
    w, cid = scene
    w.path("editing/production-requests.json").unlink()
    assert not w.load()[1].production.requests
    w.mutate(lambda p, c: setattr(c.metadata, "tone", "Tĩnh lặng"))
    assert w.path("editing/production-requests.json").is_file()
    assert "image" not in media.capabilities()["tts"]
    with pytest.raises(StudioError, match="khóa"):
        media.generate(
            Job(w, "media", {}),
            dict(media="image", provider="google", approved=True, chapter_id=cid),
        )


def test_shared_visual_is_valid_in_other_segments(scene, tmp_path):
    w, cid = scene
    png = tmp_path / "background.png"
    Image.new("RGB", (48, 48)).save(png)

    def setup(p, c):
        picture = media.register(w, png, "backgrounds", "Thư viện", "import")
        c.assets.append(picture)
        c.chapters[cid].storyboard[0].asset_id = picture.id

    w.mutate(setup)
    assert not any(
        "Thiếu hình" in warning for warning in timeline.issues(w, w.load()[1], cid)
    )


def test_assigned_image_precedes_subscription_generation(scene, tmp_path, monkeypatch):
    w, cid = scene
    png = tmp_path / "reused.png"
    Image.new("RGB", (48, 48)).save(png)

    def setup(p, c):
        picture = media.register(w, png, "backgrounds", "Thư viện", "import")
        c.assets.append(picture)
        c.chapters[cid].storyboard[0].asset_id = picture.id

    w.mutate(setup)
    monkeypatch.setattr(
        native, "subscription_limits", lambda: pytest.fail("Unexpected provider call")
    )
    params = dict(provider="codex", media="image", chapter_id=cid)
    for shot_id in ("", "desk"):
        assert (
            media.generate(Job(w, "media", params), {**params, "shot_id": shot_id})[
                "assets"
            ]
            == []
        )


def test_voice_cache_tracks_language_and_input_bytes(scene):
    w, cid = scene
    params = dict(provider="local", media="tts", chapter_id=cid)
    make = lambda: media.generate(Job(w, "media", params), params)["assets"]
    assert len(make()) == 1
    assert not make()
    w.mutate(lambda p, c: setattr(p, "language", "English"))
    assert len(make()) == 1
    recorded = w.load()[1].assets[-1]
    w.asset_path(recorded).write_bytes(b"changed externally")
    assert len(make()) == 1


def test_free_tts_verified_project_pcm_fixture(monkeypatch, tmp_path):
    import base64
    import wave

    monkeypatch.setenv("STORY_STUDIO_FREE_TTS_KEY", "fixture")
    monkeypatch.setattr(free_tts, "configured", lambda: True)
    monkeypatch.setattr(
        free_tts.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=b"fixture", returncode=0),
    )
    calls = []

    def service(url, headers, body=None):
        calls.append(url.split("?")[0])
        if url.startswith("https://apikeys.googleapis.com/"):
            return {
                "parent": "projects/123/locations/global",
                "name": "projects/123/locations/global/keys/test",
            }
        if url.startswith("https://cloudbilling.googleapis.com/"):
            return {"name": "projects/123/billingInfo", "billingEnabled": False}
        assert headers == {"x-goog-api-key": "fixture"}
        return {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/L16;codec=pcm;rate=24000",
                                    "data": base64.b64encode(bytes(480)).decode(),
                                }
                            }
                        ]
                    }
                }
            ]
        }

    monkeypatch.setattr(free_tts, "request", service)
    file = tmp_path / "recording.wav"
    free_tts.synthesize(file, "Đọc một câu.", "Kore")
    with wave.open(str(file)) as recording:
        assert recording.getframerate() == 24000 and recording.getnframes() == 240
    assert len(calls) == 3


def test_flow_quote_does_not_reserve_and_approval_caps_total(scene):
    w, cid = scene
    p, c, rev = w.load()
    c.production.limits = flow.Limits(credits=20, motion=5).model_dump()
    q = flow.Batch(revision=rev, chapter_id=cid, medium="video", estimate=3)
    assert flow.prepare(w, c, q, quote=True) == {"count": 1, "credits": 3}
    assert not c.production.requests
    q.approved = True
    q.approved_budget = 2
    with pytest.raises(StudioError, match="tổng tín dụng"):
        flow.prepare(w, c, q)
    q.approved_budget = 3
    c.production.manual_balance = 1
    with pytest.raises(StudioError, match="số dư"):
        flow.prepare(w, c, q)
    assert not c.production.requests


def test_whisper_discovery_respects_explicit_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("STORY_STUDIO_WHISPER_MODEL", raising=False)
    monkeypatch.setattr(captions.importlib.util, "find_spec", lambda _: True)
    default = tmp_path / ".local/share/AIStoryStudio/models/whisper-small"
    explicit = tmp_path / "alternative"
    assert captions.whisper_model() is None
    for folder in (default, explicit):
        folder.mkdir(parents=True)
        for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
            (folder / name).touch()
    assert captions.whisper_model() == str(default)
    monkeypatch.setenv("STORY_STUDIO_WHISPER_MODEL", str(explicit))
    assert captions.whisper_model() == str(explicit)
    (explicit / "vocabulary.txt").unlink()
    with pytest.raises(Waiting, match="STORY_STUDIO_WHISPER_MODEL"):
        captions.whisper_model()


def test_caption_does_not_overrun_speech_or_drop_final_phrase():
    script = "Đèn tắt. Lan đứng lại!"
    observations = [
        {"text": "Đèn", "start_ms": 1000, "end_ms": 1000},
        {"text": "Lan", "start_ms": 1000, "end_ms": 1000},
    ]
    alignment = captions.match_script(script, observations)
    result = captions.cues(
        script, alignment, Clip(track="A1", duration_ms=1000), 1000, 900
    )
    assert [cue[2] for cue in result] == ["Đèn tắt.", "Lan đứng lại!"]
    assert all(
        0 <= at < at + length <= 1000 and uncertain
        for at, length, _, _, uncertain in result
    )
    assert alignment["recognized"] == observations
    assert result[0][0] + result[0][1] <= result[1][0]


@pytest.mark.parametrize("remaining", [None, 0, -1])
def test_agy_unknown_or_exhausted_quota(remaining, monkeypatch):
    rows = (
        []
        if remaining is None
        else [{"group": "Gemini Models", "remaining": remaining}]
    )
    monkeypatch.setattr(agents, "agy_quota", lambda: rows)
    with pytest.raises(Waiting, match="hạn mức"):
        native.check_agy_quota()


def test_agy_503_and_unrelated_artifact(scene, tmp_path, monkeypatch):
    from uuid import uuid4

    w, _ = scene
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(native, "DATA", tmp_path)
    directory = tmp_path / ".gemini/antigravity-cli/brain" / str(uuid4())
    directory.mkdir(parents=True)
    Image.new("RGB", (16, 16)).save(directory / "previous.png")
    job = Job(w, "media", {})

    def process(args, **kwargs):
        assert json.loads(args[args.index("--settings") + 1])["useG1Credits"] is False
        kwargs["line"](
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "conversation_id": directory.name,
                        "status": "SUCCESS",
                        "response": "HTTP 503: No capacity",
                    },
                }
            )
        )
        return 0

    monkeypatch.setattr(job, "process", process)
    dest = tmp_path / "result.png"
    with pytest.raises(Waiting, match="503"):
        native.agy_image(job, dest, "A corridor", [])
    assert not dest.exists()


def test_agy_imports_only_generated_original(scene, tmp_path, monkeypatch):
    from uuid import uuid4

    w, _ = scene
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(native, "DATA", tmp_path)
    directory = tmp_path / ".gemini/antigravity-cli/brain" / str(uuid4())
    reference = tmp_path / "reference.jpg"
    Image.new("RGB", (32, 24), "green").save(reference)
    job = Job(w, "media", {})

    def process(args, **kwargs):
        uploads = directory / ".user_uploaded"
        uploads.mkdir(parents=True)
        (uploads / "input.jpg").write_bytes(reference.read_bytes())
        (directory / "echo.jpg").write_bytes(reference.read_bytes())
        Image.new("RGB", (32, 24), "red").save(directory / "generated.jpg")
        kwargs["line"](
            json.dumps(
                {
                    "event": "result",
                    "result": {"conversation_id": directory.name, "status": "SUCCESS"},
                }
            )
        )
        return 0

    monkeypatch.setattr(job, "process", process)
    path, meta = native.agy_image(job, tmp_path / "cache.png", "Add fog", [reference])
    assert (
        path.suffix == ".jpg"
        and path.read_bytes() == (directory / "generated.jpg").read_bytes()
    )
    assert meta["thread_id"] == directory.name
    assert any(directory.name in event for event in job.data["events"])


def test_agy_submits_only_three_distinct_references(scene, tmp_path, monkeypatch):
    w, cid = scene
    refs = []
    for i in range(4):
        path = tmp_path / f"reference-{i}.png"
        Image.new("RGB", (32, 24), (50 * i, 0, 0)).save(path)
        refs.append(media.register(w, path, "characters", str(i), "import"))
    w.mutate(lambda p, c: c.assets.extend(refs))

    def image(job, dest, prompt, paths):
        assert paths == [w.asset_path(a) for a in refs[:3]]
        Image.new("RGB", (64, 32), "white").save(dest)
        return dest, {}

    monkeypatch.setattr(native, "check_agy_quota", lambda: None)
    monkeypatch.setattr(native, "agy_image", image)
    media.generate(Job(w, "media", {}), {
        "media": "image", "chapter_id": cid, "provider": "agy", "shot_id": "desk",
        "reference_ids": [refs[0].id, *[a.id for a in refs]],
    })
    assert w.load()[1].assets[-1].parameters["references"] == [a.id for a in refs[:3]]


def test_local_decoder_passes_mono_samples_to_whisper(tmp_path):
    import wave
    from array import array

    pytest.importorskip("numpy")
    path = tmp_path / "speech.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, 8000, 0, "NONE", ""))
        wav.writeframes(array("h", [1000, 1000] * 8000).tobytes())
    samples = captions.decode_speech(path)
    assert samples.shape == (16000,) and samples.dtype.name == "float32"
    assert 0 < samples[8000] < 1
