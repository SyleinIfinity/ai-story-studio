"""One isolated offline VieNeu process per synthesis task."""

import json
import os
import subprocess
import threading
from pathlib import Path

from . import compute
from .storage import APP, StudioError, Waiting


def paths():
    base = Path.home() / ".local/share/AIStoryStudio"
    runtime = Path(
        os.environ.get("STORY_STUDIO_VIENEU_RUNTIME", base / "providers/vieneu-tts")
    )
    root = Path(
        os.environ.get("STORY_STUDIO_VIENEU_MODELS", base / "models/vieneu-tts")
    )
    return runtime / ".venv/bin/python", root


def installed():
    python, root = paths()
    try:
        info = json.loads((root / "installation.json").read_text())
        graph = root / info["backbone"] / "onnx_update"
        codec = root / info["codec"]
        files = [
            graph / name
            for name in (
                "config.json",
                "tokenizer.json",
                "vieneu_v3_heads.npz",
                "vieneu_prefill.onnx",
                "vieneu_decode_step.onnx",
                "vieneu_acoustic_cached.onnx",
                "vieneu_backbone_shared.data",
            )
        ]
        files += [
            codec / name
            for name in (
                "moss_audio_tokenizer_decode_full.onnx",
                "moss_audio_tokenizer_decode_shared.data",
                "moss_audio_tokenizer_decode_step.onnx",
                "moss_audio_tokenizer_encode.onnx",
                "moss_audio_tokenizer_encode.data",
                "codec_browser_onnx_meta.json",
            )
        ]
        if (
            python.is_file()
            and isinstance(info.get("version"), str)
            and isinstance(info.get("voices"), dict)
            and info["voices"]
            and all(f.is_file() and f.stat().st_size for f in files)
        ):
            return info
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {}


class Worker:
    def __init__(self, job):
        self.job = job
        self.proc = None
        self.info = installed()
        self.startup_s = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.proc:
            self.proc.stdin.close()
            if self.proc.poll() is None:
                self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc.stdout.close()
            self.job.proc = None

    def receive(self):
        proc = self.proc
        timer = threading.Timer(240, proc.kill)
        timer.start()
        try:
            for line in proc.stdout:
                self.job.check()
                if line.startswith("STUDIO "):
                    return json.loads(line[7:])
            self.job.check()
            raise StudioError(
                "VieNeu đã dừng hoặc quá thời gian. Kiểm tra mô hình và bộ nhớ máy."
            )
        finally:
            timer.cancel()

    def speak(self, path, text, voice, **options):
        if not self.info:
            raise Waiting("Chưa cài đủ VieNeu v3 Turbo và mô hình cục bộ.")
        if voice not in self.info["voices"]:
            raise Waiting("Hãy gán giọng VieNeu cho từng người nói trong Tạo âm thanh.")
        self.job.check()
        if not self.proc:
            compute.choice("vieneu", None, self.job)
            exe, models = paths()
            env = dict(
                os.environ,
                HF_HOME=str(models),
                HF_HUB_OFFLINE="1",
                TRANSFORMERS_OFFLINE="1",
                HF_HUB_DISABLE_TELEMETRY="1",
                PYTHONNOUSERSITE="1",
            )
            self.proc = subprocess.Popen(
                [str(exe), "-I", str(APP / "backend/vieneu_worker.py")],
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf8",
                start_new_session=True,
            )
            self.job.proc = self.proc
            self.job.check()
            self.startup_s = self.receive()["startup_s"]
        payload = dict(text=text, voice=voice, path=str(path))
        for k in ("temperature", "top_k", "top_p", "repetition_penalty", "max_chars", "phoneme_dict", "seed"):
            if options.get(k) is not None:
                payload[k] = options[k]
        try:
            self.proc.stdin.write(json.dumps(payload) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            self.job.check()
            raise StudioError("Tiến trình VieNeu đã dừng.") from None
        return {
            **self.receive(),
            "voice": voice,
            "model": "VieNeu-TTS-v3-Turbo",
            "precision": "fp32",
            "compute": "cpu/fp32",
            "sdk": self.info["version"],
            **({k: payload[k] for k in ("temperature", "top_k", "top_p", "repetition_penalty", "seed") if k in payload}),
        }
