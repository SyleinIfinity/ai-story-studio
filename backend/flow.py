"""Portable, manually fulfilled Flow batches. No network or browser credentials."""

from typing import Literal
from pydantic import Field

from . import media
from .models import Category, Id, Model, uid
from .storage import StudioError


class Limits(Model):
    credits: int = Field(0, ge=0, le=100000)
    images: int = Field(20, ge=0, le=10000)
    motion: int = Field(0, ge=0, le=10000)
    attempts: int = Field(2, ge=1, le=20)


class Batch(Model):
    revision: str
    chapter_id: Id
    segment_id: str = ""
    shot_id: str = ""
    profile_id: str = ""
    reference_ids: list[Id] = Field(default_factory=list, max_length=8)
    category: Category = "illustrations"
    medium: Literal["image", "video"] = "image"
    prompt: str = Field("", max_length=8000)
    estimate: int = Field(0, ge=0, le=100000)
    approved: bool = False
    approved_budget: int = Field(0, ge=0, le=100000)
    regenerate: bool = False


def spent(rows):
    return sum(r["actual"] if r["actual"] is not None else r["estimate"] for r in rows)


def prepare(w, c, req, *, quote=False):
    book = c.production
    limits = Limits.model_validate(book.limits)
    ch = c.chapters.get(req.chapter_id)
    if not ch or req.category not in (
        "illustrations",
        "characters",
        "expressions",
        "facial-expressions",
        "mouth-sprites",
        "scenes",
        "backgrounds",
        "props",
        "overlays",
        "effects",
        "thumbnails",
    ):
        raise StudioError("Chương hoặc loại hình ảnh không phù hợp.")
    if req.estimate and not quote and not req.approved:
        raise StudioError("Cần duyệt tín dụng cho cả lô trước khi chuẩn bị.")
    if req.medium == "video" and req.estimate <= 0:
        raise StudioError(
            "Hãy nhập chi phí video hiển thị trên Flow và duyệt tín dụng trước."
        )
    profiles = {p.id: p for p in c.characters + c.backgrounds}
    profile = profiles.get(req.profile_id)
    if req.profile_id and not profile:
        raise StudioError("Hồ sơ không còn trong dự án.")
    images = {a.id: a for a in c.assets if a.kind == "image" and media.available(a)}
    segments = [s for s in ch.segments if not req.segment_id or s.id == req.segment_id]
    new = []
    deps = media.dependencies(c)
    if req.profile_id:
        segments = segments[:1]
    for segment in segments:
        shots = [s for s in ch.storyboard if s.segment_id == segment.id]
        if req.shot_id:
            shots = [s for s in shots if s.id == req.shot_id]
        elif req.profile_id or req.category != "illustrations" or not shots:
            shots = [None]
        for shot in shots:
            refs = list(req.reference_ids)
            people = (
                [profile]
                if profile
                else [
                    profiles[k]
                    for k in segment.characters + segment.backgrounds
                    if k in profiles
                ]
            )
            for p in people:
                refs.extend(p.references[-1:])
            refs = list(dict.fromkeys(refs))
            if any(
                a not in images or not w.asset_path(images[a]).is_file() for a in refs
            ):
                raise StudioError("Thiếu ảnh tham chiếu trong dự án.")
            target = (
                req.chapter_id,
                segment.id,
                shot.id if shot else "",
                req.profile_id,
                req.category,
                req.medium,
            )
            rows = [r for r in book.requests if tuple(r["target"]) == target]
            if any(r["status"] == "pending" for r in rows):
                continue
            existing = [
                a
                for a in c.assets
                if media.available(a) and a.kind == req.medium
                and a.source != "mock"
                and (
                    a.id == (shot.asset_id if shot else "")
                    or (
                        profile
                        and a.id in profile.references
                        and a.category == req.category
                    )
                    or (
                        not shot
                        and not profile
                        and a.chapter_id == req.chapter_id
                        and a.segment_id == segment.id
                        and a.category == req.category
                    )
                )
            ]
            if (
                existing
                and not req.regenerate
                and any(
                    w.asset_path(a).is_file()
                    and not media.stale(a, deps)
                    and media.filehash(w.asset_path(a)) == a.sha256
                    for a in existing
                )
            ):
                continue
            if len(rows) >= limits.attempts:
                raise StudioError("Đã đạt số lần thử cho tài nguyên.")
            instruction = (
                "Animate the subject with a single continuous camera move."
                if req.medium == "video"
                else "Create one consistent illustration."
            )
            prompt = "\n".join(
                filter(
                    None,
                    [
                        instruction,
                        "Asset: " + req.category,
                        "Style: " + (ch.style or c.metadata.visual_style),
                        c.metadata.visual_quality,
                        f"Frame: {c.render.width}x{c.render.height}.",
                        *[
                            p.name + " · " + ", ".join(p.traits.values())
                            for p in people
                        ],
                        (shot.prompt or shot.description)
                        if shot
                        else segment.visual_cues or segment.manuscript[:700],
                        req.prompt,
                    ],
                )
            )
            keys = [
                f"visual:{req.chapter_id}:{segment.id}",
                "style:" + req.chapter_id,
                "style-lock:" + req.chapter_id,
                *([f"shot:{req.chapter_id}:{shot.id}"] if shot else []),
                *["profile-traits:" + p.id for p in people],
                *["asset:" + a for a in refs],
            ]
            new.append(
                dict(
                    id=uid(),
                    target=list(target),
                    title=profile.name
                    if profile
                    else shot.description
                    if shot
                    else segment.title,
                    status="pending",
                    estimate=req.estimate,
                    actual=None,
                    prompt=media.visual_style_prompt(c, ch, prompt),
                    style_id=c.metadata.style_id,
                    style_negative_version=media.STYLE_NEGATIVE_VERSION,
                    reference_provenance=media.reference_provenance(w, images.values(), refs, c.metadata.style_id),
                    references=refs,
                    deps={k: deps[k] for k in keys if k in deps},
                    asset_id="",
                    attempt=len(rows) + 1,
                )
            )
    if not new:
        raise StudioError(
            "Không có yêu cầu mới. Kiểm tra tài nguyên đã có, yêu cầu đang chờ và phạm vi đã chọn."
        )
    cap = limits.images if req.medium == "image" else limits.motion
    native_count = sum(book.native_attempts.values()) if req.medium == "image" else 0
    if (
        native_count
        + len(new)
        + sum(r["target"][-1] == req.medium for r in book.requests)
        > cap
    ):
        raise StudioError("Lô vượt hạn mức số ảnh hoặc video của dự án.")
    if spent(book.requests) + spent(new) > limits.credits:
        raise StudioError("Lô vượt hạn mức tín dụng đã duyệt.")
    if (
        book.manual_balance is not None
        and spent(book.requests) + spent(new) - book.balance_baseline
        > book.manual_balance
    ):
        raise StudioError("Lô vượt số dư Flow do bạn ghi nhận.")
    cost = spent(new)
    if quote:
        return {"count": len(new), "credits": cost}
    if cost > req.approved_budget:
        raise StudioError("Lô vượt tổng tín dụng được duyệt. Hãy kiểm tra lại dự toán.")
    book.requests.extend(new)


