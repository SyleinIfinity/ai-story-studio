"""Creator endpoints exercised against isolated, independent workspace repositories."""

import json
from pathlib import Path
from typing import get_args

import shutil
import threading
import time
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import (
    api,
    captions,
    git_service,
    guide,
    media,
    orchestrator,
    storage,
    tasks,
    ux_errors,
)
from backend.models import Chapter, ChapterRef, RenderSettings, Voice
from PIL import Image


@pytest.fixture
def studio(tmp_path, monkeypatch):
    root = tmp_path / "movie"
    root.mkdir()
    monkeypatch.setattr(storage, "DATA", tmp_path / "settings")
    w = storage.Workspace(root).create("Khung cửa", kind="Series")
    monkeypatch.setattr(api, "workspace", w)
    storage.remember(root, w.load()[0])
    cid = w.load()[0].chapters[0].id
    with TestClient(api.app, base_url=f"http://127.0.0.1:{api.port}") as client:
        client.cookies.set("studio", api.cookie)
        client.headers.update(
            {
                "x-studio": "1",
                "x-studio-window": api.window_key,
                "x-workspace": str(root),
            }
        )
        yield w, cid, client
    for j in list(tasks.active.values()):
        if j.w.root == root:
            j.cancel()
            wait(w, j.data["params"]["run_id"])


def post(client, path, body):
    r = client.post("/api/work/" + path, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def draft(studio, text="Lan: Chào mẹ.\nMẹ: Chào con!"):
    w, cid, client = studio
    w.mutate(
        lambda p, c: setattr(c, "render", RenderSettings(width=320, height=180, fps=12))
    )
    return post(client, "project/quick-draft", {"chapter_id": cid, "idea": text})


def wait(w, ident, timeout=150):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        row = orchestrator.get(w, ident)
        with tasks.guard:
            active = any(
                j.data["params"].get("run_id") == ident for j in tasks.active.values()
            )
        if not active and row["status"] not in orchestrator.LIVE:
            return row
        time.sleep(0.05)
    pytest.fail(str(row))


def run(studio, kind="quick_create", **opts):
    _w, cid, client = studio
    return post(client, "runs", dict(chapter_id=cid, kind=kind, **opts))


@pytest.fixture
def fast_voice(monkeypatch):
    calls = []

    def speak(self, path, text, voice, **opts):
        calls.append(text)
        signal = (np.sin(np.arange(24000) * 0.055) * 4200).astype("<i2")
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 24000, len(signal), "NONE", ""))
            f.writeframes(signal.tobytes())
        return {}

    monkeypatch.setattr(media.vieneu.Worker, "speak", speak)
    monkeypatch.setattr(
        captions, "align", lambda job, req: {"revision": req["expected_revision"]}
    )
    return calls


def test_empty_and_draft(studio):
    _w, cid, client = studio
    view = client.get(f"/api/work/guide/{cid}").json()
    assert view["state"] == "empty_idea" and view["active_run"] is None
    result = draft(studio, "Lan: Con về rồi.\nMẹ: Vào nhà đi!\n\nĐêm dần buông.")
    ch = result["content"]["chapters"][cid]
    assert [l["speaker"] for l in ch["segments"][0]["lines"]] == ["Lan", "Mẹ"]
    assert len(ch["storyboard"]) == 2 and len({s["id"] for s in ch["segments"]}) == 2
    assert result["guide"]["affected"]["missing_visuals"] == 2
    assert (
        client.get("/api/status").json()["recent"][0]["recent_summary"]["scene_count"]
        == 2
    )


