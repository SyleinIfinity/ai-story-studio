import asyncio
import os
import secrets
import shutil
import subprocess
import zipfile
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Literal
from urllib.parse import unquote

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from filelock import FileLock, Timeout
from pydantic import Field, ValidationError

from . import compute, captions, flow, agents, freshness, git_service, kdenlive, lifecycle, lipsync, media, naming, story, tasks, timeline
from .models import (
    Category,
    Chapter,
    ChapterRef,
    Content,
    Id,
    Metadata,
    Model,
    Project,
    Proposal,
    Provider,
    Role,
    VoiceDirection,
    uid,
)
from .storage import (
    Waiting,
    MEDIA_EXT,
    APP,
    Conflict,
    StudioError,
    Workspace,
    atomic,
    encode,
    patch_prefs,
    prefs,
    read_json,
    remember,
    safe,
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
ticket = secrets.token_urlsafe(32)
cookie = secrets.token_urlsafe(32)
window_key = secrets.token_urlsafe(32)
workspace = None
lease = None
gate = RLock()
workspace_requests = asyncio.Lock()
grants = {}
port = 8765


def fail(msg, status=400):
    return JSONResponse({"error": msg}, status_code=status)


@app.middleware("http")
async def boundary(req, call_next):
    host = req.headers.get("host", "")
    if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
        return fail("Địa chỉ máy chủ không hợp lệ.", 403)
    if req.url.path.startswith("/api/"):
        origin = req.headers.get("origin")
        if (origin and origin != "http://" + host) or req.headers.get(
            "sec-fetch-site"
        ) == "cross-site":
            return fail("Yêu cầu bên ngoài bị từ chối.", 403)
        if req.url.path != "/api/connect" and not secrets.compare_digest(
            req.cookies.get("studio", ""), cookie
        ):
            return fail("Hãy mở ứng dụng bằng trình khởi chạy tại máy.", 401)
        if (
            req.url.path != "/api/connect"
            and not req.url.path.startswith("/api/work/media/")
            and not secrets.compare_digest(
                req.headers.get("x-studio-window", ""), window_key
            )
        ):
            return fail("Hãy mở lại cửa sổ từ trình khởi chạy.", 403)
        if req.method != "GET" and req.headers.get("x-studio") != "1":
            return fail("Yêu cầu không hợp lệ.", 403)

    async def dispatch():
        if (
            req.url.path.startswith("/api/work/")
            and not req.url.path.startswith("/api/work/media/")
            and workspace
            and unquote(req.headers.get("x-workspace", "")) != str(workspace.root)
        ):
            return fail("Dự án đang mở đã thay đổi. Hãy tải lại.", 409)
        return await call_next(req)

    if req.url.path in (
        "/api/create",
        "/api/open",
        "/api/repair",
    ) or req.url.path.startswith("/api/work/"):
        async with workspace_requests:
            res = await dispatch()
    else:
        res = await dispatch()
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    if req.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(StudioError)
def known(req, e):
    return fail(str(e), 409 if isinstance(e, Conflict) else 400)


@app.exception_handler(RequestValidationError)
@app.exception_handler(ValidationError)
def invalid(req, e):
    return fail(
        "Dữ liệu không đúng cấu trúc. Kiểm tra trường "
        + ".".join(map(str, e.errors()[0].get("loc", [])))
        + ".",
        422,
    )


@app.exception_handler(ValueError)
def invalid_file(req, e):
    return fail("Dữ liệu hoặc tệp JSON không hợp lệ.")


@app.exception_handler(OSError)
def io_error(req, e):
    return fail(
        "Không thể đọc hoặc ghi tệp. Kiểm tra đường dẫn, dung lượng và quyền truy cập."
    )


@app.exception_handler(Timeout)
def locked(req, e):
    return fail("Dự án đang được sử dụng. Hãy đóng cửa sổ khác rồi thử lại.", 409)


@app.exception_handler(Exception)
def unknown(req, e):
    return fail(
        "Có lỗi khi thực hiện thao tác. Vui lòng kiểm tra dữ liệu và thử lại.", 500
    )


class Connect(Model):
    key: str


@app.post("/api/connect")
def connect(body: Connect):
    global ticket
    if not ticket or not secrets.compare_digest(body.key, ticket):
        return fail("Liên kết khởi chạy đã hết hạn.", 403)
    ticket = ""
    res = JSONResponse({"ok": True, "window_key": window_key})
    res.set_cookie("studio", cookie, httponly=True, samesite="strict")
    return res


def work():
    if workspace is None:
        raise StudioError("Hãy mở một dự án trước.")
    return workspace


def snapshot(w):
    p, c, r = w.load()
    state = w.local("status", {})
    deps = freshness.build_fingerprints(c, root=w.root)
    archived = media.obsolete(c)
    asset_states = freshness.evaluate_assets(w, c)
    bundle_st = timeline.output_bundle_status(w, c, asset_states=asset_states)
    active_cid = state.get("chapter_id") if state.get("chapter_id") in c.chapters else p.chapters[0].id
    return dict(
        project=p,
        content=c,
        revision=r,
        path=str(w.root),
        state=state,
        sessions=w.local("agent-sessions", {}),
        outdated=[
            a.id for a in c.assets if a.id not in archived and media.stale(a, deps)
        ],
        missing=[a.id for a in c.assets if a.id not in archived and not w.asset_path(a).is_file()],
        git=git_service.status(w.root),
        output_bundle=bundle_st,
        freshness=freshness.regeneration_plan(
            w,
            c,
            active_cid,
            bundle_st,
            asset_states=asset_states,
        ),
    )


def activate(w):
    global workspace, lease
    with gate:
        if workspace and workspace.root == w.root:
            return snapshot(workspace)
        if workspace and any(j.w.root == workspace.root for j in tasks.active.values()):
            raise StudioError("Hãy chờ hoặc hủy tác vụ trước khi đổi dự án.")
        git_service.preflight(w.root, allow_uninitialized=True)
        w.load()
        new = FileLock(w.path(".studio/open.lock"), thread_local=False)
        new.acquire(timeout=0)
        try:
            if workspace:
                _flush_edits(workspace, "workspace switch")
            tasks.history(w, recover=True)
            data = snapshot(w)
            remember(w.root, data["project"])
        except BaseException:
            new.release()
            raise
        if lease:
            lease.release()
        workspace = w
        lease = new
        return data


@app.get("/api/home")
def home():
    settings = prefs()
    if settings.get("provider") == "gemini":
        settings["provider"] = "agy"
        settings["model"] = ""
    whisper_error = ""
    try:
        whisper_path = captions.whisper_model()
        whisper_ready = bool(whisper_path)
    except Waiting as exc:
        whisper_path, whisper_ready, whisper_error = None, False, str(exc)
    return dict(
        recent=settings.get("recent", []),
        settings={
            k: settings.get(k, v)
            for k, v in {
                **compute.DEFAULTS,
                "autosave": True,
                "provider": "codex",
                "model": "",
            }.items()
        },
        agents={k: agents.inspect_agent(k) for k in ("codex", "agy", "mock")},
        ffmpeg=bool(shutil.which("ffmpeg")),
        ffprobe=bool(shutil.which("ffprobe")),
        git=bool(shutil.which("git")),
        kdenlive=kdenlive.inspect_environment(),
        media_policy={
            **media.capabilities(),
            "whisper": whisper_ready,
            "whisper_error": whisper_error,
            "whisper_compute": compute.verified(
                "whisper", Path(whisper_path) / "model.bin"
            )
            if whisper_path
            else None,
        },
        open=snapshot(workspace) if workspace else None,
    )


class Options(Model):
    vieneu_device: Literal["auto", "cpu", "cuda"] = "auto"
    whisper_device: Literal["auto", "cpu", "cuda"] = "auto"
    whisper_precision: Literal["auto", "float32", "float16", "int8_float16"] = "auto"
    gpu_fallback: bool = False
    autosave: bool = True
    provider: Provider = "codex"
    model: str = Field("", max_length=100)


@app.post("/api/settings")
def settings(body: Options):
    patch_prefs(**body.model_dump(exclude_unset=True))
    return {"ok": True}


def choose(kind):
    initial = prefs().get("workspace_parent") if kind == "folder" else None
    if not (isinstance(initial, str) and Path(initial).is_absolute() and Path(initial).is_dir()):
        initial = None
    title = {
        "folder": "Chọn thư mục dự án",
        "media": "Chọn tệp đa phương tiện",
        "manuscript": "Chọn bản thảo",
    }[kind]
    if os.name == "posix" and shutil.which("zenity"):
        args = ["zenity", "--file-selection", "--title", title]
        if kind == "folder":
            args.append("--directory")
            if initial:
                args.extend(["--filename", os.path.join(initial, "")])
        proc = subprocess.run(args, capture_output=True, text=True)
        if proc.returncode == 1:
            return ""
        if proc.returncode:
            raise StudioError("Không thể mở hộp thoại chọn tệp của hệ điều hành.")
        return proc.stdout.rstrip("\n")
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        try:
            return (
                filedialog.askdirectory
                if kind == "folder"
                else filedialog.askopenfilename
            )(parent=root, title=title, **({"initialdir": initial} if initial else {}))
        finally:
            root.destroy()
    except Exception:
        raise StudioError("Hãy cài Zenity hoặc Tk để sử dụng hộp thoại hệ điều hành.")


class Pick(Model):
    kind: Literal["folder", "media", "manuscript"]


@app.post("/api/pick")
def picker(req: Pick):
    path = choose(req.kind)
    if not path:
        return {}
    key = uid()
    grants[key] = (req.kind, Path(path).resolve())
    return dict(grant=key, path=path)


def granted(key, kind):
    value = grants.get(key)
    if not value or value[0] != kind:
        raise StudioError("Hãy chọn lại bằng hộp thoại của hệ điều hành.")
    return value[1]


class Create(Model):
    grant: str
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["OneShot", "Series"] = "OneShot"
    language: str = "Tiếng Việt"
    metadata: Metadata = Field(default_factory=Metadata)
    sample: bool = False
    subfolder: bool = False


@app.post("/api/create")
def create(req: Create):
    if tasks.active:
        raise StudioError("Hãy chờ hoặc hủy tác vụ trước khi tạo dự án.")
    dest = granted(req.grant, "folder")
    if req.subfolder:
        name = req.title.strip()
        if not name or name in (".", "..") or any(ch in name for ch in '/\\:*?"<>|'):
            raise StudioError("Tên thư mục con không hợp lệ.")
        dest = safe(dest, name)
        Workspace(dest)
        dest.mkdir()
    w = Workspace(dest)
    w.create(req.title, req.kind, req.language, req.metadata)
    if req.sample:
        story.seed(w, req.kind)
    return activate(w)


class Open(Model):
    grant: str = ""
    recent: str = ""


@app.post("/api/open")
def open_project(req: Open):
    if req.grant:
        root = granted(req.grant, "folder")
    elif req.recent in [r["path"] for r in prefs().get("recent", [])]:
        root = Path(req.recent)
    else:
        raise StudioError("Hãy chọn thư mục dự án.")
    w = Workspace(root)
    try:
        return activate(w)
    except (ValidationError, ValueError, OSError, KeyError, TypeError):
        if not w.path(".studio/versions").is_dir():
            raise
        versions = w.versions()
        if not versions:
            raise
        key = uid()
        grants[key] = ("repair", w.root)
        return JSONResponse(
            {
                "repair": key,
                "versions": versions,
                "error": "Dữ liệu dự án bị lỗi. Chọn phiên bản đã lưu để phục hồi.",
            },
            status_code=422,
        )


@app.post("/api/work/close")
def close():
    global workspace, lease
    with gate:
        if tasks.active:
            raise StudioError("Hãy chờ hoặc hủy tác vụ trước khi đóng.")
        if workspace:
            _flush_edits(workspace, "close")
        if lease:
            lease.release()
        workspace = None
        lease = None
    return {"ok": True}


@app.get("/api/work/read")
def read():
    return snapshot(work())


@app.get("/api/work/revision")
def revision():
    return {"revision": work().load()[2]}


class Save(Model):
    revision: str
    project: Project
    content: Content


@app.post("/api/work/validate")
def validate_content(body: Content):
    return {"ok": True}


@app.post("/api/work/save")
def save(req: Save):
    w = work()

    def update(p, c):
        if (
            p.id != req.project.id
            or p.kind != req.project.kind
            or [r.id for r in p.chapters] != [r.id for r in req.project.chapters]
            or set(req.content.chapters) != set(c.chapters)
        ):
            raise StudioError("Cấu trúc dự án không hợp lệ.")
        if c.assets != req.content.assets or c.production != req.content.production:
            raise StudioError("Hãy dùng chức năng nhập hoặc thay tài nguyên.")
        p.title = req.project.title
        p.language = req.project.language
        p.chapters = req.project.chapters
        for key in Content.model_fields:
            if key not in ("assets", "production"):
                setattr(c, key, getattr(req.content, key))

    with w.mutex:
        git_service.preflight(w.root, allow_uninitialized=True)
        with w.lock():
            w.mutate(update, req.revision, manual_edit=git_service.is_repo(w.root))
            session = w.local("edit-session", {})
            if session and git_service.edit_session_due(session):
                git_service.flush_edit_session(w.root, "autosave")
    return snapshot(w)


def _flush_edits(w, reason):
    with w.mutex, w.lock():
        return git_service.flush_edit_session(w.root, reason)


@app.post("/api/work/git/flush")
def flush_edits():
    w = work()
    res = _flush_edits(w, "idle")
    return {**res, "result": res, "overview": _git_overview_data(w)}


class View(Model):
    chapter_id: Id
    module: Literal["story", "audio", "visual"]
    tab: str = ""
    segment_id: str = ""


@app.post("/api/work/view")
def view(req: View):
    w = work()
    if w.local("status", {}).get("module", "story") != req.module:
        _flush_edits(w, "module switch")
    w.set_local("status", req.model_dump())
    return {"ok": True}


class ChapterRequest(Model):
    chapter_id: Id
    revision: str
    mode: Literal["story", "time", "hybrid"] = "story"
    seconds: int = Field(25, ge=2, le=600)
    title: str = "Chương mới"


@app.post("/api/work/chapter/{action}")
def chapter(
    action: Literal["add", "segment", "build", "audio-build", "otio", "kdenlive", "quality"],
    req: ChapterRequest,
):
    w = work()

    def update(p, c):
        if req.chapter_id not in c.chapters:
            raise StudioError("Không tìm thấy chương.")
        if action == "add":
            if p.kind != "Series":
                raise StudioError("Chỉ dự án dài tập mới có nhiều chương.")
            ref = ChapterRef(title=req.title)
            p.chapters.append(ref)
            c.chapters[ref.id] = Chapter()
        elif action == "segment":
            story.segment_text(c.chapters[req.chapter_id], req.mode, req.seconds)
        else:
            timeline.build(p, c, req.chapter_id, action == "audio-build")

    if action == "quality":
        content = w.load()[1]
        return {
            "warnings": timeline.issues(w, content, req.chapter_id),
            "blockers": timeline.blockers(w, content, req.chapter_id),
        }
    if action == "otio":
        return timeline.export_otio(w, w.load()[1], req.chapter_id)
    if action == "kdenlive":
        proj, cont, _ = w.load()
        res = timeline.export_kdenlive(w, proj, cont, req.chapter_id)
        w.checkpoint("editing", f"xuat du an kdenlive {res['path']}")
        return res
    w.mutate(update, req.revision)
    if action == "add":
        w.checkpoint("story", f"them chuong {req.title}")
    elif action == "segment":
        w.checkpoint("story", "chia phan doan ban thao")
    elif action == "build":
        w.checkpoint("editing", "cap nhat timeline va storyboard")
    elif action == "audio-build":
        w.checkpoint("audio", "cap nhat ranh am thanh va phu de")
    return snapshot(w)


class LibraryChoice(Model):
    grant: str


@app.post("/api/work/library")
def set_library(req: LibraryChoice):
    directory = granted(req.grant, "folder")
    if not directory.is_dir():
        raise StudioError("Thư viện phải là một thư mục.")
    patch_prefs(library=str(directory))
    return library_catalog()


@app.get("/api/work/library")
def library_catalog():
    value = prefs().get("library")
    if not value or not Path(value).is_dir():
        return {"files": []}
    root = Path(value)
    files = []
    for directory, dirs, names in os.walk(root):
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith(".") and not (Path(directory) / d).is_symlink()
        ]
        for name in names:
            path = Path(directory) / name
            if (
                not path.is_symlink()
                and path.suffix.lower() in MEDIA_EXT
                and path.is_file()
            ):
                files.append(path.relative_to(root).as_posix())
                if len(files) >= 2000:
                    return {"files": sorted(files)}
    return {"files": sorted(files)}


