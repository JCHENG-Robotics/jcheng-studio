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
from app.application import piper_replay_ops as replay_ops
from app.contract_schema import validate_motion_command
from app.config import Settings
from app.domain.enums import Mode
from app.errors import ServiceError
from app.main import create_app
from app.persistence.store import EventStore
from app.service import RobotService

TOKEN = "piper-replay-token"


@pytest.fixture()
def schema_valid_command(monkeypatch):
    """Explicit schema-valid command double for state-machine tests.

    The production builder currently omits the published velocities and
    accelerations and carries a non-contract holder field, so the real schema
    gate refuses it. Tests that exercise the transport, lease and operation
    state machine request this fixture explicitly; tests that must exercise the
    real builder (the contract-refusal test) do not. The wrapper still runs the
    real validator, so the double cannot silently become invalid.
    """
    real = replay_ops.trajectory_command

    def wrapper(*args, **kwargs):
        command = real(*args, **kwargs)
        command.pop("holder", None)
        for point in command["trajectory"]["points"]:
            point["velocities"] = [0.0] * len(point["positions"])
            point["accelerations"] = [0.0] * len(point["positions"])
        errors = validate_motion_command(command)
        assert not errors, errors
        return command

    monkeypatch.setattr(replay_ops, "trajectory_command", wrapper)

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
        contract = getattr(self.server, "contract", CONTRACT)
        state = getattr(self.server, "state", STATE)
        safety = getattr(self.server, "safety", SAFETY)
        if path == "/v1/contract":
            self._send(200, {"contract": contract, "profile_hash": "sha256:profile", "system_version": "0.1.0"})
            return
        if path == "/v1/state":
            self._send(200, state)
            return
        if path == "/v1/safety":
            self._send(200, safety)
            return
        if path == "/v1/health":
            self._send(200, {"status": "ok", "contract": contract, "safety": safety})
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
            validate_error = getattr(self.server, "validate_error", None)
            if validate_error is not None:
                status, payload = validate_error
                self._send(status, payload)
                return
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
    server.validate_error = None  # type: ignore[attr-defined]
    server.unreleased = set()  # type: ignore[attr-defined]
    server.contract = dict(CONTRACT)  # type: ignore[attr-defined]
    server.state = dict(STATE)  # type: ignore[attr-defined]
    server.safety = dict(SAFETY)  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _service(settings: Settings, mapping, clock, gateway, **overrides) -> RobotService:
    url = f"http://127.0.0.1:{gateway.server_address[1]}"
    replay_defaults = {
        "capture_absence_policy": "attested_sole_writer",
        "capture_absence_attestation": (
            "test: no capture service is installed; the mock gateway is the "
            "only writer"
        ),
    }
    replay_defaults.update(overrides)
    replay_settings = replace(
        settings,
        mode=Mode.HARDWARE,
        device_id="agilex.piper-x",
        gateway_v1_url=url,
        gateway_v1_token=TOKEN,
        piper_replay_enabled=True,
        piper_replay_trajectory_dir=Path(settings.db_path).parent / "piper-trajectories",
        system_stop_enabled=True,
        **replay_defaults,
    )
    adapter = MockRobotAdapter(mapping, clock=clock)
    store = EventStore(replay_settings.db_path)
    return RobotService(replay_settings, mapping, adapter, store, clock=clock)


def test_status_trajectories_validate_execute(schema_valid_command, settings, mapping, clock, gateway) -> None:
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


def test_capture_connection_blocks_replay(schema_valid_command, settings, mapping, clock, gateway) -> None:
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


