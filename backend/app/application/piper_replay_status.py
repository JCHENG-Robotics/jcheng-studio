"""Read-only PiPER replay status projection.

Extracted from ``piper_replay_ops``. A short-lived gateway client keeps the
status probe fail-fast while the console switch lock is held.
"""

from __future__ import annotations

from typing import Any

from ..adapters.piper_replay import PiperReplayError
from ..errors import ServiceError
from .piper_replay_admission import iso_age_s
from .piper_replay_capture import CAPTURE_CONNECTED

STATUS_PROBE_TIMEOUT_S = 2.0


class PiperReplayStatusMixin:
    def piper_replay_status(self) -> dict[str, Any]:
        capture = self._capture_observation()
        unresolved, store_error = self._unresolved_operations()
        base = {
            "enabled": self.settings.piper_replay_enabled,
            "configured": bool(self.settings.gateway_v1_url),
            "reachable": False,
            "authenticated": False,
            "contract_compatible": False,
            "telemetry_fresh": False,
            "motion_admissible": False,
            "ready": False,
            "capture_state": capture["state"],
            "capture_connected": capture["state"] == CAPTURE_CONNECTED,
            "capture_mode": capture.get("mode"),
            "capture_last_valid_at": capture.get("last_valid_at"),
            "capture_state_age_s": capture.get("age_s"),
            "capture_error": capture.get("error"),
            "capture_absence_policy": self.settings.capture_absence_policy,
            "capture_absence_attested": bool(
                self.settings.capture_absence_policy == "attested_sole_writer"
                and (self.settings.capture_absence_attestation or "").strip()
            ),
            "operations_unresolved": unresolved or [],
            "operations_store_error": store_error,
            "storage_error": (
                getattr(self, "_piper_storage_error", None)
                or getattr(self, "_storage_error", None)
            ),
        }
        if not self.settings.piper_replay_enabled:
            return {
                **base,
                "blocking_reasons": [
                    {
                        "code": "PIPER_REPLAY_DISABLED",
                        "message": "set ARMPI_PIPER_REPLAY=1 to enable the replay surface",
                    }
                ],
                "error": {
                    "code": "PIPER_REPLAY_DISABLED",
                    "message": "set ARMPI_PIPER_REPLAY=1 to enable the replay surface",
                },
            }
        try:
            client = self._piper_client(timeout_s=STATUS_PROBE_TIMEOUT_S)
            contract_payload = client.contract()
            contract = contract_payload.get("contract", {})
            state = client.state()
            safety = client.safety()
            health = client.health()
        except PiperReplayError as exc:
            compatible = exc.code == "CONTRACT_MISMATCH"
            if compatible:
                reasons = [
                    {
                        "code": "CONTRACT_MISMATCH",
                        "message": "the deployed gateway contract is not the "
                        "expected interface identity",
                    }
                ]
            else:
                reasons = [
                    {
                        "code": "GATEWAY_UNREACHABLE",
                        "message": "the replay gateway is not reachable or "
                        "returned an invalid payload",
                    }
                ]
            return {
                **base,
                "reachable": compatible,
                "authenticated": compatible,
                "blocking_reasons": reasons,
                "error": exc.to_public_dict(),
            }
        except ServiceError as exc:
            return {
                **base,
                "blocking_reasons": [{"code": exc.code, "message": exc.message}],
                "error": {"code": exc.code, "message": exc.message},
            }
        admissible, reasons = self._admission(
            state=state,
            safety=safety,
            capture=capture,
            health_status=health.get("status"),
            unresolved=unresolved,
            store_error=store_error,
        )
        return {
            **base,
            "reachable": True,
            "authenticated": True,
            "contract_compatible": True,
            "telemetry_fresh": state.get("fresh") is True,
            "motion_admissible": admissible,
            "ready": admissible,
            "blocking_reasons": reasons,
            "health_status": health.get("status"),
            "contract": contract,
            "contract_hash": contract.get("contract_hash"),
            "profile_hash": contract_payload.get("profile_hash"),
            "state": state,
            "state_age_s": iso_age_s(
                (state.get("header") or {}).get("stamp")
                if isinstance(state.get("header"), dict)
                else None
            ),
            "safety": safety,
            "trajectory_dir": str(self._trajectory_dir()),
        }
