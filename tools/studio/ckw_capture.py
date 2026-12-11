"""Read-only PiPER/DexHand recorder. One SQLite file per saved episode."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from glob import glob
import json
import logging
from pathlib import Path
import select
import socket
import sqlite3
import struct
import threading
import time

import cv2
import uvicorn
from fastapi import FastAPI, HTTPException
from starlette.responses import StreamingResponse

ARM = (0x2A5, 0x2A6, 0x2A7)
HAND = (0x281, 0x381)
REQUIRED = ARM + HAND
MAX_AGE_NS = 150_000_000
MAX_CAMERA_AGE_NS = 150_000_000
SCHEMA = "studio.ckw.observation.v2"


class Recorder:
    def __init__(self, options):
        self.options = options
        self.root = options.root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.latest = {}
        self.images = {}
        self.connected = False
        self.preview = True
        self.error = None
        self.episode = None
        self.rows = []
        for path in sorted(self.root.glob("episode-*.sqlite3")):
            with sqlite3.connect(path) as db:
                row = db.execute("SELECT details FROM episode").fetchone()
                self.rows.append(json.loads(row[0]))
        self.workers = []

    def launch(self):
        sources = [(self.receive_can, ()), (self.receive_camera, ("hand", self.options.camera))]
        if self.options.top:
            sources.append((self.receive_camera, ("top", self.options.top)))
        for target, args in sources:
            worker = threading.Thread(target=target, args=args, daemon=True)
            worker.start()
            self.workers.append(worker)

    def run_can(self):
        sockets = {}
        try:
            for name in (self.options.arm, self.options.hand):
                bus = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
                sockets[bus] = name
                if name == self.options.hand:
                    bus.setsockopt(socket.SOL_CAN_RAW, 5, 1)  # CAN_RAW_FD_FRAMES
                bus.bind((name,))
            while not self.stop.is_set():
                readable, _, _ = select.select(sockets, [], [], 0.2)
                for bus in readable:
                    frame = bus.recv(72)
                    stamp = time.monotonic_ns()
                    can_id, size = struct.unpack_from("=IB", frame)
                    if can_id & ~0x7FF:
                        continue
                    data = frame[8:8 + size]
                    arm = sockets[bus] == self.options.arm
                    with self.lock:
                        if ((arm and can_id in ARM and size == 8) or
                                (not arm and can_id in HAND and size >= 52)):
                            self.latest[can_id] = (stamp, data)
                        if self.episode:
                            self.episode["db"].execute(
                                "INSERT INTO can_frames VALUES (?, ?, ?, ?)",
                                (stamp, sockets[bus], can_id, data),
                            )
        finally:
            for bus in sockets:
                bus.close()

    def receive_can(self):
        while not self.stop.is_set():
            try:
                self.run_can()
            except OSError:
                logging.exception("CAN acquisition failed")
                self.stop.wait(1)

    def receive_camera(self, role, device):
        while not self.stop.is_set():
            matches = glob(device)
            if len(matches) != 1:
                self.stop.wait(1)
                continue
            camera = cv2.VideoCapture(matches[0], cv2.CAP_V4L2)
            if not camera.isOpened():
                camera.release()
                self.stop.wait(1)
                continue
            try:
                if role == "hand":
                    camera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                width, height = (1280, 720) if role == "hand" else (640, 480)
                camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                camera.set(cv2.CAP_PROP_FPS, 30)
                camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                while not self.stop.is_set():
                    ok, frame = camera.read()
                    if not ok:
                        break
                    with self.lock:
                        stamp = time.monotonic_ns()
                        snapshot = self.latest.copy()
                        top = self.images.get("top")
                    ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
                    if ok:
                        encoded = jpeg.tobytes()
                        if role == "hand":
                            self.accept_image(stamp, encoded, snapshot, top)
                        else:
                            with self.lock:
                                self.images[role] = (stamp, encoded)
            finally:
                camera.release()
            self.stop.wait(0.5)

    def accept_image(self, stamp, jpeg, snapshot, top):
        with self.lock:
            self.images["hand"] = (stamp, jpeg)
            episode = self.episode
            if episode is None or stamp < episode["start"]:
                return
            state = {key: value for key, value in snapshot.items()
                     if 0 <= stamp - value[0] <= MAX_AGE_NS}
            paired = top if episode["with_top"] and top and 0 <= stamp - top[0] <= MAX_CAMERA_AGE_NS else None
            if any(key not in state for key in REQUIRED) or (episode["with_top"] and paired is None):
                episode["dropped"] += 1
                return
            joints = [value for key in ARM for value in struct.unpack(">ii", state[key][1])]
            motor = state[0x281][1]
            hand_angles = [struct.unpack_from("<h", motor, 14 + 12 * i)[0] for i in range(4)]
            snapshot = {f"{key:03x}": [ts, data.hex()] for key, (ts, data) in state.items()}
            top_stamp, top_jpeg = paired if paired else (None, None)
            episode["db"].execute("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                episode["frames"], stamp, jpeg, json.dumps(joints),
                json.dumps(hand_angles), json.dumps(snapshot), top_stamp, top_jpeg,
            ))
            episode["frames"] += 1
            if episode["frames"] % 30 == 0:
                episode["db"].commit()

    def top_ready(self):
        top = self.images.get("top")
        return top is not None and time.monotonic_ns() - top[0] <= MAX_CAMERA_AGE_NS

    def problems(self):
        now = time.monotonic_ns()
        problems = []
        hand = self.images.get("hand")
        if not hand or now - hand[0] > 1_000_000_000:
            problems.append("手部相机尚未收到图像")
        if self.options.top and not self.top_ready():
            problems.append("俯视相机未收到画面，同步录制需要两路相机")
        for ids, label in ((ARM, "PiPER 关节"), (HAND, "灵巧手电机或触觉")):
            if any(key not in self.latest or now - self.latest[key][0] > MAX_AGE_NS for key in ids):
                problems.append(f"{label}反馈超时")
        return problems

    def status(self):
        with self.lock:
            episode = self.episode
            frames = episode["frames"] if episode else 0
            elapsed = (time.monotonic_ns() - episode["start"]) / 1e9 if episode else 0
            top_ready = self.top_ready()
            return dict(ok=True, connected=self.connected, mode="recording" if episode else
                        "idle" if self.connected else "disconnected", task=episode["task"] if episode else None,
                        dataset=str(self.root), frames=frames, elapsed_s=elapsed, fps=frames / elapsed if elapsed else 0,
                        cameras=["top", "hand"] if top_ready else ["hand"],
                        preview_enabled=self.preview, episodes=list(self.rows),
                        episode_count=len(self.rows), problems=self.problems(), error=self.error)

    def start(self, task):
        if not isinstance(task, str) or not task.strip() or len(task) > 200:
            raise HTTPException(422, "请输入有效任务名称")
        if not self.connected or self.episode or self.problems():
            raise HTTPException(409, "连接采集设备并等待三路数据就绪")
        index = max((row["index"] for row in self.rows), default=-1) + 1
        path = self.root / f"episode-{index:06d}.sqlite3"
        temporary = path.with_suffix(".partial")
        # A partial episode from a stopped process remains available for inspection.
        temporary = temporary.with_name(f"{temporary.stem}-{time.time_ns()}.partial")
        db = sqlite3.connect(temporary, check_same_thread=False)
        db.executescript("""
            CREATE TABLE episode (details TEXT NOT NULL);
            CREATE TABLE observations (
                frame_index INTEGER PRIMARY KEY, camera_monotonic_ns INTEGER NOT NULL,
                hand_jpeg BLOB NOT NULL, piper_joint_mdeg TEXT NOT NULL,
                dexhand_sensor_angle_raw TEXT NOT NULL, feedback TEXT NOT NULL,
                top_monotonic_ns INTEGER, top_jpeg BLOB
            );
            CREATE TABLE can_frames (
                monotonic_ns INTEGER NOT NULL, interface TEXT NOT NULL,
                can_id INTEGER NOT NULL, payload BLOB NOT NULL
            );
        """)
        self.error = None
        self.episode = dict(db=db, path=path, temporary=temporary, index=index, task=task.strip(),
                            frames=0, dropped=0, with_top=bool(self.options.top),
                            start=time.monotonic_ns(), wall_start=time.time_ns())

    def finish(self, save):
        episode = self.episode
        if episode is None:
            raise HTTPException(409, "当前没有正在录制的回合")
        self.episode = None
        db = episode["db"]
        if not save:
            db.close()
            episode["temporary"].unlink()
            return
        if not episode["frames"]:
            db.close()
            self.error = "没有三路均有效的同步帧，未保存回合"
            raise HTTPException(409, self.error)
        row = dict(index=episode["index"], task=episode["task"], frames=episode["frames"],
                   duration_s=(time.monotonic_ns() - episode["start"]) / 1e9,
                   saved_at=datetime.now(timezone.utc).isoformat(), schema=SCHEMA,
                   dropped_camera_frames=episode["dropped"], start_monotonic_ns=episode["start"],
                   start_unix_ns=episode["wall_start"], max_feedback_age_ns=MAX_AGE_NS,
                   arm_can=self.options.arm, hand_can=self.options.hand, camera=self.options.camera,
                   top_camera=self.options.top if episode["with_top"] else None,
                   max_camera_age_ns=MAX_CAMERA_AGE_NS)
        try:
            db.execute("INSERT INTO episode VALUES (?)", (json.dumps(row, ensure_ascii=False),))
            db.commit()
        finally:
            db.close()
        episode["temporary"].replace(episode["path"])
        self.rows.append(row)


def create_app(recorder):
    @asynccontextmanager
    async def lifespan(_app):
        recorder.launch()
        yield
        recorder.stop.set()
        with recorder.lock:
            if recorder.episode:
                recorder.episode["db"].commit()
                recorder.episode["db"].close()
                recorder.episode = None
        for worker in recorder.workers:
            worker.join(timeout=2)

    app = FastAPI(lifespan=lifespan)

    @app.get("/api/status")
    def status():
        return recorder.status()

    @app.get("/api/tasks")
    def tasks():
        return {"ok": True, "tasks": []}

    @app.get("/api/episodes")
    def episodes():
        return {"ok": True, "editable": False, "episodes": recorder.status()["episodes"]}

    @app.post("/api/connect")
    def connect():
        with recorder.lock:
            if recorder.problems():
                raise HTTPException(409, "；".join(recorder.problems()))
            recorder.connected = True
        return {"ok": True}

    @app.post("/api/disconnect")
    def disconnect():
        with recorder.lock:
            if recorder.episode:
                raise HTTPException(409, "请先结束当前回合")
            recorder.connected = False
        return {"ok": True}

    @app.post("/api/episode/start")
    def start(payload: dict):
        with recorder.lock:
            recorder.start(payload.get("task"))
        return {"ok": True}

    @app.post("/api/episode/stop")
    def stop(payload: dict):
        with recorder.lock:
            recorder.finish(payload.get("save") is True)
        return {"ok": True}

    @app.post("/api/preview")
    def preview(payload: dict):
        with recorder.lock:
            recorder.preview = payload.get("enabled") is True
        return {"ok": True}

    @app.get("/api/stream/{camera}")
    def stream(camera: str):
        if camera not in ("hand", "top"):
            raise HTTPException(404, "未知相机")

        async def frames():
            last = None
            while not recorder.stop.is_set():
                with recorder.lock:
                    image = recorder.images.get(camera) if recorder.connected and recorder.preview else None
                if image and image[0] != last and time.monotonic_ns() - image[0] < 1_000_000_000:
                    last, jpeg = image
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                await asyncio.sleep(0.02)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", default="can0")
    parser.add_argument("--hand", default="kcan4")
    parser.add_argument("--camera", required=True)
    parser.add_argument("--top", help="V4L2 path or glob matching one top camera node")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--port", type=int, default=18087)
    args = parser.parse_args()
    if args.arm == args.hand:
        parser.error("PiPER and DexHand require distinct CAN interfaces")
    uvicorn.run(create_app(Recorder(args)), host="127.0.0.1", port=args.port, timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
