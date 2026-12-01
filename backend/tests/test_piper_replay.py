"""PiPER replay relay tests against a loopback mock gateway.

The Studio holds no lease authority and never opens a CAN device. These tests
pin the two intent calls, the auto-requested short lease (and its release),
the operator-supplied lease passthrough, the preview token, the confirmation
phrase and the unknown outcome.
"""

from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from app.adapters.gateway_v1 import EXPECTED_CONTRACT_HASH
from app.adapters.mock import MockRobotAdapter
from app.config import Settings
from app.domain.enums import Mode
from app.errors import ServiceError
from app.main import create_app
from app.persistence.store import EventStore
from app.service import RobotService

TOKEN = "piper-replay-token"
JOINTS = ["joint1", "joint2", "joint3", "joint4", "joint5", "joint6"]
SAFETY = {
    "header": {"stamp": "2026-11-29T00:00:00Z", "frame_id": "base_link"},
    "seq": 1,
    "state": "ARMED_IDLE",
    "stop_latched": False,
    "violation_codes": [],
    "violations": [],
    "config_hash": "sha256:config",
    "profile_hash": "sha256:profile",
    "last_valid_state_at": "2026-11-29T00:00:00Z",
}
STATE = {
    "header": {"stamp": "2026-11-29T00:00:00Z", "frame_id": "base_link"},
    "seq": 1,
    "source": "jcheng_hardware",
    "fresh": True,
    "joint_names": JOINTS,
    "positions": [0.0] * 6,
    "velocities": [0.0] * 6,
    "gripper_position": 0.0,
    "base_duty": [0.0, 0.0, 0.0, 0.0],
    "battery_voltage": 0.0,
    "profile_hash": "sha256:profile",
    "truth": "measured",
    "verification": "bus",
}
CONTRACT = {
    "major": 0,
    "minor": 3,
    "patch": 0,
    "contract_hash": EXPECTED_CONTRACT_HASH,
}
TRAJECTORY = {
    "schema_version": 1,
    "id": "smoke",
    "name": "smoke",
    "joint_names": JOINTS,
    "unit": "rad",
    "points": [
        {"positions": [0.0] * 6, "time_from_start": 0.0},
        {"positions": [0.0349, 0.0, 0.0, 0.0, 0.0, 0.0], "time_from_start": 2.0},
    ],
    "point_count": 2,
    "duration_s": 2.0,
    "source": {"kind": "smoke_plan", "dataset": "", "episode": None, "task": "", "unit": "rad"},
    "points_sha256": "sha256:points",
}


