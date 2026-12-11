"""Studio transport for the existing NRP Operator control contract."""

from __future__ import annotations

import json
from enum import Enum
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from .loopback import NoRedirect, require_loopback_origin


class AgxAction(str, Enum):
    CLAIM = "claim"
    HEARTBEAT = "heartbeat"
    RELEASE = "release"
    ESTOP = "stop"
    ARM = "arm"
    GRIPPER = "gripper"
    BODY = "body"
    NECK = "neck"
    BASE_TRANSLATE = "base-translate"
    BASE_ROTATE = "base-rotate"
    BASE_STOP = "base-stop"


ACTION_PATHS = {
    AgxAction.CLAIM: "lease/claim",
    AgxAction.HEARTBEAT: "lease/heartbeat",
    AgxAction.RELEASE: "lease/release",
    AgxAction.ESTOP: "estop",
    AgxAction.ARM: "arm/set",
    AgxAction.GRIPPER: "gripper/set",
    AgxAction.BODY: "body/joint",
    AgxAction.NECK: "neck/set",
    AgxAction.BASE_TRANSLATE: "chassis/relative",
    AgxAction.BASE_ROTATE: "chassis/rotate",
    AgxAction.BASE_STOP: "chassis/stop",
}


class AgxReadout(str, Enum):
    TASKS = "tasks"
    JOBS = "jobs"
    WEIGHTS = "weights"
    BUSINESS = "business"
    DIAGNOSTICS = "diagnostics"
    SETTINGS = "settings"


READOUT_PATHS = {
    AgxReadout.TASKS: "tasks",
    AgxReadout.JOBS: "jobs",
    AgxReadout.WEIGHTS: "weights/status",
    AgxReadout.BUSINESS: "business/ress",
    AgxReadout.DIAGNOSTICS: "diagnostics/catalog",
    AgxReadout.SETTINGS: "settings",
}


class AgxWorkbenchClient:
    def __init__(self, base_url: str, *, control_enabled: bool) -> None:
        self.origin = require_loopback_origin(base_url, "JCHENG_AGX_NRP_OPERATOR_URL")
        self.control_enabled = control_enabled
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def _request(self, path: str, ui: str | None, data: dict | None = None) -> tuple[int, dict]:
        headers = {"Accept": "application/json"}
        if ui:
            headers["X-ERCS-UI-SESSION"] = ui
        body = json.dumps(data, allow_nan=False).encode() if data is not None else None
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(f"{self.origin}/nrp/api/v1/{path}", data=body, headers=headers)
        try:
            response = self.opener.open(request, timeout=9)
        except HTTPError as exc:
            response = exc
        with response:
            status = response.code
            raw = response.read(262_145)
        if len(raw) > 262_144:
            raise ValueError("oversized NRP control response")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("invalid NRP control response")
        return status, result

    def local_owner(self, ui: str) -> bool:
        status, result = self._request("control/auth/status", ui)
        auth = result.get("auth") or {}
        session = auth.get("session") or {}
        return (
            status == 200 and result.get("ok") is True and auth.get("local_owner") is True
            and session.get("authenticated") is True and session.get("owner") is True
        )

    def status(self, ui: str | None = None) -> dict:
        status, result = self._request("control/status", ui)
        control = result.get("control")
        if status != 200 or result.get("ok") is not True or not isinstance(control, dict):
            raise ValueError("NRP control status unavailable")
        lease = control.get("ui_lease") or {}
        native = control.get("native") or {}
        safety = native.get("safety") or {}
        state = native.get("state") or {}
        domains = (native.get("health") or {}).get("domains") or {}
        neck = native.get("neck") or {}
        return {
            "enabled": self.control_enabled,
            "ready": control.get("manual_motion_ready") is True,
            "blocking_codes": [
                row["code"] for row in control.get("blocking_reasons") or []
                if isinstance(row, dict) and isinstance(row.get("code"), str)
            ],
            "lease_active": lease.get("active") if isinstance(lease.get("active"), bool) else None,
            "lease_owned": lease.get("held_by_this_page") is True,
            "software_estop": safety.get("software_estop"),
            "physical_estop": safety.get("physical_estop_active") if safety.get("physical_estop_known") is True else None,
            "domains": {
                name: {key: entry.get(key) for key in ("level", "feedback_age_ns")}
                for name, entry in domains.items() if isinstance(entry, dict)
            },
            "joints_rad": {
                "left_arm": state.get("left_arm"),
                "right_arm": state.get("right_arm"),
                "body": [*state["legs"], *state["waist"]]
                if isinstance(state.get("legs"), list) and isinstance(state.get("waist"), list) else None,
                "neck": [neck.get(key) for key in ("yaw_z_rad", "pitch_x_rad", "roll_y_rad")],
            },
        }

    def action(self, action: AgxAction, ui: str, data: dict) -> tuple[int, dict]:
        return self._request(f"control/{ACTION_PATHS[action]}", ui, data)


    def readout(self, section: AgxReadout) -> dict:
        code, result = self._request(READOUT_PATHS[section], None)
        if code != 200 or result.get("ok") is False:
            raise ValueError("NRP readout unavailable")
        if section in (AgxReadout.TASKS, AgxReadout.JOBS):
            id_key = "task_id" if section is AgxReadout.TASKS else "job_id"
            records = result.get(section.value)
            if not isinstance(records, list):
                raise ValueError("missing NRP records")
            return {"records": [
                {key: entry.get(key) for key in (id_key, "kind", "state", "updated_at")}
                for entry in records[:50] if isinstance(entry, dict)
            ]}
        if section is AgxReadout.WEIGHTS:
            service = result.get("service") or {}
            return {"fields": {key: service.get(key) for key in ("listening", "model_loaded", "backend", "precision")}}
        if section is AgxReadout.BUSINESS:
            runtime = result.get("runtime") or {}
            inference = result.get("inference") or {}
            commerce = result.get("commerce") or {}
            return {"fields": {
                "state": runtime.get("state"),
                "inference": inference.get("reachable"),
                "commerce": commerce.get("reachable"),
            }}
        if section is AgxReadout.DIAGNOSTICS:
            allowable = result.get("nrp_readonly_allowlist") or []
            return {"diagnostics": [item for item in allowable if isinstance(item, str)]}
        return {"fields": {"generation": result.get("generation"), "updated_at": result.get("updated_at")}}
