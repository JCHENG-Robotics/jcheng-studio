"""Strict Origin parsing and same-origin comparison.

An Origin is a serialized tuple of scheme, host and port. It must not carry a
path, query, fragment or userinfo; it must not be a wildcard. The comparison
normalizes HTTP/WS schemes and default ports, so ``http://host:80``,
``http://host`` and a WebSocket request on ``ws://host`` are the same origin,
while ``https://host`` and ``http://host`` are not.

The allowlist is an explicit reverse-proxy trust decision; it is never a
wildcard and never weakens the same-origin check for a non-allowlisted origin.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

DEFAULT_PORTS = {"http": 80, "https": 443, "ws": 80, "wss": 443}
NORMALIZED_SCHEME = {"ws": "http", "wss": "https"}
HTTP_SCHEMES = {"http", "https"}
WS_SCHEMES = {"ws", "wss"}


@dataclass(frozen=True, order=True)
class Origin:
    scheme: str
    host: str
    port: int


def normalize_origin(value: str | None, *, allow_ws: bool = True) -> Origin | None:
    """Return a canonical Origin or None for any malformed value."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or "," in text or " " in text or "\t" in text:
        return None
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    allowed = HTTP_SCHEMES | (WS_SCHEMES if allow_ws else set())
    if scheme not in allowed:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    # Origin has no path at all (not even "/"), no query and no fragment.
    if parsed.path or parsed.query or parsed.fragment:
        return None
    host = parsed.hostname
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = DEFAULT_PORTS[scheme]
    if not 1 <= port <= 65535:
        return None
    return Origin(NORMALIZED_SCHEME.get(scheme, scheme), host.lower(), port)


def request_origin(scheme: str, host_header: str) -> Origin | None:
    """Normalize the request's scheme + Host header, rejecting a bad Host."""
    if not host_header or "," in host_header:
        return None
    try:
        parsed = urlsplit(f"//{host_header.strip()}")
    except ValueError:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        return None
    host = parsed.hostname
    if not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    request_scheme = scheme.lower()
    if request_scheme not in DEFAULT_PORTS:
        return None
    if port is None:
        port = DEFAULT_PORTS[request_scheme]
    if not 1 <= port <= 65535:
        return None
    return Origin(NORMALIZED_SCHEME.get(request_scheme, request_scheme), host.lower(), port)


def canonical_origin(origin: Origin) -> str:
    """Render an Origin as an allowlist entry, omitting a default port."""
    host = f"[{origin.host}]" if ":" in origin.host else origin.host
    if origin.port == DEFAULT_PORTS[origin.scheme]:
        return f"{origin.scheme}://{host}"
    return f"{origin.scheme}://{host}:{origin.port}"


def origin_matches(
    value: str | None,
    *,
    scheme: str,
    host_header: str,
    allow_ws: bool = True,
) -> bool:
    candidate = normalize_origin(value, allow_ws=allow_ws)
    request = request_origin(scheme, host_header)
    return candidate is not None and request is not None and candidate == request