class _GatewayHandler(BaseHTTPRequestHandler):
    server_version = "MockPiperGateway/1.0"

    def log_message(self, *args: object) -> None:
        return

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, body: dict | None = None) -> None:
        self.server.requests.append(  # type: ignore[attr-defined]
            {"method": self.command, "path": urlsplit(self.path).path, "body": body}
        )

    def _handle(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        self._record(body)
        path = urlsplit(self.path).path
        if path == "/v1/contract":
            self._send(200, {"contract": CONTRACT, "profile_hash": "sha256:profile", "system_version": "0.1.0"})
            return
        if path == "/v1/state":
            self._send(200, STATE)
            return
        if path == "/v1/safety":
            self._send(200, SAFETY)
            return
        if path == "/v1/health":
            self._send(200, {"status": "ok", "contract": CONTRACT, "safety": SAFETY})
            return
        if path == "/v1/leases" and self.command == "POST":
            lease_error = getattr(self.server, "lease_error", None)
            if lease_error is not None:
                status, payload = lease_error
                self._send(status, payload)
                return
            issues = len(
                [item for item in self.server.requests if item["path"] == "/v1/leases"]
            )
            self._send(
                200,
                {"lease_id": f"lease-auto-{issues}",
                 "holder": (body or {}).get("holder", ""),
                 "scope": (body or {}).get("scope", "arm"),
                 "mode": "exclusive",
                 "priority": (body or {}).get("priority", 100),
                 "deadman_required": True,
                 "deadman_ms": (body or {}).get("deadman_ms", 0),
                 "issued_at": "2026-11-29T00:00:00Z",
                 "expires_at": "2026-11-29T00:01:00Z"},
            )
            return
        if path.startswith("/v1/leases/") and self.command == "DELETE":
            lease_id = path.rsplit("/", 1)[-1]
            released = lease_id not in getattr(self.server, "unreleased", set())
            self._send(200, {"released": released})
            return
        if path == "/v1/motion/validate":
            self._send(
                200,
                {"approved": True, "reason_code": "OK", "violations": [],
                 "report": {}, "validation_id": "val-test",
                 "expires_at": "2026-11-29T00:00:30Z"},
            )
            return
        if path == "/v1/motion/execute":
            outcome = getattr(self.server, "outcome", "COMPLETED")
            self._send(
                200,
                {"intent_id": (body or {}).get("intent_id", "intent-x"),
                 "outcome": outcome,
                 "reason_code": "OK" if outcome == "COMPLETED" else "MOTION_OUTCOME_UNKNOWN",
                 "message": "mock gateway",
                 "safety": SAFETY,
                 "measured_positions": [0.0349, 0.0, 0.0, 0.0, 0.0, 0.0],
                 "bus_verified": outcome == "COMPLETED",
                 "calibration_invalidated": False,
                 "completed_at": "2026-11-29T00:00:02Z",
                 "evidence_id": "ev-test"},
            )
            return
        self._send(404, {"error": {"code": "NOT_FOUND", "message": f"no route {path}"}})

    do_GET = _handle  # noqa: N815
    do_POST = _handle  # noqa: N815
    do_DELETE = _handle  # noqa: N815


@pytest.fixture()
def gateway():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _GatewayHandler)
    server.requests = []  # type: ignore[attr-defined]
    server.outcome = "COMPLETED"  # type: ignore[attr-defined]
    server.lease_error = None  # type: ignore[attr-defined]
    server.unreleased = set()  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _service(settings: Settings, mapping, clock, gateway, **overrides) -> RobotService:
    url = f"http://127.0.0.1:{gateway.server_address[1]}"
    replay_settings = replace(
        settings,
        mode=Mode.HARDWARE,
        device_id="agilex.piper-x",
        gateway_v1_url=url,
        gateway_v1_token=TOKEN,
        piper_replay_enabled=True,
        piper_replay_trajectory_dir=Path(settings.db_path).parent / "piper-trajectories",
        system_stop_enabled=True,
        **overrides,
    )
    adapter = MockRobotAdapter(mapping, clock=clock)
    store = EventStore(replay_settings.db_path)
    return RobotService(replay_settings, mapping, adapter, store, clock=clock)


def test_status_trajectories_validate_execute(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        status = service.piper_replay_status()
        assert status["enabled"] is True
        assert status["reachable"] is True
        assert status["contract_hash"] == EXPECTED_CONTRACT_HASH

        service.piper_replay_import(TRAJECTORY)
        listing = service.piper_replay_trajectories()
        assert listing["items"][0]["id"] == "smoke"

        preview = service.piper_replay_validate(
            trajectory_id="smoke", lease_id="lease-1", holder="tester"
        )
        assert preview["approved"] is True
        assert preview["confirm_phrase"] == "RUN smoke 2wp 2.0s"
        assert preview["preview_token"]

        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            lease_id="lease-1",
            holder="tester",
            preview_token=preview["preview_token"],
            confirm="RUN smoke 2wp 2.0s",
        )
        assert executed["result"]["outcome"] == "COMPLETED"

        paths = [item["path"] for item in gateway.requests]
        assert "/v1/motion/validate" in paths
        assert "/v1/motion/execute" in paths
        assert "/v1/leases" not in paths
        assert not any(path.startswith("/v1/leases") for path in paths)
    finally:
        service.close()


