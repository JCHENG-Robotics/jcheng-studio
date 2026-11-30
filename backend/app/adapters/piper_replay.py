"""HTTP client for the PiPER X replay gateway.

This is a separate client from the read-only ``/v1`` client and the M2b joint
intent client. It reaches the jcheng-system PiPER gateway over loopback HTTP,
reads the deployed contract and the registered replay trajectories, and
forwards exactly two motion intents: validate and execute. It also asks the
system gateway for a short-lived lease (``POST /v1/leases``) and releases it
(``DELETE /v1/leases/{id}``) on the operator's behalf, so the replay surface
needs no manual lease id. The system layer stays the only lease authority: it
issues, validates, expires and revokes the lease, and still applies limits,
deadman and the stop latch. An operator-supplied lease pair still wins when the
caller provides one (headless tools).

The execute call is synchronous on the system side, so the timeout is set by
the trajectory duration plus a margin; a timeout is an unknown outcome, never
a retry.
"""

from __future__ import annotations

import json
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

from .loopback import require_loopback

MOTION_OUTCOMES = {"COMPLETED", "REJECTED", "ABORTED", "TIMEOUT", "UNKNOWN"}
# The deployed PiPER executor accepts JOINT_TRAJECTORY with profile
# "moveit" or "fast". "fast" carries the 2 rad/s / 5 rad/s^2 validation limits;
# the Studio's exported trajectories stay far below them (3 deg/s).
REPLAY_PROFILE = "fast"
MAX_VELOCITY_RAD_S = 2.0
MAX_ACCELERATION_RAD_S2 = 5.0
EXECUTE_MARGIN_S = 15.0
# JOINT_TRAJECTORY is checked against the "arm" scope. Priority 100 matches the
# session CLI default, so a Studio-requested lease conflicts with an operator's
# live lease instead of silently preempting it.
LEASE_SCOPE = "arm"
LEASE_PRIORITY = 100


