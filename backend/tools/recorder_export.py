"""Read-only archive extension for the Orin SQLite recorder's existing loopback app."""
import hashlib
import hmac
import os
from pathlib import Path
import re
import stat
import sys

from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route


NAME = re.compile(r"episode-[0-9]{6,}\.sqlite3")
ROUTE = "/_archive/v1/episodes"
CHUNK = 1024 * 1024
NO_STORE = {"Cache-Control": "no-store"}


def version(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal"))):
        raise ValueError("not finalized")
    return [info.st_size, info.st_mtime_ns]


def mount(app, root, credential):
    """Only a dedicated worker key can list or fetch committed episode files."""
    root = Path(root)
    if root.resolve() != root.absolute() or not re.fullmatch(r"[0-9a-f]{64}", credential):
        raise ValueError("invalid recorder export configuration")
    expected = ("Bearer " + credential).encode()

    def serve(request):
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(), expected):
            return JSONResponse({}, 403, headers=NO_STORE)
        name = request.path_params.get("name")
        try:
            if name is None:
                return JSONResponse({p.name: version(p) for p in sorted(root.iterdir()) if NAME.fullmatch(p.name)},
                                    headers=NO_STORE)
            if not NAME.fullmatch(name):
                return JSONResponse({}, 404, headers=NO_STORE)
            path = root / name
            size, stamp = version(path)
            digest = hashlib.sha256()
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("not a recording")
                for chunk in iter(lambda: stream.read(CHUNK), b""):
                    digest.update(chunk)
            if version(path) != [size, stamp]:
                raise ValueError("recording changed")

            def chunks():
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                    if not os.path.samestat(info, os.fstat(stream.fileno())) or version(path) != [size, stamp]:
                        raise ValueError("recording changed")
                    yield from iter(lambda: stream.read(CHUNK), b"")

            return StreamingResponse(chunks(), media_type="application/octet-stream",
                                     headers={**NO_STORE, "Content-Length": str(size),
                                              "X-Archive-SHA256": digest.hexdigest(), "X-Archive-Version": str(stamp)})
        except (OSError, ValueError):
            return JSONResponse({}, 409, headers=NO_STORE)

    app.routes.extend([Route(ROUTE, serve, methods=["GET"]), Route(ROUTE + "/{name}", serve, methods=["GET"])])
    return app


if __name__ == "__main__":
    # Retain the site's unmodified recorder, interpreter, arguments and device lifecycle.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ckw_capture
    original_app = ckw_capture.create_app

    def with_export(recorder):
        credential = Path(os.environ["STUDIO_RECORDER_EXPORT_KEY"]).read_text().strip()
        return mount(original_app(recorder), recorder.root, credential)

    ckw_capture.create_app = with_export
    ckw_capture.main()
