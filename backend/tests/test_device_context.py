"""Device-context fencing for router writes and the explicit device stop."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.router import DEVICE_HEADER, CONTEXT_HEADER, create_router_app


def _write_consoles(tmp_path: Path, consoles: list[dict]) -> Path:
    path = tmp_path / "consoles.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "default_device": consoles[0]["device_id"],
                "consoles": consoles,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def _mock_consoles(tmp_path: Path) -> Path:
    return _write_consoles(
        tmp_path,
        [
            {"device_id": "hiwonder.armpi-ultra", "mode": "mock"},
            {"device_id": "agilex.piper-x", "mode": "mock"},
            {"device_id": "rokae.ar5", "mode": "mock"},
        ],
    )


def _app(settings: Settings, clock, tmp_path: Path):
    return create_router_app(
        settings=settings, consoles_path=_mock_consoles(tmp_path), clock=clock
    )


def _context(client: TestClient) -> tuple[str, str]:
    payload = client.get("/api/consoles").json()
    return payload["active_device_id"], payload["context"]


def _headers(device: str, context: str) -> dict[str, str]:
    return {DEVICE_HEADER: device, CONTEXT_HEADER: context}


def test_consoles_expose_a_restart_safe_context(settings, clock, tmp_path) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        body = client.get("/api/consoles").json()
        assert body["context"]
        epoch, generation = body["context"].split(":")
        assert len(epoch) == 32
        assert generation == "0"
        assert app.state.router["epoch"] == epoch


def test_write_without_context_is_rejected_before_the_child(
    settings, clock, tmp_path
) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        child = app.state.router["children"]["hiwonder.armpi-ultra"]
        assert child.state.service.leases.snapshot() is None
        response = client.post(
            "/api/control/acquire", json={"session_id": "stale-tab"}
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "DEVICE_CONTEXT_REQUIRED"
        assert child.state.service.leases.snapshot() is None


def test_stale_context_after_switch_cannot_reach_the_new_device(
    settings, clock, tmp_path
) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        old_device, old_context = _context(client)
        switched = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert switched.status_code == 200, switched.text
        new_device, new_context = _context(client)
        assert (new_device, new_context) != (old_device, old_context)

        stale = client.post(
            "/api/control/acquire",
            json={"session_id": "stale-tab"},
            headers=_headers(old_device, old_context),
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "DEVICE_CONTEXT_CHANGED"
        assert stale.json()["error"]["details"]["active_device_id"] == "agilex.piper-x"

        for child in app.state.router["children"].values():
            assert child.state.service.leases.snapshot() is None


def test_current_context_is_forwarded_to_the_active_child(
    settings, clock, tmp_path
) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        device, context = _context(client)
        accepted = client.post(
            "/api/control/acquire",
            json={"session_id": "current-tab"},
            headers=_headers(device, context),
        )
        assert accepted.status_code == 200, accepted.text
        child = app.state.router["children"][device]
        snapshot = child.state.service.leases.snapshot()
        assert snapshot and snapshot["session_id"] == "current-tab"


def test_device_stop_targets_the_named_console_not_the_active_one(
    settings, clock, tmp_path
) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        calls: list[dict[str, Any]] = []

        def fake_stop(*, operator_id: str, reason: str = "") -> dict[str, Any]:
            calls.append({"operator_id": operator_id, "reason": reason})
            return {
                "requested": True,
                "accepted": True,
                "latency_ms": 1,
                "status_code": 200,
            }

        target = app.state.router["children"]["agilex.piper-x"]
        active = app.state.router["children"]["hiwonder.armpi-ultra"]
        target.state.service.system_stop = fake_stop  # type: ignore[method-assign]
        active.state.service.system_stop = fake_stop  # type: ignore[method-assign]

        # No context headers: the target is explicit in the path. The active
        # console is still ArmPi, but the stop goes to PiPER X.
        response = client.post(
            "/api/devices/agilex.piper-x/stop",
            json={"operator_id": "tester", "reason": "explicit target"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["device_id"] == "agilex.piper-x"
        assert body["stop_requested"] is True
        assert body["layers"] == {
            "requested": True,
            "gateway_accepted": True,
            "physical_validated": False,
        }
        assert calls == [{"operator_id": "tester", "reason": "explicit target"}]
        assert app.state.router["active"] == "hiwonder.armpi-ultra"


def test_device_stop_unknown_target_is_rejected(settings, clock, tmp_path) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/api/devices/vendor.unknown/stop",
            json={"operator_id": "tester"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "CONSOLE_NOT_FOUND"


def test_websocket_with_a_stale_context_is_closed(settings, clock, tmp_path) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        device, context = _context(client)
        with client.websocket_connect(f"/api/ws/state?context={context}") as socket:
            payload = socket.receive_json()
            assert "joints" in payload
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/api/ws/state?context=deadbeef:0"
            ) as socket:
                socket.receive_json()
        assert device == "hiwonder.armpi-ultra"


def test_websocket_closes_after_a_switch(settings, clock, tmp_path) -> None:
    app = _app(settings, clock, tmp_path)
    with TestClient(app) as client:
        _, context = _context(client)
        with client.websocket_connect(f"/api/ws/state?context={context}") as socket:
            assert "joints" in socket.receive_json()
            switched = client.post(
                "/api/active-device",
                json={"device_id": "agilex.piper-x", "confirm": True},
            )
            assert switched.status_code == 200
            with pytest.raises(WebSocketDisconnect):
                for _ in range(10):
                    socket.receive_json()

def test_router_auth_session_is_not_proxied_to_a_child(settings, clock, tmp_path) -> None:
    app = create_router_app(
        settings=replace(settings, api_token="router-secret"),
        consoles_path=_mock_consoles(tmp_path),
        clock=clock,
    )
    with TestClient(app) as client:
        assert client.get("/api/consoles").status_code == 401
        # /api/auth/* belongs to the router boundary and must not be forwarded
        # to a child that has no token.
        login = client.post(
            "/api/auth/session", json={"token": "router-secret"}
        )
        assert login.status_code == 200, login.text
        consoles = client.get("/api/consoles")
        assert consoles.status_code == 200
        payload = consoles.json()
        acquired = client.post(
            "/api/control/acquire",
            json={"session_id": "router-auth"},
            headers={
                DEVICE_HEADER: payload["active_device_id"],
                CONTEXT_HEADER: payload["context"],
                "Origin": "http://testserver",
            },
        )
        assert acquired.status_code == 200, acquired.text
