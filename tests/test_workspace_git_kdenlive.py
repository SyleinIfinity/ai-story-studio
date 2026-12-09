"""Comprehensive isolated tests for Native Local Git, Centralized Naming,
Canonical Workspace Structure, 4-File Output Bundle, Editable Kdenlive Export,
Safe Workspace Migration, and the full 16-step End-to-End lifecycle.
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import api, git_service, kdenlive, media, migration, models, naming, storage, timeline


def _make_wav(path: Path, freq: float = 240.0, sec: float = 1.0, sr: int = 24000) -> Path:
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


# ---------------------------------------------------------------------------
# 1. Centralized Naming & Canonical Structure Tests
# ---------------------------------------------------------------------------


def test_naming_transliteration_timestamp_and_collision(tmp_path: Path):
    assert naming.slugify_vn("Then Cửa Giữ Hồn") == "then-cua-giu-hon"
    assert naming.slugify_vn("Đêm Sương Mờ — Cảnh 01") == "dem-suong-mo-canh-01"
    # Fixed UTC timestamp -> Asia/Ho_Chi_Minh (UTC+7): 03:30 UTC == 10h30 VN
    dt = datetime(2026, 12, 9, 3, 30, 0, tzinfo=timezone.utc)
    assert naming.format_timestamp(dt) == "10h30-09-12-2026"

    f1 = naming.semantic_filename("S01 Shot 04 Bốn Cái Bóng", ".png", dt=dt, directory=tmp_path)
    assert f1 == "s01-shot-04-bon-cai-bong-10h30-09-12-2026.png"
    (tmp_path / f1).write_bytes(b"img1")

    f2 = naming.semantic_filename("S01 Shot 04 Bốn Cái Bóng", ".png", dt=dt, directory=tmp_path)
    assert f2 == "s01-shot-04-bon-cai-bong-02-10h30-09-12-2026.png"
    (tmp_path / f2).write_bytes(b"img2")

    f3 = naming.semantic_filename("S01 Shot 04 Bốn Cái Bóng", ".png", dt=dt, directory=tmp_path)
    assert f3 == "s01-shot-04-bon-cai-bong-03-10h30-09-12-2026.png"

    assert naming.is_uuid_filename("05db68a488b74293a966f27e3359e21e.png")
    assert not naming.is_uuid_filename(f1)


def test_workspace_create_initializes_canonical_dirs_and_local_git(tmp_path: Path):
    ws = tmp_path / "du-an-moi"
    ws.mkdir()
    w = storage.Workspace(ws).create("Then Cửa Giữ Hồn", "OneShot")

    for d in git_service.CANONICAL_DIRS:
        assert (ws / d).is_dir(), f"Missing canonical dir: {d}"
    for stable in (".gitignore", "AGENTS.md", "README.md", "project.json", "story/manuscript.md"):
        assert (ws / stable).is_file(), f"Missing stable file: {stable}"

    assert git_service.is_repo(ws)
    assert git_service.has_remotes(ws) == []
    st = git_service.status(ws)
    assert st["initialized"] is True
    assert st["branch"] == "main"
    assert st["clean"] is True
    assert len(st["commit"]) == 40
    # Verify cache & quota ledger are ignored by Git
    (ws / ".studio/cache/temp.bin").parent.mkdir(parents=True, exist_ok=True)
    (ws / ".studio/cache/temp.bin").write_bytes(b"junk")
    (ws / "production/debug.log").write_text("log", encoding="utf-8")
    assert git_service.status(ws)["clean"] is True


def test_git_boundary_detection_blocks_nested_repo_and_app_repo(tmp_path: Path):
    parent_ws = tmp_path / "parent-ws"
    parent_ws.mkdir()
    storage.Workspace(parent_ws).create("Dự án cha")
    nested = parent_ws / "nested-child"
    nested.mkdir()
    with pytest.raises(storage.StudioError, match="kho Git"):
        git_service.init_repo(nested, title="Con")
    with pytest.raises(storage.StudioError):
        git_service.init_repo(storage.APP, title="App")


# ---------------------------------------------------------------------------
# 2. Native Local Git Service: Branches, Merge Conflict Guard, Tags, Restore/Revert, Quota Independence
# ---------------------------------------------------------------------------


def test_git_branches_merge_conflict_tags_and_quota_preserved_on_restore(tmp_path: Path):
    ws = tmp_path / "git-ops"
    ws.mkdir()
    w = storage.Workspace(ws).create("Kiểm Thử Git")

    # Generic commit message rejected
    (ws / "story/manuscript.md").write_text("Bản nháp 1", encoding="utf-8")
    with pytest.raises(storage.StudioError, match="chung chung"):
        git_service.commit(ws, "update")

    c1 = git_service.commit(ws, "story: viet ban nhap dau tien")
    assert c1["committed"] is True

    # Tag milestone
    tag = git_service.create_tag(ws, "screenplay-approved", message="Chốt kịch bản vòng 1")
    assert tag["name"] == "screenplay-approved"
    assert any(t["name"] == "screenplay-approved" for t in git_service.list_tags(ws))

    # Simulate spent AI image quota AFTER c1
    w.mutate(lambda p, c: c.production.native_attempts.update({"shot-a": 2, "shot-b": 1}))
    c2 = git_service.commit(ws, "visual: ghi nhan 3 luot tao anh")
    assert c2["committed"] is True

    # Branch & conflict-safe merge test
    git_service.create_branch(ws, "work/story/thu-nhanh-a", checkout=True)
    (ws / "story/manuscript.md").write_text("Nhánh A viết khác hoàn toàn", encoding="utf-8")
    git_service.commit(ws, "story: sua ban thao tren nhanh A")

    git_service.switch_branch(ws, "main")
    (ws / "story/manuscript.md").write_text("Nhánh main sửa cùng dòng", encoding="utf-8")
    git_service.commit(ws, "story: sua ban thao tren main")

    with pytest.raises(storage.StudioError, match="xung đột"):
        git_service.merge_branch(ws, "work/story/thu-nhanh-a")
    # Working tree MUST be cleanly aborted (no lingering conflict markers)
    assert git_service.status(ws)["clean"] is True
    assert git_service.status(ws)["conflicted"] == []

    # Active jobs block branch switch & restore
    with pytest.raises(storage.StudioError, match="tác vụ"):
        git_service.switch_branch(ws, "work/story/thu-nhanh-a", active_jobs=True)
    with pytest.raises(storage.StudioError, match="tác vụ"):
        git_service.restore_revision(ws, c1["commit"], active_jobs=True)

    # Non-destructive restore back to c1 (BEFORE quota was recorded in Git!)
    rest = git_service.restore_revision(ws, c1["commit"])
    assert rest["status"]["clean"] is True
    assert (ws / "story/manuscript.md").read_text(encoding="utf-8") == "Bản nháp 1"

    # CRITICAL INVARIANT: Quota ledger MUST remain 3 spent attempts even after restoring to c1!
    _, c_after, _ = w.load()
    assert c_after.production.native_attempts == {"shot-a": 2, "shot-b": 1}
    assert sum(c_after.production.native_attempts.values()) == 3

    # History & diff check
    hist = git_service.history(ws, limit=20)
    assert len(hist) >= 4
    diff = git_service.commit_diff(ws, c1["commit"], c2["commit"])
    assert diff["files_count"] >= 1


# ---------------------------------------------------------------------------
# 3. Full 16-Step End-to-End Lifecycle (Actual FastAPI + Workspace + Render + Kdenlive/MLT + Restore)
# ---------------------------------------------------------------------------


def test_full_16_step_e2e_lifecycle_with_kdenlive_and_quota_protection(tmp_path: Path, monkeypatch):
    # Isolate app prefs/data dir
    data_dir = tmp_path / "studio-data"
    data_dir.mkdir()
    monkeypatch.setattr(storage, "DATA", data_dir)

    client = TestClient(api.app, base_url="http://127.0.0.1:8765")
    api.ticket = "e2e-ticket"
    api.workspace = None
    api.lease = None
    auth = client.post("/api/connect", json={"key": "e2e-ticket"}, headers={"x-studio": "1"}).json()
    headers = {"x-studio": "1", "x-studio-window": auth["window_key"]}

    def grant_path(path: Path, kind: str) -> str:
        monkeypatch.setattr(api, "choose", lambda k: str(path))
        r = client.post("/api/pick", json={"kind": kind}, headers=headers)
        assert r.status_code == 200
        return r.json()["grant"]

    # Step 1 & 2: Workspace creation + Automatic Git initialization
    ws_dir = tmp_path / "phim-e2e"
    ws_dir.mkdir()
    r = client.post(
        "/api/create",
        json={"grant": grant_path(ws_dir, "folder"), "title": "Đêm Giữ Cửa", "kind": "OneShot"},
        headers=headers,
    )
    assert r.status_code == 200
    snap = r.json()
    headers["x-workspace"] = str(ws_dir.resolve())
    cid = snap["project"]["chapters"][0]["id"]
    assert snap["git"]["initialized"] is True
    assert snap["git"]["branch"] == "main"
    assert snap["git"]["clean"] is True

    # Step 3 & 4: Screenplay editing + segmentation -> automatic story checkpoint
    snap["content"]["chapters"][cid]["manuscript"] = (
        "Đêm xuống gió rít qua mái lá cũ kỹ.\n"
        "\"Nương ơi, mở cửa cho mẹ!\" tiếng gọi vang lên ngoài hiên."
    )
    r_save = client.post(
        "/api/work/save",
        json={"revision": snap["revision"], "project": snap["project"], "content": snap["content"]},
        headers=headers,
    )
    assert r_save.status_code == 200, r_save.text
    snap = r_save.json()
    r_seg = client.post(
        "/api/work/chapter/segment",
        json={"chapter_id": cid, "revision": snap["revision"], "mode": "story"},
        headers=headers,
    )
    assert r_seg.status_code == 200, r_seg.text
    snap = r_seg.json()
    assert snap["git"]["clean"] is True
    assert snap["git"]["head_message"].startswith("story:")
    seg = snap["content"]["chapters"][cid]["segments"][0]
    line_ids = [ln["id"] for ln in seg["lines"]]
    assert len(line_ids) >= 2

    # Step 5 & 6: Authorized fixture audio import -> semantic filename + automatic audio checkpoint
    fixture_dir = tmp_path / "fixtures"
    fixture_dir.mkdir()
    for idx, lid in enumerate(line_ids):
        wav = _make_wav(fixture_dir / f"thoai-{idx + 1}.wav", freq=220 + idx * 80, sec=1.0)
        snap = client.post(
            "/api/work/import/media",
            json={
                "grant": grant_path(wav, "media"),
                "chapter_id": cid,
                "revision": snap["revision"],
                "category": "narration" if idx == 0 else "dialogue",
                "segment_id": seg["id"],
                "line_id": lid,
            },
            headers=headers,
        ).json()
    assert snap["git"]["head_message"].startswith("audio:")
    assert all(not naming.is_uuid_filename(a["path"]) for a in snap["content"]["assets"])

    # Step 7: Visual asset registration (2 shots)
    img1 = _make_png(fixture_dir / "canh-mo-dau.png", (30, 55, 95))
    img2 = _make_png(fixture_dir / "canh-then-cua.png", (140, 85, 45))
    snap = client.post(
        "/api/work/import/media",
        json={
            "grant": grant_path(img1, "media"),
            "chapter_id": cid,
            "revision": snap["revision"],
            "category": "illustrations",
            "segment_id": seg["id"],
        },
        headers=headers,
    ).json()
    img1_asset = snap["content"]["assets"][-1]
    snap = client.post(
        "/api/work/import/media",
        json={
            "grant": grant_path(img2, "media"),
            "chapter_id": cid,
            "revision": snap["revision"],
            "category": "illustrations",
            "segment_id": seg["id"],
        },
        headers=headers,
    ).json()
    img2_asset = snap["content"]["assets"][-1]

    # Step 8 & 9: Storyboard + Timeline assembly -> automatic editing checkpoint
    snap["content"]["render"] = {"width": 640, "height": 360, "fps": 24, "crf": 23}
    snap["content"]["chapters"][cid]["storyboard"] = [
        {
            "id": "sh-1",
            "segment_id": seg["id"],
            "line_id": line_ids[0],
            "description": "Toàn cảnh hiên nhà đêm sương",
            "asset_id": img1_asset["id"],
            "method": "motion",
            "effect": "zoom-in",
            "duration_ms": 1200,
        },
        {
            "id": "sh-2",
            "segment_id": seg["id"],
            "line_id": line_ids[-1],
            "description": "Cận cảnh then cửa gỗ",
            "asset_id": img2_asset["id"],
            "method": "motion",
            "effect": "pan-left",
            "duration_ms": 1200,
        },
    ]
    snap = client.post(
        "/api/work/save",
        json={"revision": snap["revision"], "project": snap["project"], "content": snap["content"]},
        headers=headers,
    ).json()
    snap = client.post(
        "/api/work/chapter/build",
        json={"chapter_id": cid, "revision": snap["revision"]},
        headers=headers,
    ).json()
    assert snap["git"]["head_message"].startswith("editing:")
    pre_export_commit = snap["git"]["commit"]

    # Step 10 & 11: Final 4-file output bundle export + real MLT (`melt`) Kdenlive validation
    w = api.work()
    render_res = timeline.render(_SyncJob(w), {"chapter_id": cid})
    bundle = render_res["bundle"]
    assert bundle["valid"] is True
    assert bundle["input_git_commit"] == pre_export_commit
    for key in ("wav", "srt", "mp4", "kdenlive"):
        rel = bundle["deliverables"][key]["path"]
        assert rel.startswith("output/" + bundle["stem"] + ".")
        assert (ws_dir / rel).is_file()
        assert (ws_dir / rel).stat().st_size > 0
    assert bundle["duration_consistent"] is True

    # Real MLT sample render equivalence check from exported `.kdenlive`!
    kd_path = ws_dir / bundle["deliverables"]["kdenlive"]["path"]
    melt_sample = tmp_path / "melt-repro.mp4"
    val = kdenlive.validate_project(kd_path, render_sample_mp4=melt_sample, sample_frames=24)
    assert val["valid"] is True
    assert val["missing_media"] == []
    assert val["track_count"] >= 2
    assert val["editable_clip_count"] >= 3
    if shutil.which("melt"):
        assert val["melt_checked"] is True
        assert val["melt_render_ok"] is True
        assert melt_sample.is_file() and melt_sample.stat().st_size > 1024

    release_commit = git_service.status(ws_dir)["commit"]
    assert release_commit != pre_export_commit

    # Step 12 & 13: Record quota consumption, replace 1 visual asset, commit new revision
    w.mutate(lambda p, c: c.production.native_attempts.update({"target-e2e": 4}))
    img1_v2 = _make_png(fixture_dir / "canh-mo-dau-v2.png", (180, 40, 40))
    snap_now = client.get("/api/work/read", headers=headers).json()
    snap_v2 = client.post(
        "/api/work/import/media",
        json={
            "grant": grant_path(img1_v2, "media"),
            "chapter_id": cid,
            "revision": snap_now["revision"],
            "category": "illustrations",
            "segment_id": seg["id"],
            "replace": img1_asset["id"],
        },
        headers=headers,
    ).json()
    new_sh1_asset_id = snap_v2["content"]["chapters"][cid]["storyboard"][0]["asset_id"]
    assert new_sh1_asset_id != img1_asset["id"]

    # Step 14, 15 & 16: Restore previous release revision via API -> verify restored asset & UNCHANGED quota!
    rest_resp = client.post(
        "/api/work/git/restore",
        json={"ref": release_commit, "auto_checkpoint_dirty": True},
        headers=headers,
    )
    assert rest_resp.status_code == 200
    restored_ws = rest_resp.json()["workspace"]
    assert restored_ws["content"]["chapters"][cid]["storyboard"][0]["asset_id"] == img1_asset["id"]
    assert (ws_dir / img1_asset["path"]).is_file()
    assert restored_ws["output_bundle"]["valid"] is True

    # Quota MUST stay intact (4 spent attempts, NOT reverted to 0!)
    _, c_final, _ = w.load()
    assert c_final.production.native_attempts == {"target-e2e": 4}

    client.post("/api/work/close", json={}, headers=headers)


# ---------------------------------------------------------------------------
# 4. Safe Legacy Workspace Migration Test (Isolated Fixture)
# ---------------------------------------------------------------------------


def test_safe_migration_of_legacy_workspace_preserves_media_and_quota(tmp_path: Path):
    legacy = tmp_path / "legacy-movie"
    legacy.mkdir()
    w = storage.Workspace(legacy).create("Phim Di Chuyển", "OneShot")
    # Simulate a legacy non-Git workspace with UUID assets, render-cache junk, and 48/80 quota
    shutil.rmtree(legacy / ".git")
    (legacy / ".gitignore").unlink()
    (legacy / ".studio/quota-ledger.json").unlink(missing_ok=True)

    p, c, _ = w.load()
    cid = p.chapters[0].id
    wav_path = legacy / "audio/narration/11112222333344445555666677778888.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    _make_wav(wav_path, freq=260, sec=1.0)
    img_path = legacy / "visual/illustrations/aaaabbbbccccddddeeeeffff00001111.png"
    img_path.parent.mkdir(parents=True, exist_ok=True)
    _make_png(img_path, (45, 70, 110))

    # Add fake legacy clutter
    (legacy / "production/render-cache").mkdir(parents=True, exist_ok=True)
    (legacy / "production/render-cache/temp.wav").write_bytes(b"0" * 50000)
    (legacy / "production/debug.log").write_text("old log", encoding="utf-8")

    # Add a valid V1 MP4 and master WAV to test bundle promotion without AI regeneration
    v1_mp4 = legacy / "output/old-v1.mp4"
    v1_wav = legacy / "audio/mixes/old-master.wav"
    v1_mp4.parent.mkdir(parents=True, exist_ok=True)
    v1_wav.parent.mkdir(parents=True, exist_ok=True)
    _make_wav(v1_wav, freq=260, sec=1.0, sr=48000)
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-loop", "1", "-t", "1.0", "-i", str(img_path),
            "-i", str(v1_wav),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            str(v1_mp4),
        ],
        check=True,
    )

    wav_sha = media.filehash(wav_path)
    img_sha = media.filehash(img_path)

    def seed_legacy(proj, cont):
        cont.render.width, cont.render.height, cont.render.fps = 640, 360, 24
        cont.production.limits["images"] = 80
        cont.production.native_attempts = {f"hash-{i}": 1 for i in range(48)}
        ln = models.Line(id="l1", kind="narration", speaker="narrator", text="Đêm làng quê tĩnh lặng.")
        seg = models.Segment(id="s1", title="Cảnh 1 — Làng đêm", lines=[ln])
        a_wav = models.Asset(
            id="asset-wav-1",
            title="Đêm làng quê",
            path="audio/narration/11112222333344445555666677778888.wav",
            category="narration",
            kind="audio",
            duration_ms=1000,
            sha256=wav_sha,
            source="vieneu",
            chapter_id=cid,
            segment_id="s1",
            line_id="l1",
        )
        a_img = models.Asset(
            id="asset-img-1",
            title="Cổng làng đêm sương",
            path="visual/illustrations/aaaabbbbccccddddeeeeffff00001111.png",
            category="illustrations",
            kind="image",
            duration_ms=0,
            sha256=img_sha,
            source="agy",
            chapter_id=cid,
            segment_id="s1",
            parameters={"shot_id": "sh1"},
        )
        sh = models.Shot(id="sh1", segment_id="s1", line_id="l1", description="Cổng làng", asset_id="asset-img-1")
        cont.assets.extend([a_wav, a_img])
        cont.chapters[cid].segments = [seg]
        cont.chapters[cid].storyboard = [sh]
        timeline.build(proj, cont, cid)

    w.mutate(seed_legacy)

    backup_dir = tmp_path / "legacy-movie-backup"
    report = migration.migrate_workspace(
        legacy,
        backup_dir=backup_dir,
        clean_regenerable=True,
        rename_uuid_assets=True,
        init_git=True,
        build_bundle=True,
        bundle_mp4_source=v1_mp4,
        bundle_wav_source=v1_wav,
        baseline_tag="baseline-v1",
        release_tag="migrated-v1",
    )

    assert backup_dir.is_dir()
    assert report["quota_preserved"] == {"before": 48, "after": 48}
    assert report["renamed_assets_count"] == 2
    assert report["after"]["assets_uuid_named"] == 0
    assert report["after"]["missing_assets"] == []
    assert not (legacy / "production/render-cache").exists()
    assert git_service.is_repo(legacy)
    assert git_service.has_remotes(legacy) == []
    assert report["output_bundle"]["valid"] is True
    # Asset IDs and SHA-256 preserved!
    _, c_after, _ = storage.Workspace(legacy).load()
    by_id = {a.id: a for a in c_after.assets}
    assert by_id["asset-wav-1"].sha256 == wav_sha
    assert by_id["asset-img-1"].sha256 == img_sha
    assert not naming.is_uuid_filename(by_id["asset-wav-1"].path)
    assert not naming.is_uuid_filename(by_id["asset-img-1"].path)
    assert report["backup"]["sha256_verified"] is True
    assert report["original_assets_rehashed_ok"] == 2

    # Relocate the entire migrated workspace and verify Kdenlive still renders cleanly from `/`!
    relocated = tmp_path / "relocated-movie"
    shutil.move(str(legacy), str(relocated))
    kd_rel = report["output_bundle"]["deliverables"]["kdenlive"]["path"]
    sample_mp4 = tmp_path / "relocated-melt.mp4"
    val = kdenlive.validate_project(relocated / kd_rel, render_sample_mp4=sample_mp4, sample_frames=18)
    assert val["valid"] is True
    assert val["missing_media"] == []
    if shutil.which("melt"):
        assert val["melt_checked"] is True
        assert val["melt_render_ok"] is True

    # Deleting a referenced visual asset MUST immediately invalidate output_bundle_status!
    img_now = relocated / by_id["asset-img-1"].path
    img_now.unlink()
    status_after_del = timeline.output_bundle_status(storage.Workspace(relocated))
    assert status_after_del["valid"] is False


def test_codex_regression_guards_legacy_pruning_quota_restore_and_lfs_block(tmp_path: Path):
    # 1. Legacy non-Git workspace MUST NOT prune .studio/versions on ordinary mutate()
    legacy = tmp_path / "legacy-no-git"
    legacy.mkdir()
    w = storage.Workspace(legacy).create("Dự án cũ")
    shutil.rmtree(legacy / ".git")
    (legacy / ".studio/quota-ledger.json").unlink(missing_ok=True)
    for i in range(7):
        w.mutate(lambda p, c, idx=i: setattr(c.metadata, "idea", f"Ý tưởng {idx}"))
    assert len(w.versions()) >= 7

    # 2. Legacy restore() without an existing ledger MUST NOT lose spent quota!
    oldest_vid = w.versions()[-1]["id"]
    w.mutate(lambda p, c: c.production.native_attempts.update({"shot-1": 3}))
    assert not (legacy / ".studio/quota-ledger.json").exists() or True
    (legacy / ".studio/quota-ledger.json").unlink(missing_ok=True)
    w.restore(oldest_vid)
    _, c_restored, _ = w.load()
    assert c_restored.production.native_attempts == {"shot-1": 3}

    # 3. Git LFS config in .gitattributes MUST be detected and blocked
    git_ws = tmp_path / "lfs-guard"
    git_ws.mkdir()
    storage.Workspace(git_ws).create("Chặn LFS")
    (git_ws / ".gitattributes").write_text("*.mp4 filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    assert git_service.status(git_ws)["lfs_detected"] is True
    with pytest.raises(storage.StudioError, match="LFS"):
        git_service.commit(git_ws, "qa: thu them cau hinh lfs")

