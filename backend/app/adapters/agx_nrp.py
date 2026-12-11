"""Read-only Studio projection of the ERCS Native Robot Platform mirror."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from .loopback import require_loopback


CLOCK_SKEW_BUDGET_MS = 100


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AgxNrpClient:
    def __init__(self, url: str, timeout_s: float = 2.0, *, operator_url: str | None = None) -> None:
        base = self._origin(url, "JCHENG_AGX_NRP_URL")
        operator = self._origin(operator_url, "JCHENG_AGX_NRP_OPERATOR_URL") if operator_url else base
        self.workbench_url = f"{operator}/nrp/"
        self.url = f"{base}/nrp/api/v1/mirror/ercs"
        self.timeout_s = timeout_s
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    @staticmethod
    def _origin(url: str, label: str) -> str:
        base = require_loopback(url, label)
        parts = urlsplit(base)
        if parts.username or parts.password or parts.path or parts.query or parts.fragment:
            raise ValueError(f"{label} must be a loopback origin")
        return base

    @staticmethod
    def _flag(value: object) -> bool | None:
        return value if isinstance(value, bool) else None

    def status(self) -> dict:
        with self.opener.open(self.url, timeout=self.timeout_s) as response:
            data = response.read(65_537)
        if len(data) > 65_536:
            raise ValueError("oversized ERCS mirror")
        payload = json.loads(data)
        if not isinstance(payload, dict) or type(payload.get("connected")) is not bool:
            raise ValueError("invalid ERCS mirror")

        connected = payload["connected"]
        as_of = payload.get("as_of")
        budget = payload.get("max_age_ms")
        fresh = False
        if connected and payload.get("stale") is False and isinstance(as_of, str) and type(budget) is int:
            sampled = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
            if sampled.tzinfo is not None:
                age_ms = (datetime.now(timezone.utc) - sampled).total_seconds() * 1000
                # Allow small clock offsets while shortening the local
                # freshness window by the same amount.
                fresh = -CLOCK_SKEW_BUDGET_MS <= age_ms <= budget - CLOCK_SKEW_BUDGET_MS
        safety = payload.get("safety")
        safety = safety if fresh and isinstance(safety, dict) else {}
        episode = payload.get("episode")
        phase = episode.get("state") if fresh and isinstance(episode, dict) else None

        software_estop = safety.get("software_estop")
        return {
            "workbench_url": self.workbench_url,
            "connected": connected,
            "stale": not fresh,
            "as_of": as_of if isinstance(as_of, str) else None,
            "software_estop": software_estop
            if software_estop in ("NORMAL", "LATCHED", "RESET_READY") else None,
            "physical_estop": self._flag(safety.get("physical_estop_active"))
            if safety.get("physical_estop_known") is True else None,
            "motion_blocked": self._flag(safety.get("motion_blocked")),
            "episode_state": phase if isinstance(phase, str) and len(phase) <= 64 else None,
        }
