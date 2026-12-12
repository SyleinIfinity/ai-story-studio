import hashlib
import json
import os
import shutil
from contextlib import ExitStack
from pathlib import Path
from . import animator, captions, freshness, git_service, kdenlive, lipsync, naming

from .media import (
    available,
    usable_in_draft,
    assigned_placeholders,
    selected_speech,
    FORMATS,
    TRACKS,
    binary,
    dependencies,
    filehash,
    obsolete,
    register,
    stale,
    timing_hash,
)
from .models import CameraKeyframe, Clip, Shot, Timeline, resolve_production_profile, uid
from .storage import Conflict, StudioError, atomic, encode, fingerprint


def shot_boundaries(shots, segment, speech, start, end):
    """Interpolate only unanchored cuts between their nearest known boundaries."""
    boundaries = {0: start, len(shots): end}
    for i, shot in enumerate(shots):
        beat = next((b for b in segment.beats if b.id == shot.beat_id), None)
        line_id = shot.line_id or (beat.line_ids[0] if beat and beat.line_ids else "")
        shot.timing = "estimated"
        if shot.offset_ms is not None:
            at = start + shot.offset_ms
            shot.timing = "manual"
        elif line_id in speech:
            clip, asset, text = speech[line_id]
            at = start if (i == 0 and shot.word_offset is None) else clip.start_ms
            if shot.anticipation_ms and i > 0:
                at = max(start, at - shot.anticipation_ms)
            shot.timing = "line"
            if shot.word_offset is not None:
                al = asset.parameters.get("alignment", {})
                word = next(
                    (v for v in al.get("words", []) if v["offset"] == shot.word_offset),
                    None,
                )
                if (
                    word
                    and al.get("script") == fingerprint(text)
                    and not al.get("differences")
                ):
                    at += max(
                        0, round((word["start_ms"] - clip.source_in_ms) / clip.speed)
                    )
                    shot.timing = "word"
                else:
                    shot.timing = "estimated"
        else:
            continue
        if i > 0 and shots[i - 1].reaction_hold_ms:
            prev_beat = next((b for b in segment.beats if b.id == shots[i - 1].beat_id), None)
            prev_lid = shots[i - 1].line_id or (prev_beat.line_ids[0] if prev_beat else "")
            if prev_lid in speech:
                prev_cl = speech[prev_lid][0]
                hold_end = prev_cl.start_ms + prev_cl.duration_ms + int(shots[i - 1].reaction_hold_ms)
                at = max(at, min(end - (len(shots) - i), hold_end))
        if i == 0 and at != start:
            raise StudioError("Cảnh mở đầu cần bắt đầu ở đầu phân đoạn.")
        boundaries[i] = at
    for left, right in zip(sorted(boundaries), sorted(boundaries)[1:]):
        lo, hi = boundaries[left], boundaries[right]
        if hi - lo < right - left:
            raise StudioError("Các mốc cảnh trùng nhau hoặc sai thứ tự.")
        weights = [sh.duration_ms for sh in shots[left:right]]
        elapsed = 0
        for i, weight in enumerate(weights[:-1], left + 1):
            elapsed += weight
            boundaries[i] = min(
                hi - (right - i),
                max(
                    boundaries[i - 1] + 1,
                    lo + round((hi - lo) * elapsed / sum(weights)),
                ),
            )
    return [boundaries[i] for i in range(len(shots) + 1)]


def build(p, c, cid, audio_only=False):
    ch = c.chapters[cid]
    old = ch.timeline
    if not ch.segments:
        raise StudioError("Hãy chia bản thảo thành phân đoạn trước.")
    clips = []
    shots = []
    pos = 0
    offsets = {}
    by_line = {
        a.line_id: a
        for a in selected_speech(c).values()
        if a.chapter_id == cid
    }
    all_lines = [l for segment in ch.segments for l in segment.lines]
    following = {a.id: b for a, b in zip(all_lines, all_lines[1:])}
    for s in ch.segments:
        offsets[s.id] = pos
        start = pos
        images = [
            a
            for a in c.assets
            if available(a) and a.chapter_id == cid
            and a.segment_id == s.id
            and a.category == "illustrations"
        ]
        speech = {}
        for index, line in enumerate(s.lines):
            a = by_line.get(line.id)
            if not a:
                raise StudioError("Thiếu lời đọc cho phân đoạn " + s.title + ".")
            prev = next(
                (
                    cl
                    for cl in old.clips
                    if cl.line_id == line.id and cl.track in ("A1", "A2")
                ),
                None,
            )
            cl = (
                prev.model_copy(deep=True)
                if prev
                else Clip(track=TRACKS[line.kind], duration_ms=a.duration_ms)
            )
            if getattr(line, "pause_before_ms", 0):
                pos += int(line.pause_before_ms)
            cl.track = TRACKS[line.kind]
            cl.start_ms = pos
            cl.asset_id = a.id
            cl.segment_id = s.id
            cl.line_id = line.id
            if line.speed is not None:
                cl.speed = line.speed
            cl.duration_ms = max(1, round((a.duration_ms - cl.source_in_ms) / cl.speed))
            if a.source == "vieneu":
                if not prev or prev.asset_id != a.id or not cl.source_in_ms:
                    cl.source_in_ms = max(0, a.parameters.get("leading_ms", 0) - 100)
                if line.speed is None and (not prev or prev.asset_id != a.id):
                    cl.speed = (
                        c.voices[line.speaker].speed if line.speaker in c.voices else 1
                    )
                tail = max(0, a.parameters.get("trailing_ms", 0) - 130)
                cl.duration_ms = max(
                    1, round((a.duration_ms - cl.source_in_ms - tail) / cl.speed)
                )
            speech[line.id] = (cl, a, line.text)
            clips.append(cl)
            previous = [
                item
                for item in old.clips
                if item.track == "V4" and item.line_id == line.id
            ]
            alignment = a.parameters.get("alignment", {})
            basis = fingerprint(
                [a.id, line.text, cl.source_in_ms, cl.speed, alignment, c.render.width, c.render.height]
            )
            if (
                prev
                and previous
                and all(item.caption_basis == basis for item in previous)
            ):
                for item in previous:
                    sub = item.model_copy(deep=True)
                    sub.start_ms = max(0, sub.start_ms + pos - prev.start_ms)
                    clips.append(sub)
            else:
                max_line = captions.max_line_for_canvas(c.render.width, c.render.height)
                for i, (start_ms, length, phrase, method, uncertain) in enumerate(
                    captions.cues(
                        line.text, alignment, cl, a.duration_ms, line.pause_ms, max_line=max_line
                    )
                ):
                    sub = (
                        previous[i].model_copy(deep=True)
                        if i < len(previous)
                        else Clip(track="V4", duration_ms=1)
                    )
                    sub.segment_id, sub.line_id = s.id, line.id
                    sub.start_ms, sub.duration_ms, sub.text = (
                        pos + start_ms,
                        length,
                        phrase,
                    )
                    sub.caption_source, sub.caption_uncertain, sub.caption_basis = (
                        method,
                        uncertain,
                        basis,
                    )
                    clips.append(sub)
            pause = line.pause_ms
            if a.source == "vieneu":
                if pause == 250:
                    change = (
                        index + 1 < len(s.lines)
                        and s.lines[index + 1].speaker != line.speaker
                    )
                    pause = {"slow": 240, "balanced": 160, "fast": 100}[
                        c.metadata.pacing
                    ] + (50 if change else 0)
                embedded = min(130, a.parameters.get("trailing_ms", 0)) / cl.speed
                next_line = following.get(line.id)
                upcoming = by_line.get(next_line.id) if next_line else None
                if upcoming and upcoming.source == "vieneu":
                    embedded += min(100, upcoming.parameters.get("leading_ms", 0))
                pause = max(0, round(pause - embedded))
            pos += cl.duration_ms + pause
        shotlist = [
            sh.model_copy(deep=True) for sh in ch.storyboard if sh.segment_id == s.id
        ]
        if pos == start:
            shot_total = sum(max(1500, sh.duration_ms) for sh in shotlist) if shotlist else 0
            pos += shot_total or s.estimated_ms
        if audio_only:
            continue
        legacy_single = not shotlist
        if not shotlist:
            shotlist = [
                Shot(
                    segment_id=s.id,
                    description=s.title,
                    prompt=s.visual_cues,
                    method="static" if c.metadata.level == "illustrated" else "motion",
                    effect="none" if c.metadata.level == "illustrated" else "zoom-in",
                )
            ]
        if shotlist and shotlist[-1].reaction_hold_ms:
            pos += int(shotlist[-1].reaction_hold_ms)
        cuts = shot_boundaries(shotlist, s, speech, start, pos)
        last = start
        for idx, shot in enumerate(shotlist):
            if not shot.asset_id:
                shot.asset_id = next((cl.asset_id for cl in old.clips if cl.track == "V1" and cl.shot_id == shot.id
                                      and any(a.id == cl.asset_id and available(a) for a in c.assets)), "")
            if not shot.asset_id and legacy_single and images:
                shot.asset_id = images[-1].id
            if not shot.asset_id:
                raise StudioError("Thiếu hình minh họa cho " + s.title + ".")
            last = cuts[idx]
            duration = cuts[idx + 1] - last
            shot.duration_ms = duration
            shots.append(shot)
            if (
                c.metadata.narration_mode == "none"
                and not s.lines
                and (shot.description or s.title)
                and not any(
                    item.track == "V4" and item.segment_id == s.id and item.start_ms == last
                    for item in clips
                )
            ):
                import textwrap

                caption_text = (shot.description or s.title).strip()
                if caption_text:
                    max_line = captions.max_line_for_canvas(c.render.width, c.render.height)
                    wrapped = textwrap.fill(caption_text, width=max_line)
                    clips.append(
                        Clip(
                            track="V4",
                            segment_id=s.id,
                            shot_id=shot.id,
                            start_ms=last,
                            duration_ms=max(1200, duration - 200),
                            text=wrapped,
                            subtitle_position="bottom",
                            caption_source="visual_title",
                        )
                    )
            prior = next(
                (x for x in old.clips if x.shot_id == shot.id and x.track == "V1"), None
            )
            cl = (
                prior.model_copy(deep=True)
                if prior
                else Clip(track="V1", duration_ms=duration)
            )
            cl.segment_id = s.id
            cl.shot_id = shot.id
            cl.asset_id = shot.asset_id
            if not (prior and prior.manual_timing):
                cl.start_ms = last
                cl.duration_ms = duration
            source = next((a for a in c.assets if a.id == shot.asset_id), None)
            if source and not usable_in_draft(source):
                raise StudioError("Cảnh sử dụng tài nguyên chưa được duyệt.")
            if shot.method == "video" and (not source or source.kind != "video"):
                raise StudioError(
                    "Cảnh chuyển động AI cần tệp video. Hãy nhập clip hoặc chọn ảnh minh họa."
                )
            cl.effect = shot.effect if shot.method == "motion" else "none"
            cl.active_speaker = shot.active_speaker or cl.active_speaker
            cl.focus_subject = shot.focus_subject or cl.focus_subject
            clips.append(cl)
            last += duration
    # Honor J-cut / L-cut shifts cleanly across contiguous V1 boundaries (zero gaps/overlaps)
    v1_clips = sorted((x for x in clips if x.track == "V1"), key=lambda x: x.start_ms)
    for prev_v, next_v in zip(v1_clips, v1_clips[1:]):
        if prev_v.manual_timing or next_v.manual_timing:
            continue
        if prev_v.start_ms + prev_v.duration_ms != next_v.start_ms:
            continue
        # J-cut on incoming clip: shift visual cut later so incoming audio enters before picture cut
        # L-cut on outgoing clip: shift visual cut earlier so outgoing audio lingers over incoming picture
        delta = int(getattr(next_v, "j_cut_ms", 0) or 0) - int(getattr(prev_v, "l_cut_ms", 0) or 0)
        if delta > 0:
            shift = min(delta, max(0, next_v.duration_ms - 250))
            if shift > 0:
                prev_v.duration_ms += shift
                next_v.start_ms += shift
                next_v.duration_ms -= shift
        elif delta < 0:
            shift = min(-delta, max(0, prev_v.duration_ms - 250))
            if shift > 0:
                prev_v.duration_ms -= shift
                next_v.start_ms -= shift
                next_v.duration_ms += shift
    clips.extend(
        x
        for x in old.clips
        if not x.line_id
        and x.caption_source != "visual_title"
        and (x.track != "V1" or (not audio_only and not x.shot_id))
    )
    total_chapter_ms = max(
        (x.start_ms + x.duration_ms for x in clips if x.track in ("V1", "A1", "A2")),
        default=pos,
    )
    for cl in clips:
        if cl.track == "A5" and cl.loop and not cl.manual_timing and total_chapter_ms > 0:
            cl.duration_ms = max(1000, total_chapter_ms - cl.start_ms)
    line_starts = {
        x.line_id: x.start_ms for x in clips if x.line_id and x.track in ("A1", "A2")
    }
    for cue in clips:
        if cue.cue_line_id in line_starts and not cue.manual_timing:
            cue.start_ms = line_starts[cue.cue_line_id] + cue.cue_offset_ms
    if audio_only:
        clips.extend(x for x in old.clips if x.track == "V1")
    else:
        ch.storyboard = shots
    ch.timeline = Timeline(
        clips=clips,
        timing_hash=timing_hash(c, cid),
        muted=old.muted,
        duck=old.duck,
        normalize=old.normalize,
        ending_hold_ms=getattr(old, "ending_hold_ms", 0),
    )


