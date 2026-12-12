"""Drive the shipped frontend. Replace only the OS chooser with a temporary folder."""

import json
import shutil
import socket
import threading
import time

import pytest
import uvicorn

from backend import agents, api, storage


def test_desktop_story_to_video(tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    chromium = shutil.which("chromium") or shutil.which("google-chrome")
    if not chromium or not api.dist.is_dir():
        pytest.skip("Build the frontend and install Chromium to run the desktop check.")
    root = tmp_path / "Xưởng truyện"
    root.mkdir()
    for mod in (storage, agents):
        monkeypatch.setattr(mod, "DATA", tmp_path / "settings")
    monkeypatch.setattr(api, "workspace", None)
    monkeypatch.setattr(api, "lease", None)
    monkeypatch.setattr(api, "ticket", "browser-fixture")
    image = storage.APP / "frontend/public/art/corridor.webp"
    monkeypatch.setattr(
        api, "choose", lambda kind: str(image if kind == "media" else root)
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    monkeypatch.setattr(api, "port", sock.getsockname()[1])
    server = uvicorn.Server(
        uvicorn.Config(api.app, access_log=False, log_level="error")
    )
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chromium)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.set_default_timeout(30000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda d: d.accept())
            page.goto(f"http://127.0.0.1:{api.port}/?mode=expert#launch={api.ticket}")
            page.get_by_text("Đang hoạt động", exact=True).wait_for()
            button = lambda name: page.get_by_role("button", name=name, exact=True)
            button("Kết nối AI Agent").click()
            page.get_by_label("Chọn Agent").select_option("mock")
            button("Lưu cài đặt").click()
            page.get_by_text("Đã lưu cài đặt.").wait_for()
            page.keyboard.press("Escape")
            button("Tạo dự án mới").click()
            page.get_by_label("Tên dự án", exact=True).fill("Màn đêm sân trường")
            button("Tạo dự án").click()
            page.get_by_role("textbox", name="Bản thảo").wait_for()
            page.get_by_label("Yêu cầu sáng tác").select_option("Viết truyện và hồ sơ")
            button("Gửi yêu cầu").click()
            button("Duyệt đề xuất").click()
            button("Chấp nhận").click()
            page.get_by_role("dialog").wait_for(state="hidden")
            assert "Linh" in page.get_by_role("textbox", name="Bản thảo").input_value()
            button("Tạo âm thanh").click()
            button("Tạo lời đọc").click()
            button("Bắt đầu tạo").click()
            page.get_by_role("dialog").wait_for(state="hidden")

            def await_task(kind):
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline:
                    rows = [
                        json.loads(f.read_text())
                        for f in (root / ".studio/tasks").glob("*.json")
                    ]
                    if any(t["kind"] == kind and t["status"] == "failed" for t in rows):
                        pytest.fail(str([(t["kind"], t["message"]) for t in rows]))
                    if any(
                        t["kind"] == kind and t["status"] == "completed" for t in rows
                    ) and all(t["status"] not in ("pending", "running") for t in rows):
                        return
                    page.wait_for_timeout(150)
                pytest.fail("Desktop task did not finish: " + kind)

            await_task("media")
            button("Giọng đọc").click()
            button("Nghe thử giọng cục bộ").first.click()
            await_task("voice-preview")
            page.locator("audio").first.wait_for()
            button("Tạo video").click()
            button("Tạo hình ảnh").click()
            page.get_by_label("Nhà cung cấp").select_option("mock")
            button("Bắt đầu tạo").click()
            page.get_by_role("dialog").wait_for(state="hidden")
            await_task("media")
            page.locator(".preview-stage img").wait_for()
            button("Dựng timeline").click()
            page.get_by_text("Cảnh 1 · Dưới mái hiên", exact=True).wait_for()
            button("Kết xuất").click()
            page.get_by_label("Bản xem thử độ phân giải thấp").check()
            button("Bắt đầu kết xuất").click()
            await_task("render")
            page.locator("video").wait_for()
            page.locator("video").evaluate(
                "v => v.readyState >= 1 ? true : new Promise(resolve => v.addEventListener('loadedmetadata', resolve, {once:true}))"
            )
            assert page.locator("video").evaluate("v=>v.duration") > 60
            button("Timeline").click()
            page.locator(".clip.visual").last.click()
            page.get_by_label("Thời lượng (ms)", exact=True).fill("5000")
            page.keyboard.press("Control+s")
            page.get_by_text("Đã lưu toàn bộ dự án.").wait_for()
            page.reload()
            button("Timeline").click()
            assert page.locator(".clip").count() > 10
            button("Tệp").click()
            button("Đóng dự án").click()
            page.get_by_role("heading", name="Không gian sáng tác").wait_for()
            button("Mở dự án").click()
            button("Timeline").click()
            assert page.locator(".clip").count() > 10
            button("Tạo hình ảnh").click()
            page.get_by_label("Nhà cung cấp").select_option("flow")
            page.get_by_label("Phạm vi").select_option("shot")
            button("Chuẩn bị lô thủ công").click()
            button("Nhận tệp tải về").click()
            page.get_by_text("Đã nhận", exact=False).last.wait_for()
            ledger = json.loads((root / "editing/production-requests.json").read_text())
            assert ledger["requests"][0]["status"] == "accepted"
            assert not errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)
        if api.lease:
            api.lease.release()
