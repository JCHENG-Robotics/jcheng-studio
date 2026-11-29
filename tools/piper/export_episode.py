#!/usr/bin/env python3
"""Export a recorded LeRobot episode as a bounded PiPER replay trajectory.

The capture service stores two 7-vectors per frame: ``action`` (the commanded
teleop target) and ``observation.state`` (the follower's measured position).
For the single-arm left pair both are six joints plus a gripper; the exact
feature names come from ``meta/info.json``.

The capture stack normalizes the joints with the plugin calibration
(``RANGE_M100_100``: -100..100 over the vendor range) and stores the gripper
separately. A raw ``action`` replay therefore cannot be sent to the firmware:
it is normalized, the follower frame uses different zeros, and a teleop
episode can move at >100 deg/s. This tool:

1. reads one episode column with pyarrow (installed with the lerobot
   environment; the tool imports it lazily);
2. optionally selects a frame window and unnormalizes ``m100_100`` values with
   the plugin's per-joint calibration (``--norm-mode m100_100``);
3. converts to radians and checks every point against the PiPER firmware
   command envelope;
4. downsamples to at most ``--max-waypoints`` points, time-scales the window
   with ``--time-scale``, and refuses a plan faster than
   ``--max-speed-deg-s``;
5. optionally prepends a slow transition from the measured ``--start-pose`` to
   the recorded window start, because the system executor requires the first
   point to match the measured pose within 0.09 rad and never pulls the arm to
   the start;
6. writes a replay JSON with source provenance and a canonical start pose.

Without ``--start-pose`` the first point is the recorded window start and the
arm must already be there. The JSON is imported into the Studio replay surface,
which forwards the ``JOINT_TRAJECTORY`` command to the system gateway.

Usage on the Orin (lerobot python):

    /opt/miniforge3/envs/lerobot/bin/python tools/piper/export_episode.py \
      --dataset ~/Areas/robotics-lab/piper_datasets/<dataset> \
      --episode 50 --column observation.state --norm-mode m100_100 \
      --start-frame 311 --end-frame 336 --time-scale 19.5 \
      --start-pose 7.86,0.0,-0.295,31.306,14.416,4.35 \
      --name merch_ep50_return --out-dir ~/jcheng/piper_trajectories
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

JOINT_NAMES = ("joint1", "joint2", "joint3", "joint4", "joint5", "joint6")

# Firmware command envelope (piper_sdk 0.6.2 JointCtrl; R38). The firmware
# clamps targets outside these values even when the SDK software limit is off.
# These are the vendor command frame limits, not the URDF limits.
FIRMWARE_ENVELOPE_DEG = {
    "joint1": (-150.0, 150.0),
    "joint2": (0.0, 180.0),
    "joint3": (-170.0, 0.0),
    "joint4": (-100.0, 100.0),
    "joint5": (-70.0, 70.0),
    "joint6": (-120.0, 120.0),
}
ENVELOPE_TOLERANCE_DEG = 0.25

# Plugin calibration (lerobot_robot_piper.piper_follower) in degrees. Captured
# m100_100 values unnormalize over these ranges; the firmware envelope above is
# the command limit, not this calibration. joint5 is the plugin's +/-65; the
# firmware accepts +/-70.
JOINT_CALIBRATION_DEG = {
    "joint1": (-150.0, 150.0),
    "joint2": (0.0, 180.0),
    "joint3": (-170.0, 0.0),
    "joint4": (-100.0, 100.0),
    "joint5": (-65.0, 65.0),
    "joint6": (-100.0, 130.0),
}

DEFAULT_MAX_WAYPOINTS = 20
DEFAULT_MAX_SPEED_DEG_S = 3.0
DEFAULT_MAX_DURATION_S = 30.0


def _fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def _feature_names(info: dict[str, Any], column: str) -> list[str]:
    features = info.get("features") if isinstance(info.get("features"), dict) else {}
    feature = features.get(column) if isinstance(features, dict) else None
    if not isinstance(feature, dict):
        return []
    names = feature.get("names") or feature.get("feature_names") or []
    return [str(name) for name in names] if isinstance(names, list) else []


def _joint_index(names: list[str], arm: str) -> tuple[list[int], int | None]:
    """Map one arm's six joints (and gripper) to action-vector indices."""
    if not names:
        if arm == "right":
            return list(range(7, 13)), 13
        return list(range(6)), 6
    lowered = [name.lower() for name in names]
    has_left = any(name.startswith("left_") for name in lowered)
    has_right = any(name.startswith("right_") for name in lowered)
    chosen = arm
    if arm == "auto":
        chosen = "left" if has_left else "right" if has_right else "single"
    prefix = f"{chosen}_" if chosen in ("left", "right") else ""
    indices: list[int] = []
    for joint in JOINT_NAMES:
        candidates = [
            index
            for index, name in enumerate(lowered)
            if name == f"{prefix}{joint}.pos"
            or name == f"{prefix}{joint}"
            or name == f"{joint}.pos"
            or name == joint
        ]
        if not candidates:
            _fail(f"action feature names do not contain {prefix}{joint}.pos: {names}")
        indices.append(candidates[0])
    gripper = None
    for index, name in enumerate(lowered):
        if name in (f"{prefix}gripper.pos", f"{prefix}gripper", "gripper.pos", "gripper"):
            gripper = index
            break
    return indices, gripper