def test_run_edit_export_scope_and_stream(studio, fast_voice, monkeypatch, tmp_path):
    w, cid, client = studio
    draft(studio)
    initial = run(studio, idempotency_key="one")
    assert run(studio, idempotency_key="one")["id"] == initial["id"]
    completed = wait(w, initial["id"])
    assert completed["status"] == "completed", completed
    assert run(studio, idempotency_key="one")["id"] == initial["id"]
    assert (
        client.get("/api/work/runs").json()[0]["completed_steps"]
        == completed["total_steps"]
    )
    assert (
        client.get("/api/work/runs/" + initial["id"]).json()["remaining_targets"] == []
    )
    view = client.get(f"/api/work/guide/{cid}").json()
    assert view["state"] == "ready_to_review_export", view
    export = view["last_export"]
    assert (
        export["playable"]
        and export["duration_sec"] > 0
        and export["integrity"] == "VALID"
    )
    chunk = client.get(export["mp4_url"], headers={"range": "bytes=5-13"})
    assert chunk.status_code == 206 and len(chunk.content) == 9
    for name in ("%2e%2e%2fproject.json", "nested%2ffile.mp4", "secret.txt"):
        assert client.get("/api/work/output/file/" + name).status_code in (400, 404)
    escaped = w.path("output/escape.mp4")
    escaped.symlink_to(tmp_path / "other.mp4")
    assert client.get("/api/work/output/file/escape.mp4").status_code == 400
    escaped.unlink()
    assert view["draft_placeholders"] and export["draft_placeholders"]
    assert view["status_label"] == "Bản nháp có hình tạm"
    assert completed["output_bundle"]["draft_placeholders"] is True
    rejected = client.post("/api/work/qa/approve", json={"chapter_id": cid, "gate_id": "final_release"})
    assert rejected.status_code == 400 and rejected.json()["error_code"] == "draft_placeholders"
    _p, c, _rev = w.load()
    card = next(a for a in c.assets if a.source == "local_scene_art")
    assert card.parameters["lifecycle_status"] == "candidate"
    assert card.parameters["style_id"] == "draft-local-card"
    seg = c.chapters[cid].segments[0]
    first, other = seg.lines
    active = media.selected_speech(c)
    sibling = active[cid, other.id]
    original = w.asset_path(sibling).read_bytes()
    candidate = sibling.model_copy(deep=True)
    candidate.id = storage.uid()
    candidate.parameters["lifecycle_status"] = "candidate"
    w.mutate(lambda p, c: c.assets.append(candidate))
    row = client.get(f"/api/work/guide/{cid}").json()
    assert (
        row["scenes"][0]["voiced_count"] == 2
        and row["affected"]["pending_candidates"] == 1
    )
    assert media.selected_speech(w.load()[1])[cid, other.id].id == sibling.id

    def add_chapter(p, c):
        p.chapters.append(ChapterRef(id="other", title="Chương sau"))
        c.chapters["other"] = Chapter()

    w.mutate(add_chapter)
    assert not client.get("/api/work/guide/other").json()["last_export"]["exists"]
    body = {
        "chapter_id": cid,
        "segment_id": seg.id,
        "line_id": first.id,
        "text": "Con mới về.",
        "speed": 1.25,
        "emotion": "vui",
        "pause_after_ms": 450,
        "expected_revision": w.load()[2],
    }
    result = post(client, "line/update", body)
    assert result["guide"]["state"] == "draft_changed"
    assert result["guide"]["last_export"]["playable"]
    assert result["guide"]["affected"]["stale_voices"] == 1
    conflict = client.post("/api/work/line/update", json=body)
    assert (
        conflict.status_code == 409
        and conflict.json()["error_code"] == "revision_conflict"
    )
    summary = client.get("/api/status").json()["recent"][0]["recent_summary"]
    assert summary["has_export"] and summary["draft_changed"]
    paused = wait(w, run(studio, "update_changed")["id"])
    assert paused["paused_reason"] == "candidate_review"
    assert guide.project(w, cid)["active_run"]["id"] == paused["id"]
    promote_and_resume(studio, paused)
    assert fast_voice == ["Chào mẹ.", "Chào con!", "Con mới về."]
    ch = w.load()[1].chapters[cid]
    assert [l.id for l in ch.segments[0].lines] == [first.id, other.id]
    assert (
        ch.segments[0].id == seg.id and original == w.asset_path(sibling).read_bytes()
    )
    assert (
        next(
            cl.speed
            for cl in ch.timeline.clips
            if cl.line_id == first.id and cl.track == "A2"
        )
        == 1.25
    )
    assert media.selected_speech(w.load()[1])[cid, other.id].id == sibling.id
    with monkeypatch.context() as mp:
        mp.setattr(media, "filehash", lambda *a: pytest.fail("hashed media on home"))
        card = client.get("/api/status").json()["recent"][0]["recent_summary"]
        assert card["has_export"] and not card["draft_changed"] and client.get(card["cover_url"]).status_code == 200
    current = guide.project(w, cid)["last_export"]
    w.path("output/" + current["file_name"]).write_bytes(b"damaged")
    damaged = guide.project(w, cid)
    assert damaged["state"] == "damaged" and not damaged["last_export"]["playable"]
    w.path("output/" + current["file_name"]).unlink()
    assert not client.get("/api/status").json()["recent"][0]["recent_summary"]["has_export"]


def test_real_local_pipeline_smoke(studio):
    w, _cid, _client = studio
    if (
        not media.vieneu.installed()
        or not captions.whisper_model()
        or not shutil.which("melt")
    ):
        pytest.skip(
            "Offline voice, alignment models and MLT required for production smoke"
        )
    draft(studio, "Trời đã sáng.")
    completed = wait(w, run(studio)["id"], timeout=240)
    assert completed["status"] == "completed", completed
    manifest = completed["output_bundle"]
    assert (
        manifest["schema_version"] == 2
        and manifest["valid"]
        and manifest["input_git_commit"]
    )
    assert set(manifest["deliverables"]) == {"mp4", "wav", "srt", "kdenlive"}
    assert manifest["sidecars"]["kdenlive_subtitle_ass"]["cues"] >= 1
    for entry in [*manifest["deliverables"].values(), *manifest["sidecars"].values()]:
        assert media.filehash(w.path(entry["path"])) == entry["sha256"]
    voice = next(iter(media.selected_speech(w.load()[1]).values()))
    assert voice.source == "vieneu" and voice.parameters["alignment"]["cache_key"]


