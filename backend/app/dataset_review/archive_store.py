"""Local review copies for verified captures, separate from the scan-owned catalog."""
from contextlib import closing
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import threading

PREFIX = "studio-archive:"
KEY = re.compile(r"[0-9a-f]{64}")
CAMERA = re.compile(r"observation\.images\.[a-z0-9_]{1,40}")
TARGETS = ("orin-ckw", "thor", "orin-ti5robot", "titan-agx")

# (path, size, mtime_ns) -> digest. Media players issue many Range requests
# for one clip; re-hashing the whole file on every request is expensive and a
# published archive file is immutable.
_DIGEST_CACHE: dict[tuple[str, int, int], str] = {}
# Parsed group.json cache keyed by path; the stat (mtime_ns, size) validates
# the entry and the clip-stat checks below still run on every published().
_GROUP_CACHE: dict[str, tuple[int, int, dict]] = {}
_DIGEST_LOCK = threading.Lock()


def _load_group(path: Path) -> dict:
    info = path.stat()
    key = str(path)
    with _DIGEST_LOCK:
        cached = _GROUP_CACHE.get(key)
    if cached is not None and cached[0] == info.st_mtime_ns and cached[1] == info.st_size:
        return copy.deepcopy(cached[2])
    group = json.loads(path.read_text(encoding="utf-8"))
    with _DIGEST_LOCK:
        if len(_GROUP_CACHE) > 4096:
            _GROUP_CACHE.clear()
        _GROUP_CACHE[key] = (info.st_mtime_ns, info.st_size, copy.deepcopy(group))
    return group


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verified_digest(path: Path) -> str:
    info = path.stat()
    key = (str(path), info.st_size, info.st_mtime_ns)
    with _DIGEST_LOCK:
        cached = _DIGEST_CACHE.get(key)
    if cached is not None:
        return cached
    digest = sha256(path)
    with _DIGEST_LOCK:
        if len(_DIGEST_CACHE) > 4096:
            _DIGEST_CACHE.clear()
        _DIGEST_CACHE[key] = digest
    return digest


def state_root():
    value = os.environ.get("STUDIO_ARCHIVE_STATE")
    return Path(value) if value else None


def clip(root, key, index, camera):
    if not KEY.fullmatch(key) or not CAMERA.fullmatch(camera) or type(index) is not int or index < 0:
        raise ValueError("bad archive clip")
    path = root / "ready" / key / "videos" / camera / f"{index}.mp4"
    if not path.is_file() or path.resolve() != path.absolute():
        raise ValueError("unavailable archive clip")
    return path


def media(dataset, index, camera, fingerprint):
    """Only called after the normal review actor and task checks."""
    root = state_root()
    key = dataset.removeprefix(PREFIX)
    if not root or not dataset.startswith(PREFIX):
        raise ValueError("archive unavailable")
    path = clip(root, key, index, camera)
    group = json.loads((root / "ready" / key / "group.json").read_text())
    episode = group["episodes"][index]
    if (group["id"] != dataset or episode["id"] != index or episode["fingerprint"] != fingerprint
            or _verified_digest(path) != episode["views"][camera]["sha256"]):
        raise ValueError("archive clip changed")
    return path


def published(root):
    """A directory becomes visible only after successful destination verification."""
    if not root:
        return []
    groups = []
    initial_path = root / "initial.json"
    try:
        initial = json.loads(initial_path.read_text()) if initial_path.is_file() else {}
    except (ValueError, OSError):
        initial = {}
    for path in sorted((root / "ready").glob("*/group.json")):
        key = path.parent.name
        if not KEY.fullmatch(key) or path.resolve() != path.absolute():
            continue
        try:
            group = _load_group(path)
            if group["id"] != PREFIX + key or group["archiveTarget"] not in TARGETS:
                continue
            for index, episode in enumerate(group["episodes"]):
                if episode["id"] != index or episode["sourceBatch"] != group["id"]:
                    raise ValueError("bad group")
                for camera, view in episode["views"].items():
                    info = clip(root, key, index, camera).stat()
                    if [info.st_size, info.st_mtime_ns] != view["fileStat"]:
                        raise ValueError("archive clip changed")
            if group["archiveTarget"] == "orin-ckw" and key in initial:
                first = initial[key]
                group["episodes"][0].update(verdict=first["verdict"], note=first["note"],
                                             initialRevision=first["revision"], initialAt=first["updated_at"])
            groups.append(group)
        except (ValueError, OSError, KeyError, AttributeError, TypeError):
            continue
    return groups


def status():
    root = state_root()
    if not root:
        return None
    try:
        data = json.loads((root / "status.json").read_text())
        report = {k: data[k] for k in ("at", "archived", "held", "sources")}
        report.update({k: data[k] for k in ("queued", "inserted", "direct") if k in data})
        return report
    except (OSError, ValueError, KeyError, TypeError):
        return {"unavailable": True}


def enqueue(workflow):
    """Only newly archived, structurally valid groups. No human impersonation."""
    catalog = workflow.catalog()
    if not catalog:
        return 0, 0
    inserted = 0
    with closing(workflow.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for dataset, info in catalog.items():
            check = info.get("registration")
            if not dataset.startswith(PREFIX) or not check or check["issues"] or not info["episodes"]:
                continue
            previous = dict(db.execute("SELECT episode,fingerprint FROM work WHERE dataset=?", (dataset,)))
            if any(i not in info["episodes"] or info["episodes"][i]["fingerprint"] != fp
                   for i, fp in previous.items()):
                raise ValueError("archived task source changed")
            jobs = [(dataset, i, e["fingerprint"], e["batchId"]) for i, e in info["episodes"].items()
                    if i not in previous]
            if jobs:
                db.executemany("""INSERT INTO work(dataset,episode,fingerprint,batch,version,plan,status)
                                  VALUES(?,?,?,?,1,'capture','queued')""", jobs)
                workflow.audit(db, "Studio 自动入库", "归档后建立待派发任务", f"{dataset} · {len(jobs)} 条")
                inserted += len(jobs)
        queued = db.execute("SELECT count(*) FROM work WHERE dataset GLOB ? AND status='queued'",
                            (PREFIX + "*",)).fetchone()[0]
    return inserted, queued
