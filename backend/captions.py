"""Script-preserving subtitle cues and optional offline ASR alignment."""

import difflib
import importlib.util
from bisect import bisect_left
from time import perf_counter
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from . import compute
from .storage import APP, StudioError, Waiting, fingerprint


def words(text):
    return list(re.finditer(r"\w+", text, re.UNICODE))


def normalized(word):
    return unicodedata.normalize("NFC", word).casefold()


_COMPOUNDS = {
    "học trò", "bà lão", "cánh cửa", "then cửa", "bàn tay", "cô ấy", "chúng tôi",
    "ngón tay", "tờ giấy", "mặt trời", "bầu trời", "đại dương", "ánh sáng",
    "thời gian", "cuộc sống", "không gian", "thế giới", "bóng tối", "con người",
}


def max_line_for_canvas(width: int = 1920, height: int = 1080) -> int:
    """Adapt caption line character budget to aspect ratio so vertical Shorts never overflow."""
    if width <= 0 or height <= 0:
        return 42
    ratio = width / height
    if ratio < 0.8:
        return 24
    if ratio < 1.2:
        return 32
    return 42


def _caption_atoms(tokens):
    """Yield each indivisible phrase and its original first-word index for timing."""
    i = 0
    while i < len(tokens):
        start = i
        if i + 1 < len(tokens):
            pair = normalized(f"{tokens[i]} {tokens[i + 1]}")
            if re.sub(r"^\W+|\W+$", "", pair) in _COMPOUNDS:
                i += 1
        yield start, " ".join(tokens[start:i + 1])
        i += 1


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
        "recognized": recognized,
        "differences": differences,
    }


def balance_two_lines(phrase: str, max_line: int = 42) -> str:
    """Wrap a subtitle cue into 1 or 2 balanced lines without orphan single-word second lines."""
    flat = " ".join(phrase.split())
    if len(flat) <= max_line:
        return flat
    toks = flat.split(" ")
    if len(toks) <= 2:
        return flat
    best = None
    best_score = 1e9
    for cut, _ in _caption_atoms(toks):
        if cut == 0:
            continue
        l1 = " ".join(toks[:cut])
        l2 = " ".join(toks[cut:])
        if len(l1) > max_line or len(l2) > max_line:
            continue
        # Penalize isolated single-word second line or first line
        orphan_pen = 40 if len(toks[cut:]) == 1 else (18 if cut == 1 else 0)
        # Prefer breaking right after punctuation or conjunction
        punct_bonus = -10 if toks[cut - 1].endswith((",", ";", ":", "—", "…", ".", "?", "!")) else 0
        diff = abs(len(l1) - len(l2))
        score = diff + orphan_pen + punct_bonus
        if score < best_score:
            best_score = score
            best = f"{l1}\n{l2}"
    if best is not None:
        return best
    # Neither line fits. Keep the supplied layout outside protected phrases.
    spans = list(re.finditer(r"\S+", phrase))
    pieces = []
    last = 0
    for first, atom in _caption_atoms(toks):
        if " " in atom:
            pieces.extend((phrase[last:spans[first].start()], atom))
            last = spans[first + 1].end()
    return "".join(pieces) + phrase[last:]


def audit_cues(clips, target_cps: float = 17.0, max_cps: float = 20.0) -> dict:
    """Audit subtitle reading speed (CPS) and orphan line breaks without altering script text."""
    over_target = []
    over_max = []
    orphans = []
    spoken = [cl for cl in clips if getattr(cl, "track", "") == "V4" and getattr(cl, "line_id", "") and getattr(cl, "text", "")]
    for idx, cl in enumerate(spoken, 1):
        dur_s = max(0.05, cl.duration_ms / 1000.0)
        chars = len(cl.text.replace("\n", " ").strip())
        cps = round(chars / dur_s, 2)
        if cps > target_cps:
            over_target.append({"index": idx, "line_id": cl.line_id, "cps": cps, "text": cl.text})
        if cps > max_cps:
            over_max.append({"index": idx, "line_id": cl.line_id, "cps": cps, "text": cl.text})
        lines = cl.text.splitlines()
        if len(lines) == 2 and len(lines[1].split()) == 1 and len(lines[0].split()) >= 3:
            orphans.append({"index": idx, "line_id": cl.line_id, "text": cl.text})
    return {
        "total_spoken_cues": len(spoken),
        "target_cps": target_cps,
        "max_cps": max_cps,
        "over_target_count": len(over_target),
        "over_max_count": len(over_max),
        "orphan_line_count": len(orphans),
        "over_max": over_max,
        "orphans": orphans,
    }