def proposal(w, cid, value, **params):
    tid = storage.uid()
    revision = w.load()[2]
    w.set_local(
        "tasks/" + tid,
        {
            "id": tid,
            "created": storage.now(),
            "kind": "agent",
            "status": "completed",
            "params": {"role": "story", **params},
            "result": {"chapter_id": cid, "proposal": value, "revision": revision},
        },
    )
    return tid, {"revision": revision, "proposal": value}


def test_preview_accept_scoped_undo_and_conflict(studio):
    w, cid, client = studio
    d = draft(studio)
    seg = d["content"]["chapters"][cid]["segments"][0]
    first, second = seg["lines"]
    original = first["text"]
    first["text"] = "Trời đẹp quá."
    value = {"segments": [seg], "reply": "Sửa lời đầu."}
    tid, body = proposal(w, cid, value, segment_id=seg["id"])
    base = f"task/{tid}"
    preview = client.get("/api/work/" + base + "/changes").json()
    assert preview["task_id"] == tid and preview["revision"] == body["revision"]
    assert w.load()[2] == body["revision"]
    assert preview["changes"][0]["before"] == original
    assert preview["changes"][0]["after"] == first["text"]
    assert preview["changes"][0]["speaker"] == "Lan"
    assert post(client, base + "/accept", body)["undo_available"]

    assert guide.project(w, cid)["undoable_task_id"] == tid

    def change(line, text):
        return post(
            client,
            "line/update",
            {
                "chapter_id": cid,
                "segment_id": seg["id"],
                "line_id": line["id"],
                "text": text,
            },
        )

    change(second, "Thay đổi riêng.")
    undone = post(client, base + "/undo", {})
    lines = undone["content"]["chapters"][cid]["segments"][0]["lines"]
    assert [l["text"] for l in lines] == [original, "Thay đổi riêng."]
    assert w.local("receipts/" + tid, {})["undone"]
    assert not guide.project(w, cid)["undoable_task_id"]
    tid, body = proposal(w, cid, value, segment_id=seg["id"])
    post(client, f"task/{tid}/accept", body)
    change(first, "Giữ bản sửa mới.")
    r = client.post(f"/api/work/task/{tid}/undo")
    assert r.status_code == 409 and r.json()["error_code"] == "undo_conflict"
    assert w.load()[1].chapters[cid].segments[0].lines[0].text == "Giữ bản sửa mới."


def test_versions_protect_dirty_draft_and_quota(studio):
    w, _cid, client = studio
    target = client.get("/api/work/versions").json()[0]
    assert target["is_current"] and target["created_at"] and not target["has_export"]
    draft(studio, "Gió thổi qua cửa.")

    def modify(p, c):
        c.metadata.idea = "Sửa chưa lưu"
        c.production.native_attempts["s1"] = 2

    w.mutate(modify)
    ledger = w.local("quota-ledger", {})
    restored = post(client, "versions/restore", {"id": target["id"]})
    assert restored["workspace"]["content"]["metadata"]["idea"] == ""
    assert restored["guide"]["state"] == "empty_idea"
    assert w.local("quota-ledger", {})["native_attempts"] == ledger["native_attempts"]
    assert any(
        "truoc khi khoi phuc" in r["subject"] for r in git_service.history(w.root)
    )
    assert not git_service.has_remotes(w.root)


def test_cancel_resume_and_orphan_recovery(studio, fast_voice, monkeypatch):
    w, cid, client = studio
    draft(studio)
    entered = threading.Event()
    original = media.vieneu.Worker.speak

    def pause(worker, *args, **kwargs):
        if fast_voice:
            entered.set()
            assert worker.job.stop.wait(10)
            worker.job.check()
        return original(worker, *args, **kwargs)

    monkeypatch.setattr(media.vieneu.Worker, "speak", pause)
    row = run(studio)
    assert entered.wait(10)
    conflict = client.post(
        "/api/work/runs", json={"kind": "quick_create", "chapter_id": cid}
    )
    assert conflict.json()["error_code"] == "active_job_busy"
    assert guide.project(w, cid)["state"] == "running"
    post(client, f"runs/{row['id']}/cancel", {})
    cancelled = wait(w, row["id"])
    assert cancelled["status"] == "cancelled" and len(fast_voice) == 1
    monkeypatch.setattr(media.vieneu.Worker, "speak", original)
    resumed = post(client, f"runs/{row['id']}/resume", {})
    assert wait(w, resumed["id"])["status"] == "completed"
    assert len(fast_voice) == 2
    cancelled.update(id=storage.uid(), status="running")
    w.set_local("runs/" + cancelled["id"], cancelled)
    orchestrator.recover(w)
    assert orchestrator.get(w, cancelled["id"])["status"] == "interrupted"


