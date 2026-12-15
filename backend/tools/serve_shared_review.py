"""Serve the built Studio review bundle and a configured catalog on loopback."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from app.dataset_review.evidence import Evidence
from app.dataset_review.registration import catalog_groups
from app.dataset_review.http import API, serve


ENTRY = "/shared.html"


def local_path(path):
    """Map a request path (with the /review-workbench prefix stripped) to the
    file that serves it, or None. The bare prefix is the landing page."""
    if path in ("", "/"):
        return ENTRY
    if path == ENTRY or path.startswith("/assets/"):
        return path
    return None


class ReviewHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, settings, **kwargs):
        self.settings = settings
        super().__init__(*args, directory=str(settings.assets), **kwargs)

    def groups(self):
        return catalog_groups(json.loads(self.settings.catalog.read_text(encoding="utf-8")))

    def send_json(self, value, status=200):
        content = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def preview(self, handler, remote):
        if remote is not None:
            return handler.send_json({"error": "此回合尚无帧索引或已发布短片"}, 404)
        return SimpleHTTPRequestHandler.do_GET(handler)

    def strip_prefix(self):
        self.path = self.path.removeprefix("/review-workbench")

    def do_GET(self):
        self.strip_prefix()
        url = urlsplit(self.path)
        if url.path.startswith(API):
            return serve(self, self.settings.database, self.groups, self.preview, evidence=self.settings.evidence)
        target = local_path(url.path)
        if target is None:
            return self.send_error(404)
        if target != url.path:
            # A bare /review-workbench/ link is the documented landing page;
            # redirect so relative assets resolve from shared.html.
            self.send_response(302)
            self.send_header("Location", "/review-workbench" + target + (f"?{url.query}" if url.query else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        return super().do_GET()

    def do_HEAD(self):
        self.strip_prefix()
        url = urlsplit(self.path)
        target = local_path(url.path)
        if target is None or target != url.path:
            return self.send_error(404)
        return super().do_HEAD()

    def do_POST(self):
        self.strip_prefix()
        if self.path.startswith(API):
            return serve(self, self.settings.database, self.groups, self.preview, post=True, evidence=self.settings.evidence)
        self.send_error(404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("assets", "catalog", "database"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--port", type=int, default=4178)
    parser.add_argument("--frame-evidence", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    args.evidence = Evidence(args.frame_evidence, args.ffmpeg, args.ffprobe) if args.frame_evidence else None
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", args.port), partial(ReviewHandler, settings=args)) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
