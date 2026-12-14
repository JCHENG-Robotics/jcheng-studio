"""Device-first catalog and device-scoped availability.

These tests pin the operator-facing contract: every registered device stays in
the picker, a surface whose runtime is not built stays visible as ``planned``,
and an unknown active device fails closed instead of guessing.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from app.adapters.mock import MockRobotAdapter
from app.config import Settings
from app.domain.enums import Mode
from app.domain.device_catalog import DeviceCatalogError, load_device_catalog
from app.persistence.store import EventStore
from app.service import RobotService

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = PROJECT_ROOT / "configs" / "devices" / "catalog.yaml"


def test_catalog_covers_the_pivot_devices() -> None:
    catalog = load_device_catalog(CATALOG_PATH)

    assert catalog.default_device == "hiwonder.armpi-ultra"
    assert catalog.device_ids() == (
        "hiwonder.armpi-ultra",
        "agilex.piper-x",
        "agilex.piper-x-dexhand021s",
        "rokae.ar5",
        "agilex.piper-x-thor",
    )
    piper = catalog.get_device("agilex.piper-x")
    assert piper is not None
    assert piper.platform_status == "experimental"
    assert piper.binding_kind == "gateway_v1"
    assert len(piper.joints) == 6
    assert {joint.name for joint in piper.joints} == {
        f"joint{index}" for index in range(1, 7)
    }
    assert all(joint.verified is False for joint in piper.joints)
    # Named poses are operator registrations, not limits: each one lists every
    # joint in the same order as the joint table.
    assert [pose.id for pose in piper.poses] == ["start", "view_vertical"]
    assert [pose.label for pose in piper.poses] == ["起始位姿", "视野垂直位"]
    for pose in piper.poses:
        assert tuple(name for name, _ in pose.joints_deg) == tuple(
            joint.name for joint in piper.joints
        )
    start_pose = dict(piper.poses[0].joints_deg)
    assert start_pose["joint4"] == pytest.approx(34.614)
    view_pose = dict(piper.poses[1].joints_deg)
    assert view_pose["joint3"] == pytest.approx(-20.0)
    assert [function.id for function in piper.functions] == [
        "overview",
        "joints",
        "vla",
        "teach",
        "replay",
        "diagnostics",
        "profile",
    ]
    # The catalog is a projection: every reference resolves to a definition.
    for device in catalog.devices:
        for function in device.functions:
            assert function.capability in catalog.capabilities


def test_device_api_keeps_every_surface_visible(client) -> None:
    response = client.get("/api/devices")

    assert response.status_code == 200
    payload = response.json()
    assert payload["active_device_id"] == "hiwonder.armpi-ultra"
    devices = {device["id"]: device for device in payload["devices"]}
    assert set(devices) == {
        "hiwonder.armpi-ultra",
        "agilex.piper-x",
        "agilex.piper-x-dexhand021s",
        "rokae.ar5",
        "agilex.piper-x-thor",
    }

    combo = devices["agilex.piper-x-dexhand021s"]
    assert combo["active"] is False
    assert combo["binding"]["kind"] == "local_workstation"
    assert [(fn["id"], fn["route"], fn["status"]) for fn in combo["functions"]] == [
        ("overview", "", "available"),
        ("operate", "operate", "available"),
    ]

    armpi = devices["hiwonder.armpi-ultra"]
    assert armpi["active"] is True
    assert armpi["binding"]["status"] == "simulated"
    assert all(function["status"] != "not_connected" for function in armpi["functions"])

    piper = devices["agilex.piper-x"]
    assert piper["active"] is False
    assert piper["binding"]["status"] == "not_connected"
    piper_functions = {item["id"]: item for item in piper["functions"]}
    # Static profile is readable without a runtime; every live surface says why.
    assert piper_functions["profile"]["status"] == "available"
    assert piper_functions["overview"]["status"] == "not_connected"
    # teach is now a live surface (capture service surface); with no capture
    # service configured in this mock deployment it reports not_connected.
    assert piper_functions["teach"]["status"] == "not_connected"
    assert piper_functions["replay"]["status"] == "planned"

    agx = devices["rokae.ar5"]
    assert agx["display_name"] == "钛虎 AGX"
    assert agx["binding"]["kind"] == "agx_nrp"
    assert {item["id"]: item["status"] for item in agx["functions"]} == {
        "overview": "read_only",
        "control": "available",
        "monitor": "read_only",
        "profile": "available",
    }


def test_device_detail_and_unknown_device(client) -> None:
    found = client.get("/api/devices/agilex.piper-x")
    assert found.status_code == 200
    payload = found.json()
    assert payload["device"]["display_name"] == "AgileX PiPER X"
    assert payload["device"]["profile_sha256"] is not None
    assert len(payload["device"]["joints"]) == 6
    assert [pose["id"] for pose in payload["device"]["poses"]] == [
        "start",
        "view_vertical",
    ]
    assert payload["device"]["poses"][0]["joints_deg"]["joint1"] == pytest.approx(5.273)
    assert payload["device"]["accessories"][0]["id"] == "agilex.agx-gripper"

    missing = client.get("/api/devices/not.a.device")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "DEVICE_NOT_FOUND"


def test_active_piper_without_gateway_is_explicitly_unconfigured(
    settings: Settings, mapping, clock
) -> None:
    piper_settings = replace(
        settings,
        device_id="agilex.piper-x",
        gateway_v1_url=None,
    )
    adapter = MockRobotAdapter(mapping, clock=clock)
    store = EventStore(piper_settings.db_path)
    service = RobotService(piper_settings, mapping, adapter, store, clock=clock)
    try:
        payload = service.devices()
        piper = next(
            device
            for device in payload["devices"]
            if device["id"] == "agilex.piper-x"
        )
        assert piper["active"] is True
        assert piper["binding"]["status"] == "not_configured"
        functions = {item["id"]: item for item in piper["functions"]}
        assert functions["overview"]["status"] == "not_configured"
        assert functions["profile"]["status"] == "available"
        # ArmPi is retained but explicitly not this backend's active device.
        armpi = next(
            device
            for device in payload["devices"]
            if device["id"] == "hiwonder.armpi-ultra"
        )
        assert armpi["binding"]["status"] == "not_connected"
    finally:
        service.close()


def test_active_piper_with_unreachable_gateway_is_degraded(
    settings: Settings, mapping, clock
) -> None:
    piper_settings = replace(
        settings,
        device_id="agilex.piper-x",
        gateway_v1_url="http://127.0.0.1:1",
        gateway_v1_timeout_s=0.5,
    )
    adapter = MockRobotAdapter(mapping, clock=clock)
    store = EventStore(piper_settings.db_path)
    service = RobotService(piper_settings, mapping, adapter, store, clock=clock)
    try:
        payload = service.devices()
        piper = next(
            device
            for device in payload["devices"]
            if device["id"] == "agilex.piper-x"
        )
        assert piper["binding"]["status"] == "degraded"
        assert piper["binding"]["note"]
        functions = {item["id"]: item for item in piper["functions"]}
        assert functions["overview"]["status"] == "degraded"
        assert functions["profile"]["status"] == "available"
    finally:
        service.close()


def test_active_piper_with_a_latched_stop_is_read_only_not_degraded(
    settings: Settings, mapping, clock, monkeypatch
) -> None:
    # A reachable, authenticated gateway with a matching contract is not a
    # degraded binding just because a safety stop is latched. The console is
    # read-only; execution is blocked by the safety gate, not by transport.
    piper_settings = replace(
        settings,
        mode=Mode.HARDWARE,
        device_id="agilex.piper-x",
        gateway_v1_url="http://127.0.0.1:8768",
        gateway_v1_token="test-token",
        piper_replay_enabled=True,
    )
    adapter = MockRobotAdapter(mapping, clock=clock)
    store = EventStore(piper_settings.db_path)
    service = RobotService(piper_settings, mapping, adapter, store, clock=clock)
    probe = {
        "configured": True,
        "reachable": True,
        "authenticated": True,
        "read_only": True,
        "ready": False,
        "health_status": "ok",
        "contract_hash": "sha256:" + "a" * 64,
        "contract_match": True,
        "state_fresh": True,
        "state_truth": "measured",
        "state_seq": 1,
        "joint_count": 6,
        "battery_voltage": 24.0,
        "safety_state": "STOP_LATCHED",
        "stop_latched": True,
        "violation_codes": ["SAFETY_STOP_LATCHED"],
        "errors": [],
    }
    monkeypatch.setattr(service, "gateway_v1_status", lambda: probe)
    try:
        payload = service.devices()
        piper = next(
            device
            for device in payload["devices"]
            if device["id"] == "agilex.piper-x"
        )
        assert piper["binding"]["status"] == "read_only"
        assert "STOP_LATCHED" in piper["binding"]["detail"]
        assert piper["capability_status"]["status"] == "read_only"
        functions = {item["id"]: item for item in piper["functions"]}
        assert functions["overview"]["status"] == "read_only"
        assert functions["joints"]["status"] == "read_only"
        assert functions["profile"]["status"] == "available"
    finally:
        service.close()


def test_unknown_active_device_fails_closed(
    settings: Settings, mapping, clock
) -> None:
    bad_settings = replace(settings, device_id="vendor.unknown")
    adapter = MockRobotAdapter(mapping, clock=clock)
    store = EventStore(bad_settings.db_path)

    with pytest.raises(ValueError, match="ARMPI_DEVICE"):
        RobotService(bad_settings, mapping, adapter, store, clock=clock)


def test_catalog_rejects_unknown_capability(tmp_path: Path) -> None:
    raw = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    raw["devices"][1]["capabilities"].append("arm.not_registered")
    broken = tmp_path / "catalog.yaml"
    broken.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")

    with pytest.raises(DeviceCatalogError, match="unknown capability"):
        load_device_catalog(broken)


def test_catalog_rejects_duplicate_function_route(tmp_path: Path) -> None:
    raw = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    functions = raw["devices"][1]["functions"]
    functions[1]["route"] = functions[0]["route"]
    broken = tmp_path / "catalog.yaml"
    broken.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")

    with pytest.raises(DeviceCatalogError, match="duplicate routes"):
        load_device_catalog(broken)


def test_catalog_rejects_pose_with_an_unregistered_joint(tmp_path: Path) -> None:
    raw = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    raw["devices"][1]["poses"][0]["joints_deg"]["joint7"] = 0.0
    broken = tmp_path / "catalog.yaml"
    broken.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")

    with pytest.raises(DeviceCatalogError, match="device joints"):
        load_device_catalog(broken)


def test_thor_workspace_uses_its_own_capture_target(client) -> None:
    path = "/api/devices/agilex.piper-x-thor"
    thor = client.get(path).json()["device"]
    assert thor["binding"]["kind"] == "thor_monitor"
    assert thor["binding"]["status"] == "not_configured"
    assert thor["functions"][-1]["status"] == "available"
    client.app.state.service.capture_target_ids = frozenset({"thor"})
    payload = client.get(path).json()
    assert payload["active_device_id"] == "hiwonder.armpi-ultra"
    assert not payload["device"]["active"]
    assert all(f["access"] in {"read", "static", "offline"} for f in payload["device"]["functions"])
    assert payload["device"]["capability_status"]["status"] == "read_only"
    assert [(f["route"], f["status"]) for f in payload["device"]["functions"]] == [
        ("", "read_only"), ("arms", "read_only"), ("vla", "not_configured"),
        ("diagnostics", "read_only"),
        ("profile", "available"),
    ]
