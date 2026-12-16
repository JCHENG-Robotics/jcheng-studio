"""Navigation is public. API requests keep the original admission policy."""
import asyncio
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest

from app.dataset_review.entry import destination
from app.lan import application, thor_review
from app.review_intake.server import Handler


@pytest.mark.parametrize(("path", "search", "expected"), [
    ("/index.html", "", "/"),
    ("/review-workbench/shared.html", "dataset=a%26b&revision=r&task=42&key=drop",
     "/#/data-review?dataset=a%26b&revision=r&task=42&view=pool"),
    ("/review-workbench/index.html", "view=settings", "/#/data-review?view=delivery"),
    ("/review-workbench/old.review.html", "tab=database", "/#/data-review?view=catalog"),
    ("/qc-preview/shared.html", "batch=task-f", "/#/data-review?batch=task-f"),
    ("/capture-preview.html", "target=thor&next=https://invalid", "/#/capture-workbench?target=thor"),
    ("/data-analysis", "view=collection&target=a", "/#/capture-workbench?target=a"),
    ("/data-review/ckw", "episode=0&saved=t%2B1", "/#/data-review/ckw?episode=0&saved=t%2B1"),
    ("/devices/hiwonder.armpi-ultra/task", "", "/#/devices/hiwonder.armpi-ultra/task"),
    ("/review-workbench/api/shared-qc/state", "view=pool", None),
    ("/review-workbench/../index.html", "", None),
    ("//untrusted.example/", "target=thor", None),
])
def test_entry_mapping(path, search, expected):
    assert destination(path, search) == expected


def test_sidecar_only_redirects_local_ui(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_PUBLIC_ENDPOINT", "127.0.0.2:8021")
    handler = partial(Handler, settings=SimpleNamespace(assets=tmp_path))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as client:
                for method in ("GET", "HEAD"):
                    res = client.request(method, "/review-workbench/shared.html?view=mine&other=drop")
                    assert res.status_code == 307
                    assert res.headers["location"] == "http://127.0.0.2:8021/#/data-review?view=mine"
                    assert res.headers["cache-control"] == "no-store"
                    assert client.request(method, "/", headers={"Host": "example.org"}).status_code == 403
                assert client.post("/shared.html").status_code == 404
                assert client.get("/assets/%2e%2e/shared.html").status_code == 404
                assert client.get("/api/review-capabilities").json()["serverReview"]
        finally:
            server.shutdown()
            thread.join()


def test_lan_bookmark_login_and_cross_site_checks(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "ROOT", tmp_path)
    monkeypatch.setattr(thor_review, "REGISTRY", tmp_path / "registry")
    monkeypatch.setattr(thor_review, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(thor_review, "SNAPSHOT", tmp_path / "snapshot.json")
    monkeypatch.setenv("STUDIO_LAN_HOST", "127.0.0.3:8021,127.0.0.2:8021")
    monkeypatch.setenv("STUDIO_LAN_SUBNET", "127.0.0.0/8")
    monkeypatch.setenv("STUDIO_LAN_ACCOUNTS", str(tmp_path / "test.db"))
    monkeypatch.setenv("JCHENG_STUDIO_BACKEND_TOKEN", "fixture")
    (tmp_path / "index.html").write_text("<head></head>")
    monkeypatch.setattr(application.Settings, "from_env", lambda: SimpleNamespace(frontend_dist=tmp_path))
    studio = SimpleNamespace(state=SimpleNamespace(capture_targets={}))
    monkeypatch.setattr(application, "create_router_app", lambda settings: studio)
    monkeypatch.setenv("STUDIO_PUBLIC_ENDPOINT", "127.0.0.9:8021")
    with pytest.raises(ValueError, match="configured LAN listener"):
        application.create_app()
    monkeypatch.setenv("STUDIO_PUBLIC_ENDPOINT", "127.0.0.2:8021")
    app = application.create_app()

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            source = "http://127.0.0.1:18806"
            root = "http://127.0.0.2:8021/"
            assert (await client.get(source)).headers["location"] == root
            local = {"host": "localhost:18806"}
            assert (await client.get(source, headers=local)).headers["location"] == root
            assert (await client.get(source + "/api/health", headers=local)).status_code == 403
            assert (await client.head(source + "/data-collection?target=thor")).headers["location"] == (
                root + "#/capture-workbench?target=thor")
            headers = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate"}
            assert "browser.js" in (await client.get(root, headers=headers)).text
            assert (await client.get(root + "api/health", headers=headers)).status_code == 403
            assert (await client.get(root, headers={**headers, "Sec-Fetch-Dest": "iframe"})).status_code == 403
            assert (await client.get(root, headers={**headers, "Origin": source})).status_code == 403
            assert (await client.post(root, headers=headers)).status_code == 403
            assert (await client.get(root + "review-workbench/api/shared-qc/state")).status_code == 401
            assert (await client.get(root + "qc-preview/shared.html")).status_code == 307
            assert (await client.get(root + "api/auth/status")).json()["required"]
    asyncio.run(check())
