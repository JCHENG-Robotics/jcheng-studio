from datetime import datetime, timezone
import sqlite3

import pytest

from app.dataset_review.workflow import Workflow
from app.review_intake.audit import build, telemetry
from app.review_intake.scan import sha


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setenv("STUDIO_REVIEW_HOST", "lab")
    monkeypatch.setenv("STUDIO_REVIEW_ROOT", "/shared")
    binding = ["lab", "/shared", "lab"]
    parsed, groups = {}, []
    for name, frames, signature in [("x", 77, "a"), ("y", 77, "a"), ("z", 78, "b"), ("s", 1, "c")]:
        source = "/shared/" + name
        cam = "observation.images.top"
        views = {cam: dict(path=f"{source}/videos/{cam}/clip.mp4", start=0, end=1, fileStat=[1, 2])}
        row = dict(id=0, sourceBatch=name, batchId=name, sourceEpisode=0, frames=frames,
                   fingerprint=sha([signature, views]), views=views)
        groups.append(dict(id=name, source=source, episodes=[row], scenario="test"))
        shapes = [signature, "clock:common"]
        if name == "z":
            shapes.append("a")
        parsed[name] = dict(episodes=[dict(id=0, frames=frames, fingerprint=signature, shapes=shapes)])
    groups.append(dict(id="gallery", source="/shared/images", episodes=[], kind="images", samples=[{}]))
    catalog = dict(groups=groups, sourceHost="lab", sourceRoot="/shared", catalogMode="shared-source-v1",
                   scannedAt=datetime.now(timezone.utc).isoformat())
    return catalog, dict(binding=binding, parsed=parsed), binding


def test_audit_tracks_progress_without_writing(tmp_path, sample):
    catalog, cache, binding = sample
    path = tmp_path / "review.sqlite3"
    workflow = Workflow(path, lambda: catalog["groups"])
    workflow.handle("action", local=True, key="", session="", dataset="x",
                    body=dict(action="plan", batch="x", scope="all", mode="full"))
    before = path.read_bytes()
    result = build(catalog, cache, binding, path)
    assert before == path.read_bytes()
    assert result["datasets"][0]["progress"]["queued"] == 1
    assert sum(row["progress"]["unplanned"] for row in result["datasets"]) == 3
    assert not any(row["trainingEligible"] for row in result["datasets"])
    assert [r["match"] for r in result["overlaps"]] == ["full", "state_action", "state_action"]
    assert result["singleFrame"] == [("s", 0)]
    assert result["galleries"] == [dict(dataset="gallery", images=1)]


def test_rejects_unbound_cache_and_missing_database(sample, tmp_path):
    catalog, cache, binding = sample
    with pytest.raises(ValueError, match="binding"):
        telemetry(catalog["groups"], cache, ["lab", "/elsewhere", "lab"])
    with pytest.raises(sqlite3.OperationalError):
        build(*sample, tmp_path / "missing")
    assert not (tmp_path / "missing").exists()
    cache["parsed"]["x"]["episodes"][0]["fingerprint"] = "other"
    with pytest.raises(ValueError, match="disagree"):
        telemetry(catalog["groups"], cache, binding)
