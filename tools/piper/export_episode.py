#!/usr/bin/env python3
"""Export a recorded LeRobot episode as a bounded PiPER replay trajectory.

The capture service stores the commanded joint action in the episode parquet
``action`` column (float32). For the single-arm left pair the vector is six
joint angles in degrees plus a normalized gripper value; the exact feature
names come from ``meta/info.json``. This tool:

1. reads one episode's action column (pyarrow, installed with the lerobot
   environment; the tool imports it lazily);
2. selects the six joints of one arm and converts degrees to radians;
3. checks every point against the PiPER firmware command envelope;
4. downsamples to at most ``--max-waypoints`` points and refuses a motion
   faster than ``--max-speed-deg-s`` (no time scaling in this version);
5. writes a replay JSON with source provenance and a canonical start pose.

The first point is the recorded start pose. The system executor requires the
measured pose to be within 0.09 rad of it; it never pulls the arm to the start.
The JSON is imported into the Studio replay surface, which forwards the
``JOINT_TRAJECTORY`` command to the system gateway.

Usage on the Orin (lerobot python):

    /opt/miniforge3/envs/lerobot/bin/python tools/piper/export_episode.py \
      --dataset ~/Areas/robotics-lab/piper_datasets/<dataset> \
      --episode 0 --arm left \
      --out-dir ~/jcheng/piper_trajectories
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export a PiPER teach episode as a replay JSON")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--episode", type=int, default=0)
    parser.add_argument("--column", default="action")
    parser.add_argument("--arm", choices=("auto", "left", "right", "single"), default="auto")
    parser.add_argument("--unit", choices=("deg", "rad"), default="deg")
    parser.add_argument("--fps", type=float, default=0.0)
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
        _fail("the episode has no action rows")
    names = _feature_names(info, args.column)
    joint_indices, gripper_index = _joint_index(names, args.arm)
    width = len(rows[0])
    if max(joint_indices) >= width:
        _fail(
            f"action width {width} is smaller than the selected joint indices "
            f"{joint_indices}; feature names: {names}"
        )
    _ = gripper_index  # recorded but not replayed in this version

    indices = _downsample(len(rows), args.max_waypoints)
    points: list[dict[str, Any]] = []
    previous: list[float] | None = None
    previous_time = 0.0
    max_speed = 0.0
    for order, row_index in enumerate(indices):
        values = [float(rows[row_index][index]) for index in joint_indices]
        positions = [
            math.radians(value) if args.unit == "deg" else value for value in values
        ]
        for name, value in zip(JOINT_NAMES, positions):
            lower, upper = FIRMWARE_ENVELOPE_DEG[name]
            value_deg = math.degrees(value)
            if not (
                lower - ENVELOPE_TOLERANCE_DEG
                <= value_deg
                <= upper + ENVELOPE_TOLERANCE_DEG
            ):
                _fail(
                    f"frame {row_index}: {name}={value_deg:+.2f} deg is outside "
                    "the firmware envelope; check --unit and the episode"
                )
        offset = row_index / fps
        if order and previous is not None:
            dt = offset - previous_time
            if dt <= 0:
                _fail("timestamp is not increasing; pass --fps")
            for name, old, new in zip(JOINT_NAMES, previous, positions):
                speed = abs(math.degrees(new - old)) / dt
                max_speed = max(max_speed, speed)
                if speed > args.max_speed_deg_s + 1e-9:
                    _fail(
                        f"{name} moves {speed:.2f} deg/s at frame {row_index}, "
                        f"above {args.max_speed_deg_s:.1f} deg/s; pick a slower "
                        "episode (no time scaling in this version)"
                    )
        points.append({"positions": positions, "time_from_start": offset})
        previous = positions
        previous_time = offset

    duration = points[-1]["time_from_start"]
    if duration > args.max_duration_s:
        _fail(f"episode duration {duration:.1f}s exceeds {args.max_duration_s:.0f}s")

    name = args.name.strip() or datetime.now(timezone.utc).strftime(
        f"episode{args.episode}-%Y%m%dT%H%M%SZ"
    )
    if not name or any(
        ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
        for ch in name
    ):
        _fail("--name may contain letters, digits, '.', '_' and '-' only")
    digest = hashlib.sha256(parquet_path.read_bytes()).hexdigest()
    document = {
        "schema_version": 1,
        "id": name,
        "name": name,
        "joint_names": list(JOINT_NAMES),
        "unit": "rad",
        "points": points,
        "source": {
            "kind": "lerobot_episode",
            "dataset": str(dataset),
            "episode": int(args.episode),
            "task": str(info.get("task", "") or ""),
            "unit": args.unit,
            "column": args.column,
            "arm": args.arm,
            "feature_names": names,
            "frames": len(rows),
            "fps": fps,
            "parquet": str(parquet_path),
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
        "operator": args.operator,
        "source_sha256": f"sha256:{digest}",
    }
    print(f"episode   : {dataset} #{args.episode} ({len(rows)} frames @ {fps:g} fps)")
    print(f"action    : {names or 'unnamed 7/14 vector'}")
    print(f"points    : {len(points)} (from {len(rows)} frames), {duration:.1f}s")
    print(f"max speed : {max_speed:.2f} deg/s (limit {args.max_speed_deg_s:.1f})")
    print(
        "start deg : "
        + ", ".join(f"{math.degrees(value):+.3f}" for value in points[0]["positions"])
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
