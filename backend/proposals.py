"""Preview and reverse actual acceptance changes using stable entity IDs."""

from . import git_service, story
from .models import Content, Proposal
from .storage import Conflict, StudioError, docs, encode, fingerprint
from .ux_errors import UndoConflict


def apply(p, c, row, proposal):
    result = row["result"]
    cid = result["chapter_id"]
    value = proposal.model_copy(deep=True)
    selected = result.get("selection")
    if selected and value.manuscript is not None:
        old = c.chapters[cid].manuscript
        if old.count(selected) != 1:
            raise Conflict(
                "Đoạn được chọn không còn duy nhất. Hãy sửa trực tiếp trong bản thảo."
            )
        value.manuscript = old.replace(selected, value.manuscript, 1)
    target = row["params"].get("segment_id")
    if target and value.segments is not None:
        if len(value.segments) != 1:
            raise StudioError("Chỉ có thể thay một phân đoạn đã chọn.")
        existing = c.chapters[cid].segments
        index = next((i for i, s in enumerate(existing) if s.id == target), None)
        if index is None:
            raise StudioError("Phân đoạn được chọn đã thay đổi.")
        value.segments[0].id = target
        existing[index] = value.segments[0]
        value.segments = None
    if target and value.storyboard is not None:
        if any(s.segment_id != target for s in value.storyboard):
            raise StudioError("Cảnh quay tham chiếu sai phân đoạn.")
        value.storyboard = [
            s for s in c.chapters[cid].storyboard if s.segment_id != target
        ] + value.storyboard
    story.accept(p, c, cid, value)


ABSENT = {"$absent": True}
ORDER = "$order"
LABELS = {
    "manuscript": "Bản thảo",
    "outline": "Dàn ý",
    "segments": "Cảnh phim",
    "lines": "Lời đọc",
    "storyboard": "Cảnh quay",
    "clips": "Đoạn dựng",
    "audio_plan": "Kế hoạch âm thanh",
    "voices": "Giọng đọc",
    "characters": "Nhân vật",
    "backgrounds": "Bối cảnh",
    "bible": "Sổ truyện",
    "state": "Diễn biến",
    "title": "Tên cảnh",
    "text": "Lời đọc",
    "speaker": "Người nói",
    "emotion": "Cảm xúc",
    "start_ms": "Điểm bắt đầu",
    "duration_ms": "Thời lượng",
    "volume": "Âm lượng",
}


def diff(before, after, path=()):
    if before == after:
        return
    if before != ABSENT and after != ABSENT:
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(before.keys() | after.keys()):
                yield from diff(
                    before.get(key, ABSENT), after.get(key, ABSENT), (*path, key)
                )
            return
        if (
            isinstance(before, list)
            and isinstance(after, list)
            and all(isinstance(v, dict) and "id" in v for v in before + after)
        ):
            left, right = [{v["id"]: v for v in items} for items in (before, after)]
            # Preserve order even when an acceptance removes or inserts siblings.
            if list(left) != list(right):
                yield {
                    "path": [*path, ORDER],
                    "before": list(left),
                    "after": list(right),
                }
            for key in dict.fromkeys([*left, *right]):
                yield from diff(
                    left.get(key, ABSENT), right.get(key, ABSENT), (*path, key)
                )
            return
    yield {"path": list(path), "before": before, "after": after}


def lookup(node, path):
    for part in path:
        if isinstance(node, list):
            if part == ORDER:
                return [item["id"] for item in node]
            node = next((v for v in node if v["id"] == part), ABSENT)
        elif isinstance(node, dict):
            node = node.get(part, ABSENT)
        else:
            return ABSENT
    return node


def reverse(data, patches):
    for patch in patches:
        path, after = patch["path"], patch["after"]
        actual = lookup(data, path)
        if path[-1] == ORDER and isinstance(actual, list):
            # Unrelated newly inserted entities may stay. Removed affected IDs may not.
            actual = [key for key in actual if key in set(after)]
        if actual != after:
            raise UndoConflict(
                "Không thể hoàn tác đề xuất vì phần đã áp dụng có chỉnh sửa mới."
            )
    for patch in reversed(patches):
        path, before = patch["path"], patch["before"]
        parent = lookup(data, path[:-1])
        key = path[-1]
        if key == ORDER and isinstance(parent, list):
            by_id = {v["id"]: v for v in parent}
            originals = iter(by_id[i] for i in before if i in by_id)
            parent[:] = [next(originals) if v["id"] in before else v for v in parent]
        elif isinstance(parent, list):
            parent[:] = [item for item in parent if item["id"] != key]
            if before != ABSENT:
                parent.append(before)
        elif before == ABSENT:
            parent.pop(key, None)
        else:
            parent[key] = before


