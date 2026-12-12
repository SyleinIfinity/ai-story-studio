"""Centralized semantic and timestamped file naming for AI Story Studio.

Standard format:
    noi-dung-HHhMM-DD-MM-YYYY.extension

Rules:
- Meaningful Vietnamese content slug without diacritics (ASCII lowercase, hyphenated).
- 24-hour zero-padded hour/minute and DD-MM-YYYY date in Asia/Ho_Chi_Minh timezone.
- Collision avoidance appends a sequence number (-02, -03, ...) BEFORE the timestamp.
- Current editable configuration documents keep stable non-timestamped paths because
  their version history is managed by local Git.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

UUID_NAME_RE = re.compile(r"^[0-9a-f]{24,36}(\.[a-z0-9]+)?$", re.IGNORECASE)
TIMESTAMP_SUFFIX_RE = re.compile(r"-\d{2}h\d{2}-\d{2}-\d{2}-\d{4}$")

# Canonical category -> workspace-relative directory mapping.
CATEGORY_DIRS: dict[str, str] = {
    "narration": "audio/narration",
    "dialogue": "audio/dialogue",
    "ambience": "audio/ambience",
    "sound-effects": "audio/sound-effects",
    "music": "audio/music",
    "mixes": "audio/mixes",
    "characters": "visual/characters",
    "expressions": "visual/animation/facial-expressions",
    "facial-expressions": "visual/animation/facial-expressions",
    "mouth-sprites": "visual/animation/mouth-sprites",
    "scenes": "visual/scenes",
    "backgrounds": "visual/backgrounds",
    "illustrations": "visual/illustrations",
    "props": "visual/props",
    "overlays": "visual/overlays",
    "effects": "visual/effects",
    "thumbnails": "visual/thumbnails",
    "compositions": "editing/compositions",
    "subtitles": "editing/subtitles",
    "exports": "output",
}

# Stable configuration/document filenames that must NOT receive timestamps.
STABLE_DOCUMENT_PATHS = frozenset(
    {
        "project.json",
        "AGENTS.md",
        "README.md",
        "HANDOFF.md",
        ".gitignore",
        "story/manuscript.md",
        "story/metadata.json",
        "story/outline.json",
        "story/visual-style.json",
        "story/story-bible.json",
        "story/story-state.json",
        "story/characters/index.json",
        "story/backgrounds/index.json",
        "story/segments/index.json",
        "audio/plan.json",
        "audio/audio-timeline.json",
        "audio/voice-profiles/index.json",
        "editing/storyboard.json",
        "editing/timeline.json",
        "editing/asset-manifest.json",
        "editing/render-settings.json",
        "editing/production-requests.json",
        "visual/style.json",
        "output/bundle-manifest.json",
    }
)


def now_vn(dt: datetime | None = None) -> datetime:
    """Return a timezone-aware datetime in Asia/Ho_Chi_Minh."""
    if dt is None:
        return datetime.now(VN_TZ)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).astimezone(VN_TZ)
    return dt.astimezone(VN_TZ)


def parse_iso_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into Asia/Ho_Chi_Minh, or None if invalid."""
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return now_vn(parsed)


def format_timestamp(dt: datetime | None = None) -> str:
    """Format datetime as HHhMM-DD-MM-YYYY in Asia/Ho_Chi_Minh."""
    local = now_vn(dt)
    return local.strftime("%Hh%M-%d-%m-%Y")


