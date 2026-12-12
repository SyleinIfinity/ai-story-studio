"""One durable journal and one owned tasks.Job per guided production attempt."""

from contextlib import ExitStack

from . import (
    captions,
    freshness,
    git_service,
    guide,
    media,
    story,
    tasks,
    timeline,
    ux_errors,
    visual_cards,
)
from .models import now, resolve_production_profile, uid
from .storage import Conflict, StudioError, Waiting, fingerprint, read_json

LIVE = ("pending", "running")
RETRYABLE = ("cancelled", "failed", "paused", "interrupted", "draft_changed")


def get(w, ident):
    row = w.local("runs/" + ident, None)
    if not row:
        raise StudioError("Không tìm thấy lần làm phim.")
    return row


def history(w):
    return sorted(
        (
            read_json(w.path(f".studio/runs/{p.name}"))
            for p in w.path(".studio/runs").glob("*.json")
        ),
        key=lambda r: r["created_at"],
        reverse=True,
    )


def save(w, row, **updates):
    row.update(updates, updated_at=now())
    w.set_local("runs/" + row["id"], row)


def recover(w):
    with tasks.guard:
        owners = {
            j.data["params"].get("run_id")
            for j in tasks.active.values()
            if j.w.root == w.root
        }
        for row in history(w):
            if row["status"] not in LIVE or row["id"] in owners:
                continue
            manifest = w.path("output/bundle-manifest.json")
            try:
                bundle = read_json(manifest) if manifest.is_file() else {}
            except (ValueError, OSError):
                bundle = {}
            if isinstance(bundle, dict) and bundle.get("run_id") == row["id"]:
                save(
                    w,
                    row,
                    status="completed",
                    progress_pct=100,
                    output_bundle=bundle,
                    completed_targets=list(
                        dict.fromkeys(
                            row["completed_targets"] + row["remaining_targets"]
                        )
                    ),
                    remaining_targets=[],
                    completed_steps=row["total_steps"],
                    stage_label="Đã xuất phim",
                )
            else:
                save(w, row, status="interrupted", stage_label="Làm phim bị gián đoạn")


def checked(w, revision):
    p, c, current = w.load()
    if current != revision:
        raise Conflict("Bản đang sửa đã thay đổi. Hãy cập nhật phần đã sửa.")
    return p, c


def _shot_context(c, cid, shot_id):
    ch = c.chapters[cid]
    shot = next(s for s in ch.storyboard if s.id == shot_id)
    seg = next((s for s in ch.segments if s.id == shot.segment_id), None)
    idx = next((i for i, s in enumerate(ch.storyboard, 1) if s.id == shot_id), 1)
    total = max(1, len(ch.storyboard))
    body = " ".join(ln.text for ln in (seg.lines if seg else []) if ln.text).strip()
    if not body and seg:
        body = (seg.manuscript or seg.visual_cues or "").strip()
    return shot, seg, idx, total, body


def editorial_card(job, cid, shot_id, revision):
    """Create a production-grade Vietnamese editorial/explainer graphic matching the project canvas."""
    w = job.w
    p, c = checked(w, revision)
    shot, seg, idx, total, body = _shot_context(c, cid, shot_id)
    title = (seg.title if seg and seg.title else shot.description or p.title or f"Cảnh {idx}").strip()
    temp = w.path(".studio/cache/" + uid() + ".png")
    temp.parent.mkdir(parents=True, exist_ok=True)
    try:
        visual_cards.render_editorial_card(
            temp,
            width=c.render.width,
            height=c.render.height,
            project_title=p.title,
            scene_title=title,
            body_text=body or shot.description or shot.prompt,
            scene_index=idx,
            total_scenes=total,
        )
        with w.mutex, w.lock():
            checked(w, revision)
            job.check()
            dep = f"shot:{cid}:{shot.id}"
            asset = media.register(
                w,
                temp,
                "illustrations",
                title or "Đồ họa nội dung",
                "editorial_graphic",
                chapter_id=cid,
                segment_id=shot.segment_id,
                scene_slug=shot.segment_id,
                parameters={
                    "placeholder": False,
                    "visual_mode": "editorial_graphics",
                    "shot_id": shot.id,
                    "lifecycle_status": "approved",
                    "style_id": c.metadata.visual_style_preset or "editorial_infographic",
                },
                deps={dep: media.dependencies(c)[dep]},
            )

            def attach(project, content):
                if shot.asset_id:
                    asset.parameters["supersedes"] = shot.asset_id
                content.assets.append(asset)
                ch_now = content.chapters[cid]
                next(sh for sh in ch_now.storyboard if sh.id == shot_id).asset_id = asset.id
                for cl in ch_now.timeline.clips:
                    if cl.track == "V1" and cl.shot_id == shot_id:
                        cl.asset_id = asset.id

            paths = {asset.path}
            _, _, revision = w.mutate(attach, revision, changed_paths=paths)
            w.checkpoint("visual", f"tạo đồ họa nội dung cảnh {idx}", paths=sorted(paths))
            return revision
    finally:
        temp.unlink(missing_ok=True)


