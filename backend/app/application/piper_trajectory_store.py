"""Studio-local trajectory file store (outside git).

Extracted from ``piper_replay_ops``. The store validates each JSON document
with the pure rules in ``piper_trajectory`` and publishes imports with O_EXCL
so two concurrent imports of the same id cannot overwrite each other.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import ServiceError
from .piper_trajectory import (
    TrajectoryDocumentError,
    _TRAJECTORY_ID_RE,
    _summary,
    _validate_document,
)

MAX_TRAJECTORY_DOCUMENT_BYTES = 1_048_576


class TrajectoryStore:
    def __init__(self, directory: Path) -> None:
        self._configured = directory

    def directory(self) -> Path:
        directory = Path(self._configured).expanduser()
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def read_document(self, trajectory_id: str) -> dict[str, Any]:
        if not _TRAJECTORY_ID_RE.match(trajectory_id):
            raise ServiceError(
                "REPLAY_INVALID", "invalid trajectory id", status_code=400
            )
        path = self.directory() / f"{trajectory_id}.json"
        if not path.is_file():
            raise ServiceError(
                "REPLAY_NOT_FOUND",
                f"trajectory {trajectory_id!r} is not in the Studio store",
                status_code=404,
            )
        try:
            if path.stat().st_size > MAX_TRAJECTORY_DOCUMENT_BYTES:
                raise TrajectoryDocumentError(
                    f"trajectory document exceeds {MAX_TRAJECTORY_DOCUMENT_BYTES} bytes"
                )
            document = json.loads(path.read_text(encoding="utf-8"))
            return _validate_document(document, expected_id=trajectory_id)
        except (OSError, json.JSONDecodeError, TrajectoryDocumentError) as exc:
            raise ServiceError(
                "REPLAY_INVALID_STORE",
                f"{path.name}: {exc}",
                status_code=409,
            ) from exc

    def listing(self) -> dict[str, Any]:
        directory = self.directory()
        items: list[dict[str, Any]] = []
        for path in sorted(
            directory.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True
        ):
            try:
                document = _validate_document(
                    json.loads(path.read_text(encoding="utf-8")),
                    expected_id=path.stem,
                )
                items.append(_summary(document))
            except (OSError, json.JSONDecodeError, TrajectoryDocumentError) as exc:
                items.append({"id": path.stem, "valid": False, "error": str(exc)})
        return {
            "directory": str(directory),
            "count": len(items),
            "items": items,
        }

    def import_document(self, document: Any) -> dict[str, Any]:
        try:
            normalized = _validate_document(document)
        except TrajectoryDocumentError as exc:
            raise ServiceError("REPLAY_INVALID", str(exc), status_code=400) from exc
        payload = {
            "schema_version": 1,
            "id": normalized["id"],
            "name": normalized["name"],
            "joint_names": normalized["joint_names"],
            "unit": "rad",
            "points": normalized["points"],
            "source": normalized["source"],
            "created_at": normalized["provenance"]["created_at"]
            or datetime.now(timezone.utc).isoformat(),
            "operator": normalized["provenance"]["operator"],
            "source_sha256": normalized["provenance"]["source_sha256"],
        }
        data = (
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
        path = self.directory() / f"{normalized['id']}.json"
        if len(data) > MAX_TRAJECTORY_DOCUMENT_BYTES:
            raise ServiceError(
                "REPLAY_INVALID",
                "trajectory document is too large",
                status_code=413,
            )
        # Atomic uniqueness: two concurrent imports of the same id cannot
        # overwrite each other. O_EXCL is the authority, not a prior is_file().
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as exc:
            raise ServiceError(
                "REPLAY_EXISTS",
                f"trajectory {normalized['id']!r} already exists; use a new id",
                status_code=409,
            ) from exc
        except OSError as exc:
            raise ServiceError(
                "REPLAY_STORE_WRITE_FAILED",
                f"could not create the trajectory file: {exc}",
                status_code=503,
            ) from exc
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            # Do not leave a partial trajectory behind under the claimed id.
            try:
                path.unlink()
            except OSError:
                pass
            raise ServiceError(
                "REPLAY_STORE_WRITE_FAILED",
                f"could not write the trajectory file: {exc}",
                status_code=503,
            ) from exc
        return _summary(_validate_document(payload, expected_id=normalized["id"]))
