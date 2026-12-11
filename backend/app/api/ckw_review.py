"""Read-only review of finalized local ckw captures."""

import base64
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import struct

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/ckw-review")


def root():
    return Path(os.environ.get("JCHENG_CKW_REVIEW_ROOT") or
                "~/.local/share/jcheng/ckw-capture").expanduser().resolve()


def read_episode(index):
    directory = root()
    path = directory / f"episode-{index:06d}.sqlite3"
    if index < 0 or not path.is_file() or path.is_symlink():
        raise HTTPException(404, "回合不存在")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    connection.row_factory = sqlite3.Row
    return closing(connection)


def details(db):
    return json.loads(db.execute("SELECT details FROM episode").fetchone()[0])


@router.get("/episodes")
def episodes():
    rows = []
    for path in sorted(root().glob("episode-*.sqlite3"), reverse=True):
        try:
            index = int(path.stem.removeprefix("episode-"))
            with read_episode(index) as db:
                rows.append(details(db))
        except (HTTPException, sqlite3.Error, ValueError, TypeError):
            continue
    return rows


@router.get("/episodes/{index}")
def timeline(index: int):
    with read_episode(index) as db:
        meta = details(db)
        stamps = [row[0] for row in db.execute(
            "SELECT camera_monotonic_ns FROM observations ORDER BY frame_index"
        )]
    return {"episode": meta, "timeline_ms": [(stamp - meta["start_monotonic_ns"]) / 1e6 for stamp in stamps]}


def image(data, mime):
    return f"data:image/{mime};base64," + base64.b64encode(data).decode("ascii")


def hand_state(feedback):
    motor = bytes.fromhex(feedback["281"][1])
    touch = bytes.fromhex(feedback["381"][1])
    motors = [struct.unpack_from("<ihhhh", motor, 4 + index * 12) for index in range(4)]
    pads = [struct.unpack_from("<ffHHI", touch, index * 16) for index in range(3)]
    return {
        "motors": [{"hall": hall, "speed": speed, "current_ma": current, "temperature_c": temp,
                    "angle_deg": angle / 100} for hall, speed, current, temp, angle in motors],
        "touch": [{"normal_n": normal, "tangential_n": tangent,
                   "direction_deg": direction if direction != 0xFFFF else None, "proximity": proximity}
                  for normal, tangent, direction, _, proximity in pads],
    }


@router.get("/episodes/{index}/frames/{frame}")
def observation(index: int, frame: int):
    with read_episode(index) as db:
        row = db.execute("SELECT * FROM observations WHERE frame_index = ?", (frame,)).fetchone()
        if row is None:
            raise HTTPException(404, "帧不存在")
        stamp = row["camera_monotonic_ns"]
        images = {"hand": image(row["hand_jpeg"], "jpeg")}
        if "top_jpeg" in row.keys() and row["top_jpeg"]:
            images["top"] = image(row["top_jpeg"], "jpeg")
        imu = {}
        if "realsense_refs" in row.keys():
            for role, timestamp in json.loads(row["realsense_refs"]).items():
                record = db.execute(
                    "SELECT image FROM realsense_frames WHERE monotonic_ns = ? AND stream = ?", (timestamp, role)
                ).fetchone()
                if record:
                    images[role] = image(record[0], "png")
            for sensor in ("accel", "gyro"):
                record = db.execute(
                    """SELECT monotonic_ns, x, y, z FROM imu
                       WHERE sensor = ? AND monotonic_ns BETWEEN ? AND ?
                       ORDER BY ABS(monotonic_ns - ?) LIMIT 1""",
                    (sensor, stamp - 150_000_000, stamp + 150_000_000, stamp),
                ).fetchone()
                if record:
                    imu[sensor] = {"offset_ms": (record[0] - stamp) / 1e6, "xyz": list(record)[1:]}
        feedback = json.loads(row["feedback"])
    return {"frame": frame, "images": images, "imu": imu,
            "joints_deg": [value / 1000 for value in json.loads(row["piper_joint_mdeg"])],
            "hand": hand_state(feedback)}