def pending(w, tid):
    row = w.local(f"tasks/{tid}", {})
    if row.get("review"):
        raise Conflict("Đề xuất đã được xử lý.")
    if not (row.get("result") or {}).get("proposal"):
        raise StudioError("Chưa có đề xuất để áp dụng.")
    return row


def simulate(p, c, row, value):
    changed = c.model_copy(deep=True)
    apply(p, changed, row, value)
    changed = Content.model_validate(changed.model_dump())
    patches = list(diff(c.model_dump(), changed.model_dump()))
    return changed, patches


def display(value):
    if value == ABSENT:
        return ""
    if isinstance(value, dict):
        for k in (
            "text",
            "title",
            "name",
            "description",
            "purpose",
            "style",
            "vieneu_voice",
        ):
            if value.get(k):
                return str(value[k])
        return " · ".join(display(v) for k, v in value.items() if k != "id" and v)
    if isinstance(value, list):
        return " · ".join(map(display, value))
    if isinstance(value, bool):
        return "Bật" if value else "Tắt"
    return str(value)


def preview(w, tid):
    row = pending(w, tid)
    p, c, revision = w.load()
    if row["result"]["revision"] != revision:
        raise Conflict("Dự án đã thay đổi từ khi tạo đề xuất. Hãy tạo lại đề xuất.")
    cid = row["result"]["chapter_id"]
    changed, patches = simulate(
        p, c, row, Proposal.model_validate(row["result"]["proposal"])
    )
    scenes = {}
    lines = {}
    placements = {}
    names = {}
    for body in (c, changed):
        ch = body.chapters[cid]
        names.update({a.id: a.title for a in body.assets})
        names.update({a.id: a.name for a in [*body.characters, *body.backgrounds]})
        for item in [*ch.storyboard, *ch.timeline.clips]:
            placements[item.id] = item
            names[item.id] = (
                getattr(item, "description", "")
                or getattr(item, "text", "")
                or "Đoạn dựng"
            )
        for s in ch.segments:
            names[s.id] = s.title
            scenes[s.id] = s
            for line in s.lines:
                lines[line.id] = (s, line)
                names[line.id] = line.text
    cards = []
    for n, patch in enumerate(patches):
        path = patch["path"]
        key = path[2] if path[0] == "chapters" else path[0]
        if path[-1] == ORDER and set(patch["before"]) != set(patch["after"]):
            continue
        scene = next((scenes[k] for k in path if k in scenes), None)
        line = next((lines[k][1] for k in path if k in lines), None)
        placement = next((placements[k] for k in path if k in placements), None)
        if placement:
            scene = scenes.get(placement.segment_id)
            anchor = placement.line_id or getattr(placement, "cue_line_id", "")
            if anchor in lines:
                line = lines[anchor][1]
        before, after = patch["before"], patch["after"]
        action = (
            "add" if before == ABSENT else "remove" if after == ABSENT else "update"
        )
        domain = (
            "audio"
            if key in ("audio_plan", "voices")
            else "visual"
            if key in ("storyboard", "backgrounds")
            else "editing"
            if key == "timeline"
            else "story"
        )
        if path[-1] == ORDER:
            before, after = (
                [names.get(k, "Mục trong danh sách") for k in order]
                for order in (before, after)
            )
        field = LABELS.get(path[-1], LABELS.get(key, "Nội dung"))
        cards.append(
            {
                "id": f"{tid}-{n}",
                "domain": domain,
                "domain_label": {
                    "audio": "Âm thanh",
                    "visual": "Hình ảnh",
                    "editing": "Dựng phim",
                    "story": "Kịch bản",
                }[domain],
                "action": action,
                "title": {"add": "Thêm", "remove": "Bỏ", "update": "Sửa"}[action]
                + " "
                + field.lower(),
                "scene_title": scene.title if scene else "",
                "speaker": (
                    names.get(line.speaker, line.speaker)
                    if line
                    else names.get(path[1], path[1])
                    if key == "voices"
                    else ""
                ),
                "before": names.get(before, display(before))
                if isinstance(before, str)
                else display(before),
                "after": names.get(after, display(after))
                if isinstance(after, str)
                else display(after),
                "affected_lines": [line.id]
                if line
                else [l.id for l in scene.lines]
                if scene
                else [],
            }
        )
    count = len({key for card in cards for key in card["affected_lines"]})
    return {
        "task_id": tid,
        "revision": revision,
        "summary": f"Đề xuất có {len(cards)} thay đổi.",
        "impact_summary": f"Liên quan đến {count} câu trong kịch bản.",
        "changes": cards,
    }


