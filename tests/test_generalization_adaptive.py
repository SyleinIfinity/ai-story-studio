"""Comprehensive tests for General-Purpose Video Production, Adaptive Pipeline & Bugs 8.1-8.10."""

import shutil
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import (
    api,
    captions,
    freshness,
    guide,
    kdenlive,
    media,
    naming,
    orchestrator,
    storage,
    story,
    tasks,
    timeline,
    visual_cards,
)
from backend.models import Metadata, RenderSettings


@pytest.fixture
def studio(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setattr(storage, "DATA", tmp_path / "settings")
    w = storage.Workspace(root).create("Dự án kiểm thử", kind="OneShot")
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


def _wait_run(w, ident, timeout=90):
    import time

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
    pytest.fail(f"Run timed out: {row}")


def _fast_voice(monkeypatch):
    calls = []

    def speak(self, path, text, voice, **opts):
        calls.append((text, voice))
        signal = (np.sin(np.arange(16000) * 0.04) * 3500).astype("<i2")
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 24000, len(signal), "NONE", ""))
            f.writeframes(signal.tobytes())
        return {}

    monkeypatch.setattr(media.vieneu.Worker, "speak", speak)
    monkeypatch.setattr(
        captions, "align", lambda job, req: {"revision": req["expected_revision"]}
    )
    return calls


