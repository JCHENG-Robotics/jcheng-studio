"""Account admission for the lab listener, after host, subnet and origin checks."""
import asyncio
from contextlib import closing
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
import json
import re
import secrets
import sqlite3
import time

from starlette.responses import JSONResponse, Response

from app.auth import LoginThrottle
from app.dataset_review import delivery
from app.dataset_review.http import COOKIE as REVIEW_COOKIE
from app.dataset_review.lan_bridge import API, PREFIX, static_entry
from app.dataset_review.workflow import token_hash
from .supervision import Supervision
from . import intake
from app.dataset_review.workflow import WorkflowError

COOKIE = "studio_lan_session"
TTL = 8 * 3600
ROLES = {"manager", "collector", "reviewer"}
SHELL = {"/", "/data-review", "/data-review/ckw", "/capture-workbench", "/_studio-lan/browser.js"}
AUTH = {"/api/auth/session": "login", "/api/auth/logout": "logout",
        API + "login": "login", API + "logout": "logout"}
NO_STORE = {"Cache-Control": "no-store"}
# Keep existing same-origin stop requests reachable even if a session expires.
STOP = {"/api/motion/stop", "/api/teleop/stop", "/api/capture/teleop/stop", "/api/capture/pause"}


@dataclass(frozen=True)
class Session:
    key: str
    actor: dict
    deadline: float


def cookie(headers):
    try:
        jar = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1"))
        return jar[COOKIE].value if COOKIE in jar else ""
    except CookieError:
        return ""


def allowed(role, path, method):
    if role == "manager":
        return True
    if role == "reviewer":
        return path.startswith(API)
    if role == "collector":
        return (path == "/_studio-lan/intake" or path.startswith(("/api/capture/", "/api/ckw-review/"))
                or method in ("GET", "HEAD") and (
                    path in ("/api/consoles", "/api/devices", "/_studio-lan/capture-batches") or
                    path.startswith(("/_studio-lan/thor-datasets/", "/episode-media/"))))
    return False


def actor_for(database, key):
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", key):
        return None
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        row = db.execute("SELECT name,role FROM reviewer WHERE token=? AND enabled=1", (token_hash(key),)).fetchone()
    if row and row[1] in ROLES:
        return {"name": row[0], "role": row[1]}
    return None


async def read_body(receive):
    body = bytearray()
    while True:
        msg = await receive()
        if msg["type"] != "http.request":
            return {}
        body.extend(msg.get("body", b""))
        if len(body) > 2048:
            return {}
        if not msg.get("more_body"):
            break
    try:
        value = json.loads(body)
        return value if isinstance(value, dict) else {}
    except (ValueError, RecursionError):
        return {}


async def deny(scope, receive, send, status, message):
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008})
        return
    error = message if scope["path"].startswith(PREFIX) else {"code": "STUDIO_ACCOUNT", "message": message}
    await JSONResponse({"error": error, "detail": message}, status, headers=NO_STORE)(scope, receive, send)


