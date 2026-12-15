"""Source identity and index checks shared by Studio and the review service.

An index check never certifies media contents, human decisions or training use.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import PurePosixPath
import re

from . import archive_store, review_source


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def number(value):
    return type(value) is int and 0 <= value < 2**53


def identifier(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 512 and not any(
        ord(c) < 32 for c in value)


def initial(verdict, origin):
    return {"verdict": verdict if verdict in ("pass", "fail") else "pending", "origin": origin}


def valid_view(camera, view):
    if not isinstance(view, dict) or not identifier(camera):
        return False
    path = view.get("path")
    start, end = view.get("start"), view.get("end")
    if not (identifier(path) and ".." not in PurePosixPath(path).parts
            and all(type(t) in (int, float) and 0 <= t < 2**53 and math.isfinite(t)
                    for t in (start, end)) and start < end):
        return False
    if (not camera.startswith("observation.images.") or "/" in camera or not path.endswith(".mp4")
            or f"/videos/{camera}/" not in "/" + path):
        return False
    stat = view.get("fileStat")
    return isinstance(stat, list) and len(stat) == 2 and all(type(n) is int and n > 0 for n in stat)


def _source(row):
    batch, index = row.get("sourceBatch"), row.get("sourceEpisode")
    if identifier(batch) and number(index):
        return batch, index
    return None


def inspect_groups(groups):
    """One decision per dataset. Never dispatch a partial or ambiguous index.

    A source batch may be split by task. Detect duplicate source episodes across
    all splits before filtering by dataset. Leave legacy preview schemas alone.
    """
    if not all(isinstance(g, dict) and isinstance(g.get("id"), str)
               and isinstance(g.get("episodes"), list) for g in groups):
        raise ValueError("invalid catalog groups")
    ids = Counter(g["id"] for g in groups)
    sources = Counter(_source(e) for g in groups for e in g["episodes"] if isinstance(e, dict))
    results = {}
    for group in groups:
        key, rows = group["id"], group["episodes"]
        if group.get("kind") == "images":
            continue
        if (not key.startswith("share38:") and not group.get("sharedSource")
                and not any(isinstance(e, dict) and ("sourceBatch" in e or "sourceEpisode" in e) for e in rows)):
            continue
        issues = set()
        if group.get("sourceUnavailable"):
            issues.add("共享源扫描失败")
        if ids[key] != 1 or not identifier(key) or key.startswith("/"):
            issues.add("数据集标识异常")
        if not rows:
            issues.add("没有回合")
        seen, records, cameras = set(), [], {}
        for row in rows:
            source = _source(row) if isinstance(row, dict) else None
            if (not source or not number(row.get("id")) or source[0] != row.get("batchId")
                    or sources[source] != 1 or row["id"] in seen):
                issues.add("来源或回合标识缺失或重复")
                continue
            seen.add(row["id"])
            fp = row.get("fingerprint")
            if not isinstance(fp, str) or not re.fullmatch("[0-9a-f]{64}", fp):
                issues.add("指纹无效")
                continue
            if not number(row.get("frames")) or not row["frames"]:
                issues.add("帧数无效")
                continue
            views = row.get("views")
            if (not isinstance(views, dict) or not views
                    or not all(valid_view(k, v) for k, v in views.items())
                    or cameras.setdefault(source[0], set(views)) != set(views)):
                issues.add("相机或分段索引异常")
                continue
            if row.get("technical") == "fail" or row.get("excluded") or row.get("deleted"):
                issues.add("包含已排除或结构失败的回合")
            records.append({"episodeId": digest("shared", *source), "sourceBatchId": digest("shared", source[0]),
                            "index": row["id"], "frames": row["frames"], "fingerprint": fp,
                            "initial": initial(row.get("verdict"), "catalog")})
        records.sort(key=lambda r: r["index"])
        results[key] = {"batchId": digest("dataset", key), "count": len(rows), "issues": sorted(issues),
                        "revision": digest(key, [(r["episodeId"], r["index"], r["fingerprint"]) for r in records]),
                        "episodes": records}
    return results


def progress(tasks, requests, count):
    """Count each current episode once, including during a reconsideration."""
    latest = {}
    for task in tasks:
        if task["current"] and (task["episode"] not in latest
                                or latest[task["episode"]]["version"] < task["version"]):
            latest[task["episode"]] = task
    pending = {row["task"] for row in requests if row["status"] == "pending"}
    counts = dict(unplanned=max(0, count - len(latest)), queued=0, assigned=0, done=0,
                  approval=0, requeued=0, rereview=0)
    for task in latest.values():
        stage = task["status"]
        if task["id"] in pending:
            stage = "approval"
        elif task["previous"] and stage != "done":
            stage = "requeued" if stage == "queued" else "rereview"
        counts[stage] += 1
    return counts


def catalog_groups(catalog):
    """Keep failed scans visible for diagnosis, without dispatching stale work."""
    review_source.verify(catalog)
    groups = catalog["groups"]
    if not isinstance(groups, list) or not all(isinstance(g, dict) for g in groups):
        raise ValueError("invalid catalog")
    if review_source.shared_only():
        if not review_source.fresh(catalog):
            raise ValueError("共享源扫描失败或超时")
        if any(str(group.get("id")).startswith(archive_store.PREFIX) for group in groups):
            raise ValueError("独立归档不能作为共享目录数据集")
        return [dict(group, sharedSource=True) for group in groups]
    if catalog.get("catalogMode") == "shared-source-v1":
        groups = [dict(group, sharedSource=True, sourceUnavailable=bool(catalog.get("error")))
                  for group in groups]
    # The scanner cannot mint a trusted archive entry or shadow an existing one.
    external = [g for g in groups if not str(g.get("id")).startswith(archive_store.PREFIX)]
    return external + archive_store.published(archive_store.state_root())