def test_publication_revision_guard(studio, fast_voice, monkeypatch):
    w, cid, _client = studio
    draft(studio)
    assert wait(w, run(studio)["id"])["status"] == "completed"
    old = {p.name: p.read_bytes() for p in w.path("output").glob("*") if p.is_file()}
    original = api.kdenlive.export_project

    def concurrent_edit(*args, **kwargs):
        result = original(*args, **kwargs)
        w.mutate(
            lambda p, c: setattr(
                c.chapters[cid].segments[0].lines[0], "text", "Lời mới."
            )
        )
        return result

    monkeypatch.setattr(api.kdenlive, "export_project", concurrent_edit)
    failed = wait(w, run(studio, "update_changed")["id"])
    assert (
        failed["status"] == "draft_changed"
        and failed["error"]["error_code"] == "revision_conflict"
    )
    assert {
        p.name: p.read_bytes() for p in w.path("output").glob("*") if p.is_file()
    } == old
    assert guide.project(w, cid)["last_export"]["playable"]


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("Đã đạt hạn mức ảnh.", "quota_exhausted"),
        ("Cần kết nối AI Agent trước khi tạo nội dung.", "provider_unavailable"),
        ("Chưa cài đủ VieNeu v3 Turbo và mô hình cục bộ.", "missing_voice_engine"),
        ("Tệp đã thay đổi.", "revision_conflict"),
        ("Thiếu tệp đầu ra MP4.", "damaged_export"),
        ("Tệp đã bị chỉnh sửa bên ngoài.", "external_edit_conflict"),
        ("Chưa có phân đoạn hoặc lời đọc phù hợp.", "missing_scenes_lines"),
        ("FFmpeg gặp lỗi.", "render_failure"),
        ("Hãy chờ hoặc hủy tác vụ đang chạy.", "active_job_busy"),
        ("Đường dẫn không hợp lệ.", "invalid_path"),
    ],
)
def test_friendly_errors(message, code):
    data = ux_errors.translate(message)
    assert data["error"] == message and data["error_code"] == code
    assert all(
        data[k]
        for k in ("user_title", "user_message", "recovery_label", "recovery_action")
    )


def test_directed_line_edit_clears_old_spoken_phrases(studio):
    from backend.models import PhraseDirection, VoiceDirection

    w, cid, client = studio
    draft(studio)

    def direct(p, c):
        line = c.chapters[cid].segments[0].lines[0]
        line.direction = VoiceDirection(
            delivery="nhẹ", phrases=[PhraseDirection(text=line.text)]
        )

    _, c, rev = w.mutate(direct)
    seg = c.chapters[cid].segments[0]
    result = post(
        client,
        "line/update",
        {
            "chapter_id": cid,
            "segment_id": seg.id,
            "line_id": seg.lines[0].id,
            "text": "Con ở đây.",
            "expected_revision": rev,
        },
    )
    line = result["content"]["chapters"][cid]["segments"][0]["lines"][0]
    assert line["direction"]["phrases"] == [] and line["direction"]["delivery"] == "nhẹ"


def test_corrupt_manifest_and_unapproved_only_slot(studio, tmp_path):
    w, cid, client = studio
    draft(studio)
    seg = w.load()[1].chapters[cid].segments[0]
    path = tmp_path / "take.wav"
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 8000, 8000, "NONE", ""))
        f.writeframes(bytes(16000))
    a = media.register(
        w,
        path,
        "dialogue",
        "Bản thử",
        "import",
        chapter_id=cid,
        segment_id=seg.id,
        line_id=seg.lines[0].id,
        parameters={"lifecycle_status": "candidate"},
    )
    w.mutate(lambda p, c: c.assets.append(a))
    assert guide.project(w, cid)["affected"]["missing_voices"] == 2
    assert guide.project(w, cid)["scenes"][0]["active_voice_line_ids"] == []
    w.path("output/bundle-manifest.json").write_text("{", encoding="utf-8")
    assert client.get("/api/work/read").status_code == 200
    row = client.get(f"/api/work/guide/{cid}").json()
    assert row["state"] == "damaged" and not row["last_export"]["playable"]


