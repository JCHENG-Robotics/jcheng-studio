"""Authentication boundary for the optional remote Studio deployment.

The default deployment binds loopback with no token. When a shared token is
configured (a non-loopback bind requires it), the browser never stores that
token: ``POST /api/auth/session`` exchanges it once for an opaque, HttpOnly,
SameSite=Strict session cookie. Scripts may keep using the ``X-Armpi-Token``
header. A long-lived token is never accepted in a URL.

This module is deliberately small: an in-memory session table, a login
throttle and one ASGI middleware. It is not a user account system and does
not replace TLS or a protected reverse proxy.
"""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from fastapi import APIRouter, Request

from .origin import Origin, normalize_origin, origin_matches
from fastapi.responses import JSONResponse as FastJSONResponse
from pydantic import BaseModel, Field

COOKIE_NAME = "jcheng_studio_session"
TOKEN_HEADER = "x-armpi-token"
SESSION_TTL_S = 8 * 3600
MAX_SESSIONS = 32
LOGIN_WINDOW_S = 60.0
LOGIN_MAX_FAILURES = 5
PUBLIC_API_PATHS = {
    "/api/health",
    "/api/auth/status",
    "/api/auth/session",
    "/api/auth/logout",
}


def _public(path: str) -> bool:
    return path.rstrip("/") in PUBLIC_API_PATHS


@dataclass
class SessionStore:
    ttl_s: float = SESSION_TTL_S
    _sessions: dict[str, float] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def create(self) -> str:
        now = time.time()
        with self._lock:
            self._prune(now)
            token = secrets.token_urlsafe(32)
            self._sessions[token] = now + self.ttl_s
            if len(self._sessions) > MAX_SESSIONS:
                oldest = min(self._sessions, key=lambda key: self._sessions[key])
                self._sessions.pop(oldest, None)
            return token

    def validate(self, token: str | None) -> bool:
        if not token:
            return False
        now = time.time()
        with self._lock:
            self._prune(now)
            expiry = self._sessions.get(token)
            return expiry is not None and expiry > now

    def revoke(self, token: str | None) -> None:
        if token:
            with self._lock:
                self._sessions.pop(token, None)

    def _prune(self, now: float) -> None:
        for key, expiry in list(self._sessions.items()):
            if expiry <= now:
                self._sessions.pop(key, None)


