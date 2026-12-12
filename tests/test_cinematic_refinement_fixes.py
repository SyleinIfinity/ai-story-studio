import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from backend import animator, api, captions, git_service, lifecycle, media, timeline
from backend.storage import fingerprint
from test_hardening_wp4_wp6 import _build_fixture_workspace, _SyncJob


@pytest.mark.parametrize(("flags", "artistic", "release"), [
    ({}, "pending", "candidate"),
    ({"artistic_approved": True}, "approved", "candidate"),
    ({"release_approved": True}, "pending", "released"),
    ({"artistic_approved": True, "release_approved": True}, "approved", "released"),
])
def test_render_registers_independent_approvals(tmp_path, flags, artistic, release):
    w, cid = _build_fixture_workspace(tmp_path)
    commit = git_service.status(w.root)["commit"]
    req = api.TaskRequest(kind="render", chapter_id=cid, **flags)
    result = timeline.render(_SyncJob(w), req.model_dump(exclude_unset=True))
    manifest = json.loads(w.path("output/bundle-manifest.json").read_bytes())
    assert manifest == result["bundle"]
    assert manifest["valid"] is True
    assert manifest["release_status"] == release
    assert set(manifest["deliverable_provenance"]) == {"wav", "srt", "mp4", "kdenlive"}
    assets = {a.path: a for a in w.load()[1].assets}
    for key, row in manifest["deliverables"].items():
        assert row["sha256"] == media.filehash(w.path(row["path"]))
        assert manifest["deliverable_provenance"][key] == {
            "input_git_commit": commit, "sha256": row["sha256"],
            "rendered_at": manifest["timestamp_iso"],
        }
        if key in ("wav", "mp4"):
            parameters = assets[row["path"]].parameters
            assert parameters["technical_valid"] is True
            assert parameters["artistic_approval"] == artistic
            assert parameters["release_status"] == release
            assert parameters["lifecycle_status"] == ("approved" if artistic == "approved" else "candidate")


def test_relink_preserves_render_provenance(tmp_path):
    w, cid = _build_fixture_workspace(tmp_path)
    before = timeline.render(_SyncJob(w), {"chapter_id": cid})["bundle"]
    lifecycle.reorganize_assets(w, [
        {"asset_id": "img_shot01", "new_relpath": "visual/scenes/s01/hien-nha.png"}
    ])
    after = json.loads(w.path("output/bundle-manifest.json").read_bytes())
    assert after["input_git_commit"] == before["input_git_commit"]
    for key in ("wav", "mp4", "srt"):
        assert after["deliverables"][key] == before["deliverables"][key]
        assert after["deliverable_provenance"][key] == before["deliverable_provenance"][key]
    row = after["deliverables"]["kdenlive"]
    project = w.path(row["path"])
    assert row["sha256"] == media.filehash(project) != before["deliverables"]["kdenlive"]["sha256"]
    assert row["size_bytes"] == project.stat().st_size
    assert after["deliverable_provenance"]["kdenlive"] == {
        **before["deliverable_provenance"]["kdenlive"], "sha256": row["sha256"], "relinked": True,
    }


@pytest.mark.parametrize("forbid", [True, False])
def test_procedural_blink_guard(tmp_path, monkeypatch, forbid):
    source = tmp_path / "face.png"
    Image.new("RGB", (64, 64), "gray").save(source)
    draw = Mock(wraps=animator._draw_eyelid_blink)
    monkeypatch.setattr(animator, "_draw_eyelid_blink", draw)
    speaker = {"left_x": 0.25, "left_y": 0.4}
    listener = {"left_x": 0.75, "left_y": 0.4}
    metadata = animator.render_animated_shot(
        source, tmp_path / "blink.mp4", 2.4, width=64, height=64, fps=10,
        eye_anchor=speaker, listener_eye_anchor=listener, forbid_procedural_fallback=forbid,
    )
    assert metadata["procedural_blink_suppressed"] is forbid
    assert metadata["blink_enabled"] is (not forbid)
    assert [call.args[1] for call in draw.call_args_list] == ([] if forbid else [speaker, listener])


@pytest.mark.parametrize("compound", ["học trò", "then cửa"])
def test_compounds_stay_together_at_line_and_cue_boundaries(compound):
    phrase = f"tôi thấy {compound} đi qua"
    wrapped = captions.balance_two_lines(phrase, max_line=15)
    assert "\n" in wrapped and compound in wrapped
    assert wrapped.split() == phrase.split()
    first, second = compound.split()
    oversized = "a" * 43
    assert captions.balance_two_lines(f"{oversized}\n{first}\n{second} đi qua") == (
        f"{oversized}\n{compound} đi qua"
    )

    # The 41-character first line fills up. On the second line only the first
    # word of the compound would fit, so both words must move to the next cue.
    prefix = "trời đang mưa " * 3 + "mưa " * 9
    text = f"{prefix}{compound} dưới mái hiên."
    clip = SimpleNamespace(source_in_ms=0, speed=1, duration_ms=5000)
    alignment = {
        "source": "whisper", "script": fingerprint(text),
        "words": [{"offset": len(prefix), "start_ms": 3200}],
    }
    cues = captions.cues(text, alignment, clip, clip.duration_ms)
    assert len(cues) == 2
    assert cues[1][0] == 3200 and cues[1][2].startswith(compound)
    assert " ".join(row[2] for row in cues).split() == text.split()