class Import(Model):
    grant: str = ""
    library_file: str = ""
    chapter_id: Id
    revision: str
    category: Category = "illustrations"
    line_id: str = ""
    segment_id: str = ""
    replace: str = ""
    license: str = ""


@app.post("/api/work/import/{kind}")
def import_file(kind: Literal["media", "manuscript"], req: Import):
    w = work()
    if req.library_file:
        directory = prefs().get("library")
        if (
            kind != "media"
            or not directory
            or req.library_file not in library_catalog()["files"]
        ):
            raise StudioError("Tệp không thuộc thư viện đã chọn.")
        file = safe(Path(directory), req.library_file)
    else:
        file = granted(req.grant, kind)

    def update(p, c):
        ch = c.chapters[req.chapter_id]
        if kind == "manuscript":
            if (
                file.suffix.lower() not in (".txt", ".md")
                or file.stat().st_size > 16_000_000
            ):
                raise StudioError("Hãy chọn bản thảo .md hoặc .txt dưới 16 MB.")
            ch.manuscript = file.read_text("utf-8-sig")
            return
        a = media.register(
            w,
            file,
            req.category,
            file.name,
            "import",
            req.license,
            existing=c.assets,
            parameters={"original_name": file.name},
            project_title=p.title,
            chapter_id=req.chapter_id,
            segment_id=req.segment_id,
            line_id=req.line_id,
        )
        current = media.dependencies(c)
        if req.line_id:
            line = next(
                (l for s in ch.segments for l in s.lines if l.id == req.line_id), None
            )
            if not line:
                raise StudioError("Không tìm thấy lời đọc đã chọn.")
            key = f"line:{req.chapter_id}:{line.id}"
            a.deps = {key: current[key]}
        c.assets.append(a)
        if req.replace:
            old = next((item for item in c.assets if item.id == req.replace), None)
            if old is None:
                raise StudioError("Không tìm thấy tài nguyên bị thay thế.")
            lifecycle.replace_references(c, old, a)
            a.parameters["lifecycle_status"] = "approved"

    w.mutate(update, req.revision)
    cat = (
        "story"
        if kind == "manuscript"
        else (
            "audio"
            if req.category
            in ("narration", "dialogue", "ambience", "sound-effects", "music", "mixes")
            else "visual"
        )
    )
    w.checkpoint(cat, f"nhap {file.name}")
    return snapshot(w)


