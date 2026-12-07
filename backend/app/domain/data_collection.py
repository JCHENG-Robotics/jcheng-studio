"""Read-only data-collection inventory for the operator console.

The inventory lists the teleoperation corpora this ecosystem has collected:
platform identity, scene, task text, episode/frame counts, format, location
and quality status. It is a projection of the learning-side record
(``jcheng-learning/docs/data-collection-inventory.v1.json``); it grants no
motion authority and is not a dataset fact source.

A malformed inventory fails the request rather than returning a guessed list.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

INVENTORY_SCHEMA = "jcheng.data_collection_inventory.v1"
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INVENTORY = PROJECT_ROOT / "configs" / "data-collection" / "inventory.v1.json"


class DataCollectionError(ValueError):
    """Raised when the data-collection inventory is missing or malformed."""


def load_inventory(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_INVENTORY
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataCollectionError(f"missing inventory: {target}") from exc
    except json.JSONDecodeError as exc:
        raise DataCollectionError(f"invalid JSON in {target}: {exc}") from exc

    if not isinstance(payload, dict):
        raise DataCollectionError("inventory root must be an object")
    if payload.get("schema") != INVENTORY_SCHEMA:
        raise DataCollectionError(
            f"unsupported inventory schema: {payload.get('schema')!r}"
        )
    for key in ("summary", "devices", "scenes", "datasets"):
        if key not in payload:
            raise DataCollectionError(f"inventory is missing {key!r}")
    return payload
