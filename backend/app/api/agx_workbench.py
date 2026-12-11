"""Fixed routes for Studio's AGX Operator panel."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError

from ..adapters.agx_workbench import AgxAction, AgxReadout, AgxWorkbenchClient
from ..adapters.loopback import LOOPBACK_HOSTS
from ..auth import origin_matches
from ..errors import ServiceError

router = APIRouter(prefix="/agx/workbench")
Ui = Annotated[UUID, Header(alias="X-ERCS-UI-SESSION")]
Side = Literal["left", "right"]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Arm(Command):
    side: Side
    joints_deg: Annotated[list[FiniteFloat], Field(min_length=7, max_length=7)]


class Gripper(Command):
    side: Side
    opening: FiniteFloat


class Body(Command):
    joints_deg: Annotated[list[FiniteFloat], Field(min_length=5, max_length=5)]


class Neck(Command):
    joints_deg: Annotated[list[FiniteFloat], Field(min_length=3, max_length=3)]


class Translate(Command):
    distance_m: FiniteFloat
    direction_deg: FiniteFloat


class Rotate(Command):
    yaw_deg: FiniteFloat


COMMANDS = {
    AgxAction.ARM: Arm,
    AgxAction.GRIPPER: Gripper,
    AgxAction.BODY: Body,
    AgxAction.NECK: Neck,
    AgxAction.BASE_TRANSLATE: Translate,
    AgxAction.BASE_ROTATE: Rotate,
}


def _client(request: Request) -> AgxWorkbenchClient:
    client = request.app.state.agx_workbench
    if client is None:
        raise ServiceError("AGX_WORKBENCH_UNCONFIGURED", "尚未配置 AGX 工作台连接。", status_code=503)
    return client


def _local_browser(request: Request) -> bool:
    return (
        request.client is not None
        and request.client.host in LOOPBACK_HOSTS
        and request.url.hostname in LOOPBACK_HOSTS
        and request.headers.get("sec-fetch-site") != "cross-site"
    )


@router.get("/status")
def status(request: Request, ui: Ui) -> dict:
    try:
        client = _client(request)
        result = client.status(str(ui))
        result["local_owner"] = (
            client.control_enabled and _local_browser(request) and client.local_owner(str(ui))
        )
        return result
    except (OSError, ValueError) as exc:
        raise ServiceError("AGX_WORKBENCH_UNAVAILABLE", "无法读取 Operator 状态。", status_code=502) from exc


@router.get("/readouts/{section}")
def readout(section: AgxReadout, request: Request) -> dict:
    try:
        return _client(request).readout(section)
    except (OSError, ValueError) as exc:
        raise ServiceError("AGX_READOUT_UNAVAILABLE", "无法读取此项 NRP 状态。", status_code=502) from exc


@router.post("/actions/{action}")
def run_action(action: AgxAction, body: dict, request: Request, ui: Ui) -> dict:
    if request.app.state.settings.device_id != "rokae.ar5":
        raise ServiceError("AGX_CONSOLE_REQUIRED", "请先切换到钛虎 AGX 控制台。", status_code=409)
    client = _client(request)
    if not client.control_enabled:
        raise ServiceError("AGX_CONTROL_DISABLED", "当前 Studio 未启用 AGX 操作转发。", status_code=503)
    if not _local_browser(request) or not origin_matches(
        request.headers.get("origin"), scheme=request.url.scheme,
        host_header=request.headers.get("host", ""), allow_ws=False,
    ):
        raise ServiceError("AGX_LOCAL_ORIGIN_REQUIRED", "请在本机 Studio 页面操作。", status_code=403)
    try:
        command = COMMANDS.get(action, Command).model_validate(body)
    except ValidationError as exc:
        raise ServiceError("AGX_INVALID_COMMAND", "输入不符合控制命令格式。", status_code=422) from exc
    try:
        if not client.local_owner(str(ui)):
            raise ServiceError("AGX_LOCAL_OWNER_REQUIRED", "ERCS 未确认本机所有者授权。", status_code=403)
        code, result = client.action(action, str(ui), command.model_dump())
    except (OSError, ValueError) as exc:
        raise ServiceError("AGX_COMMAND_UNCONFIRMED", "未收到 Operator 回执，请查看实机状态后再操作。", status_code=502) from exc
    if code != 200 or result.get("ok") is not True:
        error = result.get("error")
        message = error[:240] if isinstance(error, str) else "ERCS Operator 拒绝了请求。"
        raise ServiceError("AGX_OPERATOR_REJECTED", message, status_code=code if 400 <= code < 500 else 502)
    return {"ok": True, "no_op": result.get("no_op") is True}
