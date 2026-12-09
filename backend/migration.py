"""Reusable safe workspace migration service for AI Story Studio.

Migrates legacy workspaces into the standardized canonical layout with:
- Truly read-only pre-migration audit (zero writes / zero journal replay before backup).
- Exclusive workspace lease spanning backup through final verification.
- Complete external backup verified per-file by relative path, type, size, and SHA-256
  (preserving symlinks rather than following external targets).
- Monotonic quota ledger isolation (`.studio/quota-ledger.json`).
- Safe copy -> verify SHA-256 -> commit manifest -> unlink old UUID renaming
  (zero window where manifest points to missing files on interruption).
- Strict preservation of unique pilot/review artifacts (`review/pilot-v2.1/` is NOT deleted).
- Input validation BEFORE touching `output/`, never mutating an existing Asset.id's sha256,
  and refusing release commits/tags if the 4-file output bundle fails validation.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

from filelock import FileLock

from . import git_service, kdenlive, media, naming, timeline
from .storage import StudioError, Workspace, atomic, read_json


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _inventory_tree(root: Path) -> dict[str, tuple[str, int, str]]:
    """Return read-only inventory `{rel_posix: (kind, size, sha256_or_linktarget)}`."""
    inv: dict[str, tuple[str, int, str]] = {}
    for dirpath, _, filenames in os.walk(root):
        p = Path(dirpath)
        for fn in filenames:
            fp = p / fn
            rel = fp.relative_to(root).as_posix()
            if fp.is_symlink():
                inv[rel] = ("symlink", 0, os.readlink(fp))
            else:
                st = fp.lstat()
                inv[rel] = ("file", st.st_size, _file_sha256(fp) if st.st_size > 0 else "")
    return inv


def audit_workspace(root: Path | str) -> dict[str, Any]:
    """Strictly read-only audit of filesystem size, duplicates, UUID assets, references, and quota.

    NEVER calls `Workspace.load()` so it cannot replay pending journals or write `.studio/` files.
    """
    resolved = Path(root).resolve()
    total_files = 0
    total_dirs = 0
    total_bytes = 0
    sha_map: dict[str, list[tuple[int, int, str]]] = {}
    uuid_files = 0
    by_top: dict[str, dict[str, int]] = {}

    for dirpath, _, filenames in os.walk(resolved):
        p = Path(dirpath)
        rel = p.relative_to(resolved)
        parts = rel.parts
        top = parts[0] if parts else "."
        if top == ".git":
            continue
        if parts:
            total_dirs += 1
        bucket = by_top.setdefault(top, {"files": 0, "bytes": 0})
        for fn in filenames:
            fp = p / fn
            try:
                st = fp.lstat()
            except OSError:
                continue
            total_files += 1
            total_bytes += st.st_size
            bucket["files"] += 1
            bucket["bytes"] += st.st_size
            if naming.is_uuid_filename(fn):
                uuid_files += 1
            if not fp.is_symlink() and st.st_size > 0:
                digest = _file_sha256(fp)
                sha_map.setdefault(digest, []).append(
                    (st.st_size, st.st_ino, fp.relative_to(resolved).as_posix())
                )

    dup_groups = 0
    dup_wasted_logical = 0
    dup_wasted_unique = 0
    for items in sha_map.values():
        if len(items) > 1:
            dup_groups += 1
            sz = items[0][0]
            inodes = {i[1] for i in items}
            dup_wasted_logical += sz * (len(items) - 1)
            dup_wasted_unique += sz * (len(inodes) - 1)

    # Read project/manifest/quota JSONs directly (zero writes!)
    proj_data = read_json(resolved / "project.json") if (resolved / "project.json").is_file() else {}
    assets_data = (
        read_json(resolved / "editing/asset-manifest.json")
        if (resolved / "editing/asset-manifest.json").is_file()
        else []
    )
    prod_data = (
        read_json(resolved / "editing/production-requests.json")
        if (resolved / "editing/production-requests.json").is_file()
        else {}
    )

    missing_assets = [
        a["path"]
        for a in assets_data
        if not (resolved / a["path"]).is_file()
    ]
    uuid_assets = [a["path"] for a in assets_data if naming.is_uuid_filename(a["path"])]
    native_attempts = prod_data.get("native_attempts") or {}
    quota_sum = sum(v for v in native_attempts.values() if isinstance(v, int))

    return {
        "root": str(resolved),
        "project_id": proj_data.get("id", ""),
        "title": proj_data.get("title", ""),
        "git_initialized": git_service.is_repo(resolved),
        "total_files": total_files,
        "total_dirs": total_dirs,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "by_top": {
            k: {**v, "mb": round(v["bytes"] / (1024 * 1024), 2)}
            for k, v in sorted(by_top.items())
        },
        "dup_groups": dup_groups,
        "dup_wasted_logical_mb": round(dup_wasted_logical / (1024 * 1024), 2),
        "dup_wasted_unique_mb": round(dup_wasted_unique / (1024 * 1024), 2),
        "uuid_files": uuid_files,
        "assets_total": len(assets_data),
        "assets_uuid_named": len(uuid_assets),
        "missing_assets": missing_assets,
        "quota_native_attempts_sum": quota_sum,
        "quota_limits": dict(prod_data.get("limits") or {}),
    }


def create_external_backup(root: Path | str, backup_dir: Path | str) -> dict[str, Any]:
    """Create a complete external backup verified per-file by path, type, size, and SHA-256."""
    src = Path(root).resolve()
    dst = Path(backup_dir).resolve()
    if dst == src or dst.is_relative_to(src) or src.is_relative_to(dst):
        raise StudioError("Thư mục sao lưu phải nằm hoàn toàn bên ngoài workspace đang hoạt động.")
    if dst.exists():
        raise StudioError(f"Thư mục sao lưu đã tồn tại: {dst}")

    src_inv = _inventory_tree(src)
    src_bytes = sum(sz for _, sz, _ in src_inv.values())

    dst.parent.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(dst.parent).free
    required = int(src_bytes * 1.5) + 512 * 1024 * 1024
    if free_bytes < required:
        raise StudioError(
            f"Không đủ dung lượng đĩa để sao lưu an toàn (cần ~{required // (1024*1024)} MiB, còn {free_bytes // (1024*1024)} MiB)."
        )

    # Preserve symlinks (`symlinks=True`) so external targets are never followed/leaked.
    shutil.copytree(src, dst, symlinks=True)

    dst_inv = _inventory_tree(dst)
    if dst_inv != src_inv:
        missing = sorted(set(src_inv) - set(dst_inv))
        extra = sorted(set(dst_inv) - set(src_inv))
        mismatched = [k for k in (set(src_inv) & set(dst_inv)) if src_inv[k] != dst_inv[k]]
        raise StudioError(
            f"Xác minh SHA-256 bản sao lưu thất bại (thiếu={len(missing)}, thừa={len(extra)}, lệch={len(mismatched)})."
        )
    return {
        "backup_dir": str(dst),
        "files_copied": len(dst_inv),
        "bytes_copied": src_bytes,
        "mb_copied": round(src_bytes / (1024 * 1024), 2),
        "sha256_verified": True,
    }


def _semantic_label_for_asset(a, c) -> tuple[str, str]:
    """Derive a clean semantic prefix + label from segment/line/shot metadata."""
    prefix = ""
    seg_index = {}
    line_index = {}
    shot_index = {}
    for ch in c.chapters.values():
        for si, seg in enumerate(ch.segments, start=1):
            seg_index[seg.id] = (si, seg)
            for li, ln in enumerate(seg.lines, start=1):
                line_index[ln.id] = (si, li, ln)
        for shi, sh in enumerate(ch.storyboard, start=1):
            shot_index[sh.id] = (shi, sh)

    if a.line_id and a.line_id in line_index:
        si, li, ln = line_index[a.line_id]
        spk = naming.slugify_vn(ln.speaker or "narrator", max_len=16, fallback="voice")
        prefix = f"s{si:02d}-l{li:02d}-{spk}"
        return prefix, (a.title or ln.text[:48])

    shot_id = (a.parameters or {}).get("shot_id", "")
    if shot_id and shot_id in shot_index:
        shi, sh = shot_index[shot_id]
        si = seg_index[sh.segment_id][0] if sh.segment_id in seg_index else 0
        prefix = f"s{si:02d}-shot-{shi:03d}" if si else f"shot-{shi:03d}"
        return prefix, (sh.description or a.title or shot_id)

    if a.segment_id and a.segment_id in seg_index:
        si, seg = seg_index[a.segment_id]
        prefix = f"s{si:02d}"
        return prefix, (a.title or seg.title)

    return "", (a.title or Path(a.path).stem)


def migrate_workspace(
    root: Path | str,
    *,
    backup_dir: Path | str | None = None,
    allow_no_backup: bool = False,
    clean_regenerable: bool = True,
    rename_uuid_assets: bool = True,
    init_git: bool = True,
    build_bundle: bool = False,
    bundle_mp4_source: Path | str | None = None,
    bundle_wav_source: Path | str | None = None,
    bundle_srt_source: Path | str | None = None,
    baseline_tag: str = "baseline-v1",
    release_tag: str = "",
    overwrite_agents: bool = True,
    active_jobs: bool = False,
) -> dict[str, Any]:
    """Safely migrate a legacy workspace into canonical Git-managed architecture.

    Holds an exclusive workspace lease from read-only audit + external backup through
    final SHA-256 verification.
    """
    resolved = git_service.preflight(root, allow_uninitialized=True, active_jobs=active_jobs)
    w = Workspace(resolved)

    # Validate bundle source inputs UP FRONT before creating backup or touching any file!
    mp4_src = Path(bundle_mp4_source).resolve() if bundle_mp4_source else None
    wav_src = Path(bundle_wav_source).resolve() if bundle_wav_source else None
    srt_src = Path(bundle_srt_source).resolve() if bundle_srt_source else None
    if build_bundle:
        if not mp4_src or not mp4_src.is_file():
            raise StudioError("Thiếu tệp MP4 nguồn hợp lệ để tạo bộ 4 sản phẩm đầu ra.")
        if not wav_src or not wav_src.is_file():
            raise StudioError("Thiếu tệp master WAV nguồn hợp lệ để tạo bộ 4 sản phẩm đầu ra.")
        _, mp4_check_dur = media.probe(mp4_src)
        _, wav_check_dur = media.probe(wav_src)
        if abs(mp4_check_dur - wav_check_dur) > 350:
            raise StudioError(
                f"Thời lượng MP4 ({mp4_check_dur}ms) và WAV ({wav_check_dur}ms) lệch quá 350ms."
            )
        if srt_src is not None and not srt_src.is_file():
            raise StudioError(f"Tệp SRT nguồn không tồn tại: {srt_src}")

    # Acquire exclusive open.lock spanning audit -> backup -> migration -> verification!
    (resolved / ".studio").mkdir(parents=True, exist_ok=True)
    open_lease = FileLock(resolved / ".studio/open.lock", timeout=2)
    with open_lease:
        # Step 0: Strictly read-only audit & verified external backup BEFORE any write!
        before = audit_workspace(resolved)
        backup_info = None
        if backup_dir is not None:
            backup_info = create_external_backup(resolved, backup_dir)
        elif not allow_no_backup:
            raise StudioError("Cần chỉ định `backup_dir` ngoài workspace trước khi di chuyển.")

        p, c, _ = w.load()
        original_asset_hashes = {a.id: a.sha256 for a in c.assets}
        quota_before = dict(c.production.native_attempts)
        quota_sum_before = sum(quota_before.values())

        # Step 1: Canonical layout + monotonic quota ledger isolation
        git_service.ensure_canonical_layout(
            resolved,
            title=p.title,
            kind=p.kind,
            language=p.language,
            overwrite_gitignore=True,
            overwrite_agents=overwrite_agents,
        )
        git_service.sync_quota_ledger(resolved, c.production.model_dump())

        # Step 2: Clean ONLY verified regenerable caches (NEVER delete unique pilot data!)
        removed_items: list[str] = []
        if clean_regenerable:
            removable_dirs = [
                resolved / ".studio/versions",
                resolved / "production/render-cache",
            ]
            for rdir in removable_dirs:
                if rdir.is_dir():
                    shutil.rmtree(rdir)
                    removed_items.append(rdir.relative_to(resolved).as_posix() + "/")
            for sub in ("production", "review"):
                sub_root = resolved / sub
                if not sub_root.is_dir():
                    continue
                for pyc_dir in list(sub_root.rglob("__pycache__")):
                    if pyc_dir.is_dir():
                        shutil.rmtree(pyc_dir)
                        removed_items.append(pyc_dir.relative_to(resolved).as_posix() + "/")
                for junk in list(sub_root.rglob("*.pyc")) + list(sub_root.rglob("*.log")):
                    if junk.is_file():
                        junk.unlink()
                        removed_items.append(junk.relative_to(resolved).as_posix())

        # Step 3: Crash-safe asset renaming: COPY -> VERIFY SHA-256 -> COMMIT MANIFEST -> UNLINK OLD
        renamed_count = 0
        import_dt = naming.now_vn()
        old_files_to_unlink: list[Path] = []
        if rename_uuid_assets:
            staged_copies: list[tuple[str, str, Path, Path]] = []

            def plan_and_stage(proj, cont):
                nonlocal renamed_count
                taken_paths = {a.path for a in cont.assets}
                path_map: dict[str, str] = {}
                for a in cont.assets:
                    if a.category == "exports" and build_bundle:
                        continue
                    if a.path in path_map:
                        a.parameters = dict(a.parameters or {})
                        a.parameters.setdefault("legacy_path", a.path)
                        a.path = path_map[a.path]
                        continue
                    if not naming.is_uuid_filename(a.path):
                        continue
                    old_fp = w.path(a.path)
                    if not old_fp.is_file():
                        continue
                    parsed_dt = naming.parse_iso_timestamp(a.created)
                    use_dt = parsed_dt or import_dt
                    prefix, label = _semantic_label_for_asset(a, cont)
                    new_rel = naming.canonical_asset_relpath(
                        a.category,
                        a.kind,
                        label,
                        old_fp.suffix.lower(),
                        dt=use_dt,
                        workspace_root=resolved,
                        existing_paths=taken_paths,
                        prefix=prefix,
                        project_title=proj.title,
                        max_stem_len=58,
                    )
                    new_fp = w.path(new_rel)
                    new_fp.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(old_fp, new_fp)
                    if _file_sha256(new_fp) != a.sha256:
                        new_fp.unlink(missing_ok=True)
                        raise StudioError(f"Xác minh SHA-256 thất bại khi sao chép {a.path} -> {new_rel}")
                    old_rel = a.path
                    taken_paths.discard(old_rel)
                    taken_paths.add(new_rel)
                    path_map[old_rel] = new_rel
                    staged_copies.append((old_rel, new_rel, old_fp, new_fp))
                    a.parameters = dict(a.parameters or {})
                    a.parameters.setdefault("legacy_path", old_rel)
                    if parsed_dt is None:
                        a.parameters["import_timestamp"] = import_dt.isoformat(timespec="seconds")
                    a.path = new_rel
                    renamed_count += 1

            w.mutate(plan_and_stage)
            # Only unlink legacy UUID files AFTER manifest transaction committed cleanly!
            for _, _, old_fp, new_fp in staged_copies:
                if old_fp != new_fp and new_fp.is_file() and old_fp.is_file():
                    old_fp.unlink()
                    old_files_to_unlink.append(old_fp)

        # Step 4: Initialize Native Local Git (no remote, no LFS) & record baseline import commit
        input_commit = ""
        if init_git:
            git_service.init_repo(
                resolved,
                title=p.title,
                kind=p.kind,
                language=p.language,
                initial_commit=True,
                message=f"migration: chuan hoa cau truc workspace va ten tep {naming.slugify_vn(p.title, max_len=40)}",
            )
            st = git_service.status(resolved)
            input_commit = st["commit"]
            if baseline_tag:
                existing_tags = {t["name"] for t in git_service.list_tags(resolved)}
                if baseline_tag not in existing_tags:
                    git_service.create_tag(
                        resolved,
                        baseline_tag,
                        message=f"Moc khoi tao sau di chuyen chuan hoa ({p.title})",
                        ref=input_commit,
                    )

        # Step 5: Assemble synchronized 4-file output bundle (validating BEFORE removing legacy duplicates!)
        bundle_manifest = None
        if build_bundle and mp4_src and wav_src:
            p_now, c_now, _ = w.load()
            cid = p_now.chapters[0].id
            export_dt = naming.now_vn()
            bundle = naming.bundle_filenames(p_now.title, dt=export_dt, output_dir=w.path("output"))

            mp4_dest = w.path(bundle["mp4"])
            wav_dest = w.path(bundle["wav"])
            srt_dest = w.path(bundle["srt"])
            kd_dest = w.path(bundle["kdenlive"])

            mp4_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(mp4_src, mp4_dest)
            shutil.copyfile(wav_src, wav_dest)
            if srt_src:
                shutil.copyfile(srt_src, srt_dest)
            else:
                clips, _, _, _ = timeline.collect(c_now, {"chapter_id": cid})
                atomic(srt_dest, timeline.subtitles(clips).encode("utf-8"))

            _, mp4_dur = media.probe(mp4_dest)
            _, wav_dur = media.probe(wav_dest)
            mp4_sha = media.filehash(mp4_dest)
            wav_sha = media.filehash(wav_dest)

            # Register bundle files cleanly: NEVER overwrite an existing Asset.id with a DIFFERENT sha256!
            unlinked_legacy_outputs: list[Path] = []

            def attach_bundle_assets(proj, cont):
                matched_exp = False
                for a in cont.assets:
                    if a.category == "exports" and a.sha256 == mp4_sha:
                        old_p = w.path(a.path)
                        if old_p != mp4_dest and old_p.is_file():
                            unlinked_legacy_outputs.append(old_p)
                        a.parameters = dict(a.parameters or {})
                        a.parameters.setdefault("legacy_path", a.path)
                        a.path = bundle["mp4"]
                        matched_exp = True
                        break
                if not matched_exp:
                    cont.assets.append(
                        media.Asset(
                            title=f"Bản kết xuất · {proj.title}",
                            path=bundle["mp4"],
                            category="exports",
                            kind="video",
                            duration_ms=mp4_dur,
                            sha256=mp4_sha,
                            source="ffmpeg",
                            chapter_id=cid,
                            parameters={"bundle_stem": bundle["stem"], "input_git_commit": input_commit},
                        )
                    )
                if not any(a.path == bundle["wav"] for a in cont.assets):
                    cont.assets.append(
                        media.Asset(
                            title=f"Âm thanh master · {proj.title}",
                            path=bundle["wav"],
                            category="mixes",
                            kind="audio",
                            duration_ms=wav_dur,
                            sha256=wav_sha,
                            source="ffmpeg",
                            chapter_id=cid,
                            parameters={"bundle_stem": bundle["stem"], "input_git_commit": input_commit},
                        )
                    )

            w.mutate(attach_bundle_assets)

            # Remove unreferenced legacy duplicate MP4s in output/ ONLY after canonical bundle is committed
            if clean_regenerable:
                p_chk, c_chk, _ = w.load()
                manifest_paths = {a.path for a in c_chk.assets}
                for old_out in list(w.path("output").glob("*.mp4")):
                    rel_out = old_out.relative_to(resolved).as_posix()
                    if rel_out != bundle["mp4"] and rel_out not in manifest_paths:
                        old_out.unlink(missing_ok=True)
                        removed_items.append(rel_out)
                for p_old in unlinked_legacy_outputs:
                    if p_old.is_file() and p_old != mp4_dest:
                        p_old.unlink(missing_ok=True)

            p_now, c_now, _ = w.load()
            kd_export = kdenlive.export_project(
                w,
                p_now,
                c_now,
                {"chapter_id": cid},
                kd_dest,
                subtitle_relpath=bundle["srt"],
                dt=export_dt,
            )
            kd_val = kdenlive.validate_project(kd_dest)
            bundle_manifest = timeline.build_output_bundle_manifest(
                w,
                p_now,
                c_now,
                cid,
                bundle,
                input_git_commit=input_commit,
                input_git_branch=git_service.status(resolved)["branch"] if init_git else "",
                kd_export=kd_export,
                kd_validation=kd_val,
                mp4_duration_ms=mp4_dur,
                wav_duration_ms=wav_dur,
            )
            if not bundle_manifest["valid"]:
                raise StudioError(
                    "Bộ 4 sản phẩm đầu ra không vượt qua kiểm chứng (từ chối gắn tag phát hành): "
                    + "; ".join(kd_val.get("errors") or ["Kiểm tra thời lượng hoặc tệp đầu ra."])
                )
            if init_git:
                w.checkpoint("release", f"dong bo bo 4 san pham dau ra {bundle['stem']}")
                if release_tag:
                    existing_tags = {t["name"] for t in git_service.list_tags(resolved)}
                    if release_tag not in existing_tags:
                        git_service.create_tag(
                            resolved,
                            release_tag,
                            message=f"Bo 4 san pham dau ra da xac minh ({bundle['stem']})",
                        )

        # Step 6: Strict post-migration verification: re-hash EVERY original Asset.id & verify quota!
        p_after, c_after, _ = w.load()
        after_by_id = {a.id: a for a in c_after.assets}
        for orig_id, orig_sha in original_asset_hashes.items():
            if orig_id not in after_by_id:
                raise StudioError(f"Mất tài nguyên gốc sau di chuyển: {orig_id}")
            cur = after_by_id[orig_id]
            fp = w.path(cur.path)
            if not fp.is_file():
                raise StudioError(f"Tệp tài nguyên bị thiếu sau di chuyển: {cur.path}")
            actual_sha = _file_sha256(fp)
            if actual_sha != orig_sha or cur.sha256 != orig_sha:
                raise StudioError(f"SHA-256 bị thay đổi cho tài nguyên {orig_id} ({cur.path})")

        quota_after = dict(c_after.production.native_attempts)
        if quota_after != quota_before:
            raise StudioError(
                f"LỖI BẢO TOÀN HẠN MỨC: trước={quota_sum_before}, sau={sum(quota_after.values())}"
            )
        after = audit_workspace(resolved)

    return {
        "backup": backup_info,
        "before": before,
        "after": after,
        "removed_items_count": len(removed_items),
        "removed_items_sample": removed_items[:30],
        "renamed_assets_count": renamed_count,
        "original_assets_rehashed_ok": len(original_asset_hashes),
        "quota_preserved": {"before": quota_sum_before, "after": sum(quota_after.values())},
        "git_status": git_service.status(resolved) if init_git else None,
        "git_tags": git_service.list_tags(resolved) if init_git else [],
        "output_bundle": bundle_manifest,
    }