def slugify_vn(text: str, *, max_len: int = 64, fallback: str = "tai-nguyen") -> str:
    """Convert Vietnamese/Unicode text to a clean lowercase hyphenated ASCII slug."""
    if not text:
        return fallback
    replaced = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", replaced)
    ascii_only = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    lowered = ascii_only.lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    # Strip any pre-existing timestamp tail so re-naming doesn't double-stamp.
    cleaned = TIMESTAMP_SUFFIX_RE.sub("", cleaned).strip("-")
    if not cleaned:
        return fallback
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("-")
        if "-" in cleaned and len(cleaned) > max_len - 10:
            # Prefer breaking cleanly on a word boundary when near max_len.
            cut = cleaned.rsplit("-", 1)[0]
            if len(cut) >= max(8, max_len // 2):
                cleaned = cut
    return cleaned or fallback


def is_uuid_filename(filename: str) -> bool:
    """Return True if a filename (basename) is an uninformative hex UUID."""
    return bool(UUID_NAME_RE.match(Path(filename).name))


def normalize_ext(ext: str) -> str:
    cleaned = (ext or "").strip().lower()
    if not cleaned:
        return ""
    return cleaned if cleaned.startswith(".") else "." + cleaned


_NOISE = set(CATEGORY_DIRS) | {
    "agy", "codex", "gemini", "vieneu", "ffmpeg", "generated", "new", "fixed",
    "updated", "final", "visual", "animation",
}
_NOISE_PHRASES = ("tham-chieu", "2d-cartoon", "anh-bia", "mouth-sprites", "facial-expressions",
                  "sound-effects")
_ID = re.compile(r"s\d+(?:-(?:sh|l)\d+)?|t\d+")
_STABLE_NAMES = {Path(path).name for path in STABLE_DOCUMENT_PATHS}


def compact_slug(content: str, *, project_title: str = "", max_len: int = 21,
                 fallback: str = "tai-nguyen",
                 priority_terms: Iterable[str] | None = None) -> str:
    """Prefer production IDs and optional project terms when shortening a media label."""
    # A label copied from an allocated media filename may include its sequence and timestamp.
    content = re.sub(r"(?:-\d{2,})?-\d{2}h\d{2}-\d{2}-\d{2}-\d{4}(?:\.[a-z0-9]+)?$", "", content, flags=re.I)
    raw = slugify_vn(content, max_len=max(len(content) * 2, 64), fallback="")
    for phrase in _NOISE_PHRASES:
        raw = re.sub(rf"(?<![^-]){phrase}(?![^-])", "", raw)
    parts = [word for word in raw.split("-") if word and word not in _NOISE
             and not re.fullmatch(r"v\d+", word)]
    title = slugify_vn(project_title, max_len=max(64, len(project_title) * 2), fallback="").split("-")
    start = next((i for i, word in enumerate(parts) if not _ID.fullmatch(word)
                  and not re.fullmatch(r"(sh|l)\d+", word)), len(parts))
    if parts[start:start + len(title)] == title:
        del parts[start:start + len(title)]
    units = re.findall(r"s\d+-(?:sh|l)\d+(?=-|$)|[^-]+", "-".join(parts))
    preferred = {slugify_vn(t, max_len=24, fallback="") for t in (priority_terms or ())} - {""}
    def priority(i):
        word = units[i]
        return (0 if _ID.fullmatch(word) else 1 if word in preferred else 2, i)

    chosen = []
    for i in sorted(range(len(units)), key=priority):
        if len(chosen) < 5 and sum(len(units[j]) + 1 for j in chosen) + len(units[i]) <= max_len:
            chosen.append(i)
    return "-".join(units[i] for i in sorted(chosen)) or slugify_vn(fallback, max_len=max_len)[:max_len]


def semantic_filename(
    content: str,
    ext: str,
    *,
    dt: datetime | None = None,
    existing_names: Iterable[str] | None = None,
    directory: Path | None = None,
    max_stem_len: int = 64,
    fallback: str = "tai-nguyen",
    project_title: str = "",
) -> str:
    """Generate a collision-free semantic filename: noi-dung-HHhMM-DD-MM-YYYY.ext.

    When a collision occurs within the same minute, appends -02, -03, ... BEFORE
    the timestamp (e.g. s01-shot-04-bon-cai-bong-02-10h30-09-12-2026.png).
    """
    stamp = format_timestamp(dt)
    dot_ext = normalize_ext(ext)

    basename = Path(content).name
    if (basename in _STABLE_NAMES or re.fullmatch(r".+\.kdenlive\{[^{}]+\}\.ass", basename)) and basename.endswith(dot_ext) and dot_ext:
        return basename
    budget = max(1, 45 - len(stamp) - len(dot_ext) - 1)
    slug = compact_slug(content, max_len=min(max_stem_len, max(1, budget - 3)), fallback=fallback,
                        project_title=project_title)
    # Existing shot-number labels are externally referenced by their exact spelling.
    legacy = slugify_vn(content)
    if re.fullmatch(r"s\d+-shot-\d+(?:-[a-z0-9]+){1,3}", legacy) and len(legacy) <= min(max_stem_len, budget) and all(
        word not in _NOISE and not re.fullmatch(r"v\d+", word) for word in legacy.split("-")
    ):
        slug = legacy
    taken = {Path(name).name.lower() for name in (existing_names or ())}
    if directory is not None and directory.is_dir():
        for entry in directory.iterdir():
            taken.add(entry.name.lower())

    candidate = f"{slug}-{stamp}{dot_ext}"
    if candidate.lower() not in taken:
        return candidate

    seq = 2
    while True:
        candidate = f"{slug}-{seq:02d}-{stamp}{dot_ext}"
        if candidate.lower() not in taken:
            return candidate
        seq += 1


def canonical_asset_relpath(
    category: str,
    kind: str,
    title: str,
    ext: str,
    *,
    dt: datetime | None = None,
    workspace_root: Path | None = None,
    existing_paths: Iterable[str] | None = None,
    prefix: str = "",
    take: int | None = None,
    project_title: str = "",
    char_slug: str = "",
    scene_slug: str = "",
    max_stem_len: int = 64,
) -> str:
    """Return a canonical workspace-relative path for a media asset."""
    ext = normalize_ext(ext)
    original = Path(title)
    stable_name = original.name in _STABLE_NAMES or re.fullmatch(r".+\.kdenlive\{[^{}]+\}\.ass", original.name)
    if stable_name and ext and original.suffix.lower() == ext and not original.is_absolute() and ".." not in original.parts:
        return original.as_posix()
    base_dir = CATEGORY_DIRS.get(category)
    if category == "characters" and char_slug:
        base_dir += "/" + slugify_vn(char_slug)
    if category in ("scenes", "illustrations") and scene_slug:
        base_dir = "visual/scenes/" + slugify_vn(scene_slug)
    if not base_dir:
        base_dir = ("audio/" if kind == "audio" else "visual/") + slugify_vn(
            category, max_len=32, fallback="misc"
        )

    if ext and title.lower().endswith(ext):
        title = Path(title).stem
    parts = []
    if prefix:
        parts.append(prefix)
    clean_title = title or category
    # Avoid duplicating prefix if already present at the start of title.
    if prefix and (slugify_vn(clean_title) + "-").startswith(slugify_vn(prefix) + "-"):
        parts = [clean_title]
    else:
        parts.append(clean_title)
    if take is not None and take >= 1:
        parts.append(f"t{take:02d}")
    label = " ".join(p for p in parts if p)

    folder = (workspace_root / base_dir) if workspace_root is not None else None
    dir_existing = [
        Path(p).name
        for p in (existing_paths or ())
        if Path(p).parent.as_posix() == base_dir
    ]
    filename = semantic_filename(
        label,
        ext,
        dt=dt,
        existing_names=dir_existing,
        directory=folder,
        max_stem_len=max_stem_len,
        project_title=project_title,
    )
    return f"{base_dir}/{filename}"


def bundle_filenames(
    project_title: str,
    *,
    dt: datetime | None = None,
    output_dir: Path | None = None,
    max_stem_len: int = 56,
) -> dict[str, str]:
    """Generate a synchronized 4-file output bundle stem & paths in output/.

    Ensures none of the four deliverable filenames collide in output_dir.
    """
    local_dt = now_vn(dt)
    slug = slugify_vn(project_title, max_len=max_stem_len, fallback="san-pham")
    stamp = format_timestamp(local_dt)

    taken: set[str] = set()
    if output_dir is not None and output_dir.is_dir():
        taken = {entry.name.lower() for entry in output_dir.iterdir()}

    exts = ("wav", "srt", "mp4", "kdenlive")
    seq = 1
    while True:
        stem = f"{slug}-{stamp}" if seq == 1 else f"{slug}-{seq:02d}-{stamp}"
        if not any(f"{stem}.{ext}".lower() in taken for ext in exts):
            break
        seq += 1

    return {
        "stem": stem,
        "timestamp_label": stamp,
        "timestamp_iso": local_dt.isoformat(timespec="seconds"),
        "wav": f"output/{stem}.wav",
        "srt": f"output/{stem}.srt",
        "mp4": f"output/{stem}.mp4",
        "kdenlive": f"output/{stem}.kdenlive",
        "manifest": "output/bundle-manifest.json",
    }
