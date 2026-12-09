import json
import shutil
import subprocess
import time

import opentimelineio as otio
import pytest
from PIL import Image

from backend import agents, media, story, tasks, timeline
from backend.models import *
from backend.storage import Conflict, StudioError, Workspace, atomic, docs, encode, safe


@pytest.fixture
def w(tmp_path):
    root = tmp_path / "Thư mục sáng tác"
    root.mkdir()
    return Workspace(root).create("Buổi chiều")


def job(w, kind, req, fn):
    j = tasks.Job(w, kind, req)
    j.execute(lambda j: fn(j, req))
    assert j.data["status"] == "completed", j.data["message"]
    return j.data["result"]


def test_manuscript_conflict_and_atomic_recovery(w):
    p, c, r = w.load()
    cid = p.chapters[0].id
    w.path("story/manuscript.md").write_text("Thay đổi bên ngoài", encoding="utf-8")
    with pytest.raises(Conflict):
        w.mutate(lambda p, c: None, r)
    p, c, _ = w.load()
    c.chapters[cid].manuscript = "Bản khôi phục"
    files = docs(p, c)
    stage = w.path(".studio/cache/transaction")
    for k in ("project.json", "story/manuscript.md"):
        atomic(safe(stage, k), files[k])
    atomic(
        w.path(".studio/pending.json"),
        encode({"id": "transaction", "files": ["story/manuscript.md"]}),
    )
    assert Workspace(w.root).load()[1].chapters[cid].manuscript == "Bản khôi phục"
    assert not w.path(".studio/pending.json").exists()


def test_schema_and_open_do_not_overwrite(w):
    f = w.path("project.json")
    p = json.loads(f.read_text())
    p["schema_version"] = 999
    atomic(f, encode(p))
    before = f.read_bytes()
    with pytest.raises(ValueError):
        w.load()
    assert f.read_bytes() == before
    f.write_text("{")
    with pytest.raises(ValueError):
        w.load()
    assert f.read_text() == "{"


def test_directory_authorization_and_nonempty(tmp_path, w):
    with pytest.raises(StudioError):
        w.path("../elsewhere")
    with pytest.raises(StudioError):
        w.path("/etc/passwd")
    f = w.path("story/outside")
    try:
        f.symlink_to(tmp_path)
    except OSError:
        pytest.skip("No symlink privileges")
    with pytest.raises(StudioError):
        w.path("story/outside/file")
    root = tmp_path / "unrelated"
    root.mkdir()
    (root / "keep").write_text("preserve")
    with pytest.raises(StudioError):
        Workspace(root).create("Thử")
    assert list(root.iterdir()) == [root / "keep"]


def test_mock_review_and_resume(w, monkeypatch, tmp_path):
    monkeypatch.setattr(agents, "DATA", tmp_path / "accounts")
    p, c, r = w.load()
    cid = p.chapters[0].id
    req = dict(role="story", provider="mock", chapter_id=cid, instruction="Viết truyện")
    res = job(w, "agent", req, agents.execute)
    assert w.load()[2] == r
    w.mutate(
        lambda p, c: story.accept(p, c, cid, Proposal.model_validate(res["proposal"])),
        r,
    )
    s = w.local("agent-sessions", {})["story"]
    assert s["project_id"] == p.id and s["thread_id"]
    reopened = Workspace(w.root)
    job(reopened, "agent", req, agents.execute)
    assert reopened.local("agent-sessions", {})["story"]["thread_id"] == s["thread_id"]
    assert reopened.load()[1].bible.entries
    for role in ["audio", "visual", "quality"]:
        res = job(w, "agent", {**req, "role": role}, agents.execute)
        assert res["provider"] == "mock"
    assert len({s["thread_id"] for s in w.local("agent-sessions", {}).values()}) == 4


