"""Optional system-side VLA intent adapter. No mapping to joint commands.

Only a separately provisioned operator gateway can authorize a live task.
The bench rollout scripts and the synthetic inference output are never used.
"""
from __future__ import annotations

import os
import secrets
import time
from urllib.parse import urlsplit

import httpx


class Refused(Exception):
    pass


class Admission:
    def __init__(self, host, device_id):
        self.host = host
        self.device_id = device_id
        prefix = f"STUDIO_VLA_{host.upper()}_GATEWAY"
        self.url = os.getenv(prefix + "_URL", "").strip().rstrip("/")
        self.token = os.getenv(prefix + "_TOKEN", "")
        try:
            address = urlsplit(self.url)
            self.configured = bool(
                self.token.strip() and address.scheme == "http" and address.hostname == "127.0.0.1"
                and address.port and not address.username and not address.password
                and not address.query and not address.fragment and not address.path
            )
        except ValueError:
            self.configured = False
        self.clear()

    def clear(self):
        self.pending = None

    async def _post(self, endpoint, body):
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as client:
                reply = await client.post(
                    self.url + "/v1/vla/" + endpoint, json=body,
                    headers={"Authorization": "Bearer " + self.token},
                )
                reply.raise_for_status()
                data = reply.json()
                if not isinstance(data, dict) or any(data.get(k) != body[k] for k in (
                        "device_id", "host", "model_id", "request_id")):
                    raise ValueError
                return data
        except (httpx.HTTPError, ValueError):
            if endpoint == "execute":
                raise Refused("执行结果未知，请在系统网关核对，禁止自动重试。") from None
            raise Refused("系统网关未确认任务或设备身份。") from None

    async def request(self, action, model_id, task, confirmation):
        pending = self.pending
        self.clear()
        if not self.configured:
            raise Refused("未配置该主机的 VLA 实机网关，禁止执行。")
        if action == "preflight":
            body = {"device_id": self.device_id, "host": self.host, "model_id": model_id,
                    "task": task, "request_id": secrets.token_hex(16)}
            reply = await self._post("preflight", body)
            checks = ("operator_authorized", "workspace_clear", "lease_ready", "safety_ready",
                      "feedback_fresh", "cameras_ready", "model_approved", "stop_available")
            ticket = reply.get("ticket")
            if (any(reply.get(key) is not True for key in checks)
                    or not isinstance(ticket, str) or not ticket.strip()):
                raise Refused("实机准入未通过，请检查现场授权、租约、停止、反馈、相机和权重。")
            # Approval remains with the gateway. Its single-use ticket stays server-side.
            nonce = secrets.token_urlsafe(24)
            self.pending = (body, ticket, nonce, time.monotonic() + 15)
            return {"ok": True, "confirmation": nonce}
        if action != "execute" or not pending:
            raise Refused("请先执行实机准入检查。")
        body, ticket, nonce, deadline = pending
        if (time.monotonic() >= deadline or model_id != body["model_id"] or task != body["task"]
                or not isinstance(confirmation, str) or not secrets.compare_digest(nonce, confirmation)):
            raise Refused("确认已过期或任务已更改。")
        reply = await self._post("execute", {**body, "ticket": ticket})
        if reply.get("accepted") is not True:
            raise Refused("系统网关未接受本次实机请求。")
        return {"ok": True, "request_id": body["request_id"]}
