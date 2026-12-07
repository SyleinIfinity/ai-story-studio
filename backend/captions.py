"""Script-preserving subtitle cues and optional offline ASR alignment."""

import difflib
import importlib.util
import math
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

from .storage import APP, StudioError, Waiting, fingerprint


def words(text):
    return list(re.finditer(r"\w+", text, re.UNICODE))


def normalized(word):
    return unicodedata.normalize("NFC", word).casefold()


def match_script(text, recognized):
    script = words(text)
    source = [normalized(m.group()) for m in script]
    tokens = [(normalized(m.group()), w) for w in recognized for m in words(w["text"])]
    matcher = difflib.SequenceMatcher(
        None, source, [k for k, _ in tokens], autojunk=False
    )
    timed = []
    differences = []
    for tag, i, j, k, l in matcher.get_opcodes():
        if tag != "equal":
            differences.append({"type": tag, "script": [i, j], "speech": [k, l]})
            continue
        for offset in range(j - i):
            m = script[i + offset]
            w = tokens[k + offset][1]
            timed.append(
                dict(
                    offset=m.start(),
                    length=len(m.group()),
                    start_ms=w["start_ms"],
                    end_ms=w["end_ms"],
                )
            )
    return {
        "source": "whisper",
        "script": fingerprint(text),
        "words": timed,
        "differences": differences,
    }


def cues(text, alignment, clip, duration, pause_ms=0):
    tokens = list(re.finditer(r"\S+", text))
    if not tokens:
        return []
    valid = alignment.get("script") == fingerprint(text)
    anchors = {w["offset"]: w["start_ms"] for w in alignment.get("words", []) if valid}
    groups = []
    lines = []
    first = 0
    for i, m in enumerate(tokens):
        word = m.group()
        if lines and len(lines[-1]) + len(word) + 1 <= 42:
            lines[-1] += " " + word
        elif len(lines) < 2:
            lines.append(word)
        else:
            groups.append((first, "\n".join(lines)))
            first, lines = i, [word]
        if word.rstrip('”»"').endswith((".", "?", "!", ";", ":")) or (
            word.endswith(",") and len(" ".join(lines)) >= 30
        ):
            groups.append((first, "\n".join(lines)))
            first, lines = i + 1, []
    if lines:
        groups.append((first, "\n".join(lines)))
    marks = []
    for first, phrase in groups:
        m = tokens[first]
        starts = [anchors[n] for n in range(m.start(), m.end()) if n in anchors]
        at = starts[0] if starts else round(duration * m.start() / max(1, len(text)))
        method = alignment["source"] if starts else "estimated"
        uncertain = bool(alignment.get("differences")) or not starts
        at = max(0, min(duration, at))
        if marks and at <= marks[-1][0]:
            at = min(duration, marks[-1][0] + 1)
            uncertain = True
        marks.append((at, phrase, method, uncertain))
    out = []
    for i, (at, phrase, method, uncertain) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else duration
        start = max(0, round((at - clip.source_in_ms) / clip.speed))
        stop = min(clip.duration_ms, round((end - clip.source_in_ms) / clip.speed))
        if i == len(marks) - 1 and stop > start:
            # Keep the measured onset. The display may extend into the following pause.
            target_ms = math.ceil(len(phrase.replace("\n", " ")) * 1000 / 17)
            stop += min(pause_ms, max(0, target_ms - (stop - start)))
        if stop > start:
            out.append((start, stop - start, phrase, method, uncertain))
    return out


def whisper_model():
    folder = os.environ.get("STORY_STUDIO_WHISPER_MODEL", "")
    if (
        folder
        and Path(folder).is_absolute()
        and all(
            (Path(folder) / name).is_file()
            for name in ("model.bin", "config.json", "tokenizer.json")
        )
        and importlib.util.find_spec("faster_whisper")
    ):
        return folder
    return None


def align(job, req):
    from .media import filehash

    w = job.w
    p, c, rev = w.load()
    model = whisper_model()
    if not model:
        raise Waiting("Chờ cấu hình Faster-Whisper và thư mục mô hình cục bộ.")
    ch = c.chapters[req["chapter_id"]]
    lines = {l.id: l for s in ch.segments for l in s.lines}
    asset = next(
        (
            a
            for a in reversed(c.assets)
            if a.chapter_id == req["chapter_id"]
            and a.line_id == req["line_id"]
            and a.kind == "audio"
        ),
        None,
    )
    if not asset or asset.line_id not in lines:
        raise StudioError("Hãy chọn một lời đọc có tệp âm thanh.")
    original = lines[asset.line_id].text
    if filehash(w.asset_path(asset)) != asset.sha256:
        raise StudioError("Tệp âm thanh đã thay đổi. Hãy nhập lại tệp.")
    cache_key = fingerprint(
        [
            asset.sha256,
            original,
            str(Path(model).resolve()),
            Path(model, "model.bin").stat().st_mtime_ns,
            p.language,
        ]
    )
    if asset.parameters.get("alignment", {}).get("cache_key") == cache_key:
        return {"asset_id": asset.id}
    response = []
    rc = job.process(
        [sys.executable, "-m", "backend.captions", model, str(w.asset_path(asset))],
        cwd=APP,
        stdin=json.dumps({"text": original, "language": p.language}),
        line=lambda s: response.append(s) if s.startswith('{"source"') else None,
    )
    if rc or not response:
        raise StudioError("Không căn được lời đọc bằng mô hình cục bộ.")
    alignment = json.loads(response[-1])
    alignment["cache_key"] = cache_key

    def attach(p, c):
        next(a for a in c.assets if a.id == asset.id).parameters["alignment"] = (
            alignment
        )

    w.mutate(attach, rev)
    return {"asset_id": asset.id}


if __name__ == "__main__":
    from faster_whisper import WhisperModel

    params = json.load(sys.stdin)
    model = WhisperModel(
        sys.argv[1], device="cpu", compute_type="int8", local_files_only=True
    )
    lang = {
        "Tiếng Việt": "vi",
        "English": "en",
        "Français": "fr",
        "日本語": "ja",
        "中文": "zh",
    }.get(params["language"])
    segments, _ = model.transcribe(sys.argv[2], word_timestamps=True, language=lang)
    observations = [
        dict(text=w.word, start_ms=round(w.start * 1000), end_ms=round(w.end * 1000))
        for s in segments
        for w in (s.words or [])
    ]
    print(json.dumps(match_script(params["text"], observations), ensure_ascii=False))