def blockers(w, c, cid):
    ch = c.chapters[cid]
    assets = {a.id: a for a in c.assets if usable_in_draft(a)}
    failures = []
    for sh in ch.storyboard:
        if sh.asset_id not in assets and not any(
            cl.shot_id == sh.id and cl.track == "V1" and cl.asset_id in assets
            for cl in ch.timeline.clips
        ):
            failures.append("Cảnh thiếu hình: " + sh.description)
    for cl in ch.timeline.clips:
        if cl.enabled and cl.track not in ch.timeline.muted and cl.track != "V4":
            a = assets.get(cl.asset_id)
            if not a or not w.asset_path(a).is_file():
                failures.append("Thiếu tệp của clip: " + cl.id)
    return failures


def issues(w, c, cid):
    ch = c.chapters[cid]
    warnings = []
    assets = {a.id: a for a in c.assets}
    current = dependencies(c)
    archived = obsolete(c)
    for a in c.assets:
        if a.id in archived:
            continue
        if a.chapter_id and a.chapter_id != cid:
            continue
        if not w.asset_path(a).is_file():
            warnings.append("Thiếu tệp: " + a.title)
        elif w.asset_path(a).is_file() and filehash(w.asset_path(a)) != a.sha256:
            warnings.append("Tệp nguồn đã được sửa bên ngoài: " + a.title)
        if a.parameters.get("peak_db", -80) >= -0.01:
            warnings.append("Mức âm chạm ngưỡng cắt đỉnh: " + a.title)
        if a.kind == "audio" and a.source == "import" and not a.license:
            warnings.append("Thiếu thông tin quyền sử dụng âm thanh: " + a.title)
        if (
            a.parameters.get("leading_ms", 0) + a.parameters.get("trailing_ms", 0)
            > 1200
        ):
            warnings.append("Khoảng lặng dài ở đầu hoặc cuối lời đọc: " + a.title)
        if stale(a, current):
            warnings.append("Cần cập nhật tài nguyên: " + a.title)
    if ch.timeline.timing_hash and ch.timeline.timing_hash != timing_hash(c, cid):
        warnings.append("Lời đọc đã thay đổi. Hãy cập nhật rãnh âm và phụ đề.")
    for s in ch.segments:
        for l in s.lines:
            if l.kind == "dialogue" and l.speaker not in c.voices:
                warnings.append("Chưa gán giọng: " + l.speaker)
            if not any(a.chapter_id == cid and a.line_id == l.id for a in c.assets):
                warnings.append("Thiếu lời đọc: " + l.text[:45])
        beats = {shot.beat_id for shot in ch.storyboard if shot.segment_id == s.id}
        for beat in s.beats:
            if beat.id not in beats:
                warnings.append("Nhịp truyện chưa có cảnh: " + beat.purpose)
        previous = ""
        for sh in (x for x in ch.storyboard if x.segment_id == s.id):
            if not sh.asset_id:
                warnings.append("Thiếu hình cho cảnh: " + sh.description)
            if sh.asset_id and sh.asset_id == previous:
                warnings.append("Hai cảnh liên tiếp dùng cùng hình: " + sh.description)
            if sh.duration_ms > 8500 and sh.method in ("static", "motion"):
                warnings.append("Cảnh giữ cùng hình lâu: " + sh.description)
            previous = sh.asset_id
        for line in s.lines:
            clip = next(
                (
                    q
                    for q in ch.timeline.clips
                    if q.track in ("A1", "A2") and q.line_id == line.id
                ),
                None,
            )
            if clip and (
                len(line.text.split()) * 60000 / clip.duration_ms < 120
                or len(line.text.split()) * 60000 / clip.duration_ms > 310
            ):
                warnings.append("Kiểm tra tốc độ lời đọc: " + line.text[:45])
        assigned = {shot.asset_id for shot in ch.storyboard if shot.segment_id == s.id}
        assigned.update(
            clip.asset_id
            for clip in ch.timeline.clips
            if clip.segment_id == s.id and clip.track == "V1"
        )
        if not any(
            a.kind in ("image", "video")
            and (a.id in assigned or (a.chapter_id == cid and a.segment_id == s.id))
            for a in c.assets
        ):
            warnings.append("Thiếu hình: " + s.title)
    subtitles = [cl for cl in ch.timeline.clips if cl.track == "V4" and cl.enabled]
    for cl in (
        q for q in ch.timeline.clips if q.track in ("A1", "A2") and q.asset_id in assets
    ):
        alignment = assets[cl.asset_id].parameters.get("alignment", {})
        kinds = {d["type"] for d in alignment.get("differences", [])}
        if kinds & {"delete", "insert", "replace"}:
            warnings.append(
                "ASR phát hiện lời thiếu, thừa hoặc đọc khác: "
                + assets[cl.asset_id].title[:40]
            )
    if any(cl.caption_uncertain for cl in subtitles):
        warnings.append(
            "Có phụ đề ước tính hoặc lời đọc chưa khớp kịch bản. Hãy nghe kiểm tra."
        )
    if any(
        len(cl.text.replace("\n", " ")) * 1000 > 17 * cl.duration_ms for cl in subtitles
    ):
        warnings.append("Có phụ đề vượt mục tiêu 17 ký tự mỗi giây.")
    for track in ("V1", "V4"):
        end = 0
        for cl in sorted(
            (cl for cl in ch.timeline.clips if cl.track == track and cl.enabled),
            key=lambda cl: cl.start_ms,
        ):
            if cl.start_ms < end:
                warnings.append("Các clip chồng nhau trên rãnh " + track + ".")
            end = max(end, cl.start_ms + cl.duration_ms)
    for cl in ch.timeline.clips:
        if cl.track != "V4" and cl.asset_id not in assets:
            warnings.append("Clip thiếu tài nguyên: " + cl.id)
        a = assets.get(cl.asset_id)
        if (
            a
            and a.duration_ms
            and not cl.loop
            and cl.source_in_ms + cl.duration_ms * cl.speed > a.duration_ms + 80
        ):
            warnings.append("Clip vượt thời lượng nguồn: " + a.title)
    if resolve_production_profile(c, cid)["uses_speech"] and not any(
        cl.track == "V4" for cl in ch.timeline.clips
    ):
        warnings.append("Chưa có phụ đề.")
    return list(dict.fromkeys(warnings))


def clock(ms):
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, r = divmod(r, 1000)
    return f"{h:02}:{m:02}:{s:02},{r:03}"


def subtitles(clips):
    return (
        "\n\n".join(
            f"{i}\n{clock(cl.start_ms)} --> {clock(cl.start_ms + cl.duration_ms)}\n{cl.text}"
            for i, cl in enumerate(
                sorted(
                    (x for x in clips if x.track == "V4" and x.text),
                    key=lambda x: x.start_ms,
                ),
                1,
            )
        )
        + "\n"
    )


def crop_keys(cl, offset, length):
    keys = sorted(cl.keyframes, key=lambda k: k.time_ms)
    if not keys:
        return []
    if keys[-1].time_ms > cl.duration_ms or len({k.time_ms for k in keys}) != len(keys):
        raise StudioError("Mốc máy quay không hợp lệ.")

    def at(t):
        a = next((k for k in reversed(keys) if k.time_ms <= t), keys[0])
        b = next((k for k in keys if k.time_ms >= t), keys[-1])
        ratio = (
            (t - a.time_ms) / (b.time_ms - a.time_ms) if a.time_ms != b.time_ms else 0
        )
        return CameraKeyframe(
            time_ms=t - offset,
            **{
                k: getattr(a, k) + (getattr(b, k) - getattr(a, k)) * ratio
                for k in ("zoom", "x", "y")
            },
        )

    return [
        at(t)
        for t in sorted(
            {
                offset,
                offset + length,
                *[k.time_ms for k in keys if offset < k.time_ms < offset + length],
            }
        )
    ]