class PromoteCandidate(Model):
    supersedes: Id | None = None
    remove_superseded: bool = False


class RejectCandidate(Model):
    reason: str = Field(min_length=1, max_length=1000)


@app.post("/api/work/assets/{candidate_id}/promote")
def promote_asset(candidate_id: Id, req: PromoteCandidate):
    w = work()
    with _git_mutation(w):
        result = lifecycle.promote_candidate(w, candidate_id, req.supersedes,
                                             remove_superseded=req.remove_superseded)
        return {"result": result, "workspace": snapshot(w)}


@app.post("/api/work/assets/{candidate_id}/reject")
def reject_asset(candidate_id: Id, req: RejectCandidate):
    w = work()
    with _git_mutation(w):
        result = lifecycle.reject_candidate(w, candidate_id, req.reason)
        return {"result": result, "workspace": snapshot(w)}


class FlowLimits(Model):
    revision: str
    limits: flow.Limits
    manual_balance: int | None = Field(None, ge=0, le=1000000)


@app.post("/api/work/flow/limits")
def flow_limits(body: FlowLimits):
    w = work()

    def change(p, c):
        if body.limits.credits < flow.spent(c.production.requests):
            raise StudioError("Hạn mức thấp hơn số tín dụng đã ghi nhận hoặc dự trù.")
        c.production.limits = body.limits.model_dump()
        if "manual_balance" in body.model_fields_set:
            c.production.manual_balance = body.manual_balance
            c.production.balance_baseline = flow.spent(
                [r for r in c.production.requests if r["status"] != "pending"]
            )

    w.mutate(change, body.revision)
    return snapshot(w)


