"""Dependency-based freshness, integrity, approval, transitive invalidation,
incremental regeneration planning, and QA gate invalidation for AI Story Studio.

Separates three orthogonal dimensions without any external database:
1. Freshness:  CURRENT | STALE | UNKNOWN
2. Integrity:  VALID | MISSING | MODIFIED | INVALID
3. Approval:   GENERATING | CANDIDATE | APPROVED | REJECTED | SUPERSEDED | FAILED

Reuses `media.dependencies(c)` and deterministic SHA-256 content hashes.
Excludes unrelated operational/doc changes (README, Git tags, commits, quota ledger, logs).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import animator, lipsync, media
from .storage import StudioError, atomic, encode, fingerprint, now, read_json

QA_APPROVALS_REL = "qa/approvals.json"

REASON_TEMPLATES: list[tuple[str, str, str]] = [
    (
        "line:",
        "Nội dung thoại hoặc chỉ đạo diễn xuất lời đọc đã thay đổi.",
        "Tạo lại lời đọc cho dòng bị thay đổi, dựng lại timeline và kết xuất lại.",
    ),
    (
        "voice:",
        "Hồ sơ giọng đọc của nhân vật/người dẫn chuyện đã thay đổi.",
        "Tạo lại các lời đọc dùng giọng này rồi dựng lại timeline.",
    ),
    (
        "profile:",
        "Hồ sơ nhân vật hoặc bối cảnh đã thay đổi.",
        "Kiểm tra hoặc tạo lại ảnh tham chiếu và minh họa liên quan.",
    ),
    (
        "profile-traits:",
        "Đặc điểm nhân vật hoặc bối cảnh đã thay đổi.",
        "Tạo lại các hình minh họa dùng hồ sơ này.",
    ),
    (
        "style:",
        "Phong cách hình ảnh đã thay đổi.",
        "Cập nhật minh họa và kết xuất lại video.",
    ),
    (
        "animation-profile",
        "Hồ sơ hoạt ảnh 2D (animation_profile) đã thay đổi.",
        "Dựng lại các shot hoạt ảnh trong editing/compositions/ và kết xuất lại.",
    ),
    (
        "shot-anim:",
        "Cấu hình hoạt ảnh hoặc điểm neo khuôn mặt của cảnh đã thay đổi.",
        "Kết xuất lại cảnh hoạt ảnh bị ảnh hưởng và bộ đầu ra.",
    ),
    (
        "shot:",
        "Mô tả hoặc prompt cảnh quay trong storyboard đã thay đổi.",
        "Kiểm tra hoặc tạo lại minh họa cho cảnh quay này.",
    ),
    (
        "beat:",
        "Nhịp truyện (beat) đã thay đổi.",
        "Kiểm tra lại cảnh quay gắn với nhịp truyện này.",
    ),
    (
        "scene:",
        "Bối cảnh hoặc thông tin phân đoạn đã thay đổi.",
        "Kiểm tra các cảnh quay thuộc phân đoạn này.",
    ),
    (
        "visual-edit:",
        "Bố cục rãnh hình ảnh hoặc hiệu ứng trên timeline đã thay đổi.",
        "Kết xuất lại video MP4 và dự án Kdenlive.",
    ),
    (
        "audio-mix:",
        "Bố cục rãnh âm thanh, nhạc nền, SFX hoặc mức âm lượng đã thay đổi.",
        "Kết xuất lại bản master WAV, video MP4 và dự án Kdenlive.",
    ),
    (
        "subtitles:",
        "Nội dung hoặc mốc thời gian phụ đề đã thay đổi.",
        "Xuất lại phụ đề SRT, dự án Kdenlive và video MP4.",
    ),
    (
        "timeline:",
        "Timeline tổng thể đã thay đổi.",
        "Kết xuất lại bộ 4 sản phẩm đầu ra.",
    ),
    (
        "render-settings",
        "Cài đặt kết xuất (độ phân giải, FPS, CRF) đã thay đổi.",
        "Kết xuất lại video MP4 và dự án Kdenlive.",
    ),
    (
        "mouth-cues:",
        "Dữ liệu khẩu hình (Rhubarb mouth cues) đã thay đổi.",
        "Kết xuất lại shot hoạt ảnh 2D và video đầu ra.",
    ),
    (
        "asset:",
        "Tài nguyên đầu vào trực tiếp đã thay đổi hoặc lỗi thời.",
        "Cập nhật sản phẩm phụ thuộc phía sau.",
    ),
]


def _describe_dep(dep_key: str) -> tuple[str, str]:
    for prefix, reason, action in REASON_TEMPLATES:
        if dep_key == prefix or dep_key.startswith(prefix):
            return reason, action
    return (
        f"Phụ thuộc `{dep_key}` đã thay đổi.",
        "Cập nhật lại sản phẩm phụ thuộc tương ứng.",
    )


def _sprite_dir_digest(root: Path, sprite_dir: str) -> str:
    if not sprite_dir:
        return ""
    pack = (root / sprite_dir).resolve()
    if not pack.is_dir():
        return "missing"
    hashes = {path.resolve(): media.filehash(path) for path in pack.rglob("*")
              if path.is_file() and path.suffix.lower() == ".png"}
    referenced = set()

    def semantic(value, base):
        if isinstance(value, dict):
            return {key: semantic(value[key], base) for key in sorted(value)
                    if key not in {"path", "directory"} and not key.endswith(("_dir", "_path"))}
        if isinstance(value, list):
            return [semantic(item, base) for item in value]
        if isinstance(value, str) and value.lower().endswith(".png"):
            path = (base / value).resolve()
            referenced.add(path)
            sha = hashes.get(path)
            if sha is None and path.is_relative_to(root) and path.is_file():
                sha = media.filehash(path)
            return {"sha256": sha or "missing"}
        return value

    manifests = [semantic(read_json(path), path.parent) for path in pack.rglob("*.json")]
    # Unassigned PNGs have no rendering role. Their bytes and multiplicity still matter.
    remaining = sorted(("unassigned", sha) for path, sha in hashes.items() if path not in referenced)
    return fingerprint([sorted(fingerprint(m) for m in manifests), remaining])


def audio_mix_duration(timeline):
    end_ms = max((cl.start_ms + cl.duration_ms for cl in timeline.clips
                  if cl.enabled and cl.track not in timeline.muted), default=0)
    return fingerprint(end_ms + timeline.ending_hold_ms)


def build_fingerprints(c, *, root: Path) -> dict[str, str]:
    """Deterministic production-input fingerprints (strictly excluding docs/Git/quota/logs)."""
    values = media.dependencies(c)
    sprite_hash = _sprite_dir_digest(root, c.metadata.animation_profile.mouth_sprite_dir)
    profile = c.metadata.animation_profile.model_dump()
    # Keep historical fingerprints for projects without a sprite pack.
    if profile["mouth_sprite_dir"]:
        del profile["mouth_sprite_dir"]
    values["animation-profile"] = fingerprint(
        {
            "style_id": c.metadata.style_id,
            "animation_profile": profile,
            "engine_version": animator.ANIMATION_ENGINE_VERSION,
            "rhubarb_version": lipsync.CONFIG_VERSION,
            "sprite_bytes": sprite_hash,
        }
    )
    for cid, ch in c.chapters.items():
        tl = ch.timeline
        v_clips = [
            (
                cl.id,
                cl.track,
                cl.asset_id,
                cl.shot_id,
                cl.start_ms,
                cl.duration_ms,
                cl.source_in_ms,
                cl.effect,
                cl.transition,
                cl.transition_ms,
                [k.model_dump() for k in cl.keyframes],
                cl.x,
                cl.y,
                cl.scale,
            )
            for cl in tl.clips
            if cl.enabled and cl.track in ("V1", "V2", "V3")
        ]
        a_clips = [
            (
                cl.id,
                cl.track,
                cl.asset_id,
                cl.line_id,
                cl.start_ms,
                cl.duration_ms,
                cl.source_in_ms,
                cl.volume,
                cl.speed,
                cl.fade_in_ms,
                cl.fade_out_ms,
                cl.loop,
                cl.pan,
                cl.perspective,
            )
            for cl in tl.clips
            if cl.enabled and cl.track.startswith("A")
        ]
        sub_clips = [
            (cl.id, cl.start_ms, cl.duration_ms, cl.text, cl.subtitle_position)
            for cl in tl.clips
            if cl.enabled and cl.track == "V4"
        ]
        values[f"visual-edit:{cid}"] = fingerprint(
            {"clips": v_clips, "muted": [t for t in tl.muted if t.startswith("V")], "ending_hold_ms": tl.ending_hold_ms}
        )
        values[f"audio-mix-duration:{cid}"] = audio_mix_duration(tl)
        values[f"audio-mix:{cid}"] = fingerprint(
            {
                "clips": a_clips,
                "muted": [t for t in tl.muted if t.startswith("A")],
                "duck": tl.duck,
                "normalize": tl.normalize,
                "ending_hold_ms": tl.ending_hold_ms,
            }
        )
        values[f"subtitles:{cid}"] = fingerprint(sub_clips)
        for sh in ch.storyboard:
            values[f"shot-anim:{cid}:{sh.id}"] = fingerprint(
                {
                    "enabled": sh.mouth_animation_enabled,
                    "mouth_anchor": sh.mouth_anchor,
                    "eye_anchor": sh.eye_anchor,
                    "brow_anchor": sh.brow_anchor,
                    "jaw_anchor": sh.jaw_anchor,
                    "listener_eye_anchor": sh.listener_eye_anchor,
                    "character_id": sh.character_id,
                    "resting_mouth_state": sh.resting_mouth_state,
                    "shot_facing": sh.shot_facing,
                    "head_pose": sh.head_pose,
                    "expression_state": sh.expression_state,
                    "expression_intensity": sh.expression_intensity,
                    "expression_keyframes": [k.model_dump() for k in sh.expression_keyframes],
                    "occlusion_config": sh.occlusion_config,
                    "listener_acting": sh.listener_acting,
                    "emotion_valence": sh.emotion_valence,
                    "focus_lighting_strength": sh.focus_lighting_strength,
                    "profile": profile,
                    "sprite_bytes": sprite_hash,
                }
            )
    for a in c.assets:
        cues = (a.parameters or {}).get("mouth_cues")
        if cues:
            values[f"mouth-cues:{a.id}"] = fingerprint(cues)
    return values


def bundle_input_fingerprints(c, chapter_ids: list[str], *, root: Path) -> dict[str, str]:
    """Return the exact deterministic dependency map for a final 4-file output bundle."""
    all_fp = build_fingerprints(c, root=root)
    needed: dict[str, str] = {}
    for key in ("render-settings", "animation-profile"):
        if key in all_fp:
            needed[key] = all_fp[key]
    asset_ids: set[str] = set()
    for cid in chapter_ids:
        ch = c.chapters[cid]
        for key in (
            f"timeline:{cid}",
            f"visual-edit:{cid}",
            f"audio-mix:{cid}",
            f"subtitles:{cid}",
            f"style:{cid}",
        ):
            if key in all_fp:
                needed[key] = all_fp[key]
        for sh in ch.storyboard:
            if (
                sh.mouth_animation_enabled
                or sh.eye_anchor
                or sh.listener_eye_anchor
                or sh.resting_mouth_state == "source_open_needs_plate"
            ):
                sk = f"shot-anim:{cid}:{sh.id}"
                if sk in all_fp:
                    needed[sk] = all_fp[sk]
        for cl in ch.timeline.clips:
            if cl.enabled and cl.track not in ch.timeline.muted and cl.asset_id:
                asset_ids.add(cl.asset_id)
        for seg in ch.segments:
            for ln in seg.lines:
                lk = f"line:{cid}:{ln.id}"
                vk = f"voice:{ln.speaker}"
                if lk in all_fp:
                    needed[lk] = all_fp[lk]
                if vk in all_fp:
                    needed[vk] = all_fp[vk]
    for aid in sorted(asset_ids):
        ak = f"asset:{aid}"
        if ak in all_fp:
            needed[ak] = all_fp[ak]
        mk = f"mouth-cues:{aid}"
        if mk in all_fp:
            needed[mk] = all_fp[mk]
    return needed


def _approval_state(a, generating_ids: set[str] | None = None) -> str:
    if generating_ids and a.id in generating_ids:
        return "GENERATING"
    raw = str((a.parameters or {}).get("lifecycle_status") or "").strip().lower()
    mapping = {
        "approved": "APPROVED",
        "rejected": "REJECTED",
        "superseded": "SUPERSEDED",
        "candidate": "CANDIDATE",
        "failed": "FAILED",
        "generating": "GENERATING",
    }
    if raw in mapping:
        return mapping[raw]
    # Existing accepted assets without an explicit tag default to APPROVED if referenced, else CANDIDATE
    return "APPROVED"


def evaluate_assets(w, c, *, generating_ids: set[str] | None = None) -> dict[str, dict[str, Any]]:
    """Evaluate Freshness, Integrity, Approval, and Transitive Stale Reasons for every asset."""
    current = build_fingerprints(c, root=w.root)
    by_id = {a.id: a for a in c.assets}
    archived = media.obsolete(c)

    # First pass: direct integrity + direct dependency diffs
    results: dict[str, dict[str, Any]] = {}
    for a in c.assets:
        fp = w.asset_path(a)
        if not fp.is_file():
            integrity = "MISSING"
            actual_sha = ""
        else:
            actual_sha = media.filehash(fp)
            integrity = "VALID" if actual_sha == a.sha256 else "MODIFIED"

        reasons: list[dict[str, Any]] = []
        deps = a.deps or {}
        if not deps:
            # Source imports/assets with no upstream deps are CURRENT if original import, else UNKNOWN if derived
            if a.source == "import" and a.category not in ("mixes", "exports", "compositions"):
                freshness = "CURRENT"
            else:
                freshness = "UNKNOWN"
        else:
            for k, prev_fp in deps.items():
                cur_fp = current.get(k)
                if cur_fp != prev_fp:
                    msg, action = _describe_dep(k)
                    reasons.append(
                        {
                            "dependency": k,
                            "previous": prev_fp,
                            "current": cur_fp or "",
                            "affected": a.id,
                            "reason": msg,
                            "recommended_action": action,
                            "transitive_via": "",
                        }
                    )
            freshness = "STALE" if reasons else "CURRENT"

        approval = _approval_state(a, generating_ids)
        if a.id in archived and approval == "APPROVED":
            approval = "SUPERSEDED"

        results[a.id] = {
            "asset_id": a.id,
            "title": a.title,
            "path": a.path,
            "category": a.category,
            "kind": a.kind,
            "chapter_id": a.chapter_id,
            "segment_id": a.segment_id,
            "line_id": a.line_id,
            "freshness": freshness,
            "integrity": integrity,
            "approval": approval,
            "reasons": reasons,
            "actual_sha256": actual_sha,
            "recorded_sha256": a.sha256,
        }

    # Second pass: transitive propagation along `asset:<upstream_id>` dependency edges
    changed = True
    while changed:
        changed = False
        for a in c.assets:
            row = results[a.id]
            existing_deps = {r["dependency"] for r in row["reasons"]}
            for dep_k in (a.deps or {}):
                if not dep_k.startswith("asset:"):
                    continue
                up_id = dep_k[6:]
                up = results.get(up_id)
                if not up:
                    continue
                if up["freshness"] == "STALE" or up["integrity"] in ("MISSING", "MODIFIED", "INVALID"):
                    if up["reasons"]:
                        for up_r in up["reasons"]:
                            root_dep = up_r["dependency"]
                            if root_dep not in existing_deps:
                                existing_deps.add(root_dep)
                                base_msg, _ = _describe_dep(root_dep)
                                row["reasons"].append(
                                    {
                                        "dependency": root_dep,
                                        "previous": up_r["previous"],
                                        "current": up_r["current"],
                                        "affected": a.id,
                                        "reason": f"Phụ thuộc gián tiếp qua `{up['title']}`: {base_msg}",
                                        "recommended_action": up_r["recommended_action"],
                                        "transitive_via": up_id,
                                    }
                                )
                                changed = True
                    else:
                        root_dep = f"asset:{up_id}"
                        if root_dep not in existing_deps:
                            existing_deps.add(root_dep)
                            row["reasons"].append(
                                {
                                    "dependency": root_dep,
                                    "previous": by_id[up_id].sha256 if up_id in by_id else "",
                                    "current": up["actual_sha256"],
                                    "affected": a.id,
                                    "reason": f"Tài nguyên đầu vào `{up['title']}` đang ở trạng thái {up['integrity']}.",
                                    "recommended_action": "Kiểm tra hoặc khôi phục tài nguyên đầu vào rồi dựng lại.",
                                    "transitive_via": up_id,
                                }
                            )
                            changed = True
                    if row["freshness"] != "STALE":
                        row["freshness"] = "STALE"
                        changed = True

    return results


def scene_timings(c, chapter_ids):
    """Capture editorial timing independently of synthesis dependencies."""
    speech = media.selected_speech(c)
    return {
        f"scene-timing:{cid}:{s.id}": fingerprint([
            [(line.id, line.pause_before_ms, line.pause_ms, line.speed,
              speech[cid,line.id].id if (cid,line.id) in speech else "") for line in s.lines],
            [(sh.id, sh.anticipation_ms, sh.reaction_hold_ms) for sh in c.chapters[cid].storyboard if sh.segment_id == s.id],
        ])
        for cid in chapter_ids for s in c.chapters[cid].segments
    }


def evaluate_bundle_freshness(
    w,
    c,
    bundle_manifest: dict[str, Any] | None,
    asset_states: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate Freshness (CURRENT/STALE/UNKNOWN) and Reasons for an output bundle manifest."""
    if not bundle_manifest or not bundle_manifest.get("exists", True):
        return {"freshness": "UNKNOWN", "reasons": [], "changed_dependencies": []}

    recorded_fps = bundle_manifest.get("input_fingerprints")
    if not isinstance(recorded_fps, dict) or not recorded_fps:
        return {
            "freshness": "UNKNOWN",
            "reasons": [
                {
                    "dependency": "input_fingerprints",
                    "previous": "",
                    "current": "",
                    "affected": bundle_manifest.get("stem", "output_bundle"),
                    "reason": "Bộ sản phẩm cũ chưa ghi nhận dấu vân tay đầu vào (input_fingerprints).",
                    "recommended_action": "Kết xuất lại bộ 4 sản phẩm để thiết lập đầy đủ theo dõi phụ thuộc.",
                    "transitive_via": "",
                }
            ],
            "changed_dependencies": [],
        }

    current_all = build_fingerprints(c, root=w.root)
    bundle_cids = [cid for cid in (bundle_manifest.get("chapter_ids") or list(c.chapters)) if cid in c.chapters]
    current_expected = bundle_input_fingerprints(c, bundle_cids, root=w.root) if bundle_cids else current_all
    states = asset_states if asset_states is not None else evaluate_assets(w, c)
    reasons_by_dep: dict[str, dict[str, Any]] = {}
    via_counts: dict[str, int] = {}

    all_dep_keys = sorted(set(recorded_fps) | set(current_expected))
    for dep_k in all_dep_keys:
        prev_fp = recorded_fps.get(dep_k, "")
        cur_fp = current_expected.get(dep_k, current_all.get(dep_k, ""))
        if cur_fp != prev_fp:
            msg, action = _describe_dep(dep_k)
            if dep_k not in reasons_by_dep:
                reasons_by_dep[dep_k] = {
                    "dependency": dep_k,
                    "previous": prev_fp,
                    "current": cur_fp or "",
                    "affected": bundle_manifest.get("stem", "output_bundle"),
                    "reason": msg,
                    "recommended_action": action,
                    "transitive_via": "",
                }
        if dep_k.startswith("asset:"):
            aid = dep_k[6:]
            st = states.get(aid)
            if st and (st["freshness"] == "STALE" or st["integrity"] in ("MISSING", "MODIFIED")):
                for r in st["reasons"] or [
                    {
                        "dependency": dep_k,
                        "previous": st["recorded_sha256"],
                        "current": st["actual_sha256"],
                        "reason": f"Tài nguyên `{st['title']}` ở trạng thái {st['integrity']}.",
                        "recommended_action": "Cập nhật tài nguyên rồi kết xuất lại bộ đầu ra.",
                    }
                ]:
                    rdep = r["dependency"]
                    via_counts[rdep] = via_counts.get(rdep, 0) + 1
                    if rdep not in reasons_by_dep:
                        base_msg, _ = _describe_dep(rdep)
                        reasons_by_dep[rdep] = {
                            "dependency": rdep,
                            "previous": r["previous"],
                            "current": r["current"],
                            "affected": bundle_manifest.get("stem", "output_bundle"),
                            "reason": f"Ảnh hưởng gián tiếp qua `{st['title']}`: {base_msg}",
                            "recommended_action": r["recommended_action"],
                            "transitive_via": aid,
                        }

    recorded_timings = bundle_manifest.get("scene_timings")
    if isinstance(recorded_timings, dict):
        live_timings = scene_timings(c, bundle_cids)
        for dep in recorded_timings.keys() | live_timings.keys():
            if live_timings.get(dep) != recorded_timings.get(dep):
                reasons_by_dep[dep] = dict(dependency=dep, previous=recorded_timings.get(dep, ""),
                                           current=live_timings.get(dep, ""), affected=bundle_manifest.get("stem",""),
                                           reason="Nhịp dựng của cảnh đã thay đổi.", recommended_action="Cập nhật bản dựng.", transitive_via="")
    reasons: list[dict[str, Any]] = []
    for rdep, row in reasons_by_dep.items():
        cnt = via_counts.get(rdep, 0)
        if cnt > 1 and row.get("transitive_via"):
            base_msg, _ = _describe_dep(rdep)
            row["reason"] = f"Ảnh hưởng gián tiếp qua {cnt} tài nguyên đầu vào: {base_msg}"
        reasons.append(row)

    return {
        "freshness": "STALE" if reasons else "CURRENT",
        "reasons": reasons,
        "changed_dependencies": [r["dependency"] for r in reasons],
    }


