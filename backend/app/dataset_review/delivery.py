"""Durable, per-recording archive attempts. Review counts are read from the owning DB."""
from contextlib import closing
from datetime import datetime, timezone
import errno
import json
import sqlite3
import subprocess

from . import archive_store as store, review_source
from .registration import digest, inspect_groups, progress


def now():
    return datetime.now(timezone.utc).isoformat()


def reason(exc, stage):
    # Do not copy an exception, SSH command, credential, path or traceback to the web UI.
    if isinstance(exc, PermissionError):
        return "读取权限不足，请检查归档授权"
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "连接或处理超时"
    if getattr(exc, "errno", None) == errno.ENOSPC or str(exc).startswith("insufficient"):
        return "暂存或归档空间不足"
    if isinstance(exc, FileNotFoundError):
        return "缺少文件或必要的处理工具"
    if isinstance(exc, sqlite3.Error):
        return "无法读取回合数据库"
    return {
        "recording changed": "源文件版本已改变，请核对原始记录",
        "recording checksum mismatch": "接收文件校验值不一致",
        "source being edited": "录制文件仍在修改",
        "preview frame count mismatch": "解码帧数与清单不符",
        "recording frame count mismatch": "回合帧数与记录不一致",
        "AGX package not finalized": "AGX 素材包未完成或未通过检查",
        "direct baseline required": "直连来源尚未初始化",
        "direct source changed": "来源位置与初始化记录不一致",
        "invalid recording": "回合元数据无效或文件损坏",
        "registration blocked": "共享索引检查未通过",
    }.get(str(exc), {
        "reading": "来源无法读取或传输中断",
        "checking": "源数据、视频或索引检查失败",
        "publishing": "归档传输或目标校验失败",
        "registering": "本地登记失败，请核对空间及权限",
    }.get(stage, "来源暂不可用"))


class Journal:
    def __init__(self, root):
        self.path = root / "delivery.sqlite3"
        self.seen = set()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS attempt(
                    id INTEGER PRIMARY KEY, item TEXT NOT NULL, target TEXT NOT NULL,
                    channel TEXT NOT NULL, label TEXT NOT NULL, stage TEXT NOT NULL,
                    at TEXT NOT NULL, problem TEXT, archive TEXT, bytes INTEGER);
                CREATE INDEX IF NOT EXISTS by_item ON attempt(item,id);
            """)
            db.execute("""UPDATE attempt SET problem='上一次处理被中断'
                          WHERE problem IS NULL AND stage NOT IN ('archived','resolved')""")

    def start(self, target, channel, label):
        return Attempt(self, target, channel, label)

    def finish_scan(self, target, channel):
        # Keep the history when a previously missing source recovers or a file is removed.
        with closing(sqlite3.connect(self.path)) as db, db:
            rows = db.execute("""SELECT id,item FROM attempt WHERE target=? AND channel=?
                                 AND problem IS NOT NULL AND id IN (SELECT MAX(id) FROM attempt GROUP BY item)""",
                              (target, channel)).fetchall()
            db.executemany("""INSERT INTO attempt(item,target,channel,label,stage,at)
                               SELECT item,target,channel,label,'resolved',? FROM attempt WHERE id=?""",
                           [(now(), row[0]) for row in rows if row[1] not in self.seen])


class Attempt:
    def __init__(self, journal, target, channel, label):
        item = digest(target, channel, label)
        journal.seen.add(item)
        self.path = journal.path
        self.stage = "reading"
        with closing(sqlite3.connect(self.path)) as db, db:
            self.id = db.execute("""INSERT INTO attempt(item,target,channel,label,stage,at)
                                    VALUES(?,?,?,?,?,?)""", (item, target, channel, label, self.stage, now())).lastrowid

    def update(self, stage, *, key=None, size=None, problem=None):
        self.stage = stage
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE attempt SET stage=?, at=?, problem=?, archive=COALESCE(?, archive),
                          bytes=COALESCE(?,bytes) WHERE id=?""", (stage, now(), problem, key, size, self.id))

    def fail(self, exc):
        self.update(self.stage, problem=reason(exc, self.stage))


def report(database):
    if review_source.shared_only():
        return {"configured": False, "items": [], "source": review_source.summary(review_source.read())}
    root = store.state_root()
    if not root:
        return {"configured": False, "items": []}
    status = store.status()
    location = None
    if status and not status.get("unavailable"):
        location = json.loads((root / "status.json").read_text()).get("location")
    items = []
    path = root / "delivery.sqlite3"
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            for row in db.execute("""SELECT * FROM attempt WHERE id IN (SELECT MAX(id) FROM attempt GROUP BY item)
                    ORDER BY (problem IS NOT NULL) DESC, stage NOT IN ('archived','resolved') DESC, id DESC"""):
                item = dict(row)
                item["history"] = [dict(r) for r in db.execute("""SELECT stage, at, problem FROM attempt
                    WHERE item=? AND stage!='resolved' ORDER BY id DESC LIMIT 5""", (row["item"],))]
                item["attempts"] = db.execute("SELECT COUNT(*) FROM attempt WHERE item=? AND stage!='resolved'",
                                              (row["item"],)).fetchone()[0]
                items.append(item)
    groups = store.published(root)
    checks = inspect_groups(groups)
    known = {item["archive"] for item in items if item["stage"] == "archived"}
    for group in groups:
        key = group["id"].removeprefix(store.PREFIX)
        if key not in known:
            items.append(dict(item=key, archive=key, target=group["archiveTarget"], label=group["name"],
                              stage="archived", attempts=0, history=[]))
    by_id = {group["id"]: group for group in groups}
    with closing(sqlite3.connect(database.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        for item in items:
            if item["stage"] != "archived":
                continue
            dataset = store.PREFIX + item["archive"]
            group = by_id.get(dataset)
            if not group or checks[dataset]["issues"]:
                item["problem"] = "本地归档索引或预览不可用，请检查归档副本"
                continue
            tasks = [dict(r) for r in db.execute("SELECT id,status,episode,version,previous,fingerprint FROM work WHERE dataset=?", (dataset,))]
            for task in tasks:
                index = task["episode"]
                task["current"] = (0 <= index < len(group["episodes"]) and
                                   group["episodes"][index]["fingerprint"] == task["fingerprint"])
            requests = db.execute("""SELECT r.task,r.status FROM reconsideration r JOIN work w ON r.task=w.id
                                     WHERE w.dataset=? AND r.status='pending'""", (dataset,))
            item.update(dataset=dataset, revision=checks[dataset]["revision"], title=group["task"],
                        counts=progress(tasks, requests, len(group["episodes"])),
                        manifests=db.execute("SELECT COUNT(*) FROM manifest WHERE dataset=?", (dataset,)).fetchone()[0])
    return {"configured": True, "status": status, "location": location, "items": items}
