import re

from .media import available
from .models import (
    Chapter,
    ChapterRef,
    Clip,
    Line,
    Memory,
    Profile,
    Proposal,
    Segment,
    Voice,
)
from .storage import APP, StudioError, read_json


def segment_text(ch, mode="story", seconds=25):
    text = ch.manuscript.strip()
    if not text:
        raise StudioError("Hãy viết hoặc nhập bản thảo trước.")
    paragraphs = re.split(r"\n\s*\n", text)
    groups = []
    for para in paragraphs:
        if mode == "story":
            groups.append(para)
            continue
        if mode == "hybrid" or not groups:
            groups.append("")
        for sentence in re.split(r"(?<=[.!?…])\s+", para):
            if (
                groups[-1]
                and len((groups[-1] + " " + sentence).split()) > seconds * 2.7
            ):
                groups.append("")
            groups[-1] = (groups[-1] + " " + sentence).strip()
    prior = {s.manuscript: s for s in ch.segments}
    result = []
    for i, para in enumerate(groups):
        if para in prior:
            result.append(prior.pop(para))
            continue
        lines = [Line(text=s.strip()) for s in para.splitlines() if s.strip()]
        result.append(
            Segment(
                title=f"Phân đoạn {i + 1}",
                manuscript=para,
                lines=lines,
                estimated_ms=max(1500, int(len(para.split()) * 370)),
            )
        )
    ch.segments = result


def fixture(kind):
    return read_json(
        APP / "demo" / ("series.json" if kind == "Series" else "oneshot.json")
    )


def sample_proposal(kind, index=0):
    sample = fixture(kind)
    scenes = sample["chapters"][index]["scenes"]
    segments = []
    for title, stage, narration, *dialogue in scenes:
        lines = [Line(text=narration)]
        for line in dialogue:
            speaker, speech = line.split("|", 1)
            lines.append(Line(kind="dialogue", speaker=speaker, text=speech))
        text = "\n".join([narration, *["“" + l.text + "”" for l in lines[1:]]])
        segments.append(
            Segment(
                title=title,
                stage=stage,
                manuscript=text,
                lines=lines,
                characters=["linh", "an"],
                backgrounds=["school"],
                visual_cues=title,
                estimated_ms=max(2000, len(text.split()) * 380),
            )
        )
    return Proposal(
        reply="Bản mẫu kiểm thử đã sẵn sàng để duyệt.",
        segments=segments,
        manuscript="\n\n".join(s.manuscript for s in segments),
        outline="\n".join(s.title for s in segments),
        characters=[
            Profile(
                id="linh",
                name="Linh",
                traits={
                    "appearance": "Tóc dài buộc thấp, áo đồng phục trắng.",
                    "personality": "Tò mò và kiên nhẫn.",
                },
            ),
            Profile(
                id="an",
                name="An",
                traits={
                    "appearance": "Tóc ngắn, chiếc cặp xanh.",
                    "voice": "Nhẹ và chậm.",
                },
            ),
        ],
        backgrounds=[
            Profile(
                id="school",
                name="Hành lang tầng hai",
                traits={
                    "architecture": "Dãy phòng học với cửa sổ nhìn ra cây bàng.",
                    "lighting": "Ánh chiều xuyên qua mái hiên.",
                },
            )
        ],
        bible=Memory(
            entries={
                "relationships": "Linh lắng nghe và giúp đỡ An.",
                "location": "Thư viện nằm cạnh cây bàng.",
            }
        ),
        state=Memory(
            entries={
                "last_event": segments[-1].manuscript,
                "chapter": sample["chapters"][index]["title"],
            }
        ),
    )


