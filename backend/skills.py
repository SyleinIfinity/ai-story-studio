"""Safe, bounded project-level filmmaking skill discovery and role-based loading.

Reads only audited SKILL.md files from <repo>/.agents/skills/. Never executes
third-party scripts or relaxes CLI sandbox, auth, or quota safeguards.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .storage import APP

SKILLS_DIR = APP / ".agents" / "skills"

ROLE_SKILLS: dict[str, list[str]] = {
    "story": [
        "sw-scene-craft",
        "sw-dialogue",
        "sw-story-structure",
        "sw-character-conflict",
        "sw-format-adaptation",
    ],
    "audio": [
        "performance-direction",
        "dialogue-editing-adr",
        "sound-design-foley",
        "audio-mixing-mastering",
        "music-supervision-scoring",
        "captions-media-accessibility",
    ],
    "visual": [
        "cinematic-shot-direction",
        "storyboard-previsualization",
        "character-design-continuity",
        "editing-montage",
        "lighting-direction",
        "2d-character-rig-animation",
        "motion-design-craft",
        "ffmpeg-media-finishing",
        "remotion-programmatic-video",
        "remotion-render",
    ],
    "quality": [
        "generated-media-qa",
        "performance-direction",
        "cinematic-shot-direction",
        "character-design-continuity",
        "captions-media-accessibility",
        "audio-mixing-mastering",
        "sw-dialogue",
    ],
}

SKILL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "sw-story-structure": ("structure", "cấu trúc", "arc", "mở đầu", "kết", "pacing", "nhịp", "cao trào", "climax", "outline"),
    "sw-scene-craft": ("scene", "cảnh", "turning", "suspense", "hồi hộp", "foreshadow", "cài cắm", "prop", "đạo cụ"),
    "sw-dialogue": ("dialogue", "thoại", "subtext", "ẩn ý", "lời thoại", "xưng hô", "nói"),
    "sw-character-conflict": ("character", "nhân vật", "động cơ", "motivation", "xung đột", "conflict"),
    "sw-format-adaptation": ("adapt", "chuyển thể", "dân gian", "folklore", "truyện", "format", "kịch bản"),
    "cinematic-shot-direction": ("shot", "camera", "góc máy", "close-up", "cận cảnh", "speaker", "người nói", "framing", "bố cục"),
    "storyboard-previsualization": ("storyboard", "phân cảnh", "beat", "nhịp", "previs", "sequence"),
    "character-design-continuity": ("continuity", "nhất quán", "trang phục", "mặt", "character", "nhân vật", "prop", "vết sém", "then"),
    "editing-montage": ("edit", "dựng", "cut", "cắt", "transition", "chuyển cảnh", "montage", "reaction"),
    "lighting-direction": ("light", "ánh sáng", "đèn", "tối", "bóng", "shadow", "night", "đêm"),
    "performance-direction": ("voice", "giọng", "diễn xuất", "cảm xúc", "emotion", "prosody", "ngữ điệu", "nhấn", "pause", "nghỉ", "tts", "vieneu"),
    "dialogue-editing-adr": ("dialogue", "thoại", "adr", "take", "hơi thở", "breath", "timing", "nhịp thoại"),
    "sound-design-foley": ("foley", "sound", "âm thanh", "tiếng động", "ambience", "môi trường", "spatial", "không gian"),
    "audio-mixing-mastering": ("mix", "phối", "lufs", "loudness", "master", "ducking", "gain", "fade", "clipping"),
    "music-supervision-scoring": ("music", "nhạc", "score", "nhạc nền", "im lặng", "silence"),
    "captions-media-accessibility": ("caption", "subtitle", "phụ đề", "srt", "ass", "whisper", "cps", "đọc"),
    "2d-character-rig-animation": ("2d", "rig", "lip-sync", "lipsync", "miệng", "chớp mắt", "blink", "viseme", "animation", "hoạt hình", "biểu cảm"),
    "ffmpeg-media-finishing": ("ffmpeg", "render", "kết xuất", "encode", "mp4", "h264", "codec", "probe"),
    "motion-design-craft": ("motion", "easing", "spring", "title", "tiêu đề", "overlay", "kinetic"),
    "remotion-programmatic-video": ("remotion", "react", "composition", "tsx", "sequence"),
    "remotion-render": ("remotion", "render", "otio", "export"),
    "generated-media-qa": ("qa", "kiểm tra", "review", "đánh giá", "lỗi", "chất lượng", "continuity", "sync"),
}

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.S)


def _parse_skill_file(skill_md: Path) -> dict[str, Any]:
    raw = skill_md.read_text(encoding="utf-8", errors="replace")
    fm_match = _FRONTMATTER_RE.match(raw)
    fm_text = fm_match.group(1) if fm_match else ""
    body = raw[fm_match.end():].strip() if fm_match else raw.strip()

    name_m = re.search(r"^name:\s*(.+)$", fm_text, re.M)
    desc_m = re.search(r"^description:\s*(.+)$", fm_text, re.M)
    name = (name_m.group(1).strip().strip("\"'") if name_m else skill_md.parent.name)
    desc = (desc_m.group(1).strip().strip("\"'") if desc_m else "")

    prov_path = skill_md.parent / "PROVENANCE.json"
    provenance = {}
    if prov_path.is_file() and not prov_path.is_symlink():
        try:
            provenance = json.loads(prov_path.read_text(encoding="utf-8"))
        except ValueError:
            provenance = {}

    return {
        "name": name,
        "dir": skill_md.parent.name,
        "description": desc,
        "category": provenance.get("category", "general"),
        "source_repo": provenance.get("source_repo", ""),
        "source_revision": provenance.get("source_revision", ""),
        "license": provenance.get("license", ""),
        "path": str(skill_md.relative_to(APP)),
        "body": body,
    }


def discover(skills_dir: Path = SKILLS_DIR) -> list[dict[str, Any]]:
    """Discover all valid project-level skills under .agents/skills/ without following symlinks."""
    if not skills_dir.is_dir():
        return []
    root = skills_dir.resolve()
    items: list[dict[str, Any]] = []
    for entry in sorted(skills_dir.iterdir()):
        if entry.is_symlink() or not entry.is_dir():
            continue
        skill_md = entry / "SKILL.md"
        if skill_md.is_symlink() or not skill_md.is_file():
            continue
        if not skill_md.resolve().is_relative_to(root):
            continue
        items.append(_parse_skill_file(skill_md))
    return items


def catalog(skills_dir: Path = SKILLS_DIR) -> list[dict[str, Any]]:
    """Public metadata catalog (excludes full SKILL.md bodies)."""
    return [
        {k: v for k, v in item.items() if k != "body"}
        for item in discover(skills_dir)
    ]


def select_for_role(
    role: str,
    instruction: str = "",
    max_skills: int = 3,
    skills_dir: Path = SKILLS_DIR,
) -> list[dict[str, Any]]:
    """Select up to ``max_skills`` audited skills appropriate for ``role`` and ``instruction``."""
    available = {item["dir"]: item for item in discover(skills_dir)}
    candidates = [name for name in ROLE_SKILLS.get(role, []) if name in available]
    if not candidates:
        return []

    low = (instruction or "").lower()
    scored = []
    for order, name in enumerate(candidates):
        kws = SKILL_KEYWORDS.get(name, ())
        hits = sum(1 for kw in kws if kw in low)
        # Always prioritize generated-media-qa first for quality role
        boost = 10 if (role == "quality" and name == "generated-media-qa") else 0
        scored.append((hits + boost, -order, name))
    scored.sort(reverse=True)
    chosen = [available[name] for _, _, name in scored[: max(1, max_skills)]]
    return chosen


_PRIORITY_HEADING_KWS = (
    "checklist", "diagnostic", "diagnos", "rule", "constraint", "qa", "review",
    "workflow", "direction", "guard", "continuity", "avoid", "pitfall", "focus",
    "timing", "sync", "loudness", "caption", "dialogue", "beat", "scene", "act",
    "诊断", "清单", "工作流程", "禁忌", "原则", "规则", "结构", "对白", "冲突",
)


def extract_excerpt(body: str, max_chars: int = 1350) -> str:
    """Extract bounded, high-signal operational rules & checklists from a SKILL.md body.

    Prioritizes actionable headings (checklists, diagnostics, constraints, workflows)
    instead of truncating linearly through introductory prose.
    """
    sections: list[tuple[int, int, str]] = []
    current_heading = ""
    current_lines: list[str] = []
    order = 0

    def flush() -> None:
        nonlocal order
        if not current_lines:
            return
        text = "\n".join(current_lines).strip()
        if not text:
            return
        low_h = current_heading.lower()
        score = sum(2 for kw in _PRIORITY_HEADING_KWS if kw in low_h)
        if re.search(r"^\s*[-*0-9]+[.)]?\s+", text, re.M):
            score += 2
        if order == 0:
            score += 1  # Keep concise opening purpose if space permits
        sections.append((score, order, text))
        order += 1

    for raw_line in body.splitlines():
        s = raw_line.rstrip()
        if s.startswith("## "):
            flush()
            current_heading = s
            current_lines = [s]
        else:
            if not s and (not current_lines or not current_lines[-1]):
                continue
            current_lines.append(s)
    flush()

    if not sections:
        return body[:max_chars].strip()

    # Keep highest-signal sections first, then restore document reading order
    ranked = sorted(sections, key=lambda x: (-x[0], x[1]))
    chosen: list[tuple[int, str]] = []
    used = 0
    for _, idx, sec in ranked:
        budget_left = max_chars - used - (2 if chosen else 0)
        if budget_left < 160:
            break
        piece = sec if len(sec) <= budget_left else sec[:budget_left].rsplit("\n", 1)[0].strip()
        if not piece:
            piece = sec[:budget_left].strip()
        if piece:
            chosen.append((idx, piece))
            used += len(piece) + 2
    chosen.sort(key=lambda x: x[0])
    return "\n\n".join(text for _, text in chosen).strip()


def role_guidance(
    role: str,
    instruction: str = "",
    max_skills: int = 3,
    per_skill_chars: int = 1250,
    max_total_chars: int = 4200,
    skills_dir: Path = SKILLS_DIR,
) -> tuple[list[str], str]:
    """Build a bounded skill-guidance block for headless agent turns.

    Returns ``(loaded_skill_names, guidance_text)``. Never executes skill scripts.
    """
    selected = select_for_role(role, instruction, max_skills=max_skills, skills_dir=skills_dir)
    if not selected:
        return [], ""
    sections = ["[APPLIED FILMMAKING SKILLS — READ-ONLY GUIDANCE; DO NOT CALL TOOLS OR SCRIPTS]"]
    loaded: list[str] = []
    budget = max_total_chars - len(sections[0]) - 2
    for item in selected:
        header = f"## Skill: {item['name']} ({item['description'][:160]})"
        excerpt = extract_excerpt(item["body"], min(per_skill_chars, max(300, budget - len(header) - 4)))
        block = f"{header}\n{excerpt}"
        if len(block) + 2 > budget and loaded:
            break
        sections.append(block[:budget])
        loaded.append(item["dir"])
        budget -= len(sections[-1]) + 2
        if budget < 350:
            break
    return loaded, "\n\n".join(sections)
