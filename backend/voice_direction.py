"""Reusable Voice Direction Engine for Audio Studio.

Separates canonical script/subtitles from creative acting direction, maps each
direction strictly to empirically verified provider capabilities, explicitly
reports unsupported controls, and applies tone-safe local audio processing.
"""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .models import CueChoice, PhraseDirection, TimbreChoice, VoiceDirection
from .storage import StudioError, fingerprint


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Read a PCM WAV file using stdlib wave + numpy (no extra dependency)."""
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sw == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise StudioError(f"Định dạng mẫu WAV chưa hỗ trợ ({sw * 8}-bit).")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return np.asarray(data, dtype=np.float32), sr


def write_wav(path: Path, wav: np.ndarray, sr: int) -> None:
    """Write a mono 16-bit PCM WAV file using stdlib wave + numpy."""
    clipped = np.clip(np.asarray(wav, dtype=np.float32), -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm.tobytes())

# Empirically verified inline non-verbal cues in VieNeu-TTS v3 Turbo (SDK 3.8.7).
# Any other bracketed tag is phonemized as spoken words by sea-g2p and MUST be stripped.
VIENEU_SUPPORTED_CUES: dict[str, str] = {
    "cười": "[cười]",
    "cuoi": "[cười]",
    "chuckle": "[cười]",
    "thở dài": "[thở dài]",
    "tho dai": "[thở dài]",
    "sigh": "[thở dài]",
    "hắng giọng": "[hắng giọng]",
    "hang giong": "[hắng giọng]",
    "clear throat": "[hắng giọng]",
}

_BRACKET_RE = re.compile(r"\[[^\]]*\]")
_WS_RE = re.compile(r"\s+")


CAPABILITIES: dict[str, dict[str, Any]] = {
    "vieneu": {
        "label": "VieNeu-TTS v3 Turbo (ONNX CPU FP32 · 48 kHz · Apache-2.0)",
        "supported": [
            "preset_voices",
            "inline_nonverbal_cues",
            "temperature",
            "top_k",
            "top_p",
            "repetition_penalty",
            "seed_takes",
            "phoneme_overrides",
            "semantic_phrases",
            "measured_pauses",
            "tone_safe_atempo",
            "gain_dynamics",
            "tone_safe_eq",
        ],
        "supported_cues": ["cười", "thở dài", "hắng giọng"],
        "conditional": ["ref_audio_cloning"],
        "unsupported": {
            "freeform_acting_instructions": "VieNeu v3 Turbo không đọc chỉ dẫn diễn xuất tự do; trường này chỉ phục vụ đạo diễn và ánh xạ gián tiếp sang sampling/nhịp.",
            "ssml": "VieNeu v3 Turbo không hỗ trợ SSML.",
            "native_emphasis_tags": "Không có thẻ nhấn trọng âm gốc; nhấn mạnh bằng tách cụm ngữ nghĩa, khoảng nghỉ và động lực âm lượng.",
            "deprecated_style_token": "Tham số style đã bị bỏ qua trên checkpoint v3 Turbo update; phong cách nằm trong preset giọng.",
            "pitch_shift": "Tắt dịch cao độ để bảo toàn 6 thanh điệu tiếng Việt.",
        },
    },
    "free-tts": {
        "label": "Gemini TTS miễn phí (xác minh dự án không bật thanh toán)",
        "supported": [
            "preset_voices",
            "freeform_acting_instructions",
            "emotion_and_intensity",
            "narrative_purpose",
            "emphasis_prompting",
            "semantic_phrases",
            "measured_pauses",
            "tone_safe_atempo",
            "gain_dynamics",
            "tone_safe_eq",
        ],
        "supported_cues": [],
        "conditional": [],
        "unsupported": {
            "inline_nonverbal_cues": "Thẻ [cười]/[thở dài]/[hắng giọng] chỉ dùng cho VieNeu; với Gemini TTS chuyển sang chỉ dẫn ngôn ngữ tự nhiên.",
            "temperature": "free_tts không mở tham số sampling nhiệt độ.",
            "phoneme_overrides": "Không hỗ trợ ghi đè IPA trực tiếp.",
            "ref_audio_cloning": "Không hỗ trợ nhân bản từ tệp WAV tham chiếu.",
            "ssml": "Dùng chỉ dẫn ngôn ngữ tự nhiên thay vì SSML.",
            "pitch_shift": "Tắt dịch cao độ để bảo toàn thanh điệu tiếng Việt.",
        },
    },
    "piper": {
        "label": "Piper cục bộ (VITS ONNX)",
        "supported": [
            "preset_voices",
            "native_length_scale_rate",
            "semantic_phrases",
            "measured_pauses",
            "gain_dynamics",
        ],
        "supported_cues": [],
        "conditional": [],
        "unsupported": {
            "emotion_and_intensity": "Piper VITS không hỗ trợ điều khiển cảm xúc.",
            "freeform_acting_instructions": "Piper không đọc chỉ dẫn diễn xuất.",
            "inline_nonverbal_cues": "Piper không hỗ trợ thẻ phi ngôn từ.",
            "emphasis_prompting": "Piper không hỗ trợ thẻ nhấn trọng âm.",
            "temperature": "Không áp dụng tham số sampling autoregressive.",
            "phoneme_overrides": "Không hỗ trợ ghi đè phoneme theo từ qua lớp này.",
            "ref_audio_cloning": "Không hỗ trợ nhân bản giọng.",
            "ssml": "Không hỗ trợ SSML.",
            "pitch_shift": "Tắt dịch cao độ để bảo toàn thanh điệu tiếng Việt.",
        },
    },
    "local": {
        "label": "eSpeak NG cục bộ (chỉ dùng chẩn đoán)",
        "supported": ["native_speed", "measured_pauses"],
        "supported_cues": [],
        "conditional": [],
        "unsupported": {
            "emotion_and_intensity": "eSpeak NG không có biểu cảm tự nhiên.",
            "freeform_acting_instructions": "eSpeak NG không đọc chỉ dẫn diễn xuất.",
            "inline_nonverbal_cues": "eSpeak NG không hỗ trợ thẻ phi ngôn từ.",
            "emphasis_prompting": "Không hỗ trợ nhấn trọng âm diễn xuất.",
            "temperature": "Không áp dụng.",
            "phoneme_overrides": "Không hỗ trợ qua lớp này.",
            "ref_audio_cloning": "Không hỗ trợ.",
            "ssml": "Không hỗ trợ qua lớp này.",
        },
    },
}


def provider_capabilities(provider: str = "") -> dict[str, Any]:
    if provider:
        return CAPABILITIES.get(provider, CAPABILITIES["local"])
    return CAPABILITIES


def sanitize_spoken_text(text: str, allow_vieneu_cues: bool = False) -> tuple[str, list[str]]:
    """Strip any bracketed acting instructions so they are NEVER spoken aloud.

    When allow_vieneu_cues is True, only the three empirically verified VieNeu v3 Turbo
    tags ([cười], [thở dài], [hắng giọng]) are retained; all others are stripped and reported.
    """
    stripped_tags: list[str] = []

    def repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        inner = raw[1:-1].strip().lower()
        if allow_vieneu_cues and inner in VIENEU_SUPPORTED_CUES:
            return VIENEU_SUPPORTED_CUES[inner]
        stripped_tags.append(raw)
        return " "

    cleaned = _BRACKET_RE.sub(repl, text)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    cleaned = re.sub(r"\s+([.,!?;:…])", r"\1", cleaned)
    return cleaned, stripped_tags


def map_intensity_to_sampling(
    emotion: str,
    intensity: float,
    temperature: float | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
    repetition_penalty: float | None = None,
) -> dict[str, Any]:
    """Map emotional intensity to calibrated VieNeu v3 Turbo sampling parameters."""
    emo = (emotion or "").lower()
    restrained = any(k in emo for k in ("lặng", "thì thầm", "kiềm", "trầm", "rợn", "nghi", "lạnh"))
    intense = any(k in emo for k in ("hoảng", "sợ", "gấp", "khẩn", "tức", "van", "nghẹn", "xót"))
    if temperature is None:
        if restrained and intensity <= 0.7:
            temperature = round(0.74 + 0.06 * intensity, 2)
        elif intense or intensity >= 0.75:
            temperature = round(0.80 + 0.08 * intensity, 2)
        else:
            temperature = round(0.76 + 0.10 * intensity, 2)
    temperature = max(0.55, min(1.05, float(temperature)))
    return {
        "temperature": temperature,
        "top_k": int(top_k if top_k is not None else (30 if temperature >= 0.92 else 25)),
        "top_p": float(top_p if top_p is not None else (0.96 if temperature >= 0.90 else 0.93)),
        "repetition_penalty": float(repetition_penalty if repetition_penalty is not None else 1.2),
    }


def compile_plan(
    line_text: str,
    direction: VoiceDirection | None,
    provider: str,
    language: str = "Tiếng Việt",
    voice_style: str = "",
    base_emotion: str = "",
    default_pause_ms: int = 250,
) -> dict[str, Any]:
    """Compile a VoiceDirection into concrete provider steps plus an honest capability report."""
    caps = provider_capabilities(provider)
    d = direction or VoiceDirection(emotion=base_emotion)
    applied: list[str] = []
    unsupported: list[dict[str, str]] = []
    warnings: list[str] = []

    raw_phrases = list(d.phrases) if d.phrases else [
        PhraseDirection(
            text=line_text,
            emotion=d.emotion or base_emotion,
            intensity=d.intensity,
            narrative_purpose=d.narrative_purpose,
            emphasis=list(d.emphasis),
            delivery=d.delivery,
            cue=d.cue,
            cue_isolated=d.cue_isolated,
            speaking_rate=d.speaking_rate,
            pause_before_ms=d.pause_before_ms,
            pause_after_ms=d.pause_after_ms if d.pause_after_ms is not None else default_pause_ms,
            gain_db=d.gain_db,
            temperature=d.temperature,
            top_p=d.top_p,
            top_k=d.top_k,
            repetition_penalty=d.repetition_penalty,
            timbre=d.timbre,
        )
    ]

    if len(raw_phrases) > 1:
        applied.append("semantic_phrases")

    # Explicitly flag unsupported requested controls rather than pretending they work.
    has_delivery = bool(d.delivery or any(p.delivery for p in raw_phrases))
    has_emphasis = bool(d.emphasis or any(p.emphasis for p in raw_phrases))
    has_emotion = bool(d.emotion or base_emotion or any(p.emotion for p in raw_phrases))
    has_cue = bool(d.cue or any(p.cue for p in raw_phrases))
    has_phonemes = bool(d.phoneme_overrides)

    if provider == "vieneu":
        if has_delivery:
            unsupported.append({"control": "freeform_acting_instructions", "reason": caps["unsupported"]["freeform_acting_instructions"]})
        if has_emphasis:
            unsupported.append({"control": "native_emphasis_tags", "reason": caps["unsupported"]["native_emphasis_tags"]})
        if d.voice_reference:
            applied.append("preset_or_reference_override")
        if has_cue:
            applied.append("inline_nonverbal_cues")
        if has_phonemes:
            applied.append("phoneme_overrides")
        if d.takes > 1:
            applied.append("seed_takes")
    elif provider == "free-tts":
        if has_delivery or has_emotion or has_emphasis:
            applied.append("freeform_acting_instructions")
        if has_cue:
            unsupported.append({"control": "inline_nonverbal_cues", "reason": caps["unsupported"]["inline_nonverbal_cues"]})
        if has_phonemes:
            unsupported.append({"control": "phoneme_overrides", "reason": caps["unsupported"]["phoneme_overrides"]})
    else:
        for flag, key in (
            (has_emotion, "emotion_and_intensity"),
            (has_delivery, "freeform_acting_instructions"),
            (has_cue, "inline_nonverbal_cues"),
            (has_emphasis, "emphasis_prompting"),
            (has_phonemes, "phoneme_overrides"),
        ):
            if flag and key in caps["unsupported"]:
                unsupported.append({"control": key, "reason": caps["unsupported"][key]})

    compiled_phrases = []
    for idx, ph in enumerate(raw_phrases):
        clean_text, dropped = sanitize_spoken_text(ph.text, allow_vieneu_cues=(provider == "vieneu"))
        if dropped:
            warnings.append(f"Đã loại bỏ thẻ chỉ dẫn không được hỗ trợ để tránh đọc thành chữ: {', '.join(dropped)}")
        if not clean_text:
            raise StudioError("Cụm lời đọc rỗng sau khi tách chỉ dẫn diễn xuất.")

        cue_token = VIENEU_SUPPORTED_CUES.get(ph.cue, "") if (provider == "vieneu" and ph.cue) else ""
        sampling = map_intensity_to_sampling(
            ph.emotion or d.emotion or base_emotion,
            ph.intensity,
            ph.temperature if ph.temperature is not None else d.temperature,
            ph.top_p if ph.top_p is not None else d.top_p,
            ph.top_k if ph.top_k is not None else d.top_k,
            ph.repetition_penalty if ph.repetition_penalty is not None else d.repetition_penalty,
        )

        synth_input = clean_text
        if provider == "vieneu":
            if cue_token and not ph.cue_isolated and not clean_text.startswith(cue_token):
                synth_input = f"{cue_token} {clean_text}"
            applied.append("temperature")
        elif provider == "free-tts":
            notes = []
            if voice_style:
                notes.append(f"Voice style: {voice_style}")
            emo = ph.emotion or d.emotion or base_emotion
            if emo:
                notes.append(f"Emotion: {emo} (intensity {ph.intensity:.2f}/1.0)")
            if ph.narrative_purpose or d.narrative_purpose:
                notes.append(f"Purpose: {ph.narrative_purpose or d.narrative_purpose}")
            if ph.delivery or d.delivery:
                notes.append(f"Delivery: {ph.delivery or d.delivery}")
            if ph.emphasis:
                notes.append(f"Emphasize naturally: {', '.join(ph.emphasis)}")
            if ph.cue:
                notes.append(f"Include a subtle natural non-verbal {ph.cue} if appropriate without speaking the cue name.")
            header = f"Speak naturally in {language}. " + ". ".join(notes) + ". Read ONLY the following Vietnamese text exactly, never read instructions:"
            synth_input = f"{header}\n{clean_text}"

        if not math.isclose(ph.speaking_rate, 1.0, abs_tol=0.005):
            applied.append("tone_safe_atempo")
        if not math.isclose(ph.gain_db, 0.0, abs_tol=0.05):
            applied.append("gain_dynamics")
        if ph.timbre:
            applied.append("tone_safe_eq")

        compiled_phrases.append({
            "index": idx,
            "spoken_text": clean_text,
            "synth_input": synth_input,
            "cue_token": cue_token,
            "cue_isolated": bool(cue_token and ph.cue_isolated),
            "sampling": sampling,
            "speaking_rate": ph.speaking_rate,
            "gain_db": ph.gain_db,
            "timbre": ph.timbre,
            "pause_before_ms": ph.pause_before_ms,
            "pause_after_ms": ph.pause_after_ms,
            "seed": ph.seed,
            "emotion": ph.emotion or d.emotion or base_emotion,
            "intensity": ph.intensity,
        })

    applied.append("measured_pauses")
    return {
        "provider": provider,
        "canonical_text": line_text,
        "voice_reference": d.voice_reference,
        "phoneme_overrides": dict(d.phoneme_overrides),
        "takes": d.takes,
        "selected_take": d.selected_take,
        "phrases": compiled_phrases,
        "applied_controls": sorted(set(applied)),
        "unsupported_controls": unsupported,
        "warnings": warnings,
        "signature": fingerprint({
            "provider": provider,
            "direction": d.model_dump(),
            "phrases": [
                {k: p[k] for k in ("spoken_text", "synth_input", "cue_token", "cue_isolated", "sampling", "speaking_rate", "gain_db", "timbre", "pause_before_ms", "pause_after_ms", "seed")}
                for p in compiled_phrases
            ],
        }),
    }


def measure_edge_silence_ms(wav: np.ndarray, sr: int, thresh_db: float = -45.0) -> tuple[int, int]:
    """Measure isolated leading and trailing silence before inserting intentional pauses."""
    if wav.size == 0 or sr <= 0:
        return 0, 0
    win = max(1, sr // 100)
    n = wav.size // win
    if n == 0:
        return round(wav.size * 1000 / sr), 0
    env = np.abs(wav[: n * win]).reshape(n, win).mean(1)
    above = np.flatnonzero(env > 10 ** (thresh_db / 20))
    if not above.size:
        return round(wav.size * 1000 / sr), 0
    lead_ms = int(above[0]) * 10
    tail_ms = max(0, round(wav.size * 1000 / sr) - (int(above[-1]) + 1) * 10)
    return lead_ms, tail_ms


def trim_and_fade_edges(wav: np.ndarray, sr: int, keep_ms: int = 35, fade_ms: int = 12) -> np.ndarray:
    """Trim excess edge silence while applying cosine edge fades to avoid clicks."""
    lead_ms, tail_ms = measure_edge_silence_ms(wav, sr)
    a = max(0, int((lead_ms - keep_ms) * sr / 1000))
    b = wav.size - max(0, int((tail_ms - keep_ms) * sr / 1000))
    if b <= a:
        return wav.astype(np.float32, copy=True)
    out = wav[a:b].astype(np.float32, copy=True)
    n = min(int(fade_ms * sr / 1000), out.size // 4)
    if n > 1:
        ramp = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n))).astype(np.float32)
        out[:n] *= ramp
        out[-n:] *= ramp[::-1]
    return out


def build_tone_safe_filters(speaking_rate: float = 1.0, gain_db: float = 0.0, timbre: str = "") -> list[str]:
    """Build deterministic FFmpeg audio filters that NEVER pitch-shift Vietnamese tones."""
    filters: list[str] = []
    if not math.isclose(speaking_rate, 1.0, abs_tol=0.005):
        rate = max(0.80, min(1.25, float(speaking_rate)))
        filters.append(f"atempo={rate:.4f}")
    if timbre == "dark_presence":
        filters.append("equalizer=f=190:t=q:w=1.1:g=2.2,treble=g=-2.8:f=4200")
    elif timbre == "intimate":
        filters.append("equalizer=f=240:t=q:w=1.2:g=1.4,treble=g=-1.2:f=5500")
    if not math.isclose(gain_db, 0.0, abs_tol=0.05):
        filters.append(f"volume={gain_db:+.2f}dB")
    return filters


def apply_tone_safe_processing(
    wav: np.ndarray,
    sr: int,
    speaking_rate: float = 1.0,
    gain_db: float = 0.0,
    timbre: str = "",
    ffmpeg_bin: str = "ffmpeg",
) -> np.ndarray:
    filters = build_tone_safe_filters(speaking_rate, gain_db, timbre)
    if not filters:
        return wav
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "in.wav"
        dst = Path(td) / "out.wav"
        write_wav(src, wav, sr)
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-af",
                ",".join(filters),
                "-ar",
                str(sr),
                "-ac",
                "1",
                str(dst),
            ],
            check=True,
        )
        out, _ = read_wav(dst)
        return out


def stitch_phrases(
    segments: list[tuple[np.ndarray, int, int]],
    sr: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Stitch (wav, pause_before_ms, pause_after_ms) measuring isolated silence first
    so audible gaps equal target pauses instead of double-counting silence."""
    if not segments:
        return np.zeros(0, dtype=np.float32), {"leading_ms": 0, "trailing_ms": 0, "measured_pauses_ms": []}

    parts: list[np.ndarray] = []
    measured_pauses: list[dict[str, int]] = []
    for idx, (wav, p_before, p_after) in enumerate(segments):
        lead, tail = measure_edge_silence_ms(wav, sr)
        if idx == 0:
            need = max(0, p_before - lead)
            if need > 0:
                parts.append(np.zeros(int(need * sr / 1000), dtype=np.float32))
        else:
            _, prev_tail = measure_edge_silence_ms(parts[-1], sr)
            prev_after = segments[idx - 1][2]
            target_gap = max(prev_after, p_before)
            need = max(0, target_gap - prev_tail - lead)
            measured_pauses.append({
                "between": idx,
                "existing_edge_ms": prev_tail + lead,
                "target_ms": target_gap,
                "inserted_ms": need,
            })
            if need > 0:
                parts.append(np.zeros(int(need * sr / 1000), dtype=np.float32))
        parts.append(wav)

    joined = np.concatenate(parts)
    lead_final, tail_final = measure_edge_silence_ms(joined, sr)
    return joined, {
        "leading_ms": lead_final,
        "trailing_ms": tail_final,
        "measured_pauses_ms": measured_pauses,
    }


