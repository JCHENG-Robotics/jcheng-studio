"""Read-only PiPER recorder with optional DexHand. One SQLite file per episode."""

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
import subprocess
import threading
import time

import cv2
import uvicorn
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

ARM = (0x2A5, 0x2A6, 0x2A7)
HAND = (0x281, 0x381)
MAX_AGE_NS = 150_000_000
MAX_CAMERA_AGE_NS = 150_000_000
SCHEMA = "studio.ckw.observation.v3"


class Recorder:
    def __init__(self, options):
        self.options = options
        self.primary = "wrist" if options.arm_only else "hand"
        self.required = ARM if options.arm_only else ARM + HAND
        self.root = options.root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.latest = {}
        self.images = {}
        self.camera_busy = set()
        self.aux_frames = {}
        self.imu_seen = {}
        self.imu_values = {}
        self.rs_motion = options.realsense_imu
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
        sources = [(self.receive_can, (self.options.arm, True)),
                   (self.receive_camera, (self.primary, self.options.camera))]
        if not self.options.arm_only:
            sources.append((self.receive_can, (self.options.hand, False)))
        if self.options.realsense:
            sources.append((self.receive_camera, ("top", self.options.top)))
            sources.append((self.receive_raw_camera, ("ir", self.options.ir, "GREY", "u1")))
            sources.append((self.receive_raw_camera, ("depth", self.options.depth, "Z16 ", "<u2")))
            if self.rs_motion:
                sources.extend((self.receive_imu, (sensor, field)) for sensor, field in
                               (("accel", "accel"), ("gyro", "anglvel")))
        elif self.options.top:
            sources.append((self.receive_camera, ("top", self.options.top)))
        for target, args in sources:
            worker = threading.Thread(target=target, args=args, daemon=True)
            worker.start()
            self.workers.append(worker)

    @staticmethod
    def interface_up(name):
        try:
            return bool(int(Path(f"/sys/class/net/{name}/flags").read_text(), 16) & 1)
        except (OSError, ValueError):
            return False

    def receive_can(self, name, arm):
        while not self.stop.is_set():
            if self.interface_up(name):
                try:
                    self.run_can(name, arm)
                except OSError as exc:
                    logging.warning("CAN acquisition on %s: %s", name, exc)
            self.stop.wait(1)

    def run_can(self, name, arm):
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
            if not arm:
                bus.setsockopt(socket.SOL_CAN_RAW, 5, 1)  # CAN_RAW_FD_FRAMES
            bus.bind((name,))
            bus.settimeout(0.2)
            while not self.stop.is_set():
                try:
                    frame = bus.recv(72)
                except TimeoutError:
                    continue
                stamp = time.monotonic_ns()
                can_id, size = struct.unpack_from("=IB", frame)
                if can_id & ~0x7FF:
                    continue
                data = frame[8:8 + size]
                with self.lock:
                    if ((arm and can_id in ARM + (0x2A8,) and size == 8) or
                            (not arm and can_id in HAND and size >= 52)):
                        self.latest[can_id] = (stamp, data)
                    if self.episode:
                        self.episode["db"].execute(
                            "INSERT INTO can_frames VALUES (?, ?, ?, ?)",
                            (stamp, name, can_id, data),
                        )

    def receive_camera(self, role, device):
        while not self.stop.is_set():
            matches = glob(device)
            if len(matches) != 1:
                self.stop.wait(1)
                continue
            if self.options.check_camera_owners:
                node = str(Path(matches[0]).resolve())
                owners = subprocess.run(
                    ["fuser", node], capture_output=True, text=True, check=False,
                ).stdout.split()
                with self.lock:
                    if owners:
                        self.camera_busy.add(role)
                    else:
                        self.camera_busy.discard(role)
                if owners:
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
                        if role == self.primary:
                            self.accept_image(stamp, encoded, snapshot, top)
                        elif self.options.realsense:
                            self.accept_realsense(role, stamp, encoded, encoded)
                        else:
                            with self.lock:
                                self.images[role] = (stamp, encoded)
            finally:
                camera.release()
            self.stop.wait(0.5)

    def accept_realsense(self, role, stamp, preview, raw):
        with self.lock:
            self.images[role] = (stamp, preview)
            if self.episode and stamp >= self.episode["start"]:
                self.episode["db"].execute("INSERT INTO realsense_frames VALUES (?, ?, ?, ?)", (
                    stamp, role, "jpeg" if role == "top" else "png", raw,
                ))
                self.aux_frames[role] = stamp

    def receive_raw_camera(self, role, device, fourcc, dtype):
        import numpy as np

        size = 640 * 480 * np.dtype(dtype).itemsize
        while not self.stop.is_set():
            nodes = glob(device)
            if len(nodes) != 1:
                self.stop.wait(1)
                continue
            if self.options.check_camera_owners and subprocess.run(
                ["fuser", str(Path(nodes[0]).resolve())], capture_output=True, check=False,
            ).stdout:
                self.stop.wait(1)
                continue
            command = ["v4l2-ctl", "-d", nodes[0], f"--set-fmt-video=width=640,height=480,pixelformat={fourcc}",
                       "--set-parm=30", "--stream-mmap", "--stream-to=-"]
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0) as process:
                try:
                    pending = bytearray()
                    while not self.stop.is_set():
                        ready, _, _ = select.select([process.stdout], [], [], 2)
                        if not ready:
                            break
                        chunk = process.stdout.read(size - len(pending))
                        if not chunk:
                            break
                        pending.extend(chunk)
                        if len(pending) != size:
                            continue
                        stamp = time.monotonic_ns()
                        raw = np.frombuffer(bytes(pending), dtype=dtype).reshape(480, 640)
                        pending.clear()
                        _, png = cv2.imencode(".png", raw, [cv2.IMWRITE_PNG_COMPRESSION, 1])
                        visual = raw
                        if role == "depth":
                            visual = cv2.applyColorMap(np.minimum(raw / 20, 255).astype(np.uint8), cv2.COLORMAP_TURBO)
                            visual[raw == 0] = 0
                        _, jpeg = cv2.imencode(".jpg", visual)
                        self.accept_realsense(role, stamp, jpeg.tobytes(), png.tobytes())
                finally:
                    process.terminate()
                    process.wait(timeout=2)
            self.stop.wait(1)

    def imu_device(self, sensor):
        for node in Path("/sys/bus/iio/devices").glob("iio:device*"):
            try:
                if (node / "name").read_text().strip() != f"{sensor}_3d":
                    continue
                for parent in node.resolve().parents:
                    serial = parent / "serial"
                    if serial.is_file() and serial.read_text().strip() == self.options.realsense:
                        return node
            except OSError:
                continue
        return None

    def receive_imu(self, sensor, field):
        while not self.stop.is_set():
            node = self.imu_device(sensor)
            if node is None:
                self.stop.wait(1)
                continue
            try:
                scale = float((node / f"in_{field}_scale").read_text())
                offset_path = node / f"in_{field}_offset"
                offset = float(offset_path.read_text()) if offset_path.exists() else 0.0
                while not self.stop.is_set():
                    begin = time.monotonic_ns()
                    raw = [int((node / f"in_{field}_{axis}_raw").read_text()) for axis in "xyz"]
                    stamp = time.monotonic_ns()
                    xyz = [(value + offset) * scale for value in raw]
                    with self.lock:
                        self.imu_seen[sensor] = stamp
                        self.imu_values[sensor] = xyz
                        if self.episode and begin >= self.episode["start"]:
                            self.episode["db"].execute("INSERT INTO imu VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                                stamp, sensor, begin, json.dumps(raw), scale, offset, *xyz,
                            ))
                    self.stop.wait(0.015)
            except (OSError, ValueError) as exc:
                logging.warning("RealSense %s IIO: %s", sensor, exc)
                self.stop.wait(1)

    def accept_image(self, stamp, jpeg, snapshot, top):
        with self.lock:
            self.images[self.primary] = (stamp, jpeg)
            episode = self.episode
            if episode is None or stamp < episode["start"]:
                return
            state = {key: value for key, value in snapshot.items()
                     if 0 <= stamp - value[0] <= MAX_AGE_NS}
            paired = top if episode["with_top"] and top and 0 <= stamp - top[0] <= MAX_CAMERA_AGE_NS else None
            aux = {}
            if self.options.realsense:
                aux = {role: self.aux_frames.get(role, 0) for role in ("depth", "ir")}
                if any(not 0 <= stamp - timestamp <= MAX_CAMERA_AGE_NS for timestamp in aux.values()):
                    episode["dropped"] += 1
                    return
            if (any(key not in state for key in self.required) or (episode["with_top"] and paired is None)
                    or (self.options.realsense and paired and paired[0] < episode["start"])
                    or (self.rs_motion and (len(self.imu_seen) < 2 or
                        any(abs(stamp - ts) > MAX_AGE_NS for ts in self.imu_seen.values())))):
                episode["dropped"] += 1
                return
            joints = [value for key in ARM for value in struct.unpack(">ii", state[key][1])]
            hand_angles = None
            if not self.options.arm_only:
                motor = state[0x281][1]
                hand_angles = [struct.unpack_from("<h", motor, 14 + 12 * i)[0] for i in range(4)]
            snapshot = {f"{key:03x}": [ts, data.hex()] for key, (ts, data) in state.items()}
            top_stamp, top_jpeg = paired if paired else (None, None)
            episode["db"].execute("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                episode["frames"], stamp, jpeg, json.dumps(joints),
                json.dumps(hand_angles), json.dumps(snapshot), top_stamp, top_jpeg, json.dumps(aux),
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
        primary = self.images.get(self.primary)
        camera_label = "腕部相机" if self.options.arm_only else "手部相机"
        if self.primary in self.camera_busy:
            problems.append(f"{camera_label}正被其他进程占用")
        elif not primary or now - primary[0] > 1_000_000_000:
            problems.append(f"{camera_label}尚未收到图像")
        if "top" in self.camera_busy:
            problems.append("俯视相机正被其他进程占用")
        elif (self.options.top or self.options.realsense) and not self.top_ready():
            problems.append("俯视相机未收到画面，同步录制需要两路相机")
        if self.options.realsense:
            for role, label in (("depth", "深度"), ("ir", "红外")):
                image = self.images.get(role)
                if not image or now - image[0] > MAX_CAMERA_AGE_NS:
                    problems.append(f"RealSense {label}尚未收到图像")
        if self.rs_motion and (len(self.imu_seen) < 2 or any(now - t > MAX_AGE_NS for t in self.imu_seen.values())):
            problems.append("RealSense IMU 未收到完整反馈")
        sources = [(ARM, "PiPER 关节")]
        if not self.options.arm_only:
            sources.append((HAND, "灵巧手电机或触觉"))
        for ids, label in sources:
            if any(key not in self.latest or now - self.latest[key][0] > MAX_AGE_NS for key in ids):
                interface = self.options.arm if ids == ARM else self.options.hand
                problems.append(f"{label}反馈超时" if self.interface_up(interface)
                                else f"{label}离线（{interface} 未启用或未识别）")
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
                        cameras=[self.primary] + ([role for role in ("top", "depth", "ir") if role in self.images] if self.options.realsense else
                                                ["top"] if top_ready else []),
                        imu=dict(self.imu_values) if self.rs_motion else None,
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
        image_column = "wrist_jpeg" if self.options.arm_only else "hand_jpeg"
        db.executescript(f"""
            CREATE TABLE episode (details TEXT NOT NULL);
            CREATE TABLE observations (
                frame_index INTEGER PRIMARY KEY, camera_monotonic_ns INTEGER NOT NULL,
                {image_column} BLOB NOT NULL, piper_joint_mdeg TEXT NOT NULL,
                dexhand_sensor_angle_raw TEXT NOT NULL, feedback TEXT NOT NULL,
                top_monotonic_ns INTEGER, top_jpeg BLOB, realsense_refs TEXT
            );
            CREATE TABLE realsense_frames (
                monotonic_ns INTEGER PRIMARY KEY, stream TEXT, encoding TEXT, image BLOB
            );
            CREATE TABLE imu (
                monotonic_ns INTEGER NOT NULL, sensor TEXT, read_begin_ns INTEGER, raw_xyz TEXT,
                scale REAL, offset REAL, x REAL, y REAL, z REAL
            );
            CREATE TABLE can_frames (
                monotonic_ns INTEGER NOT NULL, interface TEXT NOT NULL,
                can_id INTEGER NOT NULL, payload BLOB NOT NULL
            );
        """)
        self.error = None
        self.aux_frames.clear()
        self.episode = dict(db=db, path=path, temporary=temporary, index=index, task=task.strip(),
                            frames=0, dropped=0, with_top=bool(self.options.top or self.options.realsense),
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
                   saved_at=datetime.now(timezone.utc).isoformat(), schema="studio.piper.observation.v1" if self.options.arm_only else SCHEMA,
                   dropped_camera_frames=episode["dropped"], start_monotonic_ns=episode["start"],
                   start_unix_ns=episode["wall_start"], max_feedback_age_ns=MAX_AGE_NS,
                   arm_can=self.options.arm, hand_can=None if self.options.arm_only else self.options.hand, camera=self.options.camera,
                   camera_role=self.primary,
                   top_camera=self.options.top if episode["with_top"] else None,
                   max_camera_age_ns=MAX_CAMERA_AGE_NS, realsense_serial=self.options.realsense,
                   depth_format="z16_native_counts" if self.options.realsense else None, imu_enabled=self.rs_motion, imu_source="linux_iio_sysfs" if self.rs_motion else None)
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

    async def status(_request):
        return JSONResponse(recorder.status())

    async def tasks(_request):
        return JSONResponse({"ok": True, "tasks": []})

    async def episodes(_request):
        return JSONResponse({"ok": True, "editable": False, "episodes": recorder.status()["episodes"]})

    async def connect(_request):
        with recorder.lock:
            problems = recorder.problems()
            if problems:
                raise HTTPException(409, "；".join(problems))
            recorder.connected = True
        return JSONResponse({"ok": True})

    async def disconnect(_request):
        with recorder.lock:
            if recorder.episode:
                raise HTTPException(409, "请先结束当前回合")
            recorder.connected = False
        return JSONResponse({"ok": True})

    async def start(request):
        payload = await read_payload(request)
        with recorder.lock:
            recorder.start(payload.get("task"))
        return JSONResponse({"ok": True})

    async def stop(request):
        payload = await read_payload(request)
        with recorder.lock:
            recorder.finish(payload.get("save") is True)
        return JSONResponse({"ok": True})

    async def preview(request):
        payload = await read_payload(request)
        with recorder.lock:
            recorder.preview = payload.get("enabled") is True
        return JSONResponse({"ok": True})

    async def read_payload(request):
        try:
            payload = await request.json()
        except ValueError as exc:
            raise HTTPException(422, "需要 JSON 请求") from exc
        if not isinstance(payload, dict):
            raise HTTPException(422, "需要 JSON 对象")
        return payload

    async def stream(request):
        camera = request.path_params["camera"]
        if camera not in (recorder.primary, "top", "depth", "ir"):
            raise HTTPException(404, "未知相机")

        async def frames():
            last = None
            while not recorder.stop.is_set():
                with recorder.lock:
                    visible = recorder.options.share_preview or (recorder.connected and recorder.preview)
                    image = recorder.images.get(camera) if visible else None
                if image and image[0] != last and time.monotonic_ns() - image[0] < 1_000_000_000:
                    last, jpeg = image
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                await asyncio.sleep(0.02)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    return Starlette(lifespan=lifespan, routes=[
        Route("/api/status", status), Route("/api/tasks", tasks), Route("/api/episodes", episodes),
        Route("/api/connect", connect, methods=["POST"]),
        Route("/api/disconnect", disconnect, methods=["POST"]),
        Route("/api/episode/start", start, methods=["POST"]),
        Route("/api/episode/stop", stop, methods=["POST"]),
        Route("/api/preview", preview, methods=["POST"]),
        Route("/api/stream/{camera}", stream),
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--realsense", help="RealSense serial for RGB/depth/IR and optional IIO")
    parser.add_argument("--depth", help="V4L2 path or glob for native Z16")
    parser.add_argument("--ir", help="V4L2 path or glob for monochrome IR")
    parser.add_argument("--realsense-imu", action="store_true")
    parser.add_argument("--share-preview", action="store_true", help="Keep local preview available to the companion station when disconnected")
    parser.add_argument("--check-camera-owners", action="store_true", help="Wait for other camera processes to release V4L2 nodes")
    parser.add_argument("--arm-only", action="store_true", help="Record a single PiPER with a wrist camera and no DexHand")
    parser.add_argument("--arm", default="can0")
    parser.add_argument("--hand", default="kcan4")
    parser.add_argument("--camera", required=True)
    parser.add_argument("--top", help="V4L2 path or glob matching one top camera node")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--port", type=int, default=18087)
    args = parser.parse_args()
    if args.realsense_imu and not args.realsense:
        parser.error("--realsense-imu requires --realsense")
    if args.realsense and not (args.top and args.depth and args.ir):
        parser.error("--realsense requires --top, --depth and --ir")
    if not args.arm_only and args.arm == args.hand:
        parser.error("PiPER and DexHand require distinct CAN interfaces")
    uvicorn.run(create_app(Recorder(args)), host="127.0.0.1", port=args.port, timeout_graceful_shutdown=3)


if __name__ == "__main__":
    main()