class Accounts:
    def __init__(self, database):
        self.database = database
        self.sessions = {}
        self.throttle = LoginThrottle()
        self.clients = {}
        self.supervision = Supervision()

    async def current(self, sid):
        session = self.sessions.get(sid)
        if not session:
            return None
        if session.deadline > time.monotonic():
            actor = await asyncio.to_thread(actor_for, self.database, session.key)
            if actor == session.actor and self.sessions.get(sid) is session:
                return session
        self.sessions.pop(sid, None)
        return None

    async def exchange(self, scope, receive, send, sid):
        path = scope["path"]
        login = AUTH[path] == "login"
        response = Response(status_code=204, headers=NO_STORE) if path.startswith(PREFIX) else JSONResponse(
            {"authenticated": login, "required": True}, headers=NO_STORE)
        if login:
            peer = scope["client"][0]
            if not self.throttle.allowed(peer):
                return await deny(scope, receive, send, 429, "尝试次数过多，请稍后再试。")
            data = await read_body(receive)
            key = data.get("key" if path.startswith(PREFIX) else "token")
            actor = await asyncio.to_thread(actor_for, self.database, key)
            if not actor:
                self.throttle.record_failure(peer)
                return await deny(scope, receive, send, 401, "访问密钥无效或账号已停用。")
            self.throttle.clear(peer)
            self.sessions.pop(sid, None)
            now = time.monotonic()
            self.sessions = {k: v for k, v in self.sessions.items() if v.deadline > now}
            if len(self.sessions) >= 256:
                return await deny(scope, receive, send, 503, "当前登录会话过多，请稍后重试。")
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = Session(key, actor, now + TTL)
            response.set_cookie(COOKIE, sid, max_age=TTL, httponly=True, samesite="strict",
                                secure=scope.get("scheme") == "https", path="/")
        else:
            self.sessions.pop(sid, None)
            response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
        response.delete_cookie(REVIEW_COOKIE, path=PREFIX, httponly=True, samesite="strict")
        await response(scope, receive, send)

    async def admit(self, scope, receive, send, downstream):
        path = scope["path"]
        method = scope.get("method", "WS")
        headers = dict(scope["headers"])
        sid = cookie(headers)
        if method in ("GET", "HEAD") and (path in SHELL or path in {"/api/health", "/favicon.ico"}
                or static_entry(path) or re.fullmatch(r"/assets/[\w.-]+", path)):
            return await downstream(scope, receive, send)
        if method not in ("GET", "HEAD", "WS") and headers.get(b"origin") != b"http://" + headers[b"host"]:
            return await deny(scope, receive, send, 403, "请从 Studio 页面提交。")
        if method == "POST" and (path in STOP or re.fullmatch(r"/api/devices/[^/]+/stop", path)):
            return await downstream(scope, receive, send)
        try:
            if path in AUTH:
                if method != "POST":
                    return await deny(scope, receive, send, 405, "请求方式不支持。")
                return await self.exchange(scope, receive, send, sid)
            session = await self.current(sid)
        except sqlite3.Error:
            return await deny(scope, receive, send, 503, "账号库暂时不可用。")
        if method == "GET" and path == "/api/auth/status":
            return await JSONResponse({"required": True, "authenticated": bool(session), "session_ttl_s": TTL,
                                       "unified": True, "actor": session.actor if session else None},
                                      headers=NO_STORE)(scope, receive, send)
        if not session:
            return await deny(scope, receive, send, 401, "请登录 Studio。")
        if not allowed(session.actor["role"], path, method):
            return await deny(scope, receive, send, 403, "当前账号没有此操作权限。")
        if path == "/_studio-lan/intake":
            if method not in ("GET", "POST"):
                return await deny(scope, receive, send, 405, "请求方式不支持。")
            body = await read_body(receive) if method == "POST" else None
            try:
                result = await asyncio.to_thread(intake.handle, self.database, self.clients, session.actor,
                                                 session.key, body)
                return await JSONResponse(result, headers=NO_STORE)(scope, receive, send)
            except WorkflowError as exc:
                return await deny(scope, receive, send, exc.status, str(exc))
            except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError):
                return await deny(scope, receive, send, 503, "无法核对登记信息，请刷新后重试。")
        if path == "/_studio-lan/delivery":
            if method != "GET":
                return await deny(scope, receive, send, 405, "请求方式不支持。")
            try:
                report = await asyncio.to_thread(delivery.report, self.database)
                return await JSONResponse(report, headers=NO_STORE)(scope, receive, send)
            except (sqlite3.Error, OSError, ValueError, KeyError):
                return await deny(scope, receive, send, 503, "无法读取交付记录，请检查归档服务。")
        if path == "/_studio-lan/services":
            body = await read_body(receive) if method == "POST" else {}
            response = await self.supervision.handle(method, body, session.actor)
            return await response(scope, receive, send)
        # A client-supplied legacy cookie never selects the upstream identity.
        passed = [(k, v) for k, v in scope["headers"] if k != b"cookie"]
        if path.startswith(API):
            passed.append((b"cookie", f"{REVIEW_COOKIE}={session.key}".encode("ascii")))
        scoped = dict(scope, headers=passed, studio_role=session.actor["role"])
        if method == "WS" or (method == "GET" and "/stream" in path):
            return await self.stream(scoped, receive, send, downstream, sid)
        return await downstream(scoped, receive, send)

    async def stream(self, scope, receive, send, downstream, sid):
        task = asyncio.create_task(downstream(scope, receive, send))
        try:
            while not (await asyncio.wait({task}, timeout=5))[0]:
                try:
                    if await self.current(sid):
                        continue
                except sqlite3.Error:
                    pass
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                return
            await task
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
