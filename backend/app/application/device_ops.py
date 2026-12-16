"""Device catalog and device-scoped availability.

The console is device-first: this module resolves the Studio-owned catalog into
the picker and workspace payloads. It reads the catalog, the active binding and
the existing capability registry; it never touches a device and never changes a
motion authority.

Availability is deliberately explicit. A device that is not bound to this
backend does not disappear from the picker: its functions are returned with
``not_connected`` or ``planned`` and a reason. A feature whose runtime is not
built (PiPER X P3) stays visible as ``planned``. That is the same rule the
capability registry already follows.
"""

from __future__ import annotations

from typing import Any

from ..domain.device_catalog import DeviceEntry, DeviceFunction
from ..domain.enums import Mode
from ..domain.models import utc_now_iso
from ..errors import ServiceError

AVAILABLE = "available"
READ_ONLY = "read_only"
DEGRADED = "degraded"
NOT_CONFIGURED = "not_configured"
NOT_CONNECTED = "not_connected"
PLANNED = "planned"
BLOCKED = "blocked"
OFFLINE = "offline"
SIMULATED = "simulated"

STATUS_ORDER = (
    AVAILABLE,
    READ_ONLY,
    SIMULATED,
    DEGRADED,
    NOT_CONFIGURED,
    NOT_CONNECTED,
    PLANNED,
    BLOCKED,
    OFFLINE,
)


