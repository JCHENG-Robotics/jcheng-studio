"""Read completed files over the existing Orin SSH loopback forward."""
from contextlib import contextmanager
import hashlib
import http.client
import json
from pathlib import Path
import re
import shutil


@contextmanager
def request(port, key_file, name=""):
    key = Path(key_file).read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", key) or not 1 <= int(port) <= 65535:
        raise ValueError("invalid recorder export configuration")
    if name and not re.fullmatch(r"episode-[0-9]{6,}\.sqlite3", name):
        raise ValueError("invalid episode name")
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=180 if name else 8)
    try:
        conn.request("GET", "/_archive/v1/episodes" + ("/" + name if name else ""),
                     headers={"Authorization": "Bearer " + key})
        with conn.getresponse() as response:
            if response.status == 403:
                raise PermissionError("recorder archive access denied")
            if response.status != 200:
                raise OSError("recorder archive unavailable")
            yield response
    finally:
        conn.close()


def listing(port, key_file):
    with request(port, key_file) as response:
        rows = json.loads(response.read(8 * 1024 * 1024))
    if not isinstance(rows, dict) or any(not isinstance(v, list) or len(v) != 2 or
            any(type(n) is not int or n <= 0 for n in v) for v in rows.values()):
        raise ValueError("invalid recording list")
    return rows


def copy(port, key_file, name, version, scratch, reserve):
    size, stamp = version
    if shutil.disk_usage(scratch).free < reserve + size:
        raise OSError("insufficient staging space")
    digest = hashlib.sha256()
    with request(port, key_file, name) as response:
        expected = response.getheader("X-Archive-SHA256")
        if (response.getheader("Content-Length") != str(size)
                or response.getheader("X-Archive-Version") != str(stamp)
                or not re.fullmatch(r"[0-9a-f]{64}", expected or "")):
            raise ValueError("recording changed")
        with (scratch / name).open("xb") as stream:
            for chunk in iter(lambda: response.read(1024 * 1024), b""):
                stream.write(chunk)
                digest.update(chunk)
            if stream.tell() != size or digest.hexdigest() != expected:
                raise ValueError("recording checksum mismatch")
    if listing(port, key_file).get(name) != version:
        raise ValueError("recording changed")
