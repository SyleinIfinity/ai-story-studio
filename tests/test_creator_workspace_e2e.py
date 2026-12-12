"""Real end-to-end Creator Mode Playwright journey producing a real short Vietnamese movie."""

import hashlib
import json
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from backend import agents, api, storage


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_proposal_review(page, project_dir):
    """Delay one real diff and verify selection, failure, apply and persisted undo."""
    w = storage.Workspace(project_dir)
    p, c, rev = w.load()
    cid = p.chapters[0].id
    original = c.chapters[cid].manuscript
    for tid in ("proposal-b", "proposal-a"):
        w.set_local("tasks/" + tid, {
            "id": tid, "kind": "agent", "status": "completed", "progress": 100,
            "created": storage.now(), "message": "Hoàn thành", "events": [],
            "params": {"chapter_id": cid, "role": "story", "instruction": tid},
            "result": {"chapter_id": cid, "revision": rev,
                       "proposal": {"reply": "Sửa bản thảo", "manuscript": tid + " đã sửa."}},
        })
    page.evaluate("""() => {
      const original = window.fetch
      window.fetch = async (...args) => {
        const response = await original(...args)
        if (args[0].endsWith('/proposal-a/changes') && !window.delayedA) {
          await new Promise(resolve => { window.delayedA = resolve })
        }
        return response
      }
    }""")
    trigger = page.get_by_role("button", name="Trợ lý AI", exact=True)
    trigger.click()
    panel = page.get_by_label("Trợ lý sáng tác", exact=True)
    apply = panel.get_by_role("button", name="Áp dụng thay đổi")
    page.wait_for_function("() => typeof window.delayedA === 'function'")
    assert apply.is_disabled()
    panel.locator(".cr-chat-item").filter(has_text="proposal-b").get_by_role("button", name="Xem thay đổi").click()
    panel.locator(".cr-diff-new").get_by_text("proposal-b đã sửa.").wait_for()
    page.evaluate("() => window.delayedA()")
    assert apply.is_enabled()
    apply.click()
    panel.get_by_role("button", name="Hoàn tác").wait_for()
    assert w.load()[1].chapters[cid].manuscript == "proposal-b đã sửa."
    panel.get_by_role("button", name="Đóng trợ lý").click()
    trigger.click()
    # A was based on the old revision and now fails to preview.
    panel.locator(".cr-inline-alert.cr-alert-err").wait_for()
    assert apply.is_disabled()
    panel.get_by_role("button", name="Hoàn tác").click()
    page.get_by_text("Đã hoàn tác thay đổi vừa áp dụng.").wait_for()
    assert w.load()[1].chapters[cid].manuscript == original
    panel.get_by_role("button", name="Đóng trợ lý").click()