def test_idea_mode_does_not_speak_raw_prompt_aloud(studio):
    w, cid, client = studio
    r = client.post(
        "/api/work/project/quick-draft",
        json={
            "chapter_id": cid,
            "idea": "Tạo một video ngắn 60 giây về tàu ngầm phát hiện tín hiệu lạ dưới đáy biển.",
            "input_mode": "idea",
            "content_type": "story",
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()
    ch = data["content"]["chapters"][cid]
    # Idea must NOT be turned directly into spoken lines!
    assert ch["segments"] == []
    assert data["content"]["metadata"]["idea"].startswith("Tạo một video ngắn")
    assert data["guide"]["state"] == "idea_needs_script"
    assert data["guide"]["primary_action"]["id"] == "develop_idea"


def test_educational_explainer_no_fictional_characters_and_editorial_cards(studio, monkeypatch):
    w, cid, client = studio
    calls = _fast_voice(monkeypatch)

    # Configure educational explainer via Creator Mode film settings API
    r_set = client.post(
        "/api/work/project/settings",
        json={
            "chapter_id": cid,
            "content_type": "explainer",
            "aspect_ratio": "16:9",
            "narration_mode": "narrator",
            "animation_mode": "off",
            "visual_style_preset": "editorial_infographic",
            "target_duration_sec": 35,
        },
    )
    assert r_set.status_code == 200, r_set.text
    assert r_set.json()["guide"]["production_profile"]["animation_mode"] == "off"

    # Quick-draft educational brief with "Bước 1: ..." headings (must NOT become character speakers!)
    brief = (
        "Bước 1: Ánh sáng mặt trời gồm nhiều màu sắc.\n"
        "Mỗi tia nắng chứa cả dải cầu vồng.\n\n"
        "Bước 2: Tán xạ Rayleigh trong khí quyển.\n"
        "Tia xanh tán xạ mạnh nên bầu trời có màu xanh."
    )
    r_draft = client.post(
        "/api/work/project/quick-draft",
        json={
            "chapter_id": cid,
            "manuscript": brief,
            "content_type": "explainer",
            "input_mode": "educational_brief",
        },
    )
    assert r_draft.status_code == 200, r_draft.text
    ch = r_draft.json()["content"]["chapters"][cid]
    assert len(ch["segments"]) == 2
    speakers = {ln["speaker"] for s in ch["segments"] for ln in s["lines"]}
    assert speakers == {"narrator"}
    assert r_draft.json()["content"]["characters"] == []

    # Shrink render dims for fast test execution and run guided pipeline
    w.mutate(lambda _p, c: setattr(c, "render", RenderSettings(width=640, height=360, fps=12)))
    r_run = client.post(
        "/api/work/runs",
        json={"chapter_id": cid, "kind": "quick_create", "visual_mode": "auto"},
    )
    assert r_run.status_code == 200, r_run.text
    done = _wait_run(w, r_run.json()["id"])
    assert done["status"] == "completed", done
    assert len(calls) > 0

    # Auto mode for explainer produces real editorial graphics (NOT draft placeholders!)
    g = client.get(f"/api/work/guide/{cid}").json()
    assert g["last_export"]["playable"] is True
    assert g["last_export"]["draft_placeholders"] is False
    # Therefore final_release QA approval succeeds cleanly!
    qa = client.post(
        "/api/work/qa/approve",
        json={"gate_id": "final_release", "chapter_id": cid, "scope": "bundle"},
    )
    assert qa.status_code == 200, qa.text


def test_vertical_9_16_silent_visual_only_pipeline(studio, monkeypatch):
    w, cid, client = studio
    calls = _fast_voice(monkeypatch)

    # Set 9:16 vertical silent video
    r_set = client.post(
        "/api/work/project/settings",
        json={
            "chapter_id": cid,
            "content_type": "visual_only",
            "aspect_ratio": "9:16",
            "narration_mode": "none",
            "animation_mode": "camera",
            "visual_style_preset": "editorial_infographic",
        },
    )
    assert r_set.status_code == 200, r_set.text
    c_now = r_set.json()["workspace"]["content"]
    assert (c_now["render"]["width"], c_now["render"]["height"]) == (1080, 1920)

    # Draft 2 visual beats with zero narration
    r_draft = client.post(
        "/api/work/project/quick-draft",
        json={
            "chapter_id": cid,
            "text": "Phố cổ lên đèn sau mưa\nHơi nóng từ gánh phở đêm bên tường rêu",
            "content_type": "visual_only",
            "input_mode": "visual_only",
            "narration_mode": "none",
        },
    )
    assert r_draft.status_code == 200, r_draft.text
    ch = r_draft.json()["content"]["chapters"][cid]
    assert len(ch["segments"]) == 2
    assert all(s["lines"] == [] for s in ch["segments"])

    # Downscale vertical canvas for fast test ffmpeg render, keeping exact 9:16 aspect
    w.mutate(lambda _p, c: setattr(c, "render", RenderSettings(width=270, height=480, fps=12)))
    r_run = client.post(
        "/api/work/runs",
        json={"chapter_id": cid, "kind": "quick_create", "visual_mode": "editorial_graphics"},
    )
    done = _wait_run(w, r_run.json()["id"])
    assert done["status"] == "completed", done
    # ZERO TTS calls should have happened!
    assert calls == []

    # Verify vertical MP4 & vertical-wrapped subtitles
    g = client.get(f"/api/work/guide/{cid}").json()
    assert g["last_export"]["playable"] is True
    assert g["last_export"]["duration_sec"] >= 6.0
    assert captions.max_line_for_canvas(1080, 1920) == 24
    assert captions.max_line_for_canvas(1080, 1080) == 32
    assert captions.max_line_for_canvas(1920, 1080) == 42


def test_creator_independence_voices_soundtrack_and_editorial_shot(studio):
    w, cid, client = studio
    client.post(
        "/api/work/project/quick-draft",
        json={"chapter_id": cid, "manuscript": "Minh: Xin chào.\nLan: Chào bạn."},
    )
    # 1. Assign voice in Creator Mode
    rv = client.post(
        "/api/work/voices/assign",
        json={"chapter_id": cid, "speaker": "Minh", "vieneu_voice": "Vĩnh", "speed": 1.05},
    )
    assert rv.status_code == 200, rv.text
    assert rv.json()["workspace"]["content"]["voices"]["Minh"]["vieneu_voice"] == "Vĩnh"

    # 2. Generate instant editorial graphic for shot in Creator Mode
    ch = rv.json()["workspace"]["content"]["chapters"][cid]
    shot = ch["storyboard"][0]
    rg = client.post(
        "/api/work/shot/generate-image",
        json={
            "chapter_id": cid,
            "segment_id": shot["segment_id"],
            "shot_id": shot["id"],
            "mode": "editorial_graphic",
            "prompt": "Minh và Lan gặp nhau ở bến tàu.",
        },
    )
    assert rg.status_code == 200, rg.text
    updated_shot = rg.json()["workspace"]["content"]["chapters"][cid]["storyboard"][0]
    assert updated_shot["asset_id"]

    # 3. Generate & adjust & remove local ambient soundtrack in Creator Mode
    rs = client.post(
        "/api/work/audio/soundtrack",
        json={"chapter_id": cid, "action": "generate_ambient", "mood": "calm", "volume": 0.18},
    )
    assert rs.status_code == 200, rs.text
    clips = rs.json()["workspace"]["content"]["chapters"][cid]["timeline"]["clips"]
    assert any(cl["track"] == "A5" and abs(cl["volume"] - 0.18) < 1e-6 for cl in clips)

    rs_vol = client.post(
        "/api/work/audio/soundtrack",
        json={"chapter_id": cid, "action": "volume", "volume": 0.32},
    )
    assert rs_vol.status_code == 200
    clips2 = rs_vol.json()["workspace"]["content"]["chapters"][cid]["timeline"]["clips"]
    assert any(cl["track"] == "A5" and abs(cl["volume"] - 0.32) < 1e-6 for cl in clips2)

    rs_rm = client.post(
        "/api/work/audio/soundtrack",
        json={"chapter_id": cid, "action": "remove"},
    )
    assert rs_rm.status_code == 200
    clips3 = rs_rm.json()["workspace"]["content"]["chapters"][cid]["timeline"]["clips"]
    assert not any(cl["track"] == "A5" for cl in clips3)


def test_style_negatives_and_neutral_defaults_and_naming():
    # Neutral defaults: no horror hardcode!
    meta = Metadata()
    assert meta.genre == ""
    assert meta.content_type == "story"
    assert meta.aspect_ratio == "16:9"

    # Photorealistic preset does NOT get 2D cel bans
    photo_meta = Metadata(visual_style_preset="cinematic_realistic")
    neg_photo = media.style_negatives_for(photo_meta)
    assert "no photorealism" not in neg_photo

    # 2D cel preset keeps cel bans
    cel_meta = Metadata(visual_style_preset="illustrated_2d")
    neg_cel = media.style_negatives_for(cel_meta)
    assert "no photorealism" in neg_cel

    # Naming slug does not secretly boost hardcoded character names
    slug = naming.compact_slug("Bản phân tích khoa học về ánh sáng mặt trời và bầu trời")
    assert "long" not in slug and "nuong" not in slug


def test_bug_8_6_historical_export_not_mutated_by_draft_placeholders(studio, monkeypatch):
    """Bug 8.6: Adding a draft placeholder later must NOT mark an older clean export as draft_placeholders=True."""
    w, cid, client = studio
    _fast_voice(monkeypatch)
    client.post(
        "/api/work/project/quick-draft",
        json={"chapter_id": cid, "manuscript": "Ánh bình minh lên trên mặt biển."},
    )
    w.mutate(lambda _p, c: setattr(c, "render", RenderSettings(width=320, height=180, fps=12)))
    # Export clean film with editorial_graphics (NOT placeholder)
    r_run = client.post(
        "/api/work/runs",
        json={"chapter_id": cid, "kind": "quick_create", "visual_mode": "editorial_graphics"},
    )
    done = _wait_run(w, r_run.json()["id"])
    assert done["status"] == "completed"
    g_before = client.get(f"/api/work/guide/{cid}").json()
    assert g_before["last_export"]["draft_placeholders"] is False

    # Now mutate working draft by attaching a placeholder slate to the shot (WITHOUT re-exporting)
    p, c, rev = w.load()
    shot_id = c.chapters[cid].storyboard[0].id
    dummy_job = SimpleNamespace(w=w, check=lambda: None)
    orchestrator.local_card(dummy_job, cid, shot_id, rev)

    # Historical export must STILL report draft_placeholders=False!
    g_after = client.get(f"/api/work/guide/{cid}").json()
    assert g_after["last_export"]["freshness"] == "STALE"
    assert g_after["last_export"]["draft_placeholders"] is False


def test_bug_8_8_and_8_9_melt_status_and_dirty_app_revision(studio, tmp_path):
    w, cid, client = studio
    # Bug 8.9: dirty repo includes '-dirty-' suffix
    rev = timeline._app_git_revision()
    assert rev
    # Bug 8.8: validate_project returns explicit melt_load_ok and melt_render_status
    missing = kdenlive.validate_project(tmp_path / "missing.kdenlive")
    assert missing["valid"] is False
    # Export a minimal valid Kdenlive project and verify explicit melt_load_ok + melt_render_status="not_run"
    kden = tmp_path / "min.kdenlive"
    kden.write_text('<mlt version="7.42.0"><profile width="320" height="180" frame_rate_num="24" frame_rate_den="1"/><playlist id="main_bin"><property name="xml_retain">1</property></playlist></mlt>', encoding="utf-8")
    res = kdenlive.validate_project(kden, run_melt=False)
    assert "melt_load_ok" in res
    assert res["melt_render_status"] == "not_run"


def test_lock_conflict_never_triggers_corrupt_repair_dialog(studio):
    """P0 bug caught in live Playwright UX testing: filelock.Timeout subclasses OSError and must NOT trigger repair!"""
    from filelock import FileLock

    w, cid, client = studio
    # Create a real snapshot version so the repair branch WOULD have fired if Timeout fell into OSError
    w.mutate(lambda p, c: setattr(p, "title", "Phim đang mở ở cửa sổ khác"))
    # Switch api.workspace off so /api/open tries to acquire open.lock fresh
    api.workspace = None
    if api.lease:
        api.lease.release()
        api.lease = None
    other_lock = FileLock(w.path(".studio/open.lock"), thread_local=False)
    other_lock.acquire(timeout=0)
    try:
        r = client.post("/api/open", json={"recent": str(w.root)})
        assert r.status_code == 400, r.text
        body = r.json()
        assert "repair" not in body
        assert "cửa sổ khác" in body.get("error", "")
    finally:
        other_lock.release()


def test_adversarial_fixes_develop_idea_ai_image_voice_style_and_timeline_idempotency(studio, monkeypatch):
    """Regression coverage for every P0/P1 bug caught by the Independent Adversarial Critic."""
    from backend import agents
    from backend.models import Voice

    w, cid, client = studio
    _fast_voice(monkeypatch)

    # P0 #1: develop-idea must invoke agents.execute (NOT missing agents.run) and return {"id": ...}
    executed = []
    monkeypatch.setattr(agents, "execute", lambda job, req: executed.append(req) or {"proposal": {"reply": "ok"}})
    r_idea = client.post(
        "/api/work/project/develop-idea",
        json={"chapter_id": cid, "idea": "Tàu ngầm khám phá đáy đại dương.", "provider": "agy"},
    )
    assert r_idea.status_code == 200, r_idea.text
    tid = r_idea.json()["id"]
    assert isinstance(tid, str) and tid
    # Wait briefly for background task to complete
    import time
    for _ in range(40):
        row = next((r for r in tasks.history(w) if r["id"] == tid), None)
        if row and row["status"] == "completed":
            break
        time.sleep(0.05)
    assert executed and executed[0]["role"] == "story"

    # P1 #5: existing-workspace quick-draft preserves visual_only input_mode when omitted in request
    r_vset = client.post(
        "/api/work/project/settings",
        json={"chapter_id": cid, "content_type": "visual_only", "narration_mode": "none", "aspect_ratio": "9:16"},
    )
    assert r_vset.status_code == 200
    r_vdraft = client.post(
        "/api/work/project/quick-draft",
        json={"chapter_id": cid, "manuscript": "Khung 1\nKhung 2"},
    )
    assert r_vdraft.status_code == 200, r_vdraft.text
    ch = r_vdraft.json()["content"]["chapters"][cid]
    assert len(ch["segments"]) == 2
    assert all(s["lines"] == [] for s in ch["segments"])

    # P0 #4: timeline.build() must NOT duplicate V4 visual_title clips on repeated rebuilds
    shot0 = ch["storyboard"][0]
    shot1 = ch["storyboard"][1]
    for sh in (shot0, shot1):
        client.post(
            "/api/work/shot/generate-image",
            json={"chapter_id": cid, "segment_id": sh["segment_id"], "shot_id": sh["id"], "mode": "editorial_graphic"},
        )
    # Attach looping soundtrack, then rebuild timeline twice!
    client.post("/api/work/audio/soundtrack", json={"chapter_id": cid, "action": "generate_ambient", "mood": "calm"})
    w.mutate(lambda p, c: timeline.build(p, c, cid))
    w.mutate(lambda p, c: timeline.build(p, c, cid))
    _, c_after, _ = w.load()
    v4 = [cl for cl in c_after.chapters[cid].timeline.clips if cl.track == "V4"]
    assert len(v4) == 2, f"Duplicate V4 visual_title clips on rebuild: {len(v4)}"
    a5 = [cl for cl in c_after.chapters[cid].timeline.clips if cl.track == "A5"]
    v1_end = max(cl.start_ms + cl.duration_ms for cl in c_after.chapters[cid].timeline.clips if cl.track == "V1")
    assert a5 and a5[0].duration_ms == v1_end

    # P0 #2: shot/generate-image mode="ai" returns {"id": ..., "task": {"id": ...}} and validates revision
    gen_calls = []
    monkeypatch.setattr(media, "generate", lambda job, req: gen_calls.append(req) or {"assets": []})
    bad_rev = client.post(
        "/api/work/shot/generate-image",
        json={
            "chapter_id": cid,
            "segment_id": shot0["segment_id"],
            "shot_id": shot0["id"],
            "mode": "ai",
            "prompt": "Night alley",
            "expected_revision": "stale-rev",
        },
    )
    assert bad_rev.status_code == 409
    r_ai = client.post(
        "/api/work/shot/generate-image",
        json={
            "chapter_id": cid,
            "segment_id": shot0["segment_id"],
            "shot_id": shot0["id"],
            "mode": "ai",
            "prompt": "Night alley",
            "expected_revision": w.load()[2],
        },
    )
    assert r_ai.status_code == 200, r_ai.text
    assert r_ai.json()["task"]["id"] == r_ai.json()["id"]

    # P0 #3: voices/assign preserves saved voice.style when omitted
    w.mutate(lambda _p, c: c.voices.__setitem__("narrator", Voice(vieneu_voice="Trúc Ly", speed=1.0, style="Trầm ấm")))
    r_voice = client.post(
        "/api/work/voices/assign",
        json={"chapter_id": cid, "speaker": "narrator", "vieneu_voice": "Ngọc Huyền", "speed": 1.05},
    )
    assert r_voice.status_code == 200, r_voice.text
    assert r_voice.json()["workspace"]["content"]["voices"]["narrator"]["style"] == "Trầm ấm"

    # P1 #7: switching visual_only -> story + narrator unlocks speech (not trapped in silent mode!)
    r_unlock = client.post(
        "/api/work/project/settings",
        json={"chapter_id": cid, "content_type": "story", "narration_mode": "narrator"},
    )
    assert r_unlock.status_code == 200, r_unlock.text
    assert r_unlock.json()["guide"]["production_profile"]["uses_speech"] is True
