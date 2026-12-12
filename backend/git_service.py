"""Native local Git service and automatic version management for AI Story Studio workspaces.

Design invariants:
- One independent local Git repository per production workspace.
- Strictly local: NO remotes, NO GitHub, NO Git LFS, NO global Git config changes.
- Safe argument-based subprocess invocation (shell=False, no untrusted shell interpolation).
- Parent repository boundary detection: never initializes or modifies the application repo
  or any enclosing repository.
- Non-destructive restoration: never executes `git reset --hard`, `git clean -fdx`,
  history rewrites, or forced branch deletions.
- Quota independence: `.studio/quota-ledger.json` is ignored by Git and monotonically merged
  into `editing/production-requests.json` so restoring older revisions NEVER resets
  generation counters or quota history.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from .naming import slugify_vn
from .storage import APP, DATA, StudioError, atomic, encode, now, read_json

CANONICAL_DIRS = (
    "story",
    "audio",
    "visual",
    "editing",
    "editing/compositions",
    "editing/subtitles",
    "production",
    "qa",
    "review",
    "output",
    ".studio",
)

EDIT_SESSION_REL = ".studio/edit-session.json"
QUOTA_LEDGER_REL = ".studio/quota-ledger.json"
PRODUCTION_REQUESTS_REL = "editing/production-requests.json"

DEFAULT_AUTHOR_NAME = "AI Story Studio"
DEFAULT_AUTHOR_EMAIL = "studio@local.invalid"

BRANCH_PREFIXES = (
    "work/story/",
    "work/audio/",
    "work/video/",
    "fix/",
    "experiment/",
    "migration/",
)

WORKSPACE_GITIGNORE = """# AI Story Studio — Workspace .gitignore (Local Git, no LFS, no remote)
# Exclude only safely regenerable caches, operational runtime files, logs, locks,
# temporary intermediates, credentials, and model weights.