def affected_entities(data, patches):
    """Protect the edited line/shot/profile, without locking untouched siblings."""
    paths = set()
    for patch in patches:
        path = patch["path"]
        if path[-1] == ORDER or patch["after"] == ABSENT:
            continue
        for index in range(len(path), 0, -1):
            item = lookup(data, path[:index])
            if isinstance(item, dict) and item.get("id") == path[index - 1]:
                paths.add(tuple(path[:index]))
                break
    return [
        {"path": list(path), "digest": fingerprint(lookup(data, path))}
        for path in sorted(paths)
    ]


def dangling_references(c):
    """Legacy dangling links can be present. Undo may never introduce a new one."""
    lost = set()
    for cid, ch in c.chapters.items():
        segments = {s.id for s in ch.segments}
        lines = {l.id for s in ch.segments for l in s.lines}
        shots = {s.id for s in ch.storyboard}
        for item in [*ch.storyboard, *ch.timeline.clips]:
            for key, ids in (
                ("segment_id", segments),
                ("line_id", lines),
                ("cue_line_id", lines),
                ("shot_id", shots),
            ):
                target = getattr(item, key, "")
                if target and target not in ids:
                    lost.add((cid, item.id, key, target))
        for a in c.assets:
            if a.chapter_id == cid:
                for key, ids in (("segment_id", segments), ("line_id", lines)):
                    target = getattr(a, key)
                    if target and target not in ids:
                        lost.add((cid, a.id, key, target))
    return lost


def commit_review(w, files, category, label):
    paths = [p for p in w.commit(files) if not p.startswith(".studio/")]
    if paths:
        w.checkpoint(category, label, paths=paths)


def accept(w, tid, revision, value):
    with w.mutex, w.lock():
        git_service.preflight(w.root, allow_uninitialized=True)
        row = pending(w, tid)
        p, c, rev = w.load_unlocked()
        if rev != revision or row["result"]["revision"] != revision:
            raise Conflict("Dự án đã thay đổi từ khi tạo đề xuất. Hãy tạo lại đề xuất.")
        changed, patches = simulate(p, c, row, value)
        row["review"] = "accepted"
        files = docs(p, changed)
        files[f".studio/receipts/{tid}.json"] = encode(
            {
                "patches": patches,
                "guards": affected_entities(changed.model_dump(), patches),
                "chapter_id": row["result"]["chapter_id"],
                "undone": False,
            }
        )
        files[f".studio/tasks/{tid}.json"] = encode(row)
        git_service.ensure_session_ignored(w.root)
        commit_review(w, files, row["params"].get("role", "story"), "áp dụng đề xuất")


def undo(w, tid):
    with w.mutex, w.lock():
        receipt = w.local(f"receipts/{tid}", {})
        if not receipt or receipt["undone"]:
            raise UndoConflict("Không thể hoàn tác đề xuất này.")
        git_service.preflight(w.root, allow_uninitialized=True)
        p, c, _ = w.load_unlocked()
        data = c.model_dump()
        if any(
            fingerprint(lookup(data, g["path"])) != g["digest"]
            for g in receipt.get("guards", [])
        ):
            raise UndoConflict(
                "Không thể hoàn tác đề xuất vì phần đã áp dụng có chỉnh sửa mới."
            )
        reverse(data, receipt["patches"])
        try:
            content = Content.model_validate(data)
        except ValueError:
            raise UndoConflict(
                "Không thể hoàn tác đề xuất vì có tham chiếu mới."
            ) from None
        if dangling_references(content) - dangling_references(c):
            raise UndoConflict(
                "Không thể hoàn tác đề xuất vì có tư liệu mới dùng phần này."
            )
        files = docs(p, content)
        receipt["undone"] = True
        files[f".studio/receipts/{tid}.json"] = encode(receipt)
        commit_review(w, files, "story", "hoàn tác đề xuất")
