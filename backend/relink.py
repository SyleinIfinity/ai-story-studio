"""Path adapters and recoverable publication for workspace asset relocations."""

import html
import json
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from . import git_service, media
from .storage import MEDIA_EXT, StudioError, atomic, digest, encode, read_json, shared, uid


def _resource(w, rel):
    path = w.path(rel)
    parts = path.relative_to(w.root).parts
    media_tree = parts[0] in ("audio", "visual", "production", "review")
    composition = parts[:2] == ("editing", "compositions")
    sidecar = (composition and path.suffix.lower() in (".mlt", ".json")) or path.name == "manifest.json"
    if (any(part.startswith(".") for part in parts) or not (media_tree or composition)
            or not (sidecar or path.suffix.lower() in MEDIA_EXT)):
        raise StudioError(f"Đường dẫn tài nguyên không hợp lệ: {rel}")
    return path


def _plan(w, c, moves):
    by_id = {a.id: a for a in c.assets}
    mapping = {}
    for move in moves:
        if not isinstance(move, dict) or not isinstance(move.get("new_relpath"), str):
            raise StudioError("Thiếu đường dẫn đích.")
        if not move.get("asset_id") and not isinstance(move.get("old_relpath"), str):
            raise StudioError("Thiếu đường dẫn nguồn.")
        if "asset_id" in move:
            asset = by_id.get(move["asset_id"])
            if not asset or move.get("old_relpath", asset.path) != asset.path:
                raise StudioError("Tài nguyên hoặc đường dẫn nguồn đã thay đổi.")
            source = w.asset_path(asset)
        else:
            source = _resource(w, move["old_relpath"])
        source = _resource(w, source.relative_to(w.root))
        dest = _resource(w, move["new_relpath"])
        if source == dest or mapping.get(source, dest) != dest or source.suffix.lower() != dest.suffix.lower():
            raise StudioError(f"Di chuyển trùng lặp hoặc sai phần mở rộng: {source.name}")
        mapping[source] = dest

    # The pack manifest follows a whole-pack move, and keeps its runtime filename.
    profile = c.metadata.animation_profile
    pack = (w.root / profile.mouth_sprite_dir).resolve() if profile.mouth_sprite_dir else None
    new_pack = pack
    if pack and pack.is_relative_to(w.root):
        manifest = pack / "manifest.json"
        if manifest in mapping:
            if mapping[manifest].name != "manifest.json":
                raise StudioError("Tên manifest.json của bộ sprite phải được giữ nguyên.")
            new_pack = mapping[manifest].parent
        elif pack.is_dir():
            files = {f for f in pack.rglob("*") if f.is_file() and f != manifest}
            if files and files <= mapping.keys():
                # A full pack can be flattened or retain its nested character folders.
                new_pack = Path(os.path.commonpath([mapping[f].parent for f in files]))
                if new_pack != w.root and new_pack != pack:
                    if manifest.is_file():
                        mapping[_resource(w, manifest.relative_to(w.root))] = new_pack / "manifest.json"
                else:
                    new_pack = pack
        if new_pack != pack:
            profile.mouth_sprite_dir = new_pack.relative_to(w.root).as_posix()
    seen = set()
    for source, dest in mapping.items():
        _resource(w, dest.relative_to(w.root))
        if not source.is_file():
            raise StudioError(f"Thiếu tệp nguồn: {source}")
        if dest.parent.exists() and not dest.parent.is_dir():
            raise StudioError(f"Thư mục đích không hợp lệ: {dest.parent}")
        key = str(dest).casefold()
        if key in seen:
            raise StudioError(f"Đích trùng: {dest}")
        seen.add(key)
        for component in (dest, *dest.parents):
            if component == w.root:
                break
            if component.parent.is_dir():
                for existing in component.parent.iterdir():
                    if existing.name.casefold() == component.name.casefold() and existing != component:
                        raise StudioError(f"Đích trùng tên: {existing}")
        if dest.exists() and dest not in mapping:
            raise StudioError(f"Đích đã tồn tại: {dest}")
    return mapping, pack, new_pack


