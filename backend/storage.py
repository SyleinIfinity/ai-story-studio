import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from threading import RLock

from filelock import FileLock
from platformdirs import user_data_path
from pydantic import BaseModel, TypeAdapter

from .models import (
    Chapter,
    ChapterRef,
    Content,
    Id,
    Metadata,
    Project,
    Timeline,
    now,
    uid,
)

APP = Path(__file__).resolve().parents[1]
DATA = Path(
    os.environ.get(
        "STORY_STUDIO_DATA", user_data_path("AIStoryStudio", appauthor=False)
    )
).resolve()


class StudioError(Exception):
    pass


class Waiting(StudioError):
    pass


class Conflict(StudioError):
    pass


def encode(value):
    if isinstance(value, BaseModel):
        value = value.model_dump()
    return (
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return digest(encode(value))


def safe(root, rel):
    rel = Path(rel)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise StudioError("Đường dẫn không hợp lệ.")
    path = root / rel
    if path.resolve() != path or not path.resolve().is_relative_to(root):
        raise StudioError("Đường dẫn liên kết nằm ngoài phạm vi cho phép.")
    return path


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_text("utf-8"))


def prefs():
    path = DATA / "settings.json"
    return read_json(path) if path.exists() else {}


def patch_prefs(**changes):
    DATA.mkdir(parents=True, exist_ok=True)
    with FileLock(DATA / "settings.lock"):
        data = prefs()
        data.update(changes)
        atomic(DATA / "settings.json", encode(data))


def remember(root, p, content=None):
    row = dict(path=str(root), id=p.id, title=p.title, kind=p.kind, opened=now())
    if content is not None:
        row["scene_count"], row["cover_path"] = card_metadata(content)
    patch_prefs(
        recent=(
            [row] + [r for r in prefs().get("recent", []) if r["path"] != str(root)]
        )[:30]
    )


def chapter_paths(p, cid):
    single = p.kind == "OneShot"
    s = "story" if single else f"story/chapters/{cid}"
    a = "audio" if single else f"audio/chapters/{cid}"
    e = "editing" if single else f"editing/chapters/{cid}"
    return dict(
        manuscript=f"{s}/manuscript.md",
        outline=f"{s}/outline.json",
        style=f"{s}/visual-style.json",
        segments=f"{s}/segments/index.json",
        storyboard=f"{e}/storyboard.json",
        audio_plan=f"{a}/plan.json",
        timeline=f"{e}/timeline.json",
        audio=f"{a}/audio-timeline.json",
    )


shared = {
    "production": "editing/production-requests.json",
    "metadata": "story/metadata.json",
    "characters": "story/characters/index.json",
    "backgrounds": "story/backgrounds/index.json",
    "bible": "story/story-bible.json",
    "state": "story/story-state.json",
    "voices": "audio/voice-profiles/index.json",
    "assets": "editing/asset-manifest.json",
    "render": "editing/render-settings.json",
}


def card_metadata(c):
    from .media import usable_in_draft

    count = sum(len(ch.segments) for ch in c.chapters.values())
    assigned = {sh.asset_id for ch in c.chapters.values() for sh in ch.storyboard}
    cover = next((a.path for a in c.assets if a.kind == "image" and usable_in_draft(a)
                         and (a.id in assigned or a.category == "thumbnails")
                         and a.path.startswith("visual/")), "")
    return count, cover


