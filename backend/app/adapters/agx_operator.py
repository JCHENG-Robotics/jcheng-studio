"""Read AGX's native Operator control status over a loopback tunnel."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.request import ProxyHandler, build_opener

from .loopback import NoRedirect, require_loopback_origin

_DOMAINS = ("LEFT_ARM", "RIGHT_ARM", "LEFT_GRIPPER", "RIGHT_GRIPPER", "BODY", "NECK", "CHASSIS")


def _flag(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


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
        domain_status = {}
        for domain in _DOMAINS:
            entry = domains.get(domain)
            if isinstance(entry, dict):
                level = entry.get("level")
                levels[domain] = level if level in ("OK", "DEGRADED", "FAULT", "DISABLED", "OFFLINE") else None
                age = entry.get("feedback_age_ns")
                detail = entry.get("detail")
                domain_status[domain] = {
                    "connected": _flag(entry.get("connected")),
                    "enabled": _flag(entry.get("enabled")),
                    "fault": _flag(entry.get("fault")),
                    "feedback_age_ns": age if type(age) is int and 0 < age <= 2**53 - 1 else None,
                    "detail": detail[:256] if isinstance(detail, str) else None,
                }
        service = _object(native.get("service"))
        chassis_policy = _object(_object(native.get("policy")).get("CHASSIS")).get("mode")
        chassis_configured = _object(_object(native.get("chassis")).get("status")).get("configured")
        software_estop = safety.get("software_estop")
        ready = control.get("manual_motion_ready")
        return {
            "native_available": bool(native),
            "reported_manual_ready": ready if native and isinstance(ready, bool) else None,
            "physical_estop": active
            if safety.get("physical_estop_known") is True and isinstance(active, bool) else None,
            "domains": levels,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "core_running": _flag(service.get("running")),
            "software_estop": software_estop if software_estop in ("NORMAL", "LATCHED", "RESET_READY") else None,
            "motion_blocked": _flag(safety.get("motion_blocked")),
            "domain_status": domain_status,
            "chassis_policy_disabled": chassis_policy == "DISABLED" if isinstance(chassis_policy, str) else None,
            "chassis_configured": _flag(chassis_configured),
        }
