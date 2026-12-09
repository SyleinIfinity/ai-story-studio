"""Promote immutable asset versions and retain the sources of editable exports."""

import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import git_service, media
from .storage import MEDIA_EXT, StudioError, docs, read_json, shared, uid


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _export_references(w, add):
    def reference(value, base, source):
        if value.startswith("file:"):
            value = unquote(urlsplit(value).path)
        value = re.sub(r"^-?\d+(?:\.\d+)?:", "", value)
        if (Path(value).suffix.lower() not in MEDIA_EXT | {".srt", ".ass", ".mlt", ".kdenlive", ".json"}
                or "\n" in value or "\0" in value):
            return
        path = (base / value).resolve()
        if path.is_relative_to(w.root):
            add(path.relative_to(w.root).as_posix(), source)

    sidecars = set(w.path("output").glob("*.json"))
    comps = w.path("editing/compositions")
    for path in comps.rglob("*"):
        if path.is_file():
            add(path.relative_to(w.root).as_posix(), "composition")
            if path.suffix == ".json":
                sidecars.add(path)
    for project in w.root.rglob("*.kdenlive"):
        rel = project.relative_to(w.root)
        if rel.parts[0] in (".git", ".studio"):
            continue
        try:
            xml = ET.parse(w.path(rel)).getroot()
        except ET.ParseError as exc:
            raise StudioError(f"Dự án Kdenlive không hợp lệ: {rel}") from exc
        if xml.tag != "mlt":
            raise StudioError(f"Dự án Kdenlive không hợp lệ: {rel}")
        add(rel.as_posix(), "kdenlive")
        for ext in (".wav", ".srt", ".mp4"):
            sibling = project.with_suffix(ext)
            if sibling.is_file():
                add(sibling.relative_to(w.root).as_posix(), str(rel))
        base = project.parent / xml.get("root", "")
        sidecars.update(project.parent.glob(project.stem + "*.json"))
        for prop in xml.iter("property"):
            value = (prop.text or "").strip()
            if prop.get("name") in ("resource", "warp_resource", "av.filename", "kdenlive:originalurl",
                                    "kdenlive:proxy"):
                reference(value, base, str(rel))
                if value.startswith(("visual/", "editing/", "audio/", "output/")):
                    reference(value, w.root, str(rel))
            elif value.startswith(("[", "{")):
                for entry in _strings(json.loads(value)):
                    reference(entry, base, str(rel))
                    reference(entry, w.root, str(rel))
    for sidecar in sidecars:
        source = str(sidecar.relative_to(w.root))
        add(source, "sidecar")
        for entry in _strings(read_json(w.path(source))):
            reference(entry, sidecar.parent, source)
            reference(entry, w.root, source)


def _asset_consumers(c):
    for chapter in c.chapters.values():
        for clip in chapter.timeline.clips:
            yield clip.asset_id, f"timeline:{clip.id}"
        for shot in chapter.storyboard:
            for ident in (shot.asset_id, *shot.references):
                yield ident, f"storyboard:{shot.id}"
    for profile in c.characters + c.backgrounds:
        for ident in profile.references:
            yield ident, f"profile:{profile.id}"


def active_references(w, content=None) -> dict[str, list[str]]:
    """Index workspace-relative resource paths by the consumers that retain them."""
    c = content if content is not None else w.load()[1]
    assets = {asset.id: asset.path for asset in c.assets}
    refs = defaultdict(set)

    def add(path, source):
        refs[path].add(source)

    for ident, source in _asset_consumers(c):
        if ident in assets:
            add(assets[ident], source)
    for (cid, line), take in media.selected_speech(c).items():
        add(take.path, f"speech:{cid}:{line}")
    _export_references(w, add)
    return {path: sorted(sources) for path, sources in refs.items()}


def _asset(content, ident):
    for asset in content.assets:
        if asset.id == ident:
            return asset
    raise StudioError(f"Không tìm thấy tài nguyên: {ident}")