def docs(p, c):
    p.scene_count, p.cover_path = card_metadata(c)
    d = c.model_dump()
    files = {
        "project.json": encode(p),
        **{path: encode(d[k]) for k, path in shared.items()},
    }
    for ref in p.chapters:
        ch = d["chapters"][ref.id]
        for k, path in chapter_paths(p, ref.id).items():
            if k == "audio":
                tl = ch["timeline"]
                value = {
                    **tl,
                    "clips": [x for x in tl["clips"] if x["track"].startswith("A")],
                    "muted": [x for x in tl["muted"] if x.startswith("A")],
                }
            elif k == "timeline":
                tl = ch[k]
                value = {
                    **tl,
                    "clips": [x for x in tl["clips"] if x["track"].startswith("V")],
                    "muted": [x for x in tl["muted"] if x.startswith("V")],
                }
            else:
                value = ch[k]
            files[path] = value.encode() if k == "manuscript" else encode(value)
    return files


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if (
            self.root.is_relative_to(APP)
            or self.root.is_relative_to(DATA)
            or APP.is_relative_to(self.root)
            or DATA.is_relative_to(self.root)
        ):
            raise StudioError(
                "Chọn thư mục dự án riêng, bên ngoài mã nguồn và cấu hình ứng dụng."
            )
        self.mutex = RLock()
        self._filelock = None

    def path(self, rel):
        return safe(self.root, rel)

    def lock(self):
        if self._filelock is None:
            self._filelock = FileLock(self.path(".studio/workspace.lock"), timeout=8)
        return self._filelock

    def create(self, title, kind="OneShot", language="Tiếng Việt", metadata=None):
        if not self.root.is_dir() or any(self.root.iterdir()):
            raise StudioError("Chọn một thư mục trống để tạo dự án.")
        from . import git_service

        git_service.preflight(self.root, allow_uninitialized=True)
        ref = ChapterRef(title=title if kind == "OneShot" else "Chương 1")
        p = Project(title=title, kind=kind, language=language, chapters=[ref])
        c = Content(metadata=metadata or Metadata(), chapters={ref.id: Chapter()})
        git_service.ensure_canonical_layout(
            self.root, title=title, kind=kind, language=language
        )
        with self.lock():
            self.commit(docs(p, c), snapshot=False)
            for name, val in [("agent-sessions", {}), ("status", {})]:
                atomic(self.path(f".studio/{name}.json"), encode(val))
            git_service.sync_quota_ledger(self.root, c.production.model_dump())
            git_service.init_repo(
                self.root,
                title=title,
                kind=kind,
                language=language,
                initial_commit=True,
            )
        return self

    def recover(self):
        if self.path(".studio/cache/relink-pending.json").exists():
            from . import relink
            relink.recover(self)
        journal = self.path(".studio/pending.json")
        if journal.exists():
            entry = read_json(journal)
            # A journal only restores known documents. Derive allowable paths from the staged project.
            stage = self.path(
                f".studio/cache/{TypeAdapter(Id).validate_python(entry['id'])}"
            )
            proj = Project.model_validate(read_json(safe(stage, "project.json")))
            from .git_service import EDIT_SESSION_REL

            allowed = {"project.json", EDIT_SESSION_REL, *shared.values()}
            for ref in proj.chapters:
                allowed.update(chapter_paths(proj, ref.id).values())
            for rel in entry["files"]:
                proposal_record = re.fullmatch(r"\.studio/(?:tasks|receipts)/[a-zA-Z0-9_-]{1,80}\.json", rel)
                if rel not in allowed and not proposal_record:
                    raise StudioError("Nhật ký phục hồi không hợp lệ.")
                atomic(self.path(rel), safe(stage, rel).read_bytes())
            journal.unlink()
            shutil.rmtree(stage)

    def commit(self, files, snapshot=True, manual_edit=False):
        changed = {
            k: v
            for k, v in files.items()
            if not self.path(k).exists() or self.path(k).read_bytes() != v
        }
        if not changed:
            return []
        if manual_edit:
            from . import git_service

            git_service.ensure_session_ignored(self.root)
            changed[git_service.EDIT_SESSION_REL] = encode(git_service.record_edit_session(self.root, changed))
        rev = uid()
        stage = self.path(f".studio/cache/{rev}")
        if snapshot and self.path("project.json").exists():
            backup = self.path(f".studio/versions/{rev}")
            previous_paths = set(files)
            try:
                previous = Project.model_validate(read_json(self.path("project.json")))
            except ValueError:
                previous = None
            if previous:
                for chapter in previous.chapters:
                    previous_paths.update(chapter_paths(previous, chapter.id).values())
            for k in previous_paths:
                f = self.path(k)
                if f.is_file():
                    atomic(safe(backup, k), f.read_bytes())
            atomic(
                safe(backup, "version-info.json"),
                encode(dict(time=now(), files=list(changed))),
            )
            # Only prune legacy .studio/versions on Git-managed workspaces (never destroy legacy non-Git history!).
            vdir = self.path(".studio/versions")
            if vdir.is_dir() and (self.root / ".git").is_dir():
                vrows = []
                for vf in vdir.glob("*/version-info.json"):
                    try:
                        vrows.append((read_json(vf).get("time", ""), vf.parent))
                    except Exception:
                        pass
                vrows.sort(key=lambda item: item[0], reverse=True)
                for _, old_dir in vrows[5:]:
                    shutil.rmtree(old_dir, ignore_errors=True)
        atomic(safe(stage, "project.json"), files["project.json"])
        for k, v in changed.items():
            atomic(safe(stage, k), v)
        atomic(
            self.path(".studio/pending.json"), encode(dict(id=rev, files=list(changed)))
        )
        self.recover()
        if "editing/production-requests.json" in changed:
            from . import git_service

            git_service.sync_quota_ledger(self.root)
        return list(changed)

    def load_unlocked(self):
        self.recover()
        if self.path(".studio/quota-ledger.json").is_file():
            from . import git_service

            git_service.sync_quota_ledger(self.root, ensure_production_file=True)
        return self.read_documents(self.root)

    def read_documents(self, folder):
        p = Project.model_validate(read_json(safe(folder, "project.json")))
        if len({r.id for r in p.chapters}) != len(p.chapters) or (
            p.kind == "OneShot" and len(p.chapters) != 1
        ):
            raise StudioError("Danh sách chương không hợp lệ.")
        files = {}

        def read(rel):
            data = safe(folder, rel).read_bytes()
            files[rel] = digest(data)
            return data.decode("utf-8") if rel.endswith(".md") else json.loads(data)

        read("project.json")
        body = {
            k: read(v)
            for k, v in shared.items()
            if k != "production" or safe(folder, v).exists()
        }
        body["chapters"] = {}
        for ref in p.chapters:
            ch = {k: read(v) for k, v in chapter_paths(p, ref.id).items()}
            a = Timeline.model_validate(ch.pop("audio")).model_dump()
            tl = Timeline.model_validate(ch["timeline"]).model_dump()
            ch["timeline"] = tl
            tl["clips"] += a["clips"]
            tl["muted"] += a["muted"]
            body["chapters"][ref.id] = ch
        c = Content.model_validate(body)
        for a in c.assets:
            self.asset_path(a)
        return p, c, fingerprint(files)

    def load(self):
        if (
            not self.path("project.json").is_file()
            and not self.path(".studio/pending.json").is_file()
        ):
            raise StudioError("Thư mục chưa chứa dự án AI Story Studio.")
        self.path(".studio").mkdir(exist_ok=True)
        with self.mutex, self.lock():
            return self.load_unlocked()

    def mutate(self, fn, expected=None, *, manual_edit=False, changed_paths=None):
        with self.mutex, self.lock():
            p, c, rev = self.load_unlocked()
            if expected is not None and rev != expected:
                raise Conflict(
                    "Tệp đã thay đổi. Sao chép phần đang sửa rồi tải lại dự án."
                )
            fn(p, c)
            c = Content.model_validate(c.model_dump())
            saved = self.commit(docs(p, c), manual_edit=manual_edit)
            if changed_paths is not None:
                changed_paths.update(saved)
            return self.load_unlocked()

    def asset_path(self, a):
        path = self.path(a.path)
        if (
            Path(a.path).parts[0] not in ("visual", "audio", "output", "editing")
            or path.suffix.lower() not in MEDIA_EXT
        ):
            raise StudioError("Tài nguyên phải là tệp đa phương tiện trong dự án.")
        return path

    def checkpoint(self, category, summary, paths=None):
        """Create an automatic local Git checkpoint if the workspace is Git-initialized."""
        from . import git_service

        with self.mutex, self.lock():
            return git_service.auto_checkpoint(
                self.root, category, summary, paths=paths
            )

    def versions(self):
        directory = self.path(".studio/versions")
        versions = []
        for file in directory.glob("*/version-info.json"):
            info = read_json(self.path(file.relative_to(self.root)))
            versions.append(
                {"id": file.parent.name, "time": info["time"], "files": info["files"]}
            )
        return sorted(versions, key=lambda row: row["time"], reverse=True)

    def restore(self, vid):
        from . import git_service

        # Seed monotonic quota ledger from live state BEFORE restoring an older snapshot!
        ledger_before = git_service.sync_quota_ledger(self.root)
        folder = self.path(".studio/versions/" + TypeAdapter(Id).validate_python(vid))
        p, c, _ = self.read_documents(folder)
        self.commit(docs(p, c))
        git_service.sync_quota_ledger(
            self.root, ledger_before, ensure_production_file=True
        )

    def local(self, name, default):
        path = self.path(".studio/" + name + ".json")
        return read_json(path) if path.exists() else default

    def set_local(self, name, data):
        atomic(self.path(".studio/" + name + ".json"), encode(data))


MEDIA_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".wav",
    ".mp3",
    ".ogg",
    ".flac",
    ".m4a",
    ".aac",
    ".mp4",
    ".mov",
    ".mkv",
}
