"""Subscription quota checks and native image artifacts from isolated CLI turns."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from threading import Timer
from uuid import UUID
from PIL import Image

from . import agents
from .media import filehash
from .storage import DATA, Waiting, StudioError


def subscription_limits():
    if not shutil.which("codex"):
        raise Waiting("Chưa cài Codex.")
    DATA.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(
        ["codex", "app-server", "--listen", "stdio://"],
        cwd=DATA,
        env=agents.cli_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    timer = Timer(15, p.kill)
    timer.start()

    def send(method, params, ident=None):
        req = dict(method=method, params=params)
        if ident is not None:
            req["id"] = ident
        p.stdin.write(json.dumps(req) + "\n")
        p.stdin.flush()
        if ident is not None:
            for line in p.stdout:
                msg = json.loads(line)
                if msg.get("id") == ident:
                    return msg.get("result", {})
            raise ValueError()

    try:
        send(
            "initialize",
            {
                "clientInfo": {
                    "name": "ai-story-studio",
                    "title": "AI Story Studio",
                    "version": "1",
                }
            },
            1,
        )
        send("initialized", {})
        return send("account/rateLimits/read", {}, 2).get("rateLimits", {})
    except (OSError, ValueError):
        raise Waiting("Chưa đọc được hạn mức Codex. Hãy kiểm tra kết nối.") from None
    finally:
        timer.cancel()
        p.kill()
        p.wait()
        p.stdin.close()
        p.stdout.close()


def check_quota(data):
    credits = data.get("credits") or {}
    if credits.get("hasCredits") is not False or credits.get("unlimited") is not False:
        raise Waiting("Chưa tách được tín dụng mua thêm khỏi hạn mức thuê bao Codex.")
    windows = [data.get(k) for k in ("primary", "secondary") if data.get(k)]
    if (
        not windows
        or any(q.get("usedPercent", 100) > 95 for q in windows)
        or data.get("rateLimitReachedType")
        or data.get("spendControlReached")
    ):
        raise Waiting(
            "Hạn mức Codex dưới ngưỡng an toàn 5% hoặc chưa sẵn sàng. Hãy dùng tài khoản Codex hợp lệ khác, chuyển AGY hoặc chờ đặt lại."
        )


def image(job, path, prompt, refs):
    if not agents.inspect_agent("codex")["ready"]:
        raise Waiting("Hãy đăng nhập Codex bằng ChatGPT.")
    thread = ""
    errors = []

    def event(line):
        nonlocal thread
        try:
            data = json.loads(line)
        except ValueError:
            return
        if data.get("type") == "thread.started":
            thread = str(UUID(data["thread_id"]))
            job.update("Codex đang tạo ảnh bằng hạn mức thuê bao", 30, True)
        if data.get("type") in ("error", "turn.failed"):
            errors.append(str(data)[:400])

    args = agents.codex_args(True)
    instruction = "Use the native image generation tool once. No other tools. Return the image."
    with tempfile.TemporaryDirectory(dir=DATA) as cwd:
        for index, ref in enumerate(refs):
            local = Path(cwd) / f"reference-{index + 1}{ref.suffix}"
            shutil.copyfile(ref, local)
            args += ["--image", str(local)]
        if refs:
            instruction += (
                f" Use the {len(refs)} images attached to this turn as visual references."
                " Use num_last_images_to_include for the attached conversation images."
                " Do not pass filesystem paths to the image tool."
            )
        rc = job.process(
            args + ["-"],
            cwd=cwd,
            env=agents.cli_env(),
            line=event,
            limit=600,
            stdin=instruction + "\n" + prompt,
        )
    if rc or not thread:
        raise Waiting(agents.classify_error(" ".join(errors)))
    base = (
        Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
        / "generated_images"
    )
    directory = base / thread
    if base.is_symlink() or directory.is_symlink():
        raise StudioError("Thư mục ảnh Codex không hợp lệ.")
    files = [f for f in directory.glob("*.png") if not f.is_symlink() and f.is_file()]
    if len(files) != 1:
        raise Waiting("Codex chưa trả về đúng một ảnh PNG cho phiên vừa chạy.")
    with Image.open(files[0]) as im:
        if im.format != "PNG":
            raise StudioError("Định dạng ảnh Codex không hợp lệ.")
        dimensions = im.size
        im.verify()
    shutil.copyfile(files[0], path)
    return {
        "thread_id": thread,
        "width": dimensions[0],
        "height": dimensions[1],
        "cost": "subscription",
    }


def check_agy_quota():
    try:
        quota = agents.agy_quota()
        windows = [q for q in quota if q["group"] == "Gemini Models"]
        if windows and all(0.05 <= q["remaining"] <= 1 for q in windows):
            return
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        pass
    raise Waiting(
        "Chưa xác nhận được hạn mức Gemini còn lại. Kiểm tra đăng nhập và hạn mức Antigravity."
    )


def agy_image(job, cache, prompt, refs):
    brain = Path.home() / ".gemini/antigravity-cli/brain"
    existing = {p.name for p in brain.iterdir()} if brain.is_dir() else set()
    conversations = set()
    steps = set()
    response = ""
    finished = False

    def collect(value):
        try:
            ident = str(UUID(value))
        except (ValueError, TypeError, AttributeError):
            return
        if ident not in existing and ident not in conversations:
            conversations.add(ident)
            job.update(f"Phiên tạo hình Antigravity: {ident}", event=True)

    def event(line):
        nonlocal response, finished
        try:
            item = json.loads(line)
        except ValueError:
            return
        if item.get("event") == "step_update":
            step = item["step_update"]
            collect(step.get("conversation_id"))
            for child in step.get("subagent_info", {}).get("subagents", []):
                collect(child.get("conversation_id"))
            if (
                step.get("step_type") in ("subagent", "tool_call")
                and step.get("step_index") not in steps
            ):
                steps.add(step.get("step_index"))
                job.update("Antigravity đang xử lý yêu cầu tạo ảnh", 50, True)
        if item.get("event") == "result":
            result = item["result"]
            collect(result.get("conversation_id"))
            response = (
                str(result.get("response", "")) + " " + str(result.get("error", ""))
            )
            finished = result.get("status") == "SUCCESS"

    DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DATA) as folder:
        reference_paths = []
        for i, source in enumerate(refs):
            copy = Path(folder) / f"reference-{i}{source.suffix}"
            shutil.copyfile(source, copy)
            reference_paths.append(str(copy))
        instruction = "Use the native generate_image tool once. No retries, alternate tools or billing. Return the generated conversation image artifact or its exact error."
        if reference_paths:
            instruction += (
                " Pass these reference images to the image tool: "
                + json.dumps(reference_paths)
            )
        job.update("Đang gửi yêu cầu ảnh Antigravity bằng hạn mức thuê bao", 25, True)
        rc = job.process(
            [
                "agy",
                "--print",
                instruction + "\n" + prompt,
                "--settings",
                json.dumps(agents.AGY_SETTINGS),
                "--disable-slash-commands",
                "--sandbox",
                "--output-format",
                "stream-json",
                "--print-timeout",
                "420s",
            ],
            cwd=folder,
            env=agents.cli_env(),
            line=event,
            limit=450,
        )
    reference_hashes = {filehash(ref) for ref in refs}
    files = []
    for ident in sorted(conversations):
        directory = brain / ident
        if not directory.is_dir() or directory.resolve() != directory:
            continue
        # CLI 1.5.25 saves generated media at the conversation root. Nested
        # folders also contain user uploads and internal scratch images.
        for path in directory.iterdir():
            if (
                path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                and path.resolve() == path
                and path.is_file()
                and (not reference_hashes or filehash(path) not in reference_hashes)
            ):
                files.append((ident, path))
    if rc or not finished or len(files) != 1:
        msg = response.lower()
        if "503" in msg or "no capacity" in msg:
            raise Waiting("Antigravity báo dịch vụ tạo ảnh thiếu công suất (503).")
        if "429" in msg or "quota" in msg or "rate limit" in msg:
            raise Waiting("Antigravity báo giới hạn sử dụng dịch vụ tạo ảnh.")
        if "401" in msg or "unauthenticated" in msg:
            raise Waiting("Phiên Antigravity cần đăng nhập lại.")
        raise Waiting("Antigravity chưa trả về đúng một tệp ảnh cho yêu cầu này.")
    thread, source = files[0]
    try:
        with Image.open(source) as im:
            suffix = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}[im.format]
            im.verify()
        with Image.open(source) as im:
            im.load()
    except (OSError, ValueError, KeyError) as exc:
        raise StudioError("Không đọc được tệp ảnh Antigravity.") from exc
    dest = cache.with_suffix(suffix)
    shutil.copyfile(source, dest)
    return dest, {"thread_id": thread, "cost": "subscription"}
