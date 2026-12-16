"""Observe finalized recordings and shared manifests without issuing device commands."""
import asyncio
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
import sqlite3

from app.adapters.capture_targets import TARGETS
from app.adapters.capture_web import CaptureWebError
from app.api import ckw_review
from app.dataset_review import archive_store, review_source
from app.dataset_review.registration import (
    catalog_groups, digest, identifier, initial, inspect_groups, number,
)
from .capture_batches import batch_links

LOG = logging.getLogger(__name__)


def _local():
    # Immutable, finalized files only. A corrupt file must not silently disappear.
    reviews = ckw_review.reviews()
    for path in ckw_review.root().glob("episode-*.sqlite3"):
        index = int(path.stem.removeprefix("episode-"))
        with ckw_review.read_episode(index) as db:
            row = ckw_review.details(db)
            if row["index"] != index or path.name != f"episode-{index:06d}.sqlite3":
                raise ValueError("episode identity mismatch")
            if db.execute("SELECT count(*) FROM observations").fetchone()[0] != row["frames"]:
                row["frames"] = None
            row["review"] = reviews.get((index, row["saved_at"]))
            yield row


def _recordings(client):
    try:
        reply = client.episodes()
    except CaptureWebError as exc:
        if exc.status != 404:
            raise
        # Old Orin recorders only expose the saved list inside status.
        reply = client.status()
    if reply.get("ok") is not True or not isinstance(reply.get("episodes"), list):
        raise ValueError("invalid episode list")
    rows = reply["episodes"]
    dataset = reply.get("dataset")
    if rows and not dataset and any(not (row.get("episode_id") or row.get("saved_at")
                                         or row.get("batch_id")) for row in rows):
        # Never infer a session from an unrelated status or an array position.
        status = client.status()
        if status.get("ok") is True and status.get("episodes") == rows:
            dataset = status.get("dataset")
    return rows, dataset


def device_report(target, client):
    if target == "orin-ckw":
        rows, dataset = list(_local()), None
    elif client is None:
        return {"status": "unconfigured", "batches": []}
    else:
        rows, dataset = _recordings(client)
    grouped = defaultdict(list)
    excluded = invalid = 0
    identities = Counter()
    slots = Counter()
    for row in rows:
        if row.get("deleted") or row.get("excluded"):
            excluded += 1
            continue
        index, frames = row.get("index"), row.get("frames")
        if not (number(index) and number(frames) and frames):
            invalid += 1
            continue
        # A native episode UUID or save timestamp can stand alone when the
        # recorder has no batch concept. A bare reusable slot cannot.
        stamp = row.get("saved_at")
        uid = row.get("episode_id")
        session = row.get("batch_id") or dataset
        if target == "orin-ckw":
            if not identifier(stamp):
                invalid += 1
                continue
            session, uid = None, None
        if identifier(uid):
            native = ("uuid", uid)
        elif identifier(stamp):
            native = ("saved", index, stamp)
        elif identifier(session):
            # A v1 list position can be reused. Only identify this observation,
            # never use it to carry an initial decision across refreshes.
            native = ("slot", session, index, frames, row.get("task"), row.get("revision"))
        else:
            invalid += 1
            continue
        batch = digest(target, "batch", session if identifier(session) else native)
        identity = digest(target, *native)
        identities[identity] += 1
        slots[batch, index] += 1
        provisional = native[0] == "slot"
        review = {} if provisional else row.get("review") or {}
        record = {"episodeId": identity, "index": index, "frames": frames, "provisional": provisional,
                  "fingerprint": digest(identity, frames, row.get("revision"), row.get("task")),
                  "initial": initial(review.get("verdict"), target)}
        if target == "orin-ckw":
            record["savedAt"] = stamp
        grouped[batch].append(record)
    batches = []
    for batch, episodes in sorted(grouped.items()):
        if any(identities[e["episodeId"]] > 1 or slots[batch, e["index"]] > 1 for e in episodes):
            invalid += len(episodes)
            continue
        episodes.sort(key=lambda e: e["index"])
        batches.append({"batchId": batch, "episodes": episodes, "count": len(episodes),
                        "revision": digest([e["fingerprint"] for e in episodes])})
    return {"status": "partial" if invalid else "ok", "invalid": invalid, "excluded": excluded,
            "batches": batches}


def _read_device(target, client):
    try:
        return device_report(target, client)
    except CaptureWebError:
        return {"status": "offline", "batches": []}
    except Exception as exc:
        LOG.warning("Cannot register %s (%s)", target, type(exc).__name__)
        return {"status": "invalid", "batches": []}


