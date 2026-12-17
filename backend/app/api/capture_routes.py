"""PiPER capture relay routes (operator-side HTTP service)."""

from __future__ import annotations

import hmac
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StrictBool

from ..adapters.capture_targets import TARGETS
from ..adapters.capture_web import (
    CaptureWebClient,
    CaptureWebError,
    episode_revision,
)
from ..errors import ServiceError
from .deps import _service

capture_router = APIRouter(prefix="/capture")


class CaptureEpisodePatchIn(BaseModel):
    """Edit one recorded episode. Only the listed fields change."""

    task: str | None = Field(default=None, min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=500)
    excluded: bool | None = None


class CaptureEpisodeStartIn(BaseModel):
    task: str = Field(min_length=1, max_length=200)
    dataset_kind: Literal["observation", "dual"] | None = None


class CaptureEpisodeStopIn(BaseModel):
    save: bool = True


class CapturePreviewIn(BaseModel):
    enabled: StrictBool


def _capture_client(request: Request) -> CaptureWebClient:
    target = request.query_params.get("target")
    if target is not None and target not in TARGETS:
        raise ServiceError("CAPTURE_TARGET_UNKNOWN", "采集主机不存在。", status_code=404)
    client = (request.app.state.capture_targets.get(target)
              if target is not None else getattr(request.app.state, "capture", None))
    if target is not None and client is None:
        raise ServiceError("CAPTURE_TARGET_UNCONFIGURED", "这台主机还没有接入采集服务。", status_code=503)
    if client is None:
        raise ServiceError(
            "CAPTURE_NOT_CONFIGURED",
            "capture service is not configured (set JCHENG_CAPTURE_URL)",
            status_code=503,
        )
    return client


def _episode_revision(request: Request) -> str:
    value = (request.headers.get("if-match") or "").strip()
    if value.startswith("W/"):
        value = value[2:].strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        value = value[1:-1]
    if not value:
        raise ServiceError(
            "CAPTURE_EPISODE_REVISION_REQUIRED",
            "If-Match with the current episode revision is required; refresh the list",
            status_code=428,
        )
    return value


def _verify_episode(client: CaptureWebClient, index: int, expected: str) -> dict[str, Any]:
    """Check the selected episode still has the revision the operator saw."""
    payload = _capture_call(client.episodes)
    episodes = payload.get("episodes") if isinstance(payload, dict) else None
    row = next(
        (item for item in episodes or [] if isinstance(item, dict) and item.get("index") == index),
        None,
    )
    if row is None:
        raise ServiceError(
            "CAPTURE_EPISODE_NOT_FOUND",
            f"episode {index} is no longer in the capture list",
            status_code=404,
        )
    current = episode_revision(row)
    if not hmac.compare_digest(current, expected):
        raise ServiceError(
            "CAPTURE_EPISODE_CHANGED",
            "the capture episode list changed; refresh and select the episode again",
            status_code=409,
            details={"index": index},
        )
    return row


def _capture_call(call: Any) -> dict[str, Any]:
    """Translate an upstream failure into a Studio error without leaking it."""
    try:
        return call()
    except CaptureWebError as exc:
        status = exc.status or 502
        if 400 <= status < 500:
            # Preserve conflict/validation statuses that operators must
            # distinguish; upstream 401/403 (capture token, not Studio auth)
            # and legacy 404s stay a plain 400 with upstream_status in details.
            mapped = status if status in {409, 422} else 400
        else:
            mapped = 502
        raise ServiceError(
            "CAPTURE_WEB_ERROR",
            str(exc),
            status_code=mapped,
            details={"upstream_status": exc.status},
        ) from exc


@capture_router.get("/targets")
def capture_targets(request: Request) -> dict[str, Any]:
    return {"targets": [
        {"id": target, "label": label, "configured": target in request.app.state.capture_targets}
        for target, label in TARGETS.items()
    ]}


