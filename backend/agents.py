import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .media import STYLE_NEGATIVES, available, binary, style_negatives_for
from .models import Proposal, Session, Shot, now, uid
from . import skills as skill_loader
from .storage import (
    APP,
    DATA,
    StudioError,
    Waiting,
    atomic,
    encode,
    patch_prefs,
    prefs,
    read_json,
)
from .story import fixture, sample_proposal


def cli_env():
    env = os.environ.copy()
    for k in (
        "STORY_STUDIO_FREE_TTS_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_API_BASE",
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ):
        env.pop(k, None)
    return env


AGY_SETTINGS = {
    "modelProvider": "",
    "useG1Credits": False,
    "allowNonWorkspaceAccess": False,
    "toolPermission": "strict",
    "enableTerminalSandbox": True,
    "permissions": {
        "deny": [
            f"{action}(*)"
            for action in (
                "read_file",
                "write_file",
                "command",
                "read_url",
                "execute_url",
                "mcp",
            )
        ]
    },
}


def agy_quota():
    result = subprocess.run(
        ["agy", "--settings", json.dumps(AGY_SETTINGS), "usage", "--json"],
        capture_output=True,
        timeout=45,
        env=cli_env(),
    )
    if result.returncode:
        return []
    data = json.loads(result.stdout)
    if data.get("status") != "SUCCESS":
        return []
    return [
        {
            "group": group["name"],
            "window": b["window"],
            "remaining": b["remaining_fraction"],
            "reset": b.get("reset_time", ""),
        }
        for group in data["command"]["data"]["groups"]
        for b in group["buckets"]
    ]


def agy_allowance_ready(quota, model=""):
    # An unspecified CLI default can select any reported pool.
    family = next((k for k in ("gemini", "claude", "gpt") if k in model.lower()), "")
    try:
        shared = {"all models", "global"}
        groups = {q["group"].lower() for q in quota} - shared
        selected = family or model.lower()
        pools = {g for g in groups if not selected or selected in g}
        applicable = [q for q in quota if q["group"].lower() in pools | shared]
        return bool(pools) and all(
            type(q["remaining"]) in (int, float) and 0.05 <= q["remaining"] <= 1
            for q in applicable
        )
    except (TypeError, KeyError, AttributeError):
        return False


def check_agy_dispatch(model):
    try:
        quota = agy_quota()
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        quota = []
    if not agy_allowance_ready(quota, model):
        raise Waiting("Hạn mức Antigravity chưa xác minh được hoặc còn dưới 5%. Hãy kiểm tra hạn mức rồi thử lại.")


def inspect_agent(provider, check=False):
    installed = provider == "mock" or bool(shutil.which(provider))
    cached = prefs().get("connections", {}).get(provider, {})
    ready = False
    account = ""
    message = "Chưa kiểm tra"
    checked = cached.get("checked", "")
    if provider == "mock":
        ready = True
        message = "Mô phỏng kiểm thử"
    elif not installed:
        message = "Chưa cài đặt"
    elif provider == "codex" and (check or not cached):
        r = subprocess.run(
            ["codex", "login", "status"], capture_output=True, timeout=12, env=cli_env()
        )
        output = (r.stdout + r.stderr).decode(errors="replace").lower()
        ready = r.returncode == 0 and "chatgpt" in output
        account = "ChatGPT" if ready else ""
        message = "Đã xác thực" if ready else "Cần đăng nhập bằng ChatGPT"
    elif provider == "agy" and check:
        try:
            quota = agy_quota()
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            quota = []
        ready = agy_allowance_ready(quota)
        account = "Google Antigravity" if ready else ""
        message = (
            "Đã xác thực qua hạn mức CLI"
            if ready
            else "Cần đăng nhập hoặc kiểm tra kết nối"
        )
    else:
        return {
            "installed": installed,
            "ready": False,
            "message": message,
            "checked": checked,
            "account": "",
            **cached,
        }
    result = dict(
        installed=installed,
        ready=ready,
        message=message,
        checked=now(),
        account=account,
    )
    if provider == "codex" and ready and check:
        from . import native

        try:
            info = native.subscription_limits()
            result["quota"] = [
                dict(
                    group="Codex",
                    window="weekly"
                    if bucket.get("windowDurationMins", 0) >= 10080
                    else "5h",
                    remaining=(100 - bucket["usedPercent"]) / 100,
                )
                for bucket in (info.get("primary"), info.get("secondary"))
                if bucket
            ]
        except StudioError:
            result["quota"] = []
    if provider == "agy" and installed and check:
        result["quota"] = quota
    if provider != "mock":
        conn = prefs().get("connections", {})
        conn[provider] = result
        patch_prefs(connections=conn)
    return result


