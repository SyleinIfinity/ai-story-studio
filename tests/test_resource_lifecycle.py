import subprocess

import pytest

from backend import api, git_service as git, lifecycle, media, migration, tasks
from backend.models import Asset, Clip, Line, Profile, Segment, Shot
from backend.storage import StudioError, Waiting, Workspace, digest


@pytest.fixture
def work(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    return Workspace(root).create("Test")


def run_git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root).decode().strip()


def inventory(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("boundary", ["remote", "nested-lfs", "linked", "enclosing", "remote-error"])
def test_preflight_has_no_side_effects(work, tmp_path, monkeypatch, boundary):
    root = work.root
    if boundary == "remote":
        run_git(root, "remote", "add", "forbidden", "local.invalid")
    elif boundary == "nested-lfs":
        marker = root / "visual/hidden/.gitattributes"
        marker.parent.mkdir()
        marker.write_text("*.png filter=lfs")
    elif boundary == "linked":
        root = tmp_path / "linked"
        run_git(work.root, "worktree", "add", "-b", "linked", str(root))
    elif boundary == "enclosing":
        run_git(tmp_path, "init", "-q")
    else:
        original = git._run_git

        def broken(cwd, args, **kwargs):
            if args == ["remote"]:
                if kwargs.get("check", True):
                    raise StudioError("remote query failed")
                return subprocess.CompletedProcess(args, 1, "", "remote query failed")
            return original(cwd, args, **kwargs)

        monkeypatch.setattr(git, "_run_git", broken)

    (root / "story/manuscript.md").write_text("uncommitted")
    before = inventory(root)
    for operation in (
        lambda: git.init_repo(root),
        lambda: git.commit(root, "story: edit"),
        lambda: git.auto_checkpoint(root, "qa", "partial"),
        lambda: git.create_branch(root, "fix/test"),
        lambda: git.switch_branch(root, "main"),
        lambda: git.merge_branch(root, "main"),
        lambda: git.create_tag(root, "release"),
        lambda: git.restore_revision(root, "HEAD"),
        lambda: git.revert_commit(root, "HEAD"),
        lambda: migration.migrate_workspace(root, allow_no_backup=True),
    ):
        with pytest.raises(StudioError):
            operation()
        assert inventory(root) == before


def save_text(w, text):
    p, c, revision = w.load()
    c.chapters[p.chapters[0].id].manuscript = text
    return api.save(api.Save(project=p, content=c, revision=revision))


@pytest.mark.parametrize("boundary", ["view", "close", "task", "idle", "threshold", "switch"])
def test_group_manual_edits(work, tmp_path, monkeypatch, boundary):
    monkeypatch.setattr(api, "workspace", work)
    monkeypatch.setattr(api, "lease", None)
    monkeypatch.setenv("STUDIO_EDIT_SESSION_MAX_SAVES", "3")
    # Compare to the normalized editable documents (older metadata serializes 2 as 2.0).
    work.mutate(lambda p, c: None)
    work.checkpoint("story", "baseline")
    initial = run_git(work.root, "rev-parse", "HEAD")
    cid = work.load()[0].chapters[0].id
    save_text(work, "one")
    save_text(work, "two")
    assert run_git(work.root, "rev-parse", "HEAD") == initial
    session = work.local("edit-session", {})
    assert session["areas"] == ["story"] and session["save_count"] == 2
    assert run_git(work.root, "check-ignore", git.EDIT_SESSION_REL) == git.EDIT_SESSION_REL
    staged = work.path("qa/unrelated.md")
    staged.write_text("pre-staged")
    run_git(work.root, "add", "--", "qa/unrelated.md")
    if boundary == "view":
        api.view(api.View(module="audio", chapter_id=cid))
    elif boundary == "close":
        api.close()
    elif boundary == "task":
        monkeypatch.setattr(tasks, "start", lambda *args: "job")
        api.task(api.TaskRequest(kind="align", chapter_id=cid))
    elif boundary == "threshold":
        save_text(work, "three")
    elif boundary == "switch":
        other = tmp_path / "other"
        other.mkdir()
        monkeypatch.setattr(api, "remember", lambda *args: None)
        api.activate(Workspace(other).create("other"))
        api.close()
    else:
        api.flush_edits()
    assert run_git(work.root, "rev-parse", "HEAD^") == initial
    assert not work.path(git.EDIT_SESSION_REL).exists()
    assert run_git(work.root, "show", "--format=", "--name-only", "HEAD") == "story/manuscript.md"
    assert run_git(work.root, "diff", "--cached", "--name-only") == "qa/unrelated.md"


def test_automatic_branch_and_reuse(work, monkeypatch):
    monkeypatch.setattr(api, "workspace", work)
    monkeypatch.setattr(tasks, "start", lambda *args: "job")
    cid = work.load()[0].chapters[0].id
    work.mutate(lambda p, c: c.chapters[cid].segments.append(
        Segment(title="S", lines=[Line(text="First"), Line(text="Next")])))
    req = api.TaskRequest(kind="media", media="tts", provider="local", chapter_id=cid)
    api.task(req)
    branch = run_git(work.root, "branch", "--show-current")
    assert branch.startswith("work/audio/")
    api.task(req)
    assert run_git(work.root, "branch", "--show-current") == branch
    git.create_branch(work.root, "fix/timing")
    api.task(req)
    assert run_git(work.root, "branch", "--show-current") == "fix/timing"


@pytest.mark.parametrize("error,status", [(tasks.Cancelled, "cancelled"), (Waiting, "waiting"),
                                          (StudioError, "failed")])
def test_partial_generation_checkpoint(work, monkeypatch, error, status):
    cid = work.load()[0].chapters[0].id
    def setup(p, c):
        c.chapters[cid].segments = [Segment(title="First"), Segment(title="Second")]
        c.production.native_attempts["used"] = 1
    work.mutate(setup)
    job = tasks.Job(work, "media", {})
    update = job.update
    def interrupt(message, progress=None, event=False):
        if "2/2" in message:
            raise error("stop")
        update(message, progress, event)
    monkeypatch.setattr(job, "update", interrupt)
    job.execute(lambda j: media.generate(j, dict(media="image", provider="mock", chapter_id=cid)))
    assert job.data["status"] == status
    _, content, _ = work.load()
    assert len(content.assets) == 1
    assert git.file_in_history(work.root, content.assets[0].path)
    assert "partial" in git.status(work.root)["head_message"]
    assert content.production.native_attempts == {"used": 1}


def test_restart_recovery_is_scoped_and_idempotent(work):
    work.path("story/manuscript.md").write_text("older manual work")
    job = tasks.Job(work, "media", {})
    work.path("visual/generated.png").write_bytes(b"partial output")
    tasks.history(work, recover=True)
    assert tasks.history(work, recover=True)[0]["status"] == "interrupted"
    assert job.data["id"] in git.status(work.root)["head_message"]
    assert run_git(work.root, "show", "--format=", "--name-only", "HEAD") == "visual/generated.png"


def setup_candidates(w, *, checkpoint=True):
    old, new = [
        Asset(title=name, source="fixture", path=f"visual/{name}.png",
              sha256=digest(name.encode()), category="illustrations", kind="image")
        for name in ("original", "candidate")
    ]
    new.parameters["lifecycle_status"] = "candidate"
    for asset in (old, new):
        w.asset_path(asset).write_bytes(asset.title.encode())
    def setup(p, c):
        c.assets.extend((old, new))
        ch = c.chapters[p.chapters[0].id]
        ch.storyboard.append(Shot(segment_id="s", asset_id=old.id, references=[old.id]))
        ch.timeline.clips.append(Clip(track="V1", duration_ms=100, asset_id=old.id))
        c.characters.append(Profile(name="character", references=[old.id]))
        c.backgrounds.append(Profile(name="room", references=[old.id]))
    w.mutate(setup)
    if checkpoint:
        w.checkpoint("visual", "fixtures")
    return old, new


@pytest.mark.parametrize("protection", ["none", "kdenlive", "sidecar", "shared"])
def test_promote_updates_consumers_and_preserves_export_sources(work, protection):
    old, new = setup_candidates(work)
    if protection == "kdenlive":
        work.path("output/edit.kdenlive").write_text(
            f'<mlt><producer><property name="resource">../{old.path}</property></producer></mlt>')
    elif protection == "sidecar":
        work.path("output/bundle-manifest.json").write_text(
            '{"baked_effects":[{"source_image_path":"visual/original.png"}]}')
    elif protection == "shared":
        work.mutate(lambda p, c: c.assets.append(old.model_copy(update={"id": "shared"})))
    result = lifecycle.promote_candidate(work, new.id, old.id, remove_superseded=True)
    assert result["removed"] == (protection == "none")
    assert work.asset_path(old).exists() == (protection != "none")
    assert work.asset_path(new).read_bytes() == b"candidate"
    _, c, _ = work.load()
    chapter = next(iter(c.chapters.values()))
    assert chapter.storyboard[0].asset_id == chapter.timeline.clips[0].asset_id == new.id
    assert chapter.storyboard[0].references == c.characters[0].references == c.backgrounds[0].references == [new.id]
    assert c.assets[0].sha256 == old.sha256 and c.assets[1].sha256 == new.sha256
    assert c.assets[0].parameters["superseded_by"] == new.id
    assert run_git(work.root, "show", f"HEAD^:{old.path}") == "original"


def test_invalid_or_rejected_candidate_preserves_approved(work):
    old, new = setup_candidates(work, checkpoint=False)
    revision = work.load()[2]
    with pytest.raises(StudioError, match="Git"):
        lifecycle.promote_candidate(work, new.id, old.id, remove_superseded=True)
    assert work.load()[2] == revision
    work.asset_path(new).write_bytes(b"corrupt")
    with pytest.raises(StudioError, match="SHA-256"):
        lifecycle.promote_candidate(work, new.id, old.id)
    assert work.load()[2] == revision
    lifecycle.reject_candidate(work, new.id, "wrong colors")
    _, c, _ = work.load()
    assert c.assets[0] == old and work.asset_path(old).read_bytes() == b"original"
    assert c.assets[1].parameters["lifecycle_status"] == "rejected"
    assert c.characters[0].references == [old.id]


def test_checkpoint_failure_rolls_back_promotion(work, monkeypatch):
    old, new = setup_candidates(work)
    previous = work.load()[2]
    def fail(*args, **kwargs):
        raise StudioError("checkpoint failed")
    monkeypatch.setattr(work, "checkpoint", fail)
    with pytest.raises(StudioError, match="checkpoint failed"):
        lifecycle.promote_candidate(work, new.id, old.id, remove_superseded=True)
    assert work.asset_path(old).read_bytes() == b"original"
    assert work.load()[2] == previous


def test_promoting_a_take_updates_implicit_selection(work):
    cid = work.load()[0].chapters[0].id
    def take(name, line_id="line"):
        asset = Asset(title=name, source="fixture", path=f"audio/{name}.wav", sha256=digest(name.encode()),
                      category="dialogue", kind="audio", chapter_id=cid, line_id=line_id)
        work.asset_path(asset).write_bytes(name.encode())
        return asset
    old, candidate, other = take("old"), take("preview", ""), take("other")
    work.mutate(lambda p, c: c.assets.extend([old, candidate, other]))
    work.checkpoint("audio", "takes")
    lifecycle.promote_candidate(work, candidate.id, old.id, remove_superseded=True)
    assert media.selected_speech(work.load()[1])[(cid, "line")].id == candidate.id
    assert lifecycle.active_references(work)[candidate.path] == [f"speech:{cid}:line"]


def test_ref_with_lfs_rejected_before_edit_flush(work):
    git.create_branch(work.root, "fix/unsafe")
    path = work.path("editing/.gitattributes")
    path.write_text("*.png filter=lfs")
    run_git(work.root, "add", "--", "editing/.gitattributes")
    run_git(work.root, "commit", "-m", "external change")
    run_git(work.root, "checkout", "main")
    work.mutate(lambda p, c: setattr(c.chapters[p.chapters[0].id], "manuscript", "draft"),
                manual_edit=True)
    before = inventory(work.root)
    with pytest.raises(StudioError, match="LFS"):
        git.switch_branch(work.root, "fix/unsafe")
    assert inventory(work.root) == before
