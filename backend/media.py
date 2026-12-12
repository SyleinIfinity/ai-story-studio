import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from . import free_tts, naming, vieneu, voice_direction

from PIL import Image

from .models import Asset, Voice, VoiceDirection, uid
from .storage import APP, StudioError, Waiting, fingerprint

TRACKS = {
    "narration": "A1",
    "dialogue": "A2",
    "ambience": "A3",
    "sound-effects": "A4",
    "music": "A5",
    "overlays": "V2",
    "effects": "V3",
}
FORMATS = {
    ".wav": "wav",
    ".mp3": "mp3",
    ".flac": "flac",
    ".ogg": "ogg",
    ".m4a": "mov",
    ".mp4": "mov",
    ".mov": "mov",
    ".mkv": "matroska",
    ".aac": "aac",
}


def binary(name):
    path = shutil.which(name)
    if not path:
        package = (
            "FFmpeg"
            if name in ("ffmpeg", "ffprobe")
            else {"codex": "Codex CLI", "agy": "Antigravity CLI"}.get(name, name)
        )
        raise StudioError(f"Không tìm thấy {name}. Hãy cài {package} và thử lại.")
    return path


def probe(path):
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        with Image.open(path) as im:
            im.verify()
        return "image", 0
    fmt = FORMATS.get(path.suffix.lower())
    if not fmt:
        raise StudioError("Định dạng tài nguyên chưa được hỗ trợ.")
    r = subprocess.run(
        [
            binary("ffprobe"),
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            fmt,
            "-show_entries",
            "stream=codec_type:format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        timeout=30,
    )
    if r.returncode:
        raise StudioError("FFprobe không đọc được tệp đa phương tiện.")
    d = json.loads(r.stdout)
    kinds = [s["codec_type"] for s in d["streams"]]
    if not set(kinds) & {"audio", "video"}:
        raise StudioError("Tệp không có luồng âm thanh hoặc hình ảnh.")
    return ("video" if "video" in kinds else "audio"), max(
        1, round(float(d["format"]["duration"]) * 1000)
    )


def filehash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def register(w, file, category, title, source, license="", existing=(), created_paths=None, **kwargs):
    kind, duration = probe(file)
    if (
        category
        in ("narration", "dialogue", "music", "ambience", "sound-effects", "mixes")
        and kind != "audio"
    ):
        raise StudioError("Hãy chọn tệp âm thanh cho rãnh này.")
    if (
        category
        in (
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
            "compositions",
        )
        and kind == "audio"
    ):
        raise StudioError("Hãy chọn ảnh hoặc video.")
    ident = uid()
    rel_override = kwargs.pop("rel_path", "")
    name_prefix = kwargs.pop("name_prefix", "")
    name_take = kwargs.pop("take", None)
    name_dt = kwargs.pop("dt", None)
    name_context = {k: kwargs.pop(k, "") for k in ("project_title", "char_slug", "scene_slug")}
    if kind == "image":
        with Image.open(file) as im:
            kwargs.setdefault("parameters", {}).update(
                width=im.width, height=im.height, format=im.format
            )
    checksum = filehash(file)
    reuse = next(
        (
            a
            for a in existing
            if a.sha256 == checksum
            and a.category == category
            and w.asset_path(a).is_file()
            and filehash(w.asset_path(a)) == checksum
        ),
        None,
    )
    if reuse:
        rel = reuse.path
    else:
        with w.mutex, w.lock():
            rel = rel_override
            if not rel_override:
                rel = naming.canonical_asset_relpath(
                    category,
                    kind,
                    title or Path(file).stem,
                    file.suffix.lower(),
                    dt=name_dt,
                    workspace_root=w.root,
                    existing_paths=(a.path for a in existing),
                    prefix=name_prefix,
                    take=name_take,
                    **name_context,
                )
            dest = w.path(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if Path(file).resolve() != dest.resolve():
                if dest.exists() and filehash(dest) != checksum:
                    raise StudioError("Đường dẫn tài nguyên đã có nội dung khác.")
                if not dest.exists():
                    if created_paths is not None:
                        created_paths.add(dest)
                    shutil.copyfile(file, dest)
    return Asset(
        id=ident,
        title=title,
        path=rel,
        category=category,
        kind=kind,
        duration_ms=duration,
        sha256=checksum,
        source=source,
        license=license,
        **kwargs,
    )


STYLE_NEGATIVE_VERSION = "2"
STYLE_NEGATIVES = (
    "no photorealism, no semi-realistic painterly oil rendering, no 3D CGI, "
    "no chibi, no embedded text/captions/watermarks"
)

STYLE_PRESET_GUIDANCE: dict[str, tuple[str, str]] = {
    "illustrated_2d": (
        "Mature hand-drawn 2D illustration, clean outlines, controlled cel shading, coherent character design.",
        STYLE_NEGATIVES,
    ),
    "cinematic_realistic": (
        "Cinematic film still, natural volumetric lighting, realistic textures and depth of field, movie-grade color grading.",
        "no cartoon outlines, no chibi, no embedded watermarks or random gibberish text",
    ),
    "anime": (
        "High-craft modern anime key visual, crisp lineart, atmospheric lighting, expressive framing.",
        "no photorealistic stock photos, no 3D plastic CGI, no watermarks or unrequested text",
    ),
    "editorial_infographic": (
        "Clean editorial visual diagram, crisp layout, legible high-contrast visual hierarchy, uncluttered modern design.",
        "no cluttered clip-art, no watermarks, no illegible distorted text",
    ),
    "minimal_motion": (
        "Minimalist modern editorial composition, clean geometric lighting, calm negative space, cohesive color palette.",
        "no visual clutter, no watermarks, no unrequested captions",
    ),
}


def style_negatives_for(metadata) -> str:
    """Return style-appropriate negative constraints instead of forcing 2D cel bans globally."""
    style_id = (getattr(metadata, "style_id", "") or "").strip().lower()
    preset = (getattr(metadata, "visual_style_preset", "") or "auto").strip().lower()
    if preset == "illustrated_2d" or "cel" in style_id or style_id.startswith(("mature-2d", "2d-")):
        return STYLE_NEGATIVES
    if preset in STYLE_PRESET_GUIDANCE:
        return STYLE_PRESET_GUIDANCE[preset][1]
    return "no watermarks, no distorted faces, no unrequested random text"


def visual_style_prompt(c, chapter, prompt):
    m = c.metadata
    preset = getattr(m, "visual_style_preset", "auto") or "auto"
    preset_positive = STYLE_PRESET_GUIDANCE.get(preset, ("", ""))[0]
    ratio = getattr(m, "aspect_ratio", "16:9") or "16:9"
    w, h = c.render.width, c.render.height
    orientation = "vertical portrait" if w < h else "square" if w == h else "widescreen landscape"
    rules = dict.fromkeys(
        filter(None, (preset_positive, m.visual_style, chapter.style, m.visual_quality))
    )
    parts = [prompt, f"Target frame: {ratio} ({w}x{h} {orientation}) — compose subjects natively for this aspect ratio."]
    if m.style_id:
        parts.append(f"Canonical style_id: {m.style_id}")
    parts.extend(rules)
    parts.append("Visual constraints: " + style_negatives_for(m))
    return "\n".join(parts)


def reference_provenance(w, assets, ids, style_id):
    images = {a.id: a for a in assets if a.kind == "image" and available(a)}
    provenance = []
    for ident in ids:
        a = images.get(ident)
        if not a or not w.asset_path(a).is_file() or filehash(w.asset_path(a)) != a.sha256:
            raise StudioError("Ảnh tham chiếu không hợp lệ: " + ident)
        reference_style = a.parameters.get("style_id")
        if style_id and reference_style and reference_style != style_id:
            raise StudioError("Ảnh tham chiếu không cùng phong cách: " + ident)
        provenance.append({"asset_id": a.id, "path": a.path, "sha256": a.sha256})
    return provenance


def dependencies(c):
    values = {"render-settings": fingerprint(c.render)}
    for profile in c.characters + c.backgrounds:
        values["profile:" + profile.id] = fingerprint(profile)
        values["profile-traits:" + profile.id] = fingerprint(
            profile.model_dump(exclude={"references"})
        )
    for cid, ch in c.chapters.items():
        timeline_data = ch.timeline.model_dump()
        timeline_data["clips"] = [
            clip for clip in timeline_data["clips"] if clip.get("enabled", True)
        ]
        for clip in timeline_data["clips"]:
            for k in ("cue_line_id", "cue_offset_ms", "manual_timing"):
                if not clip[k]:
                    del clip[k]
        values["timeline:" + cid] = fingerprint(timeline_data)
        values["style:" + cid] = (
            fingerprint(
                [ch.style or c.metadata.visual_style, c.metadata.visual_quality]
            )
            if c.metadata.visual_quality
            else fingerprint(ch.style or c.metadata.visual_style)
        )
        values["style-lock:" + cid] = fingerprint(visual_style_prompt(c, ch, ""))
        for shot in ch.storyboard:
            details = [shot.description, shot.prompt]
            if shot.beat_id or shot.line_id or shot.references:
                details += [shot.beat_id, shot.line_id, shot.references]
            values[f"shot:{cid}:{shot.id}"] = fingerprint(details)
        for s in ch.segments:
            values[f"visual:{cid}:{s.id}"] = values["visual:" + s.id] = fingerprint(
                [
                    s.visual_cues,
                    s.manuscript,
                    s.time,
                    s.weather,
                    s.characters,
                    s.backgrounds,
                ]
            )
            values[f"scene:{cid}:{s.id}"] = fingerprint(
                [s.visual_cues, s.time, s.weather, s.characters, s.backgrounds]
            )
            for beat in s.beats:
                values[f"beat:{cid}:{beat.id}"] = fingerprint(
                    [beat.purpose, beat.line_ids]
                )
            for l in s.lines:
                line_payload = [l.text, l.speaker, l.kind, l.emotion]
                if l.direction is not None:
                    line_payload.append(l.direction.model_dump())
                values[f"line:{cid}:{l.id}"] = values["line:" + l.id] = fingerprint(
                    line_payload
                )
                values["voice:" + l.speaker] = fingerprint(
                    voice_config(c.voices.get(l.speaker, Voice()))
                )
    for a in c.assets:
        values["asset:" + a.id] = a.sha256
    return values


def available(asset):
    return str(asset.parameters.get("lifecycle_status", "")).lower() not in ("candidate", "rejected", "superseded", "failed", "generating")


def draft_card(asset):
    return asset.source == "local_scene_art" and asset.parameters.get("placeholder") is True


def usable_in_draft(asset):
    return available(asset) or (
        draft_card(asset) and asset.parameters.get("lifecycle_status") == "candidate"
    )


def assigned_placeholders(content, chapter_ids):
    placeholder_assets = [
        a for a in content.assets
        if a.parameters.get("placeholder") or a.source == "local_scene_art"
    ]
    placeholder_ids = {a.id for a in placeholder_assets}
    placeholder_paths = {a.path for a in placeholder_assets if a.path}
    placeholder_hashes = {
        h for a in placeholder_assets
        if (h := a.parameters.get("sha256"))
    }
    by_id = {a.id: a for a in content.assets}

    def is_placeholder(asset_id: str) -> bool:
        if not asset_id:
            return False
        if asset_id in placeholder_ids:
            return True
        asset = by_id.get(asset_id)
        if not asset:
            return False
        if asset.path and asset.path in placeholder_paths:
            return True
        sha = asset.parameters.get("sha256")
        return bool(sha and sha in placeholder_hashes)

    for cid in chapter_ids:
        chapter = content.chapters[cid]
        if any(is_placeholder(sh.asset_id) for sh in chapter.storyboard) or any(
            cl.enabled and cl.track == "V1" and is_placeholder(cl.asset_id)
            for cl in chapter.timeline.clips
        ):
            return True
    return False


def selected_speech(content):
    return {(a.chapter_id, a.line_id): a for a in content.assets
            if a.line_id and a.kind == "audio" and available(a)}


def target_asset_id(c, target, category):
    """Read the live slot, including assignments made by imports or timeline edits."""
    cid, sid = target.get("chapter_id", ""), target.get("segment_id", "")
    ch = c.chapters.get(cid)
    if ch is None or (sid and not any(s.id == sid for s in ch.segments)):
        raise StudioError("Phân đoạn đã thay đổi.")
    if target.get("shot_id"):
        shot = next((sh for sh in ch.storyboard if sh.id == target["shot_id"] and (not sid or sh.segment_id == sid)), None)
        if shot is None:
            raise StudioError("Cảnh quay đã thay đổi.")
        return shot.asset_id or next((cl.asset_id for cl in ch.timeline.clips
                                      if cl.shot_id == shot.id and cl.track == "V1" and cl.asset_id), "")
    if target.get("profile_id"):
        profile = next((p for p in c.characters + c.backgrounds if p.id == target["profile_id"]), None)
        if profile is None:
            raise StudioError("Hồ sơ đã thay đổi.")
        eligible = {a.id for a in c.assets if a.category == category and available(a)}
        return next((i for i in reversed(profile.references) if i in eligible), "")
    if target.get("line_id"):
        if not any(l.id == target["line_id"] for s in ch.segments if (not sid or s.id == sid) for l in s.lines):
            raise StudioError("Dòng thoại đã thay đổi.")
        take = selected_speech(c).get((cid, target["line_id"]))
        return take.id if take else next((cl.asset_id for cl in ch.timeline.clips
                                          if cl.track in ("A1", "A2") and cl.line_id == target["line_id"]
                                          and cl.asset_id), "")
    return next((a.id for a in reversed(c.assets) if available(a) and a.chapter_id == cid
                 and a.segment_id == sid and a.category == category and not a.parameters.get("shot_id")
                 and not a.parameters.get("profile_id")), "")


def timing_hash(c, cid):
    ch = c.chapters[cid]
    latest = {
        a.line_id: (a.id, a.duration_ms)
        for a in selected_speech(c).values()
        if a.chapter_id == cid
    }
    return fingerprint(
        [
            (
                l.id,
                l.text,
                getattr(l, "pause_before_ms", 0),
                l.pause_ms,
                latest.get(l.id),
                *([l.speed] if l.speed is not None else []),
            )
            for s in ch.segments
            for l in s.lines
        ]
        + [
            (sh.id, sh.anticipation_ms, sh.reaction_hold_ms)
            for sh in ch.storyboard
        ]
    )


def stale(a, current):
    return any(current.get(k) != v for k, v in a.deps.items())


def piper_models():
    directory = os.environ.get("STORY_STUDIO_PIPER_DIR", "")
    if not directory or not Path(directory).is_absolute() or not shutil.which("piper"):
        return {}
    root = Path(directory).resolve()
    return {
        p.stem: p
        for p in root.glob("*.onnx")
        if not p.is_symlink()
        and p.is_file()
        and p.with_suffix(".onnx.json").is_file()
        and not p.with_suffix(".onnx.json").is_symlink()
    }


def voice_config(voice):
    return voice.model_dump(
        exclude={"vieneu_voice"} if not voice.vieneu_voice else set()
    )


def capabilities():
    neural = vieneu.installed()
    return {
        "tts": [free_tts.MODEL] if free_tts.configured() else [],
        "image": [],
        "vieneu": bool(neural),
        "vieneu_version": neural.get("version", ""),
        "vieneu_voices": neural.get("voices", {}),
        "piper": bool(piper_models()),
        "piper_voices": list(piper_models()),
        "free_tts": free_tts.configured(),
        "voice_direction": voice_direction.provider_capabilities(),
        "policy": "free_only",
        "google": (
            "Đã cấu hình. Kiểm tra thanh toán trước từng lời đọc."
            if free_tts.configured()
            else "Chờ khóa của dự án miễn phí và gcloud. Các API trả phí bị khóa."
        ),
    }


def piper_speech(job, path, text, voice):
    model = piper_models().get(voice.name)
    if not model:
        raise Waiting("Chờ gán tên giọng Piper đã cài cho người nói.")
    if job.process(
        [
            binary("piper"),
            "-m",
            str(model),
            "-f",
            str(path),
            "--length-scale",
            str(1 / voice.speed),
        ],
        stdin=text,
    ):
        raise StudioError("Piper chưa tạo được tệp lời đọc.")


def local_speech(job, path, text, language, voice):
    locale = {
        "Tiếng Việt": "vi",
        "English": "en",
        "Français": "fr",
        "日本語": "ja",
        "中文": "cmn",
    }.get(language, language)
    data = dict(
        text=text,
        language=locale,
        speed=voice.speed,
        pitch=40 + sum(map(ord, voice.name)) % 30,
    )
    words = []
    if job.process(
        [sys.executable, "-m", "backend.speech", str(path)],
        cwd=APP,
        stdin=json.dumps(data),
        line=lambda line: (
            words.extend(json.loads(line)) if line.startswith("[{") else None
        ),
    ):
        raise StudioError(
            "Không thể tạo giọng đọc cục bộ. Kiểm tra thư viện eSpeak và ngôn ngữ."
        )

    return {"source": "espeak", "script": fingerprint(text), "words": words}


def _synth_directed_line(
    job,
    out_path,
    provider,
    language,
    line_text,
    voice,
    direction,
    worker=None,
    base_emotion="",
    default_pause_ms=250,
):
    plan = voice_direction.compile_plan(
        line_text=line_text,
        direction=direction,
        provider=provider,
        language=language,
        voice_style=voice.style,
        base_emotion=base_emotion,
        default_pause_ms=default_pause_ms,
    )
    active_voice = voice
    if provider == "vieneu" and plan["voice_reference"]:
        info = worker.info if worker else vieneu.installed()
        if plan["voice_reference"] in info.get("voices", {}):
            active_voice = voice.model_copy(update={"vieneu_voice": plan["voice_reference"]})
    elif provider == "free-tts" and plan["voice_reference"]:
        active_voice = voice.model_copy(update={"name": plan["voice_reference"]})

    def synth_phrase(target_wav, ph, seed):
        if provider == "vieneu":
            if not worker:
                raise StudioError("Thiếu tiến trình VieNeu.")
            return worker.speak(
                target_wav,
                ph["synth_input"],
                active_voice.vieneu_voice,
                temperature=ph["sampling"]["temperature"],
                top_k=ph["sampling"]["top_k"],
                top_p=ph["sampling"]["top_p"],
                repetition_penalty=ph["sampling"]["repetition_penalty"],
                phoneme_dict=plan["phoneme_overrides"] or None,
                seed=seed,
            )
        if provider == "free-tts":
            free_tts.synthesize(target_wav, ph["synth_input"], active_voice.name)
            return {"voice": active_voice.name, "model": free_tts.MODEL}
        if provider == "piper":
            piper_speech(job, target_wav, ph["synth_input"], active_voice)
            return {"voice": active_voice.name}
        if provider == "local":
            local_speech(job, target_wav, ph["synth_input"], language, active_voice)
            return {"voice": active_voice.name}
        raise StudioError("Nhà cung cấp giọng đọc chưa được hỗ trợ.")

    return voice_direction.synthesize_directed(
        out_path, plan, synth_phrase, ffmpeg_bin=binary("ffmpeg")
    )


def voice_sample(job, req):
    w = job.w
    p, c, _ = w.load()
    chapter = c.chapters[req["chapter_id"]]
    target_line = None
    if req.get("line_id"):
        target_line = next(
            (l for seg in chapter.segments for l in seg.lines if l.id == req["line_id"]),
            None,
        )
        if not target_line:
            raise StudioError("Không tìm thấy lời đọc để nghe thử.")
    speaker = req.get("profile_id") or (target_line.speaker if target_line else "narrator")
    voice = c.voices.get(speaker, Voice())
    line_text = (
        target_line.text
        if target_line
        else next(
            (l.text for seg in chapter.segments for l in seg.lines if l.speaker == speaker),
            None,
        )
    )
    if not line_text and p.language != "Tiếng Việt":
        raise StudioError("Hãy thêm một lời đọc bằng ngôn ngữ dự án để thử giọng.")
    sample = (line_text or "Đây là giọng đọc thử cho câu chuyện của bạn.")[:400]
    provider = req.get("provider", "local")
    raw_dir = req.get("direction")
    direction = (
        VoiceDirection.model_validate(raw_dir)
        if isinstance(raw_dir, dict)
        else (raw_dir if isinstance(raw_dir, VoiceDirection) else (target_line.direction if target_line else None))
    )
    takes_n = max(1, min(5, int(req.get("takes") or (direction.takes if direction else 1))))

    if direction is not None or takes_n > 1:
        base_dir = (direction or VoiceDirection(emotion=target_line.emotion if target_line else "")).model_copy(
            update={"takes": 1, "selected_take": None}
        )
        preview_assets = []
        last_report = {}

        def run_takes(worker=None):
            nonlocal last_report
            for idx in range(1, takes_n + 1):
                cache = w.path(".studio/cache/" + uid() + ".wav")
                cache.parent.mkdir(parents=True, exist_ok=True)
                try:
                    # Distinct deterministic seed per preview take so user can compare genuine takes
                    take_phrases = [
                        ph.model_copy(update={"seed": (ph.seed if ph.seed is not None else 21) + (idx - 1) * 37})
                        for ph in base_dir.phrases
                    ]
                    take_dir = base_dir.model_copy(update={"phrases": take_phrases})
                    if not take_dir.phrases:
                        take_dir = take_dir.model_copy(
                            update={
                                "phrases": [
                                    voice_direction.PhraseDirection(
                                        text=sample,
                                        emotion=take_dir.emotion,
                                        intensity=take_dir.intensity,
                                        narrative_purpose=take_dir.narrative_purpose,
                                        emphasis=list(take_dir.emphasis),
                                        delivery=take_dir.delivery,
                                        cue=take_dir.cue,
                                        cue_isolated=take_dir.cue_isolated,
                                        speaking_rate=take_dir.speaking_rate,
                                        pause_before_ms=take_dir.pause_before_ms,
                                        pause_after_ms=take_dir.pause_after_ms if take_dir.pause_after_ms is not None else 220,
                                        gain_db=take_dir.gain_db,
                                        temperature=take_dir.temperature,
                                        top_p=take_dir.top_p,
                                        top_k=take_dir.top_k,
                                        repetition_penalty=take_dir.repetition_penalty,
                                        seed=21 + (idx - 1) * 37,
                                        timbre=take_dir.timbre,
                                    )
                                ]
                            }
                        )
                    meta = _synth_directed_line(
                        job,
                        cache,
                        provider,
                        p.language,
                        sample,
                        voice,
                        take_dir,
                        worker=worker,
                        base_emotion=target_line.emotion if target_line else "",
                    )
                    last_report = meta.get("voice_direction", {})
                    job.check()
                    label = (
                        f"Nghe thử chỉ đạo · Take {idx} · "
                        + (voice.vieneu_voice if provider == "vieneu" else voice.name)
                    )
                    a = register(
                        w,
                        cache,
                        "narration",
                        label,
                        provider,
                        chapter_id=req["chapter_id"],
                        parameters={
                            **meta,
                            "preview_speaker": speaker,
                            "preview_line_id": target_line.id if target_line else "",
                            "preview_take": idx,
                        },
                    )
                    w.mutate(lambda p, c, _a=a: c.assets.append(_a))
                    preview_assets.append({"take": idx, "asset_id": a.id, "duration_ms": a.duration_ms})
                finally:
                    cache.unlink(missing_ok=True)

        if provider == "vieneu":
            with vieneu.Worker(job) as worker:
                run_takes(worker)
        elif provider in ("piper", "free-tts", "local"):
            run_takes(None)
        else:
            raise StudioError("Hãy chọn nguồn giọng đọc để nghe thử.")
        return {
            "asset_id": preview_assets[0]["asset_id"],
            "takes": preview_assets,
            "voice_direction": last_report,
        }

    cache = w.path(".studio/cache/" + uid() + ".wav")
    cache.parent.mkdir(parents=True, exist_ok=True)
    try:
        if provider == "vieneu":
            with vieneu.Worker(job) as worker:
                worker.speak(cache, sample, voice.vieneu_voice)
        elif provider == "piper":
            piper_speech(job, cache, sample, voice)
        elif provider == "free-tts":
            free_tts.synthesize(cache, sample, voice.name)
        elif provider == "local":
            local_speech(job, cache, sample, p.language, voice)
        else:
            raise StudioError("Hãy chọn nguồn giọng đọc để nghe thử.")
        job.check()
        a = register(
            w,
            cache,
            "narration",
            "Giọng thử · "
            + (voice.vieneu_voice if provider == "vieneu" else voice.name),
            provider,
            chapter_id=req["chapter_id"],
            parameters={"preview_speaker": speaker},
        )
        w.mutate(lambda p, c: c.assets.append(a))
        return {"asset_id": a.id}
    finally:
        cache.unlink(missing_ok=True)


def selected(p, c, req):
    ids = req.get("chapter_ids") or [req["chapter_id"]]
    for cid in ids:
        if cid not in c.chapters:
            raise StudioError("Không tìm thấy chương đã chọn.")
        for s in c.chapters[cid].segments:
            if req.get("segment_id") and req["segment_id"] != s.id:
                continue
            if req.get("stage") and req["stage"] != s.stage:
                continue
            yield cid, s


def is_batch(p, c, req):
    if req.get("shot_id") or req.get("profile_id") or req.get("line_id"):
        return False
    count = 0
    for cid, segment in selected(p, c, req):
        if req["media"] == "tts":
            count += len(segment.lines)
        elif req.get("category") == "illustrations":
            count += max(1, sum(sh.segment_id == segment.id for sh in c.chapters[cid].storyboard))
        else:
            count += 1
        if count > 1:
            return True
    return False


def shot_prompt(content, chapter, segment, shot):
    if shot.prompt and not (shot.beat_id or shot.line_id):
        return shot.prompt
    beat = next((b for b in segment.beats if b.id == shot.beat_id), None)
    ids = set(beat.line_ids if beat else []) | {shot.line_id}
    event = " ".join(line.text for line in segment.lines if line.id in ids)
    traits = [
        item.name + " " + json.dumps(item.traits, ensure_ascii=False)[:600]
        for item in content.characters + content.backgrounds
        if item.id in segment.characters + segment.backgrounds
    ]
    fields = [
        shot.prompt or shot.description,
        beat.purpose if beat else "",
        event[:900],
        chapter.style or content.metadata.visual_style,
        content.metadata.visual_quality,
        segment.time,
        segment.weather,
        segment.visual_cues[:400],
        *traits[:8],
    ]
    return "\n".join(field for field in fields if field)


def default_voice_preset(worker):
    bank = (worker.info or {}).get("voices", {}) if worker else {}
    return "Trúc Ly" if "Trúc Ly" in bank else next(iter(bank), "")


def generate(job, req, *, worker=None):
    if worker is not None:
        return _generate(job, req, worker)
    if req["provider"] == "vieneu":
        with vieneu.Worker(job) as worker:
            return _generate(job, req, worker)
    return _generate(job, req)


def _generate(job, req, worker=None):
    made = []
    changed_paths = set()
    complete = False
    try:
        revision = _generate_assets(job, req, worker, made, changed_paths)
        job.check()
        complete = True
        return {"assets": made, **({"revision":revision} if req.get("expected_revision") else {})}
    finally:
        if made:
            mode = req["media"]
            summary = f"tao {len(made)} tai nguyen {mode} ({req['provider']})"
            if not complete:
                job.data["partial_assets"] = list(made)
            try:
                job.w.checkpoint("audio" if mode == "tts" else "visual",
                                 summary if complete else f"partial: {summary}",
                                 paths=sorted(changed_paths))
            except Exception as error:
                if complete:
                    raise
                # Preserve the original cancellation/quota/failure status.
                job.data["checkpoint_error"] = str(error)


def _generate_assets(job, req, worker, made, changed_paths):
    w = job.w
    p, c, current_revision = w.load()
    revision = req.get("expected_revision")
    if revision is not None and revision != current_revision:
        from .storage import Conflict
        raise Conflict("Bản đang sửa đã thay đổi trước khi tạo tư liệu.")
    mode = req["media"]
    provider = req["provider"]
    current = dependencies(c)
    regenerate = req.get("force") or req.get("candidate_only")
    if provider == "google":
        raise StudioError("API trả phí bị khóa. Chưa xác nhận được gói miễn phí.")
    elif (
        (provider in ("codex", "agy") and mode != "image")
        or provider
        not in ("local", "mock", "piper", "free-tts", "codex", "agy", "vieneu")
        or (provider in ("local", "piper", "free-tts", "vieneu") and mode != "tts")
    ):
        raise StudioError("Nhà cung cấp không tương thích.")
    work = [
        (cid, s, l)
        for cid, s in selected(p, c, req)
        for l in (s.lines if mode == "tts" else [None])
        if not req.get("line_id") or l and l.id == req["line_id"]
    ]
    if not work:
        raise StudioError("Chưa có phân đoạn hoặc lời đọc phù hợp.")
    shot = None
    if req.get("shot_id"):
        shot = next(
            (
                shot
                for shot in c.chapters[req["chapter_id"]].storyboard
                if shot.id == req["shot_id"]
            ),
            None,
        )
        if not shot:
            raise StudioError("Không tìm thấy cảnh quay đã chọn.")
        work = [
            row
            for row in work
            if row[1].id == shot.segment_id and row[0] == req["chapter_id"]
        ]
    profile = next(
        (x for x in c.characters + c.backgrounds if x.id == req.get("profile_id")), None
    )
    if req.get("profile_id") and not profile:
        raise StudioError("Không tìm thấy hồ sơ tham chiếu.")
    if mode == "image" and profile:
        work = work[:1]
    if not work:
        raise StudioError("Không tìm thấy phân đoạn của cảnh quay.")
    assets = [a for a in c.assets if available(a)]
    units = []
    for cid, s, l in work:
        planned = (
            []
            if l or profile or req.get("category", "illustrations") != "illustrations"
            else [sh for sh in c.chapters[cid].storyboard if sh.segment_id == s.id]
        )
        units.extend((cid, s, l, sh) for sh in ([shot] if shot else planned or [None]))
    # Resolve shot assignments before reserving or submitting any native image task.
    if mode == "image":
        by_id = {
            a.id: a
            for a in assets
            if a.kind == "image" and (provider == "mock" or a.source != "mock")
        }
        pending = []
        choice = req.get("shot_filter", "needed")
        for row in units:
            cid, seg, _, sh = row
            category = req.get("category", "illustrations")
            if sh:
                a = by_id.get(sh.asset_id)
            elif profile:
                a = next(
                    (
                        by_id[k]
                        for k in reversed(profile.references)
                        if k in by_id and by_id[k].category == category
                    ),
                    None,
                )
            else:
                a = next(
                    (
                        a
                        for a in reversed(assets)
                        if a.id in by_id
                        and a.segment_id == seg.id
                        and a.chapter_id == cid
                        and a.category == category
                        and not a.parameters.get("profile_id")
                        and not a.parameters.get("shot_id")
                    ),
                    None,
                )
            present = bool(a and w.asset_path(a).is_file())
            outdated = present and (
                stale(a, current) or filehash(w.asset_path(a)) != a.sha256
            )
            if choice == "outdated" and not outdated or choice == "missing" and present:
                continue
            if (
                present
                and not outdated
                and not (
                    regenerate or req.get("prompt") or req.get("reference_ids")
                )
            ):
                continue
            pending.append(row)
        units = pending
        if provider in ("codex", "agy"):
            book = c.production
            count = sum(book.native_attempts.values()) + sum(
                r["target"][-1] == "image" for r in book.requests
            )
            if count + len(units) > book.limits["images"]:
                raise Waiting("Số cảnh cần tạo vượt hạn mức ảnh còn lại của dự án.")
            for cid, seg, _, sh in units:
                key = fingerprint(
                    [
                        cid,
                        seg.id,
                        sh.id if sh else "",
                        profile.id if profile else "",
                        req.get("category", "illustrations"),
                    ]
                )
                if book.native_attempts.get(key, 0) >= book.limits["attempts"]:
                    raise Waiting("Một cảnh đã đạt số lần thử của dự án.")
    for i, (cid, s, l, shot) in enumerate(units):
        job.update(f"{s.title} · {i + 1}/{len(units)}", i * 100 / len(units))
        keys = (
            [f"line:{cid}:{l.id}", "voice:" + l.speaker]
            if l
            else [
                f"scene:{cid}:{s.id}"
                if shot and (shot.line_id or shot.beat_id)
                else f"visual:{cid}:{s.id}",
                "style:" + cid,
                "style-lock:" + cid,
                *["profile-traits:" + k for k in s.characters + s.backgrounds],
            ]
        )
        if shot:
            keys.append(f"shot:{cid}:{shot.id}")
        if profile:
            keys.append("profile-traits:" + profile.id)
        references = list(req.get("reference_ids", [])) + (
            shot.references if shot else []
        )
        if shot and (shot.line_id or shot.beat_id):
            beat = next((b for b in s.beats if b.id == shot.beat_id), None)
            if beat:
                keys.append(f"beat:{cid}:{beat.id}")
            keys.extend(
                f"line:{cid}:{ident}"
                for ident in (
                    [*beat.line_ids, shot.line_id] if beat else [shot.line_id]
                )
                if ident
            )
        if not l and not profile:
            for referenced in c.characters + c.backgrounds:
                if referenced.id in s.characters + s.backgrounds:
                    references.extend(referenced.references[-1:])
        references = list(dict.fromkeys(references))[:3 if provider == "agy" else 4]
        keys.extend("asset:" + aid for aid in references)
        deps = {k: current[k] for k in keys if k in current}
        category = l.kind if l else req.get("category", "illustrations")
        target = dict(chapter_id=cid, segment_id=s.id, shot_id=shot.id if shot else "",
                      profile_id=profile.id if profile else "", line_id=l.id if l else "")
        expected = target_asset_id(c, target, category)
        target["replaces_asset_id"] = expected
        old = next((a for a in assets if a.id == expected), None)

        def attach(project, content):
            current_id = target_asset_id(content, target, category)
            isolated = (req.get("candidate_only") or current_id != expected
                        or (current_id and not req.get("auto_promote")))
            if isolated:
                a.parameters.update(lifecycle_status="candidate", candidate_target=target.copy())
            content.assets.append(a)
            if not isolated:
                from .lifecycle import attach_target
                a.parameters["lifecycle_status"] = "approved"
                attach_target(content, a, target)

        if (
            not l
            and not regenerate
            and not req.get("prompt")
            and not req.get("reference_ids")
        ):
            if profile:
                assigned = [
                    a.id
                    for a in assets
                    if a.id in profile.references
                    and a.category == req.get("category", "illustrations")
                ][-1:]
            elif shot:
                assigned = [shot.asset_id]
            elif req.get("category", "illustrations") == "illustrations":
                assigned = [
                    sh.asset_id
                    for sh in c.chapters[cid].storyboard
                    if sh.segment_id == s.id
                ]
            else:
                assigned = []
            accepted = {
                a.id: a
                for a in assets
                if a.kind == "image" and (provider == "mock" or a.source != "mock")
            }
            if assigned and all(
                aid in accepted
                and not stale(accepted[aid], current)
                and w.asset_path(accepted[aid]).is_file()
                and filehash(w.asset_path(accepted[aid])) == accepted[aid].sha256
                for aid in set(assigned)
            ):
                continue
        cache = w.path(".studio/cache/" + uid() + (".wav" if l else ".png"))
        cache.parent.mkdir(parents=True, exist_ok=True)
        try:
            voice = c.voices.get(l.speaker, Voice()) if l else None
            if l and not voice.vieneu_voice:
                preset = req.get("voice_preset")
                if not preset and req.get("line_recording"):
                    preset = default_voice_preset(worker)
                if preset:
                    voice = voice.model_copy(update={"vieneu_voice": preset})
            if l:
                prompt = f"Speak in {p.language}. Delivery: {voice.style}. Emotion: {l.emotion}. Read this text exactly:\n{l.text}"
                category = l.kind
                title = l.text[:60]
            else:
                prompt = (
                    req.get("prompt")
                    or (shot_prompt(c, c.chapters[cid], s, shot) if shot else "")
                    or ". ".join(
                        filter(
                            None,
                            [
                                c.chapters[cid].style or c.metadata.visual_style,
                                c.metadata.visual_quality,
                                s.visual_cues,
                                s.manuscript[:1200],
                                *[
                                    x.name + " " + str(x.traits)
                                    for x in c.characters + c.backgrounds
                                    if x.id in s.characters + s.backgrounds
                                ],
                            ],
                        )
                    )
                )
                category = req.get("category", "illustrations")
                title = shot.description if shot else s.title
                if profile:
                    title = profile.name
                    prompt = (
                        "Create a "
                        + category
                        + " reference. "
                        + profile.name
                        + ". "
                        + json.dumps(profile.traits, ensure_ascii=False)
                        + ". "
                        + prompt
                    )
            metadata = {}
            if not l:
                dispatch_prompt = visual_style_prompt(c, c.chapters[cid], prompt)
                provenance = reference_provenance(w, assets, references, c.metadata.style_id)
            alignment = {}
            signature = ""
            if l:
                model = piper_models().get(voice.name) if provider == "piper" else None
                signature = fingerprint(
                    [
                        provider,
                        free_tts.MODEL if provider == "free-tts" else "",
                        model.stat().st_mtime_ns if model else None,
                        p.language,
                        l.text,
                        l.emotion,
                        voice_config(voice),
                        *(
                            [l.direction.model_dump()]
                            if l.direction is not None
                            else []
                        ),
                        *(
                            [
                                (worker.info or {}).get("backbone"),
                                (worker.info or {}).get("codec"),
                                (worker.info or {}).get("version"),
                            ]
                            if worker
                            else []
                        ),
                    ]
                )
            if (
                old
                and not regenerate
                and not stale(old, current)
                and w.asset_path(old).is_file()
                and filehash(w.asset_path(old)) == old.sha256
            ):
                if old.source in ("import", "flow") and not req.get("prompt") and not req.get("reference_ids") and (
                    not shot or shot.asset_id == old.id
                ):
                    continue
                same_request = (
                    old.source == provider
                    and old.parameters.get("prompt") == prompt
                    and references == old.parameters.get("references", [])
                )
                if (
                    (not shot or shot.asset_id == old.id)
                    and same_request
                    and (
                        not l
                        or old.parameters.get("speech_key", signature) == signature
                    )
                ):
                    continue
            if l:
                reusable = next(
                    (
                        a
                        for a in reversed(assets)
                        if a.parameters.get("speech_key") == signature
                        and w.asset_path(a).is_file()
                    ),
                    None,
                )
                if (
                    reusable
                    and not req.get("force")
                    and filehash(w.asset_path(reusable)) == reusable.sha256
                ):
                    a = reusable.model_copy(
                        deep=True,
                        update=dict(
                            id=uid(),
                            chapter_id=cid,
                            segment_id=s.id,
                            line_id=l.id,
                            deps=deps,
                            title=title,
                            category=category,
                        ),
                    )
                    a.parameters["supersedes"] = old.id if old else ""
                    a.parameters.pop("candidate_target", None)
                    _, _, revision = w.mutate(attach, expected=req.get("expected_revision"), changed_paths=changed_paths)
                    changed_paths.add(a.path)
                    if available(a):
                        assets.append(a)
                    made.append(a.id)
                    continue
                if l.direction is not None:
                    metadata = _synth_directed_line(
                        job,
                        cache,
                        provider,
                        p.language,
                        l.text,
                        voice,
                        l.direction,
                        worker=worker,
                        base_emotion=l.emotion,
                        default_pause_ms=l.pause_ms,
                    )
                elif worker:
                    metadata = worker.speak(cache, l.text, voice.vieneu_voice)
                elif provider == "free-tts":
                    free_tts.synthesize(cache, prompt, voice.name)
                elif provider == "piper":
                    piper_speech(job, cache, l.text, voice)
                else:
                    alignment = local_speech(job, cache, l.text, p.language, voice)
            elif provider in ("codex", "agy"):
                from . import native

                key = fingerprint(
                    [
                        cid,
                        s.id,
                        shot.id if shot else "",
                        profile.id if profile else "",
                        category,
                    ]
                )

                def reserve(project, content):
                    book = content.production
                    count = sum(book.native_attempts.values()) + sum(
                        r["target"][-1] == "image" for r in book.requests
                    )
                    if (
                        count >= book.limits["images"]
                        or book.native_attempts.get(key, 0) >= book.limits["attempts"]
                    ):
                        raise Waiting("Đã đạt hạn mức ảnh hoặc số lần thử của dự án.")
                    book.native_attempts[key] = book.native_attempts.get(key, 0) + 1

                if provider == "agy":
                    native.check_agy_quota()
                else:
                    native.check_quota(native.subscription_limits())
                job.check()
                w.mutate(reserve, changed_paths=changed_paths)
                paths = [w.path(ref["path"]) for ref in provenance]
                if provider == "agy":
                    cache, metadata = native.agy_image(job, cache, dispatch_prompt, paths)
                else:
                    metadata = native.image(job, cache, dispatch_prompt, paths)
            else:
                with Image.open(APP / "frontend/public/art/corridor.webp") as im:
                    width, height = im.size
                    left = round((width - height * 16 / 9) * (i % 4) / 3)
                    im.crop((left, 0, left + round(height * 16 / 9), height)).resize(
                        (1280, 720)
                    ).save(cache)
            job.check()
            if not l:
                metadata.update(style_id=c.metadata.style_id, style_negative_version=STYLE_NEGATIVE_VERSION,
                                reference_provenance=provenance, dispatch_prompt=dispatch_prompt)
            with w.mutex, w.lock():
                job.check()
                if req.get("expected_revision") is not None and revision != w.load_unlocked()[2]:
                    from .storage import Conflict
                    raise Conflict("Bản đang sửa đã thay đổi trong khi tạo tư liệu.")
                a = register(
                    w,
                    cache,
                    category,
                    title,
                    provider,
                    chapter_id=cid,
                    segment_id=s.id,
                    line_id=l.id if l else "",
                    deps=deps,
                    project_title=p.title,
                    char_slug=profile.name if profile and category == "characters" else "",
                    scene_slug=s.id if category == "illustrations" and shot else "",
                    parameters={
                        "model": req.get("model", ""),
                        "prompt": prompt,
                        "version": 1,
                        **metadata,
                        **({"alignment": alignment, "speech_key": signature} if l else {}),
                        "references": references,
                        "supersedes": old.id if old else "",
                        **({"guided_run_id":req["guided_run_id"]} if req.get("guided_run_id") else {}),
                        "shot_id": shot.id if shot else "",
                        "profile_id": profile.id if profile else "",
                    },
                )

                _, _, revision = w.mutate(attach, expected=req.get("expected_revision"), changed_paths=changed_paths)
            changed_paths.add(a.path)
            if available(a):
                assets.append(a)
            made.append(a.id)
        finally:
            cache.unlink(missing_ok=True)
    return revision


def obsolete(c):
    used = {cl.asset_id for ch in c.chapters.values() for cl in ch.timeline.clips}
    used.update(i for ch in c.chapters.values() for sh in ch.storyboard for i in (sh.asset_id, *sh.references))
    used.update(i for profile in c.characters + c.backgrounds for i in profile.references)
    return ({a.parameters.get("supersedes") for a in c.assets if available(a)}
            | {a.id for a in c.assets if not available(a)}) - used
