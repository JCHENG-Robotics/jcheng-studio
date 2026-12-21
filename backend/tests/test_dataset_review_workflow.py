from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import time

import pytest

from app.dataset_review.workflow import Workflow, WorkflowError


@pytest.fixture
def review(tmp_path):
    episode = {"id": 0, "fingerprint": "r1", "technical": "pass", "frames": 10, "views": {"top": {"path": "clip.mp4"}}}
    workflow = Workflow(tmp_path / "test.sqlite3", lambda: [
        {"id": "tray", "scenario": "实验室", "task": "放置托盘", "episodes": [episode]}
    ])

    def call(action, key="", local=True, tab="manager", **fields):
        return workflow.handle("action", session=tab, dataset="tray", local=local, key=key, body={"action": action, **fields})

    def state(key="", tab="manager", local=True):
        return workflow.handle("state", session=tab, dataset="tray", key=key, local=local)

    a = call("person", name="审核甲", role="reviewer")["key"]
    b = call("person", name="审核乙", role="reviewer")["key"]
    call("plan", batch="tray", mode="percent", scope="all", amount=35)
    call("assign", batch="tray", people=["审核甲"])
    return workflow, episode, call, state, a, b


def test_dispatch_claim_expiry_and_audit(review):
    workflow, _, call, state, key, unrelated = review
    task = state(key=key, local=False)["tasks"][0]["id"]
    assert state(key=unrelated, local=False)["tasks"] == []
    with pytest.raises(WorkflowError, match="需要质检主管权限"):
        call("recall", key=key, task=task)
    with pytest.raises(WorkflowError, match="仅派发"):
        call("claim", key=unrelated, task=task)
    with pytest.raises(WorkflowError, match="请重新认领"):
        call("submit", key=key, task=task, verdict="pass", note="未领锁")

    def claim(tab):
        try:
            call("claim", key=key, tab=tab, task=task)
            return tab
        except WorkflowError as exc:
            assert exc.status == 409

    with ThreadPoolExecutor(2) as threads:
        winners = set(threads.map(claim, ["a", "b"])) - {None}
    assert len(winners) == 1
    with pytest.raises(WorkflowError, match="尚未持锁"):
        call("transfer", task=task, people=["审核乙"])
    with closing(workflow.connect()) as db, db:
        db.execute("UPDATE work SET expires=?", (time.time() - 1,))
    call("transfer", task=task, people=["审核乙"])
    assert state(key=key)["tasks"] == []
    assert state(key=unrelated)["tasks"][0]["status"] == "assigned"
    assert any(row["action"] == "转派" for row in state()["audit"])
    with pytest.raises(WorkflowError, match="访问密钥"):
        state(local=False)


def test_rereview_and_reproducible_candidate_exports(review):
    workflow, episode, call, state, key, _ = review
    task = state()["tasks"][0]["id"]
    call("claim", key=key, task=task)
    with pytest.raises(WorkflowError, match="主原因码"):
        call("submit", key=key, task=task, verdict="fail", note="证据")
    call("submit", key=key, task=task, verdict="pass", note="任务完成")
    assert state()["candidates"] == 1
    exports = {kind: call("export", format=kind)["manifest"] for kind in ("json", "csv", "jsonl")}

    def download(kind):
        return workflow.handle("download", local=True, key="", session="", identity=exports[kind])

    _, generated = download("json")
    entry = json.loads(generated)["entries"][0]
    assert entry["review_version"] == 1 and entry["training_admission"] == "pending"
    assert b"annotation_status" in download("csv")[1]
    assert json.loads(download("jsonl")[1])["fingerprint"] == "r1"
    call("request", key=key, task=task, note="请补看俯视和夹爪")
    assert state()["candidates"] == 0
    assert state()["progress"]["approval"] == 1 and state()["progress"]["done"] == 0
    assert state(key=key)["progress"] is None
    request = state()["requests"][0]["id"]
    with pytest.raises(WorkflowError, match="需要质检主管权限"):
        call("decide", key=key, request=request, decision="approved", note="同意")
    call("decide", request=request, decision="approved", note="复核原片")
    assert state()["progress"]["requeued"] == 1 and sum(state()["progress"].values()) == 1
    queued = state()["tasks"][0]
    assert (queued["version"], queued["previous"], queued["status"]) == (2, task, "queued")
    assert state()["candidates"] == 0
    assert download("json")[1] == generated
    call("assign", batch="tray", people=["审核甲"])
    assert state()["progress"]["rereview"] == 1
    call("claim", key=key, task=queued["id"])
    call("submit", key=key, task=queued["id"], verdict="pass", note="复审通过")
    assert state()["progress"]["done"] == 1 and sum(state()["progress"].values()) == 1
    assert state()["candidates"] == 1
    detail = workflow.handle("detail", local=False, key=key, session="manager", dataset="tray", identity=queued["id"])
    assert [row["version"] for row in detail["history"]] == [2, 1]
    episode["fingerprint"] = "r2"
    assert state()["candidates"] == 0