def test_confirm_phrase_mismatch_keeps_preview_then_reuse_is_refused(
    schema_valid_command, settings, mapping, clock, gateway
) -> None:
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
        # A confirmation typo refused before dispatch must not burn the token.
        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            lease_id="lease-1",
            holder="tester",
            preview_token=preview["preview_token"],
            confirm="RUN smoke 2wp 2.0s",
        )
        assert executed["duplicate"] is False
        reused = service.piper_replay_execute(
            trajectory_id="smoke",
            lease_id="lease-1",
            holder="tester",
            preview_token=preview["preview_token"],
            confirm="RUN smoke 2wp 2.0s",
        )
        assert reused["duplicate"] is True
        assert reused["operation_id"] == executed["operation_id"]
    finally:
        service.close()


def test_validate_transport_failure_aborts_and_does_not_wedge_replay(
    schema_valid_command, settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        gateway.validate_error = (
            503,
            {"error": {"code": "GATEWAY_BUSY", "message": "temporarily unavailable"}},
        )
        before = len(gateway.requests)
        with pytest.raises(ServiceError) as failed:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert failed.value.code == "PIPER_GATEWAY_ERROR"
        operations = service.piper_replay_operations()
        assert operations["unresolved_count"] == 0
        assert operations["items"][0]["state"] == "ABORTED"
        assert any(
            item["method"] == "DELETE" and item["path"].startswith("/v1/leases/")
            for item in gateway.requests[before:]
        ), "the auto lease must have been released"
        # Nothing was dispatched, so a retry validates and executes normally.
        gateway.validate_error = None
        status = service.piper_replay_status()
        assert status["ready"] is True
        retry = _preview(service)
        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=retry["preview_token"],
            confirm=retry["confirm_phrase"],
        )
        assert executed["result"]["outcome"] == "COMPLETED"
    finally:
        service.close()


def test_timeout_outcome_keeps_the_auto_lease(
    schema_valid_command, settings, mapping, clock, gateway
) -> None:
    gateway.outcome = "TIMEOUT"
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        before = len(gateway.requests)
        executed = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview["preview_token"],
            confirm=preview["confirm_phrase"],
        )
        assert executed["result"]["outcome"] == "TIMEOUT"
        assert executed["state"] == "OUTCOME_UNKNOWN"
        assert not any(
            item["method"] == "DELETE" and item["path"].startswith("/v1/leases/")
            for item in gateway.requests[before:]
        ), "a non-terminal outcome must keep the Studio-requested lease"
        assert service.piper_replay_status()["ready"] is False
    finally:
        service.close()


def test_unknown_outcome_is_returned_and_recorded(schema_valid_command, settings, mapping, clock, gateway) -> None:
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
        assert "teach" not in functions
        assert functions["joints"]["status"] in {"available", "read_only"}
        status = service.piper_replay_status()
        assert status["enabled"] is True
        assert status["reachable"] is True
        assert status["ready"] is True
    finally:
        service.close()


def test_routes_relay_without_a_lease_route(schema_valid_command, settings, mapping, clock, gateway) -> None:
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
            capture_absence_policy="attested_sole_writer",
            capture_absence_attestation="test: no capture service; mock only",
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
    schema_valid_command,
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
        assert bodies[-1]["source"] == "jcheng-studio:piper-replay"
        assert bodies[-1]["lease_id"] == "lease-auto-2"
    finally:
        service.close()


def test_auto_lease_conflict_is_reported(schema_valid_command, settings, mapping, clock, gateway) -> None:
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
    schema_valid_command,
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
    schema_valid_command,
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
            capture_absence_policy="attested_sole_writer",
            capture_absence_attestation="test: no capture service; mock only",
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
    schema_valid_command,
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


# ---------------------------------------------------------------------------
# Hardening: fail-closed capture admission, contract identity and persisted
# unknown operations.
# ---------------------------------------------------------------------------

from app.adapters.capture_web import CaptureWebError  # noqa: E402


class _FailingCapture:
    def __init__(self, mode: str) -> None:
        self.mode = mode

    def status(self) -> dict:
        if self.mode == "raise":
            raise CaptureWebError("capture status timed out")
        if self.mode == "empty":
            return {}
        if self.mode == "type":
            return {"connected": "yes"}
        raise AssertionError(f"unexpected mode {self.mode}")