def record_qa_approval(
    w,
    c,
    gate_id: str,
    *,
    chapter_id: str,
    scope: str = "bundle",
    reviewed_outputs: dict[str, str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Persist a QA gate approval tied to the exact reviewed input fingerprints & output hashes."""
    path = w.path(QA_APPROVALS_REL)
    records = read_json(path) if path.is_file() else []
    fps = bundle_input_fingerprints(c, [chapter_id], root=w.root)
    # Mark any prior active approval for the same (gate_id, chapter_id) as HISTORICAL
    for rec in records:
        if (
            rec.get("gate_id") == gate_id
            and rec.get("chapter_id") == chapter_id
            and rec.get("status") == "APPROVED"
        ):
            rec["status"] = "HISTORICAL"
    entry = {
        "gate_id": gate_id,
        "chapter_id": chapter_id,
        "scope": scope,
        "status": "APPROVED",
        "reviewed_at": now(),
        "reviewed_inputs": fps,
        "reviewed_outputs": dict(reviewed_outputs or {}),
        "notes": notes,
    }
    records.append(entry)
    atomic(path, encode(records))
    return entry


def evaluate_qa_approvals(w, c, asset_states: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Evaluate all QA approvals; reopen any gate whose reviewed inputs or outputs changed."""
    path = w.path(QA_APPROVALS_REL)
    if not path.is_file():
        return []
    records = read_json(path)
    current = build_fingerprints(c, root=w.root)
    states = asset_states if asset_states is not None else evaluate_assets(w, c)
    evaluated: list[dict[str, Any]] = []
    for rec in records:
        status = rec.get("status", "HISTORICAL")
        changed_reasons: list[dict[str, Any]] = []
        if status == "APPROVED":
            rec_cid = rec.get("chapter_id", "")
            expected = (
                bundle_input_fingerprints(c, [rec_cid], root=w.root)
                if rec_cid and rec_cid in c.chapters
                else {}
            )
            recorded_in = rec.get("reviewed_inputs") or {}
            for dep_k in sorted(set(recorded_in) | set(expected)):
                prev_fp = recorded_in.get(dep_k, "")
                cur_fp = expected.get(dep_k, current.get(dep_k, ""))
                if cur_fp != prev_fp:
                    msg, action = _describe_dep(dep_k)
                    changed_reasons.append(
                        {
                            "dependency": dep_k,
                            "previous": prev_fp,
                            "current": cur_fp or "",
                            "reason": msg,
                            "recommended_action": action,
                        }
                    )
                if dep_k.startswith("asset:"):
                    aid = dep_k[6:]
                    st = states.get(aid)
                    if st and st["integrity"] in ("MISSING", "MODIFIED", "INVALID"):
                        changed_reasons.append(
                            {
                                "dependency": dep_k,
                                "previous": st["recorded_sha256"],
                                "current": st["actual_sha256"],
                                "reason": f"Tài nguyên đầu vào `{st['title']}` ở trạng thái {st['integrity']}.",
                                "recommended_action": "Kiểm tra lại tài nguyên đầu vào và nghiệm thu lại.",
                            }
                        )
            for out_rel, prev_sha in (rec.get("reviewed_outputs") or {}).items():
                fp = w.path(out_rel)
                if not fp.is_file():
                    changed_reasons.append(
                        {
                            "dependency": f"output:{out_rel}",
                            "previous": prev_sha,
                            "current": "",
                            "reason": f"Tệp đã duyệt `{out_rel}` không còn tồn tại.",
                            "recommended_action": "Kết xuất và nghiệm thu lại.",
                        }
                    )
                else:
                    cur_sha = media.filehash(fp)
                    if prev_sha and cur_sha != prev_sha:
                        changed_reasons.append(
                            {
                                "dependency": f"output:{out_rel}",
                                "previous": prev_sha,
                                "current": cur_sha,
                                "reason": f"Tệp đã duyệt `{out_rel}` đã thay đổi nội dung.",
                                "recommended_action": "Thực hiện rà soát lại cho bản mới.",
                            }
                        )
            effective = "REOPENED" if changed_reasons else "APPROVED"
        else:
            effective = status
        evaluated.append(
            {
                "gate_id": rec.get("gate_id", ""),
                "chapter_id": rec.get("chapter_id", ""),
                "scope": rec.get("scope", ""),
                "recorded_status": status,
                "effective_status": effective,
                "reviewed_at": rec.get("reviewed_at", ""),
                "notes": rec.get("notes", ""),
                "invalidation_reasons": changed_reasons,
            }
        )
    return evaluated


def regeneration_plan(
    w,
    c,
    cid: str,
    bundle_manifest: dict[str, Any] | None = None,
    *,
    asset_states: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build an ordered, dependency-aware incremental regeneration plan (never auto-spends quota)."""
    states = asset_states if asset_states is not None else evaluate_assets(w, c)
    ch_assets = [st for st in states.values() if not st["chapter_id"] or st["chapter_id"] == cid]
    stale_assets = [
        st
        for st in ch_assets
        if st["approval"] not in ("REJECTED", "SUPERSEDED")
        and (st["freshness"] == "STALE" or st["integrity"] in ("MISSING", "MODIFIED"))
    ]
    reusable_assets = [
        st["asset_id"]
        for st in ch_assets
        if st["approval"] == "APPROVED" and st["freshness"] == "CURRENT" and st["integrity"] == "VALID"
    ]

    stale_speech = [st for st in stale_assets if st["category"] in ("narration", "dialogue")]
    stale_visual = [
        st
        for st in stale_assets
        if st["category"] in ("illustrations", "characters", "expressions", "backgrounds", "props")
    ]
    stale_compositions = [st for st in stale_assets if st["category"] == "compositions"]
    stale_mix = [st for st in stale_assets if st["category"] == "mixes"]

    bundle_eval = evaluate_bundle_freshness(w, c, bundle_manifest, asset_states=states)
    qa_eval = evaluate_qa_approvals(w, c, asset_states=states)
    reopened_qa = [q for q in qa_eval if q["effective_status"] == "REOPENED"]

    steps: list[dict[str, Any]] = []
    order = 1
    if stale_speech:
        steps.append(
            {
                "order": order,
                "stage": "audio_speech",
                "action": "Tạo lại các lời đọc đã lỗi thời và căn lại phụ đề",
                "targets": [s["asset_id"] for s in stale_speech],
                "consumes_quota": False,
            }
        )
        order += 1
    if stale_visual:
        steps.append(
            {
                "order": order,
                "stage": "visual_artwork",
                "action": "Cập nhật các hình minh họa/tham chiếu đã lỗi thời (tôn trọng hạn mức dự án)",
                "targets": [s["asset_id"] for s in stale_visual],
                "consumes_quota": True,
            }
        )
        order += 1
    anim_changed_deps = [
        d for d in bundle_eval["changed_dependencies"]
        if d.startswith(("animation-profile", "shot-anim:", "mouth-cues:"))
    ]
    if stale_compositions or anim_changed_deps:
        anim_targets = [s["asset_id"] for s in stale_compositions]
        if not anim_targets:
            anim_targets = anim_changed_deps
        steps.append(
            {
                "order": order,
                "stage": "animation_compositions",
                "action": "Dựng lại các shot hoạt ảnh 2D bị ảnh hưởng",
                "targets": anim_targets,
                "consumes_quota": False,
            }
        )
        order += 1
    if stale_speech or any(
        d.startswith(("subtitles:", "audio-mix:", "visual-edit:"))
        for d in bundle_eval["changed_dependencies"]
    ):
        steps.append(
            {
                "order": order,
                "stage": "timeline_rebuild",
                "action": "Cập nhật timeline và mốc phụ đề",
                "targets": [cid],
                "consumes_quota": False,
            }
        )
        order += 1
    if stale_speech or stale_visual or stale_mix or bundle_eval["freshness"] in ("STALE", "UNKNOWN"):
        steps.append(
            {
                "order": order,
                "stage": "final_output_bundle",
                "action": "Kết xuất lại bộ 4 sản phẩm đầu ra (.wav, .srt, .mp4, .kdenlive)",
                "targets": [cid],
                "consumes_quota": False,
            }
        )
        order += 1
    if reopened_qa:
        steps.append(
            {
                "order": order,
                "stage": "qa_revalidation",
                "action": "Rà soát nghiệm thu lại các cổng QA bị mở lại",
                "targets": [q["gate_id"] for q in reopened_qa],
                "consumes_quota": False,
            }
        )

    changed_inputs = sorted(
        {
            r["dependency"]
            for st in stale_assets
            for r in st["reasons"]
        }
        | set(bundle_eval["changed_dependencies"])
    )

    return {
        "chapter_id": cid,
        "changed_inputs": changed_inputs,
        "stale_assets": stale_assets,
        "reusable_assets_count": len(reusable_assets),
        "bundle_freshness": bundle_eval,
        "qa_approvals": qa_eval,
        "reopened_qa_count": len(reopened_qa),
        "steps": steps,
    }
