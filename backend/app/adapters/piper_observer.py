"""Read the System-owned PiPER observer through a loopback tunnel."""

from __future__ import annotations

import json
from urllib.request import ProxyHandler, build_opener

from pydantic import BaseModel, FiniteFloat

from .loopback import NoRedirect, require_loopback_origin


class PiperController(BaseModel):
    ctrl_mode: int
    name: str
    motion_status: int
    mode_feed: int
    fault: bool
    err_code: int
    joint_limit_bits: int
    joint_comm_bits: int


class PiperGripper(BaseModel):
    position_raw: FiniteFloat
    effort_raw: int
    status_code: int


class PiperFeedback(BaseModel):
    unit: str
    interface: str
    fresh: bool
    age_ms: int | None
    joints_deg: dict[str, FiniteFloat]
    controller: PiperController | None
    gripper: PiperGripper | None


class PiperObserverClient:
    def __init__(self, base_url: str) -> None:
        origin = require_loopback_origin(base_url, "JCHENG_PIPER_OBSERVER_URL")
        self.url = f"{origin}/observer/piper/status"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def status(self) -> PiperFeedback:
        with self.opener.open(self.url, timeout=1.0) as response:
            data = response.read(8193)
        if len(data) > 8192:
            raise ValueError("oversized PiPER feedback")
        return PiperFeedback.model_validate(json.loads(data))