def model_catalog(provider):
    if provider == "mock":
        return []
    DATA.mkdir(parents=True, exist_ok=True)
    args = (
        ["codex", "debug", "models", "--bundled"]
        if provider == "codex"
        else ["agy", "models"]
    )
    binary(provider)
    try:
        r = subprocess.run(
            args, capture_output=True, timeout=15, cwd=DATA, env=cli_env()
        )
        if r.returncode:
            return []
        if provider == "agy":
            return [
                row.split("\t")[0]
                for row in r.stdout.decode().splitlines()
                if "\t" in row
            ]
        body = json.loads(r.stdout)
        items = body.get("models", []) if isinstance(body, dict) else body
        return [
            m if isinstance(m, str) else m.get("slug") or m.get("id")
            for m in items
            if isinstance(m, (str, dict))
            and (not isinstance(m, dict) or m.get("slug") or m.get("id"))
        ]
    except (ValueError, subprocess.TimeoutExpired):
        return []


def terminal(args):
    cwd = DATA / "agent-check"
    cwd.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        subprocess.Popen(args, cwd=cwd, creationflags=subprocess.CREATE_NEW_CONSOLE)
        return
    for name, flags in [
        ("xdg-terminal-exec", []),
        ("kitty", []),
        ("gnome-terminal", ["--"]),
        ("konsole", ["-e"]),
        ("xterm", ["-e"]),
        ("alacritty", ["-e"]),
    ]:
        if shutil.which(name):
            subprocess.Popen([name, *flags, *args], cwd=cwd, start_new_session=True)
            return
    raise StudioError(
        "Chưa tìm thấy trình dòng lệnh. Hãy đăng nhập qua CLI trong terminal."
    )


def auth_action(provider, action, confirmed=False):
    if provider == "mock":
        return inspect_agent("mock")
    binary(provider)
    if action == "disconnect":
        result = dict(
            installed=True,
            ready=False,
            message="Đã ngắt kết nối cục bộ",
            checked=now(),
            account="",
        )
        conn = prefs().get("connections", {})
        conn[provider] = result
        patch_prefs(connections=conn)
        return result
    if action == "check":
        return inspect_agent(provider, True)
    if action == "logout" and not confirmed:
        raise StudioError(
            "Đăng xuất sẽ ảnh hưởng ứng dụng dùng chung CLI. Cần xác nhận."
        )
    if provider == "codex" and action == "logout":
        if subprocess.run(["codex", "logout"], capture_output=True).returncode:
            raise StudioError("Đăng xuất Codex thất bại.")
        return inspect_agent("codex", True)
    terminal(
        ["codex", "login"]
        if provider == "codex"
        else (["agy", "-i", "/logout"] if action == "logout" else ["agy"])
    )
    if action == "logout":
        conn = prefs().get("connections", {})
        conn.pop(provider, None)
        patch_prefs(connections=conn)
    return {
        "message": "Đã mở quy trình xác thực chính thức. Sau khi hoàn tất, hãy kiểm tra kết nối."
    }


def session(w, role, provider, model, reset=False):
    p, _, _ = w.load()
    all_sessions = w.local("agent-sessions", {})
    old = all_sessions.get(role)
    s = Session.model_validate(old) if old else None
    if reset or not s or (s.project_id, s.provider, s.model) != (p.id, provider, model):
        s = Session(project_id=p.id, module=role, provider=provider, model=model)
        all_sessions[role] = s.model_dump()
        w.set_local("agent-sessions", all_sessions)
    return s


