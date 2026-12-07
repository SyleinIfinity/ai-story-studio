import argparse
import shutil
import socket
import subprocess
import threading
import time
import webbrowser

import uvicorn

from backend import api


def run():
    parser = argparse.ArgumentParser(description="AI Story Studio")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not api.dist.is_dir():
        parser.error("Hãy chạy npm --prefix frontend run build trước.")
    sock = socket.socket()
    sock.bind(("127.0.0.1", args.port))
    api.port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{api.port}/#launch={api.ticket}"
    if args.no_browser:
        print(
            "Mở ứng dụng bằng liên kết riêng sau (chỉ dùng một lần):\n" + url,
            flush=True,
        )
    else:

        def start():
            time.sleep(0.55)
            chromium = shutil.which("chromium") or shutil.which("google-chrome")
            if chromium:
                subprocess.Popen(
                    [chromium, "--app=" + url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                webbrowser.open(url)

        threading.Thread(target=start, daemon=True).start()
    try:
        uvicorn.Server(
            uvicorn.Config(api.app, host="127.0.0.1", port=api.port, access_log=False)
        ).run(sockets=[sock])
    finally:
        for j in list(api.tasks.active.values()):
            j.cancel()
        sock.close()


if __name__ == "__main__":
    run()
