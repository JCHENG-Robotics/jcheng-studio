"""PiPER X replay surface operations.

The Studio forwards two operator intents to the system PiPER gateway:
``validate`` (preview) and ``execute`` (supervised replay). When the caller
does not supply a lease, the Studio asks the system gateway for a short-lived
lease for the duration of the call and releases it afterwards; the system
remains the lease authority. An operator-supplied lease id and holder still
take precedence (headless tools). A Studio-side preview token binds the
approved trajectory hash and holder to the execute call so a blind or swapped
execution is refused.

Trajectories are Studio-local JSON files (outside git). The operator imports an
exported teach episode or generates a measured-relative smoke plan; the system
gateway remains the authority for limits, start pose, per-frame confirmation
and the stop latch. Stop is the existing system stop proxy
(``POST /api/teleop/stop``); this module does not add a second stop path.

Policy, preview-token, capture-guard, admission, trajectory-store, planning,
status and recovery responsibilities live in sibling modules; this module
keeps the gateway client, audit recording, lease reconciliation and the
validate/execute orchestration.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..adapters.gateway_v1 import EXPECTED_CONTRACT_HASH
from ..adapters.piper_replay import (
    PiperReplayClient,
    PiperReplayError,
    trajectory_command,
)
from ..errors import ServiceError, StorageError
from .piper_replay_admission import admission, admission_error, iso_age_s, public_operation
from .piper_replay_capture import (
    CAPTURE_CONNECTED,
    CAPTURE_DISCONNECTED_VERIFIED,
    CAPTURE_NOT_CONFIGURED,
    CAPTURE_UNKNOWN,
    capture_admission,
    observe_capture,
)
from .piper_replay_planning import PiperReplayPlanningMixin
from .piper_replay_policy import (
    DEFAULT_LEASE_HOLDER,
    EXECUTE_LEASE_DEADMAN_MARGIN_MS,
    EXECUTE_LEASE_TTL_MARGIN_MS,
    MAX_LEASE_DEADMAN_MS,
    MAX_LEASE_ID,
    MAX_LEASE_TTL_MS,
    MAX_TRAJECTORY_ID,
    OP_ABORTED,
    OP_COMPLETED,
    OP_OUTCOME_UNKNOWN,
    OP_REJECTED,
    OP_RUNNING,
    OP_SUBMITTING,
    OP_TIMEOUT,
    RECOVERY_RESOLUTIONS,
    RELEASABLE_STATES,
    UNRESOLVED_STATES,
    VALIDATE_LEASE_DEADMAN_MS,
    VALIDATE_LEASE_TTL_MS,
    assert_command_contract,
    check_ids,
    confirm_phrase,
    execute_lease_window_ms,
    lease_holder,
    lease_pair,
    piper_error,
)
from .piper_replay_previews import (
    MAX_CONSUMED_PREVIEWS,
    MAX_PREVIEWS,
    PREVIEW_TTL_S,
    preview_hash,
    prune_previews,
    remember_consumed,
    remembered_operation,
)
from .piper_replay_recovery import PiperReplayRecoveryMixin
from .piper_replay_status import PiperReplayStatusMixin
from .piper_trajectory import (
    ENVELOPE_TOLERANCE_DEG,
    FIRMWARE_ENVELOPE_DEG,
    JOINT_NAMES,
    MAX_DURATION_S,
    MAX_WAYPOINTS,
    POSE_PLAN_MIN_DURATION_S,
    POSE_PLAN_SPEED_DEG_S,
    TrajectoryDocumentError,
    _TRAJECTORY_ID_RE,
    _canonical_points,
    _finite,
    _summary,
    _validate_document,
)
from .piper_trajectory_store import (
    MAX_TRAJECTORY_DOCUMENT_BYTES,
    TrajectoryStore,
)

LOGGER = logging.getLogger(__name__)


class PiperReplayOperations(
    PiperReplayStatusMixin,
    PiperReplayRecoveryMixin,
    PiperReplayPlanningMixin,
):
    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _piper_error(exc: PiperReplayError) -> ServiceError:
        return piper_error(exc)

    @staticmethod
    def _assert_command_contract(command: dict[str, Any]) -> None:
        assert_command_contract(command)

    @staticmethod
    def _check_ids(trajectory_id: str, lease_id: str = "", holder: str = "") -> None:
        check_ids(trajectory_id, lease_id, holder)

    @staticmethod
    def _lease_pair(lease_id: str, holder: str) -> tuple[str, str] | None:
        return lease_pair(lease_id, holder)

    def _lease_holder(self) -> str:
        return lease_holder(self.settings)

    @staticmethod
    def _execute_lease_window_ms(duration_s: float) -> tuple[int, int]:
        return execute_lease_window_ms(duration_s)

    @staticmethod
    def _confirm_phrase(trajectory: dict[str, Any]) -> str:
        return confirm_phrase(trajectory)

    def _previews(self) -> dict[str, dict[str, Any]]:
        previews = getattr(self, "_piper_previews", None)
        if previews is None:
            previews = {}
            self._piper_previews = previews
        return previews

    def _preview_lock(self) -> threading.RLock:
        return self._piper_preview_lock

    def _execute_lock(self) -> threading.Lock:
        """One replay dispatch per console; concurrent executes are refused.

        Two different preflight tokens can describe overlapping motions. The
        gateway would serialize them, but the second would start from a stale
        pose decision. The Studio therefore admits one dispatch at a time and
        returns REPLAY_BUSY for a concurrent attempt. The lock is created in
        RobotService.__init__ so every startup path has the same lock.
        """
        return self._piper_execute_lock

    def _operation_lock(self) -> threading.RLock:
        """Serialize operation state transitions within this process."""
        return self._piper_operation_lock

    def _prune_previews(self) -> None:
        prune_previews(self._previews())

    def _consumed_previews(self) -> dict[str, dict[str, Any]]:
        consumed = getattr(self, "_piper_consumed_previews", None)
        if consumed is None:
            consumed = {}
            self._piper_consumed_previews = consumed
        return consumed

    @staticmethod
    def _preview_hash(token: str) -> str:
        return preview_hash(token)

    def _remember_consumed(
        self, token_hash: str, operation_id: str, now: float
    ) -> None:
        remember_consumed(self._consumed_previews(), token_hash, operation_id, now)

    def _remembered_operation(self, token_hash: str) -> str | None:
        return remembered_operation(self._consumed_previews(), token_hash)

    # ------------------------------------------------------------ capture guard
    def _capture_observation(self) -> dict[str, Any]:
        observation, updated = observe_capture(
            getattr(self, "capture", None),
            getattr(self, "_capture_last_valid", None),
        )
        if updated is not None:
            self._capture_last_valid = updated
        return observation

    def _capture_admission(
        self, observation: dict[str, Any]
    ) -> tuple[bool, str | None, str]:
        return capture_admission(self.settings, observation)

    # ------------------------------------------------------------- local store
    def _trajectory_store(self) -> TrajectoryStore:
        store = getattr(self, "_piper_trajectory_store", None)
        if store is None:
            store = TrajectoryStore(self.settings.piper_replay_trajectory_dir)
            self._piper_trajectory_store = store
        return store

    def _trajectory_dir(self) -> Path:
        return self._trajectory_store().directory()

    def _read_document(self, trajectory_id: str) -> dict[str, Any]:
        return self._trajectory_store().read_document(trajectory_id)

    def piper_replay_trajectories(self) -> dict[str, Any]:
        return self._trajectory_store().listing()

    def piper_replay_trajectory(self, trajectory_id: str) -> dict[str, Any]:
        return self._trajectory_store().read_document(trajectory_id)

    def piper_replay_import(self, document: Any) -> dict[str, Any]:
        return self._trajectory_store().import_document(document)

    # ----------------------------------------------------------------- status
    @staticmethod
    def _iso_age_s(value: Any) -> float | None:
        return iso_age_s(value)

    def _admission(
        self,
        *,
        state: dict[str, Any],
        safety: dict[str, Any],
        capture: dict[str, Any],
        health_status: Any,
        unresolved: list[dict[str, Any]] | None,
        store_error: str | None,
    ) -> tuple[bool, list[dict[str, str]]]:
        return admission(
            state=state,
            safety=safety,
            capture=capture,
            health_status=health_status,
            unresolved=unresolved,
            store_error=store_error,
            storage_failed=bool(
                getattr(self, "_piper_storage_error", None)
                or getattr(self, "_storage_error", None)
            ),
            capture_admission=self._capture_admission,
        )

    @staticmethod
    def _admission_error(reasons: list[dict[str, str]]) -> ServiceError:
        return admission_error(reasons)

    def _piper_client(self, *, timeout_s: float | None = None) -> PiperReplayClient:
        if not self.settings.piper_replay_enabled:
            raise ServiceError(
                "PIPER_REPLAY_DISABLED",
                "the PiPER replay surface is not enabled; set "
                "ARMPI_PIPER_REPLAY=1 with ARMPI_GATEWAY_V1_URL/TOKEN",
                status_code=409,
            )
        url = self.settings.gateway_v1_url
        if not url:
            raise ServiceError(
                "PIPER_REPLAY_DISABLED",
                "ARMPI_GATEWAY_V1_URL is not configured",
                status_code=409,
            )
        if timeout_s is not None:
            # A short-lived client for bounded read probes; don't reuse the
            # execute-timeout client for status/health reads.
            try:
                return PiperReplayClient(
                    url,
                    token=self.settings.gateway_v1_token,
                    timeout_s=timeout_s,
                    expected_contract_hash=(
                        self.settings.gateway_v1_contract_hash
                        or EXPECTED_CONTRACT_HASH
                    ),
                )
            except ValueError as exc:
                raise ServiceError(
                    "PIPER_REPLAY_CONFIG", str(exc), status_code=409
                ) from exc
        client = getattr(self, "_piper_replay_client", None)
        if client is None:
            try:
                client = PiperReplayClient(
                    url,
                    token=self.settings.gateway_v1_token,
                    timeout_s=self.settings.piper_replay_timeout_s,
                    expected_contract_hash=(
                        self.settings.gateway_v1_contract_hash
                        or EXPECTED_CONTRACT_HASH
                    ),
                )
            except ValueError as exc:
                raise ServiceError(
                    "PIPER_REPLAY_CONFIG", str(exc), status_code=409
                ) from exc
            self._piper_replay_client = client
        return client
    def _record_piper(
        self,
        kind: str,
        status: str,
        details: dict[str, Any],
        error: str | None = None,
    ) -> bool:
        """Append one replay audit event; return False when storage failed.

        Callers that are about to produce a side effect must treat False as a
        hard failure. Post-result callers keep the real result and mark the
        audit incomplete instead of pretending the action did not happen.
        """
        try:
            self._append(
                self._event(kind, self._device_command_id(details), "api", status, error, details)
            )
            return True
        except ServiceError as exc:
            LOGGER.error("replay audit write failed for %s: %s", kind, exc.code)
            return False
    def _device_command_id(self, details: dict[str, Any]) -> str:
        operation_id = str(details.get("operation_id") or "").strip()
        if operation_id:
            return operation_id[:64]
        return "piper-replay"[:64]
    def _release_piper_lease(
        self, client: PiperReplayClient, lease: dict[str, Any], holder: str
    ) -> bool:
        """Best-effort release of a Studio-requested lease; never raises."""
        lease_id = str(lease.get("lease_id", ""))
        if not lease_id:
            return False
        try:
            released = client.release_lease(lease_id, holder=holder)
        except PiperReplayError as exc:
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "failed",
                {
                    "lease_id": lease_id,
                    "holder": holder,
                    "error": exc.to_public_dict(),
                },
                "LEASE_RELEASE_FAILED",
            )
            return False
        self._record_piper(
            "PIPER_REPLAY_LEASE_RELEASE",
            "released" if released else "not_released",
            {"lease_id": lease_id, "holder": holder},
            None if released else "LEASE_NOT_RELEASED",
        )
        return released
    def _hold_piper_lease(
        self, lease: dict[str, Any], holder: str, operation_id: str
    ) -> None:
        """Record that an unknown outcome keeps its Studio-requested lease.

        The lease is not released while the system may still be executing:
        the executor's per-frame lease gate would abort the motion and take
        the no-feedback quick-stop path. The lease expires by its own TTL. A
        later release is an explicit, operator-scoped action, never an
        implicit cleanup before the next execute.
        """
        lease_id = str(lease.get("lease_id", ""))
        if not lease_id:
            return
        self._record_piper(
            "PIPER_REPLAY_LEASE_HELD",
            "held",
            {"lease_id": lease_id, "holder": holder, "operation_id": operation_id},
            "INTENT_OUTCOME_UNKNOWN",
        )
    def _release_operation_lease(
        self, client: PiperReplayClient, operation: dict[str, Any]
    ) -> dict[str, Any]:
        """Explicitly release one operation's lease and record the truth.

        Only a response with ``released=true`` removes the pending state. A
        False result, a timeout or a malformed response keeps the record.
        """
        lease_id = str(operation.get("lease_id") or "")
        holder = str(operation.get("holder") or "")
        if not lease_id:
            return {"released": False, "reason": "NO_LEASE"}
        try:
            released = client.release_lease(lease_id, holder=holder)
        except PiperReplayError as exc:
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "failed",
                {
                    "lease_id": lease_id,
                    "holder": holder,
                    "operation_id": operation.get("operation_id"),
                    "error": exc.to_public_dict(),
                },
                "LEASE_RELEASE_FAILED",
            )
            return {
                "released": False,
                "reason": "RELEASE_FAILED",
                "error": exc.to_public_dict(),
            }
        if not released:
            self._record_piper(
                "PIPER_REPLAY_LEASE_RELEASE",
                "not_released",
                {
                    "lease_id": lease_id,
                    "holder": holder,
                    "operation_id": operation.get("operation_id"),
                },
                "LEASE_NOT_RELEASED",
            )
            return {"released": False, "reason": "NOT_RELEASED"}
        self._record_piper(
            "PIPER_REPLAY_LEASE_RELEASE",
            "released",
            {
                "lease_id": lease_id,
                "holder": holder,
                "operation_id": operation.get("operation_id"),
            },
        )
        return {"released": True, "reason": "RELEASED"}
    def _unresolved_operations(
        self,
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        try:
            items = self.store.unresolved_piper_operations(self.settings.device_id)
        except StorageError as exc:
            return None, str(exc)
        # A healthy read clears a previous replay-store error; the base event
        # store keeps its own separate latch (self._storage_error).
        if getattr(self, "_piper_storage_error", None):
            self._piper_storage_error = None
        return items, None
    def piper_replay_validate(
        self, *, trajectory_id: str, lease_id: str = "", holder: str = ""
    ) -> dict[str, Any]:
        self._check_ids(trajectory_id, lease_id, holder)
        explicit_lease = self._lease_pair(lease_id, holder)
        client = self._piper_client()
        trajectory = self._read_document(trajectory_id)
        contract: dict[str, Any] = {}
        profile_hash = ""
        acquired: dict[str, Any] | None = None
        auto_lease = explicit_lease is None
        try:
            # Contract identity is a read-only GET. Shape validation must be
            # purely local and must happen before any lease write: an invalid
            # command must never POST /v1/leases or DELETE /v1/leases/{id}.
            contract_payload = client.contract()
            contract = contract_payload["contract"]
            profile_hash = str(contract_payload.get("profile_hash") or "")
            if explicit_lease is not None:
                lease_id, holder = explicit_lease
            else:
                holder = self._lease_holder()
            intent_id = f"intent-{secrets.token_hex(6)}"
            idempotency_key = f"idem-{secrets.token_hex(8)}"
            shape_command = trajectory_command(
                contract=contract,
                trajectory=trajectory,
                # The schema only requires a non-empty lease id; a placeholder
                # lets the shape be checked before the Studio requests one.
                lease_id=lease_id or "pending-lease",
                holder=holder,
                source="jcheng-studio:piper-replay",
                intent_id=intent_id,
                idempotency_key=idempotency_key,
                profile_hash=profile_hash,
            )
            self._assert_command_contract(shape_command)
            if explicit_lease is None:
                acquired = client.acquire_lease(
                    contract=contract,
                    holder=holder,
                    ttl_ms=VALIDATE_LEASE_TTL_MS,
                    deadman_ms=VALIDATE_LEASE_DEADMAN_MS,
                )
                lease_id = str(acquired.get("lease_id", ""))
                command = trajectory_command(
                    contract=contract,
                    trajectory=trajectory,
                    lease_id=lease_id,
                    holder=holder,
                    source="jcheng-studio:piper-replay",
                    intent_id=intent_id,
                    idempotency_key=idempotency_key,
                    profile_hash=profile_hash,
                )
                # Re-check the final command with the real lease id.
                self._assert_command_contract(command)
            else:
                command = shape_command
            validation = client.validate(command)
        except PiperReplayError as exc:
            raise self._piper_error(exc) from exc
        finally:
            if acquired is not None:
                self._release_piper_lease(client, acquired, holder)
        details = {
            "trajectory_id": trajectory_id,
            "lease_id": lease_id,
            "holder": holder,
            "lease_auto": auto_lease,
            "points_sha256": trajectory.get("points_sha256"),
            "approved": bool(validation.get("approved")),
            "reason_code": validation.get("reason_code"),
        }
        self._record_piper(
            "PIPER_REPLAY_VALIDATE",
            "accepted" if validation.get("approved") else "rejected",
            details,
            None if validation.get("approved") else "INTENT_REJECTED",
        )
        if not validation.get("approved"):
            raise ServiceError(
                "INTENT_REJECTED",
                str(validation.get("reason_code") or "validation rejected"),
                status_code=409,
                details={"validation": validation},
            )
        token = secrets.token_urlsafe(24)
        now = time.monotonic()
        expires_at = time.time() + PREVIEW_TTL_S
        with self._preview_lock():
            self._prune_previews()
            self._previews()[token] = {
                "device_id": self.settings.device_id,
                "trajectory_id": trajectory_id,
                "points_sha256": trajectory.get("points_sha256"),
                "contract_hash": contract.get("contract_hash"),
                "profile_hash": profile_hash,
                # An auto lease is released right after the preview, so it is
                # not bound to the preview; execute requests a fresh one.
                "lease_id": "" if auto_lease else lease_id,
                "holder": holder,
                "auto_lease": auto_lease,
                "created_at": now,
                "expires_monotonic": now + PREVIEW_TTL_S,
                "expires_at": expires_at,
            }
        return {
            "approved": True,
            "device_id": self.settings.device_id,
            "trajectory": {
                "id": trajectory["id"],
                "point_count": trajectory["point_count"],
                "duration_s": trajectory["duration_s"],
                "points_sha256": trajectory.get("points_sha256"),
                "source": trajectory.get("source"),
            },
            "validation": validation,
            "preview_token": token,
            "confirm_phrase": self._confirm_phrase(trajectory),
            "expires_at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires_at)
            ),
            "contract_hash": contract.get("contract_hash"),
            "profile_hash": profile_hash,
            "lease": {"auto": auto_lease, "holder": holder},
        }
    def piper_replay_execute(
        self,
        *,
        trajectory_id: str,
        lease_id: str = "",
        holder: str = "",
        preview_token: str,
        confirm: str,
    ) -> dict[str, Any]:
        self._check_ids(trajectory_id, lease_id, holder)
        explicit_lease = self._lease_pair(lease_id, holder)
        token_hash = self._preview_hash(preview_token)

        # A retry, a double click or a refresh after a lost response must not
        # dispatch again. The operation store is checked before the in-memory
        # preview map, so a restart keeps the same guarantee.
        remembered = self._remembered_operation(token_hash)
        if remembered:
            operation = self.store.get_piper_operation(remembered)
            if operation is not None:
                return self._duplicate_response(operation)
        existing = self._find_operation_by_preview(token_hash)
        if existing is not None:
            self._remember_consumed(token_hash, str(existing["operation_id"]), time.monotonic())
            return self._duplicate_response(existing)

        # Read the preview without consuming it: a typo in the confirmation
        # phrase or a transient admission refusal must not burn the token that
        # required a full validate call. It is consumed only when the operation
        # is recorded below.
        with self._preview_lock():
            preview = self._previews().get(preview_token)
            expired = False
            if preview is not None and float(
                preview.get("expires_monotonic", 0.0)
            ) <= time.monotonic():
                self._previews().pop(preview_token, None)
                preview = None
                expired = True
        if preview is None:
            raise ServiceError(
                "REPLAY_PREVIEW_EXPIRED" if expired else "REPLAY_PREVIEW_REQUIRED",
                "the preview token expired; validate again"
                if expired
                else "validate the trajectory first; the preview token is missing or used",
                status_code=409,
            )
        if preview.get("device_id") != self.settings.device_id:
            raise ServiceError(
                "REPLAY_PREVIEW_MISMATCH",
                "the preview belongs to another device console; validate again",
                status_code=409,
            )
        auto_lease = bool(preview.get("auto_lease"))
        if preview["trajectory_id"] != trajectory_id:
            raise ServiceError(
                "REPLAY_PREVIEW_MISMATCH",
                "the preview does not match this trajectory",
                status_code=409,
            )
        if auto_lease:
            if explicit_lease is not None:
                raise ServiceError(
                    "REPLAY_PREVIEW_MISMATCH",
                    "the preview requested a Studio lease; do not supply one",
                    status_code=409,
                )
            holder = str(preview["holder"])
        else:
            if (
                explicit_lease is None
                or preview["lease_id"] != explicit_lease[0]
                or preview["holder"] != explicit_lease[1]
            ):
                raise ServiceError(
                    "REPLAY_PREVIEW_MISMATCH",
                    "the preview does not match this lease or holder",
                    status_code=409,
                )
            lease_id, holder = explicit_lease
        trajectory = self._read_document(trajectory_id)
        if trajectory.get("points_sha256") != preview["points_sha256"]:
            raise ServiceError(
                "REPLAY_PREVIEW_MISMATCH",
                "the trajectory changed since the preview; validate again",
                status_code=409,
            )
        expected = self._confirm_phrase(trajectory)
        if confirm.strip() != expected:
            raise ServiceError(
                "REPLAY_CONFIRM_MISMATCH",
                f"confirmation must be {expected!r}",
                status_code=409,
            )

        execute_lock = self._execute_lock()
        if not execute_lock.acquire(blocking=False):
            raise ServiceError(
                "REPLAY_BUSY",
                "another replay dispatch is in progress on this console; wait "
                "for its result before starting another",
                status_code=409,
            )
        try:
            client = self._piper_client()
            try:
                contract_payload = client.contract()
                contract = contract_payload["contract"]
                profile_hash = str(contract_payload.get("profile_hash") or "")
                state = client.state()
                safety = client.safety()
                health = client.health()
            except PiperReplayError as exc:
                raise self._piper_error(exc) from exc
            if (
                preview.get("contract_hash") != contract.get("contract_hash")
                or preview.get("profile_hash") != profile_hash
            ):
                raise ServiceError(
                    "REPLAY_PREVIEW_MISMATCH",
                    "the gateway contract/profile changed since the preview; "
                    "validate again",
                    status_code=409,
                )
            capture = self._capture_observation()
            unresolved, store_error = self._unresolved_operations()
            admissible, reasons = self._admission(
                state=state,
                safety=safety,
                capture=capture,
                health_status=health.get("status"),
                unresolved=unresolved,
                store_error=store_error,
            )
            if not admissible:
                raise self._admission_error(reasons)

            operation_id = f"op_{secrets.token_hex(8)}"
            intent_id = f"intent-{secrets.token_hex(6)}"
            idempotency_key = f"idem-{secrets.token_hex(8)}"
            created_at = datetime.now(timezone.utc).isoformat()
            # Refuse a non-contract command before persisting an operation or
            # acquiring a lease. A placeholder lease lets the shape be checked
            # when the Studio will request its own short-lived lease.
            shape_command = trajectory_command(
                contract=contract,
                trajectory=trajectory,
                lease_id=lease_id or "pending-lease",
                holder=holder,
                source="jcheng-studio:piper-replay",
                intent_id=intent_id,
                idempotency_key=idempotency_key,
                profile_hash=profile_hash,
            )
            self._assert_command_contract(shape_command)
            try:
                inserted = self.store.insert_piper_operation(
                    operation_id=operation_id,
                    device_id=self.settings.device_id,
                    trajectory_id=trajectory_id,
                    points_sha256=str(trajectory.get("points_sha256") or ""),
                    contract_hash=str(contract.get("contract_hash") or ""),
                    profile_hash=profile_hash,
                    intent_id=intent_id,
                    idempotency_key=idempotency_key,
                    preview_token_hash=token_hash,
                    lease_id=None if auto_lease else lease_id,
                    holder=holder,
                    lease_auto=auto_lease,
                    state=OP_SUBMITTING,
                    created_at=created_at,
                )
            except StorageError as exc:
                self._piper_storage_error = str(exc)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the operation could not be recorded; the replay was not sent",
                    status_code=503,
                    details={"storage_error": str(exc)},
                ) from exc
            if not inserted:
                existing = self._find_operation_by_preview(token_hash)
                if existing is not None:
                    self._remember_consumed(
                        token_hash, str(existing["operation_id"]), time.monotonic()
                    )
                    return self._duplicate_response(existing)
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the operation was not inserted and no existing record was found",
                    status_code=503,
                )
            # The operation is durable: consume the preview now so it cannot
            # start a second dispatch, while every earlier refusal kept it
            # available for the operator to correct and retry.
            with self._preview_lock():
                previews = self._previews()
                if previews.get(preview_token) is preview:
                    previews.pop(preview_token, None)
            self._remember_consumed(token_hash, operation_id, time.monotonic())

            details = {
                "operation_id": operation_id,
                "trajectory_id": trajectory_id,
                "lease_id": lease_id,
                "holder": holder,
                "lease_auto": auto_lease,
                "points_sha256": trajectory.get("points_sha256"),
                "confirm": expected,
                "contract_hash": contract.get("contract_hash"),
                "profile_hash": profile_hash,
            }
            # The durable record exists; the audit event is the second required
            # write before a side effect. If it fails, abort without sending.
            if not self._record_piper("PIPER_REPLAY_SUBMIT", "submitting", details):
                try:
                    self.store.update_piper_operation(
                        operation_id,
                        state=OP_ABORTED,
                        reason_code="STORAGE_WRITE_FAILED",
                        message="the audit event could not be written; nothing was sent",
                    )
                except StorageError:
                    pass
                raise ServiceError(
                    "STORAGE_WRITE_FAILED",
                    "the audit record could not be written; the replay was not sent",
                    status_code=503,
                )

            acquired: dict[str, Any] | None = None
            keep_lease = False
            dispatched = False
            try:
                if auto_lease:
                    ttl_ms, deadman_ms = self._execute_lease_window_ms(
                        float(trajectory["duration_s"])
                    )
                    try:
                        acquired = client.acquire_lease(
                            contract=contract,
                            holder=holder,
                            ttl_ms=ttl_ms,
                            deadman_ms=deadman_ms,
                        )
                    except PiperReplayError as exc:
                        try:
                            self.store.update_piper_operation(
                                operation_id,
                                state=OP_ABORTED,
                                reason_code="LEASE_ACQUIRE_FAILED",
                                message=str(exc),
                            )
                        except StorageError:
                            pass
                        raise self._piper_error(exc) from exc
                    lease_id = str(acquired.get("lease_id", "")).strip()
                    if not lease_id:
                        raise PiperReplayError(
                            "gateway lease response carried no lease_id",
                            code="INVALID_PAYLOAD",
                        )
                    try:
                        self.store.update_piper_operation(
                            operation_id, state=OP_SUBMITTING, lease_id=lease_id
                        )
                    except StorageError as exc:
                        self._piper_storage_error = str(exc)
                        raise ServiceError(
                            "STORAGE_WRITE_FAILED",
                            "the lease could not be recorded; the replay was not sent",
                            status_code=503,
                        ) from exc

                try:
                    command = trajectory_command(
                        contract=contract,
                        trajectory=trajectory,
                        lease_id=lease_id,
                        holder=holder,
                        source="jcheng-studio:piper-replay",
                        intent_id=intent_id,
                        idempotency_key=idempotency_key,
                        profile_hash=profile_hash,
                    )
                    self._assert_command_contract(command)
                except ServiceError as exc:
                    try:
                        self.store.update_piper_operation(
                            operation_id,
                            state=OP_ABORTED,
                            reason_code=str(exc.code or "PRE_DISPATCH_FAILED"),
                            message=exc.message,
                        )
                    except StorageError:
                        pass
                    raise
                if acquired is not None:
                    # The preview's lease was released after the preview, so the
                    # fresh lease must pass the system pre-check before executing.
                    validation = client.validate(command)
                    if not validation.get("approved"):
                        self._record_piper(
                            "PIPER_REPLAY_VALIDATE",
                            "rejected",
                            details,
                            "INTENT_REJECTED",
                        )
                        try:
                            self.store.update_piper_operation(
                                operation_id,
                                state=OP_REJECTED,
                                reason_code=str(
                                    validation.get("reason_code") or "INTENT_REJECTED"
                                ),
                                message="the gateway rejected the replay at execute",
                            )
                        except StorageError:
                            pass
                        raise ServiceError(
                            "INTENT_REJECTED",
                            str(validation.get("reason_code") or "validation rejected"),
                            status_code=409,
                            details={"validation": validation, "operation_id": operation_id},
                        )
                try:
                    advanced = self.store.cas_piper_operation(
                        operation_id,
                        expected_states=(OP_SUBMITTING,),
                        state=OP_RUNNING,
                    )
                except StorageError as exc:
                    self._piper_storage_error = str(exc)
                    raise ServiceError(
                        "STORAGE_WRITE_FAILED",
                        "the operation state could not be advanced; nothing was sent",
                        status_code=503,
                    ) from exc
                if not advanced:
                    current = self.store.get_piper_operation(operation_id)
                    raise ServiceError(
                        "REPLAY_OPERATION_CHANGED",
                        "the operation changed before dispatch; nothing was sent",
                        status_code=409,
                        details={
                            "operation_id": operation_id,
                            "state": (current or {}).get("state"),
                        },
                    )
                dispatched = True
                result = client.execute(
                    command, idempotency_key=command["idempotency_key"]
                )
                # TIMEOUT/UNKNOWN outcomes are still potentially executing in
                # the system: keep the Studio-requested lease until its TTL
                # rather than releasing it mid-motion.
                if str(result.get("outcome")) not in {
                    "COMPLETED",
                    "REJECTED",
                    "ABORTED",
                }:
                    keep_lease = True
            except PiperReplayError as exc:
                if dispatched:
                    # The transport failed while the system may still be executing.
                    # Keep the lease and let the bounded motion finish.
                    keep_lease = True
                    unknown_ok = True
                    try:
                        unknown_ok = self.store.cas_piper_operation(
                            operation_id,
                            expected_states=(OP_RUNNING,),
                            state=OP_OUTCOME_UNKNOWN,
                            reason_code=str(exc.code or "INTENT_OUTCOME_UNKNOWN"),
                            message=str(exc),
                            lease_id=lease_id or None,
                        )
                    except StorageError as storage_exc:
                        unknown_ok = False
                        self._piper_storage_error = str(storage_exc)
                    audit_ok = self._record_piper(
                        "PIPER_REPLAY_UNKNOWN",
                        "unknown",
                        {**details, "error": exc.to_public_dict()},
                        "INTENT_OUTCOME_UNKNOWN",
                    )
                    raise ServiceError(
                        "INTENT_OUTCOME_UNKNOWN",
                        "the replay outcome is unknown; do not retry, inspect the arm "
                        f"and the gateway evidence ({exc})",
                        status_code=503,
                        details={
                            "operation_id": operation_id,
                            "error": exc.to_public_dict(),
                            "audit_incomplete": not (unknown_ok and audit_ok),
                        },
                    ) from exc
                # A pre-dispatch failure (lease, validate transport, command
                # build) sent nothing: release the lease and close the operation
                # as ABORTED so it cannot strand SUBMITTING.
                keep_lease = False
                try:
                    self.store.update_piper_operation(
                        operation_id,
                        state=OP_ABORTED,
                        reason_code=str(exc.code or "PRE_DISPATCH_FAILED"),
                        message=str(exc),
                    )
                except StorageError:
                    pass
                self._record_piper(
                    "PIPER_REPLAY_ABORTED",
                    "aborted",
                    {**details, "error": exc.to_public_dict()},
                    str(exc.code or "PRE_DISPATCH_FAILED"),
                )
                raise self._piper_error(exc) from exc
            finally:
                if acquired is not None:
                    if keep_lease:
                        self._hold_piper_lease(acquired, holder, operation_id)
                    else:
                        self._release_piper_lease(client, acquired, holder)

            outcome = str(result.get("outcome"))
            terminal = {
                "COMPLETED": OP_COMPLETED,
                "REJECTED": OP_REJECTED,
                "ABORTED": OP_ABORTED,
                "TIMEOUT": OP_OUTCOME_UNKNOWN,
                "UNKNOWN": OP_OUTCOME_UNKNOWN,
            }.get(outcome, OP_OUTCOME_UNKNOWN)
            update_ok = True
            state_conflict = False
            current_state: str | None = None
            try:
                update_ok = self.store.cas_piper_operation(
                    operation_id,
                    expected_states=(OP_RUNNING,),
                    state=terminal,
                    reason_code=str(result.get("reason_code") or "") or None,
                    message=str(result.get("message") or "") or None,
                    result=result,
                )
                if not update_ok:
                    state_conflict = True
                    current = self.store.get_piper_operation(operation_id)
                    current_state = (current or {}).get("state")
            except StorageError as exc:
                update_ok = False
                self._piper_storage_error = str(exc)
                LOGGER.error("could not persist operation %s result: %s", operation_id, exc)
            audit_ok = self._record_piper(
                "PIPER_REPLAY_EXECUTE",
                "completed" if outcome == "COMPLETED" else outcome.lower(),
                {**details, "result": result},
                None if outcome == "COMPLETED" else str(result.get("reason_code")),
            )
            return {
                "duplicate": False,
                "operation_id": operation_id,
                "state": terminal,
                "state_conflict": state_conflict,
                "current_state": current_state,
                "trajectory_id": trajectory_id,
                "points_sha256": trajectory.get("points_sha256"),
                "lease": {"auto": auto_lease, "holder": holder},
                "result": result,
                "audit_incomplete": not (update_ok and audit_ok),
            }
        finally:
            execute_lock.release()
