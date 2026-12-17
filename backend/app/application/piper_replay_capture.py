"""Capture-service writer guard for PiPER replay.

Extracted from ``piper_replay_ops``. CONNECTED and UNKNOWN both refuse a new
replay; only a recent valid response reporting ``connected=false`` is
DISCONNECTED_VERIFIED. NOT_CONFIGURED passes only with an explicit
``attested_sole_writer`` deployment policy and a written attestation.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from ..adapters.capture_web import CaptureWebError

CAPTURE_CONNECTED = "CONNECTED"
CAPTURE_DISCONNECTED_VERIFIED = "DISCONNECTED_VERIFIED"
CAPTURE_UNKNOWN = "UNKNOWN"
CAPTURE_NOT_CONFIGURED = "NOT_CONFIGURED"


def observe_capture(
    client: Any,
    last_valid: dict[str, Any] | None,
    *,
    now: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Observe the capture service without collapsing errors into False."""
    now = time.monotonic() if now is None else float(now)
    last_at = last_valid["at"] if last_valid else None
    last_iso = last_valid["iso"] if last_valid else None
    age_s = None if last_at is None else round(now - last_at, 3)
    if client is None:
        return {
            "state": CAPTURE_NOT_CONFIGURED,
            "connected": None,
            "mode": None,
            "observed_at": None,
            "last_valid_at": last_iso,
            "age_s": age_s,
            "error": None,
        }, last_valid
    try:
        status = client.status()
    except (CaptureWebError, OSError, ValueError) as exc:
        return {
            "state": CAPTURE_UNKNOWN,
            "connected": None,
            "mode": None,
            "observed_at": None,
            "last_valid_at": last_iso,
            "age_s": age_s,
            "error": {
                "code": "CAPTURE_STATUS_UNKNOWN",
                "message": str(exc),
            },
        }, last_valid
    if not isinstance(status, dict) or not isinstance(status.get("connected"), bool):
        return {
            "state": CAPTURE_UNKNOWN,
            "connected": None,
            "mode": None,
            "observed_at": None,
            "last_valid_at": last_iso,
            "age_s": age_s,
            "error": {
                "code": "CAPTURE_INVALID_PAYLOAD",
                "message": "capture status is missing a boolean 'connected'",
            },
        }, last_valid
    iso = datetime.now(timezone.utc).isoformat()
    updated = {"at": now, "iso": iso, "connected": status["connected"]}
    return {
        "state": (
            CAPTURE_CONNECTED
            if status["connected"]
            else CAPTURE_DISCONNECTED_VERIFIED
        ),
        "connected": bool(status["connected"]),
        "mode": status.get("mode") if isinstance(status.get("mode"), str) else None,
        "observed_at": iso,
        "last_valid_at": iso,
        "age_s": 0.0,
        "error": None,
    }, updated


def capture_admission(
    settings: Any, observation: dict[str, Any]
) -> tuple[bool, str | None, str]:
    """Only a verified disconnection (or an explicit sole-writer attestation
    for an unconfigured service) may pass.

    Absence is not ownership: ``NOT_CONFIGURED`` means only that the Studio
    has no capture client. It passes only when the deployment has chosen
    ``attested_sole_writer`` and recorded a non-empty attestation naming the
    verified single-writer arrangement. Any unrecognized state fails closed as
    UNKNOWN.
    """
    state = observation.get("state")
    if state == CAPTURE_DISCONNECTED_VERIFIED:
        return True, None, ""
    if state == CAPTURE_CONNECTED:
        return (
            False,
            "REPLAY_CAPTURE_CONNECTED",
            "the capture service is connected and owns the same arm; "
            "stop or disconnect it before a replay",
        )
    if state == CAPTURE_NOT_CONFIGURED:
        if (
            settings.capture_absence_policy == "attested_sole_writer"
            and (settings.capture_absence_attestation or "").strip()
        ):
            return True, None, ""
        return (
            False,
            "REPLAY_CAPTURE_UNCONFIGURED",
            "no capture service is configured; absence is not proof that no "
            "other process owns the arm. Configure the capture service, or "
            "set JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer with a "
            "written sole-writer attestation for this deployment.",
        )
    return (
        False,
        "REPLAY_CAPTURE_UNKNOWN",
        "the capture service state is unknown or unrecognized; a new replay "
        "is refused",
    )
