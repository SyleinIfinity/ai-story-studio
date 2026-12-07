"""Read subscription limits via App Server, import only the new CLI turn's PNG."""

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
        or any(q.get("usedPercent", 100) >= 100 for q in windows)
        or data.get("rateLimitReachedType")
        or data.get("spendControlReached")
    ):
        raise Waiting("Hạn mức Codex chưa sẵn sàng. Chờ đặt lại trước khi tạo.")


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
    for ref in refs:
        args += ["--image", str(ref)]
    with tempfile.TemporaryDirectory(dir=DATA) as cwd:
        rc = job.process(
            args + ["-"],
            cwd=cwd,
            env=agents.cli_env(),
            line=event,
            limit=240,
            stdin="Use the native image generation tool once. No other tools. Return the image.\n"
            + prompt,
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
