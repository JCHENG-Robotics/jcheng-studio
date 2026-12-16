"""Separate a site's shared review catalog from optional local raw archives."""
import asyncio
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest

from app.dataset_review import archive_store, delivery
from app.dataset_review.registration import catalog_groups
from app.dataset_review.workflow import Workflow, WorkflowError
from app.lan import supervision, thor_review
from app.lan.capture_registry import register
from tools import archive_capture


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_REVIEW_HOST", "shared.test")
    monkeypatch.setenv("STUDIO_REVIEW_ROOT", "/data")
    monkeypatch.setenv("STUDIO_INTAKE_CATALOG", str(tmp_path / "catalog.json"))
    monkeypatch.setattr(archive_store, "published", lambda *_: pytest.fail("read old archive"))
    views = {c: dict(path=f"videos/observation.images.{c}/chunk-000/file-000.mp4", start=0, end=1)
             for c in ("wrist", "top")}
    snap = dict(dataset=dict(id="thor-tray-20261212", title="Tray", revision=thor_review.MOVED_REVISION),
                episodes=[dict(id=3, sourceId=4, frames=30, views=views)])
    row = dict(id=9, sourceBatch="x", batchId="x", sourceEpisode=4, frames=30, fingerprint="a"*64,
               views={"observation.images."+k: dict(v, path="/data/x/"+v["path"], fileStat=[42, 43])
                      for k, v in views.items()})
    catalog = dict(catalogMode="shared-source-v1", sourceHost="shared.test", sourceRoot="/data",
                   scannedAt=datetime.now(timezone.utc).isoformat(), groups=[
                       dict(id="current", source="/data/x", episodes=[row], date="20261201"),
                       dict(id="photos", kind="images", source="/data/y", episodes=[],
                            samples=[dict(label="sample", image="a"*64, mask="b"*64)])])
    (tmp_path / "catalog.json").write_text(json.dumps(catalog))
    return catalog, snap


def test_review_and_capture_share_one_index_and_hide_origin_from_collectors(site, tmp_path):
    catalog, snap = site
    report = register(tmp_path / "registry.db", {}, (catalog, [snap], []))
    assert report["batches"][0]["status"] == "matched"
    source = report["registry"]["source"]
    assert source["episodes"] == source["images"] == source["groups"] == 1
    assert report["registry"]["archive"] is None
    assert delivery.report(None) == dict(source=source, items=[], configured=False)
    assert "shared.test" not in str(thor_review.collector_report(report))
    workflow = Workflow(tmp_path / "db", lambda: catalog_groups(catalog))
    args = dict(key="", session="", local=True)
    data = workflow.handle("state", **args)["datasets"]
    assert data[0]["date"] == "20261201" and data[1]["sampleLabels"] == ["sample"]
    assert "b"*64 not in str(data)
    assert workflow.handle("image-media", dataset="photos", identity=0, camera="mask", **args) == "b"*64
    with pytest.raises(WorkflowError):
        workflow.handle("image-media", dataset="photos", identity=-1, camera="image", **args)


@pytest.mark.parametrize("key,value", [("sourceHost", "old"), ("sourceRoot", "/different"),
    ("catalogMode", "legacy"), ("error", "offline"), ("scannedAt", "2026-01-01T00:00:00Z")])
def test_fail_closed_on_scan_or_identity_errors(site, tmp_path, key, value):
    catalog, snap = site
    catalog[key] = value
    with pytest.raises(ValueError):
        catalog_groups(catalog)
    data = register(tmp_path / "reg", {}, (catalog, [snap], []))
    assert not data["registry"]["available"] and not data["registry"]["groups"]
    assert data["batches"][0]["status"] == "unavailable"


def test_mismatched_media_and_synthetic_archives_rejected(site):
    catalog, _ = site
    group = catalog["groups"][0]
    group["id"] = archive_store.PREFIX + "forged"
    with pytest.raises(ValueError):
        catalog_groups(catalog)
    group["id"] = "current"
    group["episodes"][0]["views"]["observation.images.top"]["path"] = "/data/y/videos/other.mp4"
    with pytest.raises(ValueError):
        catalog_groups(catalog)


def test_reject_archive_start_and_retry(site, monkeypatch):
    monkeypatch.setattr(supervision, "systemctl", lambda *a: "" if a[0] == "show" else pytest.fail("started"))
    assert not any(r["id"].startswith("archive") for r in supervision.snapshot()["units"])
    control = supervision.Supervision()
    for unit in ["archive", "archiveTimer"]:
        assert asyncio.run(control.handle("POST", {"unit": unit}, {"role": "manager"})).status_code == 409
    with pytest.raises(RuntimeError, match="read-only"):
        archive_capture.run(None, {})


def test_shared_playback_rechecks_both_cameras_and_uses_source_id(site, monkeypatch):
    catalog, snap = site
    monkeypatch.setattr(thor_review, "read_inputs", lambda: (catalog, [snap], []))
    evidence = SimpleNamespace(clip=lambda group, index, camera: (group["id"], index, camera))
    episode = snap["episodes"][0]
    assert thor_review.shared_clip(evidence, snap, episode, "top") == ("current", 9, "observation.images.top")
    catalog["groups"][0]["episodes"][0]["views"]["observation.images.wrist"]["end"] = 2
    assert thor_review.shared_clip(evidence, snap, episode, "top") is None