def test_formal_export_requires_current_learning_and_current_review(review):
    workflow, _, call, state, key, _ = review

    class QualifiedEvidence:
        qualified = False

        def summary(self, info):
            return {"qualified": self.qualified, "status": "current" if self.qualified else "stale",
                    "result": "pass", "sourceSha256": "source", "reportSha256": "reviewed-report"}

        def index(self, dataset):
            return None

    workflow.evidence = evidence = QualifiedEvidence()
    task = state()["tasks"][0]["id"]
    call("claim", key=key, task=task)
    call("submit", key=key, task=task, verdict="pass", note="通过")
    with pytest.raises(WorkflowError, match="无法导出正式训练清单"):
        call("export", format="json", scope="training")
    evidence.qualified = True
    manifest = call("export", format="json", scope="training")["manifest"]

    def download():
        return workflow.handle("download", local=True, key="", session="", identity=manifest)

    payload = json.loads(download()[1])
    assert payload["schema"] == "studio.training-manifest.v1"
    assert payload["entries"][0]["training_admission"] == "qualified"
    evidence.qualified = False
    with pytest.raises(WorkflowError, match="核验已失效"):
        download()
    evidence.qualified = True
    call("request", key=key, task=task, note="重新确认")
    with pytest.raises(WorkflowError, match="数据或审查版本已变化"):
        download()


def test_capture_account_does_not_receive_formal_work(review):
    _, _, call, state, _, _ = review
    collector = call("person", name="采集甲", role="collector")["key"]
    with pytest.raises(WorkflowError):
        state(key=collector, local=False)
    with pytest.raises(WorkflowError, match="请先转派"):
        call("person", name="审核甲", role="collector")
    with pytest.raises(WorkflowError, match="审核员不存在"):
        call("transfer", task=state()["tasks"][0]["id"], people=["采集甲"])
    manager = call("person", name="主管", role="manager")["key"]
    with pytest.raises(WorkflowError, match="本机管理员"):
        call("person", key=manager, name="主管", role="manager")


SNAPSHOT_DATASET = "share38:source:task"
SNAPSHOT_CAMERA = "observation.images.top"


class SnapshotEvidence:
    def summary(self, info):
        return {"qualified": True, "status": "current", "result": "pass",
                "sourceSha256": "c" * 64, "reportSha256": "d" * 64}

    def index(self, dataset):
        return None