class DeviceOperations:
    """Resolve catalog entries into device payloads for the operator console."""

    # The router serves capture independently of the active console.
    capture_target_ids: frozenset[str] = frozenset()
    vla_devices: frozenset[str] = frozenset()

    def devices(self) -> dict[str, Any]:
        catalog = self.device_catalog
        active_device_id = self.settings.device_id
        # One gateway probe per request instead of one per binding/function.
        probe_cache: dict[str, Any] = {}
        features = self._capability_features(probe_cache)
        devices = [
            self._resolve_device(device, active_device_id, features, probe_cache)
            for device in catalog.devices
        ]
        summary = {
            status: sum(
                1
                for device in devices
                for function in device["functions"]
                if function["status"] == status
            )
            for status in STATUS_ORDER
        }
        return {
            "schema_version": 1,
            "generated_at": utc_now_iso(),
            "active_device_id": active_device_id,
            "catalog_version": catalog.catalog_version,
            "catalog_hash": catalog.catalog_hash,
            "source": catalog.source,
            "capabilities": {
                key: value.to_public_dict()
                for key, value in catalog.capabilities.items()
            },
            "devices": devices,
            "summary": summary,
        }

    def device(self, device_id: str) -> dict[str, Any]:
        catalog = self.device_catalog
        entry = catalog.get_device(device_id)
        if entry is None:
            raise ServiceError(
                "DEVICE_NOT_FOUND",
                f"device is not registered in the Studio catalog: {device_id}",
                status_code=404,
                details={"device_id": device_id, "known": list(catalog.device_ids())},
            )
        payload = self.devices()
        resolved = next(
            device for device in payload["devices"] if device["id"] == entry.id
        )
        payload["device"] = resolved
        return payload

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _cached(
        cache: dict[str, Any] | None,
        key: str,
        loader: Any,
    ) -> Any:
        if cache is None:
            return loader()
        if key not in cache:
            cache[key] = loader()
        return cache[key]

    def _capability_features(
        self, probe_cache: dict[str, Any] | None = None
    ) -> dict[str, dict[str, Any]]:
        return {
            feature["id"]: feature
            for feature in self.capabilities(probe_cache=probe_cache).get(
                "features", []
            )
        }

    def _resolve_device(
        self,
        device: DeviceEntry,
        active_device_id: str,
        features: dict[str, dict[str, Any]],
        probe_cache: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        active = device.id == active_device_id
        binding = self._binding(device, active, active_device_id, probe_cache)
        binding.setdefault("note", device.binding_note)
        functions = [
            self._resolve_function(
                device, function, binding, active, features, probe_cache
            )
            for function in device.functions
        ]
        capability_status = self._capability_status(device, binding, active)
        payload = device.to_public_dict()
        payload.update(
            {
                "active": active,
                "binding": binding,
                "capability_status": capability_status,
                "capability_details": [
                    {
                        "id": capability_id,
                        "title": self.device_catalog.capabilities[capability_id].title,
                        "description": self.device_catalog.capabilities[
                            capability_id
                        ].description,
                        "status": capability_status["status"],
                    }
                    for capability_id in self.device_capabilities(device)
                ],
                "functions": functions,
                "function_summary": {
                    status: sum(1 for item in functions if item["status"] == status)
                    for status in STATUS_ORDER
                    if any(item["status"] == status for item in functions)
                },
            }
        )
        return payload

    @staticmethod
    def device_capabilities(device: DeviceEntry) -> list[str]:
        return list(device.capabilities)

    @staticmethod
    def _safety_block(probe: dict[str, Any]) -> str:
        """Return the safety state that blocks execution, or an empty string.

        A reachable, authenticated gateway whose contract matches and whose
        state is fresh is not ``degraded`` just because a stop is latched: the
        binding stays read-only and the execution surface is ``blocked`` by the
        safety gate.
        """
        if not (
            probe.get("authenticated")
            and probe.get("contract_match") is True
            and probe.get("state_fresh") is True
        ):
            return ""
        state = str(probe.get("safety_state") or "")
        if probe.get("stop_latched") or state in {"STOP_LATCHED", "FAULT"}:
            return state or "STOP_LATCHED"
        return ""

    def _binding(
        self,
        device: DeviceEntry,
        active: bool,
        active_device_id: str,
        probe_cache: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        kind = device.binding_kind
        if kind == "thor_monitor":
            if "thor" in self.capture_target_ids:
                return {"kind": kind, "status": READ_ONLY, "detail": device.binding_note}
            return {"kind": kind, "status": NOT_CONFIGURED, "detail": "未配置 Thor 采集服务。"}
        if kind == "agx_nrp":
            return {"kind": kind, "status": READ_ONLY, "detail": device.binding_note}
        if kind == "local_workstation":
            return {"kind": kind, "status": AVAILABLE, "detail": device.binding_note}
        if kind == "none" or device.platform_status == "planned":
            return {"kind": kind, "status": PLANNED, "detail": device.binding_note}
        if not active:
            return {
                "kind": kind,
                "status": NOT_CONNECTED,
                "detail": f"本后端绑定 {active_device_id}；该设备仅展示档案。",
            }
        if kind == "local_armpi":
            state = self._state()
            if self.settings.mode is Mode.MOCK:
                return {
                    "kind": kind,
                    "status": SIMULATED,
                    "detail": "Mock 仿真；source=SIMULATION，不连接真实设备。",
                }
            if self.settings.mode is Mode.HARDWARE:
                if state.capabilities.hardware_motion:
                    return {
                        "kind": kind,
                        "status": AVAILABLE,
                        "detail": "硬件适配器已连接；运动仍受安全门禁约束。",
                    }
                return {
                    "kind": kind,
                    "status": READ_ONLY,
                    "detail": "硬件只读；ARMPI_HARDWARE_MOTION=0。",
                }
            return {
                "kind": kind,
                "status": READ_ONLY,
                "detail": "Legacy 模式；legacy 运动默认禁用。",
            }
        if kind == "gateway_v1":
            probe = self._cached(probe_cache, "gateway_v1", self.gateway_v1_status)
            if not probe.get("configured"):
                return {
                    "kind": kind,
                    "status": NOT_CONFIGURED,
                    "detail": (
                        "ARMPI_GATEWAY_V1_URL 未配置；设置 PiPER /v1 网关地址后可用。"
                    ),
                }
            if probe.get("ready"):
                if self.settings.piper_replay_enabled:
                    return {
                        "kind": kind,
                        "status": AVAILABLE,
                        "detail": (
                            "系统 /v1 已连接；只读 + 意图（Studio 按需申请短租约"
                            "并立即释放，不持有租约权威）。"
                        ),
                    }
                return {
                    "kind": kind,
                    "status": READ_ONLY,
                    "detail": "只读 /v1 已连接；Studio 不持有租约、不执行运动。",
                }
            blocked = self._safety_block(probe)
            if blocked:
                return {
                    "kind": kind,
                    "status": READ_ONLY,
                    "detail": (
                        f"系统 /v1 已连接；安全状态 {blocked}，执行被阻止；"
                        "复位并重新使能后可执行。"
                    ),
                }
            errors = probe.get("errors") or []
            message = errors[0].get("message") if errors else "网关未就绪"
            return {
                "kind": kind,
                "status": DEGRADED,
                "detail": str(message),
            }
        return {
            "kind": kind,
            "status": PLANNED,
            "detail": device.binding_note,
        }

    def _resolve_function(
        self,
        device: DeviceEntry,
        function: DeviceFunction,
        binding: dict[str, str],
        active: bool,
        features: dict[str, dict[str, Any]],
        probe_cache: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        status, detail = self._function_status(
            device, function, binding, active, features, probe_cache
        )
        payload = function.to_public_dict()
        payload.update({"status": status, "detail": detail})
        payload["capability_title"] = self.device_catalog.capabilities[
            function.capability
        ].title
        return payload

    def _function_status(
        self,
        device: DeviceEntry,
        function: DeviceFunction,
        binding: dict[str, str],
        active: bool,
        features: dict[str, dict[str, Any]],
        probe_cache: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        if function.implementation == "planned":
            phase = f"（{function.phase}）" if function.phase else ""
            return PLANNED, f"运行面未实现{phase}；入口保留，避免功能消失。"
        if device.binding_kind == "local_workstation":
            return AVAILABLE, "工作区已注册；实时可用性与安全状态见面板。"
        if function.access == "static":
            return AVAILABLE, "设备档案为只读快照，不需要运行时接入。"
        if function.id == "vla":
            if device.id in self.vla_devices:
                return AVAILABLE, "已登记推理主机。权重和实机准入状态见 VLA 页面。"
            return NOT_CONFIGURED, "请使用已配置推理主机的 Studio 局域网入口。"
        if device.binding_kind == "thor_monitor":
            return binding["status"], binding["detail"]
        if device.binding_kind == "agx_nrp":
            if function.id == "control":
                return AVAILABLE, "实机转发和租约状态见机器人控制页。"
            return READ_ONLY, device.binding_note
        if not active:
            if device.platform_status == "planned":
                return PLANNED, "身份门禁未通过；不接后端。"
            return (
                NOT_CONNECTED,
                f"本后端绑定 {self.settings.device_id}；切换绑定后才能读取该设备。",
            )
        if device.binding_kind == "local_armpi":
            feature = features.get(function.feature_id or "")
            if feature is not None:
                return str(feature["status"]), str(feature["detail"])
            return AVAILABLE, "只读页面可用。"
        if device.binding_kind == "gateway_v1":
            if function.access == "offline":
                return AVAILABLE, "离线工具可用；不接触设备。"
            if function.access == "intent":
                if function.requires_gateway:
                    if not self.settings.piper_replay_enabled:
                        return (
                            NOT_CONFIGURED,
                            "PiPER 回放未启用；设置 ARMPI_PIPER_REPLAY=1 并配置 /v1 网关。",
                        )
                    probe = self._cached(
                        probe_cache, "gateway_v1", self.gateway_v1_status
                    )
                    if not probe.get("configured"):
                        return (
                            NOT_CONFIGURED,
                            "ARMPI_GATEWAY_V1_URL 未配置；回放入口不可用。",
                        )
                    if probe.get("ready"):
                        return (
                            AVAILABLE,
                            "系统意图已启用；租约、限位与停止仍由系统层执行。",
                        )
                    blocked = self._safety_block(probe)
                    if blocked:
                        return (
                            BLOCKED,
                            f"系统安全状态 {blocked}；停止锁存/故障，复位后可执行。",
                        )
                    errors = probe.get("errors") or []
                    message = errors[0].get("message") if errors else "网关未就绪"
                    return DEGRADED, str(message)
                if function.id == "teach":
                    if self.settings.capture_url:
                        return (
                            AVAILABLE,
                            "采集服务已配置；连接与录制状态见页面。",
                        )
                    return (
                        NOT_CONFIGURED,
                        "JCHENG_CAPTURE_URL 未配置；设置后采集面可用。",
                    )
                return (
                    NOT_CONFIGURED,
                    "Studio 只转发意图；该执行路径尚未接入 /v1。",
                )
            if binding["status"] in (READ_ONLY, AVAILABLE):
                return READ_ONLY, binding["detail"]
            return binding["status"], binding["detail"]
        return PLANNED, device.binding_note

    @staticmethod
    def _capability_status(
        device: DeviceEntry, binding: dict[str, str], active: bool
    ) -> dict[str, str]:
        if device.platform_status == "planned":
            return {
                "status": PLANNED,
                "detail": "身份门禁未通过；能力仅为厂商公开事实。",
            }
        if not active and device.binding_kind != "thor_monitor":
            return {
                "status": NOT_CONNECTED,
                "detail": f"本后端未绑定 {device.display_name}。",
            }
        return {
            "status": binding["status"],
            "detail": binding["detail"],
        }
