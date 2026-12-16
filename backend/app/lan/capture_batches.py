"""Read-only links between local capture snapshots and the shared intake index."""

from collections import Counter
import math


def _index(episodes, *, shared):
    """Compare all source IDs and both video spans, even after a directory rename."""
    result = {}
    for episode in episodes:
        source = episode["sourceEpisode" if shared else "sourceId"]
        frames = episode["frames"]
        if (type(source) is not int or source < 0 or source in result
                or type(frames) is not int or frames < 1):
            raise ValueError("bad source episode")
        clips = []
        for camera in ("top", "wrist"):
            view = episode["views"]["observation.images." + camera if shared else camera]
            start, end = view["start"], view["end"]
            path = view["path"]
            if (not isinstance(path, str) or not all(type(t) in (int, float) and math.isfinite(t)
                                                    for t in (start, end)) or not 0 <= start < end):
                raise ValueError("bad clip")
            relative = "videos/" + path.rsplit("videos/", 1)[1]
            if not relative.startswith("videos/observation.images." + camera + "/"):
                raise ValueError("bad camera")
            clips.append((relative, start, end))
        result[source] = (frames, *clips)
    return result


def batch_links(snapshots, catalog):
    """Supply navigation hints only. Never migrate verdicts or authorize training."""
    groups = catalog.get("groups") if isinstance(catalog, dict) and not catalog.get("error") else None
    available = isinstance(groups, list)
    groups = [g for g in groups if isinstance(g, dict) and isinstance(g.get("id"), str) and g["id"]] if available else []
    ids = Counter(group["id"] for group in groups)
    rows = []
    for snapshot in snapshots:
        ds = snapshot["dataset"]
        episodes = snapshot["episodes"]
        row = {"batch": ds["id"], "revision": ds["revision"], "title": ds["title"],
               "count": len(episodes), "status": "unmatched" if available else "unavailable"}
        rows.append(row)
        try:
            source = _index(episodes, shared=False)
        except (KeyError, TypeError, IndexError, ValueError):
            row["status"] = "invalid"
            continue
        matches = []
        for group in groups:
            other = group.get("episodes")
            if not source or not isinstance(other, list) or len(other) != len(episodes):
                continue
            try:
                if len({ep["sourceBatch"] for ep in other}) != 1 or not other[0]["sourceBatch"]:
                    continue
                if _index(other, shared=True) == source:
                    matches.append(group["id"])
            except (KeyError, TypeError, IndexError, ValueError):
                continue
        if len(matches) == 1 and ids[matches[0]] == 1:
            row.update(status="matched", dataset=matches[0])
        elif matches:
            row["status"] = "ambiguous"
    # Do not silently collapse two captures onto one shared task.
    counts = Counter(row.get("dataset") for row in rows)
    for row in rows:
        if "dataset" in row and counts[row["dataset"]] > 1:
            row.pop("dataset")
            row["status"] = "ambiguous"
    return rows
