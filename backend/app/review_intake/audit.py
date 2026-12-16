"""Read a pinned catalog and count current work without logging in or changing SQLite."""
from collections import defaultdict
from contextlib import closing
from itertools import combinations
import json
import os
from pathlib import Path
import sqlite3

from app.dataset_review import lifecycle, review_source
from app.dataset_review.evidence import Evidence
from app.dataset_review.registration import catalog_groups
from app.dataset_review.workflow import Workflow
from .config import STATE, site
from .scan import sha


def telemetry(groups, cache, binding):
    """Reattach scanner digests only if the full catalog fingerprint agrees."""
    if cache["binding"] != binding:
        raise ValueError("scanner binding changed")
    raw = {}
    for directory, parsed in cache["parsed"].items():
        for row in parsed["episodes"]:
            key = str(Path(binding[1]) / directory), row["id"]
            if key in raw:
                raise ValueError("ambiguous source episode")
            raw[key] = row
    rows = {}
    by_digest = defaultdict(set)
    for group in groups:
        for episode in group["episodes"]:
            physical = group["source"], episode["id"]
            key = group["id"], episode["id"]
            row = raw[physical]
            if (key in rows or episode["frames"] != row["frames"]
                    or sha([row["fingerprint"], episode["views"]]) != episode["fingerprint"]):
                raise ValueError("catalog and scanner cache disagree")
            rows[key] = row
            by_digest[("full", row["fingerprint"])].add(key)
            for token in row["shapes"]:
                if not token.startswith("clock:"):
                    by_digest[("state_action", token)].add(key)
    pairs = {}
    for (kind, _), keys in by_digest.items():
        for pair in combinations(sorted(keys), 2):
            if kind == "full" or pair not in pairs:
                pairs[pair] = kind
    return rows, [{"left": a, "right": b, "match": pairs[a, b]} for a, b in sorted(pairs)]


def build(catalog, cache, binding, database, evidence=None):
    if not review_source.shared_only() or binding[:2] != [catalog["sourceHost"], catalog["sourceRoot"]]:
        raise ValueError("expected a pinned shared source")
    groups = catalog_groups(catalog)
    if len({g["id"] for g in groups}) != len(groups):
        raise ValueError("duplicate dataset ID")
    workflow = Workflow(database, lambda: groups, evidence)
    datasets = workflow.catalog()
    if any((info.get("registration") or {}).get("issues") for info in datasets.values()):
        raise ValueError("fix invalid group indexes before assessing coverage")
    raw, pairs = telemetry(groups, cache, binding)
    flagged = {row[side] for row in pairs for side in ("left", "right")}
    result = dict(host=binding[0], root=binding[1], scannedAt=catalog["scannedAt"],
                  datasets=[], galleries=[], overlaps=pairs, singleFrame=[])
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        workflow.apply_scenarios(db, datasets)
        progress = lifecycle.overview(db, datasets)
        for key, info in datasets.items():
            if info["kind"] == "images":
                result["galleries"].append(dict(dataset=key, images=len(info["samples"])))
                continue
            rows = info["episodes"]
            ids = [(key, idx) for idx in rows]
            result["singleFrame"].extend(k for k in ids if raw[k]["frames"] == 1)
            proof = evidence.summary(info) if evidence else {"status": "missing", "qualified": False}
            entries = workflow.entries(db, info, proof)
            result["datasets"].append(dict(
                dataset=key, date=info["date"], scene=info["scenario"], task=info["task"],
                episodes=len(rows), frames=sum(raw[k]["frames"] for k in ids),
                overlapEpisodes=sum(k in flagged for k in ids), **progress[key],
                learning=proof["status"], result=proof.get("result"), qualified=proof["qualified"],
                candidates=len(entries), trainingEligible=len(entries) if proof["qualified"] else 0))
    return result


def main():
    cfg = site()
    catalog = review_source.read()
    if not catalog or not review_source.fresh(catalog):
        raise ValueError("no current catalog")
    cache = json.loads((STATE / "shared-source-parser-cache.json").read_text())
    evidence = os.environ.get("STUDIO_FRAME_EVIDENCE")
    result = build(catalog, cache, [cfg["host"], cfg["root"], cfg["namespace"]],
                   Path(os.environ["STUDIO_LAN_ACCOUNTS"]),
                   Evidence(evidence, "ffmpeg", "ffprobe") if evidence else None)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
