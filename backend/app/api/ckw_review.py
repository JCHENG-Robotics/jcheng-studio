"""Review finalized ckw captures and store annotations in a separate database."""

import base64
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import struct
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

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


Verdict = Literal["pending", "pass", "fail"]


class ReviewUpdate(BaseModel):
    saved_at: str = Field(min_length=1, max_length=80)
    verdict: Verdict
    note: str = Field(default="", max_length=1000)
    revision: int = Field(ge=0)


def review_path():
    return root() / "reviews.sqlite3"


def reviews():
    path = review_path()
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews'").fetchone() is None:
            return {}
        return {(row["episode_index"], row["saved_at"]): {
            key: row[key] for key in ("verdict", "note", "revision", "updated_at")
        } for row in db.execute("SELECT * FROM reviews")}


@router.put("/episodes/{index}/review")
def save_review(index: int, body: ReviewUpdate):
    with read_episode(index) as source:
        if details(source)["saved_at"] != body.saved_at:
            raise HTTPException(409, "回合已变化，请刷新后重试。")
    updated_at = datetime.now(timezone.utc).isoformat()
    with closing(sqlite3.connect(review_path())) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                episode_index INTEGER NOT NULL, saved_at TEXT NOT NULL,
                verdict TEXT NOT NULL, note TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL,
                PRIMARY KEY (episode_index, saved_at)
            )
        """)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT revision FROM reviews WHERE episode_index=? AND saved_at=?",
                         (index, body.saved_at)).fetchone()
        if (row[0] if row else 0) != body.revision:
            raise HTTPException(409, "这个回合的审核已在另一处更新。请刷新核对后再保存。")
        revision = body.revision + 1
        db.execute("""
            INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(episode_index, saved_at) DO UPDATE SET
                verdict=excluded.verdict, note=excluded.note, revision=excluded.revision, updated_at=excluded.updated_at
        """, (index, body.saved_at, body.verdict, body.note, revision, updated_at))
    return {"verdict": body.verdict, "note": body.note, "revision": revision, "updated_at": updated_at}


@router.get("/episodes")
def episodes(verdict: Verdict | None = None):
    stored = reviews()
    rows = []
    for path in sorted(root().glob("episode-*.sqlite3"), reverse=True):
        try:
            index = int(path.stem.removeprefix("episode-"))
            with read_episode(index) as db:
                meta = details(db)
                review = stored.get((index, meta["saved_at"]))
                if verdict is None or verdict == (review["verdict"] if review else "pending"):
                    rows.append({**meta, "review": review})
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
    meta["review"] = reviews().get((index, meta["saved_at"]))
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
