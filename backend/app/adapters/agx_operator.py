"""Read AGX's native Operator control status over a loopback tunnel."""

from __future__ import annotations

import json
from urllib.request import ProxyHandler, build_opener

from .loopback import NoRedirect, require_loopback_origin

_DOMAINS = ("LEFT_ARM", "RIGHT_ARM", "LEFT_GRIPPER", "RIGHT_GRIPPER", "BODY", "NECK", "CHASSIS")


class AgxOperatorClient:
    def __init__(self, base_url: str) -> None:
        base = require_loopback_origin(base_url, "JCHENG_AGX_OPERATOR_API_URL")
        self.url = f"{base}/api/v1/control/status"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def status(self) -> dict:
        with self.opener.open(self.url, timeout=2.0) as response:
            data = response.read(524_289)
        if len(data) > 524_288:
            raise ValueError("oversized Operator status")
        payload = json.loads(data)
        if not isinstance(payload, dict) or payload.get("ok") is not True:
            raise ValueError("invalid Operator status")
        control = payload.get("control")
        if not isinstance(control, dict):
            raise ValueError("missing control status")
        native = control.get("native")
        native = native if isinstance(native, dict) and native.get("ok") is True else {}
        health = native.get("health")
        domains = health.get("domains") if isinstance(health, dict) else {}
        domains = domains if isinstance(domains, dict) else {}
        safety = native.get("safety")
        safety = safety if isinstance(safety, dict) else {}
        active = safety.get("physical_estop_active")
        levels = {}
        for domain in _DOMAINS:
            entry = domains.get(domain)
            if isinstance(entry, dict):
                level = entry.get("level")
                levels[domain] = level if level in ("OK", "DEGRADED", "FAULT", "DISABLED", "OFFLINE") else None
        ready = control.get("manual_motion_ready")
        return {
            "native_available": bool(native),
            "reported_manual_ready": ready if native and isinstance(ready, bool) else None,
            "physical_estop": active
            if safety.get("physical_estop_known") is True and isinstance(active, bool) else None,
            "domains": levels,
        }