@dataclass
class LoginThrottle:
    window_s: float = LOGIN_WINDOW_S
    max_failures: int = LOGIN_MAX_FAILURES
    _failures: dict[str, list[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def allowed(self, client: str) -> bool:
        now = time.time()
        with self._lock:
            recent = [
                item for item in self._failures.get(client, []) if now - item < self.window_s
            ]
            if recent:
                self._failures[client] = recent
            else:
                self._failures.pop(client, None)
            return len(recent) < self.max_failures

    def record_failure(self, client: str) -> None:
        with self._lock:
            self._failures.setdefault(client, []).append(time.time())

    def clear(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)


def _headers(scope: Scope) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in scope.get("headers", []):
        result[key.decode("latin-1").lower()] = value.decode("latin-1", "replace")
    return result


def _cookie_token(headers: dict[str, str]) -> str | None:
    raw = headers.get("cookie")
    if not raw:
        return None
    cookies = SimpleCookie()
    try:
        cookies.load(raw)
    except Exception:  # noqa: BLE001 - malformed cookies are unauthenticated
        return None
    morsel = cookies.get(COOKIE_NAME)
    return morsel.value if morsel is not None else None


def _token_matches(supplied: str, expected: str) -> bool:
    """Constant-time comparison over UTF-8 bytes.

    ``hmac.compare_digest`` raises TypeError for non-ASCII ``str`` values; a
    malformed header or login body must remain an ordinary authentication
    failure instead of a 500.
    """
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def auth_method(
    scope: Scope, *, token: str | None, sessions: SessionStore
) -> str | None:
    """Return 'header', 'cookie' or None.

    The two mechanisms have different CSRF properties: a custom header cannot
    be set by a cross-site form, while a cookie is attached automatically.
    The caller must apply the cookie Origin rule only to cookie-authenticated
    requests so a legitimate script using the header is not broken.
    """
    if not token:
        return "none"
    headers = _headers(scope)
    supplied = headers.get(TOKEN_HEADER, "")
    if supplied and _token_matches(supplied, token):
        return "header"
    if sessions.validate(_cookie_token(headers)):
        return "cookie"
    return None


def scope_authenticated(scope: Scope, *, token: str | None, sessions: SessionStore) -> bool:
    return auth_method(scope, token=token, sessions=sessions) is not None


def _origin_allowed(
    scope: Scope, headers: dict[str, str], allowed_origins: tuple[Origin, ...]
) -> bool:
    """Require a syntactically valid same-origin (or explicitly trusted)
    Origin for cookie-authenticated unsafe requests and WebSockets.

    An allowlisted origin is an explicit reverse-proxy trust decision and
    overrides the browser cross-site hint; otherwise ``Sec-Fetch-Site:
    cross-site`` is vetoed and the Origin is compared as a full (scheme, host,
    effective port) tuple against the request. Missing, malformed, path/
    query/fragment/userinfo-bearing and scheme-mismatched Origins are rejected.
    No Origin is not accepted for a cookie credential. Header-authenticated
    requests are exempt because a cross-site page cannot set that header.
    """
    origin = normalize_origin(headers.get("origin"), allow_ws=True)
    if origin is None:
        return False
    if origin in allowed_origins:
        return True
    if headers.get("sec-fetch-site", "").lower() == "cross-site":
        return False
    return origin_matches(
        headers.get("origin"),
        scheme=str(scope.get("scheme", "http")),
        host_header=headers.get("host", ""),
        allow_ws=True,
    )


class AuthMiddleware:
    """Authenticate ``/api`` and protect cookie-authenticated writes from CSRF."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        token: str | None,
        sessions: SessionStore,
        allowed_origins: tuple[str, ...] = (),
    ) -> None:
        self.app = app
        self.token = token
        self.sessions = sessions
        parsed: list[Origin] = []
        for value in allowed_origins:
            origin = normalize_origin(value, allow_ws=False)
            if origin is None:
                raise ValueError(
                    f"invalid allowed origin {value!r}; use scheme://host[:port]"
                )
            parsed.append(origin)
        self.allowed_origins = tuple(dict.fromkeys(parsed))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"} or not self.token:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if not (path == "/api" or path.startswith("/api/")) or _public(path):
            await self.app(scope, receive, send)
            return
        headers = _headers(scope)
        if scope["type"] == "http" and scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        method = auth_method(
            scope, token=self.token, sessions=self.sessions
        )
        if scope["type"] == "http" and scope.get("method") in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            # Only a cookie is attached automatically by the browser. A
            # header-authenticated script is not a CSRF target and keeps
            # working from a foreign or missing Origin. A cookie write needs
            # a valid same-origin (or explicitly trusted proxy) Origin.
            if method == "cookie" and not _origin_allowed(
                scope, headers, self.allowed_origins
            ):
                response = JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "CSRF_REJECTED",
                            "message": "cookie-authenticated write requires a "
                            "same-origin Origin",
                        }
                    },
                )
                await response(scope, receive, send)
                return
        if method is not None:
            if scope["type"] == "websocket" and method == "cookie":
                if not _origin_allowed(scope, headers, self.allowed_origins):
                    await send({"type": "websocket.close", "code": 1008})
                    return
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": "authenticate with /api/auth/session or X-Armpi-Token",
                }
            },
        )
        await response(scope, receive, send)


def _client_ip(scope: Scope, *, trust_proxy: bool = False) -> str:
    if trust_proxy:
        forwarded = _headers(scope).get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


class LoginIn(BaseModel):
    token: str = Field(min_length=1, max_length=4096)


router = APIRouter()


@router.get("/api/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    token = request.app.state.settings.api_token
    sessions: SessionStore = request.app.state.auth_sessions
    authenticated = True
    if token:
        authenticated = scope_authenticated(
            request.scope, token=token, sessions=sessions
        )
    return {
        "required": bool(token),
        "authenticated": authenticated,
        "session_ttl_s": int(sessions.ttl_s),
    }


@router.post("/api/auth/session")
def auth_session(body: LoginIn, request: Request) -> Any:
    token = request.app.state.settings.api_token
    sessions: SessionStore = request.app.state.auth_sessions
    throttle: LoginThrottle = request.app.state.login_throttle
    if not token:
        return {"authenticated": True, "required": False}
    settings = request.app.state.settings
    trust_proxy = bool(getattr(settings, "trust_proxy", False))
    client = _client_ip(request.scope, trust_proxy=trust_proxy)
    if not throttle.allowed(client):
        return FastJSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "AUTH_THROTTLED",
                    "message": "too many failed login attempts; wait and retry",
                }
            },
        )
    if not _token_matches(body.token, token):
        throttle.record_failure(client)
        return FastJSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": "invalid token",
                }
            },
        )
    throttle.clear(client)
    value = sessions.create()
    forwarded = (
        (request.headers.get("x-forwarded-proto") or "").lower() if trust_proxy else ""
    )
    secure = request.url.scheme == "https" or forwarded == "https"
    response = FastJSONResponse(
        {"authenticated": True, "required": True, "expires_in_s": int(sessions.ttl_s)}
    )
    response.set_cookie(
        COOKIE_NAME,
        value,
        max_age=int(sessions.ttl_s),
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )
    return response


@router.post("/api/auth/logout")
def auth_logout(request: Request) -> Any:
    sessions: SessionStore = request.app.state.auth_sessions
    sessions.revoke(request.cookies.get(COOKIE_NAME))
    response = FastJSONResponse({"authenticated": False})
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


def auth_routes(app: Any) -> None:
    app.include_router(router)