def test_series_continuity_and_move(tmp_path):
    root = tmp_path / "a"
    root.mkdir()
    w = Workspace(root).create("Sổ tay", "Series")
    story.seed(w, "Series")
    p, c, r = w.load()
    a, b = p.chapters
    assert c.chapters[a.id].manuscript != c.chapters[b.id].manuscript
    assert (
        c.chapters[b.id].segments[0].characters
        == c.chapters[a.id].segments[0].characters
    )
    assert {x.id for x in c.characters} == {"linh", "an"}
    assert c.bible.entries["relationships"] and c.state.entries["chapter"] == b.title
    original = c.chapters[b.id].manuscript
    w.mutate(lambda p, c: setattr(c.chapters[a.id], "manuscript", "Bản sửa độc lập"))
    shutil.move(root, tmp_path / "b")
    new = Workspace(tmp_path / "b")
    assert new.load()[1].chapters[b.id].manuscript == original
    assert not new.path("story/manuscript.md").exists()


def test_production_regeneration_and_ffmpeg(w, tmp_path):
    p, c, _ = w.load()
    cid = p.chapters[0].id

    def fill(p, c):
        c.characters = [Profile(id="linh", name="Linh")]
        c.voices = {"linh": Voice(name="Aoede"), "narrator": Voice(name="Kore")}
        c.chapters[cid].segments = [
            Segment(
                id="s1",
                title="Tiếng chuông",
                lines=[
                    Line(id="a", text="Trời mưa."),
                    Line(id="b", kind="dialogue", speaker="linh", text="Ai đó?"),
                ],
            ),
            Segment(id="s2", title="Sân trường", lines=[Line(id="c", text="Im lặng.")]),
        ]
        c.render = RenderSettings(width=320, height=180, fps=15, crf=28)

    w.mutate(fill)
    for mode, provider in [("tts", "local"), ("image", "mock")]:
        job(
            w,
            "media",
            {"media": mode, "provider": provider, "chapter_id": cid},
            media.generate,
        )
    w.mutate(lambda p, c: timeline.build(p, c, cid))

    def render(**kw):
        return job(w, "render", dict(chapter_id=cid, **kw), timeline.render)

    first = render()
    assert first["duration_ms"] > 1000
    info = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-of",
                "json",
                str(w.path(first["path"])),
            ]
        )
    )
    assert [(s["codec_name"]) for s in info["streams"]] == ["h264", "aac"]
    p, c, r = w.load()
    old = {a.line_id: a for a in c.assets if a.line_id}
    assert (
        abs(
            old["a"].duration_ms
            - next(
                x
                for x in c.chapters[cid].timeline.clips
                if x.line_id == "a" and x.track == "A1"
            ).duration_ms
        )
        < 2
    )
    w.mutate(
        lambda p, c: setattr(
            c.chapters[cid].segments[0].lines[1], "text", "Bạn đang đứng ở đâu?"
        )
    )
    c = w.load()[1]
    current = media.dependencies(c)
    assert media.stale(old["b"], current) and not media.stale(old["a"], current)
    produced = job(
        w, "media", dict(chapter_id=cid, media="tts", provider="local"), media.generate
    )
    assert len(produced["assets"]) == 1 and w.asset_path(old["b"]).is_file()
    w.mutate(lambda p, c: timeline.build(p, c, cid))
    path = tmp_path / "illustration.png"
    Image.new("RGB", (160, 90), "teal").save(path)

    def adjust(p, c):
        ch = c.chapters[cid]
        image = media.register(
            w,
            path,
            "illustrations",
            "Ảnh thay thế",
            "import",
            license="Tự tạo",
            chapter_id=cid,
            segment_id="s1",
        )
        c.assets.append(image)
        visual = [x for x in ch.timeline.clips if x.track == "V1"]
        visual[0].asset_id = image.id
        visual[0].effect = "pan-left"
        visual[0].duration_ms += 40
        visual[1].transition = "crossfade"
        visual[1].keyframes = [
            CameraKeyframe(time_ms=0),
            CameraKeyframe(time_ms=500, zoom=1.2),
        ]
        audio = next(x for x in ch.timeline.clips if x.track == "A2")
        audio.volume = 0.5
        audio.fade_in_ms = 80
        ch.timeline.duck = True
        ch.timeline.normalize = True
        ch.timeline.clips.append(
            Clip(
                track="A5",
                asset_id=old["a"].id,
                segment_id="s1",
                duration_ms=2000,
                loop=True,
                volume=0.15,
            )
        )
        assert any(
            cl.text == "Bạn đang đứng ở đâu?"
            for cl in ch.timeline.clips
            if cl.track == "V4"
        )

    w.mutate(adjust)
    second = render()
    assert second["path"] != first["path"]
    assert w.path(second["path"]).is_file()
    # ARCH-04: output/ keeps ONE active bundle; superseded bundle stays recoverable in Git history
    assert not w.path(first["path"]).exists()
    hist = subprocess.run(
        ["git", "log", "--all", "--format=%H", "--", first["path"]],
        cwd=w.root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert hist.stdout.strip() != ""
    assert render(mix=True)["path"].endswith(".wav")
    assert render(segment_id="s1", preview=True)["duration_ms"] < second["duration_ms"]
    p, c, _ = w.load()
    clip = c.chapters[cid].storyboard[0]
    assert render(shot_id=clip.id, preview=True)["duration_ms"] > 0
    exported = timeline.export_otio(w, c, cid)
    loaded = otio.adapters.read_from_file(str(w.path(exported["path"])))
    assert exported["warnings"] and len(list(loaded.find_clips())) == len(
        c.chapters[cid].timeline.clips
    )
    assert media.stale(
        next(a for a in c.assets if a.id == first["asset_id"]), media.dependencies(c)
    )
    w.asset_path(old["a"]).unlink()
    assert any("Thiếu tệp" in warning for warning in timeline.issues(w, c, cid))
    with pytest.raises(StudioError):
        timeline.compile_render(w, c, {"chapter_id": cid}, tmp_path)


def test_cancel_retry_and_interruption(w):
    def wait(j):
        for _ in range(500):
            j.check()
            time.sleep(0.01)

    tid = tasks.start(w, "agent", {}, wait)
    with pytest.raises(StudioError):
        tasks.start(w, "agent", {}, wait)
    tasks.active[tid].cancel()
    for _ in range(100):
        if tid not in tasks.active:
            break
        time.sleep(0.01)
    assert tasks.history(w)[0]["status"] == "cancelled"
    row = tasks.Job(w, "media", {})
    row.data["status"] = "running"
    row.save()
    assert (
        next(x for x in tasks.history(w, True) if x["id"] == row.data["id"])["status"]
        == "interrupted"
    )


def test_provider_failure_and_no_fallback(w, monkeypatch, tmp_path):
    p, c, _ = w.load()
    cid = p.chapters[0].id
    monkeypatch.setattr(agents, "inspect_agent", lambda *_: {"ready": False})
    with pytest.raises(StudioError, match="kết nối"):
        agents.execute(
            tasks.Job(w, "agent", {}),
            dict(role="story", provider="codex", chapter_id=cid, instruction="Thử"),
        )
    monkeypatch.setattr(agents, "inspect_agent", lambda *_: {"ready": True})
    monkeypatch.setattr(agents, "DATA", tmp_path / "account")
    monkeypatch.setattr(agents, "cli_env", lambda: {})

    def fake(self, args, **kw):
        kw["line"](json.dumps({"type": "error", "message": "429 quota"}))
        return 1

    monkeypatch.setattr(tasks.Job, "process", fake)
    with pytest.raises(StudioError, match="hạn mức"):
        agents.execute(
            tasks.Job(w, "agent", {}),
            dict(role="story", provider="agy", chapter_id=cid, instruction="Thử"),
        )
    with pytest.raises(StudioError, match="xác nhận"):
        media.generate(
            tasks.Job(w, "media", {}),
            dict(media="image", provider="google", chapter_id=cid),
        )
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    with pytest.raises(StudioError, match="ffprobe"):
        media.binary("ffprobe")


def test_segmentation_modes_and_stability(w):
    ch = Chapter(manuscript="Một câu chuyện. Một câu nữa.\n\nĐã sang ngày mới.")
    for mode in ("time", "story", "hybrid"):
        story.segment_text(ch, mode, 2)
        ids = [s.id for s in ch.segments]
        story.segment_text(ch, mode, 2)
        assert ids == [s.id for s in ch.segments]
        assert all(s.lines and s.estimated_ms > 0 for s in ch.segments)


def test_expired_agent_and_invalid_reply_preserve_files(w, monkeypatch, tmp_path):
    monkeypatch.setattr(agents, "DATA", tmp_path / "agent-settings")
    monkeypatch.setattr(agents, "prefs", lambda: {})
    saved = {}
    monkeypatch.setattr(agents, "patch_prefs", lambda **kw: saved.update(kw))
    monkeypatch.setattr(agents, "inspect_agent", lambda *_: {"ready": True})
    monkeypatch.setattr(agents, "cli_env", lambda: {})
    p, c, revision = w.load()
    cid = p.chapters[0].id
    req = dict(chapter_id=cid, provider="codex", role="story", instruction="Viết tiếp")

    def failed(self, args, **kw):
        kw["line"](json.dumps({"type": "error", "message": "401 auth expired"}))
        return 1

    monkeypatch.setattr(tasks.Job, "process", failed)
    with pytest.raises(StudioError, match="xác thực"):
        agents.execute(tasks.Job(w, "agent", req), req)
    assert not saved["connections"]["codex"]["ready"]

    def malformed(self, args, **kw):
        kw["line"](
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": "bad json"},
                }
            )
        )
        return 0

    monkeypatch.setattr(tasks.Job, "process", malformed)
    with pytest.raises(StudioError, match="Cấu trúc"):
        agents.execute(tasks.Job(w, "agent", req), req)
    assert w.load()[2] == revision


