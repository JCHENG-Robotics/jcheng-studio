import asyncio
from contextlib import closing
import json
import sqlite3

import pytest

from app.adapters.capture_web import CaptureWebError
from app.dataset_review.registration import catalog_groups, inspect_groups
from app.dataset_review.workflow import Workflow, WorkflowError
from app.lan.capture_registry import CaptureRegistry, device_report, register


def source():
    camera = "observation.images.top"
    view = {"path": f"/private/videos/{camera}/chunk-000/file-000.mp4",
            "start": 0, "end": 1, "fileStat": [1234, 999999]}
    row = {"sourceBatch": "test", "batchId": "test", "sourceEpisode": 0, "id": 0, "frames": 30,
           "views": {camera: view}, "fingerprint": "a" * 64}
    return {"catalogMode": "shared-source-v1", "groups": [
        {"id": "one", "episodes": [row]}, {"id": "photos", "kind": "images", "episodes": []}]}


class Recorder:
    def __init__(self, rows, legacy=False):
        self.rows, self.legacy = rows, legacy

    def episodes(self):
        if self.legacy:
            raise CaptureWebError("old version", status=404)
        return {"ok": True, "episodes": self.rows}

    def status(self):
        return {"ok": True, "episodes": self.rows, "dataset": "/private/recording" if self.legacy else None}


def test_saved_records_have_stable_scoped_ids_and_one_initial_schema(tmp_path, monkeypatch):
    monkeypatch.setenv("JCHENG_CKW_REVIEW_ROOT", str(tmp_path))
    with closing(sqlite3.connect(tmp_path / "episode-000003.sqlite3")) as db, db:
        db.execute("CREATE TABLE episode (details TEXT)")
        db.execute("INSERT INTO episode VALUES (?)", (json.dumps(dict(index=3, frames=1, saved_at="saved")),))
        db.execute("CREATE TABLE observations (frame_index INTEGER)")
        db.execute("INSERT INTO observations VALUES (0)")
    monkeypatch.setattr("app.lan.capture_registry.ckw_review.reviews", lambda: {
        (3, "previous"): {"verdict": "fail"}, (3, "saved"): {"verdict": "pass", "note": "private"}})
    ckw = device_report("orin-ckw", None)
    ep = ckw["batches"][0]["episodes"][0]
    assert ep["initial"] == {"verdict": "pass", "origin": "orin-ckw"}
    row = dict(index=3, frames=1, episode_id="stable", package_root="/private", review={"verdict": "fail"})
    reports = {"orin-ckw": ckw, "orin-ti5robot": device_report("orin-ti5robot", Recorder([dict(index=3, frames=1)], True))}
    for target in ("titan-agx", "thor"):
        reports[target] = device_report(target, Recorder([row, dict(row, excluded=True)]))
        assert reports[target]["excluded"] == 1
    assert len({r["batches"][0]["episodes"][0]["episodeId"] for r in reports.values()}) == 4
    path = tmp_path / "registry.db"
    first = register(path, reports, (source(), [], []))
    assert "private" not in json.dumps(first)
    assert len(first["registry"]["groups"]) == 1
    assert register(path, reports, (source(), [], []))["registry"]["groups"] == first["registry"]["groups"]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM registration").fetchone()[0] == 5
        assert not any("private" in payload for payload, in db.execute("SELECT payload FROM registration"))
        register(path, {}, (None, [], []))
        assert db.execute("SELECT count(*) FROM active").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM registration").fetchone()[0] == 5


def test_bad_slots_ambiguous_source_and_exclusions_are_not_joined():
    rows = [dict(index=1, frames=15), dict(index=2, frames=0, episode_id="broken"),
            dict(index=3, frames=20, episode_id="same"), dict(index=4, frames=20, episode_id="same"),
            dict(index=5, frames=30, deleted=True)]
    assert device_report("titan-agx", Recorder(rows)) == {
        "status": "partial", "batches": [], "invalid": 4, "excluded": 1}


def test_absent_recorder_not_zero_and_offline_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("JCHENG_CKW_REVIEW_ROOT", str(tmp_path))
    class Offline:
        def episodes(self):
            raise CaptureWebError("disconnected")
    monitor = CaptureRegistry(tmp_path / "state", {"thor": Offline(), "titan-agx": Recorder([])},
                              lambda: (source(), [], []))
    asyncio.run(monitor.scan())
    assert {r["target"]: r["status"] for r in monitor.report["registry"]["sources"]} == {
        "thor": "offline", "titan-agx": "ok", "orin-ckw": "ok", "orin-ti5robot": "unconfigured"}