def collect(c, req):
    out = []
    offset = 0
    normalize = False
    duck = False
    for cid in req.get("chapter_ids") or [req["chapter_id"]]:
        tl = c.chapters[cid].timeline
        normalize |= tl.normalize
        duck |= tl.duck
        clips = [
            x.model_copy(deep=True)
            for x in tl.clips
            if x.enabled and x.track not in tl.muted
        ]
        if req.get("segment_id"):
            clips = [x for x in clips if x.segment_id == req["segment_id"]]
        if not clips:
            raise StudioError("Phạm vi đã chọn chưa có clip đang bật.")
        begin = min(x.start_ms for x in clips) if req.get("segment_id") else 0
        raw_end = max(x.start_ms + x.duration_ms for x in clips)
        end = raw_end
        hold_ms = int(getattr(tl, "ending_hold_ms", 0) or 0)
        if not req.get("segment_id") and not req.get("shot_id") and hold_ms > 0:
            end += hold_ms
            # Extend final V1 clip all the way to `end` (covering any existing audio-bed gap + ending_hold_ms!)
            v1_enabled = [x for x in clips if x.track == "V1"]
            if v1_enabled:
                last_v1 = max(v1_enabled, key=lambda x: x.start_ms + x.duration_ms)
                last_v1.duration_ms = max(last_v1.duration_ms, end - last_v1.start_ms)
                if last_v1.keyframes:
                    last_kf = sorted(last_v1.keyframes, key=lambda k: k.time_ms)[-1]
                    if last_kf.time_ms < last_v1.duration_ms:
                        last_v1.keyframes.append(
                            CameraKeyframe(
                                time_ms=last_v1.duration_ms,
                                zoom=last_kf.zoom,
                                x=last_kf.x,
                                y=last_kf.y,
                            )
                        )
            for amb in clips:
                if amb.track == "A3" and amb.loop and amb.start_ms + amb.duration_ms >= raw_end - 50:
                    amb.duration_ms = end - amb.start_ms
        if req.get("shot_id"):
            shot = next((x for x in clips if x.shot_id == req["shot_id"]), None)
            if not shot:
                raise StudioError("Không tìm thấy cảnh.")
            begin, end = shot.start_ms, shot.start_ms + shot.duration_ms
        for cl in clips:
            s = max(begin, cl.start_ms)
            e = min(end, cl.start_ms + cl.duration_ms)
            if e <= s:
                continue
            if cl.keyframes and (s != cl.start_ms or e - s != cl.duration_ms):
                cl.keyframes = crop_keys(cl, s - cl.start_ms, e - s)
            cl.source_in_ms += round((s - cl.start_ms) * cl.speed)
            cl.start_ms = offset + s - begin
            cl.duration_ms = e - s
            out.append(cl)
        offset += end - begin
    return out, offset, normalize, duck


def effects(cl, w, h, fps):
    e = cl.effect
    n = max(1, round(cl.duration_ms * fps / 1000) - 1)
    pan = {
        "zoom-in": (f"1+0.12*on/{n}", "iw/2-iw/zoom/2", "ih/2-ih/zoom/2"),
        "zoom-out": (f"1.12-0.12*on/{n}", "iw/2-iw/zoom/2", "ih/2-ih/zoom/2"),
        "pan-left": ("1.15", f"(iw-iw/zoom)*(1-on/{n})", "ih/2-ih/zoom/2"),
        "pan-right": ("1.15", f"(iw-iw/zoom)*on/{n}", "ih/2-ih/zoom/2"),
        "pan-up": ("1.15", "iw/2-iw/zoom/2", f"(ih-ih/zoom)*(1-on/{n})"),
        "pan-down": ("1.15", "iw/2-iw/zoom/2", f"(ih-ih/zoom)*on/{n}"),
        "shake": (
            "1.04",
            "(iw-iw/zoom)/2+3*sin(on*1.8)",
            "(ih-ih/zoom)/2+2*cos(on*2.2)",
        ),
    }
    if cl.keyframes:
        keys = sorted(cl.keyframes, key=lambda k: k.time_ms)
        if (
            len({k.time_ms for k in keys}) != len(keys)
            or keys[-1].time_ms > cl.duration_ms
        ):
            raise StudioError("Mốc máy quay trùng nhau hoặc vượt thời lượng clip.")

        def expression(prop):
            expr = str(getattr(keys[-1], prop))
            for a, b in reversed(list(zip(keys, keys[1:]))):
                t = a.time_ms * fps / 1000
                end = b.time_ms * fps / 1000
                v = getattr(a, prop)
                w2 = getattr(b, prop)
                expr = f"if(lt(on,{end}),{v}+({w2}-{v})*max(0,on-{t})/{end - t},{expr})"
            return expr

        return f",zoompan=z='{expression('zoom')}':x='(iw-iw/zoom)*({expression('x')})':y='(ih-ih/zoom)*({expression('y')})':d=1:s={w}x{h}:fps={fps}"
    if e in pan:
        z, x, y = pan[e]
        return f",zoompan=z='{z}':x='{x}':y='{y}':d=1:s={w}x{h}:fps={fps}"
    duration = cl.duration_ms / 1000
    fade = min(0.4, duration / 2)
    return {
        "fade": f",fade=t=in:d={fade},fade=t=out:st={duration - fade}:d={fade}",
        "blur": ",gblur=sigma=3",
        "vignette": ",vignette",
        "bright": ",eq=brightness=0.08",
        "warm": ",colorbalance=rs=.12:bs=-.08",
        "flashback": ",hue=s=0.2",
        "dream": ",gblur=sigma=1.5,eq=brightness=.06",
        "horror": ",eq=saturation=.5:brightness=-.06",
    }.get(e, "")


def styled_subtitles(clips, width, height):
    portrait = height > width
    base = min(width, height)
    font = max(12, round(base * (0.050 if portrait else 0.048)))
    margin_x = round(width * (0.08 if portrait else 0.06))
    margin_v = round(height * (0.14 if portrait else 0.06))
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
    ]
    for name, alignment in [("bottom", 2), ("middle", 5), ("top", 8)]:
        lines.append(
            f"Style: {name},DejaVu Sans,{font},&H00FFFFFF,&H00FFFFFF,&H000F1415,&H00000000,0,0,0,0,100,100,0,0,1,{max(1, round(font / 18))},0,{alignment},{margin_x},{margin_x},{margin_v},1"
        )
    lines += [
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]

    def timestamp(ms):
        return clock(ms).replace(",", ".")[:-1]

    for cl in clips:
        if cl.track != "V4" or not cl.text:
            continue
        text = (
            cl.text.replace("\\", "＼")
            .replace("{", "｛")
            .replace("}", "｝")
            .replace("\r", "")
            .replace("\n", r"\N")
        )
        lines.append(
            f"Dialogue: 0,{timestamp(cl.start_ms)},{timestamp(cl.start_ms + cl.duration_ms)},{cl.subtitle_position},,0,0,0,,{text}"
        )
    return "\n".join(lines) + "\n"


def _camera_focus_for_clip(cl, shot):
    """Translate Clip keyframes or effect + Shot speaker_focus into (focus_start, focus_end)."""
    fx = float(shot.speaker_focus_x) if (shot and shot.speaker_focus_x is not None) else 0.5
    fy = float(shot.speaker_focus_y) if (shot and shot.speaker_focus_y is not None) else 0.5
    if cl.keyframes:
        keys = sorted(cl.keyframes, key=lambda k: k.time_ms)
        return (
            (float(keys[0].zoom), float(keys[0].x), float(keys[0].y)),
            (float(keys[-1].zoom), float(keys[-1].x), float(keys[-1].y)),
        )
    eff = cl.effect
    if eff == "zoom-in":
        return ((1.0, fx, fy), (1.10, fx, fy))
    if eff == "zoom-out":
        return ((1.10, fx, fy), (1.0, fx, fy))
    if eff == "pan-left":
        return ((1.12, min(0.85, fx + 0.08), fy), (1.12, max(0.15, fx - 0.08), fy))
    if eff == "pan-right":
        return ((1.12, max(0.15, fx - 0.08), fy), (1.12, min(0.85, fx + 0.08), fy))
    if eff == "pan-up":
        return ((1.12, fx, min(0.85, fy + 0.06)), (1.12, fx, max(0.15, fy - 0.06)))
    if eff == "pan-down":
        return ((1.12, fx, max(0.15, fy - 0.06)), (1.12, fx, min(0.85, fy + 0.06)))
    return ((1.0, fx, fy), (1.0, fx, fy))


