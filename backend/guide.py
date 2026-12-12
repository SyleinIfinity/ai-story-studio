"""Read-only chapter readiness and lightweight recent project cards."""

from collections import defaultdict
from pathlib import Path
from typing import Literal, TypedDict
from urllib.parse import quote

from . import freshness, media, tasks, timeline, ux_errors
from .models import Project, resolve_production_profile
from .storage import StudioError, chapter_paths, read_json, safe, shared


class Action(TypedDict):
    id: str
    label: str
    kind: str
    disabled: bool
    reason: str


class LastExport(TypedDict):
    exists: bool
    integrity: str
    freshness: str
    qa_approved: bool
    draft_placeholders: bool
    playable: bool
    mp4_url: str
    wav_url: str
    srt_url: str
    kdenlive_path: str
    duration_sec: float
    created_at: str
    label: str
    chapter_ids: list[str]
    file_name: str


class Affected(TypedDict):
    missing_voices: int
    stale_voices: int
    missing_visuals: int
    stale_visuals: int
    pending_candidates: int
    stale_compositions: int
    affected_scene_ids: list[str]
    affected_scene_titles: list[str]


class Scene(TypedDict):
    segment_id: str
    index: int
    title: str
    excerpt: str
    thumb_url: str
    line_count: int
    voiced_count: int
    shot_count: int
    visual_count: int
    duration_sec: float
    status: str
    status_label: str
    has_pending_candidates: bool
    has_changes: bool
    active_voice_line_ids: list[str]


class Blocker(TypedDict):
    code: str
    title: str
    message: str
    recovery_label: str
    recovery_action: ux_errors.RecoveryAction


class Guide(TypedDict):
    chapter_id: str
    chapter_title: str
    revision: str
    scope: str
    state: Literal[
        "idea_needs_script",
        "empty_idea",
        "proposal_pending",
        "needs_assets",
        "needs_review",
        "draft_changed",
        "ready_to_review_export",
        "ready",
        "running",
        "blocked",
        "damaged",
    ]
    status_label: str
    detail_label: str
    primary_action: Action
    cost_notice: str
    last_export: LastExport
    affected: Affected
    scenes: list[Scene]
    blocking_reasons: list[Blocker]
    update_preview: dict
    draft_placeholders: bool
    undoable_task_id: str
    active_run: dict | None


ACTIONS = {
    "idea_needs_script": (
        "Đã lưu ý tưởng",
        "Phát triển ý tưởng thành kịch bản nhiều cảnh trước khi sản xuất.",
        "develop_idea",
        "Phát triển kịch bản bằng AI",
        "edit",
    ),
    "empty_idea": (
        "Chưa có kịch bản",
        "Chia ý tưởng thành cảnh và lời đọc để bắt đầu.",
        "quick_draft",
        "Tạo kịch bản",
        "edit",
    ),
    "proposal_pending": (
        "Có đề xuất mới",
        "Xem phần kịch bản trợ lý muốn thay đổi.",
        "review_proposal",
        "Xem đề xuất",
        "review",
    ),
    "needs_assets": (
        "Đang làm bản nháp",
        "Tiếp tục chuẩn bị lời đọc, hình ảnh và dựng phim.",
        "quick_create",
        "Hoàn thiện tự động",
        "run",
    ),
    "needs_review": (
        "Có bản chờ chọn",
        "Nghe hoặc xem bản mới và chọn bản muốn dùng.",
        "review_candidates",
        "Chọn bản dùng",
        "review",
    ),
    "draft_changed": (
        "Bản đang sửa đã thay đổi",
        "Cập nhật phần đã sửa để xuất bản phim mới.",
        "update_changed",
        "Cập nhật phần đã sửa",
        "run",
    ),
    "ready_to_review_export": (
        "Phim đã xuất",
        "Xem phim và duyệt bản xuất gần nhất.",
        "review_export",
        "Xem và duyệt phim",
        "review",
    ),
    "ready": (
        "Phim đã duyệt",
        "Bản xuất gần nhất đã được kiểm tra và duyệt.",
        "play_export",
        "Xem phim",
        "play",
    ),
    "running": (
        "Đang làm phim",
        "Các phần đã hoàn thành được lưu trong dự án.",
        "view_run",
        "Xem tiến độ",
        "view",
    ),
    "blocked": (
        "Cần xử lý để tiếp tục",
        "Xem phần cần xử lý rồi tiếp tục làm phim.",
        "resume_run",
        "Tiếp tục làm phim",
        "run",
    ),
    "damaged": (
        "Bản xuất cần kiểm tra",
        "Bộ phim đã lưu thiếu tệp hoặc có tệp bị thay đổi.",
        "review_export",
        "Kiểm tra bản xuất",
        "review",
    ),
}


