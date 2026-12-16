"""Matching is structural, one-to-one, and can only suggest navigation."""

import asyncio
from copy import deepcopy
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.lan.capture_batches import batch_links
from app.lan import thor_review
from app.dataset_review.lan_bridge import serve_review


def sample():
    batch = "thor-tray-20261212"
    ds = {"id": batch, "title": "托盘", "revision": "piper_20261212_153553"}
    snapshots, rows = [], []
    for i in range(2):
        views = {name: {"path": f"videos/observation.images.{name}/chunk-000/file-000.mp4",
                        "start": 10 * i, "end": 10 * i + 9} for name in ("top", "wrist")}
        snapshots.append({"id": i, "sourceId": i, "frames": 270, "views": views})
        rows.append({"sourceBatch": "renamed", "sourceEpisode": i, "frames": 270, "views": {
            "observation.images." + k: {**v, "path": "/renamed/" + v["path"]} for k, v in views.items()}})
    return {"dataset": ds, "episodes": snapshots}, {"groups": [{"id": "新名称:test", "episodes": rows[::-1]}]}


def test_read_only_renamed_batch_and_reverse_ambiguity():
    snapshot, catalog = sample()
    before = deepcopy((snapshot, catalog))
    row, = batch_links([snapshot], catalog)
    assert row["dataset"] == "新名称:test" and row["status"] == "matched"
    assert (snapshot, catalog) == before
    ambiguous = batch_links([snapshot, deepcopy(snapshot)], catalog)
    assert all(row["status"] == "ambiguous" and "dataset" not in row for row in ambiguous)
    catalog["groups"].append({**catalog["groups"][0], "id": "other"})
    assert batch_links([snapshot], catalog)[0]["status"] == "ambiguous"


@pytest.mark.parametrize("mismatch", ["frames", "camera", "start", "path", "source", "duplicate", "partial", "bad"])
def test_no_guess_on_same_size_or_incomplete_catalog(mismatch):
    snapshot, catalog = sample()
    rows = catalog["groups"][0]["episodes"]
    if mismatch == "frames":
        rows[1]["frames"] += 1
    elif mismatch == "camera":
        rows[0]["views"].pop("observation.images.wrist")
    elif mismatch == "start":
        rows[1]["views"]["observation.images.top"]["start"] += .01
    elif mismatch == "path":
        rows[0]["views"]["observation.images.wrist"]["path"] = "videos/observation.images.wrist/other.mp4"
    elif mismatch == "source":
        rows[0]["sourceBatch"] = "other"
    elif mismatch == "duplicate":
        rows[0]["sourceEpisode"] = 0
    elif mismatch == "partial":
        rows.pop()
    else:
        catalog["error"] = "offline"
    row, = batch_links([snapshot], catalog)
    assert "dataset" not in row and row["status"] in {"unmatched", "unavailable"}


def test_capture_endpoint_reads_current_files_only(tmp_path, monkeypatch):
    snapshot, catalog = sample()
    for key, name in (("REGISTRY", "registry"), ("CACHE", "cache"), ("SNAPSHOT", "snapshot"),
                      ("INTAKE_CATALOG", "intake")):
        monkeypatch.setattr(thor_review, key, tmp_path / name)
    route = thor_review.create_review()
    async def read():
        out = []
        async def send(event):
            out.append(event)
        assert await route({"type": "http", "path": "/_studio-lan/capture-batches"}, None, send)
        return json.loads(out[-1]["body"])
    assert asyncio.run(read()) == {"batches": [], "invalid": []}
    thor_review.SNAPSHOT.write_text(json.dumps(snapshot))
    assert asyncio.run(read())["batches"][0]["status"] == "unavailable"
    thor_review.INTAKE_CATALOG.write_text(json.dumps(catalog))
    assert asyncio.run(read())["batches"][0]["status"] == "matched"
    thor_review.SNAPSHOT.write_text("broken")
    assert asyncio.run(read()) == {"batches": [], "invalid": ["thor-tray-20261212"]}


@pytest.mark.parametrize("path", ["/review-workbench/", "/review-workbench/shared.html"])
def test_lan_bookmarks_use_studio_without_forwarding_unknown_params(tmp_path, path):
    events = []
    async def send(event):
        events.append(event)
    scope = {"type": "http", "path": path, "method": "GET", "query_string": b"view=pool&dataset=a%26b&other=discard"}
    asyncio.run(serve_review(scope, None, send, assets=tmp_path))
    assert events[0]["status"] == 307
    location = urlsplit(dict(events[0]["headers"])[b"location"].decode())
    assert location.path == "/" and location.fragment.startswith("/data-review?")
    assert parse_qs(location.fragment.split("?")[1]) == {"view": ["pool"], "dataset": ["a&b"]}
