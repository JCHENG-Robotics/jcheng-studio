"""Derive current work from the same episode fingerprints for every review surface."""
from collections import defaultdict

from .registration import progress


def current_work(db):
    tasks = defaultdict(list)
    for row in db.execute("SELECT id,dataset,episode,fingerprint,version,previous,status FROM work"):
        tasks[row["dataset"]].append(dict(row))
    pending = [dict(r) for r in db.execute("SELECT task,status FROM reconsideration WHERE status='pending'")]
    return tasks, pending


def stage(counts):
    if counts["approval"]:
        return "approval"
    if counts["rereview"] or counts["assigned"]:
        return "review"
    if counts["queued"] or counts["requeued"]:
        return "queued"
    if counts["done"]:
        return "partial" if counts["unplanned"] else "done"
    return "registered"


def status(rows, pending, episodes):
    tasks = [dict(task, current=True) for task in rows
             if task["episode"] in episodes and episodes[task["episode"]]["fingerprint"] == task["fingerprint"]]
    counts = progress(tasks, pending, len(episodes))
    return {"stage": stage(counts), "progress": counts}


def overview(db, catalog):
    tasks, pending = current_work(db)
    result = {}
    for dataset, info in catalog.items():
        check = info.get("registration")
        if check:
            result[dataset] = {"revision": check["revision"], "batchId": check["batchId"],
                               **({"stage": "blocked"} if check["issues"]
                                  else status(tasks[dataset], pending, info["episodes"]))}
    return result