def test_expired_thread_rebuilds_context(w, monkeypatch, tmp_path):
    monkeypatch.setattr(agents, "DATA", tmp_path / "agents")
    monkeypatch.setattr(agents, "cli_env", lambda: {})
    monkeypatch.setattr(agents, "inspect_agent", lambda *_: {"ready": True})
    p, c, _ = w.load()
    cid = p.chapters[0].id
    old = agents.session(w, "story", "codex", "")
    old.thread_id = "old"
    w.set_local("agent-sessions", {"story": old.model_dump()})
    atomic(
        agents.DATA / "runs" / p.id / "story/thread.json",
        encode({"id": "old", "workspace": str(w.root), "provider": "codex"}),
    )
    seen = []

    def reply(self, args, **kw):
        seen.append(args)
        if "resume" in args:
            kw["line"](json.dumps({"type": "error", "message": "thread not found"}))
            return 1
        kw["line"](json.dumps({"type": "thread.started", "thread_id": "new"}))
        kw["line"](
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "type": "agent_message",
                        "text": '{"reply":"Đã đọc lại bản thảo."}',
                    },
                }
            )
        )
        return 0

    monkeypatch.setattr(tasks.Job, "process", reply)
    job(
        w,
        "agent",
        dict(chapter_id=cid, role="story", provider="codex", instruction="Tiếp tục"),
        agents.execute,
    )
    assert (
        len(seen) == 2 and w.local("agent-sessions", {})["story"]["thread_id"] == "new"
    )