def scoped_bundle(p, cid, bundle):
    if not bundle.get("exists") or bundle.get("project_id", p.id) != p.id:
        return {}
    ids = bundle.get("chapter_ids") or (
        [bundle["chapter_id"]] if bundle.get("chapter_id") else []
    )
    if ids:
        return bundle if cid in ids else {}
    if len(p.chapters) == 1 or bundle.get("integrity") == "INVALID":
        return bundle
    return {}


def export_info(bundle, cid) -> LastExport:
    rows = bundle.get("deliverables", {})
    mp4 = rows.get("mp4", {})
    playable = bool(
        mp4.get("exists")
        and mp4.get("sha256")
        and mp4.get("duration_ms", 0) > 0
        and not mp4.get("modified_after_export")
    )
    gates = [
        g
        for g in bundle.get("qa_approvals", [])
        if g["scope"] == "bundle"
        and g["chapter_id"] == cid
        and g["effective_status"] != "HISTORICAL"
    ]

    def url(k):
        row = rows.get(k, {})
        if row.get("exists") and not row.get("modified_after_export"):
            return "/api/work/output/file/" + quote(Path(row["path"]).name)
        return ""

    return {
        "exists": bool(bundle.get("exists")),
        "integrity": bundle.get("integrity", "MISSING"),
        "freshness": bundle.get("freshness", "UNKNOWN"),
        "qa_approved": bundle.get("freshness") == "CURRENT"
        and bundle.get("integrity") == "VALID"
        and bool(gates)
        and all(g["effective_status"] == "APPROVED" for g in gates),
        "playable": playable,
        "draft_placeholders": bool(bundle.get("draft_placeholders")),
        "mp4_url": url("mp4") if playable else "",
        "wav_url": url("wav"),
        "srt_url": url("srt"),
        "kdenlive_path": rows.get("kdenlive", {}).get("path", ""),
        "duration_sec": mp4.get("duration_ms", 0) / 1000,
        "created_at": bundle.get("timestamp_iso", ""),
        "label": "Bản xuất gần nhất" if bundle else "Chưa xuất phim",
        "chapter_ids": bundle.get("chapter_ids") or ([cid] if bundle else []),
        "file_name": Path(mp4.get("path", "")).name,
    }


