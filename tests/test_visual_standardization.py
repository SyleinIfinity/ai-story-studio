"""WP3 production contracts using independent temporary Git workspaces."""

import json
import os
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import pytest
from PIL import Image

from backend import freshness, git_service, kdenlive, lifecycle, media, naming, native, relink, timeline
from backend.models import Clip, Line, Profile, Segment, Shot
from backend.storage import StudioError, Workspace, digest
from backend.tasks import Job
from test_hardening_wp4_wp6 import _build_fixture_workspace, _SyncJob


@pytest.fixture
def scene(tmp_path):
    root = tmp_path / "studio"
    root.mkdir()
    w = Workspace(root).create("Then Cửa Giữ Hồn")
    cid = w.load()[0].chapters[0].id

    def setup(p, c):
        ch = c.chapters[cid]
        ch.style = "restrained cel shading"
        c.metadata.visual_style = "clean linework"
        c.metadata.style_id = "cel-v2"
        c.characters = [Profile(id="long", name="Long")]
        ch.segments = [Segment(id="s08", title="Sân nhà", characters=["long"],
                               lines=[Line(id="l01", text="Mẹ ơi.")])]
        ch.storyboard = [Shot(id="sh04", segment_id="s08", description="Long mở cửa")]
        ch.timeline.clips = [Clip(track="V1", shot_id="sh04", segment_id="s08", duration_ms=100)]

    w.mutate(setup)
    return w, cid


def generate(w, cid, **kwargs):
    req = dict(media="image", provider="mock", chapter_id=cid)
    req.update(kwargs)
    ids = media.generate(Job(w, "media", req), req)["assets"]
    return next(a for a in w.load()[1].assets if a.id == ids[0])


def test_compact_names_and_legacy_contracts(tmp_path):
    dt = datetime(2026, 12, 9, 3, 4, tzinfo=timezone.utc)
    label = ("illustrations characters backgrounds props tham chiếu 2D cartoon ảnh bìa "
             "agy codex gemini vieneu ffmpeg generated new fixed updated final-final v2 v3 v4 "
             "Then Cửa Giữ Hồn s08-sh04 Long mở cửa")
    options = dict(dt=dt, directory=tmp_path, project_title="Then Cửa Giữ Hồn")
    first = naming.semantic_filename(label, "PNG", **options)
    assert first == "s08-sh04-long-mo-cua-10h04-09-12-2026.png"
    (tmp_path / first.upper()).touch()
    second = naming.semantic_filename(label, ".png", **options)
    assert second == first.replace("-10h04", "-02-10h04") and len(second) <= 45
    assert naming.compact_slug("s08-l04 Nương Mẹ Cha t02", max_len=30) == "s08-l04-nuong-me-cha-t02"
    for content in ["project.json", "storyboard.json", "timeline.json", "metadata.json",
                    "bundle-manifest.json", "style.json", "film.kdenlive{abc-123}.ass"]:
        assert naming.semantic_filename(content, Path(content).suffix) == content
    for category, options, directory in [
        ("characters", {"char_slug": "Nương"}, "visual/characters/nuong"),
        ("illustrations", {"scene_slug": "Sân nhà"}, "visual/scenes/san-nha"),
        ("mouth-sprites", {}, "visual/animation/mouth-sprites"),
        ("facial-expressions", {}, "visual/animation/facial-expressions"),
        *((k, {}, "visual/" + k) for k in ("backgrounds", "props", "thumbnails", "illustrations")),
    ]:
        path = naming.canonical_asset_relpath(category, "image", "Nương mở cửa", "png", **options)
        assert Path(path).parent.as_posix() == directory


