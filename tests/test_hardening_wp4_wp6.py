"""Comprehensive regression tests for Final Hardening WP4, WP5, WP6, and WP8 APIs:
- WP4: Dependency-based freshness, integrity, approval, transitive invalidation,
       false-positive immunity (README/tags/quota), Git restore freshness recalc,
       incremental regeneration plan, and QA approval invalidation.
- WP5: Staged atomic output bundle publication, single current bundle in output/,
       rollback on failure preserving previous valid bundle, external-edit protection
       (block silent overwrite + protective checkpoint + force_replace_external),
       and semantic filenames for OTIO, ZIP export, and editing/subtitles/.
- WP6: Kdenlive 26.08.3 native editable .kdenlive{<seq_uuid>}.ass subtitle sidecar
       alongside mandatory .srt, 8 visual look filter mappings, relocation portability,
       and real FFmpeg vs MLT decoded RGB frame + audio RMS render-equivalence comparison.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import (
    api,
    freshness,
    git_service,
    kdenlive,
    media,
    models,
    naming,
    storage,
    timeline,
)


def _make_wav(path: Path, freq: float = 280.0, sec: float = 1.2, sr: int = 24000) -> Path:
    n = int(sr * sec)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = b"".join(
            struct.pack("<h", int(10000 * math.sin(2.0 * math.pi * freq * i / sr)))
            for i in range(n)
        )
        wf.writeframes(frames)
    return path


def _make_png(path: Path, color: tuple[int, int, int], size=(640, 360)) -> Path:
    Image.new("RGB", size, color).save(path)
    return path


class _SyncJob:
    def __init__(self, w: storage.Workspace):
        self.w = w
        self.updates: list[tuple[str, float]] = []

    def update(self, msg: str, pct: float):
        self.updates.append((msg, pct))

    def check(self):
        return None

    def process(self, args, cwd=None, line=None, log=False):
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
        if line and r.stdout:
            for ln in r.stdout.splitlines():
                line(ln)
        return r.returncode


def _save(w: storage.Workspace, p: models.Project, c: models.Content) -> None:
    w.commit(storage.docs(p, c))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_fixture_workspace(tmp_path: Path, name: str = "hardening-ws") -> tuple[storage.Workspace, str]:
    ws_dir = tmp_path / name
    ws_dir.mkdir()
    w = storage.Workspace(ws_dir).create("Then Cửa Giữ Hồn", "OneShot")
    p, c, _ = w.load()
    cid = p.chapters[0].id
    ch = c.chapters[cid]
    ch.manuscript = "Đêm sương rơi lạnh. Nương mở cửa kiểm tra then gỗ."
    seg = models.Segment(
        id="seg01",
        title="Mở đầu đêm sương",
        stage="Mở đầu",
        manuscript=ch.manuscript,
        lines=[
            models.Line(
                id="line01",
                kind="narration",
                speaker="Người kể",
                text="Đêm sương rơi lạnh xuống hiên nhà gỗ.",
                emotion="tense",
                pause_ms=250,
            ),
            models.Line(
                id="line02",
                kind="dialogue",
                speaker="Nương",
                text="Mẹ ơi, có phải mẹ vừa gọi con ngoài cửa không?",
                emotion="fear",
                pause_ms=300,
            ),
        ],
    )
    ch.segments = [seg]
    ch.storyboard = [
        models.Shot(
            id="shot01",
            segment_id="seg01",
            line_id="line01",
            description="Hiên nhà đêm sương mù",
            prompt="Vietnamese wooden house in misty night",
            effect="warm",
            duration_ms=1450,
        ),
        models.Shot(
            id="shot02",
            segment_id="seg01",
            line_id="line02",
            description="Nương nhìn về phía then cửa",
            prompt="Nuong looking nervously at wooden latch",
            effect="horror",
            duration_ms=1500,
        ),
    ]
    c.render.width = 640
    c.render.height = 360
    c.render.fps = 12
    c.render.crf = 28
    _save(w, p, c)

    deps = media.dependencies(c)

    def _register_audio(aid: str, rel_cat: str, title: str, freq: float, sec: float, line_id: str = ""):
        folder = ws_dir / "audio" / rel_cat
        folder.mkdir(parents=True, exist_ok=True)
        fname = naming.semantic_filename(title, ".wav", directory=folder)
        dest = folder / fname
        _make_wav(dest, freq=freq, sec=sec)
        dest_rel = dest.relative_to(ws_dir).as_posix()
        dep_map = {f"line:{line_id}": deps[f"line:{line_id}"]} if line_id else {}
        c.assets.append(
            models.Asset(
                id=aid,
                kind="audio",
                category=rel_cat,
                title=title,
                path=dest_rel,
                chapter_id=cid,
                segment_id="seg01" if line_id else "",
                line_id=line_id,
                duration_ms=int(sec * 1000),
                source="vieneu" if line_id else "local",
                deps=dep_map,
                sha256=_sha256(dest),
            )
        )

    def _register_image(aid: str, title: str, color: tuple[int, int, int], shot_id: str):
        folder = ws_dir / "visual" / "illustrations"
        folder.mkdir(parents=True, exist_ok=True)
        fname = naming.semantic_filename(title, ".png", directory=folder)
        dest = folder / fname
        _make_png(dest, color)
        dest_rel = dest.relative_to(ws_dir).as_posix()
        c.assets.append(
            models.Asset(
                id=aid,
                kind="image",
                category="illustrations",
                title=title,
                path=dest_rel,
                chapter_id=cid,
                segment_id="seg01",
                source="agy",
                deps={f"shot:{cid}:{shot_id}": deps[f"shot:{cid}:{shot_id}"]},
                sha256=_sha256(dest),
            )
        )

    _register_audio("a_line01", "narration", "s01-l01-dem-suong", 240.0, 1.2, "line01")
    _register_audio("a_line02", "dialogue", "s01-l02-nuong-goi-me", 320.0, 1.2, "line02")
    _register_audio("a_music", "music", "nhac-nen-dem-suong", 110.0, 3.0, "")
    _register_image("img_shot01", "s01-shot-01-hien-nha", (45, 70, 110), "shot01")
    _register_image("img_shot02", "s01-shot-02-nuong-then-cua", (95, 55, 45), "shot02")

    ch.storyboard[0].asset_id = "img_shot01"
    ch.storyboard[1].asset_id = "img_shot02"
    _save(w, p, c)

    p, c, _ = w.load()
    timeline.build(p, c, cid)
    ch = c.chapters[cid]
    # Add background music clip on A5
    ch.timeline.clips.append(
        models.Clip(
            id="clip_music",
            track="A5",
            asset_id="a_music",
            start_ms=0,
            duration_ms=2950,
            volume=0.2,
            fade_in_ms=200,
            fade_out_ms=200,
        )
    )
    _save(w, p, c)
    w.checkpoint("story", "khoi tao du lieu kiem thu hardening")
    return w, cid


# ---------------------------------------------------------------------------
# WP4 — Dependency-Based Stale Detection, Transitive Invalidation & QA Gates
# ---------------------------------------------------------------------------


def test_wp4_freshness_integrity_transitive_and_false_positive_immunity(tmp_path: Path):
    w, cid = _build_fixture_workspace(tmp_path, "wp4-freshness")
    job = _SyncJob(w)
    out = timeline.render(job, {"chapter_id": cid})
    assert (w.root / out["path"]).is_file()

    p, c, _ = w.load()
    bundle = timeline.output_bundle_status(w, c)
    assert bundle["valid"] is True
    assert bundle["integrity"] == "VALID"
    assert bundle["freshness"] == "CURRENT"
    assert bundle["freshness_reasons"] == []

    # 1) Unrelated changes MUST NOT invalidate bundle or assets
    (w.root / "README.md").write_text("# Updated docs only\n", encoding="utf-8")
    w.checkpoint("story", "cap nhat README khong anh huong media")
    git_service.create_tag(w.root, "doc-tag-1", message="Tag only")
    p, c, _ = w.load()
    c.production.native_attempts["agy:image"] = int(c.production.native_attempts.get("agy:image", 0)) + 1
    _save(w, p, c)
    git_service.sync_quota_ledger(w.root, c.production.model_dump())

    p, c, _ = w.load()
    bundle_after_docs = timeline.output_bundle_status(w, c)
    assert bundle_after_docs["freshness"] == "CURRENT"
    assert bundle_after_docs["integrity"] == "VALID"
    plan_docs = freshness.regeneration_plan(w, c, cid, bundle_after_docs)
    assert plan_docs["stale_assets"] == []
    assert plan_docs["bundle_freshness"]["freshness"] == "CURRENT"

    # 1b) Tweaking volume of a DISABLED clip MUST NOT invalidate bundle!
    p, c, _ = w.load()
    c.chapters[cid].timeline.clips.append(
        models.Clip(
            id="clip_disabled_test",
            track="A5",
            asset_id="a_music",
            start_ms=0,
            duration_ms=1000,
            volume=0.1,
            enabled=False,
        )
    )
    _save(w, p, c)
    p, c, _ = w.load()
    assert timeline.output_bundle_status(w, c)["freshness"] == "CURRENT"
    c.chapters[cid].timeline.clips[-1].volume = 0.85
    _save(w, p, c)
    p, c, _ = w.load()
    assert timeline.output_bundle_status(w, c)["freshness"] == "CURRENT"

    # 1c) Snapshot outdated check MUST agree with freshness (fresh export is NOT outdated!)
    deps_now = freshness.build_fingerprints(c, root=w.root)
    exp_assets = [a for a in c.assets if a.category == "exports"]
    assert exp_assets and not media.stale(exp_assets[-1], deps_now)

    # 2) Record QA approval while CURRENT -> APPROVED
    rec = freshness.record_qa_approval(
        w, c, "final-bundle", chapter_id=cid, scope="bundle", notes="QA dat chuan"
    )
    assert rec["status"] == "APPROVED"
    qa_now = freshness.evaluate_qa_approvals(w, c)
    assert len(qa_now) == 1
    assert qa_now[0]["effective_status"] == "APPROVED"
    w.checkpoint("qa", "duyet cong chat luong final-bundle")

    # 3) Save clean commit before editing dialogue so we can test Git restore later
    good_commit = git_service.status(w.root)["commit"]

    # 4) Modify dialogue line02 -> ONLY a_line02 & downstream bundle become STALE; a_line01 & images stay CURRENT!
    p, c, _ = w.load()
    c.chapters[cid].segments[0].lines[1].text = "Mẹ ơi, ngoài hiên gió lạnh quá, mẹ vào nhà đi!"
    _save(w, p, c)

    p, c, _ = w.load()
    bundle_dlg = timeline.output_bundle_status(w, c)
    plan_dlg = freshness.regeneration_plan(w, c, cid, bundle_dlg)
    stale_ids = {a["asset_id"] for a in plan_dlg["stale_assets"]}
    assert "a_line02" in stale_ids
    assert "a_line01" not in stale_ids
    assert "img_shot01" not in stale_ids
    assert "img_shot02" not in stale_ids
    assert plan_dlg["bundle_freshness"]["freshness"] == "STALE"
    assert any(r["dependency"] in (f"line:{cid}:line02", "line:line02") for r in plan_dlg["bundle_freshness"]["reasons"])
    assert any(s["stage"] == "audio_speech" for s in plan_dlg["steps"])
    assert any(s["stage"] == "final_output_bundle" for s in plan_dlg["steps"])
    assert any(s["stage"] == "qa_revalidation" for s in plan_dlg["steps"])
    # QA approval MUST automatically become REOPENED!
    assert plan_dlg["reopened_qa_count"] == 1
    assert plan_dlg["qa_approvals"][0]["effective_status"] == "REOPENED"

    # 5) External file modification produces INTEGRITY=MODIFIED while preserving FRESHNESS=STALE
    bundle_before_mod = timeline.output_bundle_status(w, c)
    srt_path = w.root / bundle_before_mod["deliverables"]["srt"]["path"]
    srt_path.write_text(srt_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    bundle_both = timeline.output_bundle_status(w, c)
    assert bundle_both["integrity"] == "MODIFIED"
    assert bundle_both["freshness"] == "STALE"
    assert bundle_before_mod["deliverables"]["srt"]["path"] in bundle_both["externally_modified_files"]

    # 6) Safe Git restore returns freshness -> CURRENT and integrity -> VALID WITHOUT resetting quota!
    attempts_before = int(c.production.native_attempts.get("agy:image", 0))
    git_service.restore_revision(w.root, good_commit)
    p, c, _ = w.load()
    bundle_restored = timeline.output_bundle_status(w, c)
    assert bundle_restored["integrity"] == "VALID"
    assert bundle_restored["freshness"] == "CURRENT"
    assert int(c.production.native_attempts.get("agy:image", 0)) == attempts_before

    # 7) Visual shot prompt change invalidates img_shot01 & MP4 export, NOT speech or audio mix!
    p, c, _ = w.load()
    c.chapters[cid].storyboard[0].prompt = "Updated moonlit wooden porch with red lantern"
    _save(w, p, c)
    p, c, _ = w.load()
    plan_vis = freshness.regeneration_plan(w, c, cid, timeline.output_bundle_status(w, c))
    vis_stale = {a["asset_id"] for a in plan_vis["stale_assets"]}
    vis_stale_cats = {a["category"] for a in plan_vis["stale_assets"]}
    assert "img_shot01" in vis_stale
    assert "img_shot02" not in vis_stale
    assert "a_line01" not in vis_stale
    assert "a_line02" not in vis_stale
    assert "mixes" not in vis_stale_cats
    assert "exports" in vis_stale_cats
    assert plan_vis["bundle_freshness"]["freshness"] == "STALE"

    # 8) Animation profile change invalidates bundle with animation-profile reason and non-empty animation targets
    p, c, _ = w.load()
    c.metadata.animation_profile.enable_blink = not c.metadata.animation_profile.enable_blink
    _save(w, p, c)
    p, c, _ = w.load()
    b_anim = timeline.output_bundle_status(w, c)
    assert b_anim["freshness"] == "STALE"
    assert any(r["dependency"] == "animation-profile" for r in b_anim["freshness_reasons"])
    plan_anim = freshness.regeneration_plan(w, c, cid, b_anim)
    anim_steps = [s for s in plan_anim["steps"] if s["stage"] == "animation_compositions"]
    assert anim_steps and len(anim_steps[0]["targets"]) > 0

    # 9) Newly added mouth_cues MUST be detected symmetrically!
    git_service.restore_revision(w.root, good_commit)
    p, c, _ = w.load()
    a0 = next(a for a in c.assets if a.id == "a_line01")
    a0.parameters["mouth_cues"] = [{"start": 0.0, "end": 0.5, "value": "A"}]
    _save(w, p, c)
    p, c, _ = w.load()
    b_cues = timeline.output_bundle_status(w, c)
    assert b_cues["freshness"] == "STALE"
    assert any(r["dependency"] == "mouth-cues:a_line01" for r in b_cues["freshness_reasons"])


# ---------------------------------------------------------------------------
# WP5 — Staged Atomic Output Bundle, Rollback, External Edit Guard & Semantic Names
# ---------------------------------------------------------------------------


def test_wp5_staged_bundle_single_active_rollback_and_external_edit_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    w, cid = _build_fixture_workspace(tmp_path, "wp5-bundle")
    job = _SyncJob(w)

    # First render
    timeline.render(job, {"chapter_id": cid})
    manifest1 = json.loads((w.root / "output" / "bundle-manifest.json").read_text(encoding="utf-8"))
    stem1 = manifest1["stem"]
    assert len(list((w.root / "output").glob("*.mp4"))) == 1
    assert len(list((w.root / "output").glob("*.wav"))) == 1
    assert len(list((w.root / "output").glob("*.srt"))) == 1
    assert len(list((w.root / "output").glob("*.kdenlive"))) == 1
    assert len(list((w.root / "output").glob("*.ass"))) == 1
    assert (w.root / "output" / f"{stem1}.mp4").is_file()
    # Semantic subtitle files in editing/subtitles/
    assert not any(
        naming.is_uuid_filename(f.name) for f in (w.root / "editing" / "subtitles").glob("*")
    )

    # Second render with a slight change -> replaces superseded bundle files cleanly (still ONE bundle in output/)
    real_fmt = naming.format_timestamp
    monkeypatch.setattr(naming, "format_timestamp", lambda dt=None: "12h05-09-12-2026")
    p, c, _ = w.load()
    c.chapters[cid].timeline.clips[0].volume = 0.95
    _save(w, p, c)
    timeline.render(job, {"chapter_id": cid})
    manifest2 = json.loads((w.root / "output" / "bundle-manifest.json").read_text(encoding="utf-8"))
    stem2 = manifest2["stem"]
    assert stem2 != stem1
    assert len(list((w.root / "output").glob("*.mp4"))) == 1
    assert len(list((w.root / "output").glob("*.wav"))) == 1
    assert len(list((w.root / "output").glob("*.srt"))) == 1
    assert len(list((w.root / "output").glob("*.kdenlive"))) == 1
    assert len(list((w.root / "output").glob("*.ass"))) == 1
    assert not (w.root / "output" / f"{stem1}.mp4").exists()
    # Superseded bundle1 MUST still be recoverable in Git history!
    hist = subprocess.run(
        ["git", "log", "--all", "--format=%H", "--", f"output/{stem1}.mp4"],
        cwd=w.root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert hist.stdout.strip() != ""
    monkeypatch.setattr(naming, "format_timestamp", real_fmt)

    # Failure rollback: inject Kdenlive validation failure -> previous bundle2 MUST remain byte-for-byte intact!
    prev_mp4_sha = _sha256(w.root / f"output/{stem2}.mp4")
    prev_kd_sha = _sha256(w.root / f"output/{stem2}.kdenlive")
    monkeypatch.setattr(
        kdenlive,
        "validate_project",
        lambda *a, **kw: {"valid": False, "errors": ["Injected Kdenlive failure"]},
    )
    with pytest.raises(storage.StudioError, match="Injected Kdenlive failure"):
        timeline.render(job, {"chapter_id": cid})

    manifest_after_fail = json.loads((w.root / "output" / "bundle-manifest.json").read_text(encoding="utf-8"))
    assert manifest_after_fail["stem"] == stem2
    assert _sha256(w.root / f"output/{stem2}.mp4") == prev_mp4_sha
    assert _sha256(w.root / f"output/{stem2}.kdenlive") == prev_kd_sha
    monkeypatch.undo()

    # External edit protection: simulate user editing .kdenlive in Kdenlive GUI
    kd_path = w.root / manifest2["deliverables"]["kdenlive"]["path"]
    kd_path.write_text(kd_path.read_text(encoding="utf-8") + "\n<!-- external user edit -->\n", encoding="utf-8")
    with pytest.raises(storage.StudioError, match="chỉnh sửa bên ngoài"):
        timeline.render(job, {"chapter_id": cid})
    # Protective Git checkpoint must have captured the external edit!
    assert git_service.status(w.root)["clean"] is True

    # With force_replace_external=True, render succeeds safely
    monkeypatch.setattr(naming, "format_timestamp", lambda dt=None: "12h10-09-12-2026")
    res3 = timeline.render(job, {"chapter_id": cid, "force_replace_external": True})
    assert (w.root / res3["path"]).is_file()
    assert len(list((w.root / "output").glob("*.mp4"))) == 1
    monkeypatch.undo()

    # Semantic OTIO export name (no raw chapter UUID)
    _, c_otio, _ = w.load()
    otio_res = timeline.export_otio(w, c_otio, cid)
    otio_path = w.root / otio_res["path"]
    assert otio_path.is_file()
    assert "then-cua-giu-hon" in otio_path.name
    assert cid not in otio_path.name


# ---------------------------------------------------------------------------
# WP6 — Native Kdenlive Editable Subtitles (.kdenlive{uuid}.ass), Filters & Render Equivalence
# ---------------------------------------------------------------------------


def test_wp6_kdenlive_native_editable_subtitles_filters_relocation_and_render_equivalence(tmp_path: Path):
    w, cid = _build_fixture_workspace(tmp_path, "wp6-kdenlive")
    job = _SyncJob(w)
    out = timeline.render(job, {"chapter_id": cid})
    bundle = out["bundle"]
    kd_file = w.root / bundle["deliverables"]["kdenlive"]["path"]
    mp4_file = w.root / bundle["deliverables"]["mp4"]["path"]
    ass_rel = bundle.get("sidecars", {}).get("kdenlive_subtitle_ass", {}).get("path", "")
    assert ass_rel, "Expected native Kdenlive subtitle ASS sidecar"
    ass_file = w.root / ass_rel
    assert ass_file.is_file()

    # Verify native Kdenlive ASS structure & populated Dialogue cues
    ass_text = ass_file.read_text(encoding="utf-8")
    assert "[Kdenlive Extradata]" in ass_text
    assert "[V4+ Styles]" in ass_text
    dialogue_lines = [ln for ln in ass_text.splitlines() if ln.startswith("Dialogue:")]
    assert len(dialogue_lines) >= 2
    assert "Đêm sương rơi lạnh" in ass_text
    assert "Mẹ ơi" in ass_text

    # Verify Kdenlive XML maps both 'warm' and 'horror' look filters to MLT
    kd_xml = kd_file.read_text(encoding="utf-8")
    assert "avfilter.colorbalance" in kd_xml
    assert "avfilter.eq" in kd_xml
    assert "avfilter.subtitles" in kd_xml
    assert ass_file.name in kd_xml

    # Validate from `/` AND render an MLT sample MP4 for real render equivalence comparison
    mlt_sample = tmp_path / "mlt-equivalence-sample.mp4"
    val = kdenlive.validate_project(
        kd_file,
        render_sample_mp4=mlt_sample,
        sample_frames=36,
    )
    assert val["valid"] is True
    assert val["verification_mode"] == "headless_mlt"
    assert val["subtitle_cue_count"] >= 2
    assert val["missing_media"] == []
    assert mlt_sample.is_file() and mlt_sample.stat().st_size > 1000

    # Real decoded RGB frame + audio RMS equivalence comparison
    equiv = kdenlive.compare_render_equivalence(mp4_file, mlt_sample)
    assert equiv["equivalent"] is True
    assert len(equiv["frame_samples"]) >= 3
    assert all(s["within_tolerance"] for s in equiv["frame_samples"])
    assert equiv["ffmpeg_audio_rms_db"] > -60.0
    assert equiv["mlt_audio_rms_db"] > -60.0

    # Portability test: copy entire workspace to a different directory and validate Kdenlive from `/`
    relocated = tmp_path / "relocated-project-copy"
    shutil.copytree(w.root, relocated)
    relocated_kd = relocated / bundle["deliverables"]["kdenlive"]["path"]
    val_reloc = kdenlive.validate_project(relocated_kd)
    assert val_reloc["valid"] is True
    assert val_reloc["missing_media"] == []
    assert val_reloc["subtitle_cue_count"] >= 2


# ---------------------------------------------------------------------------
# WP8 API — Freshness & QA Approval Routes + Snapshot Exposure
# ---------------------------------------------------------------------------


def test_wp8_api_freshness_qa_approve_and_flush_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "studio-data"
    data_dir.mkdir()
    monkeypatch.setattr(storage, "DATA", data_dir)
    w, cid = _build_fixture_workspace(tmp_path, "wp8-api")
    job = _SyncJob(w)
    timeline.render(job, {"chapter_id": cid})

    client = TestClient(api.app, base_url="http://127.0.0.1:8765")
    api.ticket = "wp8-ticket"
    api.workspace = w
    api.lease = None
    auth = client.post("/api/connect", json={"key": "wp8-ticket"}, headers={"x-studio": "1"}).json()
    headers = {
        "x-studio": "1",
        "x-studio-window": auth["window_key"],
        "x-workspace": str(w.root.resolve()),
    }

    r_fresh = client.get(f"/api/work/freshness/{cid}", headers=headers)
    assert r_fresh.status_code == 200, r_fresh.text
    body = r_fresh.json()
    assert body["bundle_freshness"]["freshness"] == "CURRENT"
    assert body["reopened_qa_count"] == 0

    r_qa = client.post(
        "/api/work/qa/approve",
        headers=headers,
        json={"gate_id": "final-bundle", "chapter_id": cid, "scope": "bundle", "notes": "API QA OK"},
    )
    assert r_qa.status_code == 200, r_qa.text
    assert r_qa.json()["freshness"]["qa_approvals"][0]["effective_status"] == "APPROVED"

    # Mutate dialogue -> bundle becomes STALE -> QA approve route MUST refuse approving a stale bundle!
    p, c, _ = w.load()
    c.chapters[cid].segments[0].lines[0].text = "Thay đổi thoại khiến bộ đầu ra cũ đi."
    _save(w, p, c)
    r_qa_stale = client.post(
        "/api/work/qa/approve",
        headers=headers,
        json={"gate_id": "final-bundle", "chapter_id": cid, "scope": "bundle", "notes": "Should fail"},
    )
    assert r_qa_stale.status_code == 400

    r_flush = client.post("/api/work/git/flush", headers=headers, json={"reason": "manual"})
    assert r_flush.status_code == 200, r_flush.text
    assert "overview" in r_flush.json()
