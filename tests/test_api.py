import secrets
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend import agents, api, storage


@pytest.fixture
def client(monkeypatch, tmp_path):
    data = tmp_path / "data"
    for module in (storage, agents):
        monkeypatch.setattr(module, "DATA", data)
    monkeypatch.setattr(api, "ticket", secrets.token_urlsafe())
    monkeypatch.setattr(api, "workspace", None)
    monkeypatch.setattr(api, "lease", None)
    with TestClient(api.app, base_url=f"http://127.0.0.1:{api.port}") as c:
        yield c
    if api.lease:
        api.lease.release()


def unlock(c):
    c.headers["x-studio"] = "1"
    key = api.ticket
    response = c.post("/api/connect", json={"key": key})
    assert response.status_code == 200
    c.headers["x-studio-window"] = response.json()["window_key"]
    assert c.post("/api/connect", json={"key": key}).status_code == 403


def test_loopback_request_boundary(client):
    assert client.get("/api/home").status_code == 401
    unlock(client)
    assert client.get("/api/home", headers={"Host": "external.test"}).status_code == 403
    assert (
        client.post(
            "/api/pick",
            json={"kind": "folder"},
            headers={"Origin": "https://example.com"},
        ).status_code
        == 403
    )
    assert (
        client.get("/api/home", headers={"sec-fetch-site": "cross-site"}).status_code
        == 403
    )
    assert client.post("/api/open", json={"recent": "/tmp"}).status_code == 400
    assert (
        client.post("/api/create", json={"title": "Thử", "grant": "fake"}).status_code
        == 400
    )
    assert client.get("/api/work/read").status_code == 400


def test_project_lifecycle(client, tmp_path, monkeypatch):
    unlock(client)
    root = tmp_path / "project"
    root.mkdir()

    def choose(path, kind="folder"):
        monkeypatch.setattr(api, "choose", lambda k: str(path))
        return client.post("/api/pick", json={"kind": kind}).json()["grant"]

    body = {"grant": choose(root), "title": "Truyện mới", "sample": True}
    response = client.post("/api/create", json=body)
    assert response.status_code == 200, response.text
    work = response.json()
    client.headers["x-workspace"] = str(root)
    cid = work["project"]["chapters"][0]["id"]

    def save(doc):
        return client.post(
            "/api/work/save",
            json={k: doc[k] for k in ("revision", "project", "content")},
        )

    work["content"]["chapters"][cid]["manuscript"] = "Bản chỉnh sửa"
    assert save(work).status_code == 200
    assert save(work).status_code == 409
    imports = tmp_path / "existing.md"
    imports.write_text("Bản thảo nhập vào", encoding="utf-8")
    r = client.post(
        "/api/work/import/manuscript",
        json=dict(
            grant=choose(imports, "manuscript"),
            chapter_id=cid,
            revision=client.get("/api/work/revision").json()["revision"],
        ),
    )
    assert (
        r.status_code == 200
        and r.json()["content"]["chapters"][cid]["manuscript"] == "Bản thảo nhập vào"
    )
    backup = client.get("/api/work/versions").json()
    assert backup
    r = client.post(
        "/api/work/restore/" + backup[0]["id"], json={"revision": r.json()["revision"]}
    )
    assert r.status_code == 200
    dest = tmp_path / "exports"
    dest.mkdir()
    r = client.post("/api/work/copy/export", json={"grant": choose(dest)})
    with zipfile.ZipFile(r.json()["path"]) as z:
        assert {
            "project.json",
            "editing/timeline.json",
            "audio/audio-timeline.json",
        } <= set(z.namelist())
    dest = tmp_path / "copy"
    dest.mkdir()
    copy = client.post("/api/work/copy/duplicate", json={"grant": choose(dest)}).json()
    assert copy["project"]["id"] != work["project"]["id"]
    client.headers["x-workspace"] = str(dest)
    assert client.post("/api/work/close", json={}).status_code == 200
    assert (root / "project.json").exists()
    r = client.post("/api/open", json={"recent": str(root)})
    assert r.status_code == 200
    assert r.json()["project"]["id"] == work["project"]["id"]


def test_open_corrupt_manifest_offers_recovery(client, tmp_path, monkeypatch):
    unlock(client)
    root = tmp_path / "repair"
    root.mkdir()
    w = storage.Workspace(root).create("Khôi phục")
    p, c, _ = w.load()
    w.mutate(lambda p, c: setattr(c.metadata, "idea", "Phiên bản tiếp theo"))
    w.path("project.json").write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(api, "choose", lambda k: str(root))
    key = client.post("/api/pick", json={"kind": "folder"}).json()["grant"]
    response = client.post("/api/open", json={"grant": key})
    assert response.status_code == 422
    repair = response.json()
    assert w.path("project.json").read_text() == "{broken"
    response = client.post(
        "/api/repair",
        json={"grant": repair["repair"], "version": repair["versions"][0]["id"]},
    )
    assert response.status_code == 200 and response.json()["project"]["id"] == p.id
