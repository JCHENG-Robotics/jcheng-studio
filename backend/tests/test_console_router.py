"""Console router: per-device logical backends, guarded switching and proxy."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.config import Settings
from app.console_config import ConsoleCatalogError, load_console_catalog
from app.domain.device_catalog import load_device_catalog
from app.router import create_router_app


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


def _router_client(settings: Settings, clock, consoles: Path) -> TestClient:
    app = create_router_app(settings=settings, consoles_path=consoles, clock=clock)
    return TestClient(app)


def test_consoles_and_devices_are_forwarded(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        payload = client.get("/api/consoles")
        assert payload.status_code == 200
        body = payload.json()
        assert body["active_device_id"] == "hiwonder.armpi-ultra"
        assert [item["device_id"] for item in body["consoles"]] == [
            "hiwonder.armpi-ultra",
            "agilex.piper-x",
            "rokae.ar5",
        ]
        devices = client.get("/api/devices")
        assert devices.status_code == 200
        assert devices.json()["active_device_id"] == "hiwonder.armpi-ultra"


def test_switch_changes_the_active_console(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        response = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert response.status_code == 200, response.text
        assert response.json()["active_device_id"] == "agilex.piper-x"
        assert response.json()["previous_device_id"] == "hiwonder.armpi-ultra"
        devices = client.get("/api/devices")
        assert devices.json()["active_device_id"] == "agilex.piper-x"
        piper = next(
            item for item in devices.json()["devices"] if item["id"] == "agilex.piper-x"
        )
        assert piper["active"] is True
        again = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert again.status_code == 200
        assert again.json()["previous_device_id"] == "agilex.piper-x"


def test_unknown_initial_console_is_a_startup_error(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with pytest.raises(ValueError, match="unknown console device"):
        create_router_app(
            settings=settings,
            consoles_path=consoles,
            initial_device="agilex.piper.x",
            clock=clock,
        )


def test_teleop_stop_is_not_fenced_by_device_context(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        # No X-Studio-Device / X-Studio-Context headers: a stop must still
        # reach the active child instead of returning DEVICE_CONTEXT_REQUIRED.
        response = client.post("/api/teleop/stop", json={"operator_id": "op"})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "SYSTEM_STOP_DISABLED"


def test_stale_read_is_rejected_after_console_switch(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        before = client.get("/api/consoles").json()
        old = {
            "X-Studio-Device": before["active_device_id"],
            "X-Studio-Context": before["context"],
        }
        assert client.get("/api/state", headers=old).status_code == 200
        switched = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert switched.status_code == 200
        stale = client.get("/api/state", headers=old)
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "DEVICE_CONTEXT_CHANGED"
        # A headless read without context headers keeps working.
        assert client.get("/api/state").status_code == 200


def test_unknown_console_is_rejected(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        response = client.post(
            "/api/active-device",
            json={"device_id": "vendor.unknown", "confirm": True},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "CONSOLE_NOT_FOUND"


def test_hardware_console_requires_confirmation(settings: Settings, clock) -> None:
    consoles = _write_consoles(
        settings.db_path.parent,
        [
            {"device_id": "hiwonder.armpi-ultra", "mode": "mock"},
            {"device_id": "agilex.piper-x", "mode": "hardware"},
        ],
    )
    with _router_client(settings, clock, consoles) as client:
        response = client.post(
            "/api/active-device", json={"device_id": "agilex.piper-x"}
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONSOLE_CONFIRM_REQUIRED"
        confirmed = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert confirmed.status_code == 200
        assert client.get("/api/devices").json()["active_device_id"] == "agilex.piper-x"


def test_local_ui_lease_blocks_a_switch(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    app = create_router_app(settings=settings, consoles_path=consoles, clock=clock)
    with TestClient(app) as client:
        service = app.state.router["children"]["hiwonder.armpi-ultra"].state.service
        lease = service.leases.acquire("router-test", 60)
        blocked = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "CONSOLE_BUSY"
        assert blocked.json()["error"]["details"]["reason"] == "LEASE_ACTIVE"
        service.leases.release(lease.lease_id, "router-test")
        allowed = client.post(
            "/api/active-device",
            json={"device_id": "agilex.piper-x", "confirm": True},
        )
        assert allowed.status_code == 200


def test_websocket_stream_is_proxied(settings: Settings, clock) -> None:
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        with client.websocket_connect("/api/ws/state") as websocket:
            payload = websocket.receive_json()
        assert isinstance(payload, dict)
        assert payload


def test_single_device_console_has_no_router_api(client) -> None:
    response = client.get("/api/consoles")
    assert response.status_code == 404


def test_console_catalog_validates_against_the_device_catalog(
    settings: Settings, tmp_path: Path
) -> None:
    device_catalog = load_device_catalog(settings.device_catalog_path)

    mock_with_gateway = _write_consoles(
        tmp_path,
        [{"device_id": "agilex.piper-x", "mode": "mock", "gateway_v1": True}],
    )
    with pytest.raises(ConsoleCatalogError):
        load_console_catalog(mock_with_gateway, device_catalog)

    replay_without_gateway = _write_consoles(
        tmp_path,
        [{"device_id": "agilex.piper-x", "mode": "hardware", "piper_replay": True}],
    )
    with pytest.raises(ConsoleCatalogError):
        load_console_catalog(replay_without_gateway, device_catalog)

    unknown_device = _write_consoles(
        tmp_path, [{"device_id": "vendor.unknown", "mode": "mock"}]
    )
    with pytest.raises(ConsoleCatalogError):
        load_console_catalog(unknown_device, device_catalog)

    duplicate = _write_consoles(
        tmp_path,
        [
            {"device_id": "hiwonder.armpi-ultra", "mode": "mock"},
            {"device_id": "hiwonder.armpi-ultra", "mode": "mock"},
        ],
    )
    with pytest.raises(ConsoleCatalogError):
        load_console_catalog(duplicate, device_catalog)

    legacy_on_other_device = _write_consoles(
        tmp_path,
        [
            {
                "device_id": "agilex.piper-x",
                "mode": "hardware",
                "legacy_gateway": True,
            }
        ],
    )
    with pytest.raises(ConsoleCatalogError):
        load_console_catalog(legacy_on_other_device, device_catalog)


def test_capture_target_survives_device_switch(settings: Settings, clock, monkeypatch) -> None:
    class Recorder:
        connected = False

        def status(self):
            return {"connected": self.connected, "mode": "recording" if self.connected else "idle"}

        def connect(self):
            self.connected = True
            return self.status()

    agx = Recorder()
    piper = Recorder()
    monkeypatch.setattr(
        "app.router.configured_targets",
        lambda timeout: {"titan-agx": agx, "orin-ti5robot": piper},
    )
    consoles = _mock_consoles(settings.db_path.parent)
    with _router_client(settings, clock, consoles) as client:
        targets = client.get("/api/capture/targets").json()
        assert client.post("/api/capture/connect?target=titan-agx").json()["connected"]
        assert client.get("/api/consoles").json()["active_device_id"] == "hiwonder.armpi-ultra"

        for device in ("rokae.ar5", "agilex.piper-x"):
            switched = client.post("/api/active-device", json={"device_id": device, "confirm": True})
            assert switched.status_code == 200, switched.text
            assert client.get("/api/capture/targets").json() == targets
            assert client.get("/api/capture/status?target=titan-agx").json()["connected"]
            assert not client.get("/api/capture/status?target=orin-ti5robot").json()["connected"]

        assert client.post("/api/capture/connect?target=unknown").status_code == 404


@pytest.mark.parametrize("gateway_configured", [False, True])
def test_switch_from_piper_without_reachable_gateway(
    settings: Settings, clock, monkeypatch, gateway_configured: bool
) -> None:
    if gateway_configured:
        monkeypatch.setenv("ARMPI_GATEWAY_V1_URL", "http://127.0.0.1:1")
    else:
        monkeypatch.delenv("ARMPI_GATEWAY_V1_URL", raising=False)
    consoles = _write_consoles(
        settings.db_path.parent,
        [
            {"device_id": "agilex.piper-x", "mode": "hardware", "gateway_v1": True, "piper_replay": True},
            {"device_id": "rokae.ar5", "mode": "mock"},
        ],
    )
    with _router_client(settings, clock, consoles) as client:
        piper = client.app.state.router["children"]["agilex.piper-x"]
        monkeypatch.setattr(
            piper.state.service, "piper_replay_status",
            lambda: {"enabled": True, "reachable": False},
        )
        result = client.post("/api/active-device", json={"device_id": "rokae.ar5", "confirm": True})
        # Whether or not a gateway URL is configured, an unreachable gateway
        # has no in-flight motion and must not block switching consoles.
        assert result.status_code == 200, result.text
        assert result.json()["active_device_id"] == "rokae.ar5"
