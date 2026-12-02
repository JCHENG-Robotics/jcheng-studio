"""T05 / STD-001 + STD-002: fail-closed switching and atomic switch/WS binding."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import DEFAULT_CONSOLES, DEFAULT_MAPPING, Settings
from app.domain.enums import Mode
from app.router import _busy_reason, create_router_app

ROOT = Path(__file__).resolve().parents[2]


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        mode=Mode.MOCK,
        robot_id="armpi-t05",
        bind_host="127.0.0.1",
        port=0,
        db_path=tmp_path / "studio.db",
        mapping_path=DEFAULT_MAPPING,
        frontend_dist=tmp_path / "no-dist",
        log_level="WARNING",
        hardware_motion_enabled=False,
        session_db_path=tmp_path / "sessions.db",
        session_export_dir=tmp_path / "exports",
        piper_replay_trajectory_dir=tmp_path / "piper-trajectories",
        device_catalog_path=ROOT / "configs/devices/catalog.yaml",
        takeover_config_path=ROOT / "configs/takeover.yaml",
        urdf_path=ROOT / "backend/tests/fixtures/armpi_ultra_test.urdf",
        visual_model_path=ROOT / "configs/visual_model.yaml",
    )


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "ARMPI_GATEWAY_V1_URL",
        "ARMPI_GATEWAY_V1_TOKEN",
        "ARMPI_GATEWAY_V1_CONTRACT_HASH",
        "JCHENG_CAPTURE_URL",
        "JCHENG_CAPTURE_TOKEN",
        "ARMPI_GATEWAY_URL",
        "ARMPI_GATEWAY_TOKEN",
        "ARMPI_CAMERA_GATEWAY_URL",
        "ARMPI_CAMERA_GATEWAY_TOKEN",
        "ARMPI_CONSOLE_DEVICE",
        "ARMPI_DEVICE",
    ):
        monkeypatch.delenv(var, raising=False)


def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    return create_router_app(
        _settings(tmp_path),
        consoles_path=DEFAULT_CONSOLES,
        initial_device="agilex.piper-x",
    )


def _switch(client: TestClient, device: str) -> Any:
    return client.post(
        "/api/active-device", json={"device_id": device, "confirm": True}
    )


def _healthy_idle(monkeypatch, child) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        child.state.service,
        "piper_replay_status",
        lambda: {
            "enabled": True,
            "reachable": True,
            "safety": {"state": "IDLE", "stop_latched": False},
            "capture_connected": False,
        },
    )


def test_std001_probe_exception_is_busy(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        child = app.state.router["children"]["agilex.piper-x"]
        console = app.state.router["consoles"]["agilex.piper-x"]

        def broken() -> dict[str, Any]:
            raise RuntimeError("injected status probe exception")

        monkeypatch.setattr(child.state.service, "piper_replay_status", broken)
        assert _busy_reason(console, child) == "STATUS_UNKNOWN"
        response = _switch(client, "rokae.ar5")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONSOLE_BUSY"
        assert response.json()["error"]["details"]["reason"] == "STATUS_UNKNOWN"
        assert app.state.router["active"] == "agilex.piper-x"


def test_std001_unreachable_is_busy(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        child = app.state.router["children"]["agilex.piper-x"]
        console = app.state.router["consoles"]["agilex.piper-x"]
        monkeypatch.setattr(
            child.state.service,
            "piper_replay_status",
            lambda: {"enabled": True, "reachable": False},
        )
        assert _busy_reason(console, child) == "STATUS_UNKNOWN"
        response = _switch(client, "rokae.ar5")
        assert response.status_code == 409
        assert response.json()["error"]["details"]["reason"] == "STATUS_UNKNOWN"
        assert app.state.router["active"] == "agilex.piper-x"


def test_std001_malformed_unknown_status_is_busy(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        child = app.state.router["children"]["agilex.piper-x"]
        monkeypatch.setattr(
            child.state.service,
            "piper_replay_status",
            lambda: {"enabled": True, "reachable": True, "safety": {}},
        )
        response = _switch(client, "rokae.ar5")
        assert response.status_code == 409
        assert response.json()["error"]["details"]["reason"] == "STATUS_UNKNOWN"
        assert app.state.router["active"] == "agilex.piper-x"


def test_std001_healthy_idle_switch_allowed(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        child = app.state.router["children"]["agilex.piper-x"]
        monkeypatch.setattr(
            child.state.service,
            "piper_replay_status",
            lambda: {
                "enabled": True,
                "reachable": True,
                "safety": {"state": "IDLE", "stop_latched": False},
                "capture_connected": False,
            },
        )
        response = _switch(client, "rokae.ar5")
        assert response.status_code == 200
        assert response.json()["active_device_id"] == "rokae.ar5"
        assert app.state.router["active"] == "rokae.ar5"


def test_std001_confirm_does_not_bypass_busy(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        child = app.state.router["children"]["agilex.piper-x"]
        monkeypatch.setattr(
            child.state.service,
            "piper_replay_status",
            lambda: {
                "enabled": True,
                "reachable": True,
                "safety": {"state": "STOP_LATCHED", "stop_latched": True},
            },
        )
        for confirm in (False, True):
            response = client.post(
                "/api/active-device",
                json={"device_id": "rokae.ar5", "confirm": confirm},
            )
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "CONSOLE_BUSY"


def test_std002_switch_and_acquire_are_serialized(tmp_path, monkeypatch) -> None:
    import asyncio
    import httpx

    app = _app(tmp_path, monkeypatch)
    after_check = threading.Event()
    release_switch = threading.Event()
    from app import router as router_mod

    original = router_mod._busy_reason

    def paused(console, child):  # type: ignore[no-untyped-def]
        result = original(console, child)
        after_check.set()
        assert release_switch.wait(3.0)
        return result

    monkeypatch.setattr(router_mod, "_busy_reason", paused)
    with TestClient(app):
        current_child = app.state.router["children"]["agilex.piper-x"]
        _healthy_idle(monkeypatch, current_child)
        old_service = current_child.state.service
        new_service = app.state.router["children"]["rokae.ar5"].state.service

        async def scenario() -> tuple[int, int]:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                switch_task = asyncio.create_task(
                    client.post(
                        "/api/active-device",
                        json={"device_id": "rokae.ar5", "confirm": True},
                    )
                )
                assert await asyncio.to_thread(after_check.wait, 3.0)
                acquire_task = asyncio.create_task(
                    client.post(
                        "/api/control/acquire",
                        json={"session_id": "concurrent-operator"},
                    )
                )
                await asyncio.sleep(0.2)
                assert not acquire_task.done(), "acquire must wait for switch"
                assert old_service.leases.owner() is None
                release_switch.set()
                switch_response = await switch_task
                acquire_response = await acquire_task
                return switch_response.status_code, acquire_response.status_code

        try:
            switch_status, acquire_status = asyncio.run(scenario())
        finally:
            release_switch.set()

    assert switch_status == 200
    assert acquire_status == 200
    assert app.state.router["active"] == "rokae.ar5"
    assert old_service.leases.owner() is None
    assert new_service.leases.owner() == "concurrent-operator"


def test_std002_old_websocket_closes_after_switch(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        _healthy_idle(
            monkeypatch, app.state.router["children"]["agilex.piper-x"]
        )
        with client.websocket_connect("/api/ws/state") as ws:
            first = ws.receive_json()
            assert "mode" in first
            assert _switch(client, "rokae.ar5").status_code == 200
            with pytest.raises(WebSocketDisconnect):
                for _ in range(5):
                    ws.receive_json()

        # A fresh connection is bound to the new active device.
        with client.websocket_connect("/api/ws/state") as ws:
            assert "mode" in ws.receive_json()