def _link(value, mapping, base, new_base=None, *, uri=False):
    """Resolve relative to the original owner, then express relative to the new owner."""
    if not value or "\n" in value or "\0" in value:
        return value
    prefix = ""
    speed = re.match(r"^-?\d+(?:\.\d+)?:", value)
    if speed:
        prefix, value = speed.group(), value[speed.end():]
    parsed = urlsplit(value) if uri or value.startswith("file:") else None
    if parsed and (parsed.scheme not in ("", "file") or parsed.netloc or not parsed.path):
        return prefix + value
    raw = unquote(parsed.path) if parsed else value
    original = (base / raw).resolve()
    dest = mapping.get(original, original)
    new_base = new_base or base
    if dest == original and (base == new_base or not original.is_file()):
        return prefix + value
    replacement = str(dest) if Path(raw).is_absolute() else os.path.relpath(dest, new_base)
    if parsed:
        replacement = urlunsplit(parsed._replace(path=quote(replacement, safe="/:")))
    return prefix + replacement


def _json_links(data, mapping, root, base, new_base=None):
    if isinstance(data, dict):
        return {k: _json_links(v, mapping, root, base, new_base) for k, v in data.items()}
    if isinstance(data, list):
        return [_json_links(v, mapping, root, base, new_base) for v in data]
    if isinstance(data, str):
        if data.startswith(("visual/", "audio/", "editing/", "output/")):
            return _link(data, mapping, root)
        return _link(data, mapping, base, new_base)
    return data


class _ReviewLinks(HTMLParser):
    """Patch actual link attributes in-place and retain the rest of the HTML verbatim."""
    attr = re.compile(r"""([^\s=/>]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""", re.S)

    def __init__(self, source, rewrite):
        super().__init__(convert_charrefs=False)
        self.rewrite = rewrite
        self.edits = []
        self.starts = [0] + [m.end() for m in re.finditer("\n", source)]
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        line, col = self.getpos()
        start = self.starts[line - 1] + col
        raw = self.get_starttag_text()
        for m in self.attr.finditer(raw, re.match(r"<[^\s/>]+", raw).end()):
            if m[1].lower() not in ("src", "href") or m[2] is None:
                continue
            token = m[2]
            quoted = token.startswith(('"', "'"))
            value = html.unescape(token[1:-1] if quoted else token)
            replacement = self.rewrite(value)
            if replacement != value:
                escaped = html.escape(replacement, quote=True)
                quote_char = token[0] if quoted else '"'
                self.edits.append((start + m.start(2), start + m.end(2), quote_char + escaped + quote_char))


