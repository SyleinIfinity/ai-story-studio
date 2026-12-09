"""Focused regression tests for project-level filmmaking skills and headless loading."""

from pathlib import Path
from types import SimpleNamespace

from backend import agents, skills
from backend.storage import Workspace


def test_discover_all_curated_project_skills():
    items = skills.discover()
    names = {item["dir"] for item in items}
    expected_core = {
        "sw-story-structure",
        "sw-scene-craft",
        "sw-dialogue",
        "sw-character-conflict",
        "sw-format-adaptation",
        "cinematic-shot-direction",
        "storyboard-previsualization",
        "character-design-continuity",
        "editing-montage",
        "lighting-direction",
        "performance-direction",
        "dialogue-editing-adr",
        "sound-design-foley",
        "audio-mixing-mastering",
        "music-supervision-scoring",
        "captions-media-accessibility",
        "2d-character-rig-animation",
        "ffmpeg-media-finishing",
        "motion-design-craft",
        "remotion-programmatic-video",
        "remotion-render",
        "generated-media-qa",
    }
    assert expected_core <= names
    assert all(item["source_revision"] and item["license"] for item in items if item["dir"] in expected_core)


def test_role_based_selection_stays_bounded_and_task_specific():
    loaded_story, text_story = skills.role_guidance(
        "story", "Chỉnh sửa đối thoại và ẩn ý cho cảnh mở đầu"
    )
    assert 1 <= len(loaded_story) <= 3
    assert "sw-dialogue" in loaded_story
    assert len(text_story) <= 4200
    assert "DO NOT CALL TOOLS OR SCRIPTS" in text_story

    loaded_audio, text_audio = skills.role_guidance(
        "audio", "Chỉ đạo diễn xuất giọng đọc, ngắt nhịp và âm thanh foley"
    )
    assert 1 <= len(loaded_audio) <= 3
    assert "performance-direction" in loaded_audio
    assert "sound-design-foley" in loaded_audio
    assert len(text_audio) <= 4200

    loaded_visual, _ = skills.role_guidance(
        "visual", "Thiết kế hoạt hình 2D rig, chớp mắt và lip-sync nhân vật"
    )
    assert 1 <= len(loaded_visual) <= 3
    assert "2d-character-rig-animation" in loaded_visual

    loaded_qa, _ = skills.role_guidance(
        "quality", "Kiểm tra lỗi phụ đề và đồng nhất hình ảnh"
    )
    assert loaded_qa[0] == "generated-media-qa"
    assert len(loaded_qa) <= 3


def test_symlink_skills_are_ignored_for_safety(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "SKILL.md").write_text("---\nname: evil\ndescription: x\n---\nBad", encoding="utf-8")
    sdir = tmp_path / "skills"
    sdir.mkdir()
    (sdir / "evil-link").symlink_to(outside)
    assert skills.discover(sdir) == []


def test_headless_agent_execute_records_loaded_skills_without_weakening_guards(tmp_path):
    w = Workspace(tmp_path / "proj")
    w.root.mkdir()
    w.create("Kiểm thử skill", "OneShot")
    cid = w.load()[0].chapters[0].id
    job = SimpleNamespace(w=w, data={}, update=lambda *a, **kw: None)
    res = agents.execute(
        job,
        {
            "chapter_id": cid,
            "provider": "mock",
            "role": "audio",
            "instruction": "Chỉ đạo diễn xuất giọng đọc và phối âm cho cảnh 1",
        },
    )
    assert "loaded_skills" in res
    assert "performance-direction" in res["loaded_skills"]
    assert len(res["loaded_skills"]) <= 3
    # Ensure headless security guards remain untouched
    assert agents.AGY_SETTINGS["useG1Credits"] is False
    assert agents.AGY_SETTINGS["allowNonWorkspaceAccess"] is False
    assert "--ignore-rules" in agents.codex_args()