def context(c, cid, seg, selection):
    ch = c.chapters[cid]
    segments = [s for s in ch.segments if not seg or s.id == seg][:8]
    refs = {k for s in segments for k in s.characters + s.backgrounds}
    clips = [cl for cl in ch.timeline.clips if not seg or cl.segment_id == seg]
    return dict(
        visual_style=ch.style or c.metadata.visual_style,
        style_id=c.metadata.style_id,
        content_type=c.metadata.content_type,
        aspect_ratio=c.metadata.aspect_ratio,
        narration_mode=c.metadata.narration_mode,
        animation_mode=c.metadata.animation_mode,
        visual_style_preset=c.metadata.visual_style_preset,
        prohibited_styles=style_negatives_for(c.metadata),
        storyboard=[
            sh.model_dump() for sh in ch.storyboard if not seg or sh.segment_id == seg
        ][:16],
        voices={
            k: v.model_dump()
            for k, v in c.voices.items()
            if k == "narrator" or k in refs
        },
        clips=[
            cl.model_dump(
                include={
                    "id",
                    "track",
                    "asset_id",
                    "line_id",
                    "segment_id",
                    "start_ms",
                    "duration_ms",
                    "volume",
                    "effect",
                }
            )
            for cl in clips[:64]
        ],
        chapter_id=cid,
        project={
            k: v[:1200] if isinstance(v, str) else v
            for k, v in c.metadata.model_dump(
                exclude={"image_provider", "speech_provider"}
            ).items()
        },
        outline=ch.outline[:2200],
        excerpt=selection
        or (
            segments[0].manuscript[:3500] if seg and segments else ch.manuscript[-3500:]
        ),
        segments=[
            dict(
                id=s.id,
                title=s.title,
                stage=s.stage,
                beats=[b.model_dump() for b in s.beats[:16]],
                lines=[
                    {"id": l.id, "speaker": l.speaker, "text": l.text[:240]}
                    for l in s.lines[:12]
                ],
                visual_cues=s.visual_cues[:500],
            )
            for s in segments
        ],
        profiles=[
            {
                "id": x.id,
                "name": x.name,
                "aliases": x.aliases[:4],
                "traits": {k: v[:180] for k, v in list(x.traits.items())[:16]},
                "state": {k: v[:180] for k, v in list(x.state.items())[:8]},
                "references": x.references[-4:],
            }
            for x in (c.characters + c.backgrounds)
            if not refs or x.id in refs
        ][:12],
        bible={k: v[:600] for k, v in list(c.bible.entries.items())[-12:]},
        state={k: v[:600] for k, v in list(c.state.entries.items())[-12:]},
        assets=[
            {
                "id": a.id,
                "segment": a.segment_id,
                "line": a.line_id,
                "type": a.category,
                "style_id": a.parameters.get("style_id"),
                "sha256": a.sha256,
                "duration_ms": a.duration_ms,
            }
            for a in c.assets
            if available(a) and a.chapter_id == cid and (not seg or a.segment_id == seg)
        ][:80],
    )


def classify_error(error):
    msg = error.lower()
    if any(k in msg for k in ("429", "quota", "rate limit", "usage limit")):
        return "Agent đã hết hạn mức. Hãy thử lại sau."
    if any(k in msg for k in ("401", "403", "auth", "login", "credential", "sign in")):
        return "Phiên xác thực đã hết hạn hoặc bị từ chối. Hãy đăng nhập lại."
    return "Agent chưa phản hồi thành công. Kiểm tra kết nối, mô hình và phiên bản CLI."


def codex_args(image=False):
    args = [
        "codex",
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--json",
        "--strict-config",
        "-c",
        'forced_login_method="chatgpt"',
        "-c",
        'default_permissions="studio"',
        "-c",
        'permissions.studio.filesystem={":workspace_roots"="read"}',
        "-c",
        "permissions.studio.network.enabled=false",
        "-c",
        'approval_policy="never"',
        "-c",
        "project_doc_max_bytes=0",
        "-c",
        'web_search="disabled"',
    ]
    args += ["--enable" if image else "--disable", "image_generation"]
    for f in (
        "view_image",
        "shell_tool",
        "unified_exec",
        "plugins",
        "apps",
        "hooks",
        "computer_use",
        "multi_agent",
        "multi_agent_v2",
    ):
        args += ["--disable", f]
    return args


