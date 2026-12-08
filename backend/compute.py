"""Select offline compute using acceptance results from this machine."""

import json
import os
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import storage

CPU = {"vieneu": "fp32", "whisper": "int8"}
DEFAULTS = {
    "vieneu_device": "auto",
    "whisper_device": "auto",
    "gpu_fallback": False,
    "whisper_precision": "auto",
}


def cuda_root():
    return Path(
        os.environ.get(
            "STORY_STUDIO_CUDA_RUNTIME",
            Path.home() / ".local/share/AIStoryStudio/providers/cuda12-bench",
        )
    )


def cuda_site():
    return (
        cuda_root()
        / f"venv/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    )


def library_stamp():
    nvidia = cuda_site() / "nvidia"
    try:
        return [p.stat().st_mtime_ns for p in (
            nvidia / "cublas/lib/libcublas.so.12", nvidia / "cudnn/lib/libcudnn.so.9"
        )]
    except OSError:
        return None


def gpu_environment():
    libraries = sorted(
        str(p) for p in (cuda_site() / "nvidia").glob("*/lib") if p.is_dir()
    )
    return {
        **os.environ,
        "LD_LIBRARY_PATH": os.pathsep.join(
            filter(None, [*libraries, os.environ.get("LD_LIBRARY_PATH")])
        ),
    }


def hardware():
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "-i",
                "0",
                "--query-gpu=uuid,driver_version",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def verified(engine, model_file):
    if engine != "whisper" or not model_file:
        return None
    try:
        receipt = json.loads((storage.DATA / "compute-verification.json").read_text())
        row = receipt[engine]
        if not isinstance(row, dict):
            return None
        file = Path(model_file)
        if (
            row["model"] != str(file.resolve())
            or row["mtime_ns"] != file.stat().st_mtime_ns
            or row["hardware"] != hardware()
            or not row["hardware"]
            or row["runtime"] != str(cuda_root().resolve())
            or not row.get("libraries")
            or row["libraries"] != library_stamp()
            or not isinstance(row.get("precisions"), list)
            or row.get("precision") not in row["precisions"]
        ):
            return None
        if not cuda_root().is_dir():
            return None
        if (
            row["ct2"] == version("ctranslate2")
            and row["precision"] in ("float32", "float16", "int8_float16")
        ):
            return {
                "precision": row["precision"],
                "automatic": row.get("automatic") is True,
                "precisions": [
                    x
                    for x in row["precisions"]
                    if x in ("float32", "float16", "int8_float16")
                ],
            }
    except (OSError, KeyError, ValueError, TypeError, PackageNotFoundError):
        pass
    return None


def choice(engine, model_file, job):
    preferences = storage.prefs()
    requested = preferences.get(engine + "_device", "auto")
    allow_fallback = preferences.get("gpu_fallback", False)
    if requested != "cpu":
        row = verified(engine, model_file)
        if row:
            if requested == "auto" and not row["automatic"]:
                return "cpu", CPU[engine], allow_fallback
            precision = preferences.get(engine + "_precision", "auto")
            if precision == "auto":
                precision = row["precision"]
            if precision not in row["precisions"]:
                raise storage.Waiting(
                    "Độ chính xác CUDA đã chọn chưa được kiểm thử trên máy này."
                )
            return "cuda", precision, allow_fallback
        if requested == "cuda":
            if not allow_fallback:
                raise storage.Waiting(
                    "Chưa có cấu hình CUDA đã kiểm thử trên máy này. Hãy chọn CPU."
                )
            notify_cpu(job, "CUDA chưa khả dụng. Đang dùng CPU theo cài đặt.")
    return "cpu", CPU[engine], allow_fallback


def check_capacity(engine):
    """Admit a new worker when the recorded peak still fits available VRAM."""
    try:
        receipt = storage.read_json(storage.DATA / "compute-verification.json")
        needed = int(receipt[engine]["peak_vram_mib"])
        if needed <= 0:
            return
        query = subprocess.run(
            [
                "nvidia-smi",
                "-i",
                "0",
                "--query-gpu=memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        free = int(query.stdout.strip())
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        return  # The worker still verifies actual CUDA initialization.
    if free < needed:
        raise storage.Waiting(f"CUDA còn {free} MiB VRAM, lần đo cần {needed} MiB.")


def notify_cpu(job, reason):
    job.used_cpu_fallback = True
    job.update(reason, event=True)
