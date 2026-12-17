"""HTTP client for the operator-side PiPER capture service.

The capture service (``piper_web.py`` on the Orin) owns the cameras, the
leader/follower buses and the LeRobot dataset. The Studio is an L4 console: it
never opens a device and never joins DDS. This client is the only transport —
HTTP on loopback with an explicit port and a shared token.

The service is expected to be reached through an SSH tunnel
(``ssh -L 8080:127.0.0.1:8080 ...``), so the loopback rule below is deliberate.

Endpoints (capture service v1):

- ``GET  /api/status``            connection, mode, dataset summary, conversion
- ``GET  /api/tasks``             preset task labels
- ``GET  /api/episodes``          per-episode metadata and edit state
- ``PATCH /api/episodes/{i}``     edit task label / note / excluded flag
- ``DELETE /api/episodes/{i}``    mark an episode deleted for the training export
- ``POST /api/convert``           build the training dataset from the edits
- ``POST /api/episode/start|stop``, ``POST /api/teleop/start|stop``
- ``POST /api/preview|pause|quit``  preview encoding, pause following, graceful close
- ``GET  /api/stream/{cam}``      MJPEG preview (proxied by the Studio)
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from .loopback import require_loopback


def episode_revision(episode: dict[str, Any]) -> str:
    """Stable optimistic-concurrency token for one upstream episode row.

    The capture API v1 has no dedicated revision field; prefer an upstream
    ``episode_id``/``saved_at`` when present and include the observable fields
    so a renumbered or edited list never matches the previous selection.
    """
    identity = {
        "episode_id": episode.get("episode_id"),
        "saved_at": episode.get("saved_at"),
        "index": episode.get("index"),
        "task": episode.get("task"),
        "frames": episode.get("frames"),
        "duration_s": episode.get("duration_s"),
        "excluded": bool(episode.get("excluded")) if "excluded" in episode else None,
        "note": episode.get("note"),
    }
    canonical = json.dumps(
        identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class CaptureWebError(RuntimeError):
    """A failed call against the capture service."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status

    def to_public_dict(self) -> dict[str, Any]:
        return {"code": "CAPTURE_WEB_ERROR", "message": str(self), "status": self.status}


@dataclass(frozen=True)
class CaptureStream:
    """An upstream MJPEG response to be relayed to the browser."""

    content_type: str
    read: Any
    close: Any


