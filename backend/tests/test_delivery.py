"""Isolated intake, review, reconsideration and candidate delivery for four sources."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess

import pytest

from app.dataset_review import archive_store as store, delivery
from app.dataset_review.workflow import Workflow, WorkflowError
from tools import archive_capture as capture, archive_media as media, archive_transfer as transfer


def fixtures(folder):
    inputs = {target: folder / target for target in store.TARGETS}
    for path in inputs.values():
        path.mkdir(parents=True)
    config = dict(sources=inputs, database=folder / "review.sqlite3", archive=folder / "receiver",
                  destination=None, reserve=0, thor_root=folder / "converted", thor=None)
    root = folder / "state"
    capture.run(root, config, baseline=True)
    images = [media.FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=green:s=64x64:r=4"]
    jpg = subprocess.check_output(images + ["-vframes", "1", "-threads", "1", "-f", "mjpeg", "-"])
    mp4 = folder / "test.mp4"
    subprocess.run(images + ["-vframes", "4", "-threads", "1", "-c:v", "libx264", str(mp4)], check=True)
    for target, camera in [("orin-ckw", "hand"), ("orin-ti5robot", "wrist")]:
        path = inputs[target] / "episode-000003.sqlite3"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE episode(details TEXT)")
            db.execute("INSERT INTO episode VALUES(?)", (json.dumps(dict(index=3, task="fixture", frames=4,
                duration_s=1, saved_at="2026-01-01T00:00:00Z")),))
            db.execute(f"CREATE TABLE observations(frame_index INT,camera_monotonic_ns INT,{camera}_jpeg BLOB,top_jpeg BLOB)")
            db.executemany("INSERT INTO observations VALUES(?,?,?,?)", [(i,i+1,jpg,jpg) for i in range(4)])
    pkg = inputs["titan-agx"] / "studio_20260101_010101_abcd1234"
    pkg.mkdir()
    for camera in ("head", "left_wrist", "right_wrist"):
        shutil.copyfile(mp4, pkg / f"{camera}.mp4")
    (pkg / "completed.json").write_text(json.dumps(dict(phase="completed", frames=4, task="fixture",
        episode_id=pkg.name, package_summary={"result":"PASS"})))
    revision = "piper_20260101_010101"
    source = config["thor_root"] / revision
    (source / "meta").mkdir(parents=True)
    (source / "meta/info.json").write_text(json.dumps(dict(total_episodes=1, total_frames=4, fps=4)))
    (source / "data").mkdir()
    # The intake worker checks converted index presence. No training rows are inferred.
    (source / "data/file.parquet").write_bytes(b"fixture index placeholder")
    views = {}
    for camera in ("wrist", "top"):
        path = f"videos/observation.images.{camera}/chunk-000/file-000.mp4"
        (source / path).parent.mkdir(parents=True)
        shutil.copyfile(mp4, source / path)
        views[camera] = dict(path=path, start=0, end=1)
    snapshot = dict(schema="studio.dataset-qc-preview.v1", dataset=dict(id="thor-"+revision, title="fixture",
                    revision=revision), episodes=[dict(id=0, sourceId=4, frames=4, views=views)])
    (inputs["thor"] / f"thor-{revision}.json").write_text(json.dumps(snapshot))
    return root, config


def copy_source(remote, source, raw, reserve):
    shutil.copytree(source, raw, dirs_exist_ok=True)


class TestEvidence:
    """Synthetic current structural report, deliberately without training approval."""
    def index(self, dataset):
        return None

    def summary(self, info):
        return {"qualified": False, "status": "current", "result": "pass", "reportSha256": "synthetic"}


def review_all(root, cfg):
    workflow = Workflow(cfg["database"], lambda: store.published(root))
    login = workflow.handle("action", key="", local=True, session="", body={
        "action":"person","name":"fixture-reviewer","role":"reviewer"})["key"]
    for group in store.published(root):
        dataset = group["id"]

        def invoke(operation, key="", **kw):
            return workflow.handle(operation, key=key, local=not key, session="fixture-tab", dataset=dataset, **kw)

        def act(action, key="", **kw):
            return invoke("action", key, body={"action": action, **kw})

        state = invoke("state")
        revision = state["registration"]["revision"]
        args = dict(scenario="验证", previous="", registrationRevision=revision)
        with pytest.raises(WorkflowError):
            act("archive-scenario", login, **args)
        act("archive-scenario", **args)
        with pytest.raises(WorkflowError):
            act("archive-scenario", **args)
        assert group["scenario"] == ""
        assert any(row["action"] == "归档场景分类" for row in invoke("state")["audit"])
        for version in (1, 2):
            act("assign", batch=dataset, people=["fixture-reviewer"])
            task = invoke("state", login)["tasks"][0]
            assert task["version"] == version
            act("claim", login, task=task["id"])
            act("submit", login, task=task["id"], verdict="pass", note="合成回合")
            if version == 1:
                act("request", login, task=task["id"], note="复审合成回合")
                req = invoke("state")["requests"][0]
                assert invoke("state")["progress"]["approval"] == 1
                act("decide", request=req["id"], decision="approved", note="复核")
        assert invoke("state")["candidates"] == 0
        workflow.evidence = TestEvidence()
        with pytest.raises(WorkflowError, match="无法导出正式训练清单"):
            act("export", scope="training", format="json")
        manifest = act("export", scope="candidates", format="json")["manifest"]
        entry, = json.loads(invoke("download", identity=manifest)[1])["entries"]
        assert entry["review_version"] == 2 and entry["scenario"] == "验证"
        assert entry["source_episode"] == group["episodes"][0]["sourceEpisode"]
        assert entry["training_admission"] == "pending"
        workflow.evidence = None


@pytest.mark.skipif(not all(shutil.which(x) for x in [media.FFMPEG, str(Path(media.FFMPEG).with_name("ffprobe")), "rsync"]),
                    reason="requires media and local transfer utilities")
def test_full_archive_review_and_delivery(tmp_path, monkeypatch):
    root, cfg = fixtures(tmp_path)
    monkeypatch.setenv("STUDIO_ARCHIVE_STATE", str(root))
    monkeypatch.setattr(transfer, "pull", copy_source)
    publish = transfer.publish

    def fail(*args):
        raise OSError("sensitive detail omitted")

    monkeypatch.setattr(transfer, "publish", fail)
    assert capture.run(root, cfg)["held"] == 4
    with closing(Workflow(cfg["database"], lambda: []).connect()):
        pass
    result = delivery.report(cfg["database"])
    assert all(item["problem"] and item["stage"] == "publishing" for item in result["items"])
    assert len(result["items"]) == 4 and "sensitive" not in str(result)
    monkeypatch.setattr(transfer, "publish", publish)
    assert capture.run(root, cfg)["inserted"] == 4
    assert len(list((root/"ready").rglob("*.mp4"))) == 9
    review_all(root, cfg)
    assert capture.run(root, cfg)["inserted"] == 0
    result = delivery.report(cfg["database"])
    assert len(result["items"]) == 4
    for item in result["items"]:
        assert item["counts"]["done"] == item["manifests"] == 1
        assert item["stage"] == "archived" and item["attempts"] == 2
        assert item["history"][1]["problem"] and item["bytes"] > 0
        assert item["dataset"] == store.PREFIX + item["archive"]