def inventory(p, c, cid, states):
    ch = c.chapters[cid]
    profile = resolve_production_profile(c, cid)
    uses_speech = bool(profile["uses_speech"])
    voices = media.selected_speech(c)
    active = {a.id: a for a in c.assets if media.usable_in_draft(a)}
    candidates = defaultdict(list)
    for a in c.assets:
        if a.chapter_id == cid and states[a.id]["approval"] == "CANDIDATE" and not media.draft_card(a):
            candidates[a.segment_id].append(a.id)
    slots = {
        k: []
        for k in (
            "missing_voices",
            "stale_voices",
            "missing_visuals",
            "stale_visuals",
            "pending_candidates",
            "stale_compositions",
        )
    }
    scenes = []
    for i, seg in enumerate(ch.segments, 1):
        changed = missing = False
        ids, images = [], []
        duration = 0
        if uses_speech:
            for line in seg.lines:
                a = voices.get((cid, line.id))
                if a and states[a.id]["integrity"] == "VALID":
                    ids.append(line.id)
                    duration += a.duration_ms
                    if states[a.id]["freshness"] == "STALE":
                        slots["stale_voices"].append(line.id)
                        changed = True
                else:
                    slots["missing_voices"].append(line.id)
                    missing = True
        shots = [sh for sh in ch.storyboard if sh.segment_id == seg.id]
        for sh in shots or [None]:
            if sh:
                asset_id = media.target_asset_id(
                    c,
                    {"chapter_id": cid, "segment_id": seg.id, "shot_id": sh.id},
                    "illustrations",
                )
            else:
                asset_id = media.target_asset_id(
                    c, {"chapter_id": cid, "segment_id": seg.id}, "illustrations"
                )
            a = active.get(asset_id)
            if (
                a
                and a.kind in ("image", "video")
                and states[a.id]["integrity"] == "VALID"
            ):
                images.append(a)
                if states[a.id]["freshness"] == "STALE":
                    slots["stale_visuals"].append(sh.id if sh else seg.id)
                    changed = True
            else:
                slots["missing_visuals"].append(sh.id if sh else seg.id)
                missing = True
        pending = candidates[seg.id]
        slots["pending_candidates"].extend(pending)
        comp = [
            a.id
            for a in active.values()
            if a.category == "compositions"
            and a.chapter_id == cid
            and a.segment_id == seg.id
            and (
                states[a.id]["freshness"] == "STALE"
                or states[a.id]["integrity"] != "VALID"
            )
        ]
        slots["stale_compositions"].extend(comp)
        changed |= bool(comp)
        status = (
            "needs_assets"
            if missing or (uses_speech and not seg.lines)
            else "needs_review"
            if pending
            else "draft_changed"
            if changed
            else "ready"
        )
        clips = [
            cl
            for cl in ch.timeline.clips
            if cl.enabled and cl.segment_id == seg.id and cl.track == "V1"
        ]
        if clips:
            duration = max(cl.start_ms + cl.duration_ms for cl in clips) - min(
                cl.start_ms for cl in clips
            )
        elif not uses_speech:
            duration = sum(max(1500, sh.duration_ms) for sh in shots) or seg.estimated_ms
        scenes.append(
            {
                "segment_id": seg.id,
                "index": i,
                "title": seg.title,
                "excerpt": (seg.manuscript or " ".join(l.text for l in seg.lines))[
                    :180
                ],
                "thumb_url": f"/api/work/media/{p.id}/{images[0].id}"
                if images and images[0].kind == "image"
                else "",
                "line_count": len(seg.lines),
                "voiced_count": len(ids),
                "shot_count": len(shots),
                "visual_count": len(images),
                "duration_sec": duration / 1000,
                "status": status,
                "status_label": {
                    "needs_assets": "Còn thiếu tư liệu",
                    "ready": "Đủ tư liệu",
                    "needs_review": "Có bản chờ chọn",
                    "draft_changed": "Đã thay đổi",
                }[status],
                "has_pending_candidates": bool(pending),
                "has_changes": changed,
                "active_voice_line_ids": ids,
            }
        )
    return slots, scenes


def update_preview(c, cid, slots):
    keys = ("missing_voices", "stale_voices", "missing_visuals", "stale_visuals")
    counts = {k: len(slots[k]) for k in keys}
    chapter = c.chapters[cid]
    stale = set(slots["stale_visuals"])
    missing = set(slots["missing_visuals"])
    cards = {a.id for a in c.assets if media.draft_card(a)}
    # The planner encounters stale external illustrations before missing slots.
    blocked = [sh for sh in chapter.storyboard if sh.id in stale and sh.asset_id not in cards]
    affected = blocked or [sh for sh in chapter.storyboard if sh.id in stale | missing]
    first = next((s for s in chapter.segments if s.id == affected[0].segment_id), None) if affected else next(
        (s for s in chapter.segments if s.id in missing), None
    )
    return dict(
        **counts, needs_visual_attention=bool(stale or missing),
        first_blocked_scene_id=first.id if first else "",
        first_blocked_scene_title=first.title if first else "",
        first_blocked_shot_id=affected[0].id if affected else "",
        summary=(f"Lời đọc: {counts['missing_voices']} câu thiếu, {counts['stale_voices']} câu cần thu lại. "
                 f"Hình ảnh: {counts['missing_visuals']} khung thiếu, {counts['stale_visuals']} khung cần cập nhật."),
    )