@pytest.fixture
def batch(tmp_path):
    def episode(number):
        frames = 4 + number
        return {
            "id": number, "fingerprint": f"{number:02d}" + "a" * 62,
            "technical": "pass", "frames": frames,
            "sourceBatch": "src-1", "sourceEpisode": 10 + number, "batchId": "src-1",
            "views": {SNAPSHOT_CAMERA: {
                "path": f"/source/videos/{SNAPSHOT_CAMERA}/clip.mp4",
                "start": 0.0, "end": frames / 10, "fileStat": [100, 1]}},
        }

    catalog = [{"id": SNAPSHOT_DATASET, "sharedSource": True, "scenario": "lab",
                "task": "tray", "source": "/source",
                "episodes": [episode(0), episode(1)]}]
    workflow = Workflow(tmp_path / "test.sqlite3", lambda: catalog)

    def call(action, key="", local=True, tab="manager", **fields):
        return workflow.handle("action", session=tab, dataset=SNAPSHOT_DATASET,
                               local=local, key=key, body={"action": action, **fields})

    def snapshot(key="", local=True):
        return workflow.handle("snapshot", session="", dataset=SNAPSHOT_DATASET,
                               key=key, local=local)

    def dispatch():
        call("plan", batch="src-1", mode="full", scope="all")
        call("assign", batch="src-1", people=["审核甲"])

    def submit(episode, verdict="pass", note="记录", reason=""):
        tasks = workflow.handle("state", local=True, key="", session="",
                                dataset=SNAPSHOT_DATASET)["tasks"]
        task = next(row for row in tasks if row["episode"] == episode
                    and row["current"] and row["status"] == "assigned")
        call("claim", key=reviewer, task=task["id"])
        call("submit", key=reviewer, task=task["id"], verdict=verdict, note=note, reason=reason)
        return task["id"]

    reviewer = call("person", name="审核甲", role="reviewer")["key"]
    return workflow, catalog, call, snapshot, dispatch, submit, reviewer


def test_snapshot_keeps_unreviewed_rows_and_tracks_pending_to_pass(batch):
    workflow, catalog, call, snapshot, dispatch, submit, reviewer = batch
    workflow.evidence = SnapshotEvidence()
    before = snapshot()
    assert before["schema"] == "studio.review-snapshot.v1"
    assert before["source_batches"] == ["src-1"] and before["catalog_revision"]
    assert before["counts"]["total"] == 2 and before["counts"]["candidates"] == 0
    assert [(row["episode"], row["status"], row["exclusion_reason"]) for row in before["episodes"]] == [
        (0, "unreviewed", "unreviewed"), (1, "unreviewed", "unreviewed")]
    assert before["reconciliation"] == {"entries": 0, "snapshot_candidates": 0, "consistent": True}
    with pytest.raises(WorkflowError, match="主管权限"):
        snapshot(key=reviewer, local=False)

    dispatch()
    task = submit(0)
    after = snapshot()
    assert after["snapshot_sha256"] != before["snapshot_sha256"]
    rows = {row["episode"]: row for row in after["episodes"]}
    assert rows[0]["status"] == "passed" and rows[0]["exclusion_reason"] is None
    assert rows[0]["review_task"] == task and rows[0]["review_version"] == 1
    assert rows[0]["frames"] == 4 and rows[0]["views"] == [SNAPSHOT_CAMERA]
    assert rows[0]["evidence"]["source_sha256"] == "c" * 64
    assert rows[1]["status"] == "assigned" and rows[1]["exclusion_reason"] == "review_pending"
    assert after["counts"] == {"total": 2, "candidates": 1, "excluded": 1,
                               "exclusions": {"review_pending": 1}}
    assert after["reconciliation"] == {"entries": 1, "snapshot_candidates": 1, "consistent": True}
    assert [entry["episode"] for entry in after["candidates"]] == [0]
    assert after["candidates"][0]["review_task"] == task


def test_snapshot_pass_to_reconsideration_pending_excluded(batch):
    _, _, call, snapshot, dispatch, submit, reviewer = batch
    dispatch()
    task = submit(0)
    assert snapshot()["counts"]["candidates"] == 1
    call("request", key=reviewer, task=task, note="复核")
    current = snapshot()
    row = current["episodes"][0]
    assert (row["status"], row["verdict"], row["exclusion_reason"]) == (
        "reconsideration_pending", "pass", "reconsideration_pending")
    assert row["review_task"] == task and row["review_version"] == 1
    assert current["counts"]["candidates"] == 0
    assert current["counts"]["exclusions"]["reconsideration_pending"] == 1
    assert current["reconciliation"]["consistent"] and current["candidates"] == []