# Operational & regenerable files inside .studio/
.studio/cache/
.studio/logs/
.studio/tasks/
.studio/runs/
.studio/receipts/
.studio/versions/
.studio/experiments/
.studio/tmp/
.studio/*.lock
.studio/pending.json
.studio/edit-session.json
.studio/quota-ledger.json
.studio/status.json
.studio/agent-sessions.json

# Render caches & temporary intermediates
production/render-cache/
*.tmp
*.bak
*.part

# Python / OS artifacts
__pycache__/
*.py[cod]
*.log
.DS_Store
Thumbs.db

# Kdenlive temporary / proxy / thumbnail caches (keep .kdenlive project files!)
*.kdenlive.backup
.kdenlive-cache/
proxy/
thumbs/

# Credentials, secrets, and model weights
.env
.env.*
*.key
*.pem
*credentials*.json
*token*.json
*.onnx
*.pt
*.pth
*.safetensors
*.gguf
"""


def workspace_agents_md(title: str) -> str:
    return f"""# Quy Tắc Sản Xuất Workspace — {title}

Workspace này là một dự án độc lập của **AI Story Studio** và sử dụng **Native Local Git**.

## 1. Quản lý phiên bản bằng Git cục bộ (Bắt buộc)
- Mọi dự án sử dụng kho Git cục bộ riêng ngay tại thư mục gốc workspace (`.git/`).
- **Cấm tuyệt đối:** `git lfs`, cấu hình `git remote`, đẩy dữ liệu sản xuất lên GitHub hoặc máy chủ từ xa.
- **Tự động tạo checkpoint:** Mọi thay đổi có ý nghĩa (kịch bản, nhân vật, đợt tạo âm thanh/chọn take, hình ảnh, hoạt ảnh, storyboard, timeline, phụ đề, QA, xuất bản) phải được commit cục bộ với thông điệp mô tả rõ ràng (`story:`, `audio:`, `visual:`, `animation:`, `editing:`, `subtitles:`, `qa:`, `release:`).
- **Nhánh làm việc:** `main` lưu trạng thái ổn định. Công việc lớn tách nhánh `work/story/...`, `work/audio/...`, `work/video/...`, `fix/...`, `experiment/...`, `migration/...` và chỉ hợp nhất vào `main` sau kiểm tra chất lượng.
- **Khôi phục an toàn:** Không tự ý chạy `git reset --hard`, `git clean -fdx` hay viết lại lịch sử.
- **Độc lập sổ cái hạn mức:** `.studio/quota-ledger.json` độc lập khỏi Git rollback; khôi phục phiên bản cũ không bao giờ được làm giảm bộ đếm lượt tạo AI.

## 2. Cấu trúc thư mục & đặt tên
- Giữ đúng cấu trúc chuẩn: `story/`, `audio/`, `visual/`, `editing/`, `production/`, `qa/`, `review/`, `output/`, `.studio/`.
- Không tạo thư mục nhân bản theo phiên bản (`v2/`, `v2.1/`), không tạo workspace lồng trong `review/`, không lưu bản sao script ứng dụng trong `production/`.
- Tài nguyên media mới đặt tên theo quy ước: `noi-dung-HHhMM-DD-MM-YYYY.ext` (tiếng Việt không dấu, chữ thường, gạch nối, múi giờ `Asia/Ho_Chi_Minh`). Tệp cấu hình hiện hành (`project.json`, `story/manuscript.md`, `editing/timeline.json`, ...) giữ đường dẫn ổn định.

## 3. Bộ 4 sản phẩm đầu ra bắt buộc (`output/`) & Theo dõi độ mới
- Thư mục `output/` chỉ giữ **một bộ sản phẩm đầu ra hiện hành hoàn chỉnh** (các bản cũ bị thay thế được dọn sạch sau khi xác nhận đã lưu trong lịch sử Git):
  1. `<ten-phim>-HHhMM-DD-MM-YYYY.wav` (âm thanh master lossless khớp thời lượng)
  2. `<ten-phim>-HHhMM-DD-MM-YYYY.srt` (phụ đề tiếng Việt UTF-8 đồng bộ)
  3. `<ten-phim>-HHhMM-DD-MM-YYYY.mp4` (video thành phẩm)
  4. `<ten-phim>-HHhMM-DD-MM-YYYY.kdenlive` (dự án Kdenlive đa rãnh chỉnh sửa được, kèm tệp phụ đề gốc `.kdenlive{{<uuid>}}.ass` đầy đủ lời thoại và tham chiếu tương đối)
- Luôn tách biệt 3 trạng thái: **Toàn vẹn** (`VALID`/`MISSING`/`MODIFIED`/`INVALID`), **Độ mới phụ thuộc** (`CURRENT`/`STALE`/`UNKNOWN`), và **Nghiệm thu QA** (`APPROVED`/`REOPENED`). Bảo vệ mọi chỉnh sửa ngoài ứng dụng (trong Kdenlive) bằng checkpoint Git tự động trước khi xuất đè.
- Không tự xóa lịch sử Git để thu nhỏ `.git/`; dung lượng kho Git cục bộ được chấp nhận.

## 4. Phân công Agent & Chính sách miễn phí
- **Antigravity (`provider="agy"`):** điều phối chính và tác nhân sáng tạo chính (kịch bản, thoại, nhân vật, đạo diễn hình ảnh, tạo ảnh, chỉ đạo diễn xuất giọng).
- **Codex (`codex exec`):** ưu tiên cho tác vụ kỹ thuật/phát triển/kiểm thử/rà soát độc lập khi hạn mức cửa sổ giới hạn còn `>= 5%`. Khi rơi xuống `< 5%`, lưu checkpoint và hỏi người dùng xác nhận đăng nhập tài khoản Codex hợp lệ khác hay chuyển sang AGY; không dùng để sinh hàng loạt media sáng tạo.
- **Công cụ cục bộ:** VieNeu-TTS, Faster-Whisper, Rhubarb Lip Sync, FFmpeg/FFprobe, Kdenlive/MLT.
- **Chính sách miễn phí:** `useG1Credits=false`, không bật thanh toán, không mua thêm tín dụng, không vượt hạn mức, không bịa số liệu hạn mức.
"""


def workspace_readme_md(title: str, kind: str = "OneShot", language: str = "Tiếng Việt") -> str:
    return f"""# {title}

Dự án sản xuất video **AI Story Studio** ({kind} · {language}).

## Cấu trúc thư mục chuẩn
- `story/`: Bản thảo, kịch bản, story bible, nhân vật, bối cảnh, phân đoạn.
- `audio/`: Lời dẫn chuyện, thoại nhân vật, takes, voice profiles, ambience, foley, nhạc nền, SFX, mixes.
- `visual/`: Ảnh tham chiếu nhân vật, biểu cảm, bối cảnh, đạo cụ, minh họa, tài nguyên hoạt ảnh 2D.
- `editing/`: Storyboard, timeline, asset manifest, cài đặt kết xuất, phụ đề làm việc, `compositions/` (các shot hoạt ảnh đã kết xuất dùng cho Kdenlive).
- `production/`: Tài liệu kế hoạch và trạng thái sản xuất của riêng dự án.
- `qa/`: Sổ lỗi, báo cáo tự rà soát AGY, rà soát độc lập Codex, kết quả nghiệm thu.
- `review/`: Trang rà soát nhẹ liên kết tới tài nguyên thật.
- `output/`: Bộ 4 tệp thành phẩm đồng bộ (`.wav`, `.srt`, `.mp4`, `.kdenlive`) cùng `bundle-manifest.json`.
- `.studio/`: Dữ liệu vận hành cục bộ (cache tái tạo được, nhật ký, khóa tệp, sổ cái hạn mức độc lập).

## Quản lý phiên bản
Dự án được quản lý bằng **Git cục bộ** ngay tại thư mục này (không có remote, không Git LFS).
Có thể mở lại trực tiếp tệp `.kdenlive` trong `output/` bằng Kdenlive để chỉnh sửa từng rãnh hình ảnh, âm thanh và phụ đề.
"""


def _git_binary() -> str:
    path = shutil.which("git")
    if not path:
        raise StudioError("Không tìm thấy Git trên hệ thống. Hãy cài đặt git và thử lại.")
    return path


def _safe_root(root: Path | str) -> Path:
    resolved = Path(root).resolve()
    if (
        resolved.is_relative_to(APP)
        or resolved.is_relative_to(DATA)
        or APP.is_relative_to(resolved)
        or DATA.is_relative_to(resolved)
    ):
        raise StudioError(
            "Không thể thao tác Git trên thư mục mã nguồn hoặc cấu hình ứng dụng."
        )
    return resolved


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    for k in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_CEILING_DIRECTORIES",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_COUNT",
        "GIT_LITERAL_PATHSPECS",
        "GIT_GLOB_PATHSPECS",
        "GIT_NOGLOB_PATHSPECS",
        "GIT_ICASE_PATHSPECS",
    ):
        env.pop(k, None)
    env["GIT_DISCOVERY_ACROSS_FILESYSTEM"] = "1"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


def _run_git(
    root: Path,
    args: list[str],
    *,
    check: bool = True,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    safe_cfg = [
        *(["--literal-pathspecs"] if args[0] != "--glob-pathspecs" else []),
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "filter.lfs.process=",
        "-c",
        "filter.lfs.smudge=",
        "-c",
        "filter.lfs.clean=",
    ]
    proc = subprocess.run(
        [_git_binary(), *safe_cfg, *args],
        cwd=str(root),
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_git_env(),
        timeout=timeout,
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise StudioError(f"Lệnh Git thất bại ({' '.join(args[:2])}): {detail[:400]}")
    return proc


def _enclosing_git_root(root: Path) -> Path | None:
    proc = subprocess.run(
        [_git_binary(), "rev-parse", "--show-toplevel"],
        cwd=str(root),
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_git_env(),
        timeout=15,
    )
    if proc.returncode != 0:
        return None
    top = proc.stdout.strip()
    return Path(top).resolve() if top else None


def is_repo(root: Path | str) -> bool:
    """Return True only when `root` itself owns a standalone local `.git` directory (rejects linked worktrees)."""
    resolved = _safe_root(root)
    git_dir = resolved / ".git"
    if not git_dir.is_dir() or git_dir.is_symlink():
        return False
    top = _enclosing_git_root(resolved)
    if top != resolved:
        return False
    common = _run_git(resolved, ["rev-parse", "--git-common-dir"], check=False)
    if common.returncode != 0:
        return False
    common_path = Path(common.stdout.strip())
    if not common_path.is_absolute():
        common_path = (resolved / common_path).resolve()
    else:
        common_path = common_path.resolve()
    return common_path == git_dir.resolve()


def has_remotes(root: Path | str) -> list[str]:
    resolved = _safe_root(root)
    if not os.path.lexists(resolved / ".git"):
        return []
    proc = _run_git(resolved, ["remote"])
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def has_lfs_config(root: Path | str) -> bool:
    """Detect forbidden Git LFS usage in `.gitattributes` or `.git/lfs`."""
    resolved = _safe_root(root)
    if os.path.lexists(resolved / ".git/lfs"):
        return True

    def onerror(error):
        raise StudioError(f"Không thể kiểm tra Git LFS: {error}")

    for directory, dirs, files in os.walk(resolved, onerror=onerror):
        if ".git" in dirs:
            dirs.remove(".git")
        if ".gitattributes" in dirs or ".gitattributes" in files:
            attributes = Path(directory) / ".gitattributes"
            if attributes.is_symlink() or not attributes.is_file():
                raise StudioError(f"Không thể kiểm tra Git LFS: {attributes}")
            if b"filter=lfs" in attributes.read_bytes():
                return True
    return False


def _check_git_attributes(root: Path, revision: str = "") -> None:
    # Check the index or a destination tree before Git can materialize LFS attributes.
    args = ["--glob-pathspecs", "grep", "--threads=1", "-l", "-F"]
    if not revision:
        args.append("--cached")
    args.extend(["-e", "filter=lfs"])
    if revision:
        args.append(revision)
    result = _run_git(root, [*args, "--", "**/.gitattributes"], check=False)
    if result.returncode != 1:
        raise StudioError("Không thể xác nhận thuộc tính Git không dùng LFS.")