def accept(p, c, cid, proposal):
    ch = c.chapters[cid]
    if proposal.storyboard is not None:
        inactive = {a.id for a in c.assets if not available(a)}
        if any(inactive.intersection((shot.asset_id, *shot.references)) for shot in proposal.storyboard):
            raise StudioError("Đề xuất sử dụng hình ảnh chưa được duyệt.")
    for key in ["manuscript", "outline", "segments", "storyboard", "audio_plan"]:
        value = getattr(proposal, key)
        if value is not None:
            setattr(ch, key, value)
    if proposal.voices:
        c.voices.update(proposal.voices)
    for change in proposal.clip_edits or []:
        target = next(
            (clip for clip in ch.timeline.clips if clip.id == change.clip_id), None
        )
        if not target:
            raise StudioError("Clip trong đề xuất không tồn tại.")
        attrs = change.model_dump(exclude_none=True, exclude={"clip_id"})
        if change.asset_id and not any(
            a.id == change.asset_id and available(a)
            and (a.kind == "audio") == target.track.startswith("A")
            for a in c.assets
        ):
            raise StudioError("Tài nguyên đề xuất không phù hợp với rãnh.")
        for k, v in attrs.items():
            setattr(target, k, v)
    notes = []
    for cue in proposal.audio_events or []:
        segment = next((s for s in ch.segments if s.id == cue.segment_id), None)
        if not segment or (
            cue.line_id and not any(l.id == cue.line_id for l in segment.lines)
        ):
            raise StudioError(
                "Sự kiện âm thanh tham chiếu phân đoạn hoặc lời đọc không tồn tại."
            )
        notes.append(
            f"{segment.title} · {cue.track} +{cue.offset_ms} ms · {cue.description}"
        )
        if not cue.asset_id:
            continue
        if not any(a.id == cue.asset_id and a.kind == "audio" and available(a) for a in c.assets):
            raise StudioError("Thiếu tệp âm thanh cho sự kiện.")
        anchors = [
            x
            for x in ch.timeline.clips
            if x.segment_id == cue.segment_id
            and (not cue.line_id or x.line_id == cue.line_id)
        ]
        if not anchors:
            raise StudioError(
                "Hãy dựng rãnh lời đọc trước khi thêm sự kiện có tệp nguồn."
            )
        ch.timeline.clips.append(
            Clip(
                track=cue.track,
                cue_line_id=cue.line_id,
                cue_offset_ms=cue.offset_ms,
                asset_id=cue.asset_id,
                segment_id=cue.segment_id,
                start_ms=min(x.start_ms for x in anchors) + cue.offset_ms,
                duration_ms=cue.duration_ms,
                volume=cue.volume,
                fade_in_ms=cue.fade_in_ms,
                fade_out_ms=cue.fade_out_ms,
                loop=cue.loop,
            )
        )
    if notes:
        ch.audio_plan += "\n" + "\n".join(notes)
    for key in ["characters", "backgrounds"]:
        value = getattr(proposal, key)
        if value is not None:
            profiles = {x.id: x for x in getattr(c, key)}
            profiles.update({x.id: x for x in value})
            setattr(c, key, list(profiles.values()))
    for key in ["bible", "state"]:
        value = getattr(proposal, key)
        if value is not None:
            getattr(c, key).entries.update(value.entries)


def seed(w, kind):
    sample = fixture(kind)

    def fill(p, c):
        c.metadata.idea = sample["idea"]
        c.metadata.genre = sample["genre"]
        for i, chapter in enumerate(sample["chapters"]):
            if i:
                p.chapters.append(ChapterRef(title=chapter["title"]))
            ref = p.chapters[i]
            ref.title = chapter["title"]
            c.chapters.setdefault(ref.id, Chapter())
            accept(p, c, ref.id, sample_proposal(kind, i))
        c.voices = {
            "narrator": Voice(name="Kore"),
            "an": Voice(name="Aoede"),
            "linh": Voice(name="Leda"),
        }

    w.mutate(fill)