def execute(job, req):
    w = job.w
    p, c, rev = w.load()
    cid = req["chapter_id"]
    provider = req["provider"]
    role = req["role"]
    model = req.get("model", "")
    if provider != "agy" and not inspect_agent(provider)["ready"]:
        raise Waiting("Cần kết nối AI Agent trước khi tạo nội dung.")
    s = session(w, role, provider, model)
    folder = DATA / "runs" / p.id / role
    folder.mkdir(parents=True, exist_ok=True)
    registry = folder / "thread.json"
    # Bind a provider thread to this local workspace, including after a verified move.
    valid = read_json(registry) if registry.exists() else {}
    previous_path = valid.get("workspace")
    owned = previous_path == str(w.root) or (
        previous_path and not Path(previous_path).exists()
    )
    resume = (
        s.thread_id
        if owned
        and valid.get("provider") == provider
        and valid.get("id") == s.thread_id
        else ""
    )
    # Both CLIs expose input token usage; start fresh before long histories dominate a turn.
    reported_tokens = s.usage.get("input_tokens")
    if resume and isinstance(reported_tokens, int) and reported_tokens >= 32000:
        resume = ""
        job.update("Phiên trước đã dài. Đang tạo phiên mới từ dữ liệu dự án.", 3, True)
    schema = Proposal.model_json_schema()
    fields = {
        "story": {
            "manuscript",
            "outline",
            "segments",
            "characters",
            "backgrounds",
            "bible",
            "state",
        },
        "visual": {"storyboard", "clip_edits"},
        "audio": {"audio_plan", "audio_events", "voices", "clip_edits"},
        "quality": set(),
    }[role] | {"reply"}
    schema["properties"] = {
        k: v for k, v in schema["properties"].items() if k in fields
    }
    definitions = schema.pop("$defs", {})
    needed = {}

    def include_refs(obj):
        for key in re.findall(r'"#/[\$]defs/([^"]+)"', json.dumps(obj)):
            if key not in needed:
                needed[key] = definitions[key]
                include_refs(needed[key])

    include_refs(schema)
    if needed:
        schema["$defs"] = needed
    ctx = context(c, cid, req.get("segment_id"), req.get("selection"))
    if role == "story":
        for key in ("assets", "voices", "clips"):
            ctx.pop(key)
    loaded_skills, skill_block = skill_loader.role_guidance(
        role, req.get("instruction", "")
    )
    director_prompt = (APP / f"prompts/{role}/director.txt").read_text()
    if skill_block:
        director_prompt = director_prompt.rstrip() + "\n\n" + skill_block
    prompt = (
        director_prompt
        + "\n"
        + json.dumps(
            dict(
                language=p.language,
                title=p.title,
                kind=p.kind,
                request=req["instruction"],
                context=ctx,
                schema=schema if provider != "agy" else None,
            ),
            ensure_ascii=False,
        ).replace("@", "\\u0040")
    )
    job.update("Đang kết nối với Agent", 5, True)
    if provider == "mock":
        for i in range(4):
            time.sleep(0.15)
            job.update("Đang chuẩn bị dữ liệu mô phỏng", 15 + i * 18, True)
        if role == "story" and not req.get("selection"):
            result = sample_proposal(
                p.kind,
                min(
                    len(fixture(p.kind)["chapters"]) - 1,
                    next(i for i, x in enumerate(p.chapters) if x.id == cid),
                ),
            )
        elif role == "visual":
            result = Proposal(
                reply="Đề xuất phân cảnh mô phỏng.",
                storyboard=[
                    Shot(
                        segment_id=v.id,
                        description=v.title,
                        prompt=v.visual_cues or v.manuscript[:160],
                    )
                    for v in c.chapters[cid].segments
                ],
            )
        elif role == "audio":
            result = Proposal(
                reply="Kế hoạch âm thanh mô phỏng.",
                audio_plan="\n".join(
                    f"{v.title} · "
                    + ", ".join(l.speaker + " / " + l.id for l in v.lines)
                    for v in c.chapters[cid].segments
                ),
            )
        else:
            result = Proposal(
                reply="Phản hồi mô phỏng để kiểm tra quy trình duyệt.",
                manuscript=req.get("selection") or None,
            )
        thread = resume or uid()
    else:
        for attempt in range(2):
            thread = resume
            response = []
            errors = []

            def event(line):
                nonlocal thread
                try:
                    e = json.loads(line)
                except ValueError:
                    errors.append(line[-400:])
                    return
                if provider == "agy" and e.get("event"):
                    typ = e["event"]
                    payload = e.get(typ, {})
                    thread = payload.get("conversation_id") or thread
                    if typ == "result":
                        if payload.get("status") == "SUCCESS":
                            structured = payload.get("structured_output")
                            response.append(
                                json.dumps(structured, ensure_ascii=False)
                                if isinstance(structured, dict)
                                else structured or payload.get("response", "")
                            )
                            s.usage = payload.get("usage") or {}
                            job.data["stream"] = response[-1][-8000:]
                        else:
                            errors.append(str(payload.get("error", ""))[:800])
                    elif typ == "step_update" and payload.get("step_type") == "tool":
                        raise StudioError(
                            "Tác vụ sáng tác chỉ cho phép phản hồi văn bản."
                        )
                    job.update(
                        "Đang nhận kết quả từ Antigravity",
                        85 if typ == "result" else 35,
                    )
                    return
                t = e.get("type", "")
                if t in ("thread.started", "init", "turn.started"):
                    job.update("Đã kết nối phiên. Agent đang xử lý yêu cầu.", 25, True)
                if t in ("thread.started", "init"):
                    thread = e.get("thread_id") or e.get("session_id") or thread
                if (
                    e.get("item", {}).get("type") == "agent_message"
                    and t == "item.completed"
                ):
                    response[:] = [e["item"]["text"]]
                    job.data["stream"] = e["item"]["text"][-8000:]
                    job.update("Đã nhận đề xuất của Agent", 90, True)
                if t == "message" and e.get("role") == "assistant":
                    response.append(e.get("content", ""))
                    job.update("Đang nhận nội dung", 65)
                    job.data["stream"] = "".join(response)[-8000:]
                if (
                    t == "error"
                    or e.get("is_error")
                    or t == "turn.failed"
                    or (t == "result" and e.get("status") == "error")
                ):
                    errors.append(str(e)[:700])
                if t in ("turn.completed", "result"):
                    s.usage = e.get("usage") or e.get("stats") or {}
                if t == "tool_use" or e.get("item", {}).get("type") in (
                    "command_execution",
                    "mcp_tool_call",
                ):
                    job.update(
                        "Agent yêu cầu công cụ ngoài phạm vi sáng tác. Đã từ chối.",
                        None,
                        True,
                    )
                    raise StudioError("Yêu cầu công cụ chưa được cấp quyền.")

            if provider == "codex":
                args = codex_args()
                if model:
                    args += ["--model", model]
                if resume:
                    args += ["resume", resume]
                args += ["-"]
            else:
                args = [
                    "agy",
                    "--input-format",
                    "stream-json",
                    "--output-format",
                    "stream-json",
                    "--settings",
                    json.dumps(AGY_SETTINGS),
                    "--sandbox",
                    "--disable-slash-commands",
                    "--json-schema",
                    json.dumps(schema),
                ]
                if model:
                    args += ["--model", model]
                if resume:
                    args += ["--conversation", resume]
            if provider == "agy":
                check_agy_dispatch(model)
            rc = job.process(
                args,
                cwd=folder,
                env=cli_env(),
                stdin=(
                    json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
                    if provider == "agy"
                    else prompt
                ),
                line=event,
                limit=240,
            )
            if rc == 0 and response:
                break
            error = " ".join(errors)[-6000:]
            if (
                resume
                and attempt == 0
                and re.search(
                    r"(thread|session|conversation|rollout).{0,50}(not found|does not exist|expired|missing)",
                    error,
                    re.I,
                )
            ):
                resume = ""
                job.update(
                    "Phiên cũ không còn khả dụng. Đang tạo phiên từ dữ liệu dự án.",
                    10,
                    True,
                )
                continue
            msg = classify_error(error)
            if "xác thực" in msg:
                conn = prefs().get("connections", {})
                conn[provider] = dict(
                    ready=False, installed=True, message=msg, checked=now(), account=""
                )
                patch_prefs(connections=conn)
            raise (Waiting if "hạn mức" in msg or "xác thực" in msg else StudioError)(
                msg
            )
        try:
            result = Proposal.model_validate_json(
                re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", "".join(response)).strip()
            )
        except ValueError:
            raise StudioError(
                "Cấu trúc đề xuất của Agent không hợp lệ. Bản thảo được giữ nguyên."
            )
        if result.model_dump(exclude_none=True).keys() - fields:
            raise StudioError("Đề xuất chứa thay đổi ngoài phạm vi của Agent đã chọn.")
    if role == "story" and req.get("segment_id") and result.segments:
        target = req["segment_id"]
        if len(result.segments) != 1:
            raise StudioError("Đề xuất cho một phân đoạn phải chứa đúng một phân đoạn.")
        result.segments[0].id = target
    s.thread_id = thread
    s.status = "active"
    s.last_activity = now()
    all_sessions = w.local("agent-sessions", {})
    all_sessions[role] = s.model_dump()
    w.set_local("agent-sessions", all_sessions)
    atomic(
        registry, encode({"id": thread, "provider": provider, "workspace": str(w.root)})
    )
    return {
        "proposal": result.model_dump(exclude_none=True),
        "revision": rev,
        "chapter_id": cid,
        "selection": req.get("selection", ""),
        "template_version": 2,
        "provider": provider,
        "loaded_skills": loaded_skills,
    }