def cues(text, alignment, clip, duration, pause_ms=0, max_line: int = 42):
    tokens = list(re.finditer(r"\S+", text))
    if not tokens:
        return []
    valid = alignment.get("script") == fingerprint(text)
    anchors = {w["offset"]: w["start_ms"] for w in alignment.get("words", []) if valid}
    script_words = words(text)
    suspect = set()
    for diff in alignment.get("differences", []) if valid and script_words else []:
        left, right = diff["script"]
        suspect.update(w.start() for w in script_words[left:right])
        if left == right:
            suspect.add(script_words[min(left, len(script_words) - 1)].start())
    groups = []
    lines = []
    first = 0
    comma_break = max(18, int(max_line * 0.72))
    for i, word in _caption_atoms([m.group() for m in tokens]):
        if not lines:
            first = i
        if lines and len(lines[-1]) + len(word) + 1 <= max_line:
            lines[-1] += " " + word
        elif len(lines) < 2:
            lines.append(word)
        else:
            groups.append((first, "\n".join(lines)))
            first, lines = i, [word]
        if word.rstrip('”»"').endswith((".", "?", "!", ";", ":")) or (
            word.endswith(",") and len(" ".join(lines)) >= comma_break
        ):
            groups.append((first, "\n".join(lines)))
            lines = []
    if lines:
        groups.append((first, "\n".join(lines)))
    marks = []
    offsets = sorted(anchors)
    for index, (first, phrase) in enumerate(groups):
        m = tokens[first]
        starts = [anchors[n] for n in range(m.start(), m.end()) if n in anchors]
        at = starts[0] if starts else round(duration * m.start() / max(1, len(text)))
        if not starts and offsets:
            right = bisect_left(offsets, m.start())
            left_pos, left_ms = (
                (offsets[right - 1], anchors[offsets[right - 1]]) if right else (0, 0)
            )
            right_pos, right_ms = (
                (offsets[right], anchors[offsets[right]])
                if right < len(offsets)
                else (len(text), duration)
            )
            at = round(
                left_ms
                + (right_ms - left_ms)
                * (m.start() - left_pos)
                / max(1, right_pos - left_pos)
            )
        method = alignment["source"] if starts else "estimated"
        boundary = (
            tokens[groups[index + 1][0]].start()
            if index + 1 < len(groups)
            else len(text)
        )
        uncertain = not starts or any(
            m.start() <= offset < boundary for offset in suspect
        )
        at = max(0, min(duration - len(groups) + index, at))
        if marks and at <= marks[-1][0]:
            at = min(duration, marks[-1][0] + 1)
            uncertain = True
        marks.append((at, phrase, method, uncertain))
    out = []
    for i, (at, phrase, method, uncertain) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else duration
        start = max(0, round((at - clip.source_in_ms) / clip.speed))
        stop = min(clip.duration_ms, round((end - clip.source_in_ms) / clip.speed))
        if stop > start:
            out.append((start, stop - start, balance_two_lines(phrase), method, uncertain))
    return out


def whisper_model():
    configured = os.environ.get("STORY_STUDIO_WHISPER_MODEL")
    folder = (
        Path(configured)
        if configured is not None
        else Path.home() / ".local/share/AIStoryStudio/models/whisper-small"
    )
    required = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
    if not folder.is_absolute() or not all(
        (folder / name).is_file() for name in required
    ):
        if configured is not None:
            raise Waiting(
                "STORY_STUDIO_WHISPER_MODEL phải trỏ đến thư mục mô hình tuyệt đối có đủ bốn tệp."
            )
        return None
    return str(folder) if importlib.util.find_spec("faster_whisper") else None


