"""In-memory PiPER replay preview tokens and consumed-preview ledger.

Preview TTL and consumed entries live in memory; the durable duplicate guard
is the operation store keyed by the preview-token hash. Extracted from
``piper_replay_ops`` so token bookkeeping is independently testable.
"""

from __future__ import annotations

import hashlib
import time
from typing import Any

PREVIEW_TTL_S = 300.0
MAX_PREVIEWS = 64
MAX_CONSUMED_PREVIEWS = 128


def preview_hash(token: str) -> str:
    return "sha256:" + hashlib.sha256(token.encode("utf-8")).hexdigest()


def prune_previews(previews: dict[str, dict[str, Any]]) -> None:
    # TTL uses the monotonic clock so a wall-clock jump (NTP step, manual
    # change) can neither extend nor prematurely expire a preview. The ISO
    # expires_at is display-only. A record without a monotonic expiry is
    # treated as expired, never as immortal.
    monotonic_now = time.monotonic()
    for token, item in list(previews.items()):
        if float(item.get("expires_monotonic", 0.0)) <= monotonic_now:
            previews.pop(token, None)
    if len(previews) > MAX_PREVIEWS:
        ordered = sorted(
            previews.items(), key=lambda pair: pair[1].get("created_at", 0.0)
        )
        for token, _ in ordered[: len(previews) - MAX_PREVIEWS]:
            previews.pop(token, None)


def remember_consumed(
    consumed: dict[str, dict[str, Any]],
    token_hash: str,
    operation_id: str,
    now: float,
) -> None:
    for key, item in list(consumed.items()):
        if float(item.get("expires_at", 0.0)) <= now:
            consumed.pop(key, None)
    consumed[token_hash] = {
        "operation_id": operation_id,
        "expires_at": now + 3600.0,
    }
    if len(consumed) > MAX_CONSUMED_PREVIEWS:
        ordered = sorted(
            consumed.items(), key=lambda pair: pair[1].get("expires_at", 0.0)
        )
        for key, _ in ordered[: len(consumed) - MAX_CONSUMED_PREVIEWS]:
            consumed.pop(key, None)


def remembered_operation(
    consumed: dict[str, dict[str, Any]], token_hash: str
) -> str | None:
    now = time.monotonic()
    item = consumed.get(token_hash)
    if item is None:
        return None
    if float(item.get("expires_at", 0.0)) <= now:
        consumed.pop(token_hash, None)
        return None
    return str(item.get("operation_id") or "") or None
