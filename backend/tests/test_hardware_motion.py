from __future__ import annotations

from typing import Any

import pytest

from app.adapters.base import HardwareMotionDisabled
from app.adapters.gateway import GatewayError
from app.adapters.hardware import HardwareAdapter
from app.domain.enums import StopState, Truth
from app.domain.mapping import MappingConfig
from app.domain.models import MotionTarget
from app.safety.validation import validate_targets


def _rad(mapping: MappingConfig, joint: str, pulse: int) -> float:
    return mapping.joints[joint].raw_to_rad(pulse)


class FakeGateway:
    base_url = "http://fake-gateway"
    token = "token"

    def __init__(self, *, motion_health: bool = True) -> None:
        self.motion_health = motion_health
        self.health = {
            "status": "ok",
            "ros_ready": True,
            "battery_ready": True,
            "camera_ready": True,
            "joints_ready": True,
            "measured_ready": True,
            "motion_enabled": motion_health,
        }
        self.state: dict[str, Any] = {}
        self.motion_status: dict[str, Any] = {
            "state": "idle",
            "command_id": None,
            "tolerance_pulses": 3,
            "measured": {},
        }
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.fail: GatewayError | None = None

    def get_json(self, path: str) -> dict[str, Any]:
        if path == "/health":
            return dict(self.health)
        if path == "/state":
            return self.state
        if path == "/motion/status":
            return dict(self.motion_status)
        raise GatewayError(f"unexpected GET {path}")

    def post_json(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        self.posts.append((path, body))
        if self.fail is not None:
            raise self.fail
        if path == "/motion/dispatch":
            return {"status": "dispatched", "command_id": body["command_id"]}
        if path == "/motion/stop":
            return {"status": "stop_dispatched", "command_id": body.get("command_id")}
        raise GatewayError(f"unexpected POST {path}")


def _state(mapping: MappingConfig, *, measured_pulse: int = 500) -> dict[str, Any]:
    joints = {}
    measured = {}
    for name in mapping.joints:
        pulse = measured_pulse if name == "joint1" else 500
        joints[name] = {
            "position_rad": _rad(mapping, name, 500),
            "target_rad": _rad(mapping, name, 500),
            "truth": "commanded",
            "validity": "valid",
            "sample_age_ms": 5,
        }
        measured[name] = {
            "position_rad": _rad(mapping, name, pulse),
            "raw_position": pulse,
            "truth": "measured",
            "validity": "valid",
            "sample_age_ms": 5,
        }
    return {
        "joints": joints,
        "measured": measured,
        "measured_ready": True,
        "ros_time_ns": 1,
    }


def _adapter(
    mapping: MappingConfig,
    clock,
    *,
    supervised: bool = True,
) -> tuple[HardwareAdapter, FakeGateway]:
    adapter = HardwareAdapter(
        mapping,
        clock=clock,
        gateway_url="http://fake-gateway",
        gateway_token="token",
        motion_enabled=True,
        supervised=supervised,
        # These tests cover the deprecated transport in isolation; the
        # default-disabled policy is covered by test_legacy_motion_disabled.py.
        legacy_motion=True,
    )
    gateway = FakeGateway()
    gateway.state = _state(mapping)
    adapter._gateway = gateway
    return adapter, gateway


def _one(mapping: MappingConfig, joint: str = "joint1", rad: float = 0.05) -> list[dict]:
    outcome = validate_targets(
        mapping,
        [MotionTarget(joint, rad, 1.0)],
        current_targets={joint: 0.0},
    )
    assert outcome.valid, [issue.code for issue in outcome.errors]
    return outcome.normalized


def test_supervised_capabilities_are_narrower(mapping, clock) -> None:
    adapter, _ = _adapter(mapping, clock)
    caps = adapter.capabilities
    assert caps.hardware_motion is True
    assert caps.supervised_motion is True
    assert caps.single_joint_only is True
    assert caps.max_step_rad < mapping.safety.max_step_rad
    assert caps.min_duration_s >= 1.0
    assert caps.motion_mode == "supervised"


def test_snapshot_prefers_measured_positions(mapping, clock) -> None:
    adapter, _ = _adapter(mapping, clock)
    state = adapter.snapshot()
    joint1 = next(item for item in state.joints if item.name == "joint1")
    assert joint1.truth is Truth.MEASURED
    assert joint1.position_rad == pytest.approx(_rad(mapping, "joint1", 500))
    assert joint1.target_rad == pytest.approx(_rad(mapping, "joint1", 500))
    assert state.capabilities.hardware_motion is True
    assert not any(
        fault.code == "GATEWAY_MOTION_DISABLED" for fault in state.faults
    )


def test_snapshot_labels_the_vendor_cache_as_commanded(mapping, clock) -> None:
    """The gateway's measured block is the vendor command cache (2026-11-21)."""
    adapter, gateway = _adapter(mapping, clock)
    for item in gateway.state["measured"].values():
        item["truth"] = "commanded"
        item["source"] = "/controller_manager/servo_states (command cache)"
    state = adapter.snapshot()
    joint1 = next(item for item in state.joints if item.name == "joint1")
    assert joint1.truth is Truth.COMMANDED
    assert joint1.position_rad == pytest.approx(_rad(mapping, "joint1", 500))

    # A later bus read is preferred and labelled measured_on_demand.
    gateway.state["actual"] = {
        "joint1": {
            "position_rad": _rad(mapping, "joint1", 502),
            "raw_position": 502,
            "truth": "measured_on_demand",
            "validity": "valid",
            "sample_age_ms": 5,
            "source": "vendor://bus-servo/get_state",
        }
    }
    adapter._state_at = -1e9
    state = adapter.snapshot()
    joint1 = next(item for item in state.joints if item.name == "joint1")
    assert joint1.truth is Truth.MEASURED_ON_DEMAND
    assert joint1.raw_position == 502


def test_gateway_motion_disabled_blocks_dispatch(mapping, clock) -> None:
    adapter, gateway = _adapter(mapping, clock)
    gateway.health["motion_enabled"] = False
    state = adapter.snapshot()
    assert state.capabilities.hardware_motion is False
    assert any(
        fault.code == "GATEWAY_MOTION_DISABLED" for fault in state.faults
    )
    with pytest.raises(HardwareMotionDisabled):
        adapter.dispatch(_one(mapping), "cmd_8")


def test_motion_disabled_adapter_stays_read_only(mapping, clock) -> None:
    adapter = HardwareAdapter(
        mapping,
        clock=clock,
        gateway_url="http://fake-gateway",
        gateway_token="token",
        motion_enabled=False,
        legacy_motion=True,
    )
    gateway = FakeGateway()
    gateway.state = _state(mapping)
    adapter._gateway = gateway
    state = adapter.snapshot()
    assert state.capabilities.hardware_motion is False
    assert any(
        fault.code == "HARDWARE_MOTION_DISABLED" for fault in state.faults
    )
    with pytest.raises(HardwareMotionDisabled):
        adapter.dispatch(_one(mapping), "cmd_9")


def test_legacy_hardware_dispatch_is_retired(mapping, clock, settings) -> None:
    from app.adapters.base import HardwareMotionDisabled

    adapter, gateway = _adapter(mapping, clock)
    before = len(gateway.posts)
    with pytest.raises(HardwareMotionDisabled):
        adapter.dispatch([{"joint": "joint1", "target_rad": 0.1, "duration_s": 1.0}], "cmd")
    with pytest.raises(HardwareMotionDisabled):
        adapter.dispatch_profile([], [], "cmd")
    assert len(gateway.posts) == before


def test_legacy_hardware_stop_and_chassis_are_retired(mapping, clock, settings) -> None:
    from app.adapters.base import HardwareMotionDisabled

    adapter, gateway = _adapter(mapping, clock)
    before = len(gateway.posts)
    with pytest.raises(HardwareMotionDisabled):
        adapter.chassis_pulse({})
    result = adapter.stop("cmd")
    assert result.state is StopState.STOP_UNKNOWN
    assert result.evidence == "no transport request was sent"
    assert len(gateway.posts) == before
