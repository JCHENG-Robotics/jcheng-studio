"""Validation of Studio motion commands against the published interfaces schema.

The Studio pins `jcheng-interfaces` v0.9.0. A command that does not validate
against that exact published schema is refused before any gateway call; the
Studio does not invent missing fields (for example zero velocities) and does
not silently accept an extra non-contract field.

The schema file is a read-only vendored copy of
`schemas/messages.v1.schema.json` at tag `v0.9.0` (commit `0dc7f73`). Its
SHA-256 is checked on every load, so an accidental edit cannot widen the gate.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "messages.v1.schema.json"
SCHEMA_SHA256 = "sha256:1f222557aefda83756de5fa96433f8f48846bac954d16812757b1d1d2529125b"
SCHEMA_SOURCE = {
    "repository": "JCHENG-Robotics/jcheng-interfaces",
    "tag": "v0.9.0",
    "commit": "0dc7f730924fd0a92d8033868240e20337dced95",
    "path": "schemas/messages.v1.schema.json",
}


class ContractSchemaError(RuntimeError):
    """The vendored schema is missing or does not match its pinned hash."""


@lru_cache(maxsize=1)
def load_messages_schema() -> dict[str, Any]:
    try:
        raw = SCHEMA_PATH.read_bytes()
    except OSError as exc:
        raise ContractSchemaError(f"the pinned contract schema is missing: {exc}") from exc
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    if digest != SCHEMA_SHA256:
        raise ContractSchemaError(
            "the vendored contract schema does not match its pinned SHA-256"
        )
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("$defs"), dict):
        raise ContractSchemaError("the contract schema has no $defs")
    return payload


@lru_cache(maxsize=1)
def motion_command_schema() -> dict[str, Any]:
    root = load_messages_schema()
    # The published schema defines refs as `#/$defs/...`; wrapping the target
    # definition with the same $defs keeps those refs resolvable without a
    # network resolver or a hand-written subset.
    return {"$ref": "#/$defs/MotionCommand", "$defs": root["$defs"]}


def validate_motion_command(command: Any) -> list[str]:
    """Return contract violations; an empty list means schema-valid."""
    validator = Draft202012Validator(motion_command_schema())
    errors = sorted(
        validator.iter_errors(command),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    result: list[str] = []
    for error in errors[:20]:
        path = "/".join(str(part) for part in error.absolute_path) or "<root>"
        result.append(f"{path}: {error.message}")
    return result