@app.post("/api/work/flow/quote")
def flow_quote(body: flow.Batch):
    w = work()
    _, c, rev = w.load()
    if rev != body.revision:
        raise Conflict("Dự án đã thay đổi. Hãy tải lại trước khi lập dự toán.")
    return flow.prepare(w, c, body, quote=True)


@app.post("/api/work/flow/batch")
def flow_batch(body: flow.Batch):
    w = work()
    w.mutate(lambda p, c: flow.prepare(w, c, body), body.revision)
    return snapshot(w)


class FlowResult(Model):
    revision: str
    grant: str = ""
    rejected: bool = False
    actual: int | None = Field(None, ge=0, le=100000)
    license: str = ""


@app.post("/api/work/flow/result/{ident}")
def flow_result(ident: Id, body: FlowResult):
    w = work()
    if bool(body.grant) == body.rejected:
        raise StudioError("Chọn tệp để nhận hoặc đánh dấu từ chối.")
    file = granted(body.grant, "media") if body.grant else None
    w.mutate(
        lambda p, c: flow.settle(w, c, ident, body.actual, file, body.license),
        body.revision,
    )
    return snapshot(w)


@app.get("/api/work/media/{pid}/{aid}")
def media_file(pid: Id, aid: Id):
    w = work()
    p, c, _ = w.load()
    if p.id != pid:
        raise StudioError("Dự án đã thay đổi.")
    a = next((a for a in c.assets if a.id == aid), None)
    if not a or not w.asset_path(a).is_file():
        raise StudioError("Không tìm thấy tài nguyên.")
    return FileResponse(w.asset_path(a))


