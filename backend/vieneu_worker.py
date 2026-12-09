"""Local JSON-lines worker. Run only with the isolated official v3 Turbo SDK."""

import json
import os
import resource
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from vieneu import Vieneu


def emit(data):
    print("STUDIO " + json.dumps(data, ensure_ascii=False), flush=True)


def main():
    start = time.perf_counter()
    models = Path(os.environ["HF_HOME"])
    config = json.loads((models / "installation.json").read_text())
    folder = models / config["backbone"]
    engine = Vieneu(
        mode="v3turbo",
        backend="onnx",
        device="cpu",
        precision="fp32",
        backbone_repo=str(folder),
        onnx_dir=str(folder / "onnx_update"),
    )
    voices = dict((ident, label) for label, ident in engine.list_preset_voices())
    emit({"ready": True, "startup_s": time.perf_counter() - start, "voices": voices})
    for line in sys.stdin:
        req = json.loads(line)
        if req["voice"] not in voices:
            raise ValueError("Unknown preset")
        if req.get("seed") is not None:
            np.random.seed(int(req["seed"]) % (2**31 - 1))
        infer_kwargs = {}
        for k in ("temperature", "top_k", "top_p", "repetition_penalty", "max_chars", "phoneme_dict"):
            if req.get(k) is not None:
                infer_kwargs[k] = req[k]
        start = time.perf_counter()
        wave = engine.infer(text=req["text"], voice=req["voice"], **infer_kwargs)
        if (
            not wave.size
            or not np.isfinite(wave).all()
            or np.max(np.abs(wave)) < 0.0001
        ):
            raise ValueError("Invalid waveform")
        sf.write(req["path"], wave, engine.sample_rate, subtype="PCM_16")
        # Count only consecutive quiet frames at the edges, without editing the source.
        block = engine.sample_rate // 100
        active = np.flatnonzero(
            np.max(
                np.abs(wave[: wave.size // block * block].reshape(-1, block)), axis=1
            )
            > 0.006
        )
        emit(
            {
                "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "generation_s": time.perf_counter() - start,
                "leading_ms": int(active[0]) * 10 if active.size else 0,
                "trailing_ms": max(
                    0,
                    round(len(wave) * 1000 / engine.sample_rate)
                    - (int(active[-1]) + 1) * 10,
                )
                if active.size
                else 0,
            }
        )


if __name__ == "__main__":
    main()