def _read_episode(dataset: Path, episode: int, column: str) -> tuple[list[list[float]], Path]:
    try:
        import pyarrow.parquet as parquet
    except ImportError:
        _fail(
            "pyarrow is not installed in this interpreter; run the tool with the "
            "lerobot environment python"
        )
        raise AssertionError("unreachable")

    direct = dataset / "data" / "chunk-000" / f"episode_{episode:06d}.parquet"
    if direct.is_file():
        table = parquet.read_table(direct, columns=[column])
        return [list(row) for row in table.column(column).to_pylist()], direct

    candidates = sorted((dataset / "data").rglob("*.parquet"))
    if not candidates:
        _fail(f"no parquet files under {dataset / 'data'}")
    for path in candidates:
        table = parquet.read_table(path)
        if "episode_index" not in table.column_names:
            continue
        mask = [
            int(value) == int(episode)
            for value in table.column("episode_index").to_pylist()
        ]
        if not any(mask):
            continue
        table = table.filter(mask)
        return [list(row) for row in table.column(column).to_pylist()], path
    _fail(f"episode {episode} is not present in {dataset}")
    raise AssertionError("unreachable")


def _downsample(count: int, maximum: int) -> list[int]:
    if count <= maximum:
        return list(range(count))
    indices = []
    for step in range(maximum):
        indices.append(round(step * (count - 1) / (maximum - 1)))
    unique: list[int] = []
    for index in indices:
        if not unique or index > unique[-1]:
            unique.append(index)
    if unique[-1] != count - 1:
        unique[-1] = count - 1
    return unique


def _check_envelope(name: str, value_deg: float, label: str) -> None:
    lower, upper = FIRMWARE_ENVELOPE_DEG[name]
    if not (
        lower - ENVELOPE_TOLERANCE_DEG
        <= value_deg
        <= upper + ENVELOPE_TOLERANCE_DEG
    ):
        _fail(
            f"{label}: {name}={value_deg:+.2f} deg is outside the firmware "
            "envelope; check the column, norm mode and the episode"
        )


def _parse_start_pose(text: str) -> list[float]:
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != len(JOINT_NAMES):
        _fail("--start-pose must be six comma-separated degrees")
    try:
        values = [float(part) for part in parts]
    except ValueError:
        _fail("--start-pose must be six comma-separated degrees")
        raise AssertionError("unreachable")
    for name, value in zip(JOINT_NAMES, values):
        _check_envelope(name, value, "start pose")
    return values