@pytest.mark.parametrize("case", ["duplicate", "bad_id", "bad_fp", "frames", "span", "path",
                                  "stat", "empty", "excluded", "failed_scan", "missing_cam"])
def test_blocked_registration_cannot_create_shared_tasks(tmp_path, case):
    data = source()
    group = data["groups"][0]
    row = group["episodes"][0]
    view = next(iter(row["views"].values()))
    if case == "duplicate":
        data["groups"].append({**group, "id": "other"})
    elif case == "bad_id":
        row["sourceEpisode"] = True
    elif case == "bad_fp":
        row["fingerprint"] = "not a digest"
    elif case == "frames":
        row["frames"] = -1
    elif case == "span":
        view["end"] = float("nan")
    elif case == "path":
        view["path"] = "/private/videos/observation.images.top/../other"
    elif case == "stat":
        view["fileStat"] = [0, 0]
    elif case == "empty":
        group["episodes"].clear()
    elif case == "excluded":
        row["excluded"] = True
    elif case == "failed_scan":
        data["error"] = "offline"
    elif case == "missing_cam":
        row["views"] = {}
    workflow = Workflow(tmp_path / "test.db", lambda: catalog_groups(data))
    assert workflow.catalog()["one"]["registration"]["issues"]
    with pytest.raises(WorkflowError, match="共享索引"):
        workflow.handle("action", local=True, session="", key="", dataset="one",
                        body=dict(action="plan", mode="full", scope="all", batch="test"))


def test_group_split_reordering_changed_fingerprints_and_stale_dispatch(tmp_path):
    data = source()
    row = data["groups"][0]["episodes"][0]
    data["groups"].append(dict(id="second", episodes=[dict(row, sourceEpisode=1, id=1, fingerprint="b"*64)]))
    checked = inspect_groups(catalog_groups(data))
    assert not any(c["issues"] for c in checked.values())
    assert len({c["episodes"][0]["sourceBatchId"] for c in checked.values()}) == 1
    assert len({c["episodes"][0]["episodeId"] for c in checked.values()}) == 2
    data["groups"].reverse()
    assert inspect_groups(catalog_groups(data)) == checked
    workflow = Workflow(tmp_path / "test.db", lambda: catalog_groups(data))
    def call(kind, **fields):
        return workflow.handle(kind, local=True, session="", key="", dataset="one", body=fields)
    params = dict(action="plan", mode="full", scope="all", batch="test", registrationRevision=checked["one"]["revision"])
    assert call("action", **params)["count"] == 1
    assert call("state")["progress"]["queued"] == 1
    row["fingerprint"] = "c"*64
    with pytest.raises(WorkflowError, match="登记版本"):
        call("action", **params)
    state = call("state")
    assert state["progress"]["unplanned"] == 1 and not state["tasks"][0]["current"]
    assert checked["one"]["episodes"][0]["episodeId"] == inspect_groups(catalog_groups(data))["one"]["episodes"][0]["episodeId"]


def test_legacy_session_is_provisional_and_cannot_inherit_verdict():
    row = dict(index=5, task="sample", frames=12, review={"verdict": "pass"})
    source = Recorder([row], legacy=True)
    record = device_report("orin-ti5robot", source)["batches"][0]["episodes"][0]
    assert record["provisional"] and record["initial"]["verdict"] == "pending"
    row["frames"] += 1
    assert record["episodeId"] != device_report("orin-ti5robot", source)["batches"][0]["episodes"][0]["episodeId"]


def test_malformed_catalog_does_not_hide_other_sources(tmp_path):
    groups = [dict(id="broken", episodes=None)]
    report = register(tmp_path / "registry", {"thor": device_report("thor", Recorder([]))},
                      ({"groups": groups}, [], []))
    assert not report["registry"]["available"] and report["registry"]["sources"][0]["status"] == "ok"
    with pytest.raises(WorkflowError, match="目录格式异常"):
        Workflow(tmp_path / "test.db", lambda: groups).catalog()
