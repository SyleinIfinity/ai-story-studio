"""Benchmark local Whisper devices on the current chapter's recorded lines."""

import argparse
import json
import statistics
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import captions, compute, storage
from scripts.benchmark_voices import errors


def measure(model, samples, device, precision):
    timings, scores = [], []
    peak_vram_mib = 0
    for take in range(4):
        start = time.perf_counter()
        edits = 0
        for path, text, language, names in samples:
            run = subprocess.run(
                [sys.executable, "-m", "backend.captions", model, str(path)],
                cwd=storage.APP,
                env=compute.gpu_environment() if device == "cuda" else None,
                input=json.dumps(
                    dict(
                        text=text,
                        language=language,
                        names=names,
                        device=device,
                        precision=precision,
                        measure_vram=device == "cuda",
                    )
                ),
                text=True,
                capture_output=True,
                timeout=240,
                check=True,
            )
            result = json.loads(run.stdout.splitlines()[-1])
            peak_vram_mib = max(peak_vram_mib, result.get("allocated_mib", 0))
            heard = "".join(word["text"] for word in result["recognized"])
            edits += errors(text, heard)["edits"]
        if take:
            timings.append(time.perf_counter() - start)
            scores.append(edits)
    return dict(seconds=statistics.median(timings), runs=timings, edits=max(scores), peak_vram_mib=peak_vram_mib)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument(
        "--apply", action="store_true", help="save qualified settings for this GPU"
    )
    args = parser.parse_args()
    root = storage.Workspace(args.workspace.resolve())
    project, content, _ = root.load()
    chapter_id = project.chapters[0].id
    assets = {
        a.line_id: a
        for a in content.assets
        if a.chapter_id == chapter_id and a.kind == "audio" and a.line_id
    }
    model = captions.whisper_model()
    if not model or not compute.hardware():
        parser.error("A local Whisper model and NVIDIA GPU are required.")
    samples = []
    for segment in content.chapters[chapter_id].segments:
        speakers = set(segment.characters) | {line.speaker for line in segment.lines}
        names = [p.name[:64] for p in content.characters if p.id in speakers][:8]
        for line in segment.lines:
            asset = assets.get(line.id)
            if asset and asset.duration_ms and asset.duration_ms <= 30000:
                samples.append(
                    (root.asset_path(asset), line.text, project.language, names)
                )
    samples = samples[:7]
    if len(samples) < 3:
        parser.error(
            "Provide a chapter with at least three recorded production lines of 30 seconds or less."
        )
    baseline = measure(model, samples, "cpu", "int8")
    print("CPU INT8", json.dumps(baseline), flush=True)
    allowed = []
    for precision in ("float32", "float16", "int8_float16"):
        try:
            result = measure(model, samples, "cuda", precision)
        except (subprocess.SubprocessError, ValueError, OSError):
            print("CUDA", precision, "failed", flush=True)
            continue
        print("CUDA", precision, json.dumps(result), flush=True)
        if (
            result["seconds"] * 1.15 < baseline["seconds"]
            and result["edits"] <= baseline["edits"]
            and result["peak_vram_mib"] > 0
        ):
            allowed.append((result["seconds"], precision, result["peak_vram_mib"]))
    if not args.apply:
        return
    path = Path(model) / "model.bin"
    allowed.sort()
    config_file = storage.DATA / "compute-verification.json"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    with storage.FileLock(config_file.with_suffix(".lock")):
        current = storage.read_json(config_file) if config_file.exists() else {}
        if allowed:
            current["whisper"] = dict(
                automatic=True,
                precision=allowed[0][1],
                precisions=[p for _, p, _ in allowed],
                peak_vram_mib=max(peak for _, _, peak in allowed),
                hardware=compute.hardware(),
                model=str(path.resolve()),
                mtime_ns=path.stat().st_mtime_ns,
                ct2=version("ctranslate2"),
                libraries=compute.library_stamp(),
                runtime=str(compute.cuda_root().resolve()),
            )
        else:
            current.pop("whisper", None)
        storage.atomic(config_file, storage.encode(current))
    print("Selected:", allowed[0][1] if allowed else "CPU INT8")


if __name__ == "__main__":
    main()
