"""Creator-facing recovery instructions. The original diagnostic remains available."""

from typing import Literal

from .storage import Conflict

RecoveryAction = Literal[
    "configure_voice", "configure_provider", "review_quota", "choose_file",
    "review_export", "view_versions", "view_run", "resume_run",
    "review_changes", "open_settings", "open_agents",
]


class UndoConflict(Conflict):
    pass


# Match diagnostics from older workspaces, local tools, and existing pipeline stages.
RULES = (
    (
        "workspace_locked",
        ("cửa sổ khác", "open.lock"),
        "Dự án đang mở ở cửa sổ khác",
        "Hãy đóng cửa sổ AI Story Studio đang mở dự án này rồi thử mở lại.",
        "Thử lại",
        "review_changes",
    ),
    (
        "draft_placeholders",
        ("bản nháp có hình tạm",),
        "Bản nháp có hình tạm",
        "Hãy thay hình tạm và xuất lại phim trước khi duyệt.",
        "Chọn hình thay thế",
        "choose_file",
    ),
    (
        "undo_conflict",
        ("không thể hoàn tác đề xuất",),
        "Phần cần hoàn tác đã đổi",
        "Có chỉnh sửa mới trong phần đề xuất đã áp dụng.",
        "Xem bản đang sửa",
        "review_changes",
    ),
    (
        "external_edit_conflict",
        ("sửa bên ngoài", "đổi bên ngoài", "ngoài ứng dụng", "external edit"),
        "Tệp xuất có chỉnh sửa riêng",
        "Hãy xem bản sửa ngoài ứng dụng trước khi thay phim.",
        "Xem bản xuất",
        "review_export",
    ),
    (
        "quota_exhausted",
        ("hạn mức", "quota", "số lần thử", "tín dụng"),
        "Chưa đủ lượt tạo",
        "Bạn có thể dùng hình hiện có hoặc tiếp tục khi lượt tạo được cấp lại.",
        "Xem hạn mức",
        "review_quota",
    ),
    (
        "missing_voice_engine",
        ("vieneu", "piper", "giọng đọc cục bộ", "voice engine"),
        "Giọng đọc chưa sẵn sàng",
        "Kiểm tra bộ giọng đã cài và giọng được chọn cho người nói.",
        "Chọn giọng đọc",
        "configure_voice",
    ),
    (
        "active_job_busy",
        ("tác vụ đang", "hủy tác vụ", "có tác vụ", "tác vụ khác", "active job"),
        "Đang có việc xử lý",
        "Hãy xem tiến độ hoặc dừng việc hiện tại trước khi bắt đầu.",
        "Xem tiến độ",
        "view_run",
    ),
    (
        "invalid_path",
        ("đường dẫn", "ngoài phạm vi", "invalid path", "tên thư mục"),
        "Vị trí tệp không hợp lệ",
        "Hãy chọn lại tệp trong thư mục được phép.",
        "Chọn lại tệp",
        "choose_file",
    ),
    (
        "damaged_export",
        ("bộ đầu ra", "tệp đầu ra", "tệp phụ trợ", "bộ phim bị hỏng", "damaged export"),
        "Bản xuất cần kiểm tra",
        "Một phần của bộ phim đã lưu bị thiếu hoặc không còn khớp.",
        "Kiểm tra bản xuất",
        "review_export",
    ),
    (
        "missing_visual",
        ("thiếu hình minh họa", "hình minh họa của cảnh đã đổi"),
        "Cảnh cần hình minh họa",
        "Chọn hình cho khung hình cần cập nhật, rồi tiếp tục làm phim.",
        "Chọn hình thay thế",
        "choose_file",
    ),
    (
        "missing_scenes_lines",
        (
            "phân đoạn",
            "câu thoại",
            "thiếu lời đọc",
            "bản thảo trước",
            "chưa có cảnh",
            "missing scenes",
        ),
        "Kịch bản chưa đủ",
        "Hãy thêm cảnh và lời đọc cho phần đang làm.",
        "Mở kịch bản",
        "review_changes",
    ),
    (
        "provider_unavailable",
        (
            "đăng nhập",
            "kết nối",
            "nhà cung cấp",
            "chưa cài codex",
            "antigravity",
            "provider unavailable",
        ),
        "Trợ lý chưa sẵn sàng",
        "Kiểm tra kết nối và tài khoản đã chọn rồi tiếp tục.",
        "Kiểm tra kết nối",
        "configure_provider",
    ),
    (
        "render_failure",
        ("ffmpeg", "kết xuất", "kdenlive", "render", "căn lời", "whisper"),
        "Chưa dựng xong phim",
        "Kiểm tra công cụ dựng và tệp nguồn rồi tiếp tục từ phần đã lưu.",
        "Xem tiến độ",
        "view_run",
    ),
    (
        "revision_conflict",
        ("đã thay đổi", "revision conflict"),
        "Bản đang sửa đã đổi",
        "Hãy tải bản mới nhất trước khi áp dụng thay đổi của bạn.",
        "Tải bản mới",
        "review_changes",
    ),
    (
        "version_error",
        ("git", "checkpoint", "khôi phục"),
        "Chưa lưu được phiên bản",
        "Kiểm tra trạng thái bản lưu và dung lượng đĩa trước khi thử lại.",
        "Xem bản lưu",
        "view_versions",
    ),
)


def translate(message, code=None):
    for key, patterns, title, detail, label, action in RULES:
        if key == code or (
            code is None and any(p in message.casefold() for p in patterns)
        ):
            break
    else:
        key, title, detail, label, action = (
            "studio_error",
            "Chưa thực hiện được",
            "Hãy kiểm tra dữ liệu đang mở rồi thử lại.",
            "Thử lại",
            "review_changes",
        )
    return {
        "error": message,
        "error_code": key,
        "user_title": title,
        "user_message": detail,
        "recovery_label": label,
        "recovery_action": action,
    }