class CaptureWebClient:
    """Loopback-only, read/write HTTP client for the capture service."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout_s: float = 2.0,
    ) -> None:
        self.base_url = require_loopback(base_url, "capture_url")
        self.token = token or None
        self.timeout_s = timeout_s
        self._opener = build_opener(ProxyHandler({}))

    # -- transport ---------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["X-Piper-Token"] = self.token
        return headers

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
        revision: str | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None
        headers = self._headers()
        if revision:
            headers["If-Match"] = revision
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=timeout_s or self.timeout_s) as response:
                payload = response.read().decode("utf-8")
                status = response.status
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except OSError:
                pass
            raise CaptureWebError(
                f"{method} {path} -> {exc.code}: {detail or exc.reason}", status=exc.code
            ) from exc
        except URLError as exc:
            raise CaptureWebError(f"{method} {path} unreachable: {exc.reason}") from exc
        except OSError as exc:
            raise CaptureWebError(f"{method} {path} failed: {exc}") from exc
        if not payload:
            return {"ok": status < 400}
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise CaptureWebError(f"{method} {path}: non-JSON response") from exc
        if not isinstance(parsed, dict):
            raise CaptureWebError(f"{method} {path}: expected a JSON object")
        return parsed

    # -- read --------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        payload = self._request("GET", "/api/status")
        if isinstance(payload.get("connected"), bool) and isinstance(payload.get("mode"), str):
            payload.setdefault("ok", True)
        episodes = payload.get("episodes")
        if isinstance(episodes, list):
            payload.setdefault("episode_count", len(episodes))
        return payload

    def tasks(self) -> dict[str, Any]:
        return self._request("GET", "/api/tasks")

    def episodes(self, *, allow_legacy_status: bool = False) -> dict[str, Any]:
        try:
            payload = self._request("GET", "/api/episodes")
            episodes = payload.get("episodes")
            if isinstance(episodes, list):
                for item in episodes:
                    if isinstance(item, dict):
                        item["revision"] = episode_revision(item)
            return payload
        except CaptureWebError as exc:
            if not allow_legacy_status or exc.status != 404:
                raise
        # Older Orin builds expose recordings inline and have no edit/convert API.
        status = self.status()
        rows = status.get("episodes")
        if status.get("ok") is not True or not isinstance(rows, list):
            raise CaptureWebError("legacy capture status has no episode list")
        episodes = [
            {
                "index": row["index"],
                "task": row["task"],
                "frames": row["frames"],
                "duration_s": row.get("seconds"),
            }
            for row in rows
            if isinstance(row, dict) and {"index", "task", "frames"} <= row.keys()
        ]
        for item in episodes:
            item["revision"] = episode_revision(item)
        return {
            "ok": True,
            "editable": False,
            "episodes": episodes,
        }

    def probe(self) -> dict[str, Any]:
        """A shallow reachability/identity probe for the settings page."""
        status = self.status()
        return {
            "configured": True,
            "reachable": True,
            "connected": bool(status.get("connected")),
            "mode": status.get("mode"),
            "dataset": status.get("dataset"),
        }

    # -- episode edits -----------------------------------------------------
    def patch_episode(
        self,
        index: int,
        *,
        task: str | None = None,
        note: str | None = None,
        excluded: bool | None = None,
        revision: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if task is not None:
            body["task"] = task
        if note is not None:
            body["note"] = note
        if excluded is not None:
            body["excluded"] = excluded
        if not body:
            raise CaptureWebError("patch_episode: nothing to change")
        return self._request("PATCH", f"/api/episodes/{int(index)}", body, revision=revision)

    def delete_episode(self, index: int, *, revision: str | None = None) -> dict[str, Any]:
        return self._request("DELETE", f"/api/episodes/{int(index)}", revision=revision)

    def undelete_episode(self, index: int) -> dict[str, Any]:
        return self.patch_episode(index, excluded=False)

    # -- capture control ---------------------------------------------------
    def episode_start(self, task: str, *, dataset_kind: str | None = None) -> dict[str, Any]:
        body = {"task": task}
        if dataset_kind is not None:
            body["dataset_kind"] = dataset_kind
        return self._request("POST", "/api/episode/start", body)

    def connect(self) -> dict[str, Any]:
        return self._request("POST", "/api/connect", {})

    def disconnect(self) -> dict[str, Any]:
        return self._request("POST", "/api/disconnect", {})

    def episode_stop(self, *, save: bool = True) -> dict[str, Any]:
        return self._request("POST", "/api/episode/stop", {"save": bool(save)})

    def teleop_start(self) -> dict[str, Any]:
        return self._request("POST", "/api/teleop/start", {})

    def teleop_stop(self) -> dict[str, Any]:
        return self._request("POST", "/api/teleop/stop", {})

    def set_preview(self, *, enabled: bool) -> dict[str, Any]:
        return self._request("POST", "/api/preview", {"enabled": enabled})

    def pause(self) -> dict[str, Any]:
        return self._request("POST", "/api/pause", {})

    def quit(self) -> dict[str, Any]:
        # The upstream quit can implicitly save an active recording. Require its
        # explicit disposition first and avoid queueing quit during conversion.
        status = self.status()
        conversion = status.get("conversion") or {}
        progress = status.get("progress") or {}
        if (
            status.get("ok") is not True
            or status.get("mode") not in {"idle", "disconnected", "converted"}
            or not isinstance(conversion, dict)
            or not isinstance(progress, dict)
            or status.get("recording") is True
            or conversion.get("state") == "running"
            or (progress.get("active") is True and progress.get("phase") != "完成")
        ):
            raise CaptureWebError(
                "stop recording or teaching and wait for finalization before quitting",
                status=409,
            )
        return self._request("POST", "/api/quit", {})

    def convert(self) -> dict[str, Any]:
        """Ask the capture service to build the training dataset.

        The service runs the conversion in its worker and reports progress in
        ``/api/status``; the call itself returns quickly.
        """
        return self._request("POST", "/api/convert", {}, timeout_s=max(self.timeout_s, 10.0))

    # -- preview -----------------------------------------------------------
    def stream(self, camera: str) -> CaptureStream:
        """Open an upstream MJPEG stream. The caller must close it."""
        if not camera or "/" in camera or "?" in camera:
            raise CaptureWebError(f"invalid camera id: {camera!r}")
        query = urlencode({"token": self.token}) if self.token else ""
        url = f"{self.base_url}/api/stream/{camera}"
        if query:
            url = f"{url}?{query}"
        request = Request(url, headers={"Accept": "multipart/x-mixed-replace"})
        try:
            response = self._opener.open(request, timeout=10.0)
        except HTTPError as exc:
            raise CaptureWebError(
                f"stream {camera} -> {exc.code}: {exc.reason}", status=exc.code
            ) from exc
        except URLError as exc:
            raise CaptureWebError(f"stream {camera} unreachable: {exc.reason}") from exc
        content_type = response.headers.get("Content-Type", "multipart/x-mixed-replace")
        return CaptureStream(content_type=content_type, read=response.read1, close=response.close)