def _preview(service: RobotService) -> dict:
    return service.piper_replay_validate(trajectory_id="smoke")


def test_capture_errors_and_invalid_payloads_are_unknown_and_block(
    schema_valid_command,
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        for mode in ("raise", "empty", "type"):
            service.capture = _FailingCapture(mode)
            status = service.piper_replay_status()
            assert status["capture_state"] == "UNKNOWN", mode
            assert status["ready"] is False, mode
            assert "REPLAY_CAPTURE_UNKNOWN" in {
                item["code"] for item in status["blocking_reasons"]
            }, mode
            preview = _preview(service)
            before = len(
                [item for item in gateway.requests if item["path"] == "/v1/motion/execute"]
            )
            with pytest.raises(ServiceError) as blocked:
                service.piper_replay_execute(
                    trajectory_id="smoke",
                    preview_token=preview["preview_token"],
                    confirm=preview["confirm_phrase"],
                )
            assert blocked.value.code == "REPLAY_CAPTURE_UNKNOWN", mode
            after = len(
                [item for item in gateway.requests if item["path"] == "/v1/motion/execute"]
            )
            assert after == before, mode
    finally:
        service.close()


def test_capture_disconnected_is_verified_and_not_configured_is_explicit(
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        service.capture = _FakeCapture(False)
        status = service.piper_replay_status()
        assert status["capture_state"] == "DISCONNECTED_VERIFIED"
        assert status["ready"] is True
        service.capture = None
        status = service.piper_replay_status()
        assert status["capture_state"] == "NOT_CONFIGURED"
        assert status["capture_connected"] is False
        assert status["ready"] is True
    finally:
        service.close()


def test_contract_mismatch_is_incompatible_and_blocks(
    settings, mapping, clock, gateway
) -> None:
    gateway.contract = {  # type: ignore[attr-defined]
        **CONTRACT,
        "contract_hash": "sha256:" + "0" * 64,
    }
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        status = service.piper_replay_status()
        assert status["reachable"] is True
        assert status["contract_compatible"] is False
        assert status["ready"] is False
        assert status["error"]["code"] == "CONTRACT_MISMATCH"
        with pytest.raises(ServiceError) as rejected:
            _preview(service)
        assert rejected.value.code == "PIPER_CONTRACT_MISMATCH"
        assert not any(
            item["path"] == "/v1/motion/execute" for item in gateway.requests
        )
    finally:
        service.close()


@pytest.mark.parametrize(
    "safety_state", ["DISARMED", "MOTION_ACTIVE", "FAULT", "NOT-A-STATE"]
)
def test_non_idle_safety_states_are_not_admissible(
    schema_valid_command,
    settings, mapping, clock, gateway, safety_state
) -> None:
    gateway.safety = {  # type: ignore[attr-defined]
        **SAFETY,
        "state": safety_state,
        "stop_latched": safety_state == "STOP_LATCHED",
    }
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        status = service.piper_replay_status()
        assert status["ready"] is False
        preview = _preview(service)
        with pytest.raises(ServiceError) as blocked:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert blocked.value.code in {
            "REPLAY_NOT_ADMISSIBLE",
            "REPLAY_STOP_LATCHED",
            "PIPER_GATEWAY_ERROR",
        }
        assert not any(
            item["path"] == "/v1/motion/execute" for item in gateway.requests
        )
    finally:
        service.close()


def test_malformed_state_is_rejected_before_any_motion(
    schema_valid_command,
    settings, mapping, clock, gateway
) -> None:
    gateway.state = {  # type: ignore[attr-defined]
        **STATE,
        "positions": [0.0, 0.0],
    }
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        status = service.piper_replay_status()
        assert status["ready"] is False
        assert status["error"]["code"] == "INVALID_PAYLOAD"
        # Validate is a System-side intent check; the Studio still refuses to
        # execute because its own admission read cannot validate the state.
        preview = _preview(service)
        with pytest.raises(ServiceError):
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert not any(
            item["path"] == "/v1/motion/execute" for item in gateway.requests
        )
    finally:
        service.close()


def test_unknown_transport_is_persisted_and_blocks_until_recovery(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    from app.adapters.piper_replay import PiperReplayClient, PiperReplayError

    fail = {"on": True}
    real_execute = PiperReplayClient.execute

    def flaky(self, command, *, idempotency_key, timeout_s=None):
        if fail["on"]:
            raise PiperReplayError("gateway request failed: timed out", code="UNREACHABLE")
        return real_execute(
            self, command, idempotency_key=idempotency_key, timeout_s=timeout_s
        )

    monkeypatch.setattr(PiperReplayClient, "execute", flaky)
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        with pytest.raises(ServiceError) as unknown:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert unknown.value.code == "INTENT_OUTCOME_UNKNOWN"
        operation_id = unknown.value.details["operation_id"]
        operation = service.store.get_piper_operation(operation_id)
        assert operation is not None
        assert operation["state"] == "OUTCOME_UNKNOWN"

        listed = service.piper_replay_operations()
        assert listed["unresolved_count"] == 1

        # A new ordinary replay is refused before the gateway is touched.
        preview2 = _preview(service)
        count = len(
            [item for item in gateway.requests if item["path"] == "/v1/motion/execute"]
        )
        with pytest.raises(ServiceError) as blocked:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview2["preview_token"],
                confirm=preview2["confirm_phrase"],
            )
        assert blocked.value.code == "REPLAY_RECOVERY_REQUIRED"
        assert (
            len([item for item in gateway.requests if item["path"] == "/v1/motion/execute"])
            == count
        )
    finally:
        service.close()

    # A restart cannot turn the unresolved operation into idle.
    restarted = _service(settings, mapping, clock, gateway)
    try:
        status = restarted.piper_replay_status()
        assert status["ready"] is False
        assert "RECOVERY_REQUIRED" in {
            item["code"] for item in status["blocking_reasons"]
        }
        recovered = restarted.piper_replay_recover(
            operation_id,
            operator="tester",
            note="arm inspected at the measured stop point",
            evidence="ev-test",
            resolution="NO_MOTION_OBSERVED",
        )
        assert recovered["state"] == "RESOLVED_NO_MOTION_OBSERVED"
        fail["on"] = False
        preview3 = _preview(restarted)
        result = restarted.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview3["preview_token"],
            confirm=preview3["confirm_phrase"],
        )
        assert result["result"]["outcome"] == "COMPLETED"
    finally:
        restarted.close()


def test_same_preview_token_never_dispatches_twice(
    schema_valid_command,
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        first = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview["preview_token"],
            confirm=preview["confirm_phrase"],
        )
        second = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview["preview_token"],
            confirm=preview["confirm_phrase"],
        )
        assert first["duplicate"] is False
        assert second["duplicate"] is True
        assert second["operation_id"] == first["operation_id"]
        assert (
            len([item for item in gateway.requests if item["path"] == "/v1/motion/execute"])
            == 1
        )
    finally:
        service.close()