def replace_references(content, old, candidate):
    if old.kind != candidate.kind or old.id == candidate.id:
        raise StudioError("Tài nguyên thay thế không phù hợp.")
    for chapter in content.chapters.values():
        for clip in chapter.timeline.clips:
            if clip.asset_id == old.id:
                clip.asset_id = candidate.id
        for shot in chapter.storyboard:
            if shot.asset_id == old.id:
                shot.asset_id = candidate.id
            shot.references = [candidate.id if i == old.id else i for i in shot.references]
    for profile in content.characters + content.backgrounds:
        if old.id in profile.references:
            profile.references = list(dict.fromkeys(candidate.id if i == old.id else i for i in profile.references))
    if old.line_id and old.kind == "audio":
        if candidate.line_id and (old.chapter_id, old.line_id) != (candidate.chapter_id, candidate.line_id):
            raise StudioError("Lời đọc thay thế không cùng dòng thoại.")
        candidate.chapter_id = old.chapter_id
        candidate.segment_id = old.segment_id
        candidate.line_id = old.line_id
    candidate.parameters["supersedes"] = old.id
    old.parameters.update(lifecycle_status="superseded", superseded_by=candidate.id)


def promote_candidate(w, candidate_id, supersedes=None, *, remove_superseded=False):
    with w.mutex:
        git_service.preflight(w.root)
        with w.lock():
            remove = None
            paths = {shared["assets"]}
            previous = {}

            def promote(p, c):
                nonlocal remove
                previous.update(docs(p, c))
                candidate = _asset(c, candidate_id)
                source = w.asset_path(candidate)
                if not source.is_file() or media.filehash(source) != candidate.sha256:
                    raise StudioError("SHA-256 của ứng viên không khớp hoặc thiếu tệp.")
                git_service.require_trackable(w.root, candidate.path)
                if candidate.parameters.get("lifecycle_status") in ("rejected", "superseded"):
                    raise StudioError("Ứng viên không còn khả dụng.")
                if supersedes:
                    old = _asset(c, supersedes)
                    replace_references(c, old, candidate)
                candidate.parameters["lifecycle_status"] = "approved"
                if candidate.line_id and candidate.kind == "audio":
                    # Manifest order determines the latest take for this line.
                    c.assets.remove(candidate)
                    c.assets.append(candidate)
                paths.add(candidate.path)
                if supersedes and remove_superseded:
                    path = w.asset_path(old)
                    shared_path = any(a.id != old.id and a.path == old.path for a in c.assets)
                    if path.is_file() and not shared_path and old.path not in active_references(w, c):
                        if media.filehash(path) != old.sha256 or not git_service.file_in_history(w.root, old.path):
                            raise StudioError("Git chưa bảo toàn đúng nội dung tệp bị thay thế.")
                        remove = path
                        paths.add(old.path)

            _, content, _ = w.mutate(promote, changed_paths=paths)
            backup = None
            asset = _asset(content, candidate_id)
            try:
                if remove:
                    temp = w.path(f".studio/cache/{uid()}")
                    remove.replace(temp)
                    backup = temp
                checkpoint = w.checkpoint(
                    "audio" if asset.kind == "audio" else "visual",
                    f"promote {asset.id}",
                    paths=sorted(paths),
                )
            except Exception:
                if backup:
                    backup.replace(remove)
                w.commit(previous, snapshot=False)
                raise
            if backup:
                backup.unlink()
            return {"candidate_id": asset.id, "removed": bool(remove), "checkpoint": checkpoint}


def reject_candidate(w, candidate_id, reason):
    with w.mutex:
        git_service.preflight(w.root)
        with w.lock():
            previous = {}

            def reject(p, c):
                previous.update(docs(p, c))
                candidate = _asset(c, candidate_id)
                if candidate.parameters.get("lifecycle_status") in ("approved", "superseded"):
                    raise StudioError("Không thể loại bỏ tài nguyên đã duyệt.")
                if any(ident == candidate.id for ident, _ in _asset_consumers(c)):
                    raise StudioError("Tài nguyên đang được sử dụng trong dự án.")
                candidate.parameters.update(lifecycle_status="rejected", rejection_reason=reason)

            w.mutate(reject)
            try:
                checkpoint = w.checkpoint("qa", f"reject {candidate_id}", paths=[shared["assets"]])
            except Exception:
                w.commit(previous, snapshot=False)
                raise
            return {"candidate_id": candidate_id, "checkpoint": checkpoint}
