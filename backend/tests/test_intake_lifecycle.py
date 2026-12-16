from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.dataset_review import review_source
from app.dataset_review.registration import catalog_groups
from app.dataset_review.workflow import Workflow, WorkflowError
from app.lan.capture_registry import device_report
from app.lan.intake import handle
from app.review_intake.scan import batch_date, route


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_REVIEW_HOST", "lab")
    monkeypatch.setenv("STUDIO_REVIEW_ROOT", "/shared")
    path = tmp_path / "catalog.json"
    monkeypatch.setenv("STUDIO_INTAKE_CATALOG", str(path))
    camera = "observation.images.top"
    view = dict(path=f"/shared/x/videos/{camera}/chunk-000/file-000.mp4", start=0, end=1, fileStat=[1,1])
    rows = [dict(id=i, frames=30+i, fingerprint=str(i+1)*64, sourceBatch="x", batchId="x", sourceEpisode=i,
                 views={camera: view}) for i in range(2)]
    catalog = dict(catalogMode="shared-source-v1", sourceHost="lab", sourceRoot="/shared",
                   scannedAt=datetime.now(timezone.utc).isoformat(),
                   groups=[dict(id="shared", source="/shared/x", scenario="test", episodes=rows)])
    path.write_text(json.dumps(catalog))
    database = tmp_path / "review.db"
    wf = Workflow(database, lambda: catalog_groups(review_source.read()))
    accounts = {}
    for role in ("manager", "collector", "reviewer"):
        name = "test-" + role
        key = wf.handle("action", local=True, session="", key="",
                        body={"action": "person", "name": name, "role": role})["key"]
        accounts[role] = ({"name":name, "role":role}, key)
    saved = [dict(index=0, frames=30, episode_id="stable", batch_id="batch")]
    client = SimpleNamespace(episodes=lambda: dict(ok=True, episodes=saved))
    clients = {"thor": client}

    def call(role="manager", **body):
        return handle(database, clients, *accounts[role], body or None)

    def source():
        batch, = device_report("thor", client)["batches"]
        return dict(target="thor", batchId=batch["batchId"], revision=batch["revision"])
    return SimpleNamespace(call=call, source=source, accounts=accounts, wf=wf, db=database, saved=saved, catalog=catalog, path=path)


def test_approval_requires_exact_versions_and_manual_reference(lab):
    call, source = lab.call, lab.source()
    with pytest.raises(WorkflowError):
        call("reviewer", action="request", **source)
    request = call("collector", action="request", **source)
    assert call("collector")["requests"][0]["stage"] == "waiting"
    assert "choices" not in call("collector")["requests"][0]
    item, = call()["requests"]
    candidate, = item["choices"]
    assert candidate["episodes"] == [0]
    body = dict(action="confirm", **request, **source, version=candidate["version"], dataset="shared", first=0)
    for patch in ({}, {"reference":"doc", "first":1}, {"reference":"doc", "version":"unrelated"}):
        with pytest.raises(WorkflowError):
            call(**{**body, **patch})
    with pytest.raises(WorkflowError):
        call("collector", **body, reference="doc")
    lab.saved[0]["frames"] += 1
    with pytest.raises(WorkflowError):
        call(**body, reference="doc")
    lab.saved[0]["frames"] -= 1
    call(**body, reference="manifest-1")
    public, = call("collector")["requests"]
    assert public["stage"]=="registered" and not {"dataset", "manager", "reference"} & public.keys()
    with closing(sqlite3.connect(lab.db)) as db:
        assert db.execute("SELECT COUNT(*) FROM work").fetchone()[0] == 0
    args = dict(dataset="shared", session="", local=True, key="")
    lab.wf.handle("action", **args, body=dict(action="plan", batch="x", scope="all", mode="full"))
    status = lab.wf.handle("state", **args)
    assert status["datasets"][0]["stage"] == call()["requests"][0]["stage"] == "queued"
    assert status["progress"]["queued"] == 2 and call()["requests"][0]["progress"]["queued"] == 1
    lab.catalog["groups"][0]["episodes"][0]["fingerprint"]="b"*64
    lab.path.write_text(json.dumps(lab.catalog))
    assert call()["requests"][0]["stage"] == "stale"
    assert "dataset" not in call()["requests"][0]
    lab.path.unlink()
    assert call()["requests"][0]["stage"] == "offline"
    call(action="unlink", **request)
    assert not call()["requests"]
    with closing(sqlite3.connect(lab.db)) as db:
        assert db.execute("SELECT COUNT(*) FROM work").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM intake_link").fetchone()[0] == 0
        assert db.execute("SELECT reference FROM intake_request").fetchone()[0] == "manifest-1"


