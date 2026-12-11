"""Read-only inventory scan for a configured MinIO bucket."""
import json
import sys
import threading
import time
from datetime import datetime, timezone
from itertools import islice
from urllib.parse import urlsplit

from register import STATE

CONFIG = STATE / "minio.json"
_cache = {}
_lock = threading.Lock()


def scan(config):
    deps = str(STATE / "minio-deps")
    if deps not in sys.path:
        sys.path.insert(0, deps)
    from minio import Minio
    from urllib3 import PoolManager, Timeout

    endpoint = urlsplit(config["endpoint"])
    if endpoint.scheme not in {"http", "https"} or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.path not in {"","/"} or endpoint.query or endpoint.fragment:
        raise ValueError("MinIO 服务地址格式错误")
    bucket, prefix = config["bucket"], config.get("prefix", "")
    http = PoolManager(timeout=Timeout(connect=2, read=3), retries=False)
    client = Minio(endpoint.netloc, access_key=config["access_key"], secret_key=config["secret_key"],
                   secure=endpoint.scheme == "https", region=config.get("region", "us-east-1"), http_client=http)
    objects = list(islice(client.list_objects(bucket, prefix=prefix, recursive=True), 10001))
    manifests = sum(row.object_name.endswith("/meta/info.json") or row.object_name == "meta/info.json"
                    for row in objects[:10000])
    return {"state": "connected", "bucket": bucket, "objects": min(10000, len(objects)),
            "datasetManifests": manifests, "truncated": len(objects) > 10000,
            "checkedAt": datetime.now(timezone.utc).isoformat()}


def status():
    if not CONFIG.is_file():
        template = CONFIG.with_name("minio.template.json")
        if template.is_file():
            try:
                pending = json.loads(template.read_text())
                endpoint = urlsplit(pending["endpoint"])
                if endpoint.scheme in {"http", "https"} and endpoint.hostname and not endpoint.username and not endpoint.password:
                    return {"state": "pending_credentials", "endpoint": f"{endpoint.scheme}://{endpoint.netloc}",
                            "bucket": pending["bucket"]}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return {"state": "unconfigured"}
    try:
        stamp = CONFIG.stat()
        if stamp.st_mode & 0o077:
            return {"state": "error", "message": "MinIO 配置文件权限须限制为当前用户"}
        with _lock:
            now = time.monotonic()
            last = _cache.get("last")
            if last and stamp.st_mtime_ns == last[0] and now - last[1] < 60:
                return last[2]
            try:
                result = scan(json.loads(CONFIG.read_text()))
            except Exception:
                result = {"state": "error", "message": "无法列出 MinIO 对象，请核对地址、桶和只读权限"}
            _cache["last"] = (stamp.st_mtime_ns, now, result)
            return result
    except OSError:
        return {"state": "error", "message": "无法读取 MinIO 本机配置"}
