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


def test_the_actual_studio_command_is_contract_valid_with_real_derivatives() -> None:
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
    assert validate_motion_command(command) == []
    # The published schema forbids the non-contract holder field; the gateway
    # binds the lease holder from lease_id (the gateway contract documents it).
    assert "holder" not in command
    points = command["trajectory"]["points"]
    # Real finite differences, not zeros: 0.1 rad over 1.0 s.
    assert points[0]["velocities"] == [0.1] * 6
    assert points[1]["velocities"] == [0.1] * 6
    assert points[0]["accelerations"] == [0.0] * 6
    assert points[1]["accelerations"] == [0.0] * 6
    assert json.loads(json.dumps(command))["lease_id"] == "lease-1"


def test_studio_command_derivatives_track_waypoint_transitions() -> None:
    trajectory = {
        "id": "schema-slope",
        "joint_names": JOINTS,
        "points": [
            {"positions": [0.0] * 6, "time_from_start": 0.0},
            {"positions": [0.2] * 6, "time_from_start": 1.0},
            {"positions": [0.2] * 6, "time_from_start": 2.0},
        ],
    }
    command = trajectory_command(
        contract=CONTRACT,
        trajectory=trajectory,
        lease_id="lease-1",
        holder="jcheng-studio",
        source="jcheng-studio:piper-replay",
        intent_id="intent-1",
        idempotency_key="idem-1",
    )
    points = command["trajectory"]["points"]
    assert points[0]["velocities"][0] == 0.2
    assert points[1]["velocities"][0] == 0.0
    assert points[2]["velocities"][0] == 0.0
    # Deceleration from 0.2 rad/s to 0 over 1 s is reported at point 1.
    assert points[1]["accelerations"][0] == -0.2
    assert validate_motion_command(command) == []
