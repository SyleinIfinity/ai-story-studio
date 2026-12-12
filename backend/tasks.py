import hashlib
import os
import signal
import subprocess
import threading
import time

from . import git_service, ux_errors
from .storage import StudioError, Waiting, atomic, encode, now, read_json, uid

active = {}
guard = threading.RLock()


class Cancelled(StudioError):
    pass


def _dirty_file_digest(w, path):
    file = w.path(path)
    if not file.is_file():
        return None
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Job:
    def __init__(self, w, kind, params):
        self.w = w
        self.stop = threading.Event()
        self.finished = threading.Event()
        self.used_cpu_fallback = False
        self.data = dict(
            id=uid(),
            kind=kind,
            params=params,
            status="pending",
            progress=0,
            message="Đang chờ",
            created=now(),
            events=[],
            result=None,
        )
        if git_service.is_repo(w.root):
            self.data["dirty_at_start"] = {
                path: _dirty_file_digest(w, path) for path in git_service.changed_production_paths(w.root)
            }
        self.proc = None
        self.path = w.path(".studio/tasks/" + self.data["id"] + ".json")
        self.last = 0
        self.save()

    def save(self):
        atomic(self.path, encode(self.data))

    def check(self):
        if self.stop.is_set():
            raise Cancelled("Đã hủy tác vụ.")

    def update(self, message, progress=None, event=False):
        self.check()
        self.data["message"] = message
        if progress is not None:
            self.data["progress"] = min(99, max(0, round(progress)))
        if event:
            self.data["events"] = (self.data["events"] + [message])[-100:]
        if event or time.monotonic() - self.last > 0.25:
            self.last = time.monotonic()
            self.save()

    def cancel(self):
        self.stop.set()
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass

    def process(
        self, args, cwd=None, stdin=None, line=None, env=None, limit=900, log=False
    ):
        self.check()
        p = subprocess.Popen(
            args,
            cwd=cwd,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            start_new_session=os.name == "posix",
        )
        self.proc = p
        timedout = threading.Event()

        def timeout():
            timedout.set()
            try:
                p.kill()
            except OSError:
                pass

        timer = threading.Timer(limit, timeout)
        timer.start()
        try:
            self.check()
            if stdin is not None:
                p.stdin.write(stdin)
                p.stdin.close()
            logfile = (
                self.w.path(".studio/logs/" + self.data["id"] + ".log") if log else None
            )
            if logfile:
                logfile.parent.mkdir(parents=True, exist_ok=True)
            for ln in p.stdout:
                self.check()
                if logfile:
                    with logfile.open("a", encoding="utf-8") as f:
                        f.write(ln)
                if line:
                    line(ln.rstrip())
            result = p.wait()
            self.check()
            if timedout.is_set():
                raise StudioError("Tác vụ vượt thời gian chờ. Hãy thử lại.")
            return result
        finally:
            timer.cancel()
            if p.poll() is None:
                p.kill()
            p.wait()
            self.proc = None

    def execute(self, fn):
        try:
            self.data["status"] = "running"
            self.save()
            result = fn(self)
            self.check()
            self.data.update(
                status="completed",
                progress=100,
                message="Hoàn thành · đã dùng CPU dự phòng"
                if self.used_cpu_fallback
                else "Hoàn thành",
                result=result,
            )
        except Waiting as e:
            self.data.update(status="waiting", message=str(e), **ux_errors.translate(str(e)))
        except Cancelled as e:
            self.data.update(status="cancelled", message=str(e))
        except Exception as e:
            msg = (
                str(e)
                if isinstance(e, StudioError)
                else (
                    "Thiếu công cụ cần thiết."
                    if isinstance(e, FileNotFoundError)
                    else "Không thể hoàn tất tác vụ. Kiểm tra cấu hình và dữ liệu đầu vào."
                )
            )
            self.data.update(status="failed", message=msg)
        finally:
            self.data["finished"] = now()
            try:
                self.save()
            finally:
                with guard:
                    active.pop(self.data["id"], None)
                    self.finished.set()


def start(w, kind, params, fn):
    with guard:
        if any(j.w.root == w.root for j in active.values()):
            raise StudioError("Hãy chờ hoặc hủy tác vụ đang chạy.")
        job = Job(w, kind, params)
        active[job.data["id"]] = job
        threading.Thread(target=job.execute, args=(fn,), daemon=True).start()
        return job.data["id"]


def history(w, recover=False):
    path = w.path(".studio/tasks")
    rows = []
    for file in path.glob("*.json"):
        d = read_json(w.path(str(file.relative_to(w.root))))
        if recover and d["status"] in ("running", "pending") and d["id"] not in active:
            with w.mutex, w.lock():
                git_service.preflight(w.root, allow_uninitialized=True)
                if git_service.is_repo(w.root):
                    w.load_unlocked()  # Replay any durable document journal first.
                    paths = git_service.changed_production_paths(w.root)
                    for path, original in d.get("dirty_at_start", {}).items():
                        if path in paths and _dirty_file_digest(w, path) == original:
                            paths.remove(path)
                    paths.difference_update(w.local("edit-session", {}).get("paths", []))
                    if paths:
                        w.checkpoint("qa", f"recovery: {d['kind']} {d['id']}", paths=sorted(paths))
            d.update(
                status="interrupted",
                message="Ứng dụng đã đóng trước khi tác vụ hoàn tất.",
            )
            atomic(file, encode(d))
        rows.append(d)
    return sorted(
        rows, key=lambda d: (d["created"], d.get("finished", "")), reverse=True
    )