def latest_undoable(w, cid):
    receipts = w.path(".studio/receipts").glob("*.json")
    for path in sorted(receipts, key=lambda p: p.stat().st_mtime_ns, reverse=True):
        receipt = w.local("receipts/" + path.stem, {})
        if receipt.get("undone") is not False:
            continue
        chapter = receipt.get("chapter_id")
        if not chapter:
            task = w.local("tasks/" + path.stem, {})
            chapter = (task.get("result") or {}).get("chapter_id") or task.get("params", {}).get("chapter_id")
        if chapter == cid:
            return path.stem
    return ""


def project(w, cid) -> Guide:
    with w.mutex, w.lock():
        p, c, revision = w.read_documents(w.root)
        if cid not in c.chapters:
            raise StudioError("Không tìm thấy chương.")
        states = freshness.evaluate_assets(w, c)
        bundle = timeline.output_bundle_status(w, c, asset_states=states)
        return from_snapshot(w, p, c, revision, cid, states, bundle)


def from_snapshot(w, p, c, revision, cid, states, bundle) -> Guide:
    from . import orchestrator

    slots, scenes = inventory(p, c, cid, states)
    bundle = scoped_bundle(p, cid, bundle)
    export = export_info(bundle, cid)
    changed_deps = set(bundle.get("changed_dependencies", []))
    for scene in scenes:
        if f"scene-timing:{cid}:{scene['segment_id']}" in changed_deps:
            scene.update(
                has_changes=True, status="draft_changed", status_label="Đã thay đổi"
            )
    runs = [r for r in orchestrator.history(w) if r["chapter_id"] == cid]
    run = next((r for r in runs if r["status"] in ("pending", "running")), None)
    reasons = []
    changed_timing = bool(
        c.chapters[cid].timeline.timing_hash
        and c.chapters[cid].timeline.timing_hash != media.timing_hash(c, cid)
    )
    if changed_timing and export["exists"]:
        export.update(freshness="STALE", qa_approved=False)
    damaged = export["exists"] and export["integrity"] != "VALID"
    if damaged:
        reasons.append(ux_errors.translate("Bộ phim bị hỏng."))
    retryable = runs[0] if runs and runs[0]["status"] in orchestrator.RETRYABLE else None
    if run:
        state = "running"
    elif retryable and retryable is runs[0]:
        state = "blocked"
        if retryable.get("error"):
            reasons.append(retryable["error"])
    elif export["playable"] and export["freshness"] == "STALE":
        state = "draft_changed"
    elif damaged:
        state = "damaged"
    elif any(
        not t.get("review")
        and (t.get("result") or {}).get("proposal")
        and t["result"].get("chapter_id") == cid
        for t in tasks.history(w)
    ):
        state = "proposal_pending"
    elif not scenes:
        if c.metadata.input_mode == "idea" and (c.metadata.idea.strip() or c.chapters[cid].manuscript.strip()):
            state = "idea_needs_script"
        else:
            state = "empty_idea"
    elif slots["pending_candidates"]:
        state = "needs_review"
    elif slots["stale_voices"] or slots["stale_visuals"] or slots["stale_compositions"]:
        state = "draft_changed"
    elif export["playable"] and export["freshness"] == "CURRENT":
        state = "ready" if export["qa_approved"] else "ready_to_review_export"
    else:
        state = "needs_assets"
    status, detail, action, label, kind = ACTIONS[state]
    draft_placeholders = media.assigned_placeholders(c, [cid])
    # Bug 8.6 fix: Historical export placeholder status MUST come strictly from the export's own
    # manifest / recorded asset fingerprints, NEVER overwritten by later working-draft edits!
    export_asset_ids = {
        k.split(":", 1)[1]
        for k in (bundle.get("input_fingerprints") or {})
        if k.startswith("asset:")
    }
    placeholder_ids = {
        a.id for a in c.assets
        if a.parameters.get("placeholder") or a.source == "local_scene_art"
    }
    if export["exists"] and "draft_placeholders" not in bundle and export_asset_ids:
        export["draft_placeholders"] = bool(export_asset_ids & placeholder_ids)
    if export["draft_placeholders"]:
        export["qa_approved"] = False
        if state in ("ready", "ready_to_review_export"):
            state = "ready_to_review_export"
            status, detail, action, label, kind = (
                "Bản nháp có hình tạm", "Thay hình tạm trước khi duyệt phim.",
                "play_export", "Xem bản nháp", "play",
            )
    busy_reason = ""
    if kind in ("run", "edit") and any(
        t["status"] in ("running", "pending") for t in tasks.history(w)
    ):
        busy_reason = "Hãy chờ tác vụ đang chạy hoàn tất."
        reasons.append(ux_errors.translate(busy_reason))

    affected = [s for s in scenes if s["status"] != "ready"]
    return Guide(
        chapter_id=cid,
        chapter_title=next(ch.title for ch in p.chapters if ch.id == cid),
        revision=revision,
        scope="chapter",
        state=state,
        status_label=status,
        detail_label=detail,
        primary_action=Action(
            id=action,
            label=label,
            kind=kind,
            disabled=bool(busy_reason),
            reason=busy_reason,
        ),
        cost_notice="Làm phim trên máy không phát sinh chi phí.",
        last_export=export,
        affected={
            **{k: len(v) for k, v in slots.items()},
            "affected_scene_ids": [s["segment_id"] for s in affected],
            "affected_scene_titles": [s["title"] for s in affected],
        },
        scenes=scenes,
        blocking_reasons=[
            {
                "code": e["error_code"],
                "title": e["user_title"],
                "message": e["user_message"],
                "recovery_label": e["recovery_label"],
                "recovery_action": e["recovery_action"],
            }
            for e in reasons
        ],
        active_run=run or retryable,
        undoable_task_id=latest_undoable(w, cid),
        update_preview=update_preview(c, cid, slots),
        draft_placeholders=draft_placeholders,
        production_profile=resolve_production_profile(c, cid),
    )