def test_one_open_request_under_contention_and_undo(lab):
    source = lab.source()
    def submit(_):
        try:
            return lab.call("collector", action="request", **source)
        except WorkflowError as exc:
            assert exc.status == 409
    with ThreadPoolExecutor(2) as pool:
        assert len([v for v in pool.map(submit, [1,2]) if v]) == 1
    item, = lab.call()["requests"]
    lab.call("collector", action="withdraw", id=item["id"])
    assert not lab.call()["requests"]
    assert lab.call(action="request", **source)["id"] != item["id"]


def test_link_has_one_owner_and_group_requires_ordered_matching(lab):
    def confirm():
        source=lab.source()
        req=lab.call(action="request", **source)
        row=next(i for i in lab.call()["requests"] if i["id"]==req["id"])
        choice,=row["choices"]
        lab.call(action="confirm", **source, **req, dataset="shared", version=choice["version"],
                 first=choice["first"], reference="manifest-2")
    lab.saved.append(dict(index=1, frames=31, episode_id="another", batch_id="batch"))
    confirm()
    lab.saved.pop()
    lab.saved[0].update(episode_id="different", batch_id="other")
    with pytest.raises(WorkflowError, match="已有入库关联"):
        confirm()
    assert sorted(r["stage"] for r in lab.call()["requests"]) == ["registered","waiting"]


def test_unstable_source_is_ineligible(lab):
    lab.saved[0].pop("episode_id")
    with pytest.raises(WorkflowError, match="临时编号"):
        lab.call(action="request", **lab.source())


def test_batch_date():
    for name, expected in [('1212-实验室-125','20261212'),('0812-0813-商超','20260812-20260813'),('20251126_矿区','20251126'),('20261209-20261212_实验室','20261209-20261212'),('1123-50','20261123'),('1231-0101','20261231-20270101'),('0230','日期待核'),('无日期','日期待核')]:
        assert batch_date(name,2026)==expected,name
    assert batch_date('0814',2027)=='20270814'


def test_source_route():
    for name, tag, expected in [
        ('20270812_商超_取货_123','dual arm manipulation',('零售','取货')),
        ('0814-0815-商超-取货-108','dual arm manipulation',('零售','取货')),
        ('1119-实验室-双手交接饼干-100','整理桌面',('零售','桌面商品双臂交接')),
        ('1124-实验室-双臂生物合成-101','整理桌面',('实验室','放置托盘')),
        ('1209-实验室-单臂生物合成-179','放试剂盒',('实验室','放置托盘')),
        ('0819-商超-取货-158','carton',('零售','货架取盒装饮料')),
        ('0819-商超-取货-158','bottle',('零售','货架取饮料瓶')),
        ('0819-123','整理桌面',('待分类','任务待复核')),
    ]:
        assert route(name,[tag],False)==expected,name


def test_three_roles_handoff_reconsideration_and_training_gate(lab):
    source = lab.source()
    req = lab.call("collector", action="request", **source)
    choice, = lab.call()["requests"][0]["choices"]
    revision = choice["version"]
    lab.call("manager", action="confirm", **req, **source, dataset="shared",
             first=0, version=revision, reference="TEST-ONLY")

    def write(role, action, **params):
        return lab.wf.handle("action", key=lab.accounts[role][1], local=False, dataset="shared",
                             session=role, body=dict(action=action, registrationRevision=revision, **params))

    def status():
        item, = lab.call("collector")["requests"]
        return item["stage"]

    def assign():
        write("manager", "assign", batch="x", people=["test-reviewer"])
        tasks = lab.wf.handle("state", key=lab.accounts["reviewer"][1], local=False,
                              dataset="shared", session="reviewer")["tasks"]
        return next(t["id"] for t in tasks if t["episode"] == 0 and t["status"] == "assigned")

    assert status() == "registered"
    write("manager", "plan", mode="full", batch="x", scope="all")
    assert status() == "queued"
    first = assign()
    assert status() == "review"
    write("reviewer", "claim", task=first)
    write("reviewer", "submit", task=first, verdict="pass", note="fixture")
    assert status() == "done"
    write("reviewer", "request", task=first, note="fixture")
    assert status() == "approval"
    request, = lab.wf.handle("state", key=lab.accounts["manager"][1], local=False,
                             dataset="shared", session="manager")["requests"]
    write("manager", "decide", request=request["id"], decision="approved", note="fixture")
    assert status() == "queued"
    second = assign()
    assert second != first and status() == "review"
    write("reviewer", "claim", task=second)
    write("reviewer", "submit", task=second, verdict="pass", note="fixture")
    assert status() == "done"
    with pytest.raises(WorkflowError, match="Learning"):
        write("manager", "export", format="json", scope="training")
    with closing(sqlite3.connect(lab.db)) as db:
        assert db.execute("SELECT COUNT(*) FROM manifest").fetchone()[0] == 0