def test_shot_and_profile_generation(w):
    story.seed(w, "OneShot")
    p, c, _ = w.load()
    cid = p.chapters[0].id
    seg = c.chapters[cid].segments[0]
    shots = [
        Shot(segment_id=seg.id, description="Hành lang", prompt="A rainy corridor"),
        Shot(segment_id=seg.id, description="Cửa sổ", prompt="A rainy window"),
    ]
    w.mutate(lambda p, c: setattr(c.chapters[cid], "storyboard", shots))
    req = dict(media="image", provider="mock", chapter_id=cid)
    res = job(
        w,
        "media",
        {**req, "profile_id": "linh", "category": "characters"},
        media.generate,
    )
    ref = res["assets"][0]
    assert w.load()[1].characters[0].references == [ref]
    res = job(w, "media", {**req, "shot_id": shots[1].id}, media.generate)
    c = w.load()[1]
    assert len(res["assets"]) == 1
    assert c.chapters[cid].storyboard[0].asset_id == ""
    assert c.chapters[cid].storyboard[1].asset_id == res["assets"][0]
    image = c.assets[-1]
    assert (
        image.parameters["references"] == [ref]
        and image.parameters["prompt"] == "A rainy window"
    )


def test_chapter_scoped_ids_and_planned_changes(tmp_path):
    root = tmp_path / "series"
    root.mkdir()
    w = Workspace(root).create("Hai chương", "Series")
    story.seed(w, "Series")
    p, c, _ = w.load()
    a, b = p.chapters
    for ref in (a, b):
        ch = c.chapters[ref.id]
        ch.segments[0].id = "shared-segment"
        ch.segments[0].lines[0].id = "shared-line"
        ch.segments[0].lines = ch.segments[0].lines[:1]
        c.assets.extend(
            [
                Asset(
                    title="Âm thanh",
                    path=f"audio/narration/{ref.id}.wav",
                    category="narration",
                    kind="audio",
                    sha256="fixture",
                    source="mock",
                    chapter_id=ref.id,
                    line_id="shared-line",
                    segment_id="shared-segment",
                    duration_ms=1200,
                )
            ]
        )
    for ref in (a, b):
        timeline.build(p, c, ref.id, True)
    clip = c.chapters[a.id].timeline.clips[0]
    assert clip.asset_id == c.assets[0].id
    proposal = Proposal(
        reply="Giảm âm lượng.",
        clip_edits=[ClipEdit(clip_id=clip.id, volume=0.4)],
        audio_events=[
            AudioCue(
                segment_id="shared-segment", track="A4", description="Tiếng chuông"
            )
        ],
    )
    story.accept(p, c, a.id, proposal)
    assert clip.volume == 0.4 and c.chapters[b.id].timeline.clips[0].volume == 1
    assert "Tiếng chuông" in c.chapters[a.id].audio_plan


