"""HTTP adapter for the Studio catalog workbench's loopback server."""

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, urlsplit

from .workflow import Workflow, WorkflowError
from . import archive_store


COOKIE = "studio_qc_access"
API = "/api/shared-qc/"


def login_key(presented, *, bridge):
    if not isinstance(presented, str):
        return ""
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", presented):
        return presented
    alias_file = os.environ.get("STUDIO_QC_LAN_ACCESS_ALIAS_FILE")
    if not bridge or not alias_file:
        return ""
    try:
        config = json.loads(Path(alias_file).read_text(encoding="utf-8"))
        alias, key = config["alias"], config["access_key"]
        if (isinstance(alias, str) and alias.strip() and isinstance(key, str)
                and re.fullmatch(r"[A-Za-z0-9_-]{43}", key)
                and hmac.compare_digest(presented.encode(), alias.encode())):
            return key
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return ""


def credential(handler):
    try:
        cookie = SimpleCookie(handler.headers.get("Cookie", ""))
        key = cookie[COOKIE].value if COOKIE in cookie else ""
    except CookieError:
        key = ""
    return key if re.fullmatch(r"[A-Za-z0-9_-]{43}", key) else ""


def send_video(handler, path):
    size = path.stat().st_size
    start, end = 0, size - 1
    span = handler.headers.get("Range")
    if span:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", span)
        if match and (match[1] or match[2]):
            if match[1]:
                start = int(match[1])
                if match[2]:
                    end = min(end, int(match[2]))
            else:
                start = max(0, size - int(match[2]))
        else:
            start = size
        if not 0 <= start <= end < size:
            handler.send_response(416)
            handler.send_header("Content-Range", f"bytes */{size}")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return
    handler.send_response(206 if span else 200)
    handler.send_header("Content-Type", "video/mp4")
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(end-start+1))
    if span:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    handler.end_headers()
    with path.open("rb") as stream:
        stream.seek(start)
        remaining = end-start+1
        while remaining:
            chunk = stream.read(min(remaining, 256 * 1024))
            if not chunk:
                break
            handler.wfile.write(chunk)
            remaining -= len(chunk)