def test_selected_proposal_preview_and_undo_dependency_guard(studio):
    from backend.models import Segment, Shot

    w, cid, client = studio
    draft(studio, "Trời xanh. Chim hót.")
    tid, body = proposal(w, cid, {"reply": "Tinh chỉnh", "manuscript": "Mưa rơi."})
    task = w.local("tasks/" + tid, {})
    task["result"]["selection"] = "Chim hót."
    w.set_local("tasks/" + tid, task)
    cards = client.get(f"/api/work/task/{tid}/changes").json()["changes"]
    assert cards[0]["after"] == "Trời xanh. Mưa rơi."
    post(client, f"task/{tid}/accept", body)
    assert (
        post(client, f"task/{tid}/undo", {})["content"]["chapters"][cid]["manuscript"]
        == "Trời xanh. Chim hót."
    )
    ch = w.load()[1].chapters[cid]
    new = Segment(title="Sân nhà")
    tid, body = proposal(
        w,
        cid,
        {
            "reply": "Thêm cảnh",
            "segments": [ch.segments[0].model_dump(), new.model_dump()],
        },
    )
    post(client, f"task/{tid}/accept", body)
    w.mutate(lambda p, c: c.chapters[cid].storyboard.append(Shot(segment_id=new.id)))
    assert client.post(f"/api/work/task/{tid}/undo").status_code == 409
    assert new.id in [s.id for s in w.load()[1].chapters[cid].segments]


def test_existing_only_resume_and_synthesis_revision_conflict(
    studio, fast_voice, monkeypatch
):
    w, cid, client = studio
    draft(studio, "Trời sáng.")
    row = wait(w, run(studio, visual_mode="existing_only")["id"])
    assert row["status"] == "paused" and len(fast_voice) == 1
    assert not w.path("output/bundle-manifest.json").exists()
    seg = w.load()[1].chapters[cid].segments[0]
    update = {"chapter_id": cid, "segment_id": seg.id, "line_id": seg.lines[0].id}
    post(client, "line/update", {**update, "text": "Trời mưa."})
    original = media.vieneu.Worker.speak

    def synth(worker, *args, **kwargs):
        value = original(worker, *args, **kwargs)
        w.mutate(
            lambda p, c: setattr(
                c.chapters[cid].segments[0].lines[0], "text", "Trời tạnh."
            )
        )
        return value

    monkeypatch.setattr(media.vieneu.Worker, "speak", synth)
    row = wait(w, run(studio, "update_changed")["id"])
    assert (
        row["status"] == "draft_changed"
        and row["error"]["error_code"] == "revision_conflict"
    )
    assert len(w.load()[1].assets) == 1
    assert not w.path("output/bundle-manifest.json").exists()


def test_home_idea_creates_workspace_from_folder_grant(studio, tmp_path, monkeypatch):
    _, _, client = studio
    folder = tmp_path / "home-film"
    folder.mkdir()
    monkeypatch.setattr(api, "workspace", None)
    monkeypatch.setattr(api, "lease", None)
    monkeypatch.setattr(api, "choose", lambda _: str(folder))
    grant = client.post("/api/pick", json={"kind": "folder"}).json()["grant"]
    try:
        result = post(
            client, "project/quick-draft", {"grant": grant, "idea": "Mưa trên mái nhà."}
        )
        assert (
            result["path"] == str(folder)
            and result["guide"]["scenes"][0]["line_count"] == 1
        )
        assert git_service.is_repo(folder)
    finally:
        if api.lease:
            api.lease.release()


def test_resume_saved_candidate_without_resynthesis(studio, fast_voice, monkeypatch):
    w, cid, client = studio
    draft(studio, "Gió nổi lên.")
    assert wait(w, run(studio)["id"])["status"] == "completed"
    segment = w.load()[1].chapters[cid].segments[0]
    post(
        client,
        "line/update",
        {
            "chapter_id": cid,
            "segment_id": segment.id,
            "line_id": segment.lines[0].id,
            "text": "Gió lặng rồi.",
        },
    )
    original_id = media.selected_speech(w.load()[1])[cid, segment.lines[0].id].id
    row = wait(w, run(studio, "update_changed")["id"])
    assert row["status"] == "paused" and row["paused_reason"] == "candidate_review"
    assert row["stage_label"] == "Chờ bạn nghe và chọn bản thu mới"
    # Retrying before the creator chooses never spends another synthesis or swaps the slot.
    post(client, f"runs/{row['id']}/resume", {})
    assert wait(w, row["id"])["paused_reason"] == "candidate_review"
    assert media.selected_speech(w.load()[1])[cid, segment.lines[0].id].id == original_id
    promote_and_resume(studio, row)
    assert len(fast_voice) == 2


def promote_and_resume(studio, row):
    w, cid, client = studio
    c = w.load()[1]
    old = media.selected_speech(c)[cid, row["review_line_id"]]
    replacement = next(a for a in c.assets if a.parameters.get("guided_run_id") == row["id"]
                       and a.parameters["lifecycle_status"] == "candidate")
    res = post(client, f"assets/{replacement.id}/promote", {"supersedes": old.id, "remove_superseded": False})
    assert res["workspace"]["revision"] == w.load()[2]
    assert media.selected_speech(w.load()[1])[cid, old.line_id].id == replacement.id
    assert w.asset_path(old).is_file()
    post(client, f"runs/{row['id']}/resume", {})
    done = wait(w, row["id"])
    assert done["status"] == "completed", done