def local_card(job, cid, shot_id, revision):
    """Create a clearly marked, aspect-matched storyboard draft slate (explicitly a draft placeholder)."""
    w = job.w
    _p, c = checked(w, revision)
    shot, seg, idx, total, body = _shot_context(c, cid, shot_id)
    title = (seg.title if seg and seg.title else shot.description or f"Cảnh {idx}").strip()
    temp = w.path(".studio/cache/" + uid() + ".png")
    temp.parent.mkdir(parents=True, exist_ok=True)
    try:
        visual_cards.render_storyboard_slate(
            temp,
            width=c.render.width,
            height=c.render.height,
            scene_index=idx,
            scene_title=title,
            description=shot.description or body or shot.prompt,
        )
        with w.mutex, w.lock():
            checked(w, revision)
            job.check()
            dep = f"shot:{cid}:{shot.id}"
            asset = media.register(
                w,
                temp,
                "illustrations",
                shot.description or title or "Khung hình nháp",
                "local_scene_art",
                chapter_id=cid,
                segment_id=shot.segment_id,
                scene_slug=shot.segment_id,
                parameters={
                    "placeholder": True,
                    "visual_mode": "local_cards",
                    "shot_id": shot.id,
                    "lifecycle_status": "candidate",
                    "style_id": "draft-local-card",
                },
                deps={dep: media.dependencies(c)[dep]},
            )

            def attach(project, content):
                if shot.asset_id:
                    asset.parameters["supersedes"] = shot.asset_id
                content.assets.append(asset)
                ch_now = content.chapters[cid]
                next(sh for sh in ch_now.storyboard if sh.id == shot_id).asset_id = asset.id
                for cl in ch_now.timeline.clips:
                    if cl.track == "V1" and cl.shot_id == shot_id:
                        cl.asset_id = asset.id

            paths = {asset.path}
            _, _, revision = w.mutate(attach, revision, changed_paths=paths)
            w.checkpoint("visual", f"lưu khung hình nháp cảnh {idx}", paths=sorted(paths))
            return revision
    finally:
        temp.unlink(missing_ok=True)


class CandidateReview(Waiting):
    def __init__(self, asset):
        self.asset = asset
        super().__init__("Chờ bạn nghe và chọn bản thu mới")