def _resolve_animated_shot_video(
    w,
    c,
    cl,
    shot,
    collected_clips,
    assets,
    lines_by_id,
    width,
    height,
    fps,
    crf,
):
    """Render or reuse a content-addressed animated MP4 for a V1 image shot directly in compile_render().

    Handles trimmed speech (`source_in_ms`), playback speed (`speed`), multi-shot lines,
    partial shot rendering, shot anticipation, legacy dialogue_source resolution, and
    strict AnimationProfile enforcement.
    """
    if not shot:
        return None
    if resolve_production_profile(c)["animation_mode"] != "character":
        return None
    wants_anim = bool(
        shot.mouth_animation_enabled
        or shot.eye_anchor
        or shot.listener_eye_anchor
        or getattr(shot, "resting_mouth_state", "closed") == "source_open_needs_plate"
    )
    if not wants_anim:
        return None
    src_asset = assets.get(cl.asset_id)
    if not src_asset or src_asset.kind != "image":
        return None
    src_path = w.asset_path(src_asset)
    if not src_path.is_file():
        return None

    profile = c.metadata.animation_profile
    # Production render path STRICTLY enforces non-procedural animation & forbids silent fallback!
    eff_method = (
        profile.method
        if profile.method in ("layered_facial_rig", "sprite_expression", "character_sprite")
        else "layered_facial_rig"
    )
    sprite_dir_raw = (profile.mouth_sprite_dir or "").strip()
    sprite_dir = None
    if sprite_dir_raw:
        sp = Path(sprite_dir_raw)
        sprite_dir = sp if sp.is_absolute() else (w.root / sp)

    target_char = (
        getattr(shot, "character_id", "")
        or shot.active_speaker
        or cl.active_speaker
        or ""
    ).strip()

    # Collect every overlapping speech clip in timeline space with exact trim/speed time mapping
    v_start = cl.start_ms
    v_end = cl.start_ms + cl.duration_ms
    speech_clips = sorted(
        (
            sc
            for sc in collected_clips
            if sc.track in ("A1", "A2")
            and sc.start_ms < v_end
            and (sc.start_ms + sc.duration_ms) > v_start
        ),
        key=lambda sc: sc.start_ms,
    )

    dialogue_segments = []
    seg_hash_inputs = []
    lipsync_cache_dir = w.path(".studio/cache/lipsync")
    allowed_any = False
    had_eligible_dialogue = False
    eff_source_summary = "narration"
    eff_actual = ""
    eff_apparent = ""

    if shot.mouth_animation_enabled and shot.mouth_anchor and target_char:
        for sp_cl in speech_clips:
            sp_asset = assets.get(sp_cl.asset_id)
            if not sp_asset or sp_asset.kind != "audio":
                continue
            line = lines_by_id.get(sp_cl.line_id)
            if line:
                d_src, _ = lipsync.resolve_dialogue_source(
                    kind=line.kind,
                    dialogue_source=getattr(line, "dialogue_source", ""),
                    speaker=line.speaker,
                    actual_speaker=getattr(line, "actual_speaker", ""),
                    visible_characters=shot.visible_characters,
                    active_speaker=target_char,
                    mouth_animation_enabled=shot.mouth_animation_enabled,
                )
                actual_spk = getattr(line, "actual_speaker", "") or line.speaker
                apparent_spk = getattr(line, "apparent_speaker", "") or shot.apparent_speaker or actual_spk
            else:
                # Never fabricate a speaker for an orphan A2 clip lacking a matching Line!
                if sp_cl.track == "A2" and sp_cl.active_speaker:
                    d_src = "on_screen_dialogue"
                    actual_spk = sp_cl.active_speaker
                    apparent_spk = shot.apparent_speaker or actual_spk
                else:
                    continue

            ok, _ = lipsync.should_animate_mouth(
                dialogue_source=d_src,
                actual_speaker=actual_spk,
                apparent_speaker=apparent_spk,
                visible_characters=shot.visible_characters,
                target_character=target_char,
            )
            if not ok:
                continue
            had_eligible_dialogue = True

            # Load mouth cues from asset metadata (if precomputed) or local Rhubarb cache
            cues = None
            pre = (sp_asset.parameters or {}).get("mouth_cues")
            if isinstance(pre, list) and pre:
                cues = lipsync.validate_mouth_cues({"mouthCues": pre})["mouthCues"]
            else:
                wav_path = w.asset_path(sp_asset)
                if wav_path.is_file() and lipsync.find_rhubarb():
                    cues = lipsync.analyze_wav(
                        wav_path,
                        cache_dir=lipsync_cache_dir,
                        character_id=target_char,
                    )["mouthCues"]
            if not cues:
                continue

            ov_start = max(v_start, sp_cl.start_ms)
            ov_end = min(v_end, sp_cl.start_ms + sp_cl.duration_ms)
            if ov_end <= ov_start:
                continue
            shot_start_s = (ov_start - v_start) / 1000.0
            shot_end_s = (ov_end - v_start) / 1000.0
            wav_in_s = (sp_cl.source_in_ms + (ov_start - sp_cl.start_ms) * sp_cl.speed) / 1000.0
            dialogue_segments.append(
                {
                    "shot_start_s": round(shot_start_s, 4),
                    "shot_end_s": round(shot_end_s, 4),
                    "source_in_s": round(max(0.0, wav_in_s), 4),
                    "speed": float(sp_cl.speed),
                    "cues": cues,
                }
            )
            seg_hash_inputs.append(
                {
                    "asset_sha": sp_asset.sha256,
                    "shot_start_s": round(shot_start_s, 4),
                    "shot_end_s": round(shot_end_s, 4),
                    "source_in_s": round(max(0.0, wav_in_s), 4),
                    "speed": float(sp_cl.speed),
                    "cues_hash": fingerprint(cues),
                }
            )
            allowed_any = True
            eff_source_summary = d_src
            eff_actual = actual_spk
            eff_apparent = apparent_spk

    # Keep animated MP4 at clean full-frame (1.0, 0.5, 0.5) so FFmpeg applies full 3+ keyframes & editorial effects AFTER facial compositing (0 px mouth drift + zero lost effects!)
    focus_start, focus_end = ((1.0, 0.5, 0.5), (1.0, 0.5, 0.5))
    pack = animator.load_character_sprite_pack(sprite_dir, target_char) if sprite_dir and target_char else None
    expr_kfs = [
        k.model_dump() if hasattr(k, "model_dump") else dict(k)
        for k in (getattr(shot, "expression_keyframes", None) or [])
    ]
    cache_payload = {
        "engine": animator.ANIMATION_ENGINE_VERSION,
        "rhubarb": lipsync.CONFIG_VERSION,
        "src_sha": src_asset.sha256,
        "duration_ms": cl.duration_ms,
        "width": width,
        "height": height,
        "fps": fps,
        "crf": crf,
        "profile": {**profile.model_dump(exclude={"mouth_sprite_dir"}), "method": eff_method, "forbid_procedural_fallback": True},
        "sprite_hashes": pack["hashes"] if pack else {},
        "sprite_cfg": (
            {
                "version": pack["version"],
                "format": pack.get("format", "rgb_patch"),
                "facing": pack["facing"],
                "profile_facing": pack.get("profile_facing", "right"),
                "supported_poses": list(pack.get("supported_poses") or []),
                "has_moustache": pack["has_moustache"],
                "lip_width_ratio": pack.get("lip_width_ratio", 1.0),
                "jaw_drop_px": pack.get("jaw_drop_px", 4.0),
                "scale_boost": pack["scale_boost"],
                "y_bias": pack["y_bias"],
            }
            if pack
            else {}
        ),
        "target_char": target_char,
        "visible": list(shot.visible_characters),
        "mouth_anchor": shot.mouth_anchor,
        "eye_anchor": shot.eye_anchor,
        "brow_anchor": getattr(shot, "brow_anchor", None),
        "jaw_anchor": getattr(shot, "jaw_anchor", None),
        "listener_eye_anchor": getattr(shot, "listener_eye_anchor", None),
        "resting_mouth_state": getattr(shot, "resting_mouth_state", "closed"),
        "shot_facing": getattr(shot, "shot_facing", ""),
        "head_pose": getattr(shot, "head_pose", ""),
        "expression_state": getattr(shot, "expression_state", ""),
        "expression_intensity": float(getattr(shot, "expression_intensity", 0.6)),
        "expression_keyframes": expr_kfs,
        "occlusion_config": getattr(shot, "occlusion_config", None),
        "listener_acting": getattr(shot, "listener_acting", None),
        "emotion_valence": float(getattr(shot, "emotion_valence", 0.0)),
        "focus_lighting_strength": float(getattr(shot, "focus_lighting_strength", 0.0)),
        "segments": seg_hash_inputs,
    }
    cache_key = hashlib.sha256(fingerprint(cache_payload).encode()).hexdigest()[:24]
    cache_mp4 = w.path(f".studio/cache/animated_shots/{cache_key}.mp4")
    cache_meta = w.path(f".studio/cache/animated_shots/{cache_key}.meta.json")
    if cache_mp4.is_file() and cache_mp4.stat().st_size > 1024 and cache_meta.is_file():
        try:
            json.loads(cache_meta.read_text(encoding="utf-8"))
            return cache_mp4
        except (OSError, ValueError):
            pass

    tmp_mp4 = cache_mp4.with_name(f".{cache_key}.{os.getpid()}.tmp.mp4")
    tmp_meta = cache_meta.with_name(f".{cache_key}.{os.getpid()}.tmp.meta.json")
    try:
        render_meta = animator.render_animated_shot(
            src_path,
            tmp_mp4,
            cl.duration_ms / 1000.0,
            width=width,
            height=height,
            fps=fps,
            dialogue_segments=dialogue_segments if allowed_any else None,
            dialogue_source=eff_source_summary if allowed_any else "narration",
            actual_speaker=eff_actual,
            apparent_speaker=eff_apparent,
            visible_characters=list(shot.visible_characters),
            target_character=target_char,
            mouth_anchor=shot.mouth_anchor,
            eye_anchor=shot.eye_anchor,
            brow_anchor=getattr(shot, "brow_anchor", None),
            jaw_anchor=getattr(shot, "jaw_anchor", None),
            listener_eye_anchor=getattr(shot, "listener_eye_anchor", None),
            animation_method=eff_method,
            sprite_dir=sprite_dir,
            forbid_procedural_fallback=True,
            resting_mouth_state=getattr(shot, "resting_mouth_state", "closed"),
            shot_facing=getattr(shot, "shot_facing", "") or str((shot.mouth_anchor or {}).get("facing") or ""),
            head_pose=getattr(shot, "head_pose", ""),
            expression_state=getattr(shot, "expression_state", ""),
            expression_intensity=float(getattr(shot, "expression_intensity", 0.6)),
            expression_keyframes=expr_kfs or None,
            occlusion_config=getattr(shot, "occlusion_config", None),
            listener_acting=getattr(shot, "listener_acting", None),
            enable_blink=profile.enable_blink,
            enable_breathing=profile.enable_camera_shift_breathing,
            enable_micro_expression=profile.enable_micro_expression,
            enable_jaw_deformation=getattr(profile, "enable_jaw_deformation", True),
            emotion_valence=float(getattr(shot, "emotion_valence", 0.0)),
            focus_start=focus_start,
            focus_end=focus_end,
            focus_lighting_strength=float(getattr(shot, "focus_lighting_strength", 0.0)),
            crf=crf,
        )
        render_meta["shot_id"] = shot.id
        expected_anim = bool(shot.mouth_animation_enabled and (allowed_any or had_eligible_dialogue))
        render_meta["expected_mouth_animation"] = expected_anim
        render_meta["static_fallback_warning"] = bool(
            expected_anim and not render_meta.get("mouth_animated")
        )
        tmp_meta.write_text(json.dumps(render_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_mp4, cache_mp4)
        os.replace(tmp_meta, cache_meta)
    except Exception:
        tmp_mp4.unlink(missing_ok=True)
        tmp_meta.unlink(missing_ok=True)
        raise
    return cache_mp4


def compile_render(w, c, req, tmp, animated_out=None):
    clips, total, norm, duck = collect(c, req)
    shots_by_key = {}
    lines_by_key = {}
    clip_chapter: dict[str, str] = {}
    for cid in req.get("chapter_ids") or [req["chapter_id"]]:
        ch = c.chapters[cid]
        for sh in ch.storyboard:
            shots_by_key[(cid, sh.id)] = sh
        for seg in ch.segments:
            for ln in seg.lines:
                lines_by_key[(cid, ln.id)] = ln
        for cl0 in ch.timeline.clips:
            clip_chapter[cl0.id] = cid
    if not req.get("mix"):
        for cid in req.get("chapter_ids") or [req["chapter_id"]]:
            ch = c.chapters[cid]
            for sh in ch.storyboard:
                if req.get("shot_id") and sh.id != req["shot_id"]:
                    continue
                if req.get("segment_id") and sh.segment_id != req["segment_id"]:
                    continue
                if not sh.asset_id and not any(
                    clip.shot_id == sh.id and clip.track == "V1" and clip.asset_id
                    for clip in ch.timeline.clips
                ):
                    raise StudioError("Cảnh thiếu hình: " + sh.description)
    setting = c.render
    audio_only = req.get("mix", False)
    width, height = setting.width, setting.height
    if req.get("preview"):
        scale = min(1, 640 / max(width, height))
        width = max(2, round(width * scale / 2) * 2)
        height = max(2, round(height * scale / 2) * 2)
    fps = setting.fps
    duration = total / 1000
    assets = {a.id: a for a in c.assets if usable_in_draft(a)}
    args = [
        binary("ffmpeg"),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-filter_complex_threads",
        "2",
        "-n",
    ]
    graph = []
    audio = []
    speech = []
    music = []
    idx = 0
    video = "base"
    if not audio_only:
        graph.append(f"color=c=0x11141a:s={width}x{height}:r={fps}:d={duration}[base]")
    fades = {
        (x.track, x.start_ms): min(x.transition_ms, x.duration_ms) / 1000
        for x in clips
        if x.transition == "crossfade"
    }
    for cl in sorted(clips, key=lambda x: (x.track, x.start_ms)):
        if cl.track == "V4" or (audio_only and cl.track.startswith("V")):
            continue
        a = assets.get(cl.asset_id)
        if not a or not w.asset_path(a).is_file():
            raise StudioError("Thiếu tệp của clip " + cl.id + ".")
        is_audio = cl.track.startswith("A")
        if is_audio != (a.kind == "audio"):
            raise StudioError("Loại tài nguyên không khớp với rãnh " + cl.track + ".")
        d = cl.duration_ms / 1000
        start = cl.start_ms / 1000
        path = w.asset_path(a)
        animated_mp4 = None
        cl_cid = clip_chapter.get(cl.id, req.get("chapter_id") or (req.get("chapter_ids") or [""])[0])
        if not is_audio and cl.track == "V1" and a.kind == "image" and (cl_cid, cl.shot_id) in shots_by_key:
            ch_lines = {lid: ln for (k_cid, lid), ln in lines_by_key.items() if k_cid == cl_cid}
            animated_mp4 = _resolve_animated_shot_video(
                w,
                c,
                cl,
                shots_by_key[(cl_cid, cl.shot_id)],
                clips,
                assets,
                ch_lines,
                width,
                height,
                fps,
                setting.crf,
            )
            if animated_mp4 is not None and animated_out is not None:
                animated_out[cl.id] = animated_mp4
        if animated_mp4 is not None:
            args += [
                "-f",
                "mp4",
                "-threads",
                "1",
                "-protocol_whitelist",
                "file,pipe",
                "-t",
                str(d),
                "-i",
                str(animated_mp4),
            ]
        elif a.kind == "image":
            args += [
                "-loop",
                "1",
                "-framerate",
                str(fps),
                "-threads",
                "1",
                "-protocol_whitelist",
                "file,pipe",
                "-t",
                str(d * cl.speed),
                "-i",
                str(path),
            ]
        else:
            if cl.loop:
                args += ["-stream_loop", "-1"]
            args += [
                "-ss",
                str(cl.source_in_ms / 1000),
                "-f",
                FORMATS[path.suffix.lower()],
                "-threads",
                "1",
                "-protocol_whitelist",
                "file,pipe",
                "-t",
                str(d * cl.speed),
                "-i",
                str(path),
            ]
        if is_audio:
            filters = f"[{idx}:a]asetpts=PTS-STARTPTS,atempo={cl.speed},aresample=48000,aformat=channel_layouts=stereo,atrim=duration={d},volume={cl.volume}"
            persp = getattr(cl, "perspective", "")
            if persp == "outside_distant":
                filters += ",highpass=f=320,lowpass=f=3000,aecho=0.8:0.75:65|115:0.22|0.12"
            elif persp == "bolt_resonance":
                filters += ",equalizer=f=240:t=q:w=1.2:g=2.4,lowpass=f=3800,aecho=0.85:0.7:28:0.16"
            elif persp in ("room_close", "room_door_left", "room_bed_right"):
                filters += ",highpass=f=80"
            pan_val = float(getattr(cl, "pan", 0.0) or 0.0)
            if abs(pan_val) < 0.02:
                if persp == "room_door_left":
                    pan_val = -0.38
                elif persp == "room_bed_right":
                    pan_val = 0.38
            if abs(pan_val) >= 0.02:
                # Mono-compatible equal-power stereo panning (-1.0 left .. +1.0 right)
                import math
                angle = (max(-1.0, min(1.0, pan_val)) + 1.0) * math.pi / 4.0
                lg = math.cos(angle) * math.sqrt(2.0) / 2.0 + 0.25
                rg = math.sin(angle) * math.sqrt(2.0) / 2.0 + 0.25
                # Normalize so mono sum stays balanced
                norm_k = 1.0 / max(lg, rg)
                lg *= norm_k
                rg *= norm_k
                filters += f",pan=stereo|c0={lg:.4f}*c0+{lg*0.15:.4f}*c1|c1={rg:.4f}*c1+{rg*0.15:.4f}*c0"
            if cl.fade_in_ms:
                filters += f",afade=t=in:d={min(d, cl.fade_in_ms / 1000)}"
            if cl.fade_out_ms:
                t = min(d, cl.fade_out_ms / 1000)
                filters += f",afade=t=out:st={d - t}:d={t}"
            graph.append(filters + f",adelay={cl.start_ms}:all=1,asetpts=N/SR/TB[a{idx}]")
            bus = (
                speech
                if cl.track in ("A1", "A2")
                else music
                if cl.track == "A5"
                else audio
            )
            bus.append(f"[a{idx}]")
        else:
            ww = max(2, round(width * cl.scale / 2) * 2)
            hh = max(2, round(height * cl.scale / 2) * 2)
            tail = fades.get((cl.track, cl.start_ms + cl.duration_ms), 0)
            blend = (
                f",format=yuva420p,fade=t=in:d={min(cl.transition_ms, cl.duration_ms) / 1000}:alpha=1"
                if cl.transition == "crossfade"
                else ""
            )
            hold = f",tpad=stop_mode=clone:stop_duration={tail}" if tail else ""
            eff_filter = effects(cl, ww, hh, fps)
            spd_expr = "1" if animated_mp4 is not None else str(cl.speed)
            is_final_v1 = (cl.track == "V1") and (cl.start_ms + cl.duration_ms >= total - 5)
            # Ensure finite videos / animated clips / final ending-hold V1 never drop out 1 frame early before -t duration
            pad_extra = tail + (0.6 if (is_final_v1 or animated_mp4 is not None or a.kind == "video") else 0.0)
            hold = f",tpad=stop_mode=clone:stop_duration={pad_extra}" if pad_extra > 0 else ""
            trim_d = d + tail + (0.25 if is_final_v1 else 0.0)
            graph.append(
                f"[{idx}:v]setpts=(PTS-STARTPTS)/{spd_expr},fps={fps},scale={ww}:{hh}:force_original_aspect_ratio=increase,crop={ww}:{hh},setsar=1"
                + eff_filter
                + hold
                + f",trim=duration={trim_d}"
                + blend
                + f",setpts=PTS-STARTPTS+{start}/TB[v{idx}]"
            )
            graph.append(
                f"[{video}][v{idx}]overlay=x={round(cl.x * width)}:y={round(cl.y * height)}:eof_action=pass:repeatlast=0[new{idx}]"
            )
            video = f"new{idx}"
        idx += 1

    def mix(labels, label):
        graph.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_dur={duration},asetpts=N/SR/TB[{label}]"
        )

    if duck and speech and music:
        mix(speech, "speech")
        mix(music, "bed")
        graph += [
            "[speech]asplit=2[side][foreground]",
            "[bed][side]sidechaincompress=threshold=0.03:ratio=6[quietbed]",
        ]
        audio += ["[quietbed]", "[foreground]"]
    else:
        audio += speech + music
    if audio:
        mix(audio, "mixed")
    else:
        graph.append(f"anullsrc=r=48000:cl=stereo:d={duration}[mixed]")
    graph.append(
        "[mixed]"
        + ("loudnorm=I=-16:TP=-1.5:LRA=11," if norm else "")
        + f"atrim=duration={duration},aresample=48000,astats=metadata=1:reset=0,ametadata=mode=print:key=lavfi.astats.Overall.Peak_level:file=levels.txt[sound]"
    )
    if not audio_only:
        if any(cl.track == "V4" for cl in clips):
            atomic(tmp / "captions.srt", subtitles(clips).encode())
            atomic(
                tmp / "captions.ass", styled_subtitles(clips, width, height).encode()
            )
            graph.append(f"[{video}]ass=filename=captions.ass[captioned]")
            video = "captioned"
        args += [
            "-filter_complex",
            ";".join(graph),
            "-map",
            f"[{video}]",
            "-map",
            "[sound]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "3",
            "-crf",
            str(setting.crf),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
        ]
    else:
        args += [
            "-filter_complex",
            ";".join(graph),
            "-map",
            "[sound]",
            "-c:a",
            "pcm_s16le",
        ]
    args += [
        "-t",
        str(duration),
        "-progress",
        "pipe:1",
        str(tmp / ("mix.wav" if audio_only else "render.mp4")),
    ]
    return args, total