@capture_router.get("/status")
def capture_status(request: Request) -> dict[str, Any]:
    """Connection, dataset summary and conversion progress from the service."""
    return _capture_call(_capture_client(request).status)


@capture_router.get("/tasks")
def capture_tasks(request: Request) -> dict[str, Any]:
    return _capture_call(_capture_client(request).tasks)


@capture_router.get("/episodes")
def capture_episodes(request: Request, allow_legacy_status: bool = False) -> dict[str, Any]:
    return _capture_call(
        lambda: _capture_client(request).episodes(allow_legacy_status=allow_legacy_status)
    )


@capture_router.patch("/episodes/{index}")
def capture_episode_patch(
    index: int, body: CaptureEpisodePatchIn, request: Request
) -> dict[str, Any]:
    """Edit the task label, note or exclusion flag of one episode."""
    client = _capture_client(request)
    expected = _episode_revision(request)
    _verify_episode(client, index, expected)
    return _capture_call(
        lambda: client.patch_episode(
            index,
            task=body.task,
            note=body.note,
            excluded=body.excluded,
            revision=request.headers.get("if-match"),
        )
    )


@capture_router.delete("/episodes/{index}")
def capture_episode_delete(index: int, request: Request) -> dict[str, Any]:
    """Mark one episode deleted (excluded from the next training export)."""
    client = _capture_client(request)
    expected = _episode_revision(request)
    _verify_episode(client, index, expected)
    return _capture_call(
        lambda: client.delete_episode(index, revision=request.headers.get("if-match"))
    )


@capture_router.post("/episode/start")
def capture_episode_start(body: CaptureEpisodeStartIn, request: Request) -> dict[str, Any]:
    client = _capture_client(request)
    if body.dataset_kind is not None and request.query_params.get("target") != "titan-agx":
        raise ServiceError(
            "CAPTURE_DATASET_KIND",
            "Dataset kind is only configurable for Titan AGX",
            status_code=422,
        )
    options = {"dataset_kind": body.dataset_kind} if body.dataset_kind is not None else {}
    return _capture_call(lambda: client.episode_start(body.task, **options))


@capture_router.post("/connect")
def capture_connect(request: Request) -> dict[str, Any]:
    """Ask the operator service to connect the leader/follower and cameras."""
    return _capture_call(lambda: _capture_client(request).connect())


@capture_router.post("/disconnect")
def capture_disconnect(request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).disconnect())


@capture_router.post("/episode/stop")
def capture_episode_stop(body: CaptureEpisodeStopIn, request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).episode_stop(save=body.save))


@capture_router.post("/teleop/start")
def capture_teleop_start(request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).teleop_start())


@capture_router.post("/teleop/stop")
def capture_teleop_stop(request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).teleop_stop())


@capture_router.post("/preview")
def capture_preview(body: CapturePreviewIn, request: Request) -> dict[str, Any]:
    return _capture_call(lambda: _capture_client(request).set_preview(enabled=body.enabled))


@capture_router.post("/pause")
def capture_pause(request: Request) -> dict[str, Any]:
    return _capture_call(_capture_client(request).pause)


@capture_router.post("/quit")
def capture_quit(request: Request) -> dict[str, Any]:
    return _capture_call(_capture_client(request).quit)


@capture_router.post("/convert")
def capture_convert(request: Request) -> dict[str, Any]:
    """Build the training dataset from the current episode edits."""
    return _capture_call(lambda: _capture_client(request).convert())


@capture_router.get("/stream/{camera}")
def capture_stream(camera: str, request: Request) -> StreamingResponse:
    """Relay one upstream MJPEG preview to the browser."""
    client = _capture_client(request)
    try:
        stream = client.stream(camera)
    except CaptureWebError as exc:
        raise ServiceError(
            "CAPTURE_WEB_ERROR",
            str(exc),
            status_code=502,
            details={"upstream_status": exc.status},
        ) from exc

    def relay():
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            stream.close()

    return StreamingResponse(relay(), media_type=stream.content_type)