def recent_summary(row, index):
    summary = {
        "has_export": False,
        "draft_changed": False,
        "export_duration_sec": 0,
        "export_label": "Chưa xuất phim",
        "scene_count": None,
        "cover_url": "",
    }
    try:
        root = Path(row["path"])
        p = read_json(safe(root, "project.json"))
        if p["id"] != row["id"]:
            return summary
        summary["scene_count"] = p.get("scene_count", row.get("scene_count"))
        if p.get("cover_path", row.get("cover_path")):
            summary["cover_url"] = f"/api/recent/thumb?index={index}"
        manifest = safe(root, "output/bundle-manifest.json")
        m = read_json(manifest)
        if m.get("project_id") == p["id"] and m.get("valid"):
            mp4_info = m["deliverables"]["mp4"]
            seconds = mp4_info["duration_ms"] / 1000
            mp4_path = safe(root, mp4_info["path"])
            if seconds <= 0 or not mp4_path.is_file():
                return summary
            size = mp4_path.stat().st_size
            expected_size = mp4_info.get("size_bytes")
            if size <= 0 or (expected_size and size != expected_size):
                return summary
            # Inspect input document timestamps only. Release checkpoints and QA
            # commits advance HEAD even when the cut itself is unchanged.
            project = Project.model_validate(p)
            inputs = {"project.json", *shared.values()}
            for cid in m.get("chapter_ids") or [ch.id for ch in project.chapters]:
                inputs.update(chapter_paths(project, cid).values())
            exported = manifest.stat().st_mtime_ns
            changed = any(f.stat().st_mtime_ns > exported for rel in inputs
                          if (f := safe(root, rel)).is_file())
            summary.update(
                has_export=True, draft_changed=changed,
                export_duration_sec=seconds,
                export_label=f"Bản xuất gần nhất · {int(seconds) // 60:02d}:{int(seconds) % 60:02d}",
            )
    except (StudioError, ValueError, OSError, KeyError, TypeError):
        pass
    return summary
