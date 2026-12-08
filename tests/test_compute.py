import json

import pytest

from backend import captions, compute, media, storage
from backend.models import Asset, Line, Segment
from backend.tasks import Cancelled, Job


def test_device_selection_requires_matching_local_verification(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA", tmp_path)
    monkeypatch.setattr(compute, "cuda_root", lambda: tmp_path)
    monkeypatch.setattr(compute, "hardware", lambda: "test device, driver")
    monkeypatch.setattr(compute, "library_stamp", lambda: [1, 2])
    monkeypatch.setattr(compute, "version", lambda _: "tested")
    weights = tmp_path / "model.bin"
    weights.write_bytes(b"model")
    receipt = dict(
        hardware=compute.hardware(),
        model=str(weights),
        mtime_ns=weights.stat().st_mtime_ns,
        precision="float32",
        precisions=["float32"],
        ct2="tested",
        automatic=True,
        libraries=[1, 2],
        runtime=str(compute.cuda_root().resolve()),
    )
    (tmp_path / "compute-verification.json").write_text(
        json.dumps({"whisper": receipt})
    )
    assert compute.choice("whisper", weights, None)[:2] == ("cuda", "float32")
    storage.patch_prefs(whisper_device="cpu")
    assert compute.choice("whisper", weights, None)[:2] == ("cpu", "int8")
    storage.patch_prefs(whisper_device="cuda", whisper_precision="float16")
    with pytest.raises(storage.Waiting):
        compute.choice("whisper", weights, None)
    monkeypatch.setattr(compute, "hardware", lambda: "changed driver")
    with pytest.raises(storage.Waiting):
        compute.choice("whisper", weights, None)
    storage.patch_prefs(whisper_device="auto")
    assert compute.choice("whisper", weights, None)[:2] == ("cpu", "int8")


@pytest.mark.parametrize("allow,cancel", [(True, False), (False, False), (True, True)])
def test_cuda_failure_retry_and_cache(tmp_path, monkeypatch, allow, cancel):
    monkeypatch.setattr(storage, "DATA", tmp_path / "settings")
    root = tmp_path / "work"
    root.mkdir()
    w = storage.Workspace(root)
    w.create("Phòng học")
    cid = w.load()[0].chapters[0].id
    model = tmp_path / "model.bin"
    model.write_bytes(b"weights")
    monkeypatch.setattr(captions, "whisper_model", lambda: str(tmp_path))
    line = Line(text="Mở cửa.")
    path = w.path("audio/line.wav")
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"audio")

    def setup(p, c):
        c.chapters[cid].segments = [Segment(title="Lớp", lines=[line])]
        c.assets.append(
            Asset(
                title="Lời",
                path="audio/line.wav",
                source="import",
                category="narration",
                kind="audio",
                line_id=line.id,
                chapter_id=cid,
                duration_ms=1000,
                sha256=media.filehash(path),
            )
        )

    w.mutate(setup)
    req = dict(chapter_id=cid, line_id=line.id)
    job = Job(w, "align", req)
    calls = []
    monkeypatch.setattr(compute, "choice", lambda *args: ("cuda", "float32", allow))

    def process(args, *, cwd, stdin, line, **kwargs):
        params = json.loads(stdin)
        calls.append(params["device"])
        if params["device"] == "cuda":
            if cancel:
                job.cancel()
                job.check()
            return 1
        line(json.dumps(captions.match_script(params["text"], [])))
        return 0

    monkeypatch.setattr(job, "process", process)
    if cancel or not allow:
        with pytest.raises(Cancelled if cancel else storage.StudioError):
            captions.align(job, req)
        assert calls == ["cuda"]
    else:
        result = captions.align(job, req)
        assert result["compute"] == "cpu/int8" and calls == ["cuda", "cpu"]
        assert any("CPU" in text for text in job.data["events"])
        monkeypatch.setattr(compute, "choice", lambda *args: ("cpu", "int8", False))
        assert captions.align(job, req)["cached"]


def test_unqualified_vieneu_stays_on_cpu(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA", tmp_path)
    assert compute.choice("vieneu", None, None)[:2] == ("cpu", "fp32")
    storage.patch_prefs(vieneu_device="cuda")
    with pytest.raises(storage.Waiting):
        compute.choice("vieneu", None, None)


def test_explicit_whisper_acceleration_after_quality_tradeoff(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DATA", tmp_path)
    monkeypatch.setattr(compute, "verified", lambda *args: {
        "automatic": False, "precision": "int8_float16", "precisions": ["int8_float16"]
    })
    assert compute.choice("whisper", tmp_path, None)[:2] == ("cpu", "int8")
    storage.patch_prefs(whisper_device="cuda")
    assert compute.choice("whisper", tmp_path, None)[:2] == ("cuda", "int8_float16")


def test_insufficient_vram_reports_measured_requirement(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(storage, "DATA", tmp_path)
    (tmp_path / "compute-verification.json").write_text(
        json.dumps({"whisper": {"peak_vram_mib": 900}})
    )
    monkeypatch.setattr(
        compute.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout="450")
    )
    with pytest.raises(storage.Waiting, match="450.*900"):
        compute.check_capacity("whisper")