def quick_draft(p, c, cid, text=None, *, input_mode: str | None = None):
    """Structure user input adaptively according to intent: script, educational brief, visual-only, or idea."""
    from .models import Shot, resolve_production_profile

    if cid not in c.chapters:
        raise StudioError("Không tìm thấy chương.")
    ch = c.chapters[cid]
    mode = input_mode or c.metadata.input_mode or "script"
    profile = resolve_production_profile(c, cid)
    ratio = str(profile["aspect_ratio"])
    framing = (
        "Khung dọc 9:16"
        if ratio == "9:16"
        else "Khung vuông 1:1"
        if ratio == "1:1"
        else "Toàn cảnh 16:9"
    )
    if text is not None and text.strip() != ch.manuscript.strip():
        if ch.segments:
            raise StudioError(
                "Chương đã có cảnh. Hãy sửa từng cảnh để giữ các bản thu."
            )
        ch.manuscript = text.strip()
    if mode == "idea" and not ch.segments:
        # Never turn a raw prompt like "Hãy tạo một phim khoa học viễn tưởng..." into spoken narration!
        idea_text = (text or ch.manuscript or c.metadata.idea).strip()
        if not idea_text:
            raise StudioError("Hãy nhập ý tưởng trước.")
        c.metadata.idea = idea_text
        c.metadata.input_mode = "idea"
        ch.manuscript = ""
        return

    if not ch.segments:
        ch.manuscript = ch.manuscript.strip() or c.metadata.idea.strip()
        if mode == "visual_only" and "\n\n" not in ch.manuscript and "\n" in ch.manuscript:
            raw_lines = [ln.strip() for ln in ch.manuscript.splitlines() if ln.strip()]
            ch.segments = [
                Segment(
                    title=" ".join(ln.split()[:9]).strip(" .!?…#-*•") or f"Cảnh {i}",
                    manuscript=ln,
                    visual_cues=ln,
                    estimated_ms=4500,
                )
                for i, ln in enumerate(raw_lines, 1)
            ]
        else:
            segment_text(ch)
            for idx, seg in enumerate(ch.segments, 1):
                first_line = seg.manuscript.splitlines()[0].strip() if seg.manuscript else f"Cảnh {idx}"
                if mode == "educational_brief" and ":" in first_line and len(first_line.split(":", 1)[0]) <= 36:
                    head_prefix, head_rest = first_line.split(":", 1)
                    seg.title = (head_rest.strip() or head_prefix.strip()).strip(" #-*•.")
                else:
                    seg.title = " ".join(first_line.split()[:9]).strip(" .!?…#-*•") or f"Cảnh {idx}"
                seg.lines = []
    for seg in ch.segments:
        if mode == "visual_only" or profile["narration_mode"] == "none":
            seg.lines = []
            seg.estimated_ms = max(3500, seg.estimated_ms or 4500)
        elif not seg.lines:
            paragraphs = [p.strip() for p in seg.manuscript.splitlines() if p.strip()]
            for p_idx, clean_p in enumerate(paragraphs):
                # In educational_brief mode, a leading "Phần 1: ..." / "Bước 1: ..." line is a section title,
                # NOT a dialogue speaker — omit the "Phần 1:" prefix from spoken lines when body lines follow!
                if (
                    mode == "educational_brief"
                    and p_idx == 0
                    and len(paragraphs) > 1
                    and ":" in clean_p
                    and len(clean_p.split(":", 1)[0]) <= 36
                ):
                    continue
                dialogue = (
                    None
                    if mode == "educational_brief"
                    else re.fullmatch(r"\s*([\w][\w .'-]{0,35}):\s*(.+)", clean_p)
                )
                speaker, words = (
                    dialogue.groups() if dialogue else ("narrator", clean_p)
                )
                for sentence in re.split(r"(?<=[.!?…])\s+", words.strip()):
                    if sentence:
                        seg.lines.append(
                            Line(
                                text=sentence,
                                speaker=speaker.strip(),
                                kind="dialogue" if dialogue else "narration",
                            )
                        )
            if not seg.lines:
                raise StudioError("Phân đoạn chưa có lời đọc.")
        if not any(sh.segment_id == seg.id for sh in ch.storyboard):
            existing = next(
                (
                    a
                    for a in reversed(c.assets)
                    if a.chapter_id == cid
                    and a.segment_id == seg.id
                    and a.category == "illustrations"
                    and available(a)
                ),
                None,
            )
            first_speaker = seg.lines[0].speaker if seg.lines else ""
            shot_method = (
                "motion"
                if profile["animation_mode"] == "camera"
                else "static"
            )
            shot_effect = "zoom-in" if shot_method == "motion" else "none"
            ch.storyboard.append(
                Shot(
                    segment_id=seg.id,
                    description=seg.manuscript[:160] if mode == "visual_only" else seg.title,
                    method=shot_method,
                    effect=shot_effect,
                    framing=framing,
                    focus_subject=seg.title,
                    active_speaker=first_speaker,
                    narrative_purpose=(
                        "Trình bày trực quan " + seg.title
                        if mode in ("educational_brief", "visual_only")
                        else "Giới thiệu " + seg.title
                    ),
                    prompt=seg.manuscript,
                    duration_ms=max(3500, seg.estimated_ms or 4500),
                    asset_id=existing.id if existing else "",
                )
            )
