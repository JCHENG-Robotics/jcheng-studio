"""Shared Studio dataset review for the deployed catalog service."""

import csv
import hashlib
import io
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .registration import inspect_groups, progress
from . import archive_store, lifecycle


LEASE_SECONDS = 90
REASONS = {
    "VISIBILITY": "模糊、曝光或遮挡",
    "MOTION": "动作突变、振荡或夹爪抖动",
    "IDLE": "有效动作不足或长时间停滞",
    "SYNC": "同步或时间戳异常",
    "TRACKING": "跟踪偏差",
    "OUTCOME": "抓取、放置或任务结果失败",
    "INCOMPLETE": "模态、元数据或文件不完整",
    "OTHER": "其他",
}


class WorkflowError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def token_hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


def required_text(body, key, limit):
    value = body.get(key)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit or any(ord(c) < 32 for c in value.strip() if c != "\n"):
        raise WorkflowError("请填写有效的内容")
    return value.strip()


class Workflow:
    # Schema creation is idempotent but should not run on every request: the
    # file is shared by the LAN app, review sidecar and archive worker.
    _schema_ready: set[tuple[str, int, int]] = set()
    _schema_lock = threading.Lock()

    def __init__(self, path, groups, evidence=None):
        self.path = path
        self.groups = groups
        self.evidence = evidence

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            pass
        db.execute("PRAGMA busy_timeout=10000")
        try:
            info = os.stat(self.path)
            key: tuple[str, int, int] | None = (
                str(Path(self.path).resolve()), info.st_dev, info.st_ino
            )
        except OSError:
            key = None
        if key is None or key not in self._schema_ready:
            with self._schema_lock:
                if key is None or key not in self._schema_ready:
                    db.executescript("""
                        CREATE TABLE IF NOT EXISTS reviewer (
                            name TEXT PRIMARY KEY, role TEXT NOT NULL, token TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1
                        );
                        CREATE TABLE IF NOT EXISTS work (
                            id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, episode INTEGER NOT NULL, fingerprint TEXT NOT NULL,
                            batch TEXT NOT NULL, version INTEGER NOT NULL, plan TEXT NOT NULL, status TEXT NOT NULL,
                            reviewer TEXT REFERENCES reviewer(name), holder TEXT, expires REAL,
                            previous INTEGER REFERENCES work(id), UNIQUE(dataset, episode, fingerprint, version)
                        );
                        CREATE UNIQUE INDEX IF NOT EXISTS work_live ON work(dataset, episode, fingerprint) WHERE status IN ('queued','assigned');
                        CREATE TABLE IF NOT EXISTS conclusion (
                            task INTEGER PRIMARY KEY REFERENCES work(id), actor TEXT NOT NULL, verdict TEXT NOT NULL,
                            reason TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS reconsideration (
                            id INTEGER PRIMARY KEY, task INTEGER NOT NULL REFERENCES conclusion(task), requester TEXT NOT NULL,
                            reason TEXT NOT NULL, at TEXT NOT NULL, status TEXT NOT NULL,
                            decided_by TEXT, decision_note TEXT, decided_at TEXT, next_task INTEGER REFERENCES work(id)
                        );
                        CREATE UNIQUE INDEX IF NOT EXISTS reconsideration_pending ON reconsideration(task) WHERE status='pending';
                        CREATE TABLE IF NOT EXISTS admission_note (
                            id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL,
                            reference TEXT NOT NULL, note TEXT NOT NULL, action_source TEXT,
                            actor TEXT NOT NULL, at TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS event (
                            id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS manifest (
                            id INTEGER PRIMARY KEY, actor TEXT NOT NULL, dataset TEXT NOT NULL, format TEXT NOT NULL,
                            entries INTEGER NOT NULL, payload TEXT NOT NULL, at TEXT NOT NULL, scope TEXT NOT NULL DEFAULT 'candidates'
                        );
                    """)
                    if "scope" not in {row["name"] for row in db.execute("PRAGMA table_info(manifest)")}:
                        try:
                            db.execute("ALTER TABLE manifest ADD COLUMN scope TEXT NOT NULL DEFAULT 'candidates'")
                        except sqlite3.OperationalError:
                            if "scope" not in {row["name"] for row in db.execute("PRAGMA table_info(manifest)")}:
                                raise
                    if key is not None:
                        self._schema_ready.add(key)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def actor(self, db, key, local):
        if key:
            row = db.execute("SELECT name, role FROM reviewer WHERE token=? AND enabled=1", (token_hash(key),)).fetchone()
            if row and row["role"] in ("manager", "reviewer"):
                return dict(row)
        elif local:
            return {"name": "Studio 本机管理员", "role": "manager"}
        raise WorkflowError("请使用 Studio 质检访问密钥登录", 401)

    def catalog(self):
        datasets = {}
        try:
            groups = list(self.groups())
            checks = inspect_groups(groups)
        except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
            raise WorkflowError("共享目录格式异常、不可用或扫描过期，请检查数据源并重新扫描", 409) from exc
        for group in groups:
            check = checks.get(group["id"])
            blocked = bool(check and check["issues"])
            datasets[group["id"]] = {
                "id": group["id"], "name": group.get("name", group.get("task", group["id"])),
                "scenario": group.get("scenario", ""), "task": group.get("task", ""), "source": group.get("source"),
                "date": group.get("date"),
                "kind": group.get("kind", "episodes"),
                "samples": group.get("samples", []),
                "registration": {k: v for k, v in check.items() if k != "episodes"} if check else None,
                "episodes": {} if blocked else {row["id"]: row for row in group["episodes"] if row.get("views")},
            }
        return datasets

    @staticmethod
    def apply_scenarios(db, catalog):
        # Install this table only when a manager first writes a classification.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archive_scenario'").fetchone():
            return
        for row in db.execute("SELECT dataset, revision, scenario FROM archive_scenario"):
            info = catalog.get(row["dataset"])
            if info and (info["registration"] or {}).get("revision") == row["revision"]:
                info["scenario"] = row["scenario"]

    @staticmethod
    def audit(db, actor, action, detail):
        db.execute("INSERT INTO event(actor,action,detail,at) VALUES(?,?,?,?)", (actor, action, detail, timestamp()))

    def state(self, db, actor, catalog, dataset, session):
        info = catalog.get(dataset, {"episodes": {}})
        rows = db.execute("""
            SELECT w.*, c.actor AS reviewed_by, c.verdict, c.reason, c.note, c.at AS reviewed_at
            FROM work w LEFT JOIN conclusion c ON c.task=w.id WHERE w.dataset=? ORDER BY w.id DESC
        """, (dataset,)).fetchall()
        known = {row["id"]: dict(row) for row in rows}
        requests = [dict(row) for row in db.execute("""
            SELECT r.*, w.episode, w.version FROM reconsideration r
            JOIN work w ON r.task=w.id WHERE w.dataset=? ORDER BY r.id DESC
        """, (dataset,))]
        manager = actor["role"] == "manager"
        tasks = []
        for row in known.values():
            if not manager and row["reviewer"] != actor["name"]:
                continue
            episode = info["episodes"].get(row["episode"])
            current = bool(episode and episode["fingerprint"] == row["fingerprint"])
            holder = row.pop("holder")
            expires = row.pop("expires")
            row["current"] = current
            row["expires"] = expires if holder and expires > time.time() else None
            row["mine"] = bool(row["expires"] and holder == session)
            tasks.append(row)
        batches = {}
        for episode in info["episodes"].values():
            batch = episode.get("batchId") or dataset
            counts = batches.setdefault(batch, {"id": batch, "name": episode.get("batchName") or info["name"], "episodes": 0})
            counts["episodes"] += 1
        manifests = [dict(row) for row in db.execute(
            "SELECT id,actor,dataset,format,entries,at,scope FROM manifest WHERE dataset=? ORDER BY id DESC", (dataset,)
        )] if manager else []
        assigned = dict(db.execute("SELECT dataset, COUNT(*) FROM work WHERE reviewer=? AND status='assigned' GROUP BY dataset", (actor["name"],)))
        stages = lifecycle.overview(db, catalog) if manager else {}
        learning = self.evidence.summary(info) if self.evidence else {"status":"missing","qualified":False}
        evidence_index = self.evidence.index(dataset) if self.evidence and learning["status"] == "current" else None
        admission = self.evidence.admission(info, learning) if manager and self.evidence and hasattr(self.evidence, "admission") else None
        if admission:
            admission = {**admission, "submissions": [dict(row) for row in db.execute(
                "SELECT * FROM admission_note WHERE dataset=? AND source=? ORDER BY id DESC",
                (dataset, admission["sourceSha256"]))]}
        return {
            "admission": admission, "learning": learning,
            "frameEpisodes": [{"episode": int(i), "frames": row["frames"], "flags": row["flags"]}
                              for i,row in evidence_index["episodes"].items()] if manager and evidence_index else [],
            "actor": actor, "datasets": [
                {**{key: value for key, value in item.items() if key not in {"episodes", "source", "samples", "registration"}},
                 **({"sampleLabels": [row["label"] for row in item["samples"]]} if item["kind"] == "images" else {}),
                 **stages.get(item["id"], {}),
                 "episodeCount": len(item["episodes"]), "assigned": assigned.get(item["id"], 0)}
                for item in catalog.values()
            ],
            "registration": info.get("registration"),
            "progress": progress(tasks, requests, len(info["episodes"])) if manager and dataset in catalog else None,
            "batches": list(batches.values()), "tasks": tasks,
            "requests": requests if manager else [row for row in requests if row["requester"] == actor["name"]],
            "people": [dict(row) for row in db.execute("SELECT name,role,enabled FROM reviewer ORDER BY name")] if manager else [],
            "audit": [dict(row) for row in db.execute("SELECT * FROM event ORDER BY id DESC LIMIT 100")] if manager else [],
            "manifests": manifests, "candidates": len(self.entries(db, info, learning)) if dataset else 0,
            "reasons": REASONS,
        }

    def detail(self, db, actor, catalog, dataset, identity):
        task = self.task(db, dataset, identity)
        if actor["role"] != "manager" and task["reviewer"] != actor["name"]:
            raise WorkflowError("该回合未派发给当前审核员", 403)
        episode = catalog[dataset]["episodes"].get(task["episode"])
        current = bool(episode and episode["fingerprint"] == task["fingerprint"])
        history = [dict(row) for row in db.execute("""
            SELECT w.version,c.* FROM work w JOIN conclusion c ON c.task=w.id
            WHERE w.dataset=? AND w.episode=? AND w.fingerprint=? ORDER BY w.version DESC
        """, (dataset, task["episode"], task["fingerprint"]))]
        views = {}
        if current:
            for camera, view in episode["views"].items():
                views[camera] = {key: view[key] for key in ("preview", "start", "end") if key in view}
        return {
            "current": current, "episode": task["episode"], "fingerprint": task["fingerprint"], "views": views, "history": history, "technical": episode.get("technical", "pending") if current else "pending",
            "issues": episode.get("issues", []) if current else [], "initial": episode.get("verdict", "pending") if current else "pending",
            "note": episode.get("note", "") if current else "", "frames": episode.get("frames") if current else None,
        }

    @staticmethod
    def task(db, dataset, identity):
        row = db.execute("SELECT * FROM work WHERE dataset=? AND id=?", (dataset, identity)).fetchone()
        if row is None:
            raise WorkflowError("任务不存在", 404)
        return row

    def change(self, db, actor, catalog, dataset, session, body):
        action = body["action"]
        name = actor["name"]
        manager = actor["role"] == "manager"
        if not manager and action not in {"claim", "release", "submit", "request"}:
            raise WorkflowError("需要质检主管权限", 403)
        if action == "person":
            person = required_text(body, "name", 80)
            role = body["role"]
            if role not in {"reviewer", "manager", "collector"} or person == "Studio 本机管理员":
                raise WorkflowError("账号或角色无效")
            if role == "collector" and db.execute(
                    "SELECT 1 FROM work WHERE reviewer=? AND status='assigned'", (person,)).fetchone():
                raise WorkflowError("请先转派该账号正在审核的任务", 409)
            if person == name:
                raise WorkflowError("请由其他主管或本机管理员重新签发当前账号", 409)
            key = secrets.token_urlsafe(32)
            db.execute("""INSERT INTO reviewer(name,role,token,enabled) VALUES(?,?,?,1)
                ON CONFLICT(name) DO UPDATE SET role=excluded.role,token=excluded.token,enabled=1""",
                       (person, role, token_hash(key)))
            db.execute("UPDATE work SET holder=NULL, expires=NULL WHERE reviewer=?", (person,))
            self.audit(db, name, "签发访问密钥", person)
            return {"key": key}
        if action == "disable":
            person = required_text(body, "name", 80)
            if person == name or not db.execute("UPDATE reviewer SET enabled=0 WHERE name=? AND enabled=1", (person,)).rowcount:
                raise WorkflowError("无法停用此账号")
            db.execute("UPDATE work SET holder=NULL, expires=NULL WHERE reviewer=?", (person,))
            self.audit(db, name, "停用账号", person)
            return {}
        info = catalog.get(dataset)
        if not info:
            raise WorkflowError("请先选择已登记数据集")
        check = info.get("registration")
        if check and check["issues"]:
            raise WorkflowError("共享索引未通过检查，请重新扫描后再操作", 409)
        if "registrationRevision" in body and (not check or check["revision"] != body["registrationRevision"]):
            raise WorkflowError("登记版本已变化，请刷新后再操作", 409)
        if action == "archive-scenario":
            key = dataset.removeprefix(archive_store.PREFIX)
            if (not dataset.startswith(archive_store.PREFIX) or not archive_store.KEY.fullmatch(key)
                    or not check or body.get("registrationRevision") != check["revision"]
                    or body.get("previous") != info["scenario"]):
                raise WorkflowError("归档或场景版本已变化，请刷新", 409)
            scene = required_text(body, "scenario", 80)
            if "\n" in scene:
                raise WorkflowError("场景名称不能换行")
            db.execute("""CREATE TABLE IF NOT EXISTS archive_scenario(
                dataset TEXT, revision TEXT, scenario TEXT NOT NULL, PRIMARY KEY(dataset,revision))""")
            db.execute("INSERT OR REPLACE INTO archive_scenario VALUES(?,?,?)", (dataset, check["revision"], scene))
            self.audit(db, name, "归档场景分类", json.dumps(
                {"dataset": dataset, "revision": check["revision"], "before": info["scenario"], "after": scene},
                ensure_ascii=False))
            return {}
        if action == "admission-note":
            learning = self.evidence.summary(info) if self.evidence else {}
            dossier = self.evidence.admission(info, learning) if self.evidence else None
            if not dossier:
                raise WorkflowError("当前数据版本没有可登记的训练准入档案", 409)
            if body.get("source") != dossier["sourceSha256"]:
                raise WorkflowError("原始数据版本已变化，请刷新档案", 409)
            kind = body.get("kind")
            if kind not in {item["kind"] for item in dossier["findings"]}:
                raise WorkflowError("证据类别无效")
            reference = required_text(body, "reference", 400)
            note = required_text(body, "note", 1000)
            action_source = body.get("actionSource") if kind == "action" else None
            if kind == "action" and action_source not in {"policy-request", "driver-target"}:
                raise WorkflowError("请选择训练部署的动作接口")
            db.execute("INSERT INTO admission_note(dataset,source,kind,reference,note,action_source,actor,at) VALUES(?,?,?,?,?,?,?,?)",
                       (dataset,dossier["sourceSha256"],kind,reference,note,action_source,name,timestamp()))
            self.audit(db, name, "登记训练准入证据", f"{dataset} · {kind}")
            return {}
        if action == "plan":
            batch = required_text(body, "batch", 300)
            mode, scope = body["mode"], body["scope"]
            if mode not in {"full","count","percent"} or scope not in {"all","pending"}:
                raise WorkflowError("派发模式无效")
            existing = {(row["episode"], row["fingerprint"]) for row in db.execute(
                "SELECT episode,fingerprint FROM work WHERE dataset=?", (dataset,)
            )}
            candidates = [e for e in sorted(info["episodes"].values(), key=lambda e: e["id"])
                          if (e.get("batchId") or dataset) == batch and (e["id"],e["fingerprint"]) not in existing
                          and (scope == "all" or e.get("verdict","pending") == "pending")]
            count = len(candidates)
            if mode != "full":
                amount = int(body["amount"])
                if not 1 <= amount <= (100 if mode == "percent" else 50000):
                    raise WorkflowError("抽检数量或百分比超出范围")
                count = min(count, amount) if mode == "count" else (count * amount + 99) // 100
            if not count:
                raise WorkflowError("所选范围没有可派发的新回合")
            chosen = [candidates[(2 * i + 1) * len(candidates) // (2 * count)] for i in range(count)]
            db.executemany("INSERT INTO work(dataset,episode,fingerprint,batch,version,plan,status) VALUES(?,?,?,?,1,?,'queued')",
                           [(dataset, e["id"], e["fingerprint"], batch, mode) for e in chosen])
            self.audit(db, name, "生成派发计划", f"{dataset} · {batch} · {count} 条")
            return {"count": count}
        if action in {"assign", "transfer"}:
            people = body["people"]
            if not isinstance(people, list) or not people or len(people) != len(set(people)):
                raise WorkflowError("请选择审核员")
            for person in people:
                if not db.execute("SELECT 1 FROM reviewer WHERE name=? AND enabled=1 AND role IN ('manager','reviewer')", (person,)).fetchone():
                    raise WorkflowError("审核员不存在或已停用")
            if action == "assign":
                rows = db.execute("SELECT id,episode,fingerprint FROM work WHERE dataset=? AND batch=? AND status='queued' ORDER BY id",
                                  (dataset, body["batch"]))
            else:
                old = self.task(db, dataset, body["task"])
                if old["status"] != "assigned" or (old["expires"] or 0) > time.time() or len(people) != 1:
                    raise WorkflowError("仅可转派尚未持锁的已派发任务", 409)
                rows = [old]
            ids = [r["id"] for r in rows if self.current(info, r)]
            if not ids:
                raise WorkflowError("没有可派发的当前版本任务")
            db.executemany("UPDATE work SET status='assigned',reviewer=?,holder=NULL,expires=NULL WHERE id=?",
                           [(people[i % len(people)], identity) for i, identity in enumerate(ids)])
            self.audit(db, name, "批量派发" if action == "assign" else "转派", f"{dataset} · {len(ids)} 条 · {', '.join(people)}")
            return {"count": len(ids)}
        if action == "decide":
            self.decide(db, name, info, dataset, body)
            return {}
        if action == "export":
            kind = body["format"]
            if kind not in {"json", "csv", "jsonl"}:
                raise WorkflowError("导出格式无效")
            scope = body.get("scope", "candidates")
            if scope not in {"candidates","training"}:
                raise WorkflowError("清单范围无效")
            learning = self.evidence.summary(info) if self.evidence else {"status":"missing","qualified":False}
            if scope == "training" and not learning["qualified"]:
                raise WorkflowError("当前批次没有通过且与原始数据版本一致的 Learning 核验，无法导出正式训练清单", 409)
            entries = self.entries(db, info, learning)
            if body.get("snapshot") is not None:
                expected = body["snapshot"]
                current = self.snapshot(db, actor, info)
                if not isinstance(expected, str) or expected != current["snapshot_sha256"]:
                    raise WorkflowError("审核快照已过期，请重新生成后再导出", 409)
            if not entries:
                raise WorkflowError("当前没有符合条件的审核候选")
            identity = db.execute("INSERT INTO manifest(actor,dataset,format,entries,payload,at,scope) VALUES(?,?,?,?,?,?,?)",
                                  (name,dataset,kind,len(entries),json.dumps(entries,ensure_ascii=False),timestamp(),scope)).lastrowid
            self.audit(db, name, "生成正式训练清单" if scope == "training" else "生成训练候选清单", f"{dataset} · #{identity} · {len(entries)} 条")
            return {"manifest": identity}
        task = self.task(db, dataset, body["task"])
        if not self.current(info, task):
            raise WorkflowError("目录中的回合版本已变化，请刷新", 409)
        if action == "recall":
            if task["status"] != "assigned" or (task["expires"] or 0) > time.time():
                raise WorkflowError("仅可撤回尚未持锁的已派发任务", 409)
            db.execute("UPDATE work SET status='queued',reviewer=NULL,holder=NULL,expires=NULL WHERE id=?", (task["id"],))
        elif action == "request":
            if task["status"] != "done" or task["reviewer"] != name and not manager:
                raise WorkflowError("完成审核后才能申请复审", 403)
            if db.execute("SELECT 1 FROM work WHERE previous=?", (task["id"],)).fetchone():
                raise WorkflowError("已有后续复审版本", 409)
            if db.execute("SELECT 1 FROM reconsideration WHERE task=? AND status='pending'", (task["id"],)).fetchone():
                raise WorkflowError("已有待审批的申请", 409)
            db.execute("INSERT INTO reconsideration(task,requester,reason,at,status) VALUES(?,?,?,?,'pending')",
                       (task["id"],name,required_text(body,"note",1000),timestamp()))
        else:
            self.review(db, actor, task, session, body)
        if action != "claim" or task["holder"] != session or (task["expires"] or 0) <= time.time():
            self.audit(db, name, {"claim":"认领质检","release":"释放审核锁","submit":"提交质检",
                                  "request":"申请复审","recall":"撤回任务"}[action], f"{dataset} · 回合 {task['episode']} · v{task['version']}")
        return {}

    @staticmethod
    def current(info, task):
        row = info["episodes"].get(task["episode"])
        return bool(row and row["fingerprint"] == task["fingerprint"])

    def review(self, db, actor, task, session, body):
        action = body["action"]
        if task["status"] != "assigned" or task["reviewer"] != actor["name"]:
            raise WorkflowError("仅派发给你的有效任务可以提交审核", 403)
        locked = (task["expires"] or 0) > time.time()
        mine = locked and task["holder"] == session
        identity = task["id"]
        if action == "claim":
            if locked and not mine:
                raise WorkflowError("本任务由另一个会话持锁", 409)
            db.execute("UPDATE work SET holder=?,expires=? WHERE id=?", (session,time.time()+LEASE_SECONDS,identity))
            return
        if not mine:
            raise WorkflowError("审核锁已失效或由另一个会话持有，请重新认领", 409)
        if action == "submit":
            verdict = body["verdict"]
            note = required_text(body, "note", 1000)
            reason = body.get("reason", "")
            if verdict not in {"pass","fail","pending"} or reason not in {"", *REASONS} or verdict == "fail" and not reason:
                raise WorkflowError("失败结论需要选择有效的主原因码")
            db.execute("INSERT INTO conclusion VALUES(?,?,?,?,?,?)", (identity,actor["name"],verdict,reason,note,timestamp()))
            db.execute("UPDATE work SET status='done' WHERE id=?", (identity,))
        elif action != "release":
            raise WorkflowError("未知操作", 404)
        db.execute("UPDATE work SET holder=NULL,expires=NULL WHERE id=?", (identity,))

    def decide(self, db, name, info, dataset, body):
        result = body["decision"]
        if result not in {"approved", "rejected"}:
            raise WorkflowError("无效的审批结论")
        request = db.execute("SELECT * FROM reconsideration WHERE id=? AND status='pending'", (body["request"],)).fetchone()
        if not request:
            raise WorkflowError("申请已经处理或不存在", 409)
        task = self.task(db, dataset, request["task"])
        if result == "approved" and not self.current(info, task):
            raise WorkflowError("回合版本已变化，无法重开旧版本", 409)
        note = required_text(body, "note", 1000)
        next_task = None
        if result == "approved":
            next_task = db.execute("""INSERT INTO work(dataset,episode,fingerprint,batch,version,plan,status,previous)
                VALUES(?,?,?,?,?,'recheck','queued',?)""",
                (dataset,task["episode"],task["fingerprint"],task["batch"],task["version"]+1,task["id"])).lastrowid
        db.execute("UPDATE reconsideration SET status=?,decided_by=?,decision_note=?,decided_at=?,next_task=? WHERE id=?",
                   (result,name,note,timestamp(),next_task,request["id"]))
        self.audit(db, name, "批准复审" if next_task else "驳回复审", f"{dataset} · 回合 {task['episode']} · {note}")

    @staticmethod
    def entries(db, info, learning):
        if not info.get("scenario"):
            return []
        entries = []
        rows = db.execute("""
            SELECT w.*, c.verdict, c.actor, c.at, c.note, c.reason FROM work w JOIN conclusion c ON c.task=w.id
            WHERE w.dataset=? AND c.verdict='pass'
            AND NOT EXISTS (SELECT 1 FROM work n WHERE n.previous=w.id)
            AND NOT EXISTS (SELECT 1 FROM reconsideration r WHERE r.task=w.id AND r.status='pending')
            ORDER BY w.episode
        """, (info["id"],))
        for row in rows:
            episode = info["episodes"].get(row["episode"])
            if not episode or episode["fingerprint"] != row["fingerprint"] or (episode.get("technical") == "fail" or episode.get("technical") != "pass" and learning["status"] != "current"):
                continue
            entries.append({
                "dataset": info["id"], "scenario": info["scenario"], "task": info["task"], "batch": row["batch"],
                "episode": row["episode"], "source_episode": episode.get("sourceId", episode.get("sourceEpisode")), "fingerprint": row["fingerprint"],
                "review_task": row["id"], "review_version": row["version"], "reviewer": row["actor"],
                "verdict": row["verdict"], "reviewed_at": row["at"], "reason": row["reason"], "note": row["note"],
                "structural_check": "pass", "training_admission": "qualified" if learning["qualified"] else "pending",
                "learning_status": learning["result"] if learning["status"] == "current" else learning["status"],
                "learning_report_sha256": learning.get("reportSha256") if learning["status"] == "current" else None,
                "source_sha256": learning.get("sourceSha256") if learning["status"] == "current" else None,
                "annotation_status": "unverified",
                "frames": episode.get("frames"), "views": episode["views"],
            })
        return entries

    @staticmethod
    def snapshot_digest(document):
        content = {key: value for key, value in document.items()
                   if key not in {"generated_at", "generated_by", "snapshot_sha256"}}
        return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False,
                                         separators=(",", ":"), allow_nan=False).encode()).hexdigest()

    def snapshot(self, db, actor, info):
        learning = self.evidence.summary(info) if self.evidence else {"status": "missing", "qualified": False}
        entries = self.entries(db, info, learning)
        entry_tasks = {entry["review_task"]: entry for entry in entries}
        evidence = {
            "status": learning.get("status"), "qualified": bool(learning.get("qualified")),
            "result": learning.get("result") if learning.get("status") == "current" else None,
            "source_sha256": learning.get("sourceSha256") if learning.get("status") == "current" else None,
            "report_sha256": learning.get("reportSha256") if learning.get("status") == "current" else None,
        }
        rows = db.execute("""
            SELECT w.*, c.actor AS reviewed_by, c.verdict, c.reason, c.note AS review_note, c.at AS reviewed_at
            FROM work w LEFT JOIN conclusion c ON c.task=w.id
            WHERE w.dataset=? ORDER BY w.episode, w.version, w.id
        """, (info["id"],)).fetchall()
        tasks = {}
        for row in rows:
            tasks.setdefault(row["episode"], []).append(dict(row))
        pending = {row["task"] for row in db.execute("""
            SELECT r.task FROM reconsideration r JOIN work w ON r.task=w.id
            WHERE r.status='pending' AND w.dataset=?
        """, (info["id"],))}
        episodes, exclusions, candidates = [], {}, 0
        for identity in sorted(info["episodes"]):
            episode = info["episodes"][identity]
            related = tasks.get(identity, [])
            matching = [task for task in related if task["fingerprint"] == episode["fingerprint"]]
            stale = [task for task in related if task["fingerprint"] != episode["fingerprint"]]
            latest = matching[-1] if matching else None
            reasons = [] if info.get("scenario") else ["dataset_scenario_missing"]
            entry, verdict = None, None
            if latest is None:
                status = "source_changed" if stale else "unreviewed"
                reasons.insert(0, status)
                if stale:
                    reasons.append("stale_review_task")
            else:
                verdict = latest["verdict"]
                entry = entry_tasks.get(latest["id"]) if verdict == "pass" else None
                if latest["id"] in pending:
                    status = "reconsideration_pending"
                    reasons.insert(0, "reconsideration_pending")
                elif latest["status"] != "done" or verdict is None:
                    status = latest["status"] if latest["status"] in ("queued", "assigned") else "review_pending"
                    reasons.insert(0, "review_pending")
                elif verdict == "fail":
                    status = "failed"
                    reasons.insert(0, "review_failed")
                elif verdict == "pending":
                    status = "pending"
                    reasons.insert(0, "verdict_pending")
                elif entry is not None:
                    status = "passed"
                else:
                    status = "passed"
                    if episode.get("technical") == "fail":
                        reasons.insert(0, "technical_failed")
                    elif episode.get("technical") != "pass" and learning.get("status") != "current":
                        reasons.insert(0, "technical_pending")
                        reasons.append("learning_not_current")
                    elif "dataset_scenario_missing" not in reasons:
                        reasons.insert(0, "not_eligible")
                if stale and "reconsideration_pending" not in reasons:
                    reasons.append("stale_review_task")
            if entry is not None:
                reasons = []
                candidates += 1
            primary = reasons[0] if reasons else None
            if primary:
                exclusions[primary] = exclusions.get(primary, 0) + 1
            episodes.append({
                "episode": identity,
                "source_batch": episode.get("sourceBatch") or episode.get("batchId") or info["id"],
                "source_episode": episode.get("sourceId", episode.get("sourceEpisode", identity)),
                "fingerprint": episode["fingerprint"], "frames": episode.get("frames"),
                "views": sorted(episode.get("views") or {}),
                "review_task": latest["id"] if latest else None,
                "review_version": latest["version"] if latest else None,
                "verdict": verdict, "status": status,
                "reviewed_by": latest["reviewed_by"] if latest else None,
                "reviewed_at": latest["reviewed_at"] if latest else None,
                "exclusion_reason": primary, "exclusion_reasons": reasons,
                "evidence": dict(evidence),
            })
        check = info.get("registration") or {}
        document = {
            "schema": "studio.review-snapshot.v1", "dataset": info["id"],
            "scenario": info.get("scenario"), "task": info.get("task"),
            "source": info.get("source"),
            "source_batches": sorted({row["source_batch"] for row in episodes}),
            "catalog_revision": check.get("revision"), "batch_id": check.get("batchId"),
            "generated_at": timestamp(), "generated_by": actor["name"],
            "evidence": dict(evidence),
            "counts": {"total": len(episodes), "candidates": candidates,
                       "excluded": len(episodes) - candidates,
                       "exclusions": dict(sorted(exclusions.items()))},
            "episodes": episodes, "candidates": entries,
            "reconciliation": {"entries": len(entries), "snapshot_candidates": candidates,
                               "consistent": len(entries) == candidates},
        }
        document["snapshot_sha256"] = self.snapshot_digest(document)
        return document

    def download(self, db, actor, identity):
        if actor["role"] != "manager":
            raise WorkflowError("需要质检主管权限", 403)
        row = db.execute("SELECT * FROM manifest WHERE id=?", (identity,)).fetchone()
        if row is None:
            raise WorkflowError("清单不存在", 404)
        entries = json.loads(row["payload"])
        if row["scope"] == "training":
            catalog = self.catalog()
            self.apply_scenarios(db, catalog)
            info = catalog.get(row["dataset"], {})
            learning = self.evidence.summary(info) if self.evidence else {"qualified":False}
            if not learning["qualified"]:
                raise WorkflowError("正式清单关联的 Learning 核验已失效", 409)
            current = {entry["review_task"]: entry for entry in self.entries(db, info, learning)}
            if any(current.get(entry["review_task"]) != entry for entry in entries):
                raise WorkflowError("正式清单中的数据或审查版本已变化，请重新导出", 409)
        kind = row["format"]
        if kind == "json":
            content = json.dumps({"schema":"studio.training-manifest.v1" if row["scope"] == "training" else "studio.review-candidates.v1", "generated_at":row["at"], "entries":entries},
                                 ensure_ascii=False, indent=2)
        elif kind == "jsonl":
            content = "\n".join(json.dumps(entry, ensure_ascii=False) for entry in entries)
        else:
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=list(entries[0]))
            writer.writeheader()
            for entry in entries:
                entry["views"] = json.dumps(entry["views"], ensure_ascii=False)
                for key, value in entry.items():
                    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                        entry[key] = "'" + value
                writer.writerow(entry)
            content = output.getvalue()
        return f"studio-review-{row['scope']}-{identity}.{kind}", (content + "\n").encode()

    def handle(self, operation, *, key, local, session, dataset="", body=None, identity=None, episode=None, camera=None):
        with closing(self.connect()) as db, db:
            actor = self.actor(db, key, local)
            if operation == "admission-source":
                if actor["role"] != "manager":
                    raise WorkflowError("需要质检主管权限", 403)
                info = self.catalog().get(dataset, {})
                summary = self.evidence.summary(info) if self.evidence else {}
                if not self.evidence or not self.evidence.admission(info, summary):
                    raise WorkflowError("当前源数据没有可验证的证据归档", 404)
                payload = self.evidence.admission_source(camera)
                if not payload:
                    raise WorkflowError("原始记录不存在", 404)
                return payload
            if operation == "download":
                return self.download(db, actor, identity)
            catalog = self.catalog()
            if operation == "image-media":
                info = catalog.get(dataset, {})
                samples = info.get("samples", []) if info.get("kind") == "images" else []
                if identity is None or not 0 <= identity < len(samples) or camera not in {"image", "mask", "colored-mask"}:
                    raise WorkflowError("找不到这张图像或掩码", 404)
                return samples[identity]["image" if camera == "image" else "mask"]
            if operation in {"frame", "frame-media"}:
                if dataset not in catalog or not self.evidence:
                    raise WorkflowError("当前数据集没有帧级证据", 404)
                if identity is not None:
                    task = self.task(db, dataset, identity)
                    if task["reviewer"] != actor["name"] and actor["role"] != "manager":
                        raise WorkflowError("该回合未指派给当前审核员", 403)
                    if not self.current(catalog[dataset], task):
                        raise WorkflowError("回合已更新，请打开当前版本", 409)
                    episode = task["episode"]
                elif actor["role"] != "manager":
                    raise WorkflowError("请从你的质检任务打开回合", 403)
                if operation == "frame":
                    result = self.evidence.episode(catalog[dataset], episode, signals=True)
                else:
                    result = self.evidence.clip(catalog[dataset], episode, camera)
                if result is None:
                    raise WorkflowError("当前回合没有已验证的帧级证据", 404)
                return result
            if operation == "detail":
                return self.detail(db, actor, catalog, dataset, identity)
            if operation == "snapshot":
                if actor["role"] != "manager":
                    raise WorkflowError("需要质检主管权限", 403)
                # Every SELECT for one snapshot must observe the same database state.
                db.execute("BEGIN")
                try:
                    self.apply_scenarios(db, catalog)
                    info = catalog.get(dataset)
                    if not info:
                        raise WorkflowError("请先选择已登记数据集", 404)
                    check = info.get("registration")
                    if check and check["issues"]:
                        raise WorkflowError("共享索引未通过检查，请重新扫描后再操作", 409)
                    result = self.snapshot(db, actor, info)
                    db.commit()
                    return result
                except Exception:
                    db.rollback()
                    raise
            if operation == "state":
                self.apply_scenarios(db, catalog)
                return self.state(db, actor, catalog, dataset, session)
            db.execute("BEGIN IMMEDIATE")
            actor = self.actor(db, key, local)
            self.apply_scenarios(db, catalog)
            return self.change(db, actor, catalog, dataset, session, body)