def settle(w, c, ident, actual, file=None, license=""):
    row = next((r for r in c.production.requests if r["id"] == ident), None)
    if not row or row["status"] != "pending":
        raise StudioError("Yêu cầu đã xử lý hoặc không tồn tại.")
    if file:
        cid, sid, shot_id, pid, category, kind = row["target"]
        ch = c.chapters.get(cid)
        if not ch or not any(s.id == sid for s in ch.segments):
            raise StudioError("Phân đoạn đã thay đổi. Hãy kiểm tra lại đích nhập.")
        shot = next((s for s in ch.storyboard if s.id == shot_id), None)
        profile = next((p for p in c.characters + c.backgrounds if p.id == pid), None)
        if (
            (shot_id and not shot)
            or (pid and not profile)
            or media.probe(file)[0] != kind
        ):
            raise StudioError("Tệp hoặc đích nhập không khớp yêu cầu.")
        existing_active = ""
        if shot and shot.asset_id:
            existing_active = shot.asset_id
        elif profile and not shot:
            eligible = {x.id for x in c.assets if x.category == category and media.available(x)}
            existing_active = next((i for i in reversed(profile.references) if i in eligible), "")
        isolate = bool(existing_active)
        params = dict(
            **{k: row[k] for k in ("style_id", "style_negative_version", "reference_provenance") if k in row},
            request_id=ident,
            prompt=row["prompt"],
            references=row["references"],
            shot_id=shot_id,
            profile_id=pid,
            version=1,
        )
        if isolate:
            params["lifecycle_status"] = "candidate"
            params["candidate_target"] = {
                "chapter_id": cid,
                "segment_id": sid,
                "shot_id": shot_id,
                "profile_id": pid,
                "line_id": "",
                "replaces_asset_id": existing_active,
            }
        a = media.register(
            w,
            file,
            category,
            row["title"],
            "flow",
            license,
            chapter_id=cid,
            segment_id=sid,
            char_slug=profile.name if profile and category == "characters" else "",
            scene_slug=sid if shot and category in ("scenes", "illustrations") else "",
            parameters=params,
            deps=row["deps"],
        )
        c.assets.append(a)
        if not isolate:
            if profile:
                profile.references.append(a.id)
            if shot:
                shot.asset_id = a.id
                if kind == "video":
                    shot.method = "video"
                elif shot.method == "video":
                    shot.method = "motion"
                for clip in ch.timeline.clips:
                    if clip.track == "V1" and clip.shot_id == shot_id:
                        clip.asset_id = a.id
                        if kind == "video":
                            clip.effect = "none"
        row["asset_id"] = a.id
    row["status"] = "accepted" if file else "rejected"
    row["actual"] = actual