def preflight(root: Path | str, *, allow_uninitialized=False, active_jobs=False) -> Path:
    """Read-only boundary check. Call before locks, journals, staging or ref changes."""
    resolved = _safe_root(root)
    if active_jobs:
        raise StudioError("Hãy chờ hoặc hủy tác vụ đang chạy.")
    if not resolved.is_dir():
        raise StudioError("Thư mục dự án không tồn tại.")
    parent_repo = _run_git(resolved.parent, ["rev-parse", "--absolute-git-dir"], check=False)
    if parent_repo.returncode == 0 or "not a git repository" not in parent_repo.stderr:
        raise StudioError("Thư mục dự án đang nằm trong một kho Git khác.")
    if os.path.lexists(resolved / ".git"):
        if not is_repo(resolved):
            raise StudioError("Workspace phải có kho Git cục bộ độc lập.")
        _check_git_attributes(resolved)
    elif not allow_uninitialized:
        raise StudioError("Dự án chưa được khởi tạo Git cục bộ.")
    else:
        if _run_git(resolved, ["rev-parse", "--is-bare-repository"], check=False).stdout.strip() == "true":
            raise StudioError("Workspace phải có cây làm việc Git độc lập.")
        # Global/system remotes would be inherited immediately after initialization.
        config = _run_git(resolved, ["config", "--get-regexp", r"^remote\."], check=False)
        if config.returncode != 1:
            raise StudioError("Không thể xác nhận cấu hình Git không có remote.")
    remotes = has_remotes(resolved)
    if remotes:
        raise StudioError(
            "Kho Git của workspace không được phép cấu hình remote: " + ", ".join(remotes)
        )
    if has_lfs_config(resolved):
        raise StudioError("Workspace không được phép sử dụng Git LFS.")
    return resolved


def _ensure_local_exclude(resolved: Path) -> None:
    """Ensure `.studio/quota-ledger.json` and operational locks are excluded in `.git/info/exclude` regardless of `.gitignore`."""
    exclude = resolved / ".git/info/exclude"
    if not exclude.parent.is_dir():
        return
    required = [
        ".studio/quota-ledger.json",
        ".studio/*.lock",
        ".studio/pending.json",
        EDIT_SESSION_REL,
        ".studio/runs/",
        ".studio/receipts/",
        ".studio/cache/",
    ]
    existing = exclude.read_text(encoding="utf-8", errors="replace") if exclude.is_file() else ""
    lines = [ln.strip() for ln in existing.splitlines()]
    missing = [item for item in required if item not in lines]
    if missing:
        prefix = existing + ("\n" if existing and not existing.endswith("\n") else "")
        atomic(exclude, (prefix + "\n".join(missing) + "\n").encode("utf-8"))


def ensure_session_ignored(root: Path) -> None:
    """Upgrade both ignore lists in workspaces created before edit sessions existed."""
    ignore = root / ".gitignore"
    data = ignore.read_bytes() if ignore.exists() else b""
    if EDIT_SESSION_REL.encode() not in data.splitlines():
        atomic(ignore, data.rstrip(b"\n") + b"\n" + EDIT_SESSION_REL.encode() + b"\n")
    _ensure_local_exclude(root)


def ensure_canonical_layout(
    root: Path | str,
    *,
    title: str = "",
    kind: str = "OneShot",
    language: str = "Tiếng Việt",
    overwrite_gitignore: bool = False,
    overwrite_agents: bool = False,
) -> list[str]:
    """Create canonical directories and baseline workspace template files safely."""
    resolved = _safe_root(root)
    created: list[str] = []
    for rel in CANONICAL_DIRS:
        folder = resolved / rel
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            created.append(rel + "/")
        if rel != ".studio" and not any(folder.iterdir()):
            keep = folder / ".gitkeep"
            keep.write_text("", encoding="utf-8")

    gi = resolved / ".gitignore"
    if overwrite_gitignore or not gi.exists():
        atomic(gi, WORKSPACE_GITIGNORE.encode("utf-8"))
        created.append(".gitignore")

    agents_file = resolved / "AGENTS.md"
    if overwrite_agents or not agents_file.exists():
        atomic(agents_file, workspace_agents_md(title or resolved.name).encode("utf-8"))
        created.append("AGENTS.md")

    readme_file = resolved / "README.md"
    if not readme_file.exists():
        atomic(
            readme_file,
            workspace_readme_md(title or resolved.name, kind=kind, language=language).encode(
                "utf-8"
            ),
        )
        created.append("README.md")

    return created