def test_lease_release_false_keeps_the_record_and_truth(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    from app.adapters.piper_replay import PiperReplayClient, PiperReplayError

    def failing(self, command, *, idempotency_key, timeout_s=None):
        raise PiperReplayError("gateway request failed: timed out", code="UNREACHABLE")

    monkeypatch.setattr(PiperReplayClient, "execute", failing)
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        with pytest.raises(ServiceError) as unknown:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        operation_id = unknown.value.details["operation_id"]
        operation = service.store.get_piper_operation(operation_id)
        assert operation is not None and operation["lease_id"]
        service.piper_replay_recover(
            operation_id,
            operator="tester",
            note="inspected",
            evidence="ev-test",
            resolution="NO_MOTION_OBSERVED",
        )
        gateway.unreleased = {operation["lease_id"]}  # type: ignore[attr-defined]
        rejected = service.piper_replay_release_lease(operation_id)
        assert rejected["released"] is False
        assert rejected["reason"] == "NOT_RELEASED"
        still = service.store.get_piper_operation(operation_id)
        assert still is not None and still["lease_id"] == operation["lease_id"]
        gateway.unreleased = set()  # type: ignore[attr-defined]
        accepted = service.piper_replay_release_lease(operation_id)
        assert accepted["released"] is True
    finally:
        service.close()


def test_audit_failure_before_submit_does_not_dispatch(
    schema_valid_command,
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        original = service._record_piper

        def fail_submit(kind, status, details, error=None):
            if kind == "PIPER_REPLAY_SUBMIT":
                return False
            return original(kind, status, details, error)

        service._record_piper = fail_submit  # type: ignore[assignment]
        with pytest.raises(ServiceError) as blocked:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert blocked.value.code == "STORAGE_WRITE_FAILED"
        assert not any(
            item["path"] == "/v1/motion/execute" for item in gateway.requests
        )
        operations = service.piper_replay_operations()["items"]
        assert operations and operations[0]["state"] == "ABORTED"
    finally:
        service.close()


def test_concurrent_import_of_the_same_id_cannot_overwrite(
    settings, mapping, clock, gateway
) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        document = {**TRAJECTORY, "id": "race", "name": "race"}
        outcomes: list[str] = []

        def worker() -> None:
            try:
                service.piper_replay_import(document)
                outcomes.append("ok")
            except ServiceError as exc:
                outcomes.append(exc.code)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5.0)
        assert sorted(outcomes) == ["REPLAY_EXISTS", "ok"]
        stored = service.piper_replay_trajectory("race")
        assert stored["id"] == "race"
    finally:
        service.close()


def test_expired_previews_are_pruned(
    schema_valid_command, settings, mapping, clock, gateway
) -> None:
    import time as time_module

    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        service._previews()["expired"] = {
            "trajectory_id": "smoke",
            "points_sha256": "x",
            "lease_id": "",
            "holder": "t",
            "auto_lease": True,
            "created_at": 0.0,
            "expires_monotonic": time_module.monotonic() - 1.0,
            "expires_at": time_module.time() - 1.0,
        }
        service._previews()["live"] = {
            "trajectory_id": "smoke",
            "points_sha256": "x",
            "lease_id": "",
            "holder": "t",
            "auto_lease": True,
            "created_at": time_module.monotonic(),
            "expires_monotonic": time_module.monotonic() + 300.0,
            "expires_at": time_module.time() + 300.0,
        }
        _preview(service)
        assert "expired" not in service._previews()
        assert "live" in service._previews()
        assert len(service._previews()) <= 64
    finally:
        service.close()


def test_two_different_previews_cannot_dispatch_concurrently(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    from app.adapters.piper_replay import PiperReplayClient

    entered = threading.Event()
    release = threading.Event()
    active = {"count": 0, "max": 0}
    real_execute = PiperReplayClient.execute

    def slow_execute(self, command, *, idempotency_key, timeout_s=None):
        active["count"] += 1
        active["max"] = max(active["max"], active["count"])
        entered.set()
        assert release.wait(5.0), "test did not release the slow execute"
        try:
            return real_execute(
                self, command, idempotency_key=idempotency_key, timeout_s=timeout_s
            )
        finally:
            active["count"] -= 1

    monkeypatch.setattr(PiperReplayClient, "execute", slow_execute)
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        first_preview = _preview(service)
        second_preview = _preview(service)
        outcomes: list[str] = []

        def first_call() -> None:
            try:
                service.piper_replay_execute(
                    trajectory_id="smoke",
                    preview_token=first_preview["preview_token"],
                    confirm=first_preview["confirm_phrase"],
                )
            except ServiceError as exc:
                outcomes.append(exc.code)

        worker = threading.Thread(target=first_call)
        worker.start()
        assert entered.wait(3.0), "the first execute did not reach the gateway"
        with pytest.raises(ServiceError) as busy:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=second_preview["preview_token"],
                confirm=second_preview["confirm_phrase"],
            )
        assert busy.value.code == "REPLAY_BUSY"
        release.set()
        worker.join(10.0)
        assert outcomes == []
        assert active["max"] == 1
    finally:
        release.set()
        service.close()


def test_capture_absence_defaults_to_block(schema_valid_command, settings, mapping, clock, gateway) -> None:
    service = _service(
        settings,
        mapping,
        clock,
        gateway,
        capture_absence_policy="block",
        capture_absence_attestation=None,
    )
    try:
        service.piper_replay_import(TRAJECTORY)
        status = service.piper_replay_status()
        assert status["capture_state"] == "NOT_CONFIGURED"
        assert status["capture_absence_policy"] == "block"
        assert status["capture_absence_attested"] is False
        assert status["ready"] is False
        assert "REPLAY_CAPTURE_UNCONFIGURED" in {
            item["code"] for item in status["blocking_reasons"]
        }
        preview = _preview(service)
        with pytest.raises(ServiceError) as blocked:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        assert blocked.value.code == "REPLAY_CAPTURE_UNCONFIGURED"
        assert not any(
            item["path"] == "/v1/motion/execute" for item in gateway.requests
        )
    finally:
        service.close()


def test_unrecognized_capture_state_is_rejected(settings, mapping, clock, gateway) -> None:
    service = _service(settings, mapping, clock, gateway)
    try:
        ok, code, _ = service._capture_admission({"state": "VENDOR_SPECIAL"})
        assert ok is False
        assert code == "REPLAY_CAPTURE_UNKNOWN"
        # The status path treats any observation that is not an explicitly
        # verified disconnection or an attested absence as blocking.
        service._capture_observation = lambda: {
            "state": "VENDOR_SPECIAL",
            "connected": None,
            "mode": None,
            "observed_at": None,
            "last_valid_at": None,
            "age_s": None,
            "error": None,
        }
        status = service.piper_replay_status()
        assert status["ready"] is False
        assert "REPLAY_CAPTURE_UNKNOWN" in {
            item["code"] for item in status["blocking_reasons"]
        }
    finally:
        service.close()


def test_real_command_is_refused_before_any_lease_or_motion(
    settings, mapping, clock, gateway
) -> None:
    """The real builder is not replaced here: this is the published-contract case."""
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        with pytest.raises(ServiceError) as refused:
            service.piper_replay_validate(trajectory_id="smoke")
        assert refused.value.code == "REPLAY_CONTRACT_INVALID"
        errors = " ".join(refused.value.details["errors"])
        assert "holder" in errors
        assert "velocities" in errors
        assert "accelerations" in errors
        requests = list(gateway.requests)
        # Only the read-only contract lookup may reach the gateway.
        assert any(
            item["path"] == "/v1/contract" and item["method"] == "GET"
            for item in requests
        )
        assert not any(
            item["path"] == "/v1/leases" and item["method"] == "POST"
            for item in requests
        )
        assert not any(
            item["path"].startswith("/v1/leases/") and item["method"] == "DELETE"
            for item in requests
        )
        assert not any(item["path"] == "/v1/motion/validate" for item in requests)
        assert not any(item["path"] == "/v1/motion/execute" for item in requests)
    finally:
        service.close()


def test_execute_also_refuses_the_real_command_before_lease_or_motion(
    settings, mapping, clock, gateway
) -> None:
    """Preflight and execute share the same local contract gate."""
    import time as time_module

    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        trajectory = service._read_document("smoke")
        token = "contract-refusal-preview-token"
        with service._preview_lock():
            service._previews()[token] = {
                "device_id": "agilex.piper-x",
                "trajectory_id": "smoke",
                "points_sha256": trajectory["points_sha256"],
                "contract_hash": EXPECTED_CONTRACT_HASH,
                "profile_hash": "sha256:profile",
                "lease_id": "",
                "holder": "jcheng-studio",
                "auto_lease": True,
                "created_at": time_module.monotonic(),
                "expires_monotonic": time_module.monotonic() + 300.0,
                "expires_at": time_module.time() + 300.0,
            }
        with pytest.raises(ServiceError) as refused:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=token,
                confirm="RUN smoke 2wp 2.0s",
            )
        assert refused.value.code == "REPLAY_CONTRACT_INVALID"
        requests = list(gateway.requests)
        assert not any(
            item["path"] == "/v1/leases" and item["method"] == "POST"
            for item in requests
        )
        assert not any(
            item["path"].startswith("/v1/leases/") and item["method"] == "DELETE"
            for item in requests
        )
        assert not any(item["path"] == "/v1/motion/validate" for item in requests)
        assert not any(item["path"] == "/v1/motion/execute" for item in requests)
    finally:
        service.close()


