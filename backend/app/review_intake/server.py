"""Loopback review API and signed-in Studio bridge, using only release-owned code."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import subprocess
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from app.dataset_review import review_source
from app.dataset_review.entry import destination, endpoint
from app.dataset_review.evidence import Evidence
from app.dataset_review.registration import valid_view
from tools.serve_shared_review import ReviewHandler
from .config import CATALOG, STATE, site
from .minio_status import status as minio_status
from .remote import preview


class Handler(ReviewHandler):
    def local(self):
        return self.headers.get("Host") in {f"{host}:{self.server.server_port}"
                                             for host in ("127.0.0.1", "localhost")}

    def clip(self, query):
        try:
            group, = [g for g in self.groups() if g["id"] == query["dataset"]]
            row, = [r for r in group["episodes"] if r["id"] == int(query["episode"])]
            camera = query["camera"]
            view = row["views"][camera]
            if not valid_view(camera, view) or row["fingerprint"] != query.get("fingerprint"):
                raise ValueError()
            content = preview(view)
            if len(content) < 24 or content[4:8] != b"ftyp":
                raise OSError()
        except (KeyError, ValueError, TypeError, AttributeError):
            return self.send_json({"error": "当前共享源或录像版本无法核对"}, 409)
        except (OSError, subprocess.SubprocessError):
            return self.send_json({"error": "暂时无法生成录像"}, 503)
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def preview(self, handler, remote):
        if not remote:
            return self.send_json({"error": "无当前版本的共享录像"}, 404)
        return self.clip(remote)

    def studio_entry(self):
        public = os.getenv("STUDIO_PUBLIC_ENDPOINT")
        if not public:
            return False
        uri = urlsplit(self.path)
        target = destination(uri.path, uri.query)
        if target is None:
            # Keep APIs, local catalog reads and immutable assets. Never let
            # the standalone file handler resolve another copy of the UI.
            path = uri.path.removeprefix("/review-workbench")
            if (path.startswith("/api/") or path in ("/catalog.json", "/catalog-intake-5090.json")
                    or re.fullmatch(r"/assets/[A-Za-z0-9_.-]+\.(?:js|css)", path)):
                return False
            self.send_error(404)
            return True
        if not self.local():
            self.send_error(403)
            return True
        host, port = endpoint(public)
        self.send_response(307)
        self.send_header("Location", f"http://{host}:{port}{target}")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def do_HEAD(self):
        if not self.studio_entry():
            super().do_HEAD()

    def do_GET(self):
        if self.studio_entry():
            return
        uri = urlsplit(self.path)
        path = uri.path.removeprefix("/review-workbench")
        if path.startswith("/api/shared-qc/"):
            return super().do_GET()
        if not self.local():
            return self.send_error(403)
        query = {k: v[0] for k, v in parse_qs(uri.query).items()}
        if path in ("", "/", "/index.html", "/shared-pending.html") or path.endswith(".review.html"):
            if query.get("view") == "settings":
                self.path = "/shared.html"
                return super().do_GET()
            self.send_response(302)
            self.send_header("Location", "/review-workbench/shared.html?view=catalog")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path == "/api/preview":
            try:
                group, = [g for g in self.groups() if g["id"] == query["dataset"]]
                row, = [r for r in group["episodes"] if r["id"] == int(query["episode"])]
                query.setdefault("fingerprint", row["fingerprint"])
            except (OSError, KeyError, ValueError, TypeError):
                return self.send_json({"error": "请核对录像索引"}, 409)
            return self.clip(query)
        if path == "/api/data-connections":
            catalog = review_source.read()
            summary = review_source.summary(catalog)
            scanner = dict(active=summary["available"], scannedAt=summary.get("at"),
                           batches=len((catalog or {}).get("batches", [])),
                           waiting=summary.get("waiting", 0), sourceHost=summary["host"],
                           sourceRoot=summary["root"], error=None if summary["available"] else "请核对扫描状态")
            inventory = STATE / "shared-dataset-inventory.json"
            shared = json.loads(inventory.read_text()) if inventory.exists() and summary["available"] else None
            return self.send_json(dict(scanner=scanner, media={"preview": True}, minio=minio_status(),
                                       shared=shared, learning=dict(available=False, evidence=None, job=None)))
        if path in ("/catalog.json", "/catalog-intake-5090.json"):
            catalog = review_source.read()
            if not catalog or not review_source.fresh(catalog):
                return self.send_json({"error": "共享源不可用"}, 503)
            return self.send_json(catalog)
        if path == "/api/review-capabilities":
            return self.send_json({"serverReview": True})
        return super().do_GET()

    def do_POST(self):
        if self.path.removeprefix("/review-workbench") in ("/api/rescan", "/api/retry"):
            if (not self.local() or self.headers.get("Origin") != "http://" + self.headers["Host"]
                    or self.headers.get_content_type() != "application/json"):
                return self.send_error(403)
            result = subprocess.run(["systemctl", "--user", "start", "--no-block",
                                     "jcheng-studio-review-scan.service"], timeout=6, capture_output=True)
            return self.send_json({"queued": result.returncode == 0}, 202 if not result.returncode else 503)
        return super().do_POST()


def settings():
    site()
    ffmpeg = Path(os.environ["STUDIO_LAN_FFMPEG"])
    evidence = Evidence(os.environ["STUDIO_FRAME_EVIDENCE"], ffmpeg, ffmpeg.with_name("ffprobe")) \
        if os.getenv("STUDIO_FRAME_EVIDENCE") else None
    return SimpleNamespace(database=Path(os.environ["STUDIO_LAN_ACCOUNTS"]), catalog=CATALOG,
                           assets=Path(__file__).resolve().parents[3] / "frontend/dist/qc-preview",
                           evidence=evidence)


if __name__ == "__main__":
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", 4178), partial(Handler, settings=settings())) as server:
        server.serve_forever()