class Auth(Model):
    confirmed: bool = False


@app.post("/api/agent/{provider}/{action}")
def agent(
    provider: Provider,
    action: Literal["login", "logout", "check", "disconnect"],
    req: Auth,
):
    return agents.auth_action(provider, action, req.confirmed)


@app.get("/api/models/{provider}")
def models(provider: Provider):
    return agents.model_catalog(provider)


@app.post("/api/capabilities")
def caps():
    return media.capabilities()


@app.get("/api/voice-direction/capabilities")
def voice_direction_caps():
    from . import voice_direction

    return voice_direction.provider_capabilities()


@app.get("/api/skills")
def project_skills():
    from . import skills

    return {"skills": skills.catalog()}


class SessionRequest(Model):
    role: Role
    provider: Provider
    model: str = ""
    reset: bool = False


@app.post("/api/work/session")
def session(req: SessionRequest):
    return agents.session(work(), req.role, req.provider, req.model, req.reset)


class TaskRequest(Model):
    kind: Literal["agent", "media", "render", "voice-preview", "align"]
    chapter_id: Id
    chapter_ids: list[Id] = []
    segment_id: str = ""
    line_id: str = ""
    stage: str = ""
    shot_id: str = ""
    provider: Literal[
        "codex", "agy", "mock", "local", "google", "piper", "free-tts", "vieneu"
    ] = "codex"
    role: Role = "story"
    model: str = Field("", max_length=120)
    instruction: str = Field("", max_length=10000)
    selection: str = Field("", max_length=12000)
    shot_filter: Literal["needed", "missing", "outdated"] = "needed"
    media: Literal["image", "tts"] = "tts"
    category: Category = "illustrations"
    profile_id: str = ""
    reference_ids: list[Id] = []
    prompt: str = Field("", max_length=10000)
    direction: VoiceDirection | None = None
    takes: int = Field(1, ge=1, le=5)
    retry_of: str = ""
    approved: bool = False
    force: bool = False
    candidate_only: bool = False
    auto_promote: bool = False
    preview: bool = False
    mix: bool = False
    auto_branch: bool | None = None
    force_replace_external: bool = False


@app.post("/api/work/task")
def task(req: TaskRequest):
    w = work()
    git_service.preflight(w.root, allow_uninitialized=True, active_jobs=_has_active_jobs(w))
    p, c, _ = w.load()
    if req.chapter_id not in c.chapters or any(
        i not in c.chapters for i in req.chapter_ids
    ):
        raise StudioError("Chương không tồn tại.")
    if req.kind == "media" and req.provider == "google":
        raise StudioError("Đã khóa API Google vì chưa xác minh được gói miễn phí.")
    if (
        req.kind in ("media", "agent")
        and req.provider == "mock"
        and prefs().get("provider") != "mock"
    ):
        raise StudioError("Hãy chọn Agent mô phỏng kiểm thử để dùng chế độ trình diễn.")
    if req.kind == "agent" and req.provider not in ("codex", "agy", "mock"):
        raise StudioError("Agent không hợp lệ.")
    if req.retry_of:
        rows = tasks.history(w)
        prev = next((r for r in rows if r["id"] == req.retry_of), None)
        if not prev or prev["status"] not in (
            "failed",
            "waiting",
            "interrupted",
            "cancelled",
            "outdated",
        ):
            raise StudioError("Không thể thử lại tác vụ này.")
        root = prev["params"].get("retry_of") or prev["id"]
        if sum(r["params"].get("retry_of") == root for r in rows) >= 3:
            raise StudioError("Đã thử lại ba lần. Hãy kiểm tra cấu hình.")
        req.retry_of = root
    params = req.model_dump()
    fn = {
        "align": captions.align,
        "agent": agents.execute,
        "media": media.generate,
        "render": timeline.render,
        "voice-preview": media.voice_sample,
    }[req.kind]

    def execute(job):
        if req.kind == "agent" and req.provider == "codex":
            from . import native

            native.check_quota(native.subscription_limits())
        return fn(job, params)

    with _git_mutation(w, allow_uninitialized=True):
        git_service.flush_edit_session(w.root, "task")
        auto_branch = req.auto_branch
        if auto_branch is None:
            auto_branch = req.provider != "mock" and (
                req.kind == "agent" or
                (req.kind == "media" and media.is_batch(p, c, params))
            )
        if auto_branch and git_service.is_repo(w.root):
            kind = req.role if req.kind == "agent" else "video"
            if req.kind in ("align", "voice-preview") or (req.kind == "media" and req.media == "tts"):
                kind = "audio"
            if kind in ("visual", "quality"):
                kind = "video"
            topic = req.media if req.kind == "media" else req.kind
            chapter = next(ref for ref in p.chapters if ref.id == req.chapter_id)
            git_service.ensure_working_branch(w.root, kind, f"{topic}-{chapter.title}")
        return {"id": tasks.start(w, req.kind, params, execute)}


