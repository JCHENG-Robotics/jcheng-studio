"""HTTP client for the independent PiPER camera preview service.

The preview service is a small operator-side process that owns the two cameras
and serves MJPEG. It is deliberately separate from the teach/capture service:
no arm, no leader/follower, no recording. This client is read-only and
loopback-only; the Studio never opens a device.

The service is expected to be reached through an SSH tunnel
(``ssh -L 8082:127.0.0.1:8082 ...``), so the loopback rule is deliberate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from .loopback import require_loopback


class CameraPreviewError(RuntimeError):
    """A failed call against the preview service."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "code": "CAMERA_PREVIEW_ERROR",
            "message": str(self),
            "status": self.status,
        }


@dataclass(frozen=True)
class PreviewStream:
    """An upstream MJPEG response to be relayed to the browser."""

    content_type: str
    read: Any
    close: Any


class CameraPreviewClient:
    """Loopback-only, read-only HTTP client for the camera preview service."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout_s: float = 2.0,
    ) -> None:
        self.base_url = require_loopback(base_url, "camera_preview_url")
        self.token = token or None
        self.timeout_s = timeout_s
        self._opener = build_opener(ProxyHandler({}))

    # -- transport ---------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["X-Piper-Token"] = self.token
        return headers

    def _request(self, method: str, path: str) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        request = Request(url, headers=self._headers(), method=method)
        try:
            with self._opener.open(request, timeout=self.timeout_s) as response:
                payload = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except OSError:
                pass
            raise CameraPreviewError(
                f"{method} {path} -> {exc.code}: {detail or exc.reason}",
                status=exc.code,
            ) from exc
        except URLError as exc:
            raise CameraPreviewError(f"{method} {path} unreachable: {exc.reason}") from exc
        except OSError as exc:
            raise CameraPreviewError(f"{method} {path} failed: {exc}") from exc
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise CameraPreviewError(f"{method} {path}: non-JSON response") from exc
        if not isinstance(parsed, dict):
            raise CameraPreviewError(f"{method} {path}: expected a JSON object")
        return parsed

    # -- read --------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        return self._request("GET", "/api/status")

    def stream(self, camera: str) -> PreviewStream:
        """Open an upstream MJPEG stream. The caller must close it."""
        if not camera or "/" in camera or "?" in camera:
            raise CameraPreviewError(f"invalid camera id: {camera!r}")
        query = urlencode({"token": self.token}) if self.token else ""
        url = f"{self.base_url}/api/stream/{camera}"
        if query:
            url = f"{url}?{query}"
        request = Request(url, headers={"Accept": "multipart/x-mixed-replace"})
        try:
            response = self._opener.open(request, timeout=10.0)
        except HTTPError as exc:
            raise CameraPreviewError(
                f"stream {camera} -> {exc.code}: {exc.reason}", status=exc.code
            ) from exc
        except URLError as exc:
            raise CameraPreviewError(f"stream {camera} unreachable: {exc.reason}") from exc
        content_type = response.headers.get(
            "Content-Type", "multipart/x-mixed-replace"
        )
        return PreviewStream(
            content_type=content_type, read=response.read, close=response.close
        )