def test_render_presets_overlays_and_captions(w, tmp_path):
    from typing import get_args
    from backend.models import Effect

    p, c, _ = w.load()
    cid = p.chapters[0].id
    picture = tmp_path / "image.png"
    Image.new("RGB", (160, 90), (15, 40, 70)).save(picture)
    image = media.register(
        w, picture, "illustrations", "Khung hình", "import", chapter_id=cid
    )

    def prepare(p, c):
        c.assets.append(image)
        c.render = RenderSettings(width=320, height=180, fps=15)
        ch = c.chapters[cid]
        for i, effect in enumerate(get_args(Effect)):
            ch.timeline.clips.append(
                Clip(
                    track="V1",
                    asset_id=image.id,
                    start_ms=400 * i,
                    duration_ms=400,
                    effect=effect,
                    transition="crossfade" if i == 1 else "none",
                    transition_ms=150,
                )
            )
        for track in ("V2", "V3"):
            ch.timeline.clips.append(
                Clip(
                    track=track,
                    asset_id=image.id,
                    start_ms=300,
                    duration_ms=900,
                    scale=0.35,
                    x=0.35,
                    y=0.15,
                )
            )
        ch.timeline.clips.append(
            Clip(
                track="V4",
                start_ms=200,
                duration_ms=800,
                text="Dòng chữ ở trên",
                subtitle_position="top",
            )
        )

    w.mutate(prepare)
    result = job(w, "render", dict(chapter_id=cid), timeline.render)
    assert result["duration_ms"] >= len(get_args(Effect)) * 400 - 70
    stem = result["bundle"]["stem"]
    assert (
        w.path(f"editing/subtitles/{stem}.srt")
        .read_text()
        .endswith("Dòng chữ ở trên\n")
    )