@app.get("/api/work/tasks")
def task_history():
    w = work()
    rows = tasks.history(w)
    if not rows:
        return rows
    _, content, _ = w.load()
    deps = freshness.build_fingerprints(content, root=w.root)
    stale_ids = {
        a.id
        for a in content.assets
        if media.stale(a, deps) or not w.asset_path(a).is_file()
    }
    for row in rows:
        if row["kind"] not in ("render", "media") or row["status"] not in (
            "completed",
            "outdated",
        ):
            continue
        result = row.get("result") or {}
        products = result.get("assets") or [result.get("asset_id")]
        status = "outdated" if stale_ids.intersection(products) else "completed"
        if status != row["status"]:
            row["status"] = status
            row["message"] = (
                "Dữ liệu nguồn đã thay đổi." if status == "outdated" else "Hoàn thành"
            )
            atomic(w.path(".studio/tasks/" + row["id"] + ".json"), encode(row))
    return rows


@app.post("/api/work/task/{tid}/cancel")
def cancel(tid: Id):
    job = tasks.active.get(tid)
    if job and job.w.root == work().root:
        job.cancel()
    return {"ok": True}


@app.get("/api/work/task/{tid}/log")
def logs(tid: Id):
    p = work().path(f".studio/logs/{tid}.log")
    return {"log": p.read_text(errors="replace")[-16000:] if p.exists() else ""}


class Accept(Model):
    revision: str
    proposal: Proposal


@app.post("/api/work/task/{tid}/accept")
def accept(tid: Id, req: Accept):
    w = work()
    task_path = w.path(f".studio/tasks/{tid}.json")
    row = read_json(task_path)
    result = row.get("result")
    if row.get("review"):
        raise Conflict("Đề xuất đã được xử lý.")
    if not result or "proposal" not in result:
        raise StudioError("Chưa có đề xuất để áp dụng.")
    if result["revision"] != req.revision:
        raise Conflict("Dự án đã thay đổi từ khi tạo đề xuất. Hãy tạo lại đề xuất.")
    cid = result["chapter_id"]
    value = req.proposal.model_copy(deep=True)

    def apply(p, c):
        selected = result.get("selection")
        if selected and value.manuscript is not None:
            old = c.chapters[cid].manuscript
            if old.count(selected) != 1:
                raise Conflict(
                    "Đoạn được chọn không còn duy nhất. Hãy sửa trực tiếp trong bản thảo."
                )
            value.manuscript = old.replace(selected, value.manuscript, 1)
        target = row["params"].get("segment_id")
        if target and value.segments is not None:
            if len(value.segments) != 1:
                raise StudioError("Chỉ có thể thay một phân đoạn đã chọn.")
            existing = c.chapters[cid].segments
            index = next((i for i, s in enumerate(existing) if s.id == target), None)
            if index is None:
                raise StudioError("Phân đoạn được chọn đã thay đổi.")
            value.segments[0].id = target
            existing[index] = value.segments[0]
            value.segments = None
        if target and value.storyboard is not None:
            if any(s.segment_id != target for s in value.storyboard):
                raise StudioError("Cảnh quay tham chiếu sai phân đoạn.")
            value.storyboard = [
                s for s in c.chapters[cid].storyboard if s.segment_id != target
            ] + value.storyboard
        story.accept(p, c, cid, value)

    w.mutate(apply, req.revision)
    row["review"] = "accepted"
    atomic(task_path, encode(row))
    role_cat = row["params"].get("role", "story")
    w.checkpoint(role_cat, f"ap dung de xuat {role_cat}")
    return snapshot(w)


@app.post("/api/work/task/{tid}/reject")
def reject(tid: Id):
    w = work()
    file = w.path(f".studio/tasks/{tid}.json")
    with w.lock():
        row = read_json(file)
        if not (row.get("result") or {}).get("proposal") or row.get("review"):
            raise StudioError("Không có đề xuất đang chờ duyệt.")
        row["review"] = "rejected"
        atomic(file, encode(row))
    return {"ok": True}