def _merge_production_dicts(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Monotonically merge spent quota counters so rollbacks never reset consumption,
    while allowing explicit user budget limit changes in `incoming` to take effect."""
    out = dict(base or {})
    inc = dict(incoming or {})

    # User-configured limits come from incoming when present (only spent counters are monotonic).
    if inc.get("limits"):
        out["limits"] = dict(inc["limits"])
    elif not out.get("limits"):
        out["limits"] = {"credits": 0, "images": 20, "motion": 0, "attempts": 2}

    # Monotonic native_attempts: max per target hash so rollback never restores spent attempts
    attempts: dict[str, int] = {}
    for src in (out.get("native_attempts") or {}, inc.get("native_attempts") or {}):
        if isinstance(src, dict):
            for key, count in src.items():
                if isinstance(count, int) and count >= 0:
                    attempts[str(key)] = max(attempts.get(str(key), 0), count)
    out["native_attempts"] = attempts

    # Append-only union of flow requests keyed by id (keeping settled state over pending)
    req_by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    status_rank = {"pending": 0, "rejected": 1, "accepted": 2}
    for src_list in (out.get("requests") or [], inc.get("requests") or []):
        if not isinstance(src_list, list):
            continue
        for item in src_list:
            if not isinstance(item, dict) or "id" not in item:
                continue
            rid = str(item["id"])
            if rid not in req_by_id:
                req_by_id[rid] = dict(item)
                order.append(rid)
            else:
                prev = req_by_id[rid]
                if status_rank.get(str(item.get("status", "")), 0) >= status_rank.get(
                    str(prev.get("status", "")), 0
                ):
                    req_by_id[rid] = dict(item)
    out["requests"] = [req_by_id[rid] for rid in order]

    # Keep manual_balance & balance_baseline from incoming when its baseline is >= current
    out_bb = int(out.get("balance_baseline") or 0)
    inc_bb = int(inc.get("balance_baseline") or 0)
    if inc_bb >= out_bb and ("manual_balance" in inc or "balance_baseline" in inc):
        out["balance_baseline"] = inc_bb
        if "manual_balance" in inc:
            out["manual_balance"] = inc["manual_balance"]
    else:
        out.setdefault("balance_baseline", out_bb)
        out.setdefault("manual_balance", inc.get("manual_balance"))
    return out


def sync_quota_ledger(
    root: Path | str,
    production_data: dict[str, Any] | None = None,
    *,
    ensure_production_file: bool = False,
) -> dict[str, Any]:
    """Synchronize `.studio/quota-ledger.json` monotonically with `editing/production-requests.json`."""
    resolved = _safe_root(root)
    ledger_path = resolved / QUOTA_LEDGER_REL
    prod_path = resolved / PRODUCTION_REQUESTS_REL

    ledger_val = read_json(ledger_path) if ledger_path.is_file() else {}
    file_val = read_json(prod_path) if prod_path.is_file() else {}

    merged = _merge_production_dicts(ledger_val, file_val)
    if production_data is not None:
        merged = _merge_production_dicts(merged, production_data)

    if ledger_val != merged or not ledger_path.is_file():
        atomic(ledger_path, encode(merged))
    if (prod_path.is_file() or ensure_production_file) and file_val != merged:
        atomic(prod_path, encode(merged))
    return merged


def init_repo(
    root: Path | str,
    *,
    title: str = "",
    kind: str = "OneShot",
    language: str = "Tiếng Việt",
    initial_commit: bool = True,
    message: str | None = None,
    active_jobs: bool = False,
) -> dict[str, Any]:
    """Initialize a standalone local Git repository for a workspace safely."""
    resolved = preflight(root, allow_uninitialized=True, active_jobs=active_jobs)
    ensure_canonical_layout(resolved, title=title, kind=kind, language=language)
    sync_quota_ledger(resolved)

    already_initialized = is_repo(resolved)
    if not already_initialized:
        proc = _run_git(resolved, ["init", "-b", "main"], check=False)
        if proc.returncode != 0:
            _run_git(resolved, ["init"])
            _run_git(resolved, ["symbolic-ref", "HEAD", "refs/heads/main"])

    # Set repository-local author identity only (never touch global git config).
    name_check = _run_git(resolved, ["config", "--local", "--get", "user.name"], check=False)
    if name_check.returncode != 0 or not name_check.stdout.strip():
        _run_git(resolved, ["config", "--local", "user.name", DEFAULT_AUTHOR_NAME])
    email_check = _run_git(resolved, ["config", "--local", "--get", "user.email"], check=False)
    if email_check.returncode != 0 or not email_check.stdout.strip():
        _run_git(resolved, ["config", "--local", "user.email", DEFAULT_AUTHOR_EMAIL])
    # Preserve UTF-8 Vietnamese paths cleanly in git status/diff output.
    _run_git(resolved, ["config", "--local", "core.quotepath", "false"])

    ensure_session_ignored(resolved)

    commit_info: dict[str, Any] = {"committed": False}
    if initial_commit:
        has_head = _run_git(resolved, ["rev-parse", "--verify", "HEAD"], check=False).returncode == 0
        if not has_head:
            label = slugify_vn(title or resolved.name, max_len=48, fallback="du-an")
            msg = message or f"init: khoi tao workspace {label}"
            commit_info = commit(resolved, msg)

    return {
        "initialized": True,
        "already_initialized": already_initialized,
        "commit": commit_info,
        "status": status(resolved),
    }


def _git_dir_size_bytes(root: Path) -> int:
    git_dir = root / ".git"
    if not git_dir.is_dir():
        return 0
    total = 0
    for dirpath, _, filenames in os.walk(git_dir):
        for fn in filenames:
            try:
                total += (Path(dirpath) / fn).lstat().st_size
            except OSError:
                pass
    return total


def status(root: Path | str) -> dict[str, Any]:
    """Return structured working-tree and HEAD status for a workspace."""
    resolved = _safe_root(root)
    if not is_repo(resolved):
        return {
            "initialized": False,
            "branch": "",
            "commit": "",
            "short_commit": "",
            "head_message": "",
            "head_time": "",
            "clean": True,
            "staged": [],
            "unstaged": [],
            "untracked": [],
            "conflicted": [],
            "pending_count": 0,
            "remotes": [],
            "lfs_detected": has_lfs_config(resolved),
            "repo_size_bytes": 0,
        }

    branch_proc = _run_git(resolved, ["symbolic-ref", "--short", "HEAD"], check=False)
    branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "HEAD"

    head_proc = _run_git(resolved, ["rev-parse", "HEAD"], check=False)
    head_commit = head_proc.stdout.strip() if head_proc.returncode == 0 else ""
    short_commit = head_commit[:8] if head_commit else ""

    head_message = ""
    head_time = ""
    if head_commit:
        meta = _run_git(resolved, ["log", "-1", "--format=%s%x1f%cI", "HEAD"], check=False)
        if meta.returncode == 0 and "\x1f" in meta.stdout:
            head_message, head_time = meta.stdout.strip().split("\x1f", 1)

    porcelain = _run_git(resolved, ["status", "--porcelain=v1", "-uall"])
    staged: list[dict[str, str]] = []
    unstaged: list[dict[str, str]] = []
    untracked: list[str] = []
    conflicted: list[str] = []

    for line in porcelain.stdout.splitlines():
        if len(line) < 4:
            continue
        x, y = line[0], line[1]
        path_str = line[3:]
        if x == "?" and y == "?":
            untracked.append(path_str)
            continue
        if "U" in (x, y) or (x == "A" and y == "A") or (x == "D" and y == "D"):
            conflicted.append(path_str)
            continue
        if x != " ":
            staged.append({"status": x, "path": path_str})
        if y != " ":
            unstaged.append({"status": y, "path": path_str})

    pending_count = len(staged) + len(unstaged) + len(untracked) + len(conflicted)
    return {
        "initialized": True,
        "branch": branch,
        "commit": head_commit,
        "short_commit": short_commit,
        "head_message": head_message,
        "head_time": head_time,
        "clean": pending_count == 0,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "conflicted": conflicted,
        "pending_count": pending_count,
        "remotes": has_remotes(resolved),
        "lfs_detected": has_lfs_config(resolved),
        "repo_size_bytes": _git_dir_size_bytes(resolved),
    }


def changed_production_paths(root: Path) -> set[str]:
    """Return exact, literal paths (including new files) for restart recovery."""
    args = ["--", "audio", "visual", "story", "editing", "production", "output", "qa"]
    has_head = _run_git(root, ["rev-parse", "--verify", "HEAD"], check=False).returncode == 0
    tracked = _run_git(root, ["diff", "--name-only", "--no-renames", "-z", *(["HEAD"] if has_head else []), *args])
    new = _run_git(root, ["ls-files", "--others", "--exclude-standard", "-z", *args])
    return set((tracked.stdout + new.stdout).split("\0")) - {""}


def require_trackable(root: Path, path: str) -> None:
    listed = _run_git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", path])
    if path not in listed.stdout.split("\0"):
        raise StudioError(f"Không thể lưu tệp vào Git: {path}")


def file_in_history(root: Path, path: str) -> bool:
    """Verify the current file's exact bytes at its literal path in a reachable commit."""
    blob = _run_git(root, ["hash-object", "--no-filters", "--", path]).stdout.strip()
    commits = _run_git(root, ["log", "--all", "--full-history", "--format=%H", "--", path])
    for commit_id in commits.stdout.splitlines():
        saved = _run_git(root, ["rev-parse", "--verify", f"{commit_id}:{path}"], check=False)
        if saved.returncode == 0 and saved.stdout.strip() == blob:
            return True
    return False


def _validate_commit_message(message: str) -> str:
    msg = (message or "").strip()
    if len(msg) < 4:
        raise StudioError("Thông điệp commit cần mô tả rõ thay đổi (tối thiểu 4 ký tự).")
    generic = {"update", "fix", "changes", "new version", "final", "final final", "wip"}
    if msg.lower() in generic:
        raise StudioError("Hãy dùng thông điệp commit cụ thể thay vì thông điệp chung chung.")
    return msg


def commit(
    root: Path | str,
    message: str,
    *,
    paths: list[str] | None = None,
    allow_empty: bool = False,
    active_jobs: bool = False,
) -> dict[str, Any]:
    """Stage changes and create a meaningful local Git commit."""
    resolved = preflight(root, active_jobs=active_jobs)
    msg = _validate_commit_message(message)
    st = status(resolved)
    if st["conflicted"]:
        raise StudioError(
            "Không thể tạo checkpoint khi còn tệp xung đột: " + ", ".join(st["conflicted"][:5])
        )

    _ensure_local_exclude(resolved)
    sync_quota_ledger(resolved)

    new_paths = []
    if paths:
        # --only snapshots these working files and preserves unrelated index entries.
        # Git needs intent-to-add entries only for previously untracked files.
        new_paths = _run_git(resolved, ["ls-files", "--others", "--exclude-standard", "-z", "--", *paths]).stdout.split("\0")
        new_paths = [path for path in new_paths if path]
        changes = _run_git(resolved, ["status", "--porcelain=v1", "--no-renames", "-z", "-uall", "--", *paths])
        changed_files = [entry[3:] for entry in changes.stdout.split("\0") if entry]
    else:
        _run_git(resolved, ["add", "-A"])
        staged = _run_git(resolved, ["diff", "--cached", "--name-only", "-z"])
        changed_files = [path for path in staged.stdout.split("\0") if path]
    if not changed_files and not allow_empty:
        return {
            "committed": False,
            "commit": st["commit"],
            "short_commit": st["short_commit"],
            "branch": st["branch"],
            "message": msg,
            "changed_files": [],
        }

    cmd = ["commit", "-m", msg]
    if allow_empty:
        cmd.append("--allow-empty")
    if paths:
        cmd.extend(["--only", "--", *changed_files])
    if new_paths:
        _run_git(resolved, ["add", "--intent-to-add", "--", *new_paths])
    try:
        _run_git(resolved, cmd)
    except Exception:
        if new_paths:
            _run_git(resolved, ["rm", "--cached", "--", *new_paths])
        raise
    after = status(resolved)
    return {
        "committed": True,
        "commit": after["commit"],
        "short_commit": after["short_commit"],
        "branch": after["branch"],
        "message": msg,
        "changed_files": changed_files,
    }


def auto_checkpoint(
    root: Path | str,
    category: str,
    summary: str,
    *,
    paths: list[str] | None = None,
    active_jobs: bool = False,
) -> dict[str, Any]:
    """Create an automatic semantic checkpoint if the workspace is a Git repo with changes."""
    resolved = preflight(root, allow_uninitialized=True, active_jobs=active_jobs)
    if not is_repo(resolved):
        return {"committed": False, "skipped": "not_a_repo"}
    cat = slugify_vn(category, max_len=24, fallback="checkpoint")
    clean_summary = re.sub(r"\s+", " ", (summary or "").strip())[:120]
    if not clean_summary:
        clean_summary = "cap nhat du an"
    return commit(resolved, f"{cat}: {clean_summary}", paths=paths)


def record_edit_session(root: Path, changed_paths) -> dict:
    """Build the session metadata to journal atomically with a manual save."""
    session_path = root / EDIT_SESSION_REL
    previous = read_json(session_path) if session_path.exists() else {}
    paths = sorted(set(previous.get("paths", [])) | set(changed_paths))
    areas = set()
    for path in paths:
        if path.endswith("/storyboard.json"):
            areas.add("visual")
        elif path == "project.json":
            areas.add("story")
        else:
            areas.add(path.split("/", 1)[0])
    stamp = now()
    return {
        "started_at": previous.get("started_at", stamp),
        "last_edit_at": stamp,
        "save_count": previous.get("save_count", 0) + 1,
        "areas": sorted(areas),
        "paths": paths,
    }


def edit_session_due(session: dict) -> bool:
    elapsed = datetime.fromisoformat(now()) - datetime.fromisoformat(session["started_at"])
    return (elapsed.total_seconds() >= int(os.getenv("STUDIO_EDIT_SESSION_SECONDS", "300"))
            or session["save_count"] >= int(os.getenv("STUDIO_EDIT_SESSION_MAX_SAVES", "20")))


def flush_edit_session(root: Path | str, reason: str = "idle") -> dict:
    resolved = _safe_root(root)
    session_path = resolved / EDIT_SESSION_REL
    if not session_path.exists():
        return {"committed": False}
    preflight(resolved)
    session = read_json(session_path)
    areas = session["areas"]
    category = areas[0] if len(areas) == 1 else "editing"
    result = commit(resolved, f"{category}: luu phien chinh sua ({reason})", paths=session["paths"])
    session_path.unlink()
    return result


def ensure_working_branch(root: Path | str, kind: str, topic: str, *, active_jobs=False) -> str:
    resolved = preflight(root, active_jobs=active_jobs)
    branch = _run_git(resolved, ["symbolic-ref", "--short", "HEAD"]).stdout.strip()
    if branch.startswith((f"work/{kind}/", "fix/", "experiment/")):
        return branch
    base = suggest_branch_name(kind, topic)
    names = set(_run_git(resolved, ["for-each-ref", "--format=%(refname:short)", "refs/heads"]).stdout.splitlines())
    name = base
    sequence = 2
    while name in names:
        name = f"{base}-{sequence:02}"
        sequence += 1
    return create_branch(resolved, name)["branch"]


def history(root: Path | str, *, limit: int = 50, branch: str | None = None) -> list[dict[str, Any]]:
    """Return commit history with tags and changed files."""
    resolved = _safe_root(root)
    if not is_repo(resolved):
        return []
    if _run_git(resolved, ["rev-parse", "--verify", "HEAD"], check=False).returncode != 0:
        return []

    tags_by_commit: dict[str, list[str]] = {}
    tag_proc = _run_git(
        resolved,
        ["tag", "--format=%(objectname:short)%09%(*objectname)%09%(objectname)%09%(refname:short)"],
        check=False,
    )
    if tag_proc.returncode == 0:
        for row in tag_proc.stdout.splitlines():
            parts = row.split("\t")
            if len(parts) == 4:
                target = parts[1] or parts[2]
                tags_by_commit.setdefault(target, []).append(parts[3])

    ref = branch or "HEAD"
    fmt = "%x1e%H%x1f%h%x1f%P%x1f%an%x1f%cI%x1f%s%x1f%b"
    proc = _run_git(
        resolved,
        ["log", f"-n{max(1, min(200, int(limit)))}", f"--format={fmt}", "--name-status", ref],
        check=False,
    )
    if proc.returncode != 0:
        return []

    entries: list[dict[str, Any]] = []
    for block in proc.stdout.split("\x1e"):
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        header = lines[0].split("\x1f")
        if len(header) < 6:
            continue
        full_hash = header[0]
        short_hash = header[1]
        parents = header[2].split() if header[2] else []
        author = header[3]
        iso_time = header[4]
        subject = header[5]
        body = header[6].strip() if len(header) > 6 else ""

        files: list[dict[str, str]] = []
        for frow in lines[1:]:
            frow = frow.strip()
            if not frow or "\t" not in frow:
                continue
            parts = frow.split("\t")
            files.append({"status": parts[0], "path": parts[-1]})

        entries.append(
            {
                "commit": full_hash,
                "short_commit": short_hash,
                "parents": parents,
                "author": author,
                "time": iso_time,
                "subject": subject,
                "body": body,
                "tags": sorted(tags_by_commit.get(full_hash, [])),
                "files_count": len(files),
                "files": files[:100],
            }
        )
    return entries


def version_has_export(root, commit_id):
    """Only called with full commit IDs returned by history."""
    return _run_git(root, ["cat-file", "-e", commit_id + ":output/bundle-manifest.json"], check=False).returncode == 0


def validate_ref(root: Path, ref: str) -> str:
    clean = (ref or "").strip()
    if not clean or clean.startswith("-"):
        raise StudioError("Mã tham chiếu Git không hợp lệ.")
    proc = _run_git(root, ["rev-parse", "--verify", f"{clean}^{{commit}}"], check=False)
    if proc.returncode != 0:
        raise StudioError(f"Không tìm thấy phiên bản Git: {clean}")
    return proc.stdout.strip()


def commit_diff(root: Path | str, rev_a: str, rev_b: str | None = None) -> dict[str, Any]:
    """Compare two revisions (or one commit against its parent)."""
    resolved = _safe_root(root)
    if not is_repo(resolved):
        raise StudioError("Dự án chưa được khởi tạo Git cục bộ.")
    sha_a = validate_ref(resolved, rev_a)
    if rev_b:
        sha_b = validate_ref(resolved, rev_b)
        range_args = [sha_a, sha_b]
    else:
        parent_proc = _run_git(resolved, ["rev-parse", "--verify", f"{sha_a}^"], check=False)
        if parent_proc.returncode == 0:
            range_args = [parent_proc.stdout.strip(), sha_a]
        else:
            # Root commit diff against empty tree
            range_args = ["4b825dc642cb6eb9a060e54bf8d69288fbee4904", sha_a]

    ns = _run_git(resolved, ["diff", "--name-status", *range_args])
    files = []
    for ln in ns.stdout.splitlines():
        if "\t" in ln:
            parts = ln.split("\t")
            files.append({"status": parts[0], "path": parts[-1]})
    stat = _run_git(resolved, ["diff", "--stat", *range_args]).stdout.strip()
    patch = _run_git(resolved, ["diff", "--no-color", "--unified=2", *range_args]).stdout
    return {
        "from_rev": range_args[0][:8],
        "to_rev": range_args[1][:8],
        "files_count": len(files),
        "files": files,
        "stat": stat,
        "patch_preview": patch[:12000],
    }


def list_branches(root: Path | str) -> dict[str, Any]:
    resolved = _safe_root(root)
    if not is_repo(resolved):
        return {"current": "", "branches": []}
    current = status(resolved)["branch"]
    proc = _run_git(
        resolved,
        [
            "for-each-ref",
            "--sort=-committerdate",
            "--format=%(refname:short)%09%(objectname:short)%09%(committerdate:iso-strict)%09%(subject)",
            "refs/heads",
        ],
        check=False,
    )
    rows = []
    if proc.returncode == 0:
        for ln in proc.stdout.splitlines():
            parts = ln.split("\t")
            if len(parts) >= 4:
                rows.append(
                    {
                        "name": parts[0],
                        "commit": parts[1],
                        "time": parts[2],
                        "subject": parts[3],
                        "current": parts[0] == current,
                    }
                )
    return {"current": current, "branches": rows}


def _validate_branch_name(root: Path, name: str) -> str:
    clean = (name or "").strip()
    if not clean or clean.startswith("-") or ".." in clean or " " in clean:
        raise StudioError("Tên nhánh Git không hợp lệ.")
    proc = _run_git(root, ["check-ref-format", "--branch", clean], check=False)
    if proc.returncode != 0:
        raise StudioError(f"Tên nhánh không hợp lệ theo chuẩn Git: {clean}")
    return clean


def suggest_branch_name(kind: str, topic: str) -> str:
    """Build a canonical working branch name (e.g. work/story/refine-opening)."""
    prefix_map = {
        "story": "work/story",
        "audio": "work/audio",
        "video": "work/video",
        "fix": "fix",
        "experiment": "experiment",
        "migration": "migration",
    }
    prefix = prefix_map.get(kind, "work/video")
    slug = slugify_vn(topic, max_len=40, fallback="cap-nhat")
    return f"{prefix}/{slug}"


def create_branch(
    root: Path | str,
    name: str,
    *,
    checkout: bool = True,
    start_point: str | None = None,
    active_jobs: bool = False,
    auto_checkpoint_dirty: bool = True,
) -> dict[str, Any]:
    """Create a working branch safely, protecting dirty state and blocking on active jobs."""
    resolved = preflight(root, active_jobs=active_jobs)

    branch_name = _validate_branch_name(resolved, name)
    if start_point:
        start_point = validate_ref(resolved, start_point)
        _check_git_attributes(resolved, start_point)
    exists = (
        _run_git(resolved, ["show-ref", "--verify", "--quiet", f"refs/heads/{branch_name}"], check=False).returncode
        == 0
    )
    if exists and checkout:
        _check_git_attributes(resolved, f"refs/heads/{branch_name}")
    flush_edit_session(resolved, "branch")
    st = status(resolved)
    if st["conflicted"]:
        raise StudioError("Không thể tạo nhánh khi đang có xung đột hợp nhất.")
    if not st["clean"] and checkout:
        if auto_checkpoint_dirty:
            commit(resolved, f"checkpoint: luu trang thai truoc khi tao nhanh {branch_name}")
        else:
            raise StudioError("Có thay đổi chưa lưu checkpoint. Hãy tạo checkpoint trước khi chuyển nhánh.")

    if exists:
        if checkout and st["branch"] != branch_name:
            _run_git(resolved, ["checkout", branch_name])
        return {"branch": branch_name, "created": False, "status": status(resolved)}

    args = ["checkout", "-b", branch_name] if checkout else ["branch", branch_name]
    if start_point:
        args.append(start_point)
    _run_git(resolved, args)
    return {"branch": branch_name, "created": True, "status": status(resolved)}


def switch_branch(
    root: Path | str,
    name: str,
    *,
    active_jobs: bool = False,
    auto_checkpoint_dirty: bool = False,
) -> dict[str, Any]:
    """Switch to an existing local branch safely."""
    resolved = preflight(root, active_jobs=active_jobs)

    branch_name = _validate_branch_name(resolved, name)
    exists = (
        _run_git(resolved, ["show-ref", "--verify", "--quiet", f"refs/heads/{branch_name}"], check=False).returncode
        == 0
    )
    if not exists:
        raise StudioError(f"Không tìm thấy nhánh: {branch_name}")
    _check_git_attributes(resolved, f"refs/heads/{branch_name}")

    flush_edit_session(resolved, "branch")
    st = status(resolved)
    if st["branch"] == branch_name:
        return {"branch": branch_name, "switched": False, "status": st}
    if st["conflicted"]:
        raise StudioError("Không thể chuyển nhánh khi còn tệp xung đột.")
    if not st["clean"]:
        if auto_checkpoint_dirty:
            commit(resolved, f"checkpoint: luu trang thai truoc khi chuyen nhanh {branch_name}")
        else:
            raise StudioError(
                "Có thay đổi chưa tạo checkpoint. Hãy tạo checkpoint trước khi chuyển nhánh."
            )

    ledger_before = sync_quota_ledger(resolved)
    _run_git(resolved, ["checkout", branch_name])
    sync_quota_ledger(resolved, ledger_before, ensure_production_file=True)
    return {"branch": branch_name, "switched": True, "status": status(resolved)}


def merge_branch(
    root: Path | str,
    source_branch: str,
    *,
    active_jobs: bool = False,
    no_ff: bool = True,
) -> dict[str, Any]:
    """Merge a branch cleanly; aborts safely on conflict without silently choosing binary versions."""
    resolved = preflight(root, active_jobs=active_jobs)

    src = _validate_branch_name(resolved, source_branch)
    _check_git_attributes(resolved, validate_ref(resolved, src))
    st = status(resolved)
    if not st["clean"]:
        raise StudioError("Hãy tạo checkpoint cho thay đổi hiện tại trước khi hợp nhất nhánh.")
    if src == st["branch"]:
        raise StudioError("Không thể hợp nhất nhánh vào chính nó.")

    args = ["merge", "--no-edit"]
    if no_ff:
        args.append("--no-ff")
    args.append(src)
    proc = _run_git(resolved, args, check=False)
    if proc.returncode != 0:
        conflict_st = status(resolved)
        conflicts = conflict_st["conflicted"]
        _run_git(resolved, ["merge", "--abort"], check=False)
        raise StudioError(
            "Hợp nhất nhánh gặp xung đột và đã hủy an toàn (không tự chọn tệp nhị phân): "
            + (", ".join(conflicts[:8]) if conflicts else (proc.stderr or proc.stdout).strip()[:200])
        )
    sync_quota_ledger(resolved)
    return {"merged": src, "into": st["branch"], "status": status(resolved)}


def list_tags(root: Path | str) -> list[dict[str, str]]:
    resolved = _safe_root(root)
    if not is_repo(resolved):
        return []
    proc = _run_git(
        resolved,
        [
            "for-each-ref",
            "--sort=-creatordate",
            "--format=%(refname:short)%09%(objectname:short)%09%(*objectname:short)%09%(creatordate:iso-strict)%09%(contents:subject)",
            "refs/tags",
        ],
        check=False,
    )
    tags = []
    if proc.returncode == 0:
        for ln in proc.stdout.splitlines():
            parts = ln.split("\t")
            if len(parts) >= 5:
                tags.append(
                    {
                        "name": parts[0],
                        "commit": parts[2] or parts[1],
                        "time": parts[3],
                        "message": parts[4],
                    }
                )
    return tags


def create_tag(
    root: Path | str,
    name: str,
    *,
    message: str = "",
    ref: str = "HEAD",
    active_jobs: bool = False,
) -> dict[str, Any]:
    resolved = preflight(root, active_jobs=active_jobs)
    clean = (name or "").strip()
    if not clean or clean.startswith("-") or " " in clean:
        raise StudioError("Tên mốc (tag) không hợp lệ.")
    if _run_git(resolved, ["check-ref-format", f"refs/tags/{clean}"], check=False).returncode != 0:
        raise StudioError(f"Tên mốc (tag) không hợp lệ theo chuẩn Git: {clean}")
    target = validate_ref(resolved, ref)
    exists = (
        _run_git(resolved, ["show-ref", "--verify", "--quiet", f"refs/tags/{clean}"], check=False).returncode
        == 0
    )
    if exists:
        raise StudioError(f"Mốc (tag) '{clean}' đã tồn tại.")
    msg = (message or f"Moc phien ban {clean}").strip()
    _run_git(resolved, ["tag", "-a", clean, target, "-m", msg])
    return {"name": clean, "commit": target[:8], "message": msg}


def _tracked_files_at(root: Path, ref: str) -> set[str]:
    proc = _run_git(root, ["ls-tree", "-r", "--name-only", ref], check=True)
    return {ln.strip() for ln in proc.stdout.splitlines() if ln.strip()}


def restore_revision(
    root: Path | str,
    ref: str,
    *,
    active_jobs: bool = False,
    auto_checkpoint_dirty: bool = True,
) -> dict[str, Any]:
    """Non-destructively restore tracked workspace state to `ref` as a new commit.

    - Never runs `git reset --hard` or `git clean -fdx`.
    - Protects dirty pending work with an automatic checkpoint before restoring.
    - Preserves `.studio/quota-ledger.json` monotonically so quota counters NEVER decrease.
    """
    resolved = preflight(root, active_jobs=active_jobs)

    # Guard disk space (>= 50 MB free)
    free_bytes = shutil.disk_usage(resolved).free
    if free_bytes < 50 * 1024 * 1024:
        raise StudioError("Dung lượng ổ đĩa trống dưới 50 MB. Hãy giải phóng bộ nhớ trước khi khôi phục.")

    target_sha = validate_ref(resolved, ref)
    _check_git_attributes(resolved, target_sha)
    flush_edit_session(resolved, "restore/revert")
    st = status(resolved)
    if st["conflicted"]:
        raise StudioError("Không thể khôi phục khi đang có tệp xung đột.")

    # Always snapshot current quota ledger before touching working tree.
    ledger_before = sync_quota_ledger(resolved)

    pre_checkpoint = None
    if not st["clean"]:
        if auto_checkpoint_dirty:
            pre_checkpoint = commit(
                resolved, f"checkpoint: luu truoc khi khoi phuc {target_sha[:8]}"
            )
        else:
            raise StudioError(
                "Có thay đổi chưa tạo checkpoint. Hãy lưu checkpoint trước khi khôi phục."
            )

    current_tracked = _tracked_files_at(resolved, "HEAD")
    target_tracked = _tracked_files_at(resolved, target_sha)
    to_remove = sorted(current_tracked - target_tracked)

    if to_remove:
        _run_git(resolved, ["rm", "-f", "--", *to_remove])
    if target_tracked:
        _run_git(resolved, ["checkout", target_sha, "--", "."])

    # Re-apply monotonic quota ledger so rollback NEVER resets AI generation counts!
    sync_quota_ledger(resolved, ledger_before, ensure_production_file=True)

    result = commit(
        resolved,
        f"restore: khoi phuc trang thai tu {target_sha[:8]}",
    )
    return {
        "restored_from": target_sha,
        "short_target": target_sha[:8],
        "pre_checkpoint": pre_checkpoint,
        "commit": result,
        "removed_count": len(to_remove),
        "status": status(resolved),
    }


def revert_commit(
    root: Path | str,
    ref: str,
    *,
    active_jobs: bool = False,
) -> dict[str, Any]:
    """Safely revert a specific commit via `git revert --no-edit` without rewriting history."""
    resolved = preflight(root, active_jobs=active_jobs)

    target_sha = validate_ref(resolved, ref)
    parents = _run_git(resolved, ["show", "-s", "--format=%P", target_sha]).stdout.split()
    for parent in parents:
        _check_git_attributes(resolved, parent)
    flush_edit_session(resolved, "restore/revert")
    st = status(resolved)
    if not st["clean"]:
        raise StudioError("Hãy tạo checkpoint cho thay đổi hiện tại trước khi hoàn tác commit.")

    ledger_before = sync_quota_ledger(resolved)
    proc = _run_git(resolved, ["revert", "--no-edit", target_sha], check=False)
    if proc.returncode != 0:
        conflict_st = status(resolved)
        conflicts = conflict_st["conflicted"]
        _run_git(resolved, ["revert", "--abort"], check=False)
        raise StudioError(
            "Hoàn tác commit gặp xung đột và đã hủy an toàn: "
            + (", ".join(conflicts[:8]) if conflicts else (proc.stderr or proc.stdout).strip()[:200])
        )
    # Restore monotonic quota ledger if revert touched editing/production-requests.json
    merged = sync_quota_ledger(resolved, ledger_before)
    after_st = status(resolved)
    if not after_st["clean"]:
        commit(resolved, f"qa: bao toan so cai han muc sau hoan tac {target_sha[:8]}")
    return {
        "reverted": target_sha,
        "short_target": target_sha[:8],
        "quota_preserved": merged.get("native_attempts", {}),
        "status": status(resolved),
    }