def wait_task(w, tid):
    with tasks.guard:
        job = tasks.active.get(tid)
    if job:
        assert job.finished.wait(20)
    return w.local("tasks/" + tid, {})


@pytest.mark.parametrize("speaker,pause_ms", [("narrator", 460), ("mother-mimic", 2900)])
def test_line_recording_preserves_speaker_timing_and_active_take(studio, fast_voice, monkeypatch, speaker, pause_ms):
    w, cid, client = studio
    draft(studio, "Con về rồi.")
    ch = w.load()[1].chapters[cid]
    seg = ch.segments[0]
    target = dict(chapter_id=cid, segment_id=seg.id, line_id=seg.lines[0].id)
    w.mutate(lambda p, c: c.voices.update({speaker: Voice(vieneu_voice="Thiền Tâm Đức")}))
    post(client, "line/update", {**target, "speaker": speaker, "pause_after_ms": pause_ms})
    post(client, "line/update", {**target, "text": "Con vừa về."})
    stored = w.load()[1].chapters[cid].segments[0].lines[0]
    assert (stored.speaker, stored.pause_ms) == (speaker, pause_ms)
    synth = media.vieneu.Worker.speak

    def speak(worker, path, text, voice, **opts):
        assert voice == "Thiền Tâm Đức" and text == "Con vừa về."
        return synth(worker, path, text, voice, **opts)

    monkeypatch.setattr(media.vieneu.Worker, "speak", speak)
    body = {**target, "kind": "media", "media": "speech", "provider": "vieneu"}
    ids = []
    for first, expected in ((True, "approved"), (False, "candidate")):
        tid = post(client, "task", {**body, "auto_promote": first})["id"]
        task = wait_task(w, tid)
        assert task["status"] == "completed", task
        aid, = task["result"]["assets"]
        ids.append(aid)
        c = w.load()[1]
        asset = next(a for a in c.assets if a.id == aid)
        assert asset.parameters["lifecycle_status"] == expected
        assert asset.model_dump(include=set(target)) == target
        assert media.selected_speech(c)[cid, stored.id].id == ids[0]
    post(client, f"assets/{ids[1]}/promote", {"supersedes": ids[0], "remove_superseded": False})
    assert media.selected_speech(w.load()[1])[cid, stored.id].id == ids[1]

    def offline(*args, **kwargs):
        raise storage.Waiting("Chưa cài đủ VieNeu.")
    monkeypatch.setattr(media.vieneu.Worker, "speak", offline)
    task = wait_task(w, post(client, "task", {**body, "auto_promote": False})["id"])
    assert task["status"] == "waiting" and task["error_code"] == "missing_voice_engine"
    assert media.selected_speech(w.load()[1])[cid, stored.id].id == ids[1]


def test_atomic_shot_replace_preflight_and_rollback(studio, tmp_path, monkeypatch):
    w, cid, client = studio
    draft(studio, "Mưa ngoài hiên.\n\nĐèn sáng lên.")
    first, second = w.load()[1].chapters[cid].storyboard

    def image_grant(name, color):
        path = tmp_path / (name + ".png")
        Image.new("RGB", (64, 36), color).save(path)
        monkeypatch.setitem(api.grants, name, ("media", path))
        return name

    target = dict(chapter_id=cid, segment_id=second.segment_id, shot_id=second.id)
    endpoint = "shot/replace-image"
    red = image_grant("red", "red")
    old = post(client, endpoint, {**target, "grant": red, "expected_revision": w.load()[2]})
    old_id = old["workspace"]["content"]["chapters"][cid]["storyboard"][1]["asset_id"]

    def share(p, c):
        ch = c.chapters[cid]
        ch.storyboard[0].asset_id = old_id
        ch.storyboard[1].description = "Đèn đã tắt."
    w.mutate(share)
    view = guide.project(w, cid)
    preview = view["update_preview"]
    assert preview["stale_visuals"] == 2 and preview["missing_visuals"] == 0
    assert preview["missing_voices"] == 2 and preview["stale_voices"] == 0
    assert preview["needs_visual_attention"] and preview["first_blocked_scene_id"] == first.segment_id
    assert preview["first_blocked_scene_title"] == view["scenes"][0]["title"]
    assert not orchestrator.history(w)
    blue = image_grant("blue", "blue")
    revision = w.load()[2]
    body = {**target, "grant": blue, "expected_revision": revision}
    conflict = client.post("/api/work/" + endpoint, json={**body, "expected_revision": "old"})
    assert conflict.status_code == 409 and w.load()[2] == revision
    before = set(w.root.glob("visual/**/*.png"))
    def fail_checkpoint(*args, **kwargs):
        raise storage.StudioError("Git checkpoint failed")
    with monkeypatch.context() as patch:
        patch.setattr(w, "checkpoint", fail_checkpoint)
        for grant in (blue, red):
            failed = client.post("/api/work/" + endpoint, json={**body, "grant": grant})
            assert failed.status_code == 400 and w.load()[2] == revision
            assert set(w.root.glob("visual/**/*.png")) == before
    replaced = post(client, endpoint, body)
    assert replaced["guide"]["revision"] == replaced["workspace"]["revision"] == w.load()[2]
    c = w.load()[1]
    a, b = c.chapters[cid].storyboard
    assert a.asset_id == old_id and b.asset_id != old_id
    replacement = next(asset for asset in c.assets if asset.id == b.asset_id)
    assert replacement.parameters["supersedes"] == old_id
    assert git_service.file_in_history(w.root, replacement.path)


