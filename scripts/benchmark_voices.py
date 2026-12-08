"""Compare local synthesis and actual Vietnamese ASR. Destination must be new."""

import json
from pathlib import Path
import subprocess
import sys
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import captions, vieneu
from backend.storage import APP
from types import SimpleNamespace
import numpy as np

SAMPLES = [
    (
        "narration",
        "Thiện Minh",
        "Đêm hôm ấy, Minh và Lan quay trở lại ngôi trường cũ. Vừa bước đến hành lang tầng hai, cả hai bất chợt nghe thấy tiếng phấn viết trên bảng, dù tất cả các phòng học đều đã khóa cửa.",
    ),
    ("minh", "Quang Sơn", "Lan, cậu có nghe thấy tiếng động gì không?"),
    ("lan", "Trúc Ly", "Tớ nghe thấy. Hình như có ai đó đang ở bên trong lớp học."),
    (
        "climax",
        "Thục Đoan",
        "Minh chết lặng. Trên bảng đen, hai cái tên vừa xuất hiện. Một là tên của Lan. Cái còn lại chính là tên của cậu.",
    ),
    (
        "pronunciation",
        "Ngọc Linh",
        "Ngày 12 tháng 5 năm 2026, Minh mở USB trong phòng AI. Lan nói: “Sáu sợi dây, chín chiếc chuông.” Khoan, khoan đã! Are you ready?",
    ),
]


def errors(reference, heard):
    src = [captions.normalized(m.group()) for m in captions.words(reference)]
    hyp = [captions.normalized(m.group()) for m in captions.words(heard)]
    dp = [(j, 0, j, 0) for j in range(len(hyp) + 1)]
    for i, x in enumerate(src, 1):
        row = [(i, i, 0, 0)]
        for j, y in enumerate(hyp, 1):
            a, b, c = dp[j], row[-1], dp[j - 1]
            z = int(x != y)
            row.append(
                min(
                    (a[0] + 1, a[1] + 1, a[2], a[3]),
                    (b[0] + 1, b[1], b[2] + 1, b[3]),
                    (c[0] + z, c[1], c[2], c[3] + z),
                )
            )
        dp = row
    d = dp[-1]
    return dict(
        tokens=len(src), edits=d[0], deletions=d[1], insertions=d[2], substitutions=d[3]
    )


def benchmark(out):
    out.mkdir(parents=True, exist_ok=False)
    records = []
    with vieneu.Worker(SimpleNamespace(check=lambda: None, proc=None)) as worker:
        for provider in ("vieneu", "espeak"):
            for idx, (name, preset, text) in enumerate(SAMPLES):
                path = out / f"{provider}-{name}.wav"
                start = time.monotonic()
                if provider == "vieneu":
                    meta = worker.speak(path, text, preset)
                    gen = meta["generation_s"]
                    startup = worker.startup_s
                    rss = meta.get("peak_rss_kib")
                else:
                    rssfile = out / "espeak-memory.txt"
                    subprocess.run(
                        [
                            sys.executable,
                            "-c",
                            "import sys,resource,runpy,pathlib; dst=sys.argv.pop();runpy.run_module('backend.speech',run_name='__main__');pathlib.Path(dst).write_text(str(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))",
                            str(path),
                            str(rssfile),
                        ],
                        input=json.dumps(
                            dict(text=text, language="vi", speed=1, pitch=50)
                        ),
                        text=True,
                        cwd=APP,
                        stdout=subprocess.DEVNULL,
                        check=True,
                    )
                    gen = time.monotonic() - start
                    startup = None
                    rss = int(rssfile.read_text().strip())
                with wave.open(str(path)) as f:
                    sr = f.getframerate()
                    samples = np.frombuffer(
                        f.readframes(f.getnframes()), dtype="<i2"
                    ).astype(float)
                    duration = len(samples) / sr
                blocks = samples[
                    : int(len(samples) // (sr // 100)) * (sr // 100)
                ].reshape(-1, sr // 100)
                records.append(
                    dict(
                        provider=provider,
                        sample=name,
                        voice=preset if provider == "vieneu" else "vi",
                        text=text,
                        path=path.name,
                        duration_s=duration,
                        generation_s=gen,
                        startup_s=startup,
                        rtf=gen / duration,
                        sample_rate=sr,
                        bytes=path.stat().st_size,
                        peak_rss_kib=rss,
                        clipped_samples=int((abs(samples) >= 32767).sum()),
                        quiet_fraction=float(
                            (np.max(np.abs(blocks), axis=1) < 196).mean()
                        ),
                    )
                )
                (out / "benchmark.json").write_text(
                    json.dumps(records, ensure_ascii=False, indent=2)
                )
                print(provider, name, round(gen, 2), flush=True)
    for row in records:
        r = subprocess.run(
            [
                sys.executable,
                "-m",
                "backend.captions",
                captions.whisper_model(),
                str(out / row["path"]),
            ],
            input=json.dumps(dict(text=row["text"], language="Tiếng Việt")),
            text=True,
            capture_output=True,
            check=True,
        )
        al = json.loads(r.stdout)
        heard = "".join(q["text"] for q in al["recognized"]).strip()
        row.update(
            transcript=heard,
            **errors(row["text"], heard),
            words=al["recognized"],
            differences=al["differences"],
        )
        (out / "benchmark.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2)
        )
    # Turbo has no native rate control. Export comparable studio playback-speed auditions via FFmpeg.
    for speed in (0.9, 1.1):
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(out / "vieneu-minh.wav"),
                "-af",
                f"atempo={speed}",
                str(out / f"vieneu-minh-{speed}x.wav"),
            ],
            check=True,
        )


if __name__ == "__main__":
    benchmark(Path(sys.argv[1]).resolve())