def _reference_edits(w, mapping, pack, new_pack, update_kdenlive, update_review_html):
    edits = {}
    versions = {}
    comps = w.path("editing/compositions")
    json_files = set(comps.rglob("*.json")) | set(w.path("output").glob("*.json"))
    style_json = w.path("visual/style.json")
    if style_json.is_file():
        json_files.add(style_json)
    if pack and pack.is_relative_to(w.root) and pack.is_dir():
        json_files.update(pack.rglob("*.json"))
    for source in mapping:
        if source.suffix.lower() == ".json":
            json_files.add(source)
        elif source.suffix.lower() == ".png":
            for parent in source.parents:
                if parent == w.root:
                    break
                if (parent / "manifest.json").is_file():
                    json_files.add(parent / "manifest.json")
                    break
    projects = set(w.path("output").glob("*.kdenlive")) | set(comps.rglob("*.mlt"))
    for path in projects:
        path = w.path(path.relative_to(w.root))
        original = path.read_bytes()
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
        try:
            xml = ET.fromstring(original, parser=parser)
        except ET.ParseError as exc:
            raise StudioError(f"Dự án Kdenlive không hợp lệ: {path.name}") from exc
        dest = mapping.get(path, path)
        base = (path.parent / xml.get("root", "")).resolve()
        new_base = (dest.parent / xml.get("root", "")).resolve()
        changed = False
        for prop in xml.iter("property"):
            name, value = prop.get("name", ""), prop.text or ""
            if name in ("resource", "warp_resource", "kdenlive:originalurl", "kdenlive:proxy", "av.filename"):
                new = _link(value, mapping, base, new_base)
            elif re.split(r"[.:]", name)[-1] in ("studio_baked_effects", "subtitlesList"):
                data = json.loads(value)
                linked = _json_links(data, mapping, w.root, base, new_base)
                new = value if linked == data else json.dumps(linked, ensure_ascii=False)
            else:
                continue
            if new != value:
                prop.text, changed = new, True
        if changed:
            if not update_kdenlive:
                raise StudioError(f"Dự án Kdenlive còn tham chiếu tệp cũ: {path.name}")
            versions[path] = digest(original)
            edits[dest] = ET.tostring(xml, encoding="utf-8", xml_declaration=True)
    for path in json_files:
        path = w.path(path.relative_to(w.root))
        dest = mapping.get(path, path)
        original = path.read_bytes()
        data = json.loads(original)
        linked = _json_links(data, mapping, w.root, path.parent, dest.parent)
        if path == w.path("output/bundle-manifest.json"):
            # Render provenance describes historical inputs, even if their paths move.
            for key in ("input_git_commit", "deliverable_provenance"):
                if key in data:
                    linked[key] = data[key]
            row = linked.get("deliverables", {}).get("kdenlive", {})
            project = w.path(row["path"]) if row.get("path") else None
            if project in edits:
                if row.get("sha256") and media.filehash(project) != row["sha256"]:
                    raise StudioError("Dự án Kdenlive đã được chỉnh sửa bên ngoài.")
                row.update(sha256=digest(edits[project]), size_bytes=len(edits[project]))
                provenance = linked.get("deliverable_provenance", {})
                kdenlive_provenance = provenance.get("kdenlive", {
                    "input_git_commit": data.get("input_git_commit", ""),
                    "rendered_at": data.get("timestamp_iso", ""),
                })
                linked["deliverable_provenance"] = {
                    **provenance,
                    "kdenlive": {**kdenlive_provenance, "sha256": row["sha256"], "relinked": True},
                }
            profile = linked.get("animation_profile", {})
            if pack and pack != new_pack and (w.root / profile.get("mouth_sprite_dir", "")).resolve() == pack:
                profile["mouth_sprite_dir"] = new_pack.relative_to(w.root).as_posix()
        if data != linked:
            versions[path] = digest(original)
            edits[dest] = encode(linked)
    for path in w.path("review").rglob("*.html"):
        path = w.path(path.relative_to(w.root))
        source = path.read_bytes().decode("utf-8")
        parser = _ReviewLinks(source, lambda url: _link(url, mapping, path.parent, uri=True))
        if parser.edits:
            if not update_review_html:
                raise StudioError(f"Trang đánh giá còn tham chiếu tệp cũ: {path.name}")
            versions[path] = digest(source.encode("utf-8"))
            for start, end, replacement in reversed(parser.edits):
                source = source[:start] + replacement + source[end:]
            edits[path] = source.encode("utf-8")
    style_bible = w.path("visual/style-bible.md")
    if style_bible.is_file():
        original_md = style_bible.read_bytes()
        text_md = original_md.decode("utf-8")
        updated_md = text_md
        for old_p, new_p in mapping.items():
            old_rel = old_p.relative_to(w.root).as_posix()
            new_rel = new_p.relative_to(w.root).as_posix()
            if old_rel in updated_md:
                updated_md = updated_md.replace(old_rel, new_rel)
        if updated_md != text_md:
            versions[style_bible] = digest(original_md)
            edits[style_bible] = updated_md.encode("utf-8")
    return edits, versions


_JOURNAL = ".studio/cache/relink-pending.json"


def _copy_atomic(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".relink-")
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            shutil.copyfileobj(inp, out, length=1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, dest)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _restore(w, stage, originals):
    for i, (rel, checksum) in enumerate(originals):
        dest = w.path(rel)
        parts = Path(rel).parts
        if rel not in (shared["metadata"], shared["assets"]) and not (
            (parts[0] == "review" and dest.suffix == ".html") or
            (len(parts) == 2 and parts[0] == "output" and dest.suffix in (".json", ".kdenlive"))
        ):
            _resource(w, rel)
        if checksum is None:
            dest.unlink(missing_ok=True)
        else:
            backup = w.path((stage / str(i)).relative_to(w.root))
            if media.filehash(backup) != checksum:
                raise StudioError(f"Bản sao phục hồi không hợp lệ: {rel}")
            _copy_atomic(backup, dest)


def recover(w):
    journal = w.path(_JOURNAL)
    entry = read_json(journal)
    if not re.fullmatch(r"[0-9a-f]{32}", entry["id"]):
        raise StudioError("Nhật ký di chuyển không hợp lệ.")
    stage = w.path(".studio/cache/relink-" + entry["id"])
    _restore(w, stage, entry["originals"])
    journal.unlink()
    shutil.rmtree(stage)