class _FakeCapture:
    def __init__(self, connected: bool = True) -> None:
        self.connected = connected

    def status(self) -> dict:
        return {"connected": self.connected, "mode": "teleop"}


def test_capture_connection_blocks_replay(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    service.capture = _FakeCapture(True)
    try:
        service.piper_replay_import(TRAJECTORY)
        status = service.piper_replay_status()
        assert status["capture_connected"] is True
        assert status["ready"] is False
        preview = service.piper_replay_validate(
            trajectory_id="smoke", lease_id="lease-1", holder="tester"
        )
        with pytest.raises(ServiceError) as blocked:
            service.piper_replay_execute(
                trajectory_id="smoke",
                lease_id="lease-1",
                holder="tester",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert blocked.value.code == "REPLAY_CAPTURE_CONNECTED"
    finally:
        service.close()


def test_smoke_plan_is_measured_relative(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        summary = service.piper_replay_smoke()
        assert summary["valid"] is True
        assert summary["point_count"] == 5
        assert summary["duration_s"] == 8.0
        document = service.piper_replay_trajectory(summary["id"])
        assert document["points"][0]["positions"] == [0.0] * 6
        assert document["points"][-1]["positions"] == [0.0] * 6
        assert document["points"][1]["positions"][0] == pytest.approx(0.0349066)
    finally:
        service.close()


def test_registered_pose_plan_moves_from_the_measured_pose(
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        summary = service.piper_replay_pose_plan("start")
        assert summary["valid"] is True
        assert summary["point_count"] == 2
        document = service.piper_replay_trajectory(summary["id"])
        assert document["source"]["kind"] == "registered_pose"
        assert document["points"][0]["positions"] == [0.0] * 6
        assert document["points"][-1]["positions"][3] == pytest.approx(
            math.radians(34.614)
        )
        # 34.614 deg at the 3 deg/s pose-plan speed, rounded up to 0.1 s.
        assert document["points"][-1]["time_from_start"] == pytest.approx(11.6)
        assert document["provenance"]["source_sha256"].startswith("sha256:")

        with pytest.raises(ServiceError) as missing:
            service.piper_replay_pose_plan("not-a-pose")
        assert missing.value.code == "REPLAY_POSE_NOT_FOUND"
    finally:
        service.close()


def test_confirm_phrase_and_preview_reuse_are_refused(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = service.piper_replay_validate(
            trajectory_id="smoke", lease_id="lease-1", holder="tester"
        )
        with pytest.raises(ServiceError) as wrong:
            service.piper_replay_execute(
                trajectory_id="smoke",
                lease_id="lease-1",
                holder="tester",
                preview_token=preview["preview_token"],
                confirm="RUN smoke",
            )
        assert wrong.value.code == "REPLAY_CONFIRM_MISMATCH"
        with pytest.raises(ServiceError) as reused:
            service.piper_replay_execute(
                trajectory_id="smoke",
                lease_id="lease-1",
                holder="tester",
                preview_token=preview["preview_token"],
                confirm="RUN smoke 2wp 2.0s",
            )
        assert reused.value.code == "REPLAY_PREVIEW_REQUIRED"
    finally:
        service.close()


def test_unknown_outcome_is_returned_and_recorded(settings, mapping, clock, gateway) -> None:
    gateway.outcome = "UNKNOWN"  # type: ignore[attr-defined]
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = service.piper_replay_validate(
            trajectory_id="smoke", lease_id="lease-1", holder="tester"
        )
        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            lease_id="lease-1",
            holder="tester",
            preview_token=preview["preview_token"],
            confirm="RUN smoke 2wp 2.0s",
        )
        assert executed["result"]["outcome"] == "UNKNOWN"
    finally:
        service.close()


def test_active_piper_with_replay_enabled_is_available(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        payload = service.devices()
        piper = next(
            device for device in payload["devices"] if device["id"] == "agilex.piper-x"
        )
        assert piper["active"] is True
        functions = {item["id"]: item for item in piper["functions"]}
        # The P3c replay relay merged into the joints surface on 2026-11-30:
        # there is no separate execute function, and the panel readiness comes
        # from /api/piper/replay/status instead of the function status.
        assert "execute" not in functions
        assert functions["joints"]["status"] in {"available", "read_only"}
        status = service.piper_replay_status()
        assert status["enabled"] is True
        assert status["reachable"] is True
        assert status["ready"] is True
        assert functions["teach"]["status"] == "not_configured"
    finally:
        service.close()


def test_routes_relay_without_a_lease_route(settings, mapping, clock, gateway) -> None:
    url = f"http://127.0.0.1:{gateway.server_address[1]}"
    app = create_app(
        replace(
            settings,
            mode=Mode.MOCK,
            piper_replay_enabled=True,
            gateway_v1_url=url,
            gateway_v1_token=TOKEN,
            piper_replay_trajectory_dir=Path(settings.db_path).parent / "piper-trajectories",
            system_stop_enabled=True,
        )
    )
    with TestClient(app) as client:
        status = client.get("/api/piper/replay/status")
        assert status.status_code == 200
        assert status.json()["reachable"] is True
        imported = client.post("/api/piper/replay/trajectories", json=TRAJECTORY)
        assert imported.status_code == 200, imported.text
        preview = client.post(
            "/api/piper/replay/validate",
            json={"trajectory_id": "smoke", "lease_id": "lease-1", "holder": "tester"},
        )
        assert preview.status_code == 200
        payload = preview.json()
        executed = client.post(
            "/api/piper/replay/execute",
            json={
                "trajectory_id": "smoke",
                "lease_id": "lease-1",
                "holder": "tester",
                "preview_token": payload["preview_token"],
                "confirm": payload["confirm_phrase"],
            },
        )
        assert executed.status_code == 200
        assert executed.json()["result"]["outcome"] == "COMPLETED"
    paths = [item["path"] for item in gateway.requests]
    assert not any(path.startswith("/v1/leases") for path in paths)


def _lease_calls(gateway) -> list[dict]:
    return [
        item for item in gateway.requests if item["path"].startswith("/v1/leases")
    ]


def test_auto_lease_validate_and_execute_request_then_release(
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = service.piper_replay_validate(trajectory_id="smoke")
        assert preview["approved"] is True
        assert preview["lease"] == {"auto": True, "holder": "jcheng-studio"}
        calls = _lease_calls(gateway)
        assert [item["method"] for item in calls] == ["POST", "DELETE"]
        assert calls[0]["body"]["holder"] == "jcheng-studio"
        assert calls[0]["body"]["scope"] == "arm"
        assert calls[0]["body"]["mode"] == "exclusive"
        assert calls[0]["body"]["deadman_ms"] == 10_000
        assert calls[1]["path"].endswith("/lease-auto-1")

        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview["preview_token"],
            confirm=preview["confirm_phrase"],
        )
        assert executed["result"]["outcome"] == "COMPLETED"
        assert executed["lease"] == {"auto": True, "holder": "jcheng-studio"}
        calls = _lease_calls(gateway)
        assert [item["method"] for item in calls] == [
            "POST",
            "DELETE",
            "POST",
            "DELETE",
        ]
        acquire = calls[2]["body"]
        # The deadman must outlive the blocking 2 s motion.
        assert acquire["deadman_ms"] >= 2_000 + 20_000
        assert acquire["ttl_ms"] > acquire["deadman_ms"]
        bodies = [
            item["body"]
            for item in gateway.requests
            if item["path"] == "/v1/motion/execute"
        ]
        assert bodies[-1]["holder"] == "jcheng-studio"
        assert bodies[-1]["lease_id"] == "lease-auto-2"
    finally:
        service.close()


def test_auto_lease_conflict_is_reported(settings, mapping, clock, gateway) -> None:
    gateway.lease_error = (  # type: ignore[attr-defined]
        409,
        {
            "error": {
                "code": "LEASE_CONFLICT",
                "message": "tester holds arm at priority 100",
            }
        },
    )
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        with pytest.raises(ServiceError) as conflict:
            service.piper_replay_validate(trajectory_id="smoke")
        assert conflict.value.code == "PIPER_GATEWAY_ERROR"
        assert conflict.value.status_code == 409
        assert conflict.value.details["error"]["code"] == "LEASE_CONFLICT"
    finally:
        service.close()


def test_auto_lease_is_released_when_execution_is_not_completed(
    settings, mapping, clock, gateway
) -> None:
    gateway.outcome = "REJECTED"  # type: ignore[attr-defined]
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = service.piper_replay_validate(trajectory_id="smoke")
        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview["preview_token"],
            confirm=preview["confirm_phrase"],
        )
        assert executed["result"]["outcome"] == "REJECTED"
        calls = _lease_calls(gateway)
        assert calls[-1]["method"] == "DELETE"
    finally:
        service.close()


def test_partial_lease_pair_is_rejected(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        with pytest.raises(ServiceError) as partial:
            service.piper_replay_validate(trajectory_id="smoke", lease_id="lease-1")
        assert partial.value.code == "REPLAY_INVALID"
        assert partial.value.status_code == 400
    finally:
        service.close()


def test_routes_request_a_lease_when_the_body_has_none(
    settings, mapping, clock, gateway
) -> None:
    url = f"http://127.0.0.1:{gateway.server_address[1]}"
    app = create_app(
        replace(
            settings,
            mode=Mode.MOCK,
            piper_replay_enabled=True,
            gateway_v1_url=url,
            gateway_v1_token=TOKEN,
            piper_replay_trajectory_dir=Path(settings.db_path).parent / "piper-trajectories",
            system_stop_enabled=True,
        )
    )
    with TestClient(app) as client:
        imported = client.post("/api/piper/replay/trajectories", json=TRAJECTORY)
        assert imported.status_code == 200, imported.text
        preview = client.post(
            "/api/piper/replay/validate",
            json={"trajectory_id": "smoke"},
        )
        assert preview.status_code == 200, preview.text
        payload = preview.json()
        assert payload["lease"] == {"auto": True, "holder": "jcheng-studio"}
        executed = client.post(
            "/api/piper/replay/execute",
            json={
                "trajectory_id": "smoke",
                "preview_token": payload["preview_token"],
                "confirm": payload["confirm_phrase"],
            },
        )
        assert executed.status_code == 200, executed.text
        assert executed.json()["result"]["outcome"] == "COMPLETED"
    calls = _lease_calls(gateway)
    assert [item["method"] for item in calls] == [
        "POST",
        "DELETE",
        "POST",
        "DELETE",
    ]


def test_unknown_execute_keeps_the_lease(
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    # A transport failure means the system may still be executing. Releasing
    # the lease there would abort the motion through the no-feedback quick
    # stop; the execute lease is held instead.
    from app.adapters.piper_replay import PiperReplayClient, PiperReplayError

    service = _service(settings, mapping, clock, gateway)

    def failing_execute(self, command, *, idempotency_key, timeout_s=None):
        raise PiperReplayError("gateway request failed: timed out", code="UNREACHABLE")

    monkeypatch.setattr(PiperReplayClient, "execute", failing_execute)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = service.piper_replay_validate(trajectory_id="smoke")
        with pytest.raises(ServiceError) as unknown:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert unknown.value.code == "INTENT_OUTCOME_UNKNOWN"
    finally:
        service.close()
    calls = _lease_calls(gateway)
    # validate: acquire + release; execute: acquire, then held (no release).
    assert [item["method"] for item in calls] == ["POST", "DELETE", "POST"]
