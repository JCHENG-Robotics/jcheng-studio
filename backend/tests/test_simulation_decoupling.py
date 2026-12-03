"""T12-A: simulation-only execution is independent of legacy motion."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.domain.enums import Mode
from app.errors import ServiceError

from app.domain.takeover import load_takeover_config
from app.application.task_ops import ARM_JOINTS
from app.domain.models import MotionTarget
from test_task import TAKEOVER_PATH, _prepare_view, _service


@pytest.fixture()
def takeover():
    return load_takeover_config(TAKEOVER_PATH)


def test_mock_task_execution_needs_no_legacy_switch(mapping, clock, takeover, tmp_path) -> None:
    service = _service(tmp_path, mapping, clock, takeover)
    service.settings = replace(service.settings, legacy_motion_enabled=False)
    try:
        assert service._simulation_allowed() is True
        lease = service.acquire_lease("task-test", 600)
        view = takeover.preset("view_table").joints
        targets = [MotionTarget(name, view[name], 3.2) for name in ARM_JOINTS]
        preview = service.preview("task-test", targets)
        response = service.execute(
            session_id="task-test",
            lease_id=lease["lease_id"],
            preview_token=preview["preview_token"],
            command_id=preview["command_id"],
            targets=targets,
            idempotency_key="prepare-view",
        )
        assert response["simulated"] is True
        clock.advance(3.5)
        service.get_state()
        assert service.task_plan()["valid"] is True
    finally:
        service.close()


def test_hardware_mode_cannot_use_simulation(mapping, clock, takeover, tmp_path) -> None:
    service = _service(tmp_path, mapping, clock, takeover)
    service.settings = replace(
        service.settings, mode=Mode.HARDWARE, legacy_motion_enabled=False
    )
    try:
        assert service._simulation_allowed() is False
        with pytest.raises(ServiceError) as caught:
            _prepare_view(service, takeover, clock)
        assert caught.value.code == "LEGACY_MOTION_DISABLED"
    finally:
        service.close()


def test_non_simulation_adapter_is_rejected(mapping, clock, takeover, tmp_path) -> None:
    service = _service(tmp_path, mapping, clock, takeover)
    service.settings = replace(service.settings, legacy_motion_enabled=False)
    service.adapter.is_simulation = False
    try:
        assert service._simulation_allowed() is False
        with pytest.raises(ServiceError) as caught:
            _prepare_view(service, takeover, clock)
        assert caught.value.code == "LEGACY_MOTION_DISABLED"
    finally:
        service.close()


def test_simulation_does_not_call_hardware_adapter(mapping, clock, takeover, tmp_path) -> None:
    from unittest.mock import patch

    service = _service(tmp_path, mapping, clock, takeover)
    service.settings = replace(service.settings, legacy_motion_enabled=False)
    try:
        with patch(
            "app.adapters.hardware.HardwareAdapter.dispatch",
            side_effect=AssertionError("hardware dispatch called"),
        ), patch(
            "app.adapters.hardware.HardwareAdapter.chassis_pulse",
            side_effect=AssertionError("hardware chassis called"),
        ), patch(
            "app.adapters.hardware.HardwareAdapter.stop",
            side_effect=AssertionError("hardware stop called"),
        ):
            _prepare_view(service, takeover, clock)
            assert service.task_plan()["valid"] is True
    finally:
        service.close()


def test_mock_idempotency_preview_and_stop_invariants(
    mapping, clock, takeover, tmp_path
) -> None:
    service = _service(tmp_path, mapping, clock, takeover)
    service.settings = replace(service.settings, legacy_motion_enabled=False)
    try:
        lease = service.acquire_lease("sim-invariants", 600)
        view = takeover.preset("view_table").joints
        targets = [MotionTarget(name, view[name], 3.2) for name in ARM_JOINTS]
        preview = service.preview("sim-invariants", targets)
        kwargs = dict(
            session_id="sim-invariants",
            lease_id=lease["lease_id"],
            preview_token=preview["preview_token"],
            command_id=preview["command_id"],
            targets=targets,
        )
        first = service.execute(idempotency_key="sim-once", **kwargs)
        assert first["status"] == "Dispatched" and first["simulated"] is True
        replay = service.execute(idempotency_key="sim-once", **kwargs)
        assert replay == first

        preview2 = service.preview("sim-invariants", targets)
        with pytest.raises(ServiceError):
            service.execute(
                idempotency_key="sim-second",
                session_id="sim-invariants",
                lease_id=lease["lease_id"],
                preview_token=preview["preview_token"],
                command_id=preview2["command_id"],
                targets=targets,
            )
        clock.advance(3.5)
        service.get_state()
        stop = service.stop(session_id="sim-invariants")
        assert stop["state"] in {"StopObserved", "STOP_DISPATCHED", "STOP_UNKNOWN"}
        assert stop["simulated"] is True
        assert "not a hardware" in stop["evidence"].lower() or "no transport" in stop["evidence"].lower()
    finally:
        service.close()


def test_all_mock_operations_avoid_hardware_transport(
    mapping, clock, takeover, tmp_path
) -> None:
    from unittest.mock import patch

    service = _service(tmp_path, mapping, clock, takeover)
    service.settings = replace(service.settings, legacy_motion_enabled=False)
    patches = [
        patch("app.adapters.hardware.HardwareAdapter.dispatch", side_effect=AssertionError("dispatch")),
        patch("app.adapters.hardware.HardwareAdapter.dispatch_profile", side_effect=AssertionError("profile")),
        patch("app.adapters.hardware.HardwareAdapter.stop", side_effect=AssertionError("stop")),
        patch("app.adapters.hardware.HardwareAdapter.chassis_pulse", side_effect=AssertionError("chassis")),
        patch("app.adapters.gateway.GatewayClient.post_json", side_effect=AssertionError("gateway")),
    ]
    try:
        for guard in patches:
            guard.start()
        _prepare_view(service, takeover, clock)
        service.stop(session_id="task-test")
        service.chassis_pulse(
            session_id="api-approach",
            lease_id="mock-lease",
            vx=1.0,
            vy=0.0,
            duty=10.0,
            duration_s=0.5,
        )
    finally:
        for guard in patches:
            guard.stop()
        service.close()