@app.post("/api/work/reveal")
def reveal():
    path = str(work().root)
    if os.name == "nt":
        os.startfile(path)
    else:
        subprocess.Popen(
            ["open" if sys.platform == "darwin" else "xdg-open", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return {"ok": True}


class Copy(Model):
    grant: str


@app.post("/api/work/copy/{action}")
def copy_project(action: Literal["duplicate", "export"], req: Copy):
    w = work()
    dest = granted(req.grant, "folder")
    Workspace(dest)
    if (
        dest.is_relative_to(w.root)
        or w.root.is_relative_to(dest)
        and action == "duplicate"
    ):
        raise StudioError("Chọn thư mục bên ngoài dự án.")
    if tasks.active:
        raise StudioError("Hãy chờ hoàn thành tác vụ trước khi sao chép.")
    with w.lock():
        items = []
        for f in w.root.rglob("*"):
            rel = f.relative_to(w.root)
            if (
                rel.parts[0] == ".git"
                or rel.parts[:2] in ((".studio", "cache"), (".studio", "versions"))
                or f.suffix == ".lock"
            ):
                continue
            if f.is_symlink():
                raise StudioError(
                    "Dự án chứa liên kết tượng trưng. Kiểm tra trước khi sao chép."
                )
            if f.is_file():
                items.append(rel)
        if action == "export":
            proj_now = w.load()[0]
            filename = naming.semantic_filename(proj_now.title, ".zip", directory=dest, max_stem_len=56)
            with zipfile.ZipFile(dest / filename, "x", zipfile.ZIP_DEFLATED) as z:
                for r in items:
                    z.write(w.path(r), str(r))
            return {"path": str(dest / filename)}
        if any(dest.iterdir()):
            raise StudioError("Hãy chọn thư mục trống để nhân bản.")
        for r in items:
            atomic(safe(dest, r), w.path(r).read_bytes())
    copy = Workspace(dest)

    def rename(p, c):
        p.id = uid()
        p.title += " (bản sao)"

    copy.mutate(rename)
    copy.set_local("agent-sessions", {})
    p_copy, _, _ = copy.load()
    git_service.init_repo(
        copy.root, title=p_copy.title, kind=p_copy.kind, language=p_copy.language
    )
    return activate(copy)


class Repair(Model):
    grant: str
    version: Id


@app.post("/api/repair")
def repair(req: Repair):
    w = Workspace(granted(req.grant, "repair"))
    if tasks.active:
        raise StudioError("Hãy chờ tác vụ hoàn tất.")
    own = workspace is not None and workspace.root == w.root
    repair_lease = (
        None if own else FileLock(w.path(".studio/open.lock"), thread_local=False)
    )
    if repair_lease:
        repair_lease.acquire(timeout=0)
    try:
        with w.lock():
            w.restore(req.version)
    finally:
        if repair_lease:
            repair_lease.release()
    return activate(w)


@app.get("/api/work/versions")
def versions():
    return work().versions()


def _has_active_jobs(w):
    with tasks.guard:
        return any(j.w.root == w.root for j in tasks.active.values())


@contextmanager
def _git_mutation(w, *, allow_uninitialized=False):
    with tasks.guard, w.mutex:
        git_service.preflight(w.root, allow_uninitialized=allow_uninitialized, active_jobs=_has_active_jobs(w))
        with w.lock():
            yield


def _git_overview_data(w):
    return {
        "status": git_service.status(w.root),
        "branches": git_service.list_branches(w.root),
        "tags": git_service.list_tags(w.root),
        "history": git_service.history(w.root, limit=60),
        "output_bundle": timeline.output_bundle_status(w, w.load()[1]),
        "active_jobs": _has_active_jobs(w),
    }


@app.get("/api/work/git/overview")
def git_overview():
    return _git_overview_data(work())


@app.post("/api/work/git/init")
def git_init_workspace():
    w = work()
    with _git_mutation(w, allow_uninitialized=True):
        p, c, _ = w.load()
        git_service.sync_quota_ledger(w.root, c.production.model_dump())
        res = git_service.init_repo(
            w.root,
            title=p.title,
            kind=p.kind,
            language=p.language,
            initial_commit=True,
        )
    return {"init": res, "overview": _git_overview_data(w), "workspace": snapshot(w)}


class GitCheckpointReq(Model):
    message: str = Field(min_length=4, max_length=200)


@app.post("/api/work/git/checkpoint")
def git_checkpoint(req: GitCheckpointReq):
    w = work()
    with _git_mutation(w):
        res = git_service.commit(w.root, req.message)
    return {"result": res, "overview": _git_overview_data(w)}


class GitBranchCreateReq(Model):
    name: str = ""
    kind: Literal["story", "audio", "video", "fix", "experiment", "migration"] = "video"
    topic: str = ""
    checkout: bool = True
    auto_checkpoint_dirty: bool = True


@app.post("/api/work/git/branch/create")
def git_branch_create(req: GitBranchCreateReq):
    w = work()
    branch_name = req.name.strip() or git_service.suggest_branch_name(req.kind, req.topic)
    with _git_mutation(w):
        res = git_service.create_branch(
            w.root,
            branch_name,
            checkout=req.checkout,
            active_jobs=_has_active_jobs(w),
            auto_checkpoint_dirty=req.auto_checkpoint_dirty,
        )
    return {"result": res, "overview": _git_overview_data(w), "workspace": snapshot(w)}


class GitBranchSwitchReq(Model):
    name: str = Field(min_length=1, max_length=120)
    auto_checkpoint_dirty: bool = False


@app.post("/api/work/git/branch/switch")
def git_branch_switch(req: GitBranchSwitchReq):
    w = work()
    with _git_mutation(w):
        res = git_service.switch_branch(
            w.root,
            req.name,
            active_jobs=_has_active_jobs(w),
            auto_checkpoint_dirty=req.auto_checkpoint_dirty,
        )
    return {"result": res, "overview": _git_overview_data(w), "workspace": snapshot(w)}


class GitBranchMergeReq(Model):
    source: str = Field(min_length=1, max_length=120)


@app.post("/api/work/git/branch/merge")
def git_branch_merge(req: GitBranchMergeReq):
    w = work()
    with _git_mutation(w):
        res = git_service.merge_branch(
            w.root,
            req.source,
            active_jobs=_has_active_jobs(w),
        )
    return {"result": res, "overview": _git_overview_data(w), "workspace": snapshot(w)}


class GitTagReq(Model):
    name: str = Field(min_length=1, max_length=80)
    message: str = Field("", max_length=200)
    ref: str = "HEAD"


@app.post("/api/work/git/tag")
def git_tag_create(req: GitTagReq):
    w = work()
    with _git_mutation(w):
        res = git_service.create_tag(w.root, req.name, message=req.message, ref=req.ref)
    return {"result": res, "overview": _git_overview_data(w)}


@app.get("/api/work/git/diff")
def git_diff(rev_a: str, rev_b: str = ""):
    w = work()
    return git_service.commit_diff(w.root, rev_a, rev_b or None)


class GitRestoreReq(Model):
    ref: str = Field(min_length=1, max_length=120)
    auto_checkpoint_dirty: bool = True


@app.post("/api/work/git/restore")
def git_restore_rev(req: GitRestoreReq):
    w = work()
    with _git_mutation(w):
        res = git_service.restore_revision(
            w.root,
            req.ref,
            active_jobs=_has_active_jobs(w),
            auto_checkpoint_dirty=req.auto_checkpoint_dirty,
        )
    return {"result": res, "overview": _git_overview_data(w), "workspace": snapshot(w)}


class GitRevertReq(Model):
    ref: str = Field(min_length=1, max_length=120)


@app.post("/api/work/git/revert")
def git_revert_rev(req: GitRevertReq):
    w = work()
    with _git_mutation(w):
        res = git_service.revert_commit(
            w.root,
            req.ref,
            active_jobs=_has_active_jobs(w),
        )
    return {"result": res, "overview": _git_overview_data(w), "workspace": snapshot(w)}


@app.get("/api/work/output-bundle")
def output_bundle():
    w = work()
    _, c, _ = w.load()
    return timeline.output_bundle_status(w, c)


@app.get("/api/work/freshness/{cid}")
def work_freshness(cid: Id):
    w = work()
    _, c, _ = w.load()
    if cid not in c.chapters:
        raise StudioError("Không tìm thấy chương.")
    bundle = timeline.output_bundle_status(w, c)
    return freshness.regeneration_plan(w, c, cid, bundle)


class QaApprovalReq(Model):
    gate_id: str = Field(min_length=1, max_length=80)
    chapter_id: Id
    scope: str = Field("bundle", max_length=60)
    notes: str = Field("", max_length=1000)


@app.post("/api/work/qa/approve")
def work_qa_approve(req: QaApprovalReq):
    w = work()
    with _git_mutation(w, allow_uninitialized=True):
        _, c, _ = w.load()
        if req.chapter_id not in c.chapters:
            raise StudioError("Không tìm thấy chương.")
        bundle = timeline.output_bundle_status(w, c)
        if req.scope == "bundle":
            bundle_cids = bundle.get("chapter_ids") or ([bundle["chapter_id"]] if bundle.get("chapter_id") else [])
            if (
                not bundle.get("valid")
                or bundle.get("integrity") != "VALID"
                or bundle.get("freshness") != "CURRENT"
            ):
                raise StudioError(
                    f"Chỉ được duyệt QA cho bộ đầu ra hợp lệ và mới nhất (hiện tại: Toàn vẹn={bundle.get('integrity')}, Độ mới={bundle.get('freshness')})."
                )
            if bundle_cids and req.chapter_id not in bundle_cids:
                raise StudioError("Bộ đầu ra hiện tại không thuộc chương đang chọn để duyệt QA.")
        reviewed_outputs = {
            row["path"]: row["sha256"]
            for row in (bundle.get("deliverables") or {}).values()
            if row.get("path") and row.get("sha256")
        }
        for row in (bundle.get("sidecars") or {}).values():
            if row.get("path") and row.get("sha256"):
                reviewed_outputs[row["path"]] = row["sha256"]
        entry = freshness.record_qa_approval(
            w,
            c,
            req.gate_id,
            chapter_id=req.chapter_id,
            scope=req.scope,
            reviewed_outputs=reviewed_outputs,
            notes=req.notes,
        )
        w.checkpoint("qa", f"duyet cong chat luong {req.gate_id}")
    return {"approval": entry, "freshness": freshness.regeneration_plan(w, c, req.chapter_id, bundle)}


class Restore(Model):
    revision: str


@app.post("/api/work/restore/{vid}")
def restore(vid: Id, req: Restore):
    w = work()
    sub = w.path(f".studio/versions/{vid}")
    if not sub.is_dir():
        raise StudioError("Không tìm thấy phiên bản.")
    with _git_mutation(w, allow_uninitialized=True):
        p, c, r = w.load_unlocked()
        if r != req.revision:
            raise Conflict("Dự án đã thay đổi. Hãy tải lại.")
        git_service.flush_edit_session(w.root, "restore")
        w.restore(vid)
    return snapshot(w)


@app.get("/api/lipsync/status")
def lipsync_status():
    return lipsync.status()


class LipsyncAnalyze(Model):
    asset_id: Id
    character_id: str = ""
    dialogue_source: str = "on_screen_dialogue"
    actual_speaker: str = ""
    apparent_speaker: str = ""
    visible_characters: list[str] = Field(default_factory=list)
    recognizer: Literal["phonetic", "pocketSphinx"] = "phonetic"


@app.post("/api/lipsync/analyze")
def lipsync_analyze(req: LipsyncAnalyze):
    w = work()
    _, c, _ = w.load()
    asset = next((a for a in c.assets if a.id == req.asset_id and a.kind == "audio"), None)
    if not asset:
        raise StudioError("Không tìm thấy tệp âm thanh để phân tích khẩu hình.")
    target = req.character_id or req.apparent_speaker or req.actual_speaker
    allowed, reason = lipsync.should_animate_mouth(
        dialogue_source=req.dialogue_source,
        actual_speaker=req.actual_speaker or target,
        apparent_speaker=req.apparent_speaker or target,
        visible_characters=req.visible_characters or ([target] if target else []),
        target_character=target,
    )
    if not allowed:
        return {"animated": False, "guard_reason": reason, "mouthCues": []}
    data = lipsync.analyze_wav(
        w.asset_path(asset),
        cache_dir=w.path(".studio/cache/lipsync"),
        recognizer=req.recognizer,
        character_id=target,
    )
    return {"animated": True, "guard_reason": reason, **data}


import sys

dist = APP / "frontend/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