def _to_positions(values: list[float], norm_mode: str, unit: str) -> list[float]:
    if norm_mode == "m100_100":
        positions: list[float] = []
        for name, value in zip(JOINT_NAMES, values):
            if not -100.5 <= value <= 100.5:
                _fail(
                    f"{name}={value:+.2f} is not an m100_100 value; the column "
                    "may already be in degrees"
                )
            lower, upper = JOINT_CALIBRATION_DEG[name]
            degrees = lower + (value + 100.0) / 200.0 * (upper - lower)
            positions.append(math.radians(degrees))
        return positions
    return [math.radians(value) if unit == "deg" else value for value in values]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export a PiPER teach episode as a replay JSON")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--episode", type=int, default=0)
    parser.add_argument("--column", default="action")
    parser.add_argument("--norm-mode", choices=("none", "m100_100"), default="none")
    parser.add_argument("--arm", choices=("auto", "left", "right", "single"), default="auto")
    parser.add_argument("--unit", choices=("deg", "rad"), default="deg")
    parser.add_argument("--fps", type=float, default=0.0)
    parser.add_argument("--start-frame", type=int, default=0)
    parser.add_argument("--end-frame", type=int, default=-1)
    parser.add_argument("--time-scale", type=float, default=1.0)
    parser.add_argument("--start-pose", default="")
    parser.add_argument("--transition-speed-deg-s", type=float, default=0.0)
    parser.add_argument("--task", default="")
    parser.add_argument("--max-waypoints", type=int, default=DEFAULT_MAX_WAYPOINTS)
    parser.add_argument("--max-speed-deg-s", type=float, default=DEFAULT_MAX_SPEED_DEG_S)
    parser.add_argument("--max-duration-s", type=float, default=DEFAULT_MAX_DURATION_S)
    parser.add_argument("--out-dir", default=str(Path.home() / "jcheng" / "piper_trajectories"))
    parser.add_argument("--name", default="")
    parser.add_argument("--operator", default=os.environ.get("USER", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    dataset = Path(args.dataset).expanduser().resolve()
    info_path = dataset / "meta" / "info.json"
    if not info_path.is_file():
        _fail(f"{info_path} is missing")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    fps = float(args.fps or info.get("fps", 0.0))
    if fps <= 0:
        _fail("fps is not in meta/info.json; pass --fps")
    if not 1 <= args.max_waypoints <= 20:
        _fail("--max-waypoints must be 1..20")
    if args.max_speed_deg_s <= 0 or args.max_speed_deg_s > 5.0:
        _fail("--max-speed-deg-s must be 0..5")

    rows, parquet_path = _read_episode(dataset, args.episode, args.column)
    if not rows:
        _fail("the episode has no rows")
    names = _feature_names(info, args.column)
    joint_indices, gripper_index = _joint_index(names, args.arm)
    width = len(rows[0])
    if max(joint_indices) >= width:
        _fail(
            f"column width {width} is smaller than the selected joint indices "
            f"{joint_indices}; feature names: {names}"
        )
    _ = gripper_index  # recorded but not replayed in this version

    if args.start_frame < 0:
        _fail("--start-frame must be >= 0")
    if args.end_frame < 0:
        end_frame = len(rows)
    else:
        end_frame = args.end_frame
    if end_frame > len(rows) or end_frame - args.start_frame < 2:
        _fail(
            f"frame window {args.start_frame}..{end_frame} must contain at "
            f"least 2 of {len(rows)} frames"
        )
    window = rows[args.start_frame:end_frame]
    if args.time_scale <= 0 or args.time_scale > 60:
        _fail("--time-scale must be in (0, 60]")
    if args.norm_mode == "m100_100" and args.unit != "deg":
        _fail("--norm-mode m100_100 produces degrees; --unit must be deg")
    transition_speed = args.transition_speed_deg_s or args.max_speed_deg_s
    if transition_speed <= 0 or transition_speed > args.max_speed_deg_s:
        _fail("--transition-speed-deg-s must be in (0, --max-speed-deg-s]")
    start_pose_deg = (
        _parse_start_pose(args.start_pose) if args.start_pose.strip() else None
    )

    window_positions: list[list[float]] = []
    for offset, row in enumerate(window):
        values = [float(row[index]) for index in joint_indices]
        positions = _to_positions(values, args.norm_mode, args.unit)
        for name, value in zip(JOINT_NAMES, positions):
            _check_envelope(
                name,
                math.degrees(value),
                f"frame {args.start_frame + offset}",
            )
        window_positions.append(positions)

    recorded_max = max(
        1, args.max_waypoints - (1 if start_pose_deg is not None else 0)
    )
    indices = _downsample(len(window), recorded_max)
    points: list[dict[str, Any]] = []
    transition_duration = 0.0
    if start_pose_deg is not None:
        first = window_positions[indices[0]]
        max_delta = max(
            abs(math.degrees(new) - old)
            for old, new in zip(start_pose_deg, first)
        )
        transition_duration = max(0.5, max_delta / transition_speed)
        points.append(
            {
                "positions": [math.radians(value) for value in start_pose_deg],
                "time_from_start": 0.0,
            }
        )
    for row_index in indices:
        points.append(
            {
                "positions": window_positions[row_index],
                "time_from_start": transition_duration
                + row_index / fps * args.time_scale,
            }
        )

    max_speed = 0.0
    previous_point = points[0]
    for current_point in points[1:]:
        dt = (
            current_point["time_from_start"]
            - previous_point["time_from_start"]
        )
        if dt <= 0:
            _fail("timestamps are not increasing; check the window and fps")
        for name, old, new in zip(
            JOINT_NAMES,
            previous_point["positions"],
            current_point["positions"],
        ):
            speed = abs(math.degrees(new - old)) / dt
            max_speed = max(max_speed, speed)
            if speed > args.max_speed_deg_s + 1e-9:
                _fail(
                    f"{name} moves {speed:.2f} deg/s at "
                    f"{current_point['time_from_start']:.2f}s, above "
                    f"{args.max_speed_deg_s:.1f} deg/s; lower --time-scale "
                    "or select a slower window"
                )
        previous_point = current_point

    duration = points[-1]["time_from_start"]
    if duration > args.max_duration_s:
        _fail(
            f"plan duration {duration:.1f}s exceeds "
            f"{args.max_duration_s:.0f}s"
        )

    name = args.name.strip() or datetime.now(timezone.utc).strftime(
        f"episode{args.episode}-%Y%m%dT%H%M%SZ"
    )
    if not name or any(
        ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
        for ch in name
    ):
        _fail("--name may contain letters, digits, '.', '_' and '-' only")
    digest = hashlib.sha256(parquet_path.read_bytes()).hexdigest()
    source: dict[str, Any] = {
        "kind": "lerobot_episode",
        "dataset": str(dataset),
        "episode": int(args.episode),
        "task": str(args.task or info.get("task", "") or ""),
        "unit": "m100_100" if args.norm_mode == "m100_100" else args.unit,
        "column": args.column,
        "arm": args.arm,
        "feature_names": names,
        "frames": len(rows),
        "fps": fps,
        "parquet": str(parquet_path),
        "norm_mode": args.norm_mode,
        "calibration_deg": {
            name: list(bounds)
            for name, bounds in JOINT_CALIBRATION_DEG.items()
        },
        "frame_window": [args.start_frame, end_frame],
        "time_scale": args.time_scale,
    }
    if start_pose_deg is not None:
        source["transition"] = {
            "start_pose_deg": start_pose_deg,
            "duration_s": transition_duration,
            "speed_deg_s": transition_speed,
        }
    document = {
        "schema_version": 1,
        "id": name,
        "name": name,
        "joint_names": list(JOINT_NAMES),
        "unit": "rad",
        "points": points,
        "source": source,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "operator": args.operator,
        "source_sha256": f"sha256:{digest}",
    }
    print(
        f"episode   : {dataset} #{args.episode} "
        f"({len(rows)} frames @ {fps:g} fps)"
    )
    print(f"column    : {args.column} ({names or 'unnamed 7/14 vector'})")
    print(
        f"window    : frames {args.start_frame}..{end_frame - 1}, "
        f"time-scale {args.time_scale:g}x"
    )
    if start_pose_deg is not None:
        print(
            "transition: "
            + ", ".join(f"{value:+.3f}" for value in start_pose_deg)
            + f" -> recorded start, {transition_duration:.1f}s"
        )
    print(
        f"points    : {len(points)} "
        f"(from {end_frame - args.start_frame} frames), {duration:.1f}s"
    )
    print(f"max speed : {max_speed:.2f} deg/s (limit {args.max_speed_deg_s:.1f})")
    print(
        "start deg : "
        + ", ".join(f"{math.degrees(value):+.3f}" for value in points[0]["positions"])
    )
    print(
        "end deg   : "
        + ", ".join(f"{math.degrees(value):+.3f}" for value in points[-1]["positions"])
    )
    print(f"source sha: sha256:{digest[:16]}…")
    if args.dry_run:
        print("dry run: no file written")
        return 0
    out_dir = Path(args.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote     : {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
