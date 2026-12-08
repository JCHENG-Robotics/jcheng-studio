"""The replay command is validated against the real pinned interfaces schema."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.adapters.piper_replay import trajectory_command
from app.contract_schema import (
    SCHEMA_PATH,
    SCHEMA_SHA256,
    load_messages_schema,
    validate_motion_command,
)

JOINTS = ["joint1", "joint2", "joint3", "joint4", "joint5", "joint6"]
CONTRACT = {
    "major": 0,
    "minor": 9,
    "patch": 0,
    "contract_hash": "sha256:" + "a" * 64,
}
TRAJECTORY = {
    "id": "schema-check",
    "joint_names": JOINTS,
    "points": [
        {"positions": [0.0] * 6, "time_from_start": 0.0},
        {"positions": [0.1] * 6, "time_from_start": 1.0},
    ],
}


def test_vendored_schema_is_the_pinned_v0_9_0_file() -> None:
    digest = "sha256:" + hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()
    assert digest == SCHEMA_SHA256
    schema = load_messages_schema()
    assert schema["$id"].endswith("messages.v1.schema.json")
    assert "MotionCommand" in schema["$defs"]


def test_a_published_contract_shaped_command_passes() -> None:
    command = {
        "intent_id": "intent-1",
        "idempotency_key": "idem-1",
        "lease_id": "lease-1",
        "source": "schema-test",
        "kind": "JOINT_TRAJECTORY",
        "profile": "fast",
        "contract": CONTRACT,
        "trajectory": {
            "joint_names": JOINTS,
            "points": [
                {
                    "positions": [0.0] * 6,
                    "velocities": [0.0] * 6,
                    "accelerations": [0.0] * 6,
                    "time_from_start": 0.0,
                },
                {
                    "positions": [0.1] * 6,
                    "velocities": [0.0] * 6,
                    "accelerations": [0.0] * 6,
                    "time_from_start": 1.0,
                },
            ],
        },
        "joint_names": JOINTS,
        "target_positions": [0.1] * 6,
        "max_velocity_rad_s": 2.0,
        "max_acceleration_rad_s2": 5.0,
        "duration_s": 1.0,
        "verify_bus": True,
        "require_measured_state": True,
    }
    assert validate_motion_command(command) == []


def test_the_actual_studio_command_is_not_contract_valid() -> None:
    command = trajectory_command(
        contract=CONTRACT,
        trajectory=TRAJECTORY,
        lease_id="lease-1",
        holder="jcheng-studio",
        source="jcheng-studio:piper-replay",
        intent_id="intent-1",
        idempotency_key="idem-1",
        profile_hash="sha256:profile",
    )
    errors = " ".join(validate_motion_command(command))
    # The published schema requires per-point velocities/accelerations and
    # forbids the extra holder field. The Studio refuses this command rather
    # than inventing zeros or silently dropping a field.
    assert "holder" in errors
    assert "velocities" in errors
    assert "accelerations" in errors
    assert json.loads(json.dumps(command))["holder"] == "jcheng-studio"
