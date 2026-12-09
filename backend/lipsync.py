"""Reusable Rhubarb Lip Sync pipeline & active-speaker mouth-animation guard.

Runs local Rhubarb Lip Sync (`-r phonetic -f json`) strictly on isolated dialogue WAVs,
validates mouth cue schemas, caches by audio SHA-256 + configuration version, and enforces
narrative guards so narration, off-screen speech, and supernatural impersonation never
animate the wrong character's mouth.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .storage import StudioError

CONFIG_VERSION = "rhubarb-phonetic-v1"
VALID_VISEMES = frozenset({"A", "B", "C", "D", "E", "F", "G", "H", "X"})
NON_ANIMATED_SOURCES = frozenset({
    "narration",
    "off_screen_dialogue",
    "internal_thought",
    "supernatural_impersonation",
})


def find_rhubarb() -> Path | None:
    """Locate the installed local Rhubarb Lip Sync binary."""
    env_path = os.environ.get("STORY_STUDIO_RHUBARB_BIN", "").strip()
    candidates = [
        Path(env_path) if env_path else None,
        Path.home() / ".local/share/AIStoryStudio/providers/rhubarb-lip-sync/rhubarb",
        Path(shutil.which("rhubarb")) if shutil.which("rhubarb") else None,
    ]
    for cand in candidates:
        if cand and cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def status() -> dict[str, Any]:
    """Report Rhubarb Lip Sync availability and version."""
    exe = find_rhubarb()
    if not exe:
        return {"installed": False, "path": "", "version": "", "recognizer": "phonetic"}
    res = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=10)
    ver = (res.stdout or res.stderr or "").strip()
    return {"installed": True, "path": str(exe), "version": ver, "recognizer": "phonetic"}


def resolve_dialogue_source(
    *,
    kind: str,
    dialogue_source: str = "",
    speaker: str = "",
    actual_speaker: str = "",
    visible_characters: list[str] | tuple[str, ...] | None = None,
    active_speaker: str = "",
    mouth_animation_enabled: bool = False,
) -> tuple[str, str]:
    """Resolve effective ``dialogue_source`` safely for both V2.1 and legacy projects.

    Rules:
    - Narration lines always resolve to ``narration``.
    - Explicit non-empty sources (other than the legacy V2 default ``"narration"`` on a
      ``kind=="dialogue"`` line) are ALWAYS preserved verbatim (e.g. ``off_screen_dialogue``,
      ``supernatural_impersonation``, ``internal_thought``, ``illusory_visual_performance``).
    - Legacy ``kind=="dialogue"`` lines whose ``dialogue_source`` is unset (``""``) or was
      backfilled with the V2 default ``"narration"`` are resolved conservatively:
      * ``on_screen_dialogue`` ONLY when ``mouth_animation_enabled`` is True AND the
        speaker is explicitly present in ``visible_characters`` AND matches ``active_speaker``
        (if set).
      * Otherwise ``off_screen_dialogue`` so off-screen or unconscious characters NEVER
        get wrongly inferred as on-screen speakers.
    """
    src = (dialogue_source or "").strip()
    if kind == "narration":
        return "narration", "explicit_narration_kind"
    if src:
        # Preserve EVERY explicit non-empty dialogue_source verbatim (including explicit "narration")
        return src, "explicit_dialogue_source"
    # Legacy dialogue line with unset ("") dialogue_source: resolve conservatively
    eff_speaker = (actual_speaker or speaker or "").strip()
    vis = set(visible_characters or [])
    if (
        mouth_animation_enabled
        and eff_speaker
        and eff_speaker in vis
        and (not active_speaker or active_speaker == eff_speaker)
    ):
        return "on_screen_dialogue", "legacy_dialogue_inferred_visible"
    return "off_screen_dialogue", "legacy_dialogue_not_visible"


def should_animate_mouth(
    dialogue_source: str,
    actual_speaker: str,
    apparent_speaker: str,
    visible_characters: list[str] | tuple[str, ...],
    target_character: str,
) -> tuple[bool, str]:
    """Authoritative safety guard deciding whether ``target_character`` may animate mouth cues.

    Rules (Sections 8 & 9.4):
    - Never animate during narration, off-screen dialogue, internal thoughts, or
      supernatural off-screen impersonation (e.g., s01-l02 mother-mimic while real mother is outside).
    - Never animate a character not present in ``visible_characters``.
    - For visible illusory visual performance (e.g., s06 old woman, s08-l02 illusory Nương),
      allow animation ONLY on ``apparent_speaker`` when explicitly visible on screen.
    - Never animate the wrong character in a multi-character frame.
    """
    src = (dialogue_source or "narration").strip()
    if src in NON_ANIMATED_SOURCES:
        return False, f"blocked_by_source:{src}"
    if not target_character:
        return False, "missing_target_character"
    vis = set(visible_characters or [])
    if target_character not in vis:
        return False, f"character_not_visible:{target_character}"
    expected = apparent_speaker or actual_speaker
    if src == "illusory_visual_performance":
        if target_character == expected:
            return True, "allowed_illusory_visible_speaker"
        return False, f"wrong_illusory_target:{target_character}!=expected:{expected}"
    if src == "on_screen_dialogue":
        if target_character == (actual_speaker or expected):
            return True, "allowed_on_screen_speaker"
        return False, f"wrong_speaker:{target_character}!=actual:{actual_speaker}"
    return False, f"unknown_source:{src}"


def validate_mouth_cues(data: dict[str, Any]) -> dict[str, Any]:
    """Validate Rhubarb JSON structure, timestamps, and viseme symbols."""
    if not isinstance(data, dict):
        raise StudioError("Dữ liệu mouth cues không phải đối tượng JSON hợp lệ.")
    cues = data.get("mouthCues")
    if not isinstance(cues, list) or not cues:
        raise StudioError("Rhubarb không trả về mouthCues hợp lệ.")
    prev_end = -1e-6
    cleaned = []
    for i, cue in enumerate(cues):
        start = float(cue["start"])
        end = float(cue["end"])
        val = str(cue["value"]).strip().upper()
        if val not in VALID_VISEMES:
            raise StudioError(f"Viseme không hợp lệ ở cue #{i}: {val}")
        if start < -1e-4 or end <= start or start < prev_end - 1e-3:
            raise StudioError(f"Mốc thời gian mouthCue #{i} không hợp lệ ({start}..{end}).")
        prev_end = end
        cleaned.append({"start": round(start, 4), "end": round(end, 4), "value": val})
    meta = dict(data.get("metadata") or {})
    meta.setdefault("duration", cleaned[-1]["end"])
    return {"metadata": meta, "mouthCues": cleaned}


def analyze_wav(
    wav_path: Path,
    cache_dir: Path | None = None,
    recognizer: str = "phonetic",
    character_id: str = "",
) -> dict[str, Any]:
    """Run Rhubarb Lip Sync (`-r phonetic -f json`) on an isolated dialogue WAV with SHA-256 caching."""
    wav_path = Path(wav_path)
    if not wav_path.is_file():
        raise StudioError(f"Không tìm thấy tệp WAV thoại: {wav_path}")
    wav_sha = hashlib.sha256(wav_path.read_bytes()).hexdigest()
    cache_key = hashlib.sha256(f"{wav_sha}:{recognizer}:{CONFIG_VERSION}".encode()).hexdigest()[:24]
    cache_file = (Path(cache_dir) / f"{cache_key}.json") if cache_dir else None

    if cache_file and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if cached.get("wav_sha256") == wav_sha and cached.get("config_version") == CONFIG_VERSION:
                cached["cached"] = True
                return cached
        except (OSError, ValueError):
            pass

    exe = find_rhubarb()
    if not exe:
        raise StudioError("Chưa cài Rhubarb Lip Sync cục bộ.")

    cmd = [str(exe), "-r", recognizer, "-f", "json", str(wav_path)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise StudioError(f"Rhubarb thất bại (mã {res.returncode}): {(res.stderr or res.stdout).strip()[:300]}")
    parsed = validate_mouth_cues(json.loads(res.stdout))
    payload = {
        "schema_version": 1,
        "config_version": CONFIG_VERSION,
        "recognizer": recognizer,
        "character_id": character_id,
        "wav_path": str(wav_path),
        "wav_sha256": wav_sha,
        "cache_key": cache_key,
        "cached": False,
        "cue_count": len(parsed["mouthCues"]),
        "duration_s": round(float(parsed["metadata"].get("duration", 0.0)), 4),
        "metadata": parsed["metadata"],
        "mouthCues": parsed["mouthCues"],
        "accuracy_note": (
            "Rhubarb phonetic recognizer maps acoustic energy/formants to Preston Blair visemes (A-H, X). "
            "It produces responsive Vietnamese mouth rhythm and clean pause closures, though not linguistically "
            "exact Vietnamese phoneme-to-viseme correspondence."
        ),
    }
    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def viseme_at(cues: list[dict[str, Any]], time_s: float) -> str:
    """Return the active viseme ('X' when silent/outside bounds) at ``time_s``."""
    if time_s < 0:
        return "X"
    for cue in cues:
        if cue["start"] <= time_s < cue["end"]:
            return cue["value"]
    return "X"