def serve(handler, database, groups, preview, *, post=False, evidence=None):
    request = urlsplit(handler.path)
    operation = request.path.removeprefix(API)
    query = {key: values[0] for key, values in parse_qs(request.query).items()}
    port = handler.server.server_port
    # The LAN bridge uses a separate internal Host and never forwards inbound Host.
    local = handler.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}
    bridge = handler.headers.get("Host") == f"studio-qc-bridge:{port}"
    if not (local or bridge):
        handler.send_json({"error": "无法识别 Studio 工作台来源"}, 403)
        return
    try:
        key = credential(handler)
        nonce = handler.headers.get("X-Studio-QC-Tab", "")
        session = hashlib.sha256((key + ":" + nonce).encode()).hexdigest()
        workflow = Workflow(database, groups, evidence)
        if post:
            if ((local and handler.headers.get("Origin") != "http://" + handler.headers["Host"])
                    or handler.headers.get_content_type() != "application/json"):
                raise WorkflowError("请从 Studio 工作台提交", 403)
            size = int(handler.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                raise WorkflowError("请求大小无效")
            body = json.loads(handler.rfile.read(size))
            if not isinstance(body, dict):
                raise WorkflowError("请求内容无效")
            if operation in {"login", "logout"}:
                if operation == "login":
                    key = login_key(body.get("key", ""), bridge=bridge)
                    if not key:
                        raise WorkflowError("访问密钥无效", 401)
                    workflow.handle("state", key=key, local=False, session="")
                else:
                    key = ""
                handler.send_response(204)
                handler.send_header("Cache-Control", "no-store")
                handler.send_header("Set-Cookie", f"{COOKIE}={key}; Path=/review-workbench/; HttpOnly; SameSite=Strict; Max-Age={28800 if key else 0}")
                handler.end_headers()
                return
            if operation != "action":
                raise WorkflowError("接口不存在", 404)
            if not re.fullmatch(r"[a-f0-9-]{36}", nonce):
                raise WorkflowError("浏览器标签会话无效，请刷新")
            result = workflow.handle("action", key=key, local=local, session=session,
                                     dataset=body.get("dataset", ""), body=body)
            handler.send_json(result)
            return
        if operation == "capabilities":
            handler.send_json({"sharedReview": True})
            return
        if operation == "media" and "sample" in query:
            variant = query.get("variant")
            digest = workflow.handle("image-media", key=key, local=local, session=session,
                                     dataset=query["dataset"], identity=int(query["sample"]), camera=variant)
            if not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise WorkflowError("图像校验记录无效", 409)
            suffix = ".instances.png" if variant == "colored-mask" else ".png"
            path = Path(os.getenv("STUDIO_REVIEW_STATE", Path(database).parent)) / "catalog-images" / (digest + suffix)
            if path.is_symlink() or not path.is_file():
                raise WorkflowError("图像缓存尚未就绪", 503)
            content = path.read_bytes()
            handler.send_response(200)
            handler.send_header("Content-Type", "image/png")
            handler.send_header("Cache-Control", "private, no-store")
            handler.send_header("Content-Length", str(len(content)))
            handler.end_headers()
            handler.wfile.write(content)
            return
        if operation in {"frame", "frame-media"}:
            result = workflow.handle(operation, key=key, local=local, session=session,
                                     dataset=query["dataset"], identity=int(query["id"]) if "id" in query else None,
                                     episode=int(query["episode"]) if "episode" in query else None,
                                     camera=query.get("camera"))
            if operation == "frame":
                return handler.send_json(result)
            return send_video(handler, result)
        if operation == "admission-source":
            filename, content = workflow.handle(operation, key=key, local=local, session=session,
                                                dataset=query["dataset"], camera=query["record"])
            handler.send_response(200)
            handler.send_header("Content-Type", "text/plain; charset=utf-8")
            handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(content)))
            handler.end_headers()
            handler.wfile.write(content)
            return
        if operation == "download":
            filename, content = workflow.handle("download", key=key, local=local, session=session, identity=int(query["id"]))
            handler.send_response(200)
            handler.send_header("Content-Type", {"json":"application/json","jsonl":"application/x-ndjson","csv":"text/csv"}[filename.rsplit(".",1)[1]])
            handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(content)))
            handler.end_headers()
            handler.wfile.write(content)
            return
        if operation not in {"state", "detail", "media", "snapshot"}:
            raise WorkflowError("接口不存在", 404)
        dataset = query.get("dataset", "")
        identity = int(query["id"]) if operation not in {"state", "snapshot"} else None
        result = workflow.handle("detail" if operation == "media" else operation,
                                 key=key, local=local, session=session, dataset=dataset, identity=identity)
        if operation == "media":
            camera = query["camera"]
            view = result["views"].get(camera)
            if not view:
                raise WorkflowError("此视角的录像暂不可用", 404)
            if dataset.startswith(archive_store.PREFIX):
                try:
                    path = archive_store.media(dataset, result["episode"], camera, result["fingerprint"])
                except (ValueError, OSError, IndexError, KeyError, TypeError) as exc:
                    raise WorkflowError("归档录像校验失败，已暂停播放", 409) from exc
                return send_video(handler, path)
            if view.get("preview"):
                path = view["preview"]
                if not re.fullmatch(r"episode-media/(?:[\w-]+/)?[\w.-]+\.mp4", path):
                    raise WorkflowError("此视角没有可播放短片", 404)
                handler.path = "/" + path
                return preview(handler, None)
            scope = {"dataset": dataset, "camera": camera, "episode": result["episode"], "fingerprint": result["fingerprint"]}
            return preview(handler, scope)
        handler.send_json(result)
    except (BrokenPipeError, ConnectionResetError):
        pass
    except subprocess.SubprocessError:
        handler.send_json({"error": "生成帧级录像失败，可重试"}, 503)
    except WorkflowError as exc:
        handler.send_json({"error": str(exc)}, exc.status)
    except (KeyError, ValueError, TypeError, OverflowError):
        handler.send_json({"error": "请求字段无效，或目录正在更新，请刷新后重试"}, 400)