def _app_git_revision():
    import hashlib
    import subprocess
    from .storage import APP

    try:
        proc = subprocess.run(
            ["git", "-C", str(APP), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        rev = proc.stdout.strip() if proc.returncode == 0 else ""
        if not rev:
            return ""
        status = subprocess.run(
            ["git", "-C", str(APP), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if status.returncode == 0 and status.stdout.strip():
            diff = subprocess.run(
                ["git", "-C", str(APP), "diff", "--stat", "HEAD"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            digest = hashlib.sha256(
                (status.stdout + "\n" + (diff.stdout or "")).encode("utf-8")
            ).hexdigest()[:8]
            return f"{rev}-dirty-{digest}"
        return rev
    except Exception:
        return ""


def build_output_bundle_manifest(
    w,
    p,
    c,
    cid,
    bundle,
    *,
    chapter_ids=None,
    input_git_commit="",
    input_git_branch="",
    release_approved=False,
    kd_export=None,
    kd_validation=None,
    mp4_duration_ms=0,
    wav_duration_ms=0,
    write_manifest=True,
):
    deliverables = {}
    all_present = True
    for key in ("wav", "srt", "mp4", "kdenlive"):
        rel = bundle[key]
        fp = w.path(rel)
        exists = fp.is_file()
        size = fp.stat().st_size if exists else 0
        sha = filehash(fp) if exists else ""
        if not exists or (key != "srt" and size == 0):
            all_present = False
        row = {"path": rel, "exists": exists, "size_bytes": size, "sha256": sha}
        if key == "mp4":
            row["duration_ms"] = mp4_duration_ms
        elif key == "wav":
            row["duration_ms"] = wav_duration_ms
        deliverables[key] = row

    # Record sequence-bound Kdenlive native subtitle ASS sidecar if emitted alongside .kdenlive
    sidecars = {}
    ass_rel = (kd_export or {}).get("subtitle_track", "")
    if not (ass_rel and ass_rel.endswith(".ass")):
        raw_ass = (kd_export or {}).get("native_subtitle_ass", "")
        if raw_ass:
            try:
                ass_rel = Path(raw_ass).resolve().relative_to(w.root.resolve()).as_posix()
            except ValueError:
                ass_rel = ""
    if ass_rel and ass_rel.endswith(".ass") and w.path(ass_rel).is_file():
        ass_fp = w.path(ass_rel)
        sidecars["kdenlive_subtitle_ass"] = {
            "path": ass_rel,
            "exists": True,
            "size_bytes": ass_fp.stat().st_size,
            "sha256": filehash(ass_fp),
            "cues": int((kd_export or {}).get("native_subtitle_cues", 0)),
        }

    # Strict non-zero duration consistency (never treat 0ms as consistent!)
    has_durs = bool(mp4_duration_ms and mp4_duration_ms > 0 and wav_duration_ms and wav_duration_ms > 0)
    dur_diff = abs(int(mp4_duration_ms) - int(wav_duration_ms)) if has_durs else -1
    dur_ok = has_durs and (dur_diff <= 350)
    kd_ok = bool(kd_validation and kd_validation.get("valid"))
    valid = bool(all_present and dur_ok and kd_ok)
    cids = list(chapter_ids or [cid])
    input_fps = freshness.bundle_input_fingerprints(c, cids, root=w.root)

    # Normalize kdenlive_summary paths to published output/ relative paths (never leak stage/ or absolute paths)
    normalized_kd = dict(kd_export or {})
    if normalized_kd:
        normalized_kd["path"] = bundle["kdenlive"]
        if "kdenlive_subtitle_ass" in sidecars:
            normalized_kd["subtitle_track"] = sidecars["kdenlive_subtitle_ass"]["path"]
            normalized_kd["native_subtitle_ass"] = sidecars["kdenlive_subtitle_ass"]["path"]
        elif normalized_kd.get("native_subtitle_ass"):
            normalized_kd["native_subtitle_ass"] = ass_rel

    normalized_val = dict(kd_validation or {})
    if normalized_val.get("path") and deliverables.get("kdenlive", {}).get("path"):
        normalized_val["path"] = deliverables["kdenlive"]["path"]
    manifest = {
        "schema_version": 2,
        "project_id": p.id,
        "title": p.title,
        "chapter_id": cid,
        "chapter_ids": cids,
        "stem": bundle["stem"],
        "timestamp_label": bundle["timestamp_label"],
        "timestamp_iso": bundle["timestamp_iso"],
        "input_git_commit": input_git_commit,
        "input_git_branch": input_git_branch,
        "app_revision": _app_git_revision(),
        "input_fingerprints": input_fps,
        "scene_timings": freshness.scene_timings(c,cids),
        "style_id": c.metadata.style_id,
        "animation_profile": c.metadata.animation_profile.model_dump(),
        "render_settings": c.render.model_dump(),
        "deliverables": deliverables,
        "deliverable_provenance": {
            key: {
                "input_git_commit": input_git_commit,
                "sha256": row["sha256"],
                "rendered_at": bundle["timestamp_iso"],
            }
            for key, row in deliverables.items()
        },
        "draft_placeholders": assigned_placeholders(c, cids),
        "release_status": "released" if release_approved and not assigned_placeholders(c, cids) else "candidate",
        "sidecars": sidecars,
        "duration_diff_ms": dur_diff,
        "duration_consistent": dur_ok,
        "baked_effects": normalized_kd.get("baked_effects", []),
        "kdenlive_summary": normalized_kd,
        "kdenlive_validation": normalized_val,
        "valid": valid,
    }
    if write_manifest:
        atomic(w.path(bundle["manifest"]), encode(manifest))
    return manifest


def output_bundle_status(w, c=None, *, asset_states=None):
    """Inspect the current 4-file output bundle separating Integrity, Freshness, and QA Approvals."""
    from .storage import read_json

    manifest_path = w.path("output/bundle-manifest.json")
    if not manifest_path.is_file():
        return {
            "exists": False,
            "valid": False,
            "integrity": "MISSING",
            "freshness": "UNKNOWN",
            "freshness_reasons": [],
            "externally_modified_files": [],
            "qa_approvals": [],
            "stem": "",
            "timestamp_label": "",
            "deliverables": {
                k: {"path": "", "exists": False, "size_bytes": 0, "sha256": ""}
                for k in ("wav", "srt", "mp4", "kdenlive")
            },
            "errors": ["Chưa có bộ 4 sản phẩm đầu ra trong output/."],
        }
    try:
        data = read_json(manifest_path)
        if not isinstance(data, dict) or not isinstance(data.get("deliverables"), dict):
            raise ValueError()
        return _inspect_output(w, c, asset_states, data)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, StudioError):
        return dict(exists=True, valid=False, integrity="INVALID", freshness="UNKNOWN", qa_approvals=[],
                    deliverables={}, sidecars={}, externally_modified_files=[], changed_dependencies=[],
                    freshness_reasons=[], errors=["Không đọc được thông tin bản xuất."])


def _inspect_output(w, c, asset_states, data):
    errors = []
    missing_any = False
    modified_files = []
    deliverables = data.get("deliverables", {})
    for key in ("wav", "srt", "mp4", "kdenlive"):
        row = dict(deliverables.get(key, {}))
        rel = row.get("path", "")
        if not rel or not w.path(rel).is_file():
            row["exists"] = False
            missing_any = True
            errors.append(f"Thiếu tệp đầu ra {key.upper()}: {rel or '(trống)'}")
        else:
            fp = w.path(rel)
            row["exists"] = True
            row["size_bytes"] = fp.stat().st_size
            actual_sha = filehash(fp)
            if row.get("sha256") and actual_sha != row["sha256"]:
                row["modified_after_export"] = True
                modified_files.append(rel)
                errors.append(f"Tệp {key.upper()} đã bị thay đổi bên ngoài sau khi xuất.")
        deliverables[key] = row

    for sc_key, sc_row in (data.get("sidecars") or {}).items():
        sc_rel = sc_row.get("path", "")
        if sc_rel and w.path(sc_rel).is_file():
            if sc_row.get("sha256") and filehash(w.path(sc_rel)) != sc_row["sha256"]:
                modified_files.append(sc_rel)
                errors.append(f"Tệp phụ trợ {sc_key} đã bị chỉnh sửa bên ngoài.")
        elif sc_rel:
            missing_any = True
            errors.append(f"Thiếu tệp phụ trợ {sc_key}: {sc_rel}")

    kd_rel = (deliverables.get("kdenlive") or {}).get("path", "")
    kd_live = (
        kdenlive.validate_project(w.path(kd_rel), run_melt=False)
        if kd_rel and w.path(kd_rel).is_file()
        else {"valid": False, "errors": ["Thiếu tệp dự án Kdenlive."]}
    )
    kd_saved = data.get("kdenlive_validation") or {}
    kd_ok = bool(kd_live.get("valid")) and bool(kd_saved.get("valid", True))
    if not kd_live.get("valid"):
        errors.extend(kd_live.get("errors") or ["Dự án Kdenlive thiếu tài nguyên tham chiếu."])
    elif not kd_saved.get("valid", True):
        errors.append("Dự án Kdenlive chưa vượt qua kiểm tra hợp lệ.")

    mp4_dur = int((deliverables.get("mp4") or {}).get("duration_ms") or 0)
    wav_dur = int((deliverables.get("wav") or {}).get("duration_ms") or 0)
    dur_ok = bool(data.get("duration_consistent")) and mp4_dur > 0 and wav_dur > 0
    if not dur_ok:
        errors.append("Thời lượng MP4 và WAV chưa đồng bộ hoặc chưa được đo hợp lệ.")

    if missing_any:
        integrity = "MISSING"
    elif modified_files:
        integrity = "MODIFIED"
    elif not kd_ok or not dur_ok:
        integrity = "INVALID"
    else:
        integrity = "VALID"

    # Evaluate freshness & QA approvals independently of integrity!
    freshness_eval = {"freshness": "UNKNOWN", "reasons": [], "changed_dependencies": []}
    qa_eval = []
    try:
        content = c if c is not None else w.load()[1]
        freshness_eval = freshness.evaluate_bundle_freshness(
            w, content, data, asset_states=asset_states
        )
        qa_eval = freshness.evaluate_qa_approvals(
            w, content, asset_states=asset_states
        )
    except Exception:
        pass

    return {
        **data,
        "exists": True,
        "integrity": integrity,
        "freshness": freshness_eval["freshness"],
        "freshness_reasons": freshness_eval["reasons"],
        "changed_dependencies": freshness_eval["changed_dependencies"],
        "externally_modified_files": modified_files,
        "qa_approvals": qa_eval,
        "deliverables": deliverables,
        "kdenlive_validation": {
            **kd_saved,
            "valid": kd_ok,
            "missing_media": kd_live.get("missing_media", []),
            "subtitle_cue_count": kd_live.get("subtitle_cue_count", kd_saved.get("subtitle_cue_count", 0)),
            "errors": list(dict.fromkeys((kd_saved.get("errors") or []) + (kd_live.get("errors") or []))),
        },
        "valid": integrity == "VALID",
        "errors": errors,
    }


def export_kdenlive(w, p, c, cid, req=None, out_relpath=None, subtitle_relpath=None):
    """Export a standalone editable `.kdenlive` project (resolving animated shots & native ASS subtitles)."""
    scope = dict(req or {"chapter_id": cid})
    scope.setdefault("chapter_id", cid)
    dt = naming.now_vn()
    with w.mutex, w.lock():
        if out_relpath:
            kd_path = w.path(out_relpath)
            srt_rel = subtitle_relpath
        else:
            stem_info = naming.bundle_filenames(p.title, dt=dt, output_dir=w.path("output"))
            kd_path = w.path(stem_info["kdenlive"])
            srt_rel = subtitle_relpath or stem_info["srt"]
        clips, _, _, _ = collect(c, scope)
        # Resolve any animated shot compositions so standalone Kdenlive matches final render!
        animated_map = {}
        ch = c.chapters[cid]
        shots_by_id = {sh.id: sh for sh in ch.storyboard}
        lines_by_id = {ln.id: ln for seg in ch.segments for ln in seg.lines}
        assets_by_id = {a.id: a for a in c.assets}
        for cl in clips:
            if cl.track == "V1" and cl.shot_id in shots_by_id:
                anim_mp4 = _resolve_animated_shot_video(
                    w, c, cl, shots_by_id[cl.shot_id], clips, assets_by_id, lines_by_id,
                    c.render.width, c.render.height, c.render.fps, c.render.crf,
                )
                if anim_mp4 is not None:
                    animated_map[cl.id] = anim_mp4
        has_sub_cues = any(cl.track == "V4" and cl.text for cl in clips)
        if not subtitle_relpath and has_sub_cues:
            srt_path = w.path(srt_rel) if srt_rel else kd_path.with_suffix(".srt")
            atomic(srt_path, subtitles(clips).encode("utf-8"))
            subtitle_relpath = srt_path.relative_to(w.root).as_posix()
        elif not subtitle_relpath:
            subtitle_relpath = None
        info = kdenlive.export_project(
            w,
            p,
            c,
            scope,
            kd_path,
            subtitle_relpath=subtitle_relpath,
            animated_shot_map=animated_map or None,
            dt=dt,
        )
    validation = kdenlive.validate_project(kd_path)
    return {**info, "validation": validation}


def _mix_dependencies(c, chapter_ids, fingerprints, clips):
    sources = {"asset:" + clip.asset_id for clip in clips if clip.track.startswith("A") and clip.asset_id}
    deps = {k: v for k, v in fingerprints.items() if k in sources or k.startswith(("audio-mix:", "line:", "voice:"))}
    for cid in chapter_ids:
        deps[f"audio-mix-duration:{cid}"] = freshness.audio_mix_duration(c.chapters[cid].timeline)
    return deps


def render(job, req):
    w = job.w
    mix = req.get("mix", False)
    preview = req.get("preview", False)
    is_final_bundle = (not mix) and (not preview) and (not req.get("shot_id")) and (not req.get("segment_id"))
    chapter_ids = list(req.get("chapter_ids") or [req["chapter_id"]])

    # Capture ONE consistent snapshot + pre-render Git input commit BEFORE rendering!
    input_git_commit = ""
    input_git_branch = ""
    if is_final_bundle:
        git_service.preflight(w.root, allow_uninitialized=True)
    with w.mutex, w.lock():
        p, c, rev = w.load()
        if req.get("expected_revision") is not None and req["expected_revision"] != rev:
            raise Conflict("Bản đang sửa đã thay đổi trước khi kết xuất.")
        if is_final_bundle:
            # Protect externally edited Kdenlive / output deliverables before overwriting!
            prev_status = output_bundle_status(w, c)
            ext_mods = prev_status.get("externally_modified_files") or []
            if ext_mods:
                if git_service.is_repo(w.root):
                    w.checkpoint("checkpoint", "bao toan ban chinh sua ben ngoai trong output")
                if not req.get("force_replace_external"):
                    raise StudioError(
                        "Tệp đầu ra đã được chỉnh sửa bên ngoài ("
                        + ", ".join(ext_mods[:3])
                        + "). Đã lưu bản chỉnh sửa vào Git; hãy xác nhận thay thế (force_replace_external) trước khi xuất bộ mới."
                    )
            git_service.flush_edit_session(w.root, "render")
    if is_final_bundle and git_service.is_repo(w.root):
        st_before = git_service.status(w.root)
        if not st_before["clean"]:
            w.checkpoint("editing", f"chot du lieu truoc khi ket xuat {naming.slugify_vn(p.title, max_len=36)}")
            st_before = git_service.status(w.root)
        input_git_commit = st_before["commit"]
        input_git_branch = st_before["branch"]

    tmp = w.path(".studio/cache/" + uid())
    tmp.mkdir(parents=True)
    publication = ExitStack()
    try:
        animated_map = {}
        args, total = compile_render(w, c, req, tmp, animated_out=animated_map)

        def progress(line):
            if line.startswith("out_time_us=") and line[12:].isdigit():
                job.update("Đang kết xuất", int(line[12:]) / 10 / total)

        if job.process(args, cwd=tmp, line=progress, log=True):
            raise StudioError("FFmpeg gặp lỗi. Xem nhật ký của tác vụ.")
        job.check()

        export_dt = naming.now_vn()
        collected_clips = collect(c, req)[0]
        srt_bytes = (
            (tmp / "captions.srt").read_bytes()
            if (tmp / "captions.srt").exists()
            else subtitles(collected_clips).encode("utf-8")
        )

        if not is_final_bundle:
            path = tmp / ("mix.wav" if mix else "render.mp4")
            a = register(
                w,
                path,
                "mixes" if mix else "exports",
                ("Bản phối" if mix else "Bản xem thử") + " · " + p.title,
                "ffmpeg",
                chapter_id=req["chapter_id"],
                dt=export_dt,
                parameters={"revision": rev, "settings": c.render.model_dump()},
            )
            measure = tmp / "levels.txt"
            if measure.exists():
                import re
                peaks = re.findall(r"Peak_level=(-?[0-9.]+)", measure.read_text())
                if peaks:
                    a.parameters["peak_db"] = float(peaks[-1])
            if mix:
                scoped = freshness.bundle_input_fingerprints(c, chapter_ids, root=w.root)
                a.deps = _mix_dependencies(c, chapter_ids, scoped, collected_clips)
            else:
                current = freshness.build_fingerprints(c, root=w.root)
                keys = ["timeline:" + k for k in chapter_ids]
                keys += ["asset:" + clip.asset_id for clip in collected_clips if clip.asset_id]
                keys += ["render-settings", "animation-profile"]
                a.deps = {k: current[k] for k in keys if k in current}
            w.mutate(lambda pr, co: co.assets.append(a))
            if (tmp / "captions.srt").exists():
                sub_stem = Path(a.path).stem
                for ext in ("srt", "ass"):
                    atomic(w.path(f"editing/subtitles/{sub_stem}.{ext}"), (tmp / f"captions.{ext}").read_bytes())
                atomic(
                    w.path(f"editing/subtitles/{sub_stem}.json"),
                    encode([cl.model_dump() for cl in collected_clips if cl.track == "V4"]),
                )
            return {"asset_id": a.id, "path": a.path, "duration_ms": a.duration_ms}

        # --- STAGED ATOMIC PUBLICATION FOR FINAL 4-FILE OUTPUT BUNDLE ---
        bundle = naming.bundle_filenames(p.title, dt=export_dt, output_dir=w.path("output"))
        stage_dir = tmp / "stage"
        stage_dir.mkdir(parents=True, exist_ok=True)

        # 1. Produce master WAV inside staging
        job.update("Đang kết xuất âm thanh master WAV", 90)
        tmp_wav = tmp / "master-mix"
        tmp_wav.mkdir(parents=True, exist_ok=True)
        wav_args, _ = compile_render(w, c, {**req, "mix": True}, tmp_wav)
        if job.process(wav_args, cwd=tmp_wav, log=True):
            raise StudioError("FFmpeg gặp lỗi khi kết xuất âm thanh master WAV.")
        job.check()

        staged_mp4 = stage_dir / Path(bundle["mp4"]).name
        staged_wav = stage_dir / Path(bundle["wav"]).name
        staged_srt = stage_dir / Path(bundle["srt"]).name
        staged_kd = stage_dir / Path(bundle["kdenlive"]).name

        shutil.copyfile(tmp / "render.mp4", staged_mp4)
        shutil.copyfile(tmp_wav / "mix.wav", staged_wav)
        atomic(staged_srt, srt_bytes)

        # 2. Pre-validate staged MP4 & WAV durations BEFORE touching output/
        from .media import probe as media_probe

        _, mp4_dur = media_probe(staged_mp4)
        _, wav_dur = media_probe(staged_wav)
        if mp4_dur <= 0 or wav_dur <= 0 or abs(mp4_dur - wav_dur) > 350:
            raise StudioError(
                f"Kiểm tra thời lượng thất bại trong vùng tạm (MP4={mp4_dur}ms, WAV={wav_dur}ms). Bộ đầu ra cũ vẫn được giữ nguyên."
            )

        # 3. Export staged Kdenlive + native editable `.kdenlive{uuid}.ass` with relative paths targeted to output/
        job.update("Đang xuất dự án Kdenlive và kiểm chứng bộ 4 tệp", 95)
        kd_export = kdenlive.export_project(
            w,
            p,
            c,
            req,
            staged_kd,
            subtitle_relpath=bundle["srt"],
            subtitle_source_path=staged_srt,
            final_parent_dir=w.path("output"),
            animated_shot_map=animated_map,
            dt=export_dt,
        )
        staged_ass = Path(kd_export["native_subtitle_ass"]) if kd_export.get("native_subtitle_ass") else None

        # Other edits may proceed throughout encoding. Once checked, hold both locks
        # until the new bundle has been fully published or rollback has finished.
        publication.enter_context(w.mutex)
        publication.enter_context(w.lock())
        if w.load_unlocked()[2] != rev:
            raise Conflict("Bản đang sửa đã thay đổi trong lúc kết xuất.")
        job.check()
        # Capture previous bundle info for rollback & post-publish superseded cleanup
        prev_manifest_path = w.path("output/bundle-manifest.json")
        prev_manifest_bytes = prev_manifest_path.read_bytes() if prev_manifest_path.is_file() else None
        prev_bundle_rels: list[str] = []
        if prev_manifest_bytes is not None:
            from .storage import read_json
            prev_data = read_json(prev_manifest_path)
            for dk in ("wav", "srt", "mp4", "kdenlive"):
                drel = ((prev_data.get("deliverables") or {}).get(dk) or {}).get("path", "")
                if drel:
                    prev_bundle_rels.append(drel)
            for sc in (prev_data.get("sidecars") or {}).values():
                if sc.get("path"):
                    prev_bundle_rels.append(sc["path"])

        # Snapshot workspace documents for clean rollback if publication/validation fails
        from .storage import docs as storage_docs
        prev_docs = storage_docs(*w.load()[:2])

        published_paths: list[Path] = []
        rollback_dir = tmp / "rollback"
        rollback_dir.mkdir(parents=True, exist_ok=True)
        backed_up_prev: list[tuple[Path, Path]] = []

        try:
            # Re-verify external edits right before publication (protects edits made during render!)
            live_bundle_pre_pub = output_bundle_status(w, c)
            if (
                live_bundle_pre_pub.get("externally_modified_files")
                and not req.get("force_replace_external")
            ):
                if git_service.is_repo(w.root):
                    git_service.commit(
                        w.root,
                        "editing: sao luu chinh sua ngoai ung dung truoc khi xuat moi",
                        allow_empty=False,
                    )
                raise StudioError(
                    "Phát hiện tệp đầu ra đã bị chỉnh sửa bên ngoài trong lúc kết xuất ("
                    + ", ".join(live_bundle_pre_pub["externally_modified_files"])
                    + "). Đã tự động lưu checkpoint Git để bảo vệ bản sửa ngoài."
                )

            # Move staged deliverables into output/ atomically via sibling temp + os.replace
            w.path("output").mkdir(parents=True, exist_ok=True)
            pub_pairs = [
                (staged_mp4, w.path(bundle["mp4"])),
                (staged_wav, w.path(bundle["wav"])),
                (staged_srt, w.path(bundle["srt"])),
                (staged_kd, w.path(bundle["kdenlive"])),
            ]
            if staged_ass and staged_ass.is_file():
                pub_pairs.append((staged_ass, w.path("output/" + staged_ass.name)))

            for src_f, dst_f in pub_pairs:
                if dst_f.exists():
                    rb = rollback_dir / dst_f.name
                    shutil.copyfile(dst_f, rb)
                    backed_up_prev.append((rb, dst_f))
                tmp_dst = dst_f.parent / (f".{dst_f.name}.stage.tmp")
                published_paths.append(tmp_dst)
                shutil.copyfile(src_f, tmp_dst)
                os.replace(tmp_dst, dst_f)
                published_paths.append(dst_f)

            # Validate published Kdenlive with real headless MLT (`melt`) from `/`!
            kd_validation = kdenlive.validate_project(w.path(bundle["kdenlive"]))
            bundle_manifest = build_output_bundle_manifest(
                w,
                p,
                c,
                req["chapter_id"],
                bundle,
                chapter_ids=chapter_ids,
                input_git_commit=input_git_commit,
                input_git_branch=input_git_branch,
                release_approved=req.get("release_approved", False),
                kd_export=kd_export,
                kd_validation=kd_validation,
                mp4_duration_ms=mp4_dur,
                wav_duration_ms=wav_dur,
                write_manifest=False,
            )
            if not bundle_manifest["valid"]:
                raise StudioError(
                    "Bộ 4 sản phẩm đầu ra chưa hợp lệ: "
                    + "; ".join(kd_validation.get("errors") or ["Kiểm tra lại thời lượng và tệp đầu ra."])
                )

            # Register new MP4 & WAV assets with deterministic dependency fingerprints
            input_fps = bundle_manifest["input_fingerprints"]
            bundle_parameters = {
                "revision": rev,
                "bundle_stem": bundle["stem"],
                "input_git_commit": input_git_commit,
                "technical_valid": True,
                "artistic_approval": "approved" if req.get("artistic_approved") else "pending",
                "release_status": bundle_manifest["release_status"],
                "lifecycle_status": "approved" if req.get("artistic_approved") else "candidate",
            }
            wav_asset = register(
                w,
                w.path(bundle["wav"]),
                "mixes",
                f"Âm thanh master · {p.title}",
                "ffmpeg",
                chapter_id=req["chapter_id"],
                rel_path=bundle["wav"],
                parameters=bundle_parameters,
            )
            wav_asset.deps = _mix_dependencies(c, chapter_ids, input_fps, collected_clips)

            a = register(
                w,
                w.path(bundle["mp4"]),
                "exports",
                f"Bản kết xuất · {p.title}",
                "ffmpeg",
                chapter_id=req["chapter_id"],
                rel_path=bundle["mp4"],
                dt=export_dt,
                parameters={**bundle_parameters, "settings": c.render.model_dump()},
            )
            measure = tmp / "levels.txt"
            if measure.exists():
                import re
                peaks = re.findall(r"Peak_level=(-?[0-9.]+)", measure.read_text())
                if peaks:
                    a.parameters["peak_db"] = float(peaks[-1])
            a.deps = dict(input_fps)

            def attach_outputs(proj, cont):
                # Mark superseded previous bundle assets cleanly without changing their hashes
                for old_a in cont.assets:
                    if old_a.path in prev_bundle_rels and old_a.path not in (bundle["mp4"], bundle["wav"]):
                        old_a.parameters["lifecycle_status"] = "superseded"
                        old_a.parameters["superseded_by"] = a.id if old_a.category == "exports" else wav_asset.id
                cont.assets.append(wav_asset)
                cont.assets.append(a)

            w.mutate(attach_outputs)

            # Write semantic working subtitles into editing/subtitles/{stem}.{srt,ass,json}
            if (tmp / "captions.srt").exists():
                for ext in ("srt", "ass"):
                    atomic(
                        w.path(f"editing/subtitles/{bundle['stem']}.{ext}"),
                        (tmp / f"captions.{ext}").read_bytes(),
                    )
                atomic(
                    w.path(f"editing/subtitles/{bundle['stem']}.json"),
                    encode([cl.model_dump() for cl in collected_clips if cl.track == "V4"]),
                )

            # Publish final manifest atomically
            if req.get("run_id"):
                bundle_manifest["run_id"] = req["run_id"]
            atomic(w.path(bundle["manifest"]), encode(bundle_manifest))

            # Remove superseded previous bundle deliverables from output/ ONLY when preserved in Git!
            new_bundle_set = {
                bundle["wav"],
                bundle["srt"],
                bundle["mp4"],
                bundle["kdenlive"],
                *([("output/" + staged_ass.name)] if staged_ass else []),
            }
            for old_rel in prev_bundle_rels:
                if old_rel in new_bundle_set or not old_rel.startswith("output/"):
                    continue
                old_fp = w.path(old_rel)
                if old_fp.is_file() and git_service.is_repo(w.root) and git_service.file_in_history(w.root, old_rel):
                    rb = rollback_dir / ("sup_" + old_fp.name)
                    shutil.copyfile(old_fp, rb)
                    backed_up_prev.append((rb, old_fp))
                    old_fp.unlink()

            w.checkpoint("release", f"xuat bo 4 san pham {bundle['stem']}")
        except Exception:
            # Atomic rollback: remove partially published new files, restore previous bundle & manifest & docs!
            for pf in published_paths:
                pf.unlink(missing_ok=True)
            for rb, orig_dst in backed_up_prev:
                if rb.is_file():
                    shutil.copyfile(rb, orig_dst)
            if prev_manifest_bytes is not None:
                atomic(prev_manifest_path, prev_manifest_bytes)
            else:
                prev_manifest_path.unlink(missing_ok=True)
            w.commit(prev_docs, snapshot=False)
            raise

        return {"asset_id": a.id, "path": a.path, "duration_ms": a.duration_ms, "bundle": bundle_manifest}
    finally:
        publication.close()
        shutil.rmtree(tmp, ignore_errors=True)


def export_otio(w, c, cid):
    import opentimelineio as otio

    p = w.load()[0]
    tl = c.chapters[cid].timeline
    t = otio.schema.Timeline(name=cid)
    rt = lambda ms: otio.opentime.RationalTime(ms, 1000)
    rng = lambda start, duration: otio.opentime.TimeRange(rt(start), rt(duration))
    warnings = [
        "Hiệu ứng, phụ đề, âm lượng, tốc độ và lớp phủ được lưu trong metadata. Trình dựng ngoài có thể cần thiết lập lại."
    ]
    assets = {a.id: a for a in c.assets}
    for track_id in ("A5", "A4", "A3", "A2", "A1", "V1", "V2", "V3", "V4"):
        lanes = []
        for cl in sorted(
            (x for x in tl.clips if x.track == track_id), key=lambda x: x.start_ms
        ):
            lane = next((l for l in lanes if l[0] <= cl.start_ms), None)
            if lane is None:
                track = otio.schema.Track(
                    name=track_id, kind="Audio" if track_id[0] == "A" else "Video"
                )
                t.tracks.append(track)
                lane = [0, track]
                lanes.append(lane)
            if cl.start_ms > lane[0]:
                lane[1].append(
                    otio.schema.Gap(source_range=rng(0, cl.start_ms - lane[0]))
                )
            a = assets.get(cl.asset_id)
            ref = (
                otio.schema.ExternalReference(target_url="../../" + a.path)
                if a
                else otio.schema.MissingReference()
            )
            clip = otio.schema.Clip(
                name=a.title if a else cl.text,
                media_reference=ref,
                source_range=rng(cl.source_in_ms, cl.duration_ms),
            )
            clip.enabled = cl.enabled and cl.track not in tl.muted
            clip.metadata["studio"] = cl.model_dump()
            lane[1].append(clip)
            lane[0] = cl.start_ms + cl.duration_ms
    t.metadata["studio_warnings"] = warnings
    export_dir = w.path("editing/exports")
    export_dir.mkdir(parents=True, exist_ok=True)
    fname = naming.semantic_filename(p.title, ".otio", directory=export_dir, max_stem_len=56)
    path = "editing/exports/" + fname
    atomic(
        w.path(path),
        otio.adapters.write_to_string(t, adapter_name="otio_json").encode(),
    )
    return {"path": path, "warnings": warnings}
