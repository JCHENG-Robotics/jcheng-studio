"""M2b intent tests against a loopback mock gateway.

The mock implements ``/v1/motion/validate``, ``/v1/motion/execute`` and the
``/v1/leases`` acquire/release pair. It records every path so the explicit-lease
tests can assert the Studio does not touch the lease endpoints, and the
auto-lease tests can assert it acquires and releases its own lease.
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.adapters.gateway_v1 import EXPECTED_CONTRACT_HASH
from app.adapters.gateway_v1_intent import (
    GatewayV1IntentClient,
    GatewayV1IntentError,
)
from app.domain.enums import Mode
from app.main import create_app

READY = {
    "configured": True,
    "reachable": True,
    "authenticated": True,
    "read_only": True,
    "ready": True,
    "health_status": "ok",
    "contract_hash": EXPECTED_CONTRACT_HASH,
    "contract_match": True,
    "state_fresh": True,
    "state_truth": "measured",
    "state_seq": 1,
    "joint_count": 5,
    "battery_voltage": 7.6,
    "safety_state": "DISARMED",
    "stop_latched": False,
    "violation_codes": [],
    "system_version": "0.1.0",
    "profile_hash": "sha256:" + "1" * 64,
    "latency_ms": 1,
    "errors": [],
}
MOTION_RESULT = {
    "intent_id": "intent-test",
    "outcome": "COMPLETED",
    "reason_code": "OK",
    "message": "mock completed",
    "safety": {"state": "ARMED_IDLE", "stop_latched": False},
    "measured_positions": [0.0] * 5,
    "bus_verified": True,
    "calibration_invalidated": False,
    "completed_at": "2026-11-26T00:00:00Z",
    "evidence_id": "ev-1",
}


class _IntentHandler(BaseHTTPRequestHandler):
    server_version = "MockIntentGateway/1.0"
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            body = {}
        self.server.calls.append(  # type: ignore[attr-defined]
            {
                "path": self.path,
                "body": body,
                "headers": {key.lower(): value for key, value in self.headers.items()},
            }
        )
        if self.headers.get("Authorization") != "Bearer test-token":
            self._send(401, {"error": {"code": "UNAUTHORIZED", "message": "bad token"}})
            return
        if self.path == "/v1/leases" and self.command == "POST":
            lease_error = getattr(self.server, "lease_error", None)
            if lease_error is not None:
                status, payload = lease_error
                self._send(status, payload)
                return
            issues = len(
                [call for call in self.server.calls if call["path"] == "/v1/leases"]
            )
            self._send(
                200,
                {
                    "lease_id": f"lease-auto-{issues}",
                    "holder": body.get("holder", ""),
                    "scope": body.get("scope", "arm"),
                    "mode": "exclusive",
                    "priority": body.get("priority", 100),
                    "deadman_required": True,
                    "deadman_ms": body.get("deadman_ms", 0),
                    "issued_at": "2026-11-26T00:00:00Z",
                    "expires_at": "2026-11-26T00:01:00Z",
                },
            )
            return
        if self.path.startswith("/v1/leases/") and self.command == "DELETE":
            lease_id = self.path.rsplit("/", 1)[-1]
            released = lease_id not in getattr(self.server, "unreleased", set())
            self._send(200, {"released": released})
            return
        if self.path == "/v1/motion/validate":
            reject_all = bool(getattr(self.server, "reject_all", False))
            approved = (
                not reject_all and str(body.get("lease_id", "")).startswith("lease-")
            )
            self._send(
                200,
                {
                    "approved": approved,
                    "reason_code": "OK" if approved else "NO_LEASE",
                    "violations": [] if approved else ["lease is not valid"],
                    "report": {},
                    "validation_id": "val-1",
                    "expires_at": "2026-11-26T00:00:00Z",
                },
            )
            return
        if self.path == "/v1/motion/execute":
            if not self.headers.get("Idempotency-Key"):
                self._send(
                    400,
                    {"error": {"code": "INVALID_COMMAND", "message": "missing key"}},
                )
                return
            result = dict(MOTION_RESULT)
            if getattr(self.server, "unknown_result", False):
                result["outcome"] = "UNKNOWN"
                result["reason_code"] = "MOTION_OUTCOME_UNKNOWN"
                result["bus_verified"] = False
            self._send(200, result)
            return
        self._send(404, {"error": {"code": "NOT_FOUND", "message": self.path}})

    do_DELETE = do_POST  # noqa: N815

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        return


@pytest.fixture()
def intent_gateway():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _IntentHandler)
    server.calls = []  # type: ignore[attr-defined]
    server.unknown_result = False  # type: ignore[attr-defined]
    server.reject_all = False  # type: ignore[attr-defined]
    server.lease_error = None  # type: ignore[attr-defined]
    server.unreleased = set()  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _client(intent_gateway, settings, monkeypatch) -> TestClient:
    url, server = intent_gateway
    app = create_app(
        settings=replace(
            settings,
            # Intent is hardware-only and opt-in; mock mode is refused.
            mode=Mode.HARDWARE,
            system_intent_enabled=True,
            gateway_v1_url=url,
            gateway_v1_token="test-token",
        )
    )
    client = TestClient(app)
    client.__enter__()
    monkeypatch.setattr(
        client.app.state.service, "gateway_v1_status", lambda: READY
    )
    return client


def _authorized(client: TestClient) -> dict:
    opened = client.post(
        "/api/session/open", json={"operator": "operator", "purpose": "intent"}
    )
    assert opened.status_code == 200, opened.text
    session_id = opened.json()["session"]["session_id"]
    authorized = client.post(
        "/api/session/authorize", json={"session_id": session_id}
    )
    assert authorized.status_code == 200, authorized.text
    return authorized.json()["session"]


def test_intent_requires_an_authorized_session(intent_gateway, settings, monkeypatch) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        opened = client.post(
            "/api/session/open", json={"operator": "operator", "purpose": "no-auth"}
        )
        session_id = opened.json()["session"]["session_id"]
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session_id,
                "lease_id": "lease-1",
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "SESSION_NOT_AUTHORIZED"
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    assert server.calls == []


def test_joint_intent_validates_and_executes(intent_gateway, settings, monkeypatch) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "lease_id": "lease-1",
                "joint": "joint1",
                "target_rad": 0.05,
                "duration_s": 1.0,
                "max_velocity_rad_s": 0.35,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["validation"]["approved"] is True
        assert body["result"]["outcome"] == "COMPLETED"
        assert body["result"]["bus_verified"] is True
        record = client.get(f"/api/session/{session['session_id']}").json()["session"]
        assert record["actions"]
        assert any(event["type"] == "intent_executed" for event in record["events"])
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    paths = [call["path"] for call in server.calls]
    assert paths == ["/v1/motion/validate", "/v1/motion/execute"]
    assert "/v1/leases" not in paths
    command = server.calls[0]["body"]
    assert command["kind"] == "JOINT_STEP"
    assert command["profile"] == "step"
    assert command["joint_names"] == ["joint1"]
    assert command["target_positions"] == [0.05]
    assert command["source"].startswith("studio:sess-")
    assert command["contract"]["contract_hash"] == EXPECTED_CONTRACT_HASH
    # The adopted contract is v0.5.0; the tuple used to stay at 0.1.0 and only
    # passed because the gateway compares major + hash.
    assert (
        command["contract"]["major"],
        command["contract"]["minor"],
        command["contract"]["patch"],
    ) == (0, 5, 0)


def test_gripper_intent_validates_and_executes(intent_gateway, settings, monkeypatch) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/gripper",
            json={
                "session_id": session["session_id"],
                "lease_id": "lease-1",
                "position_rad": 0.8,
                "duration_s": 2.0,
                "max_velocity_rad_s": 0.5,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["result"]["outcome"] == "COMPLETED"
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    command = server.calls[0]["body"]
    assert command["kind"] == "GRIPPER"
    assert command["profile"] == "gripper"
    assert command["gripper"]["position_rad"] == 0.8
    assert command["gripper"]["verify_bus"] is True


def test_intent_rejected_by_validation(intent_gateway, settings, monkeypatch) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "lease_id": "bad-lease",
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "INTENT_REJECTED"
        record = client.get(f"/api/session/{session['session_id']}").json()["session"]
        assert any(event["type"] == "intent_rejected" for event in record["events"])
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    assert [call["path"] for call in server.calls] == ["/v1/motion/validate"]


def test_joint_intent_requests_and_releases_its_own_lease(
    intent_gateway, settings, monkeypatch
) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "joint": "joint1",
                "target_rad": 0.05,
                "duration_s": 1.0,
                "max_velocity_rad_s": 0.35,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["result"]["outcome"] == "COMPLETED"
        assert body["lease"] == {
            "auto": True,
            "holder": "jcheng-studio",
            "released": True,
        }
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    paths = [call["path"] for call in server.calls]
    assert paths[0] == "/v1/leases"
    assert paths[1] == "/v1/motion/validate"
    assert paths[2] == "/v1/motion/execute"
    assert paths[3].startswith("/v1/leases/")
    acquire = server.calls[0]["body"]
    assert acquire["holder"] == "jcheng-studio"
    assert acquire["scope"] == "arm"
    assert acquire["mode"] == "exclusive"
    # The deadman must outlive the bounded 1 s command plus the margin.
    assert acquire["deadman_ms"] >= 1_000 + 20_000
    assert acquire["ttl_ms"] > acquire["deadman_ms"]
    command = server.calls[1]["body"]
    assert command["lease_id"] == "lease-auto-1"
    assert command["holder"] == "jcheng-studio"


def test_gripper_intent_requests_a_gripper_scoped_lease(
    intent_gateway, settings, monkeypatch
) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/gripper",
            json={
                "session_id": session["session_id"],
                "position_rad": 0.8,
                "duration_s": 2.0,
                "max_velocity_rad_s": 0.5,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["lease"]["auto"] is True
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    assert server.calls[0]["path"] == "/v1/leases"
    assert server.calls[0]["body"]["scope"] == "gripper"
    assert server.calls[-1]["path"].startswith("/v1/leases/")


def test_auto_lease_is_released_when_validation_rejects(
    intent_gateway, settings, monkeypatch
) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    _, server = intent_gateway
    server.reject_all = True  # type: ignore[attr-defined]
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "INTENT_REJECTED"
    finally:
        client.__exit__(None, None, None)
    paths = [call["path"] for call in server.calls]
    assert paths[1] == "/v1/motion/validate"
    assert paths[-1] == "/v1/leases/lease-auto-1"
    assert server.calls[-1]["body"]["holder"] == "jcheng-studio"


def test_holder_without_a_lease_is_rejected(
    intent_gateway, settings, monkeypatch
) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "holder": "operator",
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INTENT_INVALID"
    finally:
        client.__exit__(None, None, None)
    _, server = intent_gateway
    assert server.calls == []


def test_unknown_execution_degrades_the_session(intent_gateway, settings, monkeypatch) -> None:
    client = _client(intent_gateway, settings, monkeypatch)
    _, server = intent_gateway
    server.unknown_result = True  # type: ignore[attr-defined]
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "lease_id": "lease-1",
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["result"]["outcome"] == "UNKNOWN"
        record = client.get(f"/api/session/{session['session_id']}").json()["session"]
        assert record["state"] == "degraded"
        assert any(event["type"] == "intent_unknown" for event in record["events"])
    finally:
        client.__exit__(None, None, None)


def test_intent_requires_a_configured_gateway(settings, monkeypatch) -> None:
    # The intent gate itself passes (hardware + opt-in); the missing /v1
    # coordinates are what must fail closed.
    app = create_app(
        settings=replace(
            settings,
            mode=Mode.HARDWARE,
            system_intent_enabled=True,
            gateway_v1_url=None,
            gateway_v1_token=None,
        )
    )
    client = TestClient(app)
    client.__enter__()
    try:
        monkeypatch.setattr(
            client.app.state.service, "gateway_v1_status", lambda: READY
        )
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "lease_id": "lease-1",
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "GATEWAY_V1_UNAVAILABLE"
    finally:
        client.__exit__(None, None, None)


def test_intent_client_has_lease_but_no_stop_or_renew_methods(intent_gateway) -> None:
    url, _ = intent_gateway
    client = GatewayV1IntentClient(url, token="test-token")
    assert hasattr(client, "acquire_lease")
    assert hasattr(client, "release_lease")
    for name in ("renew_lease", "stop", "stop_motion"):
        assert not hasattr(client, name)


def test_submit_intent_timeout_covers_the_command_duration(intent_gateway) -> None:
    # A 2 s default cut a 3 s step mid-motion on the real gateway; the finish
    # must wait for the bounded command plus the settle margin.
    url, _ = intent_gateway
    client = GatewayV1IntentClient(url, token="test-token", timeout_s=2.0)
    captured: dict[str, float | None] = {}

    def fake_request(method, path, body, *, headers=None, timeout_s=None):
        captured["timeout_s"] = timeout_s
        return dict(MOTION_RESULT)

    client._request = fake_request  # type: ignore[assignment]
    client.submit_intent(
        {"duration_s": 3.0, "idempotency_key": "idem-x"}, idempotency_key="idem-x"
    )
    assert captured["timeout_s"] is not None
    assert captured["timeout_s"] >= 3.0 + 10.0


def test_unknown_execute_keeps_the_lease_for_the_motion(
    intent_gateway, settings, monkeypatch
) -> None:
    # An execute timeout means the system may still be running. Releasing the
    # lease there would abort it through the executor's no-feedback quick stop;
    # the lease is kept so the bounded command can finish.
    client = _client(intent_gateway, settings, monkeypatch)
    _, server = intent_gateway

    def failing_submit(self, command, *, idempotency_key):
        raise GatewayV1IntentError("gateway request failed: timed out", code="UNREACHABLE")

    monkeypatch.setattr(GatewayV1IntentClient, "submit_intent", failing_submit)
    try:
        session = _authorized(client)
        response = client.post(
            "/api/session/intent/joint",
            json={
                "session_id": session["session_id"],
                "joint": "joint1",
                "target_rad": 0.05,
            },
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "INTENT_OUTCOME_UNKNOWN"
    finally:
        client.__exit__(None, None, None)
    paths = [call["path"] for call in server.calls]
    assert paths[0] == "/v1/leases"
    assert paths[1] == "/v1/motion/validate"
    assert not any(path.startswith("/v1/leases/") for path in paths)
