"""Operator-session and M2b intent routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from ..system_intent import require_system_intent
from .deps import _service

session_router = APIRouter()


class SessionOpenIn(BaseModel):
    operator: str = Field(min_length=1, max_length=128)
    purpose: str = Field(min_length=1, max_length=500)
    robot_id: str | None = Field(default=None, max_length=128)


class SessionIdIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)


class SessionReasonIn(SessionIdIn):
    reason: str = Field(default="operator request", max_length=500)


class JointIntentIn(SessionIdIn):
    # Optional: with both fields empty the Studio requests a short-lived lease
    # from the system gateway for this intent and releases it afterwards.
    lease_id: str = Field(default="", max_length=128)
    holder: str = Field(default="", max_length=128)
    joint: str = Field(min_length=1, max_length=64)
    target_rad: float
    duration_s: float = Field(default=1.0, gt=0, le=30)
    max_velocity_rad_s: float = Field(default=0.35, gt=0, le=4.0)


class GripperIntentIn(SessionIdIn):
    lease_id: str = Field(default="", max_length=128)
    holder: str = Field(default="", max_length=128)
    position_rad: float
    duration_s: float = Field(default=1.0, gt=0, le=30)
    max_velocity_rad_s: float = Field(default=0.5, gt=0, le=4.0)


@session_router.post("/session/open")
def session_open(request: Request, body: SessionOpenIn) -> dict[str, Any]:
    return _service(request).session_open(
        body.operator, body.purpose, body.robot_id
    )


@session_router.post("/session/authorize")
def session_authorize(request: Request, body: SessionIdIn) -> dict[str, Any]:
    return _service(request).session_authorize(body.session_id)


@session_router.post("/session/degrade")
def session_degrade(request: Request, body: SessionReasonIn) -> dict[str, Any]:
    return _service(request).session_degrade(body.session_id, body.reason)


@session_router.post("/session/close")
def session_close(request: Request, body: SessionReasonIn) -> dict[str, Any]:
    return _service(request).session_close(body.session_id, body.reason)


@session_router.post("/session/intent/joint")
def session_intent_joint(request: Request, body: JointIntentIn) -> dict[str, Any]:
    service = _service(request)
    require_system_intent(service.settings, "POST /api/session/intent/joint")
    return service.session_intent_joint(
        body.session_id,
        body.lease_id,
        body.joint,
        body.target_rad,
        body.duration_s,
        body.max_velocity_rad_s,
        holder=body.holder,
    )


@session_router.post("/session/intent/gripper")
def session_intent_gripper(request: Request, body: GripperIntentIn) -> dict[str, Any]:
    service = _service(request)
    require_system_intent(service.settings, "POST /api/session/intent/gripper")
    return service.session_intent_gripper(
        body.session_id,
        body.lease_id,
        body.position_rad,
        body.duration_s,
        body.max_velocity_rad_s,
        holder=body.holder,
    )


@session_router.get("/session/current")
def session_current(request: Request) -> dict[str, Any]:
    return _service(request).session_current()


@session_router.get("/session/list")
def session_list(request: Request, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
    return _service(request).session_list(limit)


@session_router.get("/session/{session_id}/export")
def session_export(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_export(session_id)


@session_router.get("/session/{session_id}/analysis")
def session_analysis(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_analysis(session_id)


@session_router.get("/session/{session_id}/analysis/export")
def session_analysis_export(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_analysis_export(session_id)


@session_router.get("/session/{session_id}")
def session_get(request: Request, session_id: str) -> dict[str, Any]:
    return _service(request).session_get(session_id)
