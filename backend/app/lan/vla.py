"""Device-scoped local inference for the LAN shell. No rollout shell commands."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import shlex

from starlette.requests import Request
from starlette.responses import JSONResponse

from .thor_review import ssh_command
from .vla_admission import Admission, Refused

WORKER = Path(__file__).resolve().parents[3] / "tools/studio/vla_worker.py"
HOSTS = {
    "orin": ("agilex.piper-x", "orin-ti5robot", "/opt/jcheng/venv/bin/python"),
    "thor": ("agilex.piper-x-thor", "thor", "/home/ums-piper/miniforge3/envs/lr/bin/python"),
}
ERRORS = {
    "BUSY": "主机有其他策略作业，未执行本次请求。",
    "INCOMPATIBLE": "权重已变化或与当前设备不匹配，请刷新列表。",
    "STALE": "模型状态已改变，请重新核对。",
    "LOAD_FAILED": "模型加载失败，请检查权重、推理环境和可用显存。",
    "INFER_FAILED": "试推理失败，未产生有效的 50 × 7 输出。",
}


def worker_command(host):
    # The command is fixed by deployment. Model IDs and prompts go via JSON
    # on stdin and are never interpolated into a remote command.
    python = HOSTS[host][2]
    command = shlex.join([python, "-I", "-B", "-u", "-c", WORKER.read_text(), host])
    if host == "thor":
        args = ssh_command(command)
        args[args.index("ssh") + 1:args.index("ssh") + 1] = [
            "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
        ]
        return args
    return [
        "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ConnectTimeout=5", "-o", "IdentitiesOnly=yes",
        "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
        "-i", os.environ["STUDIO_VLA_ORIN_SSH_KEY"], "--",
        os.environ["STUDIO_VLA_ORIN_SSH_HOST"], command,
    ]


class Station:
    def __init__(self, host, recorder):
        self.host = host
        self.recorder = recorder
        self.device_id = HOSTS[host][0]
        self.lock = asyncio.Lock()
        self.worker = None
        self.loaded = None
        self.admission = Admission(host, self.device_id)

    async def close(self):
        proc, self.worker = self.worker, None
        self.loaded = None
        self.admission.clear()
        if proc is None or proc.returncode is not None:
            return
        proc.stdin.close()
        try:
            if await asyncio.wait_for(proc.wait(), 12) != 0:
                raise Refused("远端进程退出异常，请重新检查主机。")
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise Refused("未能确认远端模型卸载，请检查主机进程。") from None

    async def exchange(self, action, **values):
        if self.worker is None:
            self.worker = await asyncio.create_subprocess_exec(
                *worker_command(self.host), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
        proc = self.worker
        line = json.dumps({"action": action, **values}, ensure_ascii=False).encode() + b"\n"
        proc.stdin.write(line)
        await proc.stdin.drain()
        data = await asyncio.wait_for(proc.stdout.readline(), 12 if action == "list" else 255)
        if not data:
            raise OSError("worker closed")
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError
        if result.get("ok") is not True:
            raise Refused(ERRORS.get(result.get("code"), "VLA 主机未确认请求。"))
        return result

    async def idle(self) -> bool | None:
        """None means unavailable. Explicit activity always returns False."""
        try:
            state = await asyncio.wait_for(asyncio.to_thread(self.recorder.status), 6)
        except (RuntimeError, OSError, ValueError, TimeoutError):
            return None
        if not isinstance(state, dict):
            return None
        progress = state.get("progress") or {}
        conversion = state.get("conversion") or {}
        if (any(state.get(key) for key in ("recording", "active", "busy", "streaming", "preview_clients"))
                or state.get("connected") or state.get("mode") not in (None, "disconnected", "unknown")
                or not isinstance(progress, dict) or progress.get("active")
                or not isinstance(conversion, dict) or conversion.get("running")
                or conversion.get("state") == "running"):
            return False
        if state.get("ok") is True and state.get("connected") is False and state.get("mode") == "disconnected":
            return True
        return None

    async def request(self, action, model_id="", task="", confirmation="", manual_idle=False):
        if self.lock.locked():
            raise Refused("主机正在处理请求，请稍后刷新。")
        async with self.lock:
            if self.worker and self.worker.returncode is not None:
                await self.close()
            try:
                if action == "unload":
                    if not self.loaded or self.loaded["id"] != model_id:
                        raise Refused(ERRORS["STALE"])
                    await self.close()
                    return {"ok": True}
                if action == "list":
                    info, idle = await asyncio.gather(self.exchange("list"), self.idle())
                    if info["busy"] or not idle:
                        self.admission.clear()
                    return {
                        "host": self.host, "device_id": self.device_id,
                        "models": info["models"], "busy": info["busy"], "loaded": self.loaded,
                        "capture_idle": idle is True, "capture_unknown": idle is None,
                        "gateway_configured": self.admission.configured,
                    }
                idle = await self.idle()
                if not idle:
                    self.admission.clear()
                if idle is False:
                    raise Refused("设备服务未确认空闲，已连接、正在使用或状态异常，请检查采集页面。")
                if idle is None and not (manual_idle is True and action in ("load", "infer")):
                    raise Refused("设备服务未确认空闲，不能加载、推理或提交任务。")
                if action == "load":
                    if self.loaded:
                        raise Refused("已有模型驻留，请先卸载。")
                    result = await self.exchange("load", id=model_id)
                    if result.get("id") != model_id:
                        raise Refused(ERRORS["STALE"])
                    self.loaded = {"id": model_id, "elapsed_ms": result["elapsed_ms"],
                                   "gpu_warning": result.get("gpu_warning") is not False}
                    return result
                if not self.loaded or self.loaded["id"] != model_id:
                    raise Refused(ERRORS["STALE"])
                if action == "infer":
                    self.admission.clear()
                    return await self.exchange("infer", id=model_id, task=task)
                if self.loaded["gpu_warning"]:
                    self.admission.clear()
                    raise Refused("推理环境存在 GPU 兼容性警告，禁止实机执行。")
                if action not in ("preflight", "execute"):
                    raise Refused("未知操作。")
                info = await self.exchange("list")
                if info["busy"] or not any(m["id"] == model_id and not m["reason"] for m in info["models"]):
                    self.admission.clear()
                    raise Refused("主机正忙或权重已更改。")
                return await self.admission.request(action, model_id, task, confirmation)
            except (OSError, TimeoutError, ValueError, KeyError, TypeError, asyncio.CancelledError):
                with contextlib.suppress(Refused):
                    await self.close()
                raise
            finally:
                # A catalog read or failed load never leaves a model process behind.
                if not self.loaded:
                    await self.close()


def stations_for(targets):
    stations = {}
    for host, (_, recorder, _) in HOSTS.items():
        keys = ("STUDIO_THOR_SSH_HOST",) if host == "thor" else (
            "STUDIO_VLA_ORIN_SSH_HOST", "STUDIO_VLA_ORIN_SSH_KEY",
        )
        if recorder in targets and all(os.getenv(key) for key in keys):
            stations[host] = Station(host, targets[recorder])
    return stations


async def serve_vla(stations, scope, receive, send):
    request = Request(scope, receive)
    host = scope["path"].removeprefix("/_studio-lan/vla/")
    station = stations.get(host)
    try:
        if not station:
            return await JSONResponse({"detail": "此入口未配置 VLA 主机。"}, 503)(scope, receive, send)
        if request.method == "GET":
            data = await station.request("list")
        elif request.method == "POST":
            headers = request.headers
            if (headers.get("origin") != "http://" + headers["host"]
                    or headers.get("x-studio-vla") != station.device_id
                    or headers.get("content-type") != "application/json"):
                return await JSONResponse({"detail": "请求来源与设备不匹配。"}, 403)(scope, receive, send)
            if not 0 < int(headers.get("content-length", "0")) <= 3072:
                raise ValueError
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError
            action, model_id = body.get("action"), body.get("model_id")
            fields = {"action", "model_id"}
            if action in ("infer", "preflight", "execute"):
                fields.add("task")
            elif action not in ("load", "unload"):
                raise ValueError
            if action == "execute":
                fields.add("confirmation")
                if not re.fullmatch(r"[a-zA-Z0-9_-]{32}", body.get("confirmation", "")):
                    raise ValueError
            if action in ("load", "infer") and body.get("manual_idle") is True:
                fields.add("manual_idle")
            if set(body) != fields:
                raise ValueError
            if not isinstance(model_id, str) or not re.fullmatch("[0-9a-f]{24}", model_id):
                raise ValueError
            if action in ("infer", "preflight", "execute"):
                task = body.get("task")
                if not isinstance(task, str) or not task.strip() or len(task) > 200 or not task.isprintable():
                    raise ValueError
            data = await station.request(**body)
        else:
            return await JSONResponse({}, 405, headers={"Allow": "GET, POST"})(scope, receive, send)
        response = JSONResponse(data, headers={"Cache-Control": "no-store"})
    except Refused as exc:
        response = JSONResponse({"detail": str(exc)}, 409)
    except (OSError, TimeoutError):
        response = JSONResponse({"detail": "主机通信失败，操作结果未确认，请检查主机后刷新。"}, 503)
    except (ValueError, TypeError, KeyError):
        response = JSONResponse({"detail": "请求或返回数据无效。"}, 400)
    await response(scope, receive, send)