def produce(job, row, revision, voice_resources):
    w = job.w
    cid = row["chapter_id"]
    options = row["options"]
    done = row["completed_targets"]
    job.check()
    save(
        w,
        row,
        status="running",
        stage="script",
        stage_label="Đang chuẩn bị kịch bản",
        error=None,
    )
    paths = set()
    p, c, revision = w.mutate(
        lambda p, c: story.quick_draft(p, c, cid), revision, changed_paths=paths
    )
    if paths:
        w.checkpoint("story", "chuẩn bị kịch bản", paths=sorted(paths))
    # Recover an attached candidate after a crash without synthesizing it twice.
    with w.mutex, w.lock():
        checked(w, revision)
        for asset in c.assets:
            target = asset.parameters.get("candidate_target")
            if (
                asset.parameters.get("guided_run_id") == row["id"]
                and asset.parameters.get("lifecycle_status") == "candidate"
                and target
                and media.target_asset_id(c, target, asset.category)
                == target.get("replaces_asset_id")
                and not media.stale(asset, media.dependencies(c))
                and w.asset_path(asset).is_file()
                and media.filehash(w.asset_path(asset)) == asset.sha256
            ):
                job.check()
                raise CandidateReview(asset)
    states = freshness.evaluate_assets(w, c)
    profile = resolve_production_profile(c, cid)
    slots, _ = guide.inventory(p, c, cid, states)
    voices = (
        slots["missing_voices"]
        + (slots["stale_voices"] if row["kind"] == "update_changed" else [])
        if profile["uses_speech"]
        else []
    )
    visuals = slots["missing_visuals"]
    if row["kind"] == "update_changed" and options["include_visuals"] and options["visual_mode"] != "existing_only":
        by_id = {a.id: a for a in c.assets}
        for shot in c.chapters[cid].storyboard:
            if shot.id in slots["stale_visuals"]:
                old_id = media.target_asset_id(
                    c, {"chapter_id": cid, "shot_id": shot.id}, "illustrations"
                )
                if by_id[old_id].source not in ("local_scene_art", "editorial_graphic"):
                    raise Waiting(
                        "Hình minh họa của cảnh đã đổi. Hãy duyệt hình thay thế trước khi tiếp tục."
                    )
                visuals.append(shot.id)
    all_lines = (
        {line.id: line for s in c.chapters[cid].segments for line in s.lines}
        if profile["uses_speech"]
        else {}
    )
    aligned = row.setdefault("aligned_inputs", {})
    speech = media.selected_speech(c)

    def alignment_input(line_id, take):
        return fingerprint(
            [all_lines[line_id].text, take.sha256, take.parameters.get("alignment")]
        )

    todo_align = [
        i
        for i in all_lines
        if i in voices
        or (cid, i) not in speech
        or aligned.get(i) != alignment_input(i, speech[cid, i])
    ]
    timeline_needed = (
        voices or visuals or todo_align or row.get("timeline_revision") != revision
    )
    planned = (
        [("voice", i) for i in voices]
        + [("visual", i) for i in visuals]
        + [("align", i) for i in todo_align]
        + ([("timeline", cid)] if timeline_needed else [])
        + [("export", cid)]
    )
    # Journal keys identify units; live slot integrity decides whether a retry needs work.
    keys = [stage + "/" + target for stage, target in planned]
    done[:] = [k for k in done if k not in keys]
    if "script" not in done:
        done.append("script")

    def progress(stage, label):
        total = len(done) + len(keys)
        save(
            w,
            row,
            stage=stage,
            stage_label=label,
            completed_steps=len(done),
            total_steps=total,
            progress_pct=round(100 * len(done) / total),
            remaining_targets=list(keys),
            saved_summary=f"Đã lưu {len(done)} phần.",
        )

    worker = None
    for stage, target in planned:
        job.check()
        checked(w, revision)
        if stage == "voice":
            progress(
                stage,
                f"Đang tạo giọng đọc · {voices.index(target) + 1}/{len(voices)} câu",
            )
            provider = "piper" if c.metadata.speech_provider == "piper" else "vieneu"
            if provider == "vieneu" and worker is None:
                worker = voice_resources.enter_context(media.vieneu.Worker(job))
            preset = options.get("voice_preset") or media.default_voice_preset(worker)
            result = media.generate(
                job,
                {
                    "chapter_id": cid,
                    "media": "tts",
                    "provider": provider,
                    "line_id": target,
                    "voice_preset": preset,
                    "candidate_only": target in slots["stale_voices"],
                    "expected_revision": revision,
                    "force": True,
                    "guided_run_id": row["id"],
                },
                worker=worker,
            )
            # Media checks the revision at attachment. Replacements stay isolated until promotion.
            with w.mutex, w.lock():
                checked(w, result["revision"])
                for aid in result["assets"]:
                    asset = next(a for a in w.load()[1].assets if a.id == aid)
                    if asset.parameters.get("lifecycle_status") == "candidate":
                        raise CandidateReview(asset)
                revision = w.load()[2]
            if target == voices[-1]:
                voice_resources.close()
        elif stage == "visual":
            progress(
                stage,
                f"Đang chuẩn bị hình ảnh · {visuals.index(target) + 1}/{len(visuals)} cảnh",
            )
            vmode = options.get("visual_mode") or "auto"
            if not options["include_visuals"] or vmode == "existing_only":
                raise Waiting(
                    "Phân đoạn thiếu hình minh họa. Hãy chọn hình cho cảnh rồi tiếp tục."
                )
            _, live_c = checked(w, revision)
            use_editorial = (
                vmode == "editorial_graphics"
                or (
                    vmode == "auto"
                    and (
                        live_c.metadata.content_type == "explainer"
                        or live_c.metadata.visual_style_preset == "editorial_infographic"
                    )
                )
            )
            if vmode == "ai":
                shot = next(s for s in live_c.chapters[cid].storyboard if s.id == target)
                res = media.generate(
                    job,
                    {
                        "chapter_id": cid,
                        "segment_id": shot.segment_id,
                        "shot_id": shot.id,
                        "media": "image",
                        "provider": "agy",
                        "expected_revision": revision,
                        "force": True,
                        "guided_run_id": row["id"],
                    },
                )
                revision = res["revision"]
            elif use_editorial:
                revision = editorial_card(job, cid, target, revision)
            else:
                revision = local_card(job, cid, target, revision)
        elif stage == "align":
            progress(stage, "Đang căn phụ đề và dựng phim")
            result = captions.align(
                job,
                {"chapter_id": cid, "line_id": target, "expected_revision": revision},
            )
            revision = result["revision"]
            _, live = checked(w, revision)
            aligned[target] = alignment_input(
                target, media.selected_speech(live)[cid, target]
            )
        elif stage == "timeline":
            progress(stage, "Đang căn phụ đề và dựng phim")
            paths = set()
            _, _, revision = w.mutate(
                lambda p, c: timeline.build(p, c, cid), revision, changed_paths=paths
            )
            row["timeline_revision"] = revision
            if paths:
                w.checkpoint("editing", "căn phụ đề và dựng phim", paths=sorted(paths))
        else:
            progress(stage, "Đang xuất bộ phim hoàn chỉnh")
            result = timeline.render(
                job,
                {"chapter_id": cid, "expected_revision": revision, "run_id": row["id"]},
            )
            row["output_bundle"] = result["bundle"]
        done.append(keys.pop(0))
        progress(stage, row["stage_label"])
    save(
        w,
        row,
        status="completed",
        stage_label="Đã xuất phim",
        saved_summary="Đã lưu bộ phim hoàn chỉnh.",
    )
    return {"run_id": row["id"]}