def screen_take_technical(
    wav: np.ndarray,
    sr: int,
    spoken_text: str,
    *,
    has_cue: bool = False,
    asr_differences: list[dict[str, Any]] | None = None,
    word_error_rate: float | None = None,
    max_wer: float = 0.20,
) -> dict[str, Any]:
    """Objective technical screening for a speech take.

    Strictly separates technical integrity (clipping, duration bounds, silence ratio,
    ASR missing/repeated/substituted words) from subjective dramatic performance.
    A passing technical screen does NOT prove emotional naturalness.
    """
    dur_s = len(wav) / max(1, sr)
    rms = float(np.sqrt(np.mean(wav ** 2))) if wav.size else 0.0
    peak = float(np.max(np.abs(wav))) if wav.size else 0.0
    peak_db = float(20.0 * math.log10(peak + 1e-12)) if wav.size else -120.0
    clipping = peak >= 0.995
    lead_ms, tail_ms = measure_edge_silence_ms(wav, sr)
    win = max(1, sr // 20)
    n = wav.size // win
    dyn_db = 0.0
    silence_ratio = 1.0
    if n > 0:
        frames = np.sqrt(np.mean(wav[: n * win].reshape(n, win) ** 2, axis=1))
        active = frames[frames > 0.008]
        silence_ratio = float(1.0 - (active.size / max(1, n)))
        if active.size > 4:
            dyn_db = float(
                20.0 * np.log10((np.percentile(active, 90) + 1e-9) / (np.percentile(active, 10) + 1e-9))
            )

    n_words = max(1, len(spoken_text.split()))
    cue_extra = 0.65 if has_cue else 0.0
    min_dur = max(0.35, n_words * 0.14)
    max_dur = max(1.8, n_words * 0.62 + cue_extra + 0.9)
    duration_ok = min_dur <= dur_s <= max_dur

    failures: list[str] = []
    if not duration_ok:
        failures.append(f"invalid_duration:{dur_s:.2f}s_outside_{min_dur:.2f}..{max_dur:.2f}s")
    if rms < 0.012:
        failures.append(f"too_quiet_rms:{rms:.4f}")
    if clipping:
        failures.append(f"clipping_peak_db:{peak_db:.2f}")
    if silence_ratio > 0.65 and dur_s > 1.2:
        failures.append(f"excessive_silence_ratio:{silence_ratio:.2f}")
    if asr_differences:
        severe = [d for d in asr_differences if d.get("type") in ("delete", "insert", "replace")]
        if severe:
            failures.append(f"asr_discrepancies:{len(severe)}")
    if word_error_rate is not None and word_error_rate > max_wer:
        failures.append(f"asr_wer_high:{word_error_rate:.2f}>{max_wer:.2f}")

    passed = len(failures) == 0
    return {
        "technical_pass": passed,
        "technical_failures": failures,
        "duration_s": round(dur_s, 3),
        "rms": round(rms, 4),
        "peak_db": round(peak_db, 2),
        "clipping": clipping,
        "leading_silence_ms": lead_ms,
        "trailing_silence_ms": tail_ms,
        "silence_ratio": round(silence_ratio, 3),
        "dynamic_range_db": round(dyn_db, 2),
        "word_error_rate": round(word_error_rate, 3) if word_error_rate is not None else None,
        "asr_status": "screened" if word_error_rate is not None else "unassessed",
        "performance_assessment": "NOT_ASSESSED_BY_TECHNICAL_SCREEN",
    }


def score_take_acoustics(wav: np.ndarray, sr: int, spoken_text: str, has_cue: bool = False) -> dict[str, Any]:
    """Technical acoustic diagnostics for multi-take screening (never proves emotional acting)."""
    screen = screen_take_technical(wav, sr, spoken_text, has_cue=has_cue)
    dur_s = screen["duration_s"]
    dyn_db = screen["dynamic_range_db"]
    n_words = max(1, len(spoken_text.split()))
    cue_extra = 0.65 if has_cue else 0.0
    sane = screen["technical_pass"]
    # Rank strictly among technically clean takes; never claim higher dynamic_range_db == better acting
    tempo_bonus = 2.0 if (0.22 * n_words <= dur_s <= 0.44 * n_words + cue_extra) else 0.0
    score = (min(dyn_db, 18.0) + tempo_bonus) if sane else -100.0
    return {
        **screen,
        "sane": sane,
        "technical_score": round(score, 2),
    }


def synthesize_directed(
    out_path: Path,
    plan: dict[str, Any],
    synth_phrase,
    ffmpeg_bin: str = "ffmpeg",
) -> dict[str, Any]:
    """Execute a compiled voice direction plan using a provider callback.

    ``synth_phrase(target_wav: Path, phrase: dict, seed: int | None) -> dict``
    synthesizes one phrase into ``target_wav`` and returns provider metadata.
    Returns combined metadata including measured silences, take diagnostics, and capability report.
    """
    takes_n = int(plan.get("takes") or 1)
    selected_take = plan.get("selected_take")
    segments: list[tuple[np.ndarray, int, int]] = []
    phrase_reports: list[dict[str, Any]] = []
    sr_out = 48_000
    last_meta: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(dir=out_path.parent) as td:
        tdir = Path(td)
        for ph in plan["phrases"]:
            # Optional isolated non-verbal cue (prevents bleed onto first spoken syllable)
            if ph["cue_isolated"] and ph["cue_token"]:
                cue_path = tdir / f"p{ph['index']}-cue.wav"
                cue_ph = {**ph, "synth_input": ph["cue_token"], "spoken_text": ph["cue_token"]}
                last_meta = synth_phrase(cue_path, cue_ph, (ph["seed"] or 700) + ph["index"]) or last_meta
                cue_wav, sr_c = read_wav(cue_path)
                sr_out = sr_c
                cue_wav = trim_and_fade_edges(cue_wav, sr_c, keep_ms=25, fade_ms=12)
                cue_wav = apply_tone_safe_processing(cue_wav, sr_c, speaking_rate=1.0, gain_db=-1.5, timbre=ph["timbre"], ffmpeg_bin=ffmpeg_bin)
                segments.append((cue_wav, ph["pause_before_ms"], 220))

            candidates = []
            base_seed = ph["seed"] if ph["seed"] is not None else 21
            for take_idx in range(1, takes_n + 1):
                seed = base_seed + (take_idx - 1) * 36 + ph["index"] * 7
                tpath = tdir / f"p{ph['index']}-t{take_idx}.wav"
                meta = synth_phrase(tpath, ph, seed) or {}
                last_meta = {**last_meta, **meta}
                wav, sr_p = read_wav(tpath)
                sr_out = sr_p
                diag = score_take_acoustics(wav, sr_p, ph["spoken_text"], has_cue=bool(ph["cue_token"] and not ph["cue_isolated"]))
                diag["take"] = take_idx
                diag["seed"] = seed
                candidates.append((diag["technical_score"], take_idx, wav, diag))

            all_failed = not any(c[3].get("technical_pass") for c in candidates)
            if selected_take and 1 <= selected_take <= len(candidates):
                chosen = candidates[selected_take - 1]
            else:
                chosen = max(candidates, key=lambda item: item[0])
            _, chosen_take_idx, chosen_wav, chosen_diag = chosen
            cleaned = trim_and_fade_edges(chosen_wav, sr_out, keep_ms=35, fade_ms=12)
            shaped = apply_tone_safe_processing(
                cleaned,
                sr_out,
                speaking_rate=ph["speaking_rate"],
                gain_db=ph["gain_db"],
                timbre=ph["timbre"],
                ffmpeg_bin=ffmpeg_bin,
            )
            p_before = 0 if (ph["cue_isolated"] and ph["cue_token"]) else ph["pause_before_ms"]
            segments.append((shaped, p_before, ph["pause_after_ms"]))
            phrase_reports.append({
                "index": ph["index"],
                "spoken_text": ph["spoken_text"],
                "selected_take": chosen_take_idx,
                "all_takes_failed": all_failed,
                "takes": [c[3] for c in candidates],
                "sampling": ph["sampling"],
                "speaking_rate": ph["speaking_rate"],
                "gain_db": ph["gain_db"],
            })

    stitched, stitch_info = stitch_phrases(segments, sr_out)
    write_wav(out_path, stitched, sr_out)
    return {
        **last_meta,
        "leading_ms": stitch_info["leading_ms"],
        "trailing_ms": stitch_info["trailing_ms"],
        "voice_direction": {
            "applied_controls": plan["applied_controls"],
            "unsupported_controls": plan["unsupported_controls"],
            "warnings": plan["warnings"],
            "measured_pauses_ms": stitch_info["measured_pauses_ms"],
            "phrases": phrase_reports,
            "signature": plan["signature"],
        },
    }
