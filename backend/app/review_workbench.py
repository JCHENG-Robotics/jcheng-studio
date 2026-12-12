"""Expose the deployed review service on the local Studio origin."""
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from starlette.staticfiles import StaticFiles

PREFIX = "/review-workbench"
UPSTREAM = "http://127.0.0.1:4178"
READ_ROUTES = {"episode", "preview", "export", "review-capabilities", "data-connections"}
WRITE_ROUTES = {"rescan", "retry", "review", "claim", "learning-check"}


def mount_review_workbench(app: FastAPI, root: Path, *, port: int) -> None:
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    @app.api_route(PREFIX + "/api/{endpoint}", methods=["GET", "POST"])
    async def review_api(endpoint: str, request: Request):
        if endpoint not in (WRITE_ROUTES if request.method == "POST" else READ_ROUTES):
            raise HTTPException(404, "Unknown review endpoint")
        headers = {}
        body = b""
        if request.method == "POST":
            host = request.headers.get("host", "")
            if host not in allowed_hosts or request.headers.get("origin") != "http://" + host:
                raise HTTPException(403, "Use the local Studio review workbench origin")
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                raise HTTPException(415, "Expected JSON")
            async for chunk in request.stream():
                if len(body) + len(chunk) > 8192:
                    raise HTTPException(413, "Review request too large")
                body += chunk
            headers = {"Origin": UPSTREAM, "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=35, trust_env=False) as client:
                upstream = await client.request(
                    request.method, f"{UPSTREAM}/api/{endpoint}",
                    params=request.query_params.multi_items(), content=body, headers=headers,
                )
        except httpx.RequestError as exc:
            raise HTTPException(503, "Review service unavailable") from exc
        response_headers = {
            key: upstream.headers[key] for key in ("content-type", "content-disposition", "cache-control")
            if key in upstream.headers
        }
        return Response(upstream.content, status_code=upstream.status_code, headers=response_headers)

    app.mount(PREFIX, StaticFiles(directory=root, html=True), name="review-workbench")