@pytest.mark.parametrize("remaining,launched", [(None, False), (0.04, False), (0.05, True)])
def test_agy_story_dispatch_checks_live_allowance(studio, monkeypatch, tmp_path, remaining, launched):
    w, cid, client = studio
    agents = api.agents
    monkeypatch.setattr(agents, "DATA", tmp_path / "agent-data")
    storage.patch_prefs(connections={"agy": {"ready": True, "installed": True}})
    calls = []
    def quota():
        calls.append("quota")
        if remaining is None:
            raise OSError("offline")
        return [{"group": "Gemini Models", "remaining": value} for value in (1, remaining)]
    def process(self, argv, **kwargs):
        assert argv[0] == "agy" and not json.loads(argv[argv.index("--settings") + 1])["useG1Credits"]
        calls.append("launch")
        kwargs["line"](json.dumps({"event": "result", "result": {
            "status": "SUCCESS", "conversation_id": "fixture", "structured_output": {"reply": "Đã xem."},
        }}))
        return 0
    monkeypatch.setattr(agents, "agy_quota", quota)
    monkeypatch.setattr(tasks.Job, "process", process)
    tid = post(client, "task", {"chapter_id": cid, "kind": "agent", "role": "story",
                                "provider": "agy", "model": "gemini", "instruction": "Xem lại câu."})["id"]
    row = wait_task(w, tid)
    if launched:
        assert calls == ["quota", "launch"] and row["status"] == "completed", row
    else:
        assert calls == ["quota"] and row["status"] == "waiting", row
        assert row["error_code"] == "quota_exhausted" and row["recovery_action"] == "review_quota"


def test_reveal_confines_folder_and_version_restore_selects_surviving_chapter(studio, monkeypatch):
    w, cid, client = studio
    target = client.get("/api/work/versions").json()[0]["id"]
    def add(p, c):
        p.chapters.append(ChapterRef(id="episode2", title="Tập hai"))
        c.chapters["episode2"] = Chapter()
    w.mutate(add)
    res = post(client, "versions/restore", {"id": target, "chapter_id": "episode2", "expected_revision": w.load()[2]})
    assert res["guide"]["chapter_id"] == cid
    assert set(res["workspace"]["content"]["chapters"]) == {cid}
    w.path("output").mkdir(exist_ok=True)
    w.path("output/movie.mp4").touch()
    opened = []
    with monkeypatch.context() as patch:
        patch.setattr(api.subprocess, "Popen", lambda argv, **kw: opened.append(argv[-1]))
        for path in ("output/movie.mp4", "output", ""):
            post(client, "reveal", {"path": path})
        assert client.post("/api/work/reveal", json={"path": "../outside"}).status_code == 400
    assert opened == [str(w.path("output")), str(w.path("output")), str(w.root)]


def test_creator_ui_contracts_match_server_actions():
    # Browser interaction is covered by the host Playwright journey. These cross-language
    # checks also run in headless installations without a browser.
    src = Path(__file__).resolve().parents[1] / "frontend/src/creator"
    movie = (src / "MovieWorkspace.tsx").read_text()
    inspector = (src / "SceneInspector.tsx").read_text()
    assistant = (src / "CreatorAssistant.tsx").read_text()
    focus = (src / "usePanelFocus.ts").read_text()
    actions = set(get_args(ux_errors.RecoveryAction))
    assert {row[-1] for row in ux_errors.RULES} <= actions
    for action in actions:
        assert f"case '{action}':" in movie
    assert 'value={sp.id}>{sp.label}' in inspector and 'type="number"' in inspector
    assert 'displaySpeaker(line.speaker, workspace)' in next(row for row in movie.splitlines() if 'Nghe câu của' in row)
    assert 'diff.task_id === reviewTask.id' in assistant and 'diff.revision === workspace.revision' in assistant
    assert 'disabled={applying || diffLoading || !currentDiff}' in assistant and 'id !== request.current' in assistant
    assert 'onChangeChapter(nextG.chapter_id)' in movie and 'onChangeSegment(nextW.content.chapters[nextG.chapter_id]' in movie
    assert 'draft={lineDrafts[draftKey(inspectLineId)]}' in movie and "'beforeunload'" in movie
    assert 'usePanelFocus(onClose)' in inspector and 'usePanelFocus(onClose)' in assistant
    assert 'stage.inert = compact.matches' in focus and 'trigger.focus()' in focus