def test_snapshot_fail_to_reconsideration_pending_keeps_latest_state(batch):
    _, _, call, snapshot, dispatch, submit, reviewer = batch
    dispatch()
    task = submit(0, verdict="fail", note="动作异常", reason="MOTION")
    failed = snapshot()["episodes"][0]
    assert (failed["status"], failed["verdict"], failed["exclusion_reason"]) == (
        "failed", "fail", "review_failed")
    call("request", key=reviewer, task=task, note="复核失败结论")
    current = snapshot()
    row = current["episodes"][0]
    assert (row["status"], row["verdict"], row["review_task"]) == (
        "reconsideration_pending", "fail", task)
    assert row["exclusion_reason"] == "reconsideration_pending"
    assert current["counts"]["candidates"] == 0


def test_snapshot_reads_one_consistent_database_state(batch, monkeypatch):
    workflow, _, call, snapshot, dispatch, submit, reviewer = batch
    dispatch()
    task = submit(0)
    original = workflow.entries
    fired = []

    def interleaved(db, info, learning):
        entries = original(db, info, learning)
        if not fired:
            fired.append(True)
            call("request", key=reviewer, task=task, note="并发复审请求")
        return entries

    monkeypatch.setattr(workflow, "entries", interleaved)
    result = snapshot()
    row = result["episodes"][0]
    assert (row["status"], row["exclusion_reason"], row["review_version"]) == ("passed", None, 1)
    assert result["counts"]["candidates"] == 1
    assert result["reconciliation"]["consistent"]
    requests = workflow.handle("state", session="", dataset=SNAPSHOT_DATASET,
                               local=True, key="")["requests"]
    assert requests[0]["status"] == "pending"


def test_snapshot_approved_reconsideration_raises_new_queued_version(batch):
    workflow, _, call, snapshot, dispatch, submit, reviewer = batch
    dispatch()
    first = submit(0, verdict="fail", note="旧结论", reason="MOTION")
    call("request", key=reviewer, task=first, note="申请重看")
    request = workflow.handle("state", session="", dataset=SNAPSHOT_DATASET,
                              local=True, key="")["requests"][0]["id"]
    call("decide", request=request, decision="approved", note="同意重审")
    current = snapshot()
    row = current["episodes"][0]
    assert (row["status"], row["verdict"], row["review_version"]) == ("queued", None, 2)
    assert row["review_task"] != first and row["exclusion_reason"] == "review_pending"
    assert current["counts"]["candidates"] == 0
    assert current["reconciliation"]["consistent"]


def test_snapshot_same_episode_changed_source_and_stale_export_blocked(batch):
    workflow, catalog, call, snapshot, dispatch, submit, reviewer = batch
    workflow.evidence = SnapshotEvidence()
    dispatch()
    submit(0)
    old = snapshot()
    assert old["counts"]["candidates"] == 1
    catalog[0]["episodes"][0]["fingerprint"] = "f" * 64
    current = snapshot()
    row = current["episodes"][0]
    assert (row["status"], row["exclusion_reason"], row["review_task"], row["review_version"]) == (
        "source_changed", "source_changed", None, None)
    assert "stale_review_task" in row["exclusion_reasons"]
    assert current["counts"]["candidates"] == 0
    assert current["catalog_revision"] != old["catalog_revision"]
    with pytest.raises(WorkflowError, match="审核快照已过期"):
        call("export", format="json", scope="training", snapshot=old["snapshot_sha256"])


def test_snapshot_export_then_reconsideration_invalidates_old_snapshot(batch):
    workflow, _, call, snapshot, dispatch, submit, reviewer = batch
    workflow.evidence = SnapshotEvidence()
    dispatch()
    task = submit(0)
    first = snapshot()
    manifest = call("export", format="json", scope="training",
                    snapshot=first["snapshot_sha256"])["manifest"]
    call("request", key=reviewer, task=task, note="导出后复核")
    later = snapshot()
    assert later["snapshot_sha256"] != first["snapshot_sha256"]
    assert later["episodes"][0]["status"] == "reconsideration_pending"
    assert later["counts"]["candidates"] == 0
    with pytest.raises(WorkflowError, match="审核快照已过期"):
        call("export", format="json", scope="training", snapshot=first["snapshot_sha256"])
    with pytest.raises(WorkflowError, match="数据或审查版本已变化"):
        workflow.handle("download", local=True, key="", session="", identity=manifest)
    assert snapshot()["snapshot_sha256"] == later["snapshot_sha256"]