def launch(w, row, revision):
    def execute(job):
        try:
            with ExitStack() as voice_resources:
                return produce(job, row, revision, voice_resources)
        except Exception as exc:
            status = (
                "cancelled"
                if isinstance(exc, tasks.Cancelled)
                else "draft_changed"
                if isinstance(exc, Conflict)
                else "paused"
                if isinstance(exc, Waiting)
                else "failed"
            )
            label = {
                "cancelled": "Đã dừng",
                "paused": "Đang chờ",
                "draft_changed": "Bản đang sửa đã thay đổi",
                "failed": "Chưa hoàn tất",
            }[status]
            if isinstance(exc, CandidateReview):
                save(w, row, status="paused", stage_label=str(exc), paused_reason="candidate_review",
                     review_line_id=exc.asset.line_id, review_segment_id=exc.asset.segment_id, error=None)
                raise
            save(
                w,
                row,
                paused_reason=str(exc),
                status=status,
                stage_label=label,
                error=ux_errors.translate(
                    str(exc), "revision_conflict" if isinstance(exc, Conflict) else None
                ),
            )
            raise

    save(w, row, status="pending", paused_reason="", error=None, stage_label="Đang chuẩn bị kịch bản")
    try:
        tasks.start(
            w,
            "guided_run",
            {"run_id": row["id"], "chapter_id": row["chapter_id"]},
            execute,
        )
    except Exception as exc:
        save(w, row, status="failed", error=ux_errors.translate(str(exc)))
        raise
    return get(w, row["id"])


def start(w, options, resume_id=None):
    with tasks.guard, w.mutex, w.lock():
        recover(w)
        if resume_id:
            row = get(w, resume_id)
            if row["status"] not in RETRYABLE:
                raise StudioError("Lần làm phim này chưa thể tiếp tục.")
            options = row["options"]
        else:
            key = options.get("idempotency_key")
            for prior in history(w) if key else ():
                if (
                    prior["chapter_id"],
                    prior["kind"],
                    prior["options"].get("idempotency_key"),
                ) == (options["chapter_id"], options["kind"], key):
                    return prior
        git_service.preflight(
            w.root,
            allow_uninitialized=True,
            active_jobs=any(j.w.root == w.root for j in tasks.active.values()),
        )
        p, c, rev = w.load_unlocked()
        if options["chapter_id"] not in c.chapters:
            raise StudioError("Không tìm thấy chương.")
        if not resume_id and options.get("expected_revision") not in (None, rev):
            raise Conflict("Bản đang sửa đã thay đổi.")
        git_service.ensure_session_ignored(w.root)
        if not git_service.is_repo(w.root):
            git_service.init_repo(
                w.root, title=p.title, kind=p.kind, language=p.language
            )
        git_service.flush_edit_session(w.root, "guided_run")
        git_service.ensure_working_branch(w.root, "video", "dung-phim")
        if not resume_id:
            row = {
                "id": uid(),
                "chapter_id": options["chapter_id"],
                "kind": options["kind"],
                "options": options,
                "stage": "script",
                "completed_steps": 0,
                "total_steps": 1,
                "progress_pct": 0,
                "completed_targets": [],
                "remaining_targets": ["script"],
                "saved_summary": "",
                "created_at": now(),
                "output_bundle": None,
            }
            row["run_id"] = row["id"]
        return launch(w, row, rev)


def cancel(w, ident):
    owner = None
    with tasks.guard, w.mutex, w.lock():
        row = get(w, ident)
        manifest = w.path("output/bundle-manifest.json")
        if row["status"] not in LIVE:
            return row
        if (
            row["stage"] == "export"
            and manifest.is_file()
            and read_json(manifest).get("run_id") == ident
        ):
            return row
        owner = next(
            (
                j
                for j in tasks.active.values()
                if j.w.root == w.root and j.data["params"].get("run_id") == ident
            ),
            None,
        )
        if owner:
            owner.cancel()
    if owner:
        owner.finished.wait(timeout=2)
    return get(w, ident)