def test_scoped_replacement_and_competing_candidates(scene):
    w, cid = scene
    original = generate(w, cid, shot_id="sh04")
    before = w.load()[1].chapters[cid]
    assert before.storyboard[0].asset_id == before.timeline.clips[0].asset_id == original.id
    candidate = generate(w, cid, shot_id="sh04", force=True)
    competing = generate(w, cid, shot_id="sh04", candidate_only=True)
    assert candidate.parameters["lifecycle_status"] == "candidate"
    assert candidate.parameters["candidate_target"] == {
        "chapter_id": cid, "segment_id": "s08", "shot_id": "sh04", "profile_id": "",
        "line_id": "", "replaces_asset_id": original.id,
    }
    assert w.load()[1].chapters[cid] == before
    assert lifecycle.promote_candidate(w, candidate.id, remove_superseded=True)["removed"]
    ch = w.load()[1].chapters[cid]
    assert ch.storyboard[0].asset_id == ch.timeline.clips[0].asset_id == candidate.id
    assert not w.asset_path(original).exists()
    assert digest(subprocess.check_output(["git", "show", f"HEAD^:{original.path}"], cwd=w.root)) == original.sha256
    with pytest.raises(StudioError):
        lifecycle.promote_candidate(w, competing.id)


def test_empty_profile_and_style_locked_dispatch(scene, monkeypatch):
    w, cid = scene
    profile_args = dict(profile_id="long", category="characters")
    reference = generate(w, cid, candidate_only=True, **profile_args)
    assert not w.load()[1].characters[0].references
    lifecycle.promote_candidate(w, reference.id)
    replacement = generate(w, cid, force=True, **profile_args)
    assert w.load()[1].characters[0].references == [reference.id]
    lifecycle.promote_candidate(w, replacement.id)
    assert w.load()[1].characters[0].references == [replacement.id]
    sent = []

    def image(job, cache, prompt, paths):
        sent.append((prompt, paths))
        Image.new("RGB", (32, 32)).save(cache)
        return cache, {}

    monkeypatch.setattr(native, "check_agy_quota", lambda: None)
    monkeypatch.setattr(native, "agy_image", image)
    visual = generate(w, cid, provider="agy", shot_id="sh04", prompt="Custom shot.")
    prompt, paths = sent[0]
    assert paths == [w.asset_path(replacement)]
    for rule in ["cel-v2", "clean linework", "restrained cel shading", "Custom shot.",
                 "no photorealism", "no semi-realistic painterly oil rendering", "no 3D CGI",
                 "no chibi", "no embedded text/captions/watermarks"]:
        assert rule in prompt
    assert visual.parameters["style_id"] == "cel-v2"
    assert visual.parameters["style_negative_version"]
    assert visual.parameters["dispatch_prompt"] == prompt
    assert visual.parameters["reference_provenance"] == [
        dict(asset_id=replacement.id, path=replacement.path, sha256=replacement.sha256)
    ]


