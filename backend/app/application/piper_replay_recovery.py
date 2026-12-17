"""Replay operation listing, unknown-outcome recovery and lease release.

Extracted from ``piper_replay_ops``. Recovery only records an operator
verification; it never changes System safety or releases a lease implicitly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..errors import ServiceError, StorageError
from .piper_replay_admission import public_operation
from .piper_replay_policy import (
    OP_OUTCOME_UNKNOWN,
    OP_RUNNING,
    OP_SUBMITTING,
    RECOVERY_RESOLUTIONS,
    RELEASABLE_STATES,
)


class PiperReplayRecoveryMixin:
    @staticmethod
    def _public_operation(operation: dict[str, Any]) -> dict[str, Any]:
        return public_operation(operation)

    def _find_operation_by_preview(self, token_hash: str) -> dict[str, Any] | None:
        try:
            return self.store.find_piper_operation_by_preview(token_hash)
        except StorageError as exc:
            self._piper_storage_error = str(exc)
            raise ServiceError(
                "STORAGE_WRITE_FAILED",
                "the operation store is unavailable; replay is refused",
                status_code=503,
                details={"storage_error": str(exc)},
            ) from exc

    def _duplicate_response(self, operation: dict[str, Any]) -> dict[str, Any]:
        payload = self._public_operation(operation)
        return {
            "duplicate": True,
            "operation_id": payload["operation_id"],
            "trajectory_id": payload["trajectory_id"],
            "points_sha256": payload["points_sha256"],
            "state": payload["state"],
            "unresolved": payload["unresolved"],
            "result": payload["result"],
            "message": (
                "this preview token already produced an operation; the Studio "
                "did not dispatch it again"
            ),
            "lease": {
                "auto": bool(operation.get("lease_auto")),
                "holder": operation.get("holder") or "",
            },
        }

    def piper_replay_operations(self, limit: int = 50) -> dict[str, Any]:
        try:
            items = self.store.list_piper_operations(limit)
        except StorageError as exc:
            raise ServiceError(
                "STORAGE_WRITE_FAILED",
                "operation store read failed",
                status_code=503,
                details={"storage_error": str(exc)},
            ) from exc
        public = [self._public_operation(item) for item in items]
        return {
            "items": public,
            "count": len(public),
            "unresolved_count": sum(1 for item in public if item["unresolved"]),
        }

    def piper_replay_recover(
        self,
        operation_id: str,
        *,
        operator: str,
        note: str,
        evidence: str,
        resolution: str,
    ) -> dict[str, Any]:
        """Record an operator-verified recovery for one unknown operation.

        This never changes the System safety state, never declares a physical
        result by itself, and never releases a lease automatically.
        """
        if len(operation_id) > 64 or not operation_id.strip():
            raise ServiceError(
                "REPLAY_INVALID", "invalid operation id", status_code=400
            )
        operator = operator.strip()
        note = note.strip()
        evidence = evidence.strip()
        if not operator or len(operator) > 128:
            raise ServiceError(
                "REPLAY_INVALID",
                "operator must be 1..128 characters",
                status_code=400,
            )
        if not note or len(note) > 1000:
            raise ServiceError(
                "REPLAY_INVALID", "note must be 1..1000 characters", status_code=400
            )
        if not evidence or len(evidence) > 500:
            raise ServiceError(
                "REPLAY_INVALID",
                "evidence must be 1..500 characters",
                status_code=400,
            )
        if resolution not in RECOVERY_RESOLUTIONS:
            raise ServiceError(
                "REPLAY_INVALID",
                f"resolution must be one of {sorted(RECOVERY_RESOLUTIONS)}",
                status_code=400,
            )
        with self._operation_lock():
            operation = self.store.get_piper_operation(operation_id)
            if operation is None:
                raise ServiceError(
                    "REPLAY_NOT_FOUND",
                    f"operation {operation_id!r} does not exist",
                    status_code=404,
                )
            if operation.get("device_id") != self.settings.device_id:
                raise ServiceError(
                    "REPLAY_WRONG_DEVICE",
                    "the operation belongs to another device console",
                    status_code=409,
                    details={"device_id": operation.get("device_id")},
                )
            current_state = operation.get("state")
            if current_state in {OP_SUBMITTING, OP_RUNNING}:
                raise ServiceError(
                    "REPLAY_OPERATION_ACTIVE",
                    f"operation state is {current_state}; an active dispatch "
                    "cannot be recovered",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            if current_state != OP_OUTCOME_UNKNOWN:
                raise ServiceError(
                    "REPLAY_OPERATION_NOT_UNRESOLVED",
                    f"operation state is {current_state}; nothing to recover",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            recovery = {
                "operator": operator,
                "note": note,
                "evidence": evidence,
                "resolution": resolution,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
            state = f"RESOLVED_{resolution}"
            try:
                updated = self.store.cas_piper_operation(
                    operation_id,
                    expected_states=(OP_OUTCOME_UNKNOWN,),
                    state=state,
                    recovery=recovery,
                )
            except StorageError as exc:
                self._piper_storage_error = str(exc)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "could not record the recovery",
                    status_code=503,
                    details={"storage_error": str(exc)},
                ) from exc
            if not updated:
                current = self.store.get_piper_operation(operation_id)
                raise ServiceError(
                    "REPLAY_OPERATION_CHANGED",
                    "the operation changed while the recovery was recorded; "
                    "re-read the operation before retrying",
                    status_code=409,
                    details={
                        "operation_id": operation_id,
                        "state": (current or {}).get("state"),
                    },
                )
        audit_ok = self._record_piper(
            "PIPER_REPLAY_RECOVERED",
            "recovered",
            {
                "operation_id": operation_id,
                "trajectory_id": operation.get("trajectory_id"),
                "resolution": resolution,
                "operator": operator,
                "evidence": evidence,
            },
            None,
        )
        refreshed = self.store.get_piper_operation(operation_id) or operation
        return {
            **self._public_operation(refreshed),
            "audit_incomplete": not audit_ok,
        }

    def piper_replay_release_lease(self, operation_id: str) -> dict[str, Any]:
        """Explicitly release a resolved operation's held lease."""
        if len(operation_id) > 64 or not operation_id.strip():
            raise ServiceError(
                "REPLAY_INVALID", "invalid operation id", status_code=400
            )
        operation = self.store.get_piper_operation(operation_id)
        if operation is None:
            raise ServiceError(
                "REPLAY_NOT_FOUND",
                f"operation {operation_id!r} does not exist",
                status_code=404,
            )
        with self._operation_lock():
            operation = self.store.get_piper_operation(operation_id)
            if operation is None:
                raise ServiceError(
                    "REPLAY_NOT_FOUND",
                    f"operation {operation_id!r} does not exist",
                    status_code=404,
                )
            if operation.get("device_id") != self.settings.device_id:
                raise ServiceError(
                    "REPLAY_WRONG_DEVICE",
                    "the operation belongs to another device console",
                    status_code=409,
                )
            current_state = str(operation.get("state"))
            if current_state in {OP_SUBMITTING, OP_RUNNING}:
                raise ServiceError(
                    "REPLAY_OPERATION_RUNNING",
                    "the operation is still running; do not release its lease",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            if current_state == OP_OUTCOME_UNKNOWN:
                raise ServiceError(
                    "REPLAY_RECOVERY_REQUIRED",
                    "record the recovery before releasing the held lease",
                    status_code=409,
                    details={"operation_id": operation_id},
                )
            if current_state not in RELEASABLE_STATES:
                raise ServiceError(
                    "REPLAY_OPERATION_NOT_RELEASABLE",
                    f"operation state is {current_state}; its lease cannot be "
                    "released from this state",
                    status_code=409,
                    details={"operation_id": operation_id, "state": current_state},
                )
            if not operation.get("lease_id"):
                return {
                    "operation_id": operation_id,
                    "released": False,
                    "reason": "ALREADY_RELEASED",
                }
            client = self._piper_client()
            outcome = self._release_operation_lease(client, operation)
            recovery = dict(operation.get("recovery") or {})
            recovery["lease_release"] = outcome
            try:
                updated = self.store.cas_piper_operation(
                    operation_id,
                    expected_states=(current_state,),
                    state=current_state,
                    clear_lease=bool(outcome.get("released")),
                    recovery=recovery,
                )
            except StorageError as exc:
                self._piper_storage_error = str(exc)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the lease result could not be recorded",
                    status_code=503,
                    details={"storage_error": str(exc)},
                ) from exc
            if not updated:
                current = self.store.get_piper_operation(operation_id)
                return {
                    "operation_id": operation_id,
                    **outcome,
                    "state_conflict": True,
                    "current_state": (current or {}).get("state"),
                }
            return {"operation_id": operation_id, **outcome}
