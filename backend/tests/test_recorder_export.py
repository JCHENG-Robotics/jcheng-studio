from contextlib import contextmanager
from threading import Thread
import socket
import time

import pytest
from starlette.applications import Starlette
import uvicorn

from tools import archive_direct, archive_recorder, recorder_export


@contextmanager
def endpoint(folder, credential):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    app = recorder_export.mount(Starlette(), folder, credential)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
    thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.01)
        assert server.started
        yield str(sock.getsockname()[1])
    finally:
        server.should_exit = True
        thread.join(3)
        sock.close()


def test_finalized_episode_endpoint_is_private_verified_and_version_bound(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_text("b"*64)
    source = tmp_path / "device"
    source.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    name = "episode-000001.sqlite3"
    (source / name).write_bytes(b"abc"*200)
    (source / "episode-000002.partial").write_bytes(b"partial")
    with endpoint(source, "a"*64) as port:
        with pytest.raises(PermissionError):
            archive_recorder.listing(port, key)
        key.write_text("a"*64)
        rows = archive_recorder.listing(port, key)
        assert list(rows) == [name]
        with pytest.raises(ValueError):
            archive_recorder.copy(port, key, "../key", rows[name], output, 0)
        archive_recorder.copy(port, key, name, rows[name], output, 0)
        assert (output / name).read_bytes() == (source / name).read_bytes()
        (source / name).write_bytes(b"changed")
        with pytest.raises(ValueError):
            archive_recorder.copy(port, key, name, rows[name], output, 0)
        (source / "episode-000003.sqlite3").symlink_to(key)
        with pytest.raises(OSError):
            archive_recorder.listing(port, key)
        monkeypatch.setenv("STUDIO_ARCHIVE_ORIN_RECORDER_KEY", str(key))
        monkeypatch.setenv("STUDIO_ARCHIVE_ORIN_RECORDER_PORT", port)
        assert archive_direct.configured()["orin-ti5robot"] == ("recorder", port, str(key))
