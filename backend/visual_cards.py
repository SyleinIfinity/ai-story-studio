"""Content-aware Vietnamese editorial visual renderer & honest aspect-aware storyboard slates.

Produces crisp, legible educational/explainer/infographic graphics at exact project dimensions
(16:9, 9:16, 1:1) using local TrueType fonts with full Vietnamese diacritics — replacing random
unrelated polygon landscapes with genuine visual communication.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
)
FONT_CANDIDATES_MEDIUM = (
    "/usr/share/fonts/noto/NotoSans-Medium.ttf",
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
)
FONT_CANDIDATES_REGULAR = (
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
)

EDITORIAL_PALETTES = {
    "science": {
        "bg": (15, 23, 38),
        "panel": (24, 36, 58),
        "accent": (79, 179, 246),
        "accent2": (244, 185, 84),
        "ink": (244, 247, 251),
        "muted": (176, 193, 214),
        "line": (46, 68, 102),
    },
    "warm": {
        "bg": (24, 22, 20),
        "panel": (36, 33, 30),
        "accent": (232, 169, 78),
        "accent2": (104, 198, 159),
        "ink": (246, 242, 234),
        "muted": (190, 182, 170),
        "line": (66, 60, 54),
    },
    "clean_light": {
        "bg": (244, 242, 236),
        "panel": (255, 254, 250),
        "accent": (29, 98, 168),
        "accent2": (214, 108, 45),
        "ink": (24, 28, 36),
        "muted": (82, 92, 108),
        "line": (214, 210, 200),
    },
}


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int = 4) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = cur + " " + w
        box = draw.textbbox((0, 0), trial, font=font)
        if box[2] - box[0] <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines - 1:
                break
    remaining_idx = sum(len(l.split()) for l in lines)
    rest = " ".join(words[remaining_idx:])
    if rest:
        # Trim neatly if overflowing the final line
        while len(rest) > 8:
            box = draw.textbbox((0, 0), rest, font=font)
            if box[2] - box[0] <= max_width:
                break
            rest = rest.rsplit(" ", 1)[0] + "…"
        lines.append(rest)
    return lines[:max_lines]


def _pick_palette(title: str, body: str) -> dict[str, tuple[int, int, int]]:
    low = (title + " " + body).lower()
    if any(k in low for k in ("bầu trời", "ánh sáng", "rayleigh", "khoa học", "vật lý", "đại dương", "vũ trụ", "khí quyển")):
        return EDITORIAL_PALETTES["science"]
    if any(k in low for k in ("hướng dẫn", "tài chính", "lịch sử", "kinh tế", "bài học")):
        return EDITORIAL_PALETTES["clean_light"]
    return EDITORIAL_PALETTES["warm"]


def _extract_points(body: str, max_points: int = 3) -> list[str]:
    raw_parts = [
        p.strip(" •-*–—\t")
        for p in re.split(r"[\n]+|(?<=[.!?…])\s+", body.strip())
        if p.strip(" •-*–—\t")
    ]
    dedup: list[str] = []
    for p in raw_parts:
        if p not in dedup:
            dedup.append(p)
        if len(dedup) >= max_points:
            break
    return dedup


def _draw_conceptual_diagram(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    scene_index: int,
    total_scenes: int,
    title: str,
    body: str,
    pal: dict[str, tuple[int, int, int]],
):
    """Render genuinely general-purpose, zero-overlap editorial visual layouts rotated by scene index."""
    x0, y0, x1, y1 = box
    w = x1 - x0
    h = y1 - y0
    draw.rounded_rectangle(box, radius=24, fill=pal["panel"], outline=pal["line"], width=2)

    pad_x = max(24, int(w * 0.08))
    pad_y = max(24, int(h * 0.08))
    f_label = _load_font(FONT_CANDIDATES_BOLD, max(16, min(22, h // 22)))
    f_num = _load_font(FONT_CANDIDATES_BOLD, max(18, min(30, h // 15)))
    f_note = _load_font(FONT_CANDIDATES_REGULAR, max(16, min(22, h // 20)))

    layout_variant = (scene_index - 1) % 4
    points = _extract_points(body or title, max_points=3)
    steps = max(2, min(5, total_scenes))

    if layout_variant == 0:
        # Layout 1: Structured Milestone Progression (clean vertical step track)
        draw.text((x0 + pad_x, y0 + pad_y), "TIẾN TRÌNH NỘI DUNG", font=f_label, fill=pal["accent"])
        top = y0 + pad_y + max(36, h // 9)
        avail_h = max(120, y1 - pad_y - top)
        gap = avail_h // max(1, steps)
        for s_idx in range(steps):
            ny = top + s_idx * gap
            active = (s_idx + 1) == min(scene_index, steps)
            passed = (s_idx + 1) < min(scene_index, steps)
            circle_r = max(14, min(22, gap // 3 - 4))
            cx = x0 + pad_x + circle_r
            cy = ny + circle_r
            if s_idx < steps - 1:
                draw.line(
                    [(cx, cy + circle_r + 2), (cx, cy + gap - circle_r - 2)],
                    fill=pal["accent"] if passed else pal["line"],
                    width=4,
                )
            fill_c = pal["accent"] if active else pal["accent2"] if passed else pal["bg"]
            draw.ellipse(
                (cx - circle_r, cy - circle_r, cx + circle_r, cy + circle_r),
                fill=fill_c,
                outline=pal["accent"] if active else pal["line"],
                width=3,
            )
            num_str = str(s_idx + 1)
            nb = draw.textbbox((0, 0), num_str, font=f_num)
            draw.text(
                (cx - (nb[2] - nb[0]) // 2, cy - (nb[3] - nb[1]) // 2 - 2),
                num_str,
                font=f_num,
                fill=pal["bg"] if (active or passed) else pal["muted"],
            )
            bx = cx + circle_r + 20
            max_bw = max(40, x1 - pad_x - bx)
            bar_w = int(max_bw * (0.94 if active else 0.72 if passed else 0.50))
            draw.rounded_rectangle((bx, cy - 8, bx + bar_w, cy + 8), radius=6, fill=pal["accent"] if active else pal["line"])
    elif layout_variant == 1:
        # Layout 2: Key Concept Focal Card (numbered spotlight + crisp structured summary pills)
        draw.text((x0 + pad_x, y0 + pad_y), "TRỌNG TÂM CƠ CHẾ", font=f_label, fill=pal["accent"])
        hero_y = y0 + pad_y + max(38, h // 9)
        hero_h = max(72, int(h * 0.24))
        draw.rounded_rectangle(
            (x0 + pad_x, hero_y, x1 - pad_x, hero_y + hero_h),
            radius=16,
            fill=pal["bg"],
            outline=pal["accent"],
            width=2,
        )
        big_font = _load_font(FONT_CANDIDATES_BOLD, max(28, min(46, hero_h // 2)))
        tag_num = f"{scene_index:02d} / {max(1, total_scenes):02d}"
        draw.text((x0 + pad_x + 20, hero_y + max(14, (hero_h - 44) // 2)), tag_num, font=big_font, fill=pal["accent"])
        # Clean non-overlapping summary lines below hero card
        cy = hero_y + hero_h + max(24, h // 14)
        for idx, pt in enumerate(points[:2]):
            if cy + 54 > y1 - pad_y:
                break
            draw.rounded_rectangle((x0 + pad_x, cy + 4, x0 + pad_x + 8, cy + 36), radius=4, fill=pal["accent2"] if idx == 0 else pal["accent"])
            for ln in _wrap_text(draw, pt, f_note, w - pad_x * 2 - 24, max_lines=2):
                draw.text((x0 + pad_x + 22, cy), ln, font=f_note, fill=pal["ink"] if idx == 0 else pal["muted"])
                cy += max(26, h // 16)
            cy += 14
    elif layout_variant == 2:
        # Layout 3: Visual Comparison / Rhythm Bars (clean separated bars, zero label collision)
        draw.text((x0 + pad_x, y0 + pad_y), "SO SÁNH & TƯƠNG QUAN", font=f_label, fill=pal["accent"])
        top = y0 + pad_y + max(42, h // 8)
        row_h = max(68, (y1 - pad_y - top) // 3)
        bar_specs = [
            ("Ý chính", 0.92, pal["accent"]),
            ("Mức độ nổi bật", 0.72, pal["accent2"]),
            ("Liên kết mạch bài", max(0.35, min(0.95, scene_index / max(1, total_scenes))), pal["ink"]),
        ]
        for idx, (lbl, frac, col) in enumerate(bar_specs):
            ry = top + idx * row_h
            if ry + 52 > y1 - pad_y:
                break
            draw.text((x0 + pad_x, ry), lbl, font=f_note, fill=pal["muted"])
            track_y = ry + max(30, int(row_h * 0.44))
            track_w = max(60, w - pad_x * 2)
            draw.rounded_rectangle((x0 + pad_x, track_y, x0 + pad_x + track_w, track_y + 14), radius=7, fill=pal["bg"])
            draw.rounded_rectangle((x0 + pad_x, track_y, x0 + pad_x + int(track_w * frac), track_y + 14), radius=7, fill=col)
    else:
        # Layout 4: Structured Takeaway & Conclusion Card (clean numbered summary frame)
        draw.text((x0 + pad_x, y0 + pad_y), "ĐIỂM CẦN NHỚ", font=f_label, fill=pal["accent2"])
        cy = y0 + pad_y + max(40, h // 8)
        card_items = points[:3] if points else [title]
        for idx, item in enumerate(card_items, 1):
            if cy + 56 > y1 - pad_y - 36:
                break
            badge = f"0{idx}"
            draw.rounded_rectangle((x0 + pad_x, cy, x0 + pad_x + 40, cy + 32), radius=8, fill=pal["bg"], outline=pal["accent2"], width=2)
            draw.text((x0 + pad_x + 9, cy + 5), badge, font=f_label, fill=pal["accent2"])
            tx = x0 + pad_x + 54
            for ln in _wrap_text(draw, item, f_note, max(80, x1 - pad_x - tx), max_lines=2):
                draw.text((tx, cy + 2), ln, font=f_note, fill=pal["ink"])
                cy += max(26, h // 16)
            cy += 16
        # Clean bottom completion bar strictly inside footer band
        bar_y = y1 - pad_y - 12
        track_w = max(60, w - pad_x * 2)
        draw.rounded_rectangle((x0 + pad_x, bar_y, x0 + pad_x + track_w, bar_y + 10), radius=5, fill=pal["bg"])
        prog = max(0.15, min(1.0, scene_index / max(1, total_scenes)))
        draw.rounded_rectangle((x0 + pad_x, bar_y, x0 + pad_x + int(track_w * prog), bar_y + 10), radius=5, fill=pal["accent2"])


def render_editorial_card(
    out_path: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    project_title: str = "",
    scene_title: str = "",
    body_text: str = "",
    scene_index: int = 1,
    total_scenes: int = 1,
    palette_key: str = "",
) -> Path:
    """Render a crisp, publication-grade Vietnamese editorial/explainer graphic at exact canvas size."""
    w = max(320, int(width))
    h = max(320, int(height))
    vertical = h > w
    pal = EDITORIAL_PALETTES.get(palette_key) or _pick_palette(project_title + " " + scene_title, body_text)

    img = Image.new("RGB", (w, h), pal["bg"])
    draw = ImageDraw.Draw(img)

    # Subtle top accent bar & quiet grid margin
    margin = int(min(w, h) * 0.075)
    draw.rectangle((0, 0, w, max(8, h // 110)), fill=pal["accent"])

    f_badge = _load_font(FONT_CANDIDATES_BOLD, max(18, int(min(w, h) * 0.024)))
    f_title = _load_font(FONT_CANDIDATES_BOLD, max(32, int(min(w, h) * (0.056 if not vertical else 0.058))))
    f_body = _load_font(FONT_CANDIDATES_REGULAR, max(22, int(min(w, h) * (0.031 if not vertical else 0.034))))
    f_foot = _load_font(FONT_CANDIDATES_MEDIUM, max(16, int(min(w, h) * 0.02)))

    # Progress badge & project title header
    badge_text = f"PHẦN {scene_index} / {max(1, total_scenes)}"
    bbox = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw = (bbox[2] - bbox[0]) + 34
    bh = (bbox[3] - bbox[1]) + 18
    draw.rounded_rectangle((margin, margin, margin + bw, margin + bh), radius=bh // 2, fill=pal["panel"], outline=pal["accent"], width=2)
    draw.text((margin + 17, margin + 7), badge_text, font=f_badge, fill=pal["accent"])

    if project_title:
        draw.text((margin + bw + 20, margin + 8), project_title[:48], font=f_foot, fill=pal["muted"])

    # Layout split: side-by-side on 16:9 / 1:1, stacked top+bottom on 9:16 vertical
    content_top = margin + bh + int(h * 0.045)
    safe_bottom = h - margin - int(h * 0.14)  # Leave clean safe zone for bottom subtitles!
    points = _extract_points(body_text or scene_title, max_points=3)
    headline = scene_title.strip() or (points[0] if points else project_title or "Nội dung")

    if vertical:
        text_w = w - margin * 2
        title_lines = _wrap_text(draw, headline, f_title, text_w, max_lines=3)
        y = content_top
        for line in title_lines:
            draw.text((margin, y), line, font=f_title, fill=pal["ink"])
            y += int(min(w, h) * 0.074)
        y += 18
        # Conceptual visual diagram in the middle
        diag_h = int((safe_bottom - y) * 0.44)
        if diag_h > 180:
            _draw_conceptual_diagram(draw, (margin, y, w - margin, y + diag_h), scene_index, total_scenes, headline, body_text, pal)
            y += diag_h + 28
        for pt in points[:2]:
            if y + 70 > safe_bottom:
                break
            p_lines = _wrap_text(draw, pt, f_body, text_w - 36, max_lines=2)
            draw.ellipse((margin, y + 12, margin + 12, y + 24), fill=pal["accent2"])
            for pl in p_lines:
                draw.text((margin + 28, y), pl, font=f_body, fill=pal["muted"])
                y += int(min(w, h) * 0.048)
            y += 14
    else:
        left_w = int((w - margin * 2) * 0.56)
        right_x = margin + left_w + int(w * 0.04)
        title_lines = _wrap_text(draw, headline, f_title, left_w, max_lines=3)
        y = content_top
        for line in title_lines:
            draw.text((margin, y), line, font=f_title, fill=pal["ink"])
            y += int(min(w, h) * 0.072)
        draw.rectangle((margin, y + 8, margin + 96, y + 14), fill=pal["accent"])
        y += 38
        for pt in points:
            if y + 60 > safe_bottom:
                break
            p_lines = _wrap_text(draw, pt, f_body, left_w - 32, max_lines=3)
            draw.rounded_rectangle((margin, y + 10, margin + 10, y + 26), radius=3, fill=pal["accent2"])
            for pl in p_lines:
                draw.text((margin + 26, y), pl, font=f_body, fill=pal["muted"])
                y += int(min(w, h) * 0.044)
            y += 16
        # Right conceptual diagram box
        _draw_conceptual_diagram(
            draw,
            (right_x, content_top, w - margin, safe_bottom),
            scene_index,
            total_scenes,
            headline,
            body_text,
            pal,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def render_storyboard_slate(
    out_path: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    scene_index: int = 1,
    scene_title: str = "",
    description: str = "",
) -> Path:
    """Honest, aspect-aware draft storyboard slate (never pretends to be finished artwork)."""
    w = max(320, int(width))
    h = max(320, int(height))
    img = Image.new("RGB", (w, h), (22, 24, 29))
    draw = ImageDraw.Draw(img)
    margin = int(min(w, h) * 0.08)
    draw.rounded_rectangle((margin, margin, w - margin, h - margin), radius=18, outline=(72, 78, 92), width=3)

    f_tag = _load_font(FONT_CANDIDATES_BOLD, max(16, int(min(w, h) * 0.024)))
    f_title = _load_font(FONT_CANDIDATES_BOLD, max(28, int(min(w, h) * 0.05)))
    f_desc = _load_font(FONT_CANDIDATES_REGULAR, max(20, int(min(w, h) * 0.03)))

    tag = f"KHUNG CẢNH NHÁP · CẢNH {scene_index} · CHỜ HÌNH CHÍNH THỨC"
    draw.text((margin + 36, margin + 32), tag, font=f_tag, fill=(229, 169, 76))
    y = margin + int(h * 0.18)
    for ln in _wrap_text(draw, scene_title or f"Cảnh {scene_index}", f_title, w - margin * 2 - 72, max_lines=3):
        draw.text((margin + 36, y), ln, font=f_title, fill=(243, 239, 230))
        y += int(min(w, h) * 0.068)
    y += 24
    for ln in _wrap_text(draw, description or "Hãy tạo ảnh bằng AI hoặc chọn hình từ máy cho cảnh này.", f_desc, w - margin * 2 - 72, max_lines=4):
        draw.text((margin + 36, y), ln, font=f_desc, fill=(176, 170, 158))
        y += int(min(w, h) * 0.044)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path