def test_creator_mode_idea_to_real_short_video_and_incremental_update(tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    chromium = shutil.which("chromium") or shutil.which("google-chrome")
    if not chromium or not api.dist.is_dir():
        pytest.skip("Build the frontend and install Chromium to run Creator E2E.")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg/FFprobe required for real short video E2E.")

    parent_dir = tmp_path / "PhimCuaToi"
    parent_dir.mkdir()
    for mod in (storage, agents):
        monkeypatch.setattr(mod, "DATA", tmp_path / "settings")
    monkeypatch.setattr(api, "workspace", None)
    monkeypatch.setattr(api, "lease", None)
    monkeypatch.setattr(api, "ticket", "creator-e2e-fixture")
    monkeypatch.setattr(api, "choose", lambda kind: str(parent_dir))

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
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.set_default_timeout(30000)
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))

            # 1. Default launch lands directly in Creator Mode (Home · Phim của tôi)
            t0 = time.monotonic()
            page.goto(f"http://127.0.0.1:{api.port}/#launch={api.ticket}")
            page.get_by_role("heading", name="Viết câu chuyện của bạn, biến thành phim.").wait_for()

            # Enter a real short 2-paragraph Vietnamese story (no JSON, no studios, no Terminal)
            story_text = (
                "Đêm mưa nhẹ rơi ngoài hiên nhà gỗ.\n\n"
                "Minh bật ngọn đèn dầu và mở trang nhật ký cũ."
            )
            page.get_by_label("Nội dung câu chuyện hoặc ý tưởng").fill(story_text)
            page.get_by_label("Tên phim (tùy chọn)").fill("Đêm mưa hiên gỗ")
            page.get_by_role("button", name="Tạo phim từ ý tưởng này").click()

            # 2. Lands directly inside Unified Movie Workspace with structured scenes
            page.locator(".cr-workspace-shell").wait_for(timeout=15000)
            page.get_by_role("heading", name="Đêm mưa hiên gỗ").wait_for()
            assert page.locator(".cr-scene-item").count() >= 2

            # Verify zero developer jargon leaked into Creator Workspace
            body_text = page.locator("body").inner_text()
            for banned in ("UTF-8", "Git:", "FFmpeg", "CUDA", "FP32", "mouth_anchor", "JSON"):
                assert banned not in body_text, f"Technical jargon leaked: {banned}"

            # Compact drawer: keyboard entry/return, hidden-stage inertness and draft retention.
            page.set_viewport_size({"width": 1024, "height": 768})
            trigger = page.get_by_role("button", name="Chỉnh giọng").first
            trigger.focus()
            page.keyboard.press("Enter")
            panel = page.get_by_label("Chỉnh câu thoại", exact=True)
            panel.wait_for()
            assert panel.evaluate("el => el.contains(document.activeElement)")
            assert page.locator(".cr-stage-column").evaluate("el => el.inert")
            assert panel.get_by_label("Người nói", exact=True).input_value() == "narrator"
            panel.get_by_label("Người nói", exact=True).select_option(label="Người kể")
            assert panel.get_by_label("Người nói", exact=True).input_value() == "narrator"
            original_text = panel.get_by_label("Lời đọc", exact=True).input_value()
            panel.get_by_label("Lời đọc", exact=True).fill("Chỉnh sửa chưa lưu.")
            panel.get_by_label("Khoảng nghỉ sau câu (ms)").fill("460")
            page.keyboard.press("Escape")
            panel.wait_for(state="detached")
            assert trigger.evaluate("el => el === document.activeElement")
            assert not page.locator(".cr-stage-column").evaluate("el => el.inert")
            page.keyboard.press("Enter")
            assert panel.get_by_label("Lời đọc", exact=True).input_value() == "Chỉnh sửa chưa lưu."
            assert panel.get_by_label("Khoảng nghỉ sau câu (ms)").input_value() == "460"
            panel.get_by_label("Lời đọc", exact=True).fill(original_text)
            panel.get_by_role("button", name="Lưu câu này").click()
            page.get_by_text("Đã lưu câu thoại.", exact=True).wait_for()
            page.keyboard.press("Escape")
            panel.wait_for(state="detached")
            assistant_trigger = page.get_by_role("button", name="Trợ lý AI", exact=True)
            assistant_trigger.focus()
            page.keyboard.press("Enter")
            assistant = page.get_by_label("Trợ lý sáng tác", exact=True)
            assistant.wait_for()
            assert assistant.evaluate("el => el.contains(document.activeElement)")
            page.keyboard.press("Escape")
            assistant.wait_for(state="detached")
            assert assistant_trigger.evaluate("el => el === document.activeElement")
            page.set_viewport_size({"width": 1366, "height": 768})

            # 3. Single primary action: "Hoàn thiện tự động" -> real local TTS + Whisper + FFmpeg + Kdenlive
            page.get_by_role("button", name="Hoàn thiện tự động").click()
            page.locator("video.cr-video-player").wait_for(timeout=180000)
            page.locator("video.cr-video-player").evaluate(
                "v => v.readyState >= 1 ? true : new Promise(r => v.addEventListener('loadedmetadata', () => r(true), {once:true}))"
            )
            first_duration = page.locator("video.cr-video-player").evaluate("v => v.duration")
            first_playable_sec = time.monotonic() - t0
            assert first_duration > 1.0, f"Expected real playable video > 1s, got {first_duration}"

            # Verify real 4-file output bundle on disk inside newly created subfolder
            project_dir = parent_dir / "Đêm mưa hiên gỗ"
            assert (project_dir / ".git").is_dir()
            manifest_path = project_dir / "output/bundle-manifest.json"
            assert manifest_path.is_file()
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for key in ("wav", "srt", "mp4", "kdenlive"):
                rel = manifest["deliverables"][key]["path"]
                assert (project_dir / rel).is_file(), f"Missing deliverable {key}: {rel}"
                assert (project_dir / rel).stat().st_size > 0

            # Capture unchanged scene 2 voice hash BEFORE editing scene 1 line 1
            _, content_before, _ = storage.Workspace(project_dir).load()
            audio_assets_before = [
                a for a in content_before.assets
                if a.kind == "audio" and a.line_id
            ]
            assert len(audio_assets_before) >= 2
            scene2_audio = audio_assets_before[-1]
            scene2_audio_path = project_dir / scene2_audio.path
            scene2_audio_hash_before = _sha256(scene2_audio_path)

            # Placeholder artwork only qualifies for a playable draft.
            assert manifest["draft_placeholders"]
            page.get_by_text("Bản nháp có hình tạm", exact=True).wait_for()
            assert not page.get_by_role("button", name="Duyệt bản phim").count()

            # 4. Edit 1 line inline -> verify dual-truth state (still playable + "Cập nhật phần đã sửa")
            page.locator(".cr-line-text-btn").first.click()
            page.get_by_label("Sửa nội dung câu thoại").fill("Gió đêm khẽ lay tấm rèm bên hiên gỗ.")
            page.get_by_role("button", name="Lưu câu").click()
            page.get_by_text("Bản đang sửa đã thay đổi").wait_for(timeout=10000)
            # Previous movie stays playable while draft is updated!
            assert page.locator("video.cr-video-player").count() == 1

            # 5. Click 1-click "Cập nhật phần đã sửa" -> updates only edited line, preserves scene 2 voice!
            page.locator(".cr-topbar").get_by_role("button", name="Cập nhật phần đã sửa").click()
            page.get_by_role("button", name="Nghe và chọn bản thu").click(timeout=180000)
            inspector = page.get_by_label("Chỉnh câu thoại", exact=True)
            assert inspector.locator("audio").count() == 2
            inspector.get_by_role("button", name="Dùng bản này").click()
            inspector.get_by_role("button", name="Dùng bản này").wait_for(state="detached")
            inspector.get_by_role("button", name="Đóng bảng chi tiết").click()
            page.get_by_role("button", name="Tiếp tục", exact=True).click()
            page.get_by_text("Bản nháp có hình tạm", exact=True).wait_for(timeout=180000)
            updated_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            assert updated_manifest["run_id"] != manifest["run_id"] and updated_manifest["draft_placeholders"]

            assert _sha256(scene2_audio_path) == scene2_audio_hash_before, (
                "Unchanged scene 2 voice WAV was unexpectedly modified!"
            )

            # 6. Open Friendly Version History ("Bản lưu") and verify plain-Vietnamese entries
            page.get_by_role("button", name="Lịch sử bản lưu").click()
            page.locator(".cr-version-row").first.wait_for(timeout=10000)
            assert page.locator(".cr-version-row").count() >= 2
            page.keyboard.press("Escape")

            # 7. Round-trip to Expert Mode ("Công cụ nâng cao") and back to Creator Mode
            page.get_by_role("button", name="Công cụ nâng cao").click()
            page.get_by_role("button", name="Quay lại Xưởng phim").wait_for(timeout=10000)
            page.get_by_role("button", name="Quay lại Xưởng phim").click()
            page.locator(".cr-workspace-shell").wait_for(timeout=10000)

            verify_proposal_review(page, project_dir)
            assert not errors, f"Uncaught page errors: {errors}"
            print(
                f"CREATOR_E2E_OK: duration={first_duration:.2f}s, "
                f"time_to_first_playable={first_playable_sec:.1f}s, "
                f"unchanged_voice_preserved=True"
            )
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=8)
        if api.lease:
            api.lease.release()
