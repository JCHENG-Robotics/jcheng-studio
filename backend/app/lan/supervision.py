"""Small, fixed systemd surface for Studio. No device commands or arbitrary units."""
import asyncio
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import subprocess
import time

from starlette.responses import JSONResponse

from app.dataset_review import review_source

LOG = logging.getLogger(__name__)
UNITS = {
    "studio": ("Studio 网页", "jcheng-studio-lan.service"),
    "review": ("共享审核", "jcheng-review-workbench.service"),
    "intakeTimer": ("共享目录定时器", "jcheng-studio-review-scan.timer"),
    "intake": ("共享目录扫描", "jcheng-studio-review-scan.service"),
    "archiveTimer": ("归档定时器", "jcheng-studio-archive.timer"),
    "archive": ("归档与待审任务", "jcheng-studio-archive.service"),
    "ckw": ("本机采集服务", "jcheng-studio-ckw-capture.service"),
    "thor": ("Thor 采集通道", "jcheng-studio-thor-capture-tunnel.service"),
    "orin": ("Orin 采集通道", "jcheng-studio-ti5robot-capture-tunnel.service"),
    "agx": ("AGX 采集通道", "jcheng-studio-agx-capture-tunnel.service"),
    "agxStatus": ("AGX 状态通道", "jcheng-studio-agx-status-tunnel.service"),
    "orinCapture": ("Orin 采集转发", "jcheng-studio-orin-capture-tunnel.service"),
    "piper": ("PiPER 工作站", "jcheng-piper-workstation.service"),
    "teleop": ("遥操作状态", "jcheng-teleop-status.service"),
    "vlaOrin": ("Orin VLA 通道", "jcheng-vla-tunnel-orin.service"),
    "vlaThor": ("Thor VLA 通道", "jcheng-vla-tunnel-thor.service"),
    "tunnel": ("Studio 通道", "jcheng-studio-tunnel.service"),
    "v1": ("ArmPi Studio 通道", "armpi-studio-v1-tunnel.service"),
    "watchdog": ("ArmPi 状态监控", "armpi-studio-watchdog.service"),
}
JOBS = {"intake", "archive"}
RECOVER = {"review", "intakeTimer", "archiveTimer"}
FIELDS = "Id,LoadState,ActiveState,SubState,Result,NRestarts,Restart"
CACHE = {"Cache-Control": "no-store"}
_UNITS_FILE_CACHE: dict | None = None


def units() -> dict[str, tuple[str, str]]:
    """Deployment unit table; an optional JSON file overrides the built-ins."""
    global _UNITS_FILE_CACHE
    path = os.environ.get("STUDIO_LAN_UNITS_FILE", "").strip()
    if not path:
        return UNITS
    if _UNITS_FILE_CACHE is None:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        _UNITS_FILE_CACHE = {
            str(key): (str(value["title"]), str(value["unit"]))
            for key, value in raw.items()
        }
    return _UNITS_FILE_CACHE


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, timeout=5, check=True,
                          text=True).stdout


def snapshot():
    table = units()
    raw = systemctl("show", "--property=" + FIELDS, *(unit for _, unit in table.values()))
    units_by_id = {}
    for block in raw.strip().split("\n\n"):
        fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if "Id" in fields:
            units_by_id[fields["Id"]] = fields
    rows = []
    for key, (title, unit) in table.items():
        if review_source.shared_only() and key in ("archive", "archiveTimer"):
            continue
        info = units_by_id.get(unit, {})
        state = info.get("ActiveState", "unknown")
        if info.get("LoadState") != "loaded":
            state = "unknown"
        result = info.get("Result", "")
        action = None
        if state in ("inactive", "failed"):
            if key in RECOVER:
                action = "恢复服务"
            elif key in JOBS:
                action = "运行一次"
                if state == "inactive" and result == "success":
                    state = "idle"
        rows.append({"id": key, "title": title, "state": state, "action": action,
                     "restart": info.get("Restart") in ("on-failure", "always"),
                     "restarts": int(info.get("NRestarts", "0"))})
    return {"at": datetime.now(timezone.utc).isoformat(), "units": rows}


class Supervision:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.last = {}

    async def handle(self, method, body, actor):
        def reply(data, code=200):
            return JSONResponse(data, code, headers=CACHE)

        if actor["role"] != "manager":
            return reply({"detail": "需要主管权限。"}, 403)
        try:
            if method == "GET":
                return reply(await asyncio.to_thread(snapshot))
            if method != "POST":
                return reply({"detail": "请求方式不支持。"}, 405)
            key = body.get("unit")
            if (set(body) != {"unit"} or not isinstance(key, str)
                    or key not in RECOVER | JOBS):
                return reply({"detail": "该服务不支持网页操作。"}, 400)
            if review_source.shared_only() and key in ("archive", "archiveTimer"):
                return reply({"detail": "共享总库只读，已停用原件归档。"}, 409)
            async with self.lock:
                if key in self.last and time.monotonic() - self.last[key] < 30:
                    return reply({"detail": "请稍后再试，避免重复触发。"}, 429)
                data = await asyncio.to_thread(snapshot)
                row = next(
                    (item for item in data["units"] if item["id"] == key), None
                )
                if row is None or not row["action"]:
                    return reply({"detail": "当前状态不允许启动，请刷新。"}, 409)
                unit_name = units().get(key)
                if unit_name is None:
                    return reply({"detail": "该服务不支持网页操作。"}, 400)
                await asyncio.to_thread(systemctl, "--no-block", "start", unit_name[1])
                self.last[key] = time.monotonic()
                LOG.info("Studio service start submitted by %r for %s", actor["name"], key)
                return reply({"submitted": True}, 202)
        except (OSError, subprocess.SubprocessError):
            LOG.warning("Service manager unavailable for %s", method)
            return reply({"detail": "本机服务管理器暂不可用。"}, 503)