def test_cached_speech_candidate_isolation(scene, monkeypatch):
    import wave
    w, cid = scene
    def synth(job, dest, *args):
        with wave.open(str(dest), "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(1600))
        return {}
    monkeypatch.setattr(media, "local_speech", synth)
    speech = dict(media="tts", provider="local", line_id="l01")
    first = generate(w, cid, **speech)
    w.mutate(lambda p, c: c.chapters[cid].timeline.clips.append(
        Clip(track="A1", segment_id="s08", line_id="l01", duration_ms=100, asset_id=first.id)))
    candidate = generate(w, cid, candidate_only=True, **speech)
    assert candidate.path == first.path and candidate.id != first.id
    c = w.load()[1]
    assert media.selected_speech(c)[cid, "l01"].id == first.id
    assert c.chapters[cid].timeline.clips[-1].asset_id == first.id
    assert not lifecycle.promote_candidate(w, candidate.id, remove_superseded=True)["removed"]
    c = w.load()[1]
    assert media.selected_speech(c)[cid, "l01"].id == c.chapters[cid].timeline.clips[-1].asset_id == candidate.id


def test_editable_export_relink_and_audio_freshness(tmp_path):
    w, cid = _build_fixture_workspace(tmp_path)
    job = _SyncJob(w)
    timeline.render(job, {"chapter_id": cid})
    mix_id = timeline.render(job, {"chapter_id": cid, "mix": True})["asset_id"]
    c = w.load()[1]
    mix = next(a for a in c.assets if a.id == mix_id)
    image = next(a for a in c.assets if a.id == "img_shot01")
    assert mix.deps and "animation-profile" not in mix.deps and "asset:" + image.id not in mix.deps
    manifest = w.path("output/bundle-manifest.json")
    bundle = json.loads(manifest.read_bytes())
    project = w.path(bundle["deliverables"]["kdenlive"]["path"])
    fixed = {r["path"]: media.filehash(w.path(r["path"])) for k, r in bundle["deliverables"].items() if k != "kdenlive"}
    index = w.path("review/cuts/index.html")
    index.parent.mkdir()
    old_link = os.path.relpath(w.asset_path(image), index.parent)
    index.write_text(f'<img src="{old_link}"><a href=\'{old_link}?x=1#crop\'>')
    sidecar = w.path("editing/compositions/shot.json")
    sidecar.write_text(json.dumps({"source_image_path": image.path}))
    before_sample = tmp_path / "before.mp4"
    assert kdenlive.validate_project(project, render_sample_mp4=before_sample, sample_frames=18)["melt_render_ok"]
    old_kd_sha = media.filehash(project)
    new = "visual/scenes/s01/nuong-mo-cua.png"
    result = lifecycle.reorganize_assets(w, [{"asset_id": image.id, "new_relpath": new}],
                                         commit_message="editing: relink opening shot")
    assert result["checkpoint"]["committed"] and git_service.status(w.root)["clean"]
    c = w.load()[1]
    moved = next(a for a in c.assets if a.id == image.id)
    assert moved == image.model_copy(update={"path": new}) and media.filehash(w.path(new)) == moved.sha256
    assert not w.asset_path(image).exists()
    assert all(media.filehash(w.path(p)) == sha for p, sha in fixed.items())
    assert json.loads(sidecar.read_text())["source_image_path"] == new
    assert index.read_text().count("../../" + new) == 2 and "?x=1#crop" in index.read_text()
    assert "../" + new in [e.text for e in ET.parse(project).iter("property")]
    updated = json.loads(manifest.read_bytes())
    assert updated["input_fingerprints"] == bundle["input_fingerprints"]
    assert updated["deliverables"]["kdenlive"]["sha256"] == media.filehash(project) != old_kd_sha
    after_sample = tmp_path / "after.mp4"
    assert kdenlive.validate_project(project, render_sample_mp4=after_sample, sample_frames=18)["melt_render_ok"]
    equivalence = kdenlive.compare_render_equivalence(before_sample, after_sample,
                                                      sample_times_s=[0.25, 1.0], max_frame_mae=1,
                                                      max_audio_rms_diff_db=0.1)
    assert equivalence["equivalent"], equivalence
    assert freshness.evaluate_assets(w, c)[mix.id]["freshness"] == "CURRENT"


def test_rooted_sprite_digest_and_pack_move(scene):
    w, cid = scene
    old_dir, new_dir = "visual/pack", "visual/animation/mouth-sprites"
    w.path(old_dir).mkdir()
    png = w.path(old_dir + "/long-open.png")
    Image.new("RGB", (5, 5), "red").save(png)
    manifest = {"version": "1", "characters": {"long": {"sprites": {"open": png.name}}}}
    w.path(old_dir + "/manifest.json").write_text(json.dumps(manifest))
    w.mutate(lambda p, c: setattr(c.metadata.animation_profile, "mouth_sprite_dir", old_dir))
    visual = generate(w, cid, shot_id="sh04")
    c = w.load()[1]
    key = freshness.bundle_input_fingerprints(c, [cid], root=w.root)["animation-profile"]
    w.mutate(lambda p, c: c.assets[-1].deps.update({"animation-profile": key}))
    def state():
        return freshness.evaluate_assets(w, w.load()[1])[visual.id]["freshness"]
    assert state() == "CURRENT"
    new_png = new_dir + "/long-miệng.png"
    lifecycle.reorganize_assets(w, [dict(old_relpath=old_dir + "/" + png.name, new_relpath=new_png)])
    assert w.load()[1].metadata.animation_profile.mouth_sprite_dir == new_dir
    assert json.loads(w.path(new_dir + "/manifest.json").read_text())["characters"]["long"]["sprites"]["open"] == Path(new_png).name
    assert state() == "CURRENT"
    Image.new("RGB", (5, 5), "blue").save(w.path(new_png))
    assert state() == "STALE"


def test_cycle_rollback_and_unsafe_moves(scene, monkeypatch):
    w, cid = scene
    a, b = (w.path("visual/" + name + ".png") for name in ("a", "b"))
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    x, y = (str(p.relative_to(w.root)) for p in (a, b))
    cycle = [dict(old_relpath=x, new_relpath=y), dict(old_relpath=y, new_relpath=x)]
    with pytest.raises(StudioError):
        lifecycle.reorganize_assets(w, cycle[:1])
    with pytest.raises(StudioError):
        lifecycle.reorganize_assets(w, [dict(old_relpath=x, new_relpath="../unsafe.png")])
    alias = w.path("visual/link.png")
    alias.symlink_to(a)
    with pytest.raises(StudioError):
        lifecycle.reorganize_assets(w, [dict(old_relpath="visual/link.png", new_relpath="visual/c.png")])
    alias.unlink()
    with monkeypatch.context() as mp:
        mp.setattr(git_service, "file_in_history", lambda *args: False)
        with pytest.raises(StudioError, match="Git"):
            lifecycle.reorganize_assets(w, cycle)
    assert a.read_bytes() == b"a" and b.read_bytes() == b"b"
    with monkeypatch.context() as mp:
        def fail(*args, **kwargs):
            raise StudioError("checkpoint failed")
        mp.setattr(git_service, "commit", fail)
        with pytest.raises(StudioError, match="checkpoint failed"):
            lifecycle.reorganize_assets(w, cycle, commit_message="editing: swap")
    assert a.read_bytes() == b"a" and b.read_bytes() == b"b"
    lifecycle.reorganize_assets(w, cycle)
    assert a.read_bytes() == b"b" and b.read_bytes() == b"a"


def test_scoped_promotion_keeps_shared_board_and_divergent_cut(scene):
    w, cid = scene
    original = generate(w, cid, shot_id="sh04")

    def share(p, c):
        chapter = c.chapters[cid]
        chapter.storyboard.append(Shot(id="sh05", segment_id="s08", asset_id=original.id))
        c.characters[0].references = [original.id]
    w.mutate(share)
    second = generate(w, cid, shot_id="sh04", force=True, auto_promote=True)
    assert w.load()[1].chapters[cid].storyboard[0].asset_id == second.id
    w.mutate(lambda p, c: setattr(c.chapters[cid].timeline.clips[0], "asset_id", original.id))
    third = generate(w, cid, shot_id="sh04", candidate_only=True, auto_promote=True)
    assert third.parameters["lifecycle_status"] == "candidate"
    lifecycle.promote_candidate(w, third.id, old_asset_id=second.id, remove_superseded=True)
    c = w.load()[1]
    assert [s.asset_id for s in c.chapters[cid].storyboard] == [third.id, original.id]
    assert c.chapters[cid].timeline.clips[0].asset_id == c.characters[0].references[0] == original.id
    assert w.asset_path(original).is_file()


def test_timewarp_original_and_baked_paths(scene):
    w, cid = scene
    image = generate(w, cid, shot_id="sh04")
    project = w.path("output/edit.kdenlive")
    root = ET.Element("mlt", root="..")
    props = {
        "resource": "0.5:" + image.path, "warp_resource": image.path,
        "kdenlive:originalurl": w.asset_path(image).as_uri(),
        "kdenlive:docproperties.studio_baked_effects": json.dumps([{"source_image_path": image.path}]),
        "kdenlive:clipname": image.path,
    }
    for key, value in props.items():
        ET.SubElement(root, "property", name=key).text = value
    ET.ElementTree(root).write(project)
    new = "visual/relocated.png"
    move = [{"asset_id": image.id, "new_relpath": new}]
    with pytest.raises(StudioError, match="Kdenlive"):
        lifecycle.reorganize_assets(w, move, update_kdenlive=False)
    lifecycle.reorganize_assets(w, move)
    changed = {p.get("name"): p.text for p in ET.parse(project).iter("property")}
    assert changed["resource"] == "0.5:" + new
    assert changed["warp_resource"] == new and changed["kdenlive:originalurl"] == w.path(new).as_uri()
    assert json.loads(changed["kdenlive:docproperties.studio_baked_effects"])[0]["source_image_path"] == new
    assert changed["kdenlive:clipname"] == image.path


def test_restart_rolls_back_interrupted_relink(scene, monkeypatch):
    w, cid = scene
    image = generate(w, cid, shot_id="sh04")
    new = "visual/interrupted.png"
    before = w.load()[2]
    copy = relink._copy_atomic

    def interrupt(src, dst):
        copy(src, dst)
        raise KeyboardInterrupt
    with monkeypatch.context() as mp:
        mp.setattr(relink, "_copy_atomic", interrupt)
        with pytest.raises(KeyboardInterrupt):
            lifecycle.reorganize_assets(w, [{"asset_id": image.id, "new_relpath": new}])
    assert w.path(new).exists()
    assert Workspace(w.root).load()[2] == before
    assert not w.path(new).exists() and media.filehash(w.asset_path(image)) == image.sha256


def test_five_percent_quota_guards(monkeypatch):
    from backend import native
    from backend.tasks import Waiting

    # Codex: 96% used (4% remaining) MUST raise Waiting; 95% used (5% remaining) passes
    with pytest.raises(Waiting, match="5%"):
        native.check_quota({
            "primary": {"usedPercent": 96},
            "secondary": {"usedPercent": 40},
            "credits": {"hasCredits": False, "unlimited": False},
        })
    native.check_quota({
        "primary": {"usedPercent": 95},
        "secondary": {"usedPercent": 80},
        "credits": {"hasCredits": False, "unlimited": False},
    })

    # AGY: 4% remaining MUST raise Waiting; 5% remaining passes
    monkeypatch.setattr(native.agents, "agy_quota", lambda: [{"group": "Gemini Models", "remaining": 0.04}])
    with pytest.raises(Waiting):
        native.check_agy_quota()
    monkeypatch.setattr(native.agents, "agy_quota", lambda: [{"group": "Gemini Models", "remaining": 0.05}])
    native.check_agy_quota()


def test_relink_updates_style_json_and_bible(scene):
    w, cid = scene
    image = generate(w, cid, shot_id="sh04")
    w.path("visual/style.json").write_text(
        json.dumps({"style_id": "mature-2d-cel-v2.1", "canonical_references": {"long": [image.path]}}),
        encoding="utf-8",
    )
    w.path("visual/style-bible.md").write_text(
        f"# Style Bible\n- Long ref: `{image.path}`\n",
        encoding="utf-8",
    )
    git_service.commit(w.root, "visual: add style docs for relink test")
    new = "visual/characters/long/long-ref-21h10-09-12-2026.png"
    lifecycle.reorganize_assets(w, [{"asset_id": image.id, "new_relpath": new}])
    assert json.loads(w.path("visual/style.json").read_text())["canonical_references"]["long"] == [new]
    assert new in w.path("visual/style-bible.md").read_text()


def test_preview_uses_rooted_pack_and_mix_ignores_sprite_pixels(tmp_path):
    w, cid = _build_fixture_workspace(tmp_path)
    pack = "visual/animation/mouth-sprites"
    w.path(pack).mkdir(parents=True, exist_ok=True)
    sprite = w.path(pack + "/miệng.png")
    Image.new("RGB", (5, 5), "red").save(sprite)
    w.mutate(lambda p, c: setattr(c.metadata.animation_profile, "mouth_sprite_dir", pack))
    job = _SyncJob(w)
    preview = timeline.render(job, {"chapter_id": cid, "preview": True})["asset_id"]
    mix = timeline.render(job, {"chapter_id": cid, "mix": True})["asset_id"]
    c = w.load()[1]
    first = freshness.evaluate_assets(w, c)
    assert first[preview]["freshness"] == first[mix]["freshness"] == "CURRENT"
    Image.new("RGB", (5, 5), "blue").save(sprite)
    second = freshness.evaluate_assets(w, c)
    assert second[preview]["freshness"] == "STALE" and second[mix]["freshness"] == "CURRENT"
