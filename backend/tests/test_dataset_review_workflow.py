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
