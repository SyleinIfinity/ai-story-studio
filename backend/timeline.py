import shutil
from . import captions

from .media import (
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
from .models import CameraKeyframe, Clip, Shot, Timeline, uid
from .storage import StudioError, atomic, encode, fingerprint


def shot_boundaries(shots, segment, speech, start, end):
    """Interpolate only unanchored cuts between their nearest known boundaries."""
    boundaries = {0: start, len(shots): end}
    for i, shot in enumerate(shots):
        beat = next((b for b in segment.beats if b.id == shot.beat_id), None)
        line_id = shot.line_id or (beat.line_ids[0] if beat else "")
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
        for a in c.assets
        if a.chapter_id == cid and a.line_id and a.kind == "audio"
    }
    all_lines = [l for segment in ch.segments for l in segment.lines]
    following = {a.id: b for a, b in zip(all_lines, all_lines[1:])}
    for s in ch.segments:
        offsets[s.id] = pos
        start = pos
        images = [
            a
            for a in c.assets
            if a.chapter_id == cid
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
            cl.duration_ms = max(1, round((a.duration_ms - cl.source_in_ms) / cl.speed))
            if a.source == "vieneu":
                if not prev or prev.asset_id != a.id or not cl.source_in_ms:
                    cl.source_in_ms = max(0, a.parameters.get("leading_ms", 0) - 100)
                if not prev or prev.asset_id != a.id:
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
            basis = fingerprint([a.id, line.text, cl.source_in_ms, cl.speed, alignment])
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
                for i, (start_ms, length, phrase, method, uncertain) in enumerate(
                    captions.cues(
                        line.text, alignment, cl, a.duration_ms, line.pause_ms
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
        if pos == start:
            pos += s.estimated_ms
        if audio_only:
            continue
        shotlist = [
            sh.model_copy(deep=True) for sh in ch.storyboard if sh.segment_id == s.id
        ]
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
        cuts = shot_boundaries(shotlist, s, speech, start, pos)
        last = start
        for idx, shot in enumerate(shotlist):
            if not shot.asset_id and legacy_single and images:
                shot.asset_id = images[-1].id
            if not shot.asset_id:
                raise StudioError("Thiếu hình minh họa cho " + s.title + ".")
            last = cuts[idx]
            duration = cuts[idx + 1] - last
            shot.duration_ms = duration
            shots.append(shot)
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
            if shot.method == "video" and (not source or source.kind != "video"):
                raise StudioError(
                    "Cảnh chuyển động AI cần tệp video. Hãy nhập clip hoặc chọn ảnh minh họa."
                )
            cl.effect = shot.effect if shot.method == "motion" else "none"
            clips.append(cl)
            last += duration
    clips.extend(
        x
        for x in old.clips
        if not x.line_id and (x.track != "V1" or (not audio_only and not x.shot_id))
    )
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
    assets = {a.id: a for a in c.assets}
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
    if not any(cl.track == "V4" for cl in ch.timeline.clips):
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
        end = max(x.start_ms + x.duration_ms for x in clips)
        if not req.get("segment_id") and not req.get("shot_id") and getattr(tl, "ending_hold_ms", 0):
            end += int(tl.ending_hold_ms)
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
    font = max(12, round(height * 0.048))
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
            f"Style: {name},DejaVu Sans,{font},&H00FFFFFF,&H00FFFFFF,&H000F1415,&H00000000,0,0,0,0,100,100,0,0,1,{max(1, round(font / 18))},0,{alignment},{round(width * 0.06)},{round(width * 0.06)},{round(height * 0.06)},1"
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


def compile_render(w, c, req, tmp):
    clips, total, norm, duck = collect(c, req)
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
    assets = {a.id: a for a in c.assets}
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
        if a.kind == "image":
            args += ["-loop", "1", "-framerate", str(fps)]
        else:
            if cl.loop:
                args += ["-stream_loop", "-1"]
            args += [
                "-ss",
                str(cl.source_in_ms / 1000),
                "-f",
                FORMATS[path.suffix.lower()],
            ]
        args += [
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
            graph.append(filters + f",adelay={cl.start_ms}:all=1[a{idx}]")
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
            graph.append(
                f"[{idx}:v]setpts=(PTS-STARTPTS)/{cl.speed},fps={fps},scale={ww}:{hh}:force_original_aspect_ratio=increase,crop={ww}:{hh},setsar=1"
                + effects(cl, ww, hh, fps)
                + f",trim=duration={d}"
                + blend
                + hold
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
            + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_dur={duration}[{label}]"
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


def render(job, req):
    w = job.w
    p, c, rev = w.load()
    tmp = w.path(".studio/cache/" + uid())
    tmp.mkdir(parents=True)
    try:
        args, total = compile_render(w, c, req, tmp)

        def progress(line):
            if line.startswith("out_time_us=") and line[12:].isdigit():
                job.update("Đang kết xuất", int(line[12:]) / 10 / total)

        if job.process(args, cwd=tmp, line=progress, log=True):
            raise StudioError("FFmpeg gặp lỗi. Xem nhật ký của tác vụ.")
        job.check()
        mix = req.get("mix", False)
        path = tmp / ("mix.wav" if mix else "render.mp4")
        a = register(
            w,
            path,
            "mixes" if mix else "exports",
            (
                "Bản phối"
                if mix
                else ("Bản xem thử" if req.get("preview") else "Bản kết xuất")
            )
            + " · "
            + p.title,
            "ffmpeg",
            chapter_id=req["chapter_id"],
            parameters={"revision": rev, "settings": c.render.model_dump()},
        )
        measure = tmp / "levels.txt"
        if measure.exists():
            import re

            peaks = re.findall(r"Peak_level=(-?[0-9.]+)", measure.read_text())
            if peaks:
                a.parameters["peak_db"] = float(peaks[-1])
        current = dependencies(c)
        keys = [
            "timeline:" + k for k in (req.get("chapter_ids") or [req["chapter_id"]])
        ]
        keys += [
            "asset:" + clip.asset_id for clip in collect(c, req)[0] if clip.asset_id
        ]
        if not mix:
            keys += ["render-settings"]
        a.deps = {k: current[k] for k in keys if k in current}
        w.mutate(lambda p, c: c.assets.append(a))
        if (tmp / "captions.srt").exists():
            for ext in ("srt", "ass"):
                atomic(
                    w.path(f"editing/subtitles/{a.id}.{ext}"),
                    (tmp / f"captions.{ext}").read_bytes(),
                )
            atomic(
                w.path(f"editing/subtitles/{a.id}.json"),
                encode(
                    [cl.model_dump() for cl in collect(c, req)[0] if cl.track == "V4"]
                ),
            )
        return {"asset_id": a.id, "path": a.path, "duration_ms": a.duration_ms}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def export_otio(w, c, cid):
    import opentimelineio as otio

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
    path = "editing/exports/" + cid + "-" + uid()[:8] + ".otio"
    atomic(
        w.path(path),
        otio.adapters.write_to_string(t, adapter_name="otio_json").encode(),
    )
    return {"path": path, "warnings": warnings}