def align(job, req):
    from .media import filehash

    w = job.w
    p, c, rev = w.load()
    if req.get("expected_revision") not in (None, rev):
        from .storage import Conflict
        raise Conflict("Bản đang sửa đã thay đổi trước khi căn phụ đề.")
    model = whisper_model()
    if not model:
        raise Waiting("Chờ cấu hình Faster-Whisper và thư mục mô hình cục bộ.")
    ch = c.chapters[req["chapter_id"]]
    lines = {l.id: l for s in ch.segments for l in s.lines}
    from .media import selected_speech

    asset = selected_speech(c).get((req["chapter_id"], req["line_id"]))
    if not asset or asset.line_id not in lines:
        raise StudioError("Hãy chọn một lời đọc có tệp âm thanh.")
    original = lines[asset.line_id].text
    segment = next(
        s for s in ch.segments if any(l.id == asset.line_id for l in s.lines)
    )
    speakers = set(segment.characters) | {l.speaker for l in segment.lines}
    names = [q.name[:64] for q in c.characters if q.id in speakers][:8]
    if filehash(w.asset_path(asset)) != asset.sha256:
        raise StudioError("Tệp âm thanh đã thay đổi. Hãy nhập lại tệp.")
    device, precision, fallback = compute.choice(
        "whisper", Path(model) / "model.bin", job
    )
    while True:
        cache_key = fingerprint(
            [
                "word-observations-v3",
                *([device, precision] if device == "cuda" else []),
                *([names] if names else []),
                asset.sha256,
                original,
                str(Path(model).resolve()),
                Path(model, "model.bin").stat().st_mtime_ns,
                p.language,
            ]
        )
        if asset.parameters.get("alignment", {}).get("cache_key") == cache_key:
            return {
                "asset_id": asset.id,
                "cached": True,
                "revision": rev,
                "compute": device + "/" + precision,
            }
        if device == "cuda":
            try:
                compute.check_capacity("whisper")
            except Waiting as exc:
                if not fallback:
                    raise
                compute.notify_cpu(job, str(exc) + " Đang chuyển sang CPU.")
                device, precision = "cpu", "int8"
                continue
        response = []
        rc = job.process(
            [sys.executable, "-m", "backend.captions", model, str(w.asset_path(asset))],
            cwd=APP,
            stdin=json.dumps(
                {
                    "text": original,
                    "language": p.language,
                    "names": names,
                    "device": device,
                    "precision": precision,
                }
            ),
            line=lambda s: response.append(s) if s.startswith('{"source"') else None,
            **({"env": compute.gpu_environment()} if device == "cuda" else {}),
        )
        if not rc and response:
            break
        if device == "cuda" and fallback:
            job.check()
            compute.notify_cpu(
                job, "Căn lời bằng CUDA thất bại. Đang thử lại một lần bằng CPU."
            )
            device, precision = "cpu", "int8"
            continue
        if device == "cuda":
            raise StudioError(
                "Căn lời bằng CUDA thất bại. Kiểm tra VRAM và thư viện CUDA/cuDNN, hoặc chọn CPU."
            )
        raise StudioError("Không căn được lời đọc bằng mô hình cục bộ.")
    alignment = json.loads(response[-1])
    alignment["cache_key"] = cache_key
    alignment["compute"] = device + "/" + precision

    def attach(p, c):
        next(a for a in c.assets if a.id == asset.id).parameters["alignment"] = (
            alignment
        )

    _, _, rev = w.mutate(attach, rev)
    return {"revision": rev, "asset_id": asset.id, "cached": False, "compute": alignment["compute"]}


def decode_speech(path):
    import numpy as np
    from .media import FORMATS, binary

    pcm = subprocess.run(
        [
            binary("ffmpeg"),
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            FORMATS[path.suffix.lower()],
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(pcm, dtype="<f4")


if __name__ == "__main__":
    from faster_whisper import WhisperModel

    params = json.load(sys.stdin)
    model = WhisperModel(
        sys.argv[1],
        device=params.get("device", "cpu"),
        compute_type=params.get("precision", "int8"),
        local_files_only=True,
    )
    if params.get("device") == "cuda" and (
        model.model.device != "cuda" or model.model.compute_type != params["precision"]
    ):
        raise RuntimeError("CUDA precision or device mismatch")
    lang = {
        "Tiếng Việt": "vi",
        "English": "en",
        "Français": "fr",
        "日本語": "ja",
        "中文": "zh",
    }.get(params["language"])
    start = perf_counter()
    segments, _ = model.transcribe(
        decode_speech(Path(sys.argv[2])),
        word_timestamps=True,
        hotwords=", ".join(params.get("names", [])) or None,
        language=lang,
        vad_filter=True,
        no_speech_threshold=None,
        temperature=0,
    )
    observations = [
        dict(text=w.word, start_ms=round(w.start * 1000), end_ms=round(w.end * 1000))
        for s in segments
        for w in (s.words or [])
    ]
    result = match_script(params["text"], observations)
    result["inference_seconds"] = round(perf_counter() - start, 3)
    if params.get("measure_vram") and model.model.device == "cuda":
        snapshot = subprocess.check_output(
            ["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory",
             "--format=csv,noheader,nounits"], text=True, timeout=5
        )
        result["allocated_mib"] = max((
            int(memory) for pid, memory in (line.split(",") for line in snapshot.splitlines())
            if pid.strip() == str(os.getpid()) and memory.strip().isdigit()
        ), default=0)
    print(json.dumps(result, ensure_ascii=False))