def reorganize(w, moves, update_kdenlive, update_review_html, commit_message):
    from .lifecycle import active_references, _asset_consumers
    with w.mutex, w.lock():
        git_service.preflight(w.root)
        _, c, _ = w.load_unlocked()
        if not moves:
            return {"moves": [], "checkpoint": None}
        mapping, pack, new_pack = _plan(w, c, moves)
        if not git_service.status(w.root)["clean"]:
            w.checkpoint("editing", "bao toan du lieu truoc khi di chuyen tai nguyen")
        hashes = {}
        for source in mapping:
            rel = source.relative_to(w.root).as_posix()
            hashes[source] = media.filehash(source)
            if not git_service.file_in_history(w.root, rel):
                raise StudioError(f"Git chưa bảo toàn tệp nguồn: {rel}")

        edits, versions = _reference_edits(w, mapping, pack, new_pack, update_kdenlive, update_review_html)
        for a in c.assets:
            source = w.asset_path(a)
            if source in mapping:
                if a.sha256 != hashes[source]:
                    raise StudioError(f"SHA-256 không khớp: {a.path}")
                a.path = mapping[source].relative_to(w.root).as_posix()
                w.asset_path(a)
        # Write only documents with changed locators. All other model fields are immutable.
        for key in ("assets", "metadata"):
            path = w.path(shared[key])
            raw = path.read_bytes()
            original = json.loads(raw)
            changed = False
            if key == "assets":
                for row, asset in zip(original, c.assets, strict=True):
                    if row["path"] != asset.path:
                        row["path"] = asset.path
                        changed = True
            elif pack != new_pack:
                original["animation_profile"]["mouth_sprite_dir"] = c.metadata.animation_profile.mouth_sprite_dir
                changed = True
            else:
                continue
            if changed:
                versions[path] = digest(raw)
                edits[path] = encode(original)

        ident = uid()
        stage = w.path(".studio/cache/relink-" + ident)
        stage.mkdir()
        journal = w.path(_JOURNAL)
        originals = []
        backups = {}
        touched = sorted(set(mapping) | set(mapping.values()) | set(edits))
        checkpoint = None
        publishing = False
        try:
            for i, path in enumerate(touched):
                checksum = None
                if path.is_file():
                    copy = stage / str(i)
                    shutil.copyfile(path, copy)
                    checksum = media.filehash(copy)
                    if checksum != hashes.get(path, checksum) or checksum != versions.get(path, checksum):
                        raise StudioError(f"Tệp đã thay đổi: {path.name}")
                    backups[path] = copy
                originals.append((path.relative_to(w.root).as_posix(), checksum))

            for rel, checksum in originals:
                path = w.path(rel)
                actual = media.filehash(path) if path.exists() else None
                if actual != checksum:
                    raise StudioError(f"Tệp đã thay đổi trong khi chuẩn bị: {rel}")
            undo = encode({"id": ident, "originals": originals})
            atomic(journal, undo)
            publishing = True
            for source, dest in mapping.items():
                _copy_atomic(backups[source], dest)
                if media.filehash(dest) != hashes[source]:
                    raise StudioError(f"SHA-256 không khớp sau di chuyển: {dest.name}")
                git_service.require_trackable(w.root, dest.relative_to(w.root).as_posix())
            for path, data in edits.items():
                atomic(path, data)

            # Validate the published document graph before retiring any non-cycle source.
            _, updated, _ = w.read_documents(w.root)
            asset_paths = {a.id: w.asset_path(a) for a in updated.assets}
            for ident, consumer in _asset_consumers(updated):
                if ident and (ident not in asset_paths or not asset_paths[ident].is_file()):
                    raise StudioError(f"Thiếu tài nguyên đang sử dụng: {consumer}")
            refs = active_references(w, updated)
            obsolete = mapping.keys() - set(mapping.values())
            retired_docs = {p.relative_to(w.root).as_posix() for p in obsolete if p.suffix == ".json"}
            for source in obsolete:
                rel = source.relative_to(w.root).as_posix()
                if set(refs.get(rel, ())) - retired_docs - {"composition", "sidecar"}:
                    raise StudioError(f"Tệp cũ vẫn được tham chiếu: {rel}")
            for source in obsolete:
                source.unlink()
            # Once all paths resolve, a crash may safely leave the completed edit uncommitted.
            journal.unlink()
            if commit_message:
                checkpoint = git_service.commit(w.root, commit_message, paths=[rel for rel, _ in originals])
        except Exception:
            if publishing:
                if not journal.exists():
                    atomic(journal, undo)
                _restore(w, stage, originals)
                journal.unlink()
            raise
        finally:
            if not journal.exists():
                shutil.rmtree(stage)
        return {
            "moves": [{"old_relpath": src.relative_to(w.root).as_posix(),
                       "new_relpath": dst.relative_to(w.root).as_posix(), "sha256": hashes[src]}
                      for src, dst in mapping.items()],
            "checkpoint": checkpoint,
        }