def test_active_operation_cannot_be_recovered_or_released(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    from app.adapters.piper_replay import PiperReplayClient

    entered = threading.Event()
    release = threading.Event()
    real_execute = PiperReplayClient.execute

    def slow_execute(self, command, *, idempotency_key, timeout_s=None):
        entered.set()
        assert release.wait(5.0)
        return real_execute(
            self, command, idempotency_key=idempotency_key, timeout_s=timeout_s
        )

    monkeypatch.setattr(PiperReplayClient, "execute", slow_execute)
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        outcome: list[str] = []

        def run() -> None:
            try:
                service.piper_replay_execute(
                    trajectory_id="smoke",
                    preview_token=preview["preview_token"],
                    confirm=preview["confirm_phrase"],
                )
            except ServiceError as exc:
                outcome.append(exc.code)

        worker = threading.Thread(target=run)
        worker.start()
        assert entered.wait(3.0)
        operations = service.piper_replay_operations()["items"]
        assert operations and operations[0]["state"] == "RUNNING"
        operation_id = operations[0]["operation_id"]
        with pytest.raises(ServiceError) as recover:
            service.piper_replay_recover(
                operation_id,
                operator="tester",
                note="active",
                evidence="ev-test",
                resolution="NO_MOTION_OBSERVED",
            )
        assert recover.value.code == "REPLAY_OPERATION_ACTIVE"
        with pytest.raises(ServiceError) as release_error:
            service.piper_replay_release_lease(operation_id)
        assert release_error.value.code == "REPLAY_OPERATION_RUNNING"
        release.set()
        worker.join(10.0)
        assert outcome == []
        done = service.store.get_piper_operation(operation_id)
        assert done is not None and done["state"] == "COMPLETED"
    finally:
        release.set()
        service.close()


def test_duplicate_recovery_is_rejected(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    from app.adapters.piper_replay import PiperReplayClient, PiperReplayError

    def failing(self, command, *, idempotency_key, timeout_s=None):
        raise PiperReplayError("gateway request failed: timed out", code="UNREACHABLE")

    monkeypatch.setattr(PiperReplayClient, "execute", failing)
    service = _service(settings, mapping, clock, gateway)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        with pytest.raises(ServiceError) as unknown:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        operation_id = unknown.value.details["operation_id"]
        service.piper_replay_recover(
            operation_id,
            operator="tester",
            note="inspected",
            evidence="ev-test",
            resolution="NO_MOTION_OBSERVED",
        )
        with pytest.raises(ServiceError) as duplicate:
            service.piper_replay_recover(
                operation_id,
                operator="tester",
                note="again",
                evidence="ev-test",
                resolution="NO_MOTION_OBSERVED",
            )
        assert duplicate.value.code == "REPLAY_OPERATION_NOT_UNRESOLVED"
    finally:
        service.close()


def test_concurrent_release_claims_the_lease_once(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    from app.adapters.piper_replay import PiperReplayClient, PiperReplayError

    def failing(self, command, *, idempotency_key, timeout_s=None):
        raise PiperReplayError("gateway request failed: timed out", code="UNREACHABLE")

    monkeypatch.setattr(PiperReplayClient, "execute", failing)
    service = _service(settings, mapping, clock, gateway)
    calls: list[str] = []
    real_release = PiperReplayClient.release_lease

    def counting(self, lease_id, *, holder):
        calls.append(lease_id)
        return real_release(self, lease_id, holder=holder)

    monkeypatch.setattr(PiperReplayClient, "release_lease", counting)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        with pytest.raises(ServiceError) as unknown:
            service.piper_replay_execute(
                trajectory_id="smoke",
                preview_token=preview["preview_token"],
                confirm=preview["confirm_phrase"],
            )
        operation_id = unknown.value.details["operation_id"]
        service.piper_replay_recover(
            operation_id,
            operator="tester",
            note="inspected",
            evidence="ev-test",
            resolution="NO_MOTION_OBSERVED",
        )
        held = service.store.get_piper_operation(operation_id)
        assert held is not None and held["lease_id"]
        calls.clear()
        results: list[dict] = []
        threads = [
            threading.Thread(
                target=lambda: results.append(
                    service.piper_replay_release_lease(operation_id)
                )
            )
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5.0)
        reasons = sorted(item["reason"] for item in results)
        assert reasons == ["ALREADY_RELEASED", "RELEASED"]
        assert calls == [held["lease_id"]]
        stored = service.store.get_piper_operation(operation_id)
        assert stored is not None and stored["lease_id"] is None
    finally:
        service.close()


def test_preview_ttl_survives_wall_clock_jumps(service, monkeypatch) -> None:
    import time as time_module

    previews = service._previews()
    live = {
        "trajectory_id": "smoke",
        "points_sha256": "x",
        "lease_id": "",
        "holder": "t",
        "auto_lease": True,
        "created_at": time_module.monotonic(),
        "expires_monotonic": time_module.monotonic() + 300.0,
        "expires_at": time_module.time() + 300.0,
    }
    previews["live"] = dict(live)
    real_time = time_module.time
    monkeypatch.setattr(time_module, "time", lambda: real_time() + 86400)
    service._prune_previews()
    assert "live" in previews
    monkeypatch.setattr(time_module, "time", lambda: real_time() - 86400)
    service._prune_previews()
    assert "live" in previews


def test_replay_locks_are_initialized_eagerly(service) -> None:
    assert isinstance(service._piper_execute_lock, type(threading.Lock()))
    assert isinstance(service._piper_operation_lock, type(threading.RLock()))
    assert isinstance(service._piper_preview_lock, type(threading.RLock()))


def test_late_result_does_not_overwrite_a_changed_operation(
    schema_valid_command,
    settings, mapping, clock, gateway, monkeypatch
) -> None:
    service = _service(settings, mapping, clock, gateway)
    real_cas = service.store.cas_piper_operation

    def fail_terminal(operation_id, *, expected_states, state, **kwargs):
        if state == "COMPLETED":
            return False
        return real_cas(
            operation_id,
            expected_states=expected_states,
            state=state,
            **kwargs,
        )

    monkeypatch.setattr(service.store, "cas_piper_operation", fail_terminal)
    try:
        service.piper_replay_import(TRAJECTORY)
        preview = _preview(service)
        result = service.piper_replay_execute(
            trajectory_id="smoke",
            preview_token=preview["preview_token"],
            confirm=preview["confirm_phrase"],
        )
        assert result["result"]["outcome"] == "COMPLETED"
        assert result["state_conflict"] is True
        stored = service.store.get_piper_operation(result["operation_id"])
        assert stored is not None and stored["state"] == "RUNNING"
    finally:
        service.close()