def _persist(path, scanned, batches):
    """Immutable versions and an atomic current set. Never replay absent sources."""
    if not path.exists():
        path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS registration (
            batch_id TEXT, version TEXT, first_seen TEXT, payload TEXT NOT NULL,
            PRIMARY KEY (batch_id, version))""")
        db.execute("CREATE TABLE IF NOT EXISTS active (batch_id TEXT PRIMARY KEY, version TEXT NOT NULL)")
        versions = {}
        for record in batches:
            key = record["batchId"]
            if key in versions:
                raise ValueError("duplicate registration")
            versions[key] = digest(record)
        if versions == dict(db.execute("SELECT batch_id, version FROM active")):
            return
        db.execute("DELETE FROM active")
        db.executemany("INSERT OR IGNORE INTO registration VALUES(?,?,?,?)",
                       [(r["batchId"], versions[r["batchId"]], scanned, json.dumps(r, ensure_ascii=False))
                        for r in batches])
        db.executemany("INSERT INTO active VALUES(?,?)", versions.items())


def _summary(row):
    result = {k: v for k, v in row.items() if k != "episodes"}
    verdicts = Counter(e["initial"]["verdict"] for e in row["episodes"])
    result["reviewed"] = verdicts["pass"] + verdicts["fail"]
    result["passed"] = verdicts["pass"]
    result["failed"] = verdicts["fail"]
    result["provisional"] = sum(bool(e.get("provisional")) for e in row["episodes"])
    return result


def register(path, devices, inputs):
    catalog, snapshots, invalid = inputs
    origin = review_source.summary(catalog)
    if origin and not origin["available"]:
        catalog = None
    links = batch_links(snapshots, catalog)
    scanned = datetime.now(timezone.utc).isoformat()
    records, sources, shared = [], [], []
    for target, report in devices.items():
        batches = []
        for row in report["batches"]:
            records.append(dict(row, source=target))
            summary = _summary(row)
            if target == "orin-ckw":
                first = row["episodes"][0]
                summary.update(index=first["index"], savedAt=first["savedAt"])
            batches.append(summary)
        sources.append({**report, "target": target, "label": TARGETS[target], "batches": batches})
    available = isinstance(catalog, dict) and isinstance(catalog.get("groups"), list) and not catalog.get("error")
    checks = {}
    if available or (not origin and archive_store.state_root()):
        try:
            groups = catalog_groups(catalog if available else {"groups": []})
            checks = inspect_groups(groups)
        except (AttributeError, KeyError, ValueError, TypeError):
            available, groups = False, []
            links = batch_links(snapshots, None)
        by_id = {group["id"]: group for group in groups}
        for dataset, check in checks.items():
            if not check["issues"]:
                records.append(dict(check, source="shared", dataset=dataset))
            group = by_id[dataset]
            shared.append({**_summary(check), "archived": dataset.startswith(archive_store.PREFIX), "dataset": dataset if not dataset.startswith("/") else "",
                           "title": group.get("name") or group.get("task") or "共享数据集"})
    for source in sources:
        for batch in source["batches"]:
            dataset = archive_store.PREFIX + batch["batchId"]
            check = checks.get(dataset)
            if check and not check["issues"]:
                batch.update(archiveDataset=dataset, archiveRevision=check["revision"])
    for snapshot, link in zip(snapshots, links):
        archived = archive_store.PREFIX + digest("thor", "snapshot", link["batch"])
        if archived in checks and link["status"] == "unmatched":
            link.update(status="archived", dataset=archived)
        if link["status"] in ("matched", "archived"):
            check = checks.get(link["dataset"])
            if check and check["issues"]:
                del link["dataset"]
                link["status"] = "blocked"
            elif check:
                link["registrationRevision"] = check["revision"]
        if link["status"] == "invalid":
            continue
        revision = link["revision"]
        episodes = [{"episodeId": digest("thor", "session", revision, e["sourceId"]),
                     "index": e["sourceId"], "frames": e["frames"],
                     "initial": initial(e.get("verdict"), "snapshot"),
                     "fingerprint": digest(e["frames"], e["views"])} for e in snapshot["episodes"]]
        archive = {"batchId": digest("thor", "snapshot", link["batch"]), "source": "thor-snapshot",
                   "revision": revision, "episodes": episodes, "count": len(episodes)}
        if link.get("registrationRevision"):
            archive["navigation"] = {"dataset": link["dataset"], "revision": link["registrationRevision"]}
        records.append(archive)
    _persist(path, scanned, records)
    archive = None if origin else archive_store.status()
    return {"batches": links, "invalid": invalid, "registry": {
        "archive": archive, "source": origin, "intakeEnabled": bool(origin),
        "scanned": scanned, "sources": sources, "available": available, "groups": shared,
        "catalogTime": catalog.get("scannedAt") if available else None}}


class CaptureRegistry:
    def __init__(self, path, clients, read_inputs):
        self.path, self.clients, self.read_inputs = path, clients, read_inputs
        self.report = None

    async def scan(self):
        reports = await asyncio.gather(*(asyncio.to_thread(_read_device, key, self.clients.get(key))
                                         for key in TARGETS))
        inputs = await asyncio.to_thread(self.read_inputs)
        self.report = await asyncio.to_thread(register, self.path, dict(zip(TARGETS, reports)), inputs)

    async def monitor(self):
        while True:
            try:
                await self.scan()
            except Exception as exc:
                self.report = {"batches": [], "invalid": [], "registryError": True}
                LOG.error("Capture registration failed (%s)", type(exc).__name__)
            await asyncio.sleep(30)
