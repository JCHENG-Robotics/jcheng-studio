import asyncio
import json
import subprocess

from app.lan import thor_links


def test_thor_links_exposes_only_current_pair(monkeypatch):
    monkeypatch.setenv("STUDIO_THOR_SSH_HOST", "thor-test")
    rows = [
        {"ifname": "can_leader1", "operstate": "UP", "stats64": {"rx": {"packets": 12}}},
        {"ifname": "can_follower1", "operstate": "DOWN", "stats": {"tx": {"errors": 1}}},
        {"ifname": "can_leader2", "operstate": "UP"},
    ]

    def run(args, **options):
        assert args[-2:] == ["thor-test", "ip -j -s link show type can"]
        assert options["timeout"] == 6 and options["check"]
        return subprocess.CompletedProcess(args, 0, json.dumps(rows))

    monkeypatch.setattr(subprocess, "run", run)
    links = thor_links.read_links()["links"]
    assert set(links) == {"can_leader1", "can_follower1"}
    assert links["can_leader1"]["rx_packets"] == 12
    assert links["can_leader1"]["tx_errors"] is None
    assert links["can_follower1"]["state"] == "DOWN"
    assert links["can_follower1"]["tx_errors"] == 1


def test_link_read_is_shared_and_failed_poll_clears_old_sample(monkeypatch):
    calls = []

    def read():
        calls.append(True)
        if len(calls) == 1:
            return {"links": {}}
        raise subprocess.TimeoutExpired("ssh", 6)

    async def check():
        cache = thor_links.ThorLinks()
        assert await asyncio.gather(cache.get(), cache.get()) == [{"links": {}}] * 2
        cache.expires = 0
        assert await cache.get() is None
        assert await cache.get() is None
        assert len(calls) == 2

    monkeypatch.setattr(thor_links, "read_links", read)
    asyncio.run(check())


def test_thor_link_route_requires_local_admission_and_get(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import httpx
    from app.lan import application

    monkeypatch.setenv("STUDIO_LAN_HOST", "192.168.5.250:8021")
    monkeypatch.setenv("STUDIO_LAN_LOOPBACK_PORT", "18806")
    monkeypatch.setenv("STUDIO_LAN_SUBNET", "192.168.5.0/24")
    monkeypatch.setenv("STUDIO_THOR_SSH_HOST", "test")
    monkeypatch.setenv("JCHENG_STUDIO_BACKEND_TOKEN", "test")
    (tmp_path / "index.html").write_text("<head></head>")
    monkeypatch.setattr(application.Settings, "from_env", lambda: SimpleNamespace(frontend_dist=tmp_path))
    monkeypatch.setattr(application, "create_review", lambda: None)
    targets = {"thor": object()}
    studio = SimpleNamespace(state=SimpleNamespace(capture_targets=targets))
    monkeypatch.setattr(application, "create_router_app", lambda settings: studio)
    monkeypatch.setattr(thor_links, "read_links", lambda: {"links": {}})

    async def check():
        path = "/_studio-lan/thor-arm-links"
        for address in ("127.0.0.1:18806", "192.168.5.250:8021"):
            peer = "127.0.0.1" if address.startswith("127") else "192.168.5.10"
            transport = httpx.ASGITransport(app=application.create_app(), client=(peer, 5100))
            async with httpx.AsyncClient(transport=transport, base_url=f"http://{address}") as client:
                response = await client.get(path)
                assert response.json() == {"links": {}}
                assert "no-store" in response.headers["cache-control"]
                assert (await client.get(path, headers={"Origin": "http://example.org"})).status_code == 403
                assert (await client.post(path)).status_code == 405
        targets.clear()
        transport = httpx.ASGITransport(app=application.create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:18806") as client:
            assert (await client.get(path)).status_code == 503

    asyncio.run(check())