def test_selected_agy_pool_needs_its_own_and_shared_windows():
    ready = api.agents.agy_allowance_ready
    shared = {"group": "Global", "remaining": 1}
    pool = {"group": "Gemini Models", "remaining": 0.05}
    assert not ready([shared], "gemini-pro")
    assert not ready([pool, {**shared, "remaining": 0.04}], "gemini-pro")
    assert ready([pool, shared, {"group": "Claude Models", "remaining": 0}], "gemini-pro")


def test_manual_rerecord_uses_local_preset_and_existing_only_keeps_art(studio, fast_voice, monkeypatch, tmp_path):
    w, cid, client = studio
    draft(studio, "Mây trắng.")
    seg = w.load()[1].chapters[cid].segments[0]
    line = seg.lines[0]
    shot = w.load()[1].chapters[cid].storyboard[0]
    target = {"chapter_id": cid, "segment_id": seg.id}
    picture = tmp_path / "sky.png"
    Image.new("RGB", (80, 45), "blue").save(picture)
    monkeypatch.setitem(api.grants, "sky", ("media", picture))
    post(client, "shot/replace-image", {**target, "shot_id": shot.id, "grant": "sky", "expected_revision": w.load()[2]})
    assert wait(w, run(studio)["id"])["status"] == "completed"
    view = guide.project(w, cid)
    assert not view["draft_placeholders"] and not view["last_export"]["draft_placeholders"]
    post(client, "qa/approve", {"chapter_id": cid, "gate_id": "final_release"})
    assigned = w.load()[1].chapters[cid].storyboard[0].asset_id
    original = media.selected_speech(w.load()[1])[cid, line.id]
    speak = media.vieneu.Worker.speak
    monkeypatch.setattr(media.vieneu, "installed", lambda: {"voices": {"Trúc Ly": {}}})

    def strict_speak(worker, path, text, voice, **opts):
        assert voice == "Trúc Ly"
        return speak(worker, path, text, voice, **opts)
    monkeypatch.setattr(media.vieneu.Worker, "speak", strict_speak)
    result = wait_task(w, post(client, "task", {
        **target, "kind": "media", "provider": "vieneu", "media": "speech",
        "line_id": line.id, "auto_promote": False,
    })["id"])
    assert result["status"] == "completed"
    assert media.selected_speech(w.load()[1])[cid, line.id].id == original.id
    w.mutate(lambda p, c: setattr(c.chapters[cid].storyboard[0], "description", "Trời mưa."))
    preflight = guide.project(w, cid)["update_preview"]
    assert preflight["stale_visuals"] == 1 and preflight["first_blocked_shot_id"] == shot.id
    blocked = wait(w, run(studio, "update_changed")["id"])
    assert blocked["status"] == "paused" and blocked["error"]["recovery_action"] == "choose_file"
    assert guide.project(w, cid)["active_run"]["id"] == blocked["id"]
    kept = wait(w, run(studio, "update_changed", include_visuals=False, visual_mode="existing_only")["id"])
    assert kept["status"] == "completed", kept
    assert w.load()[1].chapters[cid].storyboard[0].asset_id == assigned
    final_view = guide.project(w, cid)
    assert final_view["last_export"]["playable"]
    # Completed run must supersede the older paused run so Resume never resurrects.
    assert final_view["active_run"] is None


def test_round2_placeholder_hash_guard_and_zero_byte_home_export(studio, fast_voice, monkeypatch, tmp_path):
    w, cid, client = studio
    draft(studio, "Cảnh một.")
    assert wait(w, run(studio)["id"])["status"] == "completed"
    _, c, rev = w.load()
    shot = c.chapters[cid].storyboard[0]
    placeholder = next(a for a in c.assets if a.id == shot.asset_id)
    dup = tmp_path / "copied-placeholder.png"
    dup.write_bytes(w.asset_path(placeholder).read_bytes())
    monkeypatch.setitem(api.grants, "dup-placeholder", ("media", dup))
    res = client.post(
        "/api/work/shot/replace-image",
        json={
            "chapter_id": cid,
            "segment_id": shot.segment_id,
            "shot_id": shot.id,
            "grant": "dup-placeholder",
            "expected_revision": rev,
        },
    )
    assert res.status_code == 400
    assert "hình tạm" in res.json()["error"].lower()
    # Zero-byte MP4 must never advertise playback on Home.
    mp4_rel = json.loads((w.root / "output/bundle-manifest.json").read_text())["deliverables"]["mp4"]["path"]
    (w.root / mp4_rel).write_bytes(b"")
    summary = guide.recent_summary({"path": str(w.root), "id": w.load()[0].id}, 0)
    assert summary["has_export"] is False
