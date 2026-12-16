"""Record human handoffs locally. This module cannot copy, delete or publish recordings."""
from contextlib import closing
import json
import sqlite3

from app.adapters.capture_targets import TARGETS
from app.dataset_review import lifecycle, review_source
from app.dataset_review.registration import catalog_groups, identifier, number
from app.dataset_review.workflow import Workflow, WorkflowError, timestamp, token_hash
from .capture_registry import _read_device


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS intake_request(
        id INTEGER PRIMARY KEY, target TEXT NOT NULL, batch TEXT NOT NULL, revision TEXT NOT NULL,
        source TEXT NOT NULL, state TEXT NOT NULL, requester TEXT NOT NULL, created TEXT NOT NULL,
        dataset TEXT, version TEXT, mapping TEXT, reference TEXT, manager TEXT, confirmed TEXT,
        closed_by TEXT, closed TEXT)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS intake_open ON intake_request(batch,revision)
                  WHERE closed IS NULL""")
    db.execute("""CREATE TABLE IF NOT EXISTS intake_link(
        request INTEGER REFERENCES intake_request(id), source TEXT PRIMARY KEY, dataset TEXT,
        episode INTEGER, fingerprint TEXT, UNIQUE(dataset,episode,fingerprint))""")


def active_batch(clients, target, batch_id, revision):
    if not isinstance(target, str) or target not in TARGETS:
        raise WorkflowError("采集端无效")
    device = _read_device(target, clients.get(target))
    for batch in device["batches"]:
        if batch["batchId"] == batch_id and batch["revision"] == revision:
            if any(row.get("provisional") for row in batch["episodes"]):
                raise WorkflowError("临时编号无法唯一定位原件，请先在采集端完成登记。", 409)
            return batch["episodes"]
    raise WorkflowError("采集端离线、回合已移除或版本已变化，请刷新采集批次。", 409)


def candidates(source, catalog):
    """Frame counts only filter choices. They never establish an identity."""
    result = []
    for dataset, info in catalog.items():
        check = info.get("registration")
        if not check or check["issues"]:
            continue
        rows = sorted(info["episodes"].values(), key=lambda e: e["id"])
        if len(source) == 1:
            choices = [[e] for e in rows if e["frames"] == source[0]["frames"]]
        elif (len(rows) == len(source) and
              [(e["sourceEpisode"], e["frames"]) for e in rows] ==
              [(e["index"], e["frames"]) for e in source]):
            choices = [rows]
        else:
            continue
        for choice in choices:
            result.append({"dataset": dataset, "version": check["revision"], "title": info["name"],
                           "first": choice[0]["id"], "episodes": [e["id"] for e in choice]})
    return result


def read_catalog(workflow):
    try:
        return workflow.catalog()
    except WorkflowError:
        return None


def report(db, actor, workflow):
    result = {"requests": [], "available": True}
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intake_request'").fetchone():
        return result
    manager = actor["role"] == "manager"
    requests = db.execute("""SELECT * FROM intake_request WHERE closed IS NULL
                              AND (? OR requester=?) ORDER BY id DESC""",
                          (manager, actor["name"])).fetchall()
    if not requests:
        return result
    catalog = read_catalog(workflow)
    result["available"] = catalog is not None
    tasks, pending = lifecycle.current_work(db)
    for row in requests:
        source = json.loads(row["source"])
        item = dict(id=row["id"], batchId=row["batch"], revision=row["revision"], target=row["target"],
                    created=row["created"], count=len(source), frames=sum(e["frames"] for e in source),
                    stage="waiting")
        if manager:
            item.update(requester=row["requester"], reference=row["reference"], manager=row["manager"])
        if row["state"] == "linked":
            info = (catalog or {}).get(row["dataset"], {})
            check = info.get("registration") or {}
            if not catalog or check.get("issues") or check.get("revision") != row["version"]:
                item["stage"] = "stale" if catalog is not None else "offline"
            else:
                episodes = {idx: info["episodes"][idx] for idx in json.loads(row["mapping"])}
                item.update(lifecycle.status(tasks[row["dataset"]], pending, episodes))
                if manager:
                    item.update(dataset=row["dataset"], version=row["version"], title=info["name"],
                                episodes=list(episodes))
        elif manager:
            item["choices"] = candidates(source, catalog or {})
        result["requests"].append(item)
    return result


def change(db, actor, workflow, body, source):
    schema(db)
    action, name = body["action"], actor["name"]
    if action == "request":
        batch, revision = body["batchId"], body["revision"]
        previous = db.execute("SELECT id FROM intake_request WHERE batch=? AND revision=? AND closed IS NULL",
                              (batch, revision)).fetchone()
        if previous:
            raise WorkflowError("本版本已有申请，请刷新查看。", 409)
        request = db.execute("""INSERT INTO intake_request(target,batch,revision,source,state,requester,created)
                              VALUES(?,?,?,?,'waiting',?,?)""",
                             (body["target"], batch, revision, json.dumps(source), name, timestamp())).lastrowid
        workflow.audit(db, name, "申请入库", f"#{request} · {body['target']} · {batch} · {revision}")
        return {"id": request}
    if not number(body.get("id")):
        raise WorkflowError("请选择有效申请")
    row = db.execute("SELECT * FROM intake_request WHERE id=? AND closed IS NULL", (body["id"],)).fetchone()
    if not row:
        raise WorkflowError("申请已变更，请刷新。", 409)
    if action == "withdraw":
        if row["state"] != "waiting" or (actor["role"] != "manager" and row["requester"] != name):
            raise WorkflowError("只能撤回有权限的待入库申请。", 403)
    elif actor["role"] != "manager":
        raise WorkflowError("需要主管权限。", 403)
    elif action == "unlink":
        if row["state"] != "linked":
            raise WorkflowError("当前尚未关联数据集。", 409)
        db.execute("DELETE FROM intake_link WHERE request=?", (row["id"],))
    elif action == "confirm":
        ref = body.get("reference")
        if not identifier(ref) or len(ref.strip()) < 3 or not number(body.get("first")):
            raise WorkflowError("请填写可核对的外部入库记录编号并选择对应回合。")
        if row["state"] != "waiting" or (row["batch"], row["revision"], row["target"]) != (
                body["batchId"], body["revision"], body["target"]):
            raise WorkflowError("申请或采集版本已改变。", 409)
        catalog = workflow.catalog()
        choice = next((c for c in candidates(source, catalog)
                       if all(c[k] == body.get(k) for k in ("dataset", "version", "first"))), None)
        if not choice:
            raise WorkflowError("目标版本、编号或帧数不符，请重新核对。", 409)
        dataset, version = choice["dataset"], choice["version"]
        for before, idx in zip(source, choice["episodes"], strict=True):
            after = catalog[dataset]["episodes"][idx]
            db.execute("INSERT INTO intake_link VALUES(?,?,?,?,?)",
                       (row["id"], before["episodeId"], dataset, idx, after["fingerprint"]))
        db.execute("""UPDATE intake_request SET state='linked',dataset=?,version=?,mapping=?,reference=?,
                      manager=?,confirmed=? WHERE id=?""",
                   (dataset, version, json.dumps(choice["episodes"]), ref.strip(), name, timestamp(), row["id"]))
        workflow.audit(db, name, "确认已入库", f"#{row['id']} · {dataset} · {version} · {ref.strip()}")
        return {"id": row["id"]}
    else:
        raise WorkflowError("操作无效")
    db.execute("UPDATE intake_request SET closed_by=?,closed=? WHERE id=?", (name, timestamp(), row["id"]))
    workflow.audit(db, name, "撤回入库申请" if action == "withdraw" else "解除入库关联", f"#{row['id']}")
    return {"id": row["id"]}


def handle(database, clients, actor, key, body=None):
    if actor["role"] not in ("manager", "collector") or not review_source.shared_only():
        raise WorkflowError("当前账号或数据源不支持入库登记。", 403)
    workflow = Workflow(database, lambda: catalog_groups(review_source.read()))
    source = None
    if body is not None:
        if body.get("action") not in ("request", "confirm", "withdraw", "unlink"):
            raise WorkflowError("请选择入库操作。")
        if actor["role"] != "manager" and body["action"] not in ("request", "withdraw"):
            raise WorkflowError("需要主管权限。", 403)
        if body["action"] in ("request", "confirm"):
            source = active_batch(clients, body.get("target"), body.get("batchId"), body.get("revision"))
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE" if body is not None else "BEGIN")
        if not db.execute("SELECT 1 FROM reviewer WHERE token=? AND name=? AND role=? AND enabled",
                          (token_hash(key), actor["name"], actor["role"])).fetchone():
            raise WorkflowError("请重新登录。", 401)
        if body is None:
            return report(db, actor, workflow)
        try:
            return change(db, actor, workflow, body, source)
        except sqlite3.IntegrityError as exc:
            raise WorkflowError("该原件或目标回合已有入库关联，请先核对原记录。", 409) from exc