class PiperReplayError(RuntimeError):
    """A failed call against the PiPER replay gateway."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "code": self.code or "PIPER_REPLAY_ERROR",
            "message": str(self),
            "status": self.status,
        }


def trajectory_command(
    *,
    contract: dict[str, Any],
    trajectory: dict[str, Any],
    lease_id: str,
    holder: str,
    source: str,
    intent_id: str,
    idempotency_key: str,
) -> dict[str, Any]:
    """Build the JOINT_TRAJECTORY command from the gateway trajectory document."""
    points = trajectory.get("points") or []
    if not points:
        raise PiperReplayError("trajectory has no points", code="INVALID_TRAJECTORY")
    joint_names = [str(name) for name in trajectory.get("joint_names") or []]
    last = points[-1]
    return {
        "intent_id": intent_id,
        "idempotency_key": idempotency_key,
        "lease_id": lease_id,
        "holder": holder,
        "source": source,
        "kind": "JOINT_TRAJECTORY",
        "profile": REPLAY_PROFILE,
        "contract": dict(contract),
        "trajectory": {
            "joint_names": joint_names,
            "points": [
                {
                    "positions": [float(value) for value in point["positions"]],
                    "time_from_start": float(point["time_from_start"]),
                }
                for point in points
            ],
        },
        "joint_names": joint_names,
        "target_positions": [float(value) for value in last["positions"]],
        "max_velocity_rad_s": MAX_VELOCITY_RAD_S,
        "max_acceleration_rad_s2": MAX_ACCELERATION_RAD_S2,
        "duration_s": float(last["time_from_start"]),
        "verify_bus": True,
        "require_measured_state": True,
    }


class PiperReplayClient:
    """Loopback-only client with two motion intents and no lease authority."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout_s: float = 5.0,
    ) -> None:
        self.base_url = require_loopback(base_url, "piper replay gateway")
        self.token = token.strip() if token else None
        self.timeout_s = float(timeout_s)
        self._opener = build_opener(ProxyHandler({}))

    # -- transport ---------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        request = Request(
            f"{self.base_url}{path}", data=data, headers=headers, method=method
        )
        try:
            with self._opener.open(
                request, timeout=timeout_s or self.timeout_s
            ) as response:
                raw = response.read()
        except HTTPError as exc:
            code, message = self._error_payload(exc)
            raise PiperReplayError(
                message or f"gateway returned HTTP {exc.code} for {path}",
                status=exc.code,
                code=code or f"HTTP_{exc.code}",
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise PiperReplayError(
                f"gateway request failed for {path}: {exc}",
                code="UNREACHABLE",
            ) from exc
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PiperReplayError(
                f"gateway returned invalid JSON for {path}", code="INVALID_JSON"
            ) from exc
        if not isinstance(payload, dict):
            raise PiperReplayError(
                f"gateway returned a non-object JSON payload for {path}",
                code="INVALID_PAYLOAD",
            )
        return payload

    @staticmethod
    def _error_payload(exc: HTTPError) -> tuple[str | None, str | None]:
        try:
            data = json.loads(exc.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, OSError):
            return None, None
        error = data.get("error") if isinstance(data, dict) else None
        if not isinstance(error, dict):
            return None, None
        code = error.get("code")
        message = error.get("message")
        return (
            str(code) if code is not None else None,
            str(message) if message is not None else None,
        )

    # -- reads -------------------------------------------------------------
    def contract(self) -> dict[str, Any]:
        payload = self._request("GET", "/v1/contract")
        contract = payload.get("contract")
        if not isinstance(contract, dict) or "contract_hash" not in contract:
            raise PiperReplayError(
                "contract payload is missing the contract object",
                code="INVALID_PAYLOAD",
            )
        return payload

    def state(self) -> dict[str, Any]:
        payload = self._request("GET", "/v1/state")
        if not isinstance(payload.get("fresh"), bool):
            raise PiperReplayError("state.fresh is missing", code="INVALID_PAYLOAD")
        if not isinstance(payload.get("joint_names"), list) or not isinstance(
            payload.get("positions"), list
        ):
            raise PiperReplayError(
                "state joint arrays are missing", code="INVALID_PAYLOAD"
            )
        return payload

    def safety(self) -> dict[str, Any]:
        payload = self._request("GET", "/v1/safety")
        if isinstance(payload.get("safety"), dict):
            payload = payload["safety"]
        if not isinstance(payload.get("state"), str):
            raise PiperReplayError("safety.state is missing", code="INVALID_PAYLOAD")
        return payload

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/v1/health")

    # -- the two motion intents -------------------------------------------
    def validate(self, command: dict[str, Any]) -> dict[str, Any]:
        payload = self._request("POST", "/v1/motion/validate", command)
        if not isinstance(payload.get("approved"), bool):
            raise PiperReplayError(
                "validation.approved must be a boolean", code="INVALID_PAYLOAD"
            )
        return payload

    def execute(
        self,
        command: dict[str, Any],
        *,
        idempotency_key: str,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        duration = float(command.get("duration_s") or 0.0)
        payload = self._request(
            "POST",
            "/v1/motion/execute",
            command,
            timeout_s=timeout_s or max(self.timeout_s, duration + EXECUTE_MARGIN_S),
            idempotency_key=idempotency_key,
        )
        self._validate_result(payload)
        return payload

    # -- system lease, requested on the operator's behalf ------------------
    def acquire_lease(
        self,
        *,
        contract: dict[str, Any],
        holder: str,
        ttl_ms: int,
        deadman_ms: int,
        priority: int = LEASE_PRIORITY,
    ) -> dict[str, Any]:
        """Ask the system gateway for a short-lived arm lease."""
        if not holder.strip():
            raise PiperReplayError("holder is required", code="INVALID_COMMAND")
        payload = self._request(
            "POST",
            "/v1/leases",
            {
                "holder": holder.strip(),
                "scope": LEASE_SCOPE,
                "mode": "exclusive",
                "priority": int(priority),
                "ttl_ms": int(ttl_ms),
                "deadman_ms": int(deadman_ms),
                "contract": dict(contract),
            },
        )
        lease_id = payload.get("lease_id")
        if not isinstance(lease_id, str) or not lease_id:
            raise PiperReplayError(
                "lease payload is missing lease_id", code="INVALID_PAYLOAD"
            )
        if str(payload.get("holder", "")) != holder.strip():
            raise PiperReplayError(
                "lease payload holder does not match the request",
                code="INVALID_PAYLOAD",
            )
        return payload

    def release_lease(self, lease_id: str, *, holder: str) -> bool:
        """Release a Studio-requested lease; False means still held."""
        payload = self._request(
            "DELETE",
            f"/v1/leases/{quote(lease_id, safe='')}",
            {"holder": holder.strip()},
        )
        return bool(payload.get("released"))

    # -- stop is delegated to the system stop client ----------------------
    @staticmethod
    def _validate_result(payload: dict[str, Any]) -> None:
        required = (
            "intent_id",
            "outcome",
            "reason_code",
            "message",
            "safety",
            "measured_positions",
            "bus_verified",
            "calibration_invalidated",
            "completed_at",
            "evidence_id",
        )
        missing = [key for key in required if key not in payload]
        if missing:
            raise PiperReplayError(
                f"motion result is missing {missing}", code="INVALID_PAYLOAD"
            )
        if payload.get("outcome") not in MOTION_OUTCOMES:
            raise PiperReplayError(
                "motion result outcome is not a known value", code="INVALID_PAYLOAD"
            )
        if not isinstance(payload.get("bus_verified"), bool):
            raise PiperReplayError(
                "motion result bus_verified must be a boolean", code="INVALID_PAYLOAD"
            )
        if not isinstance(payload.get("measured_positions"), list):
            raise PiperReplayError(
                "motion result measured_positions must be an array",
                code="INVALID_PAYLOAD",
            )
