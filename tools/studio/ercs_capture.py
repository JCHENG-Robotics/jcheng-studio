"""Studio capture backed by the AGX's existing NRP recorder."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid

NRP = "http://127.0.0.1:8766/nrp/api/v1/collection"
SENSORS = {"head": "head_rgb", "left_wrist": "left_wrist_rgb", "right_wrist": "right_wrist_rgb"}


class Rejected(Exception):
    pass


class Capture:
    def __init__(self, credential, state_path, episode_root, preview):
        self.credential = credential
        self.state_path = state_path
        self.episode_root = episode_root
        self.preview = preview
        self.lock = threading.RLock()
        self.connected = False
        self.preview_enabled = False
        self.pending = None
        self.error = None
        self.state = json.loads(state_path.read_text()) if state_path.exists() else {"own": None, "rows": []}

    def nrp(self, action, data=None):
        headers = {}
        if data is not None:
            headers = {"Authorization": "Bearer " + self.credential.read_text().strip(),
                       "Content-Type": "application/json"}
        req = Request(f"{NRP}/{action}", data=json.dumps(data).encode() if data is not None else None,
                      headers=headers)
        try:
            with urlopen(req, timeout=190 if data is not None else 3) as response:
                return json.load(response)
        except HTTPError as exc:
            payload = json.loads(exc.read())
            raise Rejected(str(payload.get("error") or payload.get("detail") or f"NRP HTTP {exc.code}")) from exc

    def teleop(self):
        url = "http://127.0.0.1:8765/api/v1/remote-operation/status?since=9223372036854775807"
        try:
            with urlopen(url, timeout=1) as response:
                operation = json.load(response).get("remote_operation", {})
        except (OSError, ValueError):
            return {"ready": False, "state": "UNAVAILABLE"}
        state = str(operation.get("state", "UNKNOWN"))
        ready = operation.get("active") is True and state == "RUNNING"
        return {"ready": ready, "state": state}

    def accepted_teleop_events(self, episode_id):
        count = 0
        path = self.episode_root / episode_id / "events.jsonl"
        try:
            with path.open() as events:
                for line in events:
                    event = json.loads(line)
                    if event.get("type") != "command":
                        continue
                    command = event.get("command") or {}
                    if (command.get("source") == "TELEOP"
                            and event.get("dispatch_timestamp_ns", 0) > 0
                            and event.get("accepted_domain_mask", 0) > 0):
                        count += 1
        except (OSError, ValueError, TypeError):
            return None
        return count

    def persist(self):
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state, ensure_ascii=False))
        temporary.replace(self.state_path)

    def reconcile(self, upstream):
        own = self.state["own"]
        if own is None or self.pending or upstream.get("episode_id") != own["id"]:
            return
        phase = upstream.get("phase")
        if phase == "completed" and upstream.get("package_summary", {}).get("result") == "PASS":
            kind = upstream.get("dataset_kind", own.get("kind", "observation"))
            dataset_status = upstream.get("dataset_status") or {}
            accepted = self.accepted_teleop_events(own["id"]) if kind == "dual" else None
            cameras = upstream.get("camera", {}).get("capture_workers", [])
            self.state["rows"].append({
                "index": len(self.state["rows"]), "task": own["task"],
                "frames": min((camera["frames"] for camera in cameras), default=0),
                "duration_s": max(0, upstream.get("finished_at", 0) - upstream.get("started_at", 0)),
                "episode_id": own["id"], "package_root": upstream.get("package_root"),
                "dataset_kind": kind, "state_samples": dataset_status.get("state_samples"),
                "accepted_teleop_events": accepted,
            })
            self.state["own"] = None
            self.persist()
        elif phase in ("aborted", "failed", "completed"):
            if phase != "aborted":
                self.error = upstream.get("error") or "NRP 素材打包未通过"
            self.state["own"] = None
            self.persist()

    def status(self):
        upstream = self.nrp("status")
        teleop = self.teleop()
        with self.lock:
            self.reconcile(upstream)
            own = self.state["own"]
            active = upstream.get("active") is True
            ours = active and own is not None and upstream.get("episode_id") == own["id"]
            busy = active and not ours
            if ours:
                self.connected = True
            mode = self.pending or ("recording" if ours else "idle" if self.connected else "disconnected")
            return {
                "ok": True, "mode": mode, "connected": self.connected, "task": own["task"] if own else None,
                "teleop": teleop, "dataset_kind": own.get("kind") if own else None,
                "problems": ["AGX 原采集服务正在录制其他回合"] if busy else [], "error": self.error,
                "episodes": list(self.state["rows"]), "episode_count": len(self.state["rows"]),
                "dataset": "AGX · NRP 观测回合", "cameras": list(SENSORS),
                "preview_enabled": self.preview_enabled,
            }

    def set_preview(self, enabled):
        self.preview_enabled = enabled
        if enabled:
            self.preview.start()
        else:
            self.preview.stop()

    def change(self, action, payload):
        with self.lock:
            if self.pending:
                raise Rejected("AGX 正在处理上一条采集请求")
            upstream = self.nrp("status")
            self.reconcile(upstream)
            own = self.state["own"]
            if action == "connect":
                if upstream.get("active") and (not own or upstream.get("episode_id") != own["id"]):
                    raise Rejected("AGX 原采集服务正在录制其他回合")
                self.connected = True
                self.set_preview(True)
            elif action == "disconnect":
                if own and upstream.get("active") and upstream.get("episode_id") == own["id"]:
                    raise Rejected("请先结束本回合")
                self.connected = False
                self.set_preview(False)
            elif action == "preview":
                if not self.connected:
                    raise Rejected("请先连接 AGX 采集")
                self.set_preview(payload.get("enabled") is True)
            elif action == "episode/start":
                task = payload.get("task")
                if not isinstance(task, str) or not task.strip() or len(task) > 200:
                    raise Rejected("请输入有效任务名称")
                if not self.connected or upstream.get("active"):
                    raise Rejected("请先连接 AGX 并等待原采集服务空闲")
                kind = payload.get("dataset_kind", "observation")
                if kind not in ("observation", "dual"):
                    raise Rejected("未知采集模式")
                if kind == "dual" and not self.teleop()["ready"]:
                    raise Rejected("请在 AGX 原操作台启动遥操作并等待 RUNNING")
                episode_id = "studio_" + time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
                self.state["own"] = {"id": episode_id, "task": task.strip(), "kind": kind}
                self.persist()
                self.submit("starting", "start", {
                    "episode_id": episode_id, "task_id": "studio_observation", "scene_id": "site",
                    "notes": task.strip(), "dataset_kind": kind, "sensors": list(SENSORS.values()),
                })
            elif action == "episode/stop":
                if not own or not upstream.get("active") or upstream.get("episode_id") != own["id"]:
                    raise Rejected("当前 AGX 回合不属于本工作台")
                self.submit("finalizing", "stop" if payload.get("save") is True else "abort", {})
            else:
                raise Rejected("此入口仅管理录制和相机预览")

    def submit(self, mode, action, payload):
        self.pending = mode
        self.error = None
        owner = self.state["own"]["id"]

        def run():
            result = None
            error = None
            try:
                if action != "start":
                    upstream = self.nrp("status")
                    if upstream.get("episode_id") != owner or not upstream.get("active"):
                        raise Rejected("AGX 活动回合已变化")
                result = self.nrp(action, payload)
            except (OSError, ValueError, Rejected) as exc:
                error = str(exc)
            with self.lock:
                self.pending = None
                self.error = error
                if result:
                    self.reconcile(result)

        threading.Thread(target=run, daemon=True).start()


def serve(capture, port):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def _allowed(self, *, write=False):
            host = (self.headers.get("Host") or "").strip().lower()
            if host not in allowed_hosts:
                return False
            if write:
                origin = (self.headers.get("Origin") or "").strip().lower()
                if origin and origin not in {f"http://{h}" for h in allowed_hosts}:
                    return False
            return True

        def send_json(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self._allowed():
                self.send_json(403, {"error": "仅接受本机采集服务访问"})
                return
            try:
                if self.path == "/api/status":
                    self.send_json(200, capture.status())
                elif self.path == "/api/tasks":
                    self.send_json(200, {"ok": True, "tasks": []})
                elif self.path == "/api/episodes":
                    with capture.lock:
                        self.send_json(200, {"ok": True, "editable": False, "episodes": list(capture.state["rows"])})
                elif self.path.startswith("/api/stream/") and self.path.split("/")[-1] in SENSORS:
                    self.stream(SENSORS[self.path.split("/")[-1]])
                else:
                    self.send_json(404, {"error": "未知采集接口"})
            except (OSError, ValueError, Rejected) as exc:
                self.send_json(503, {"error": str(exc)})

        def do_POST(self):
            if not self._allowed(write=True):
                self.send_json(403, {"error": "仅接受本机同源采集请求"})
                return
            if not self.path.startswith("/api/"):
                self.send_json(404, {"error": "未知采集接口"})
                return
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4096 or self.headers.get_content_type() != "application/json":
                    self.send_json(400, {"error": "需要 JSON 请求"})
                    return
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict):
                    raise ValueError("需要 JSON 对象")
                capture.change(self.path[5:], payload)
            except (OSError, ValueError, Rejected) as exc:
                self.send_json(409, {"error": str(exc)})
            else:
                self.send_json(200, {"ok": True})

        def stream(self, sensor):
            if not capture.connected or not capture.preview_enabled:
                self.send_json(409, {"error": "预览未开启"})
                return
            capture.preview.start()
            self.connection.settimeout(4)
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            last = None
            try:
                while capture.connected and capture.preview_enabled:
                    frame = capture.preview.frame(sensor)
                    if frame:
                        jpeg, meta = frame
                        identity = meta.get("sequence_id", meta.get("capture_timestamp_ns"))
                        if identity is None or identity != last:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n")
                            last = identity
                    time.sleep(0.10)
            except OSError:
                pass

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    from nrp.camera_preview import CameraPreviewClient

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nrp-token-file", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--episode-root", type=Path, default=Path.home() / "ERCS/dataset/episodes")
    parser.add_argument("--port", type=int, default=18088)
    options = parser.parse_args()
    options.nrp_token_file.stat()
    options.state.parent.mkdir(parents=True, exist_ok=True)
    serve(Capture(options.nrp_token_file, options.state, options.episode_root, CameraPreviewClient(8765)), options.port)
