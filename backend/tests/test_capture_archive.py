from contextlib import closing
from pathlib import Path
import json
import shutil
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.dataset_review import archive_store as store
from app.dataset_review.registration import catalog_groups, digest
from app.dataset_review.workflow import Workflow, WorkflowError
from tools import archive_capture as capture, archive_media as media, archive_transfer as transfer


def recording(folder, index=1, *, arm=False, count=4, data=b"\xff\xd8test\xff\xd9"):
    path = folder / f"episode-{index:06d}.sqlite3"
    name = "wrist" if arm else "hand"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE episode(details TEXT)")
        row = dict(task="synthetic", frames=count, index=index, duration_s=.4, saved_at="2026-01-01T00:00:00Z")
        db.execute("INSERT INTO episode VALUES(?)", (json.dumps(row),))
        db.execute(f"CREATE TABLE observations(frame_index INT, camera_monotonic_ns INT,{name}_jpeg BLOB,top_jpeg BLOB)")
        db.executemany("INSERT INTO observations VALUES(?,?,?,?)", [(i, i+1, data, data) for i in range(4)])
    return path


def pretend_render(directory, i, camera, frames, inputs):
    cam = "observation.images." + camera
    file = directory / "videos" / cam / f"{i}.mp4"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"test")
    return cam, dict(start=0, end=1, path=str(file.relative_to(directory)),
                     fileStat=[4, file.stat().st_mtime_ns], sha256=store.sha256(file))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "state"
    source = tmp_path / "episodes"
    source.mkdir()
    config = dict(sources={"orin-ckw": source}, database=tmp_path / "review.sqlite3",
                  destination=None, archive=tmp_path / "receiver", reserve=0)
    monkeypatch.setenv("STUDIO_ARCHIVE_STATE", str(root))
    monkeypatch.setattr(media, "render", pretend_render)
    return root, config, source


def test_baseline_invalid_sources_and_concurrent_retry(setup, monkeypatch):
    root, cfg, source = setup
    recording(source, 0)
    capture.run(root, cfg, baseline=True)
    with pytest.raises(ValueError):
        capture.run(root, cfg, baseline=True)
    assert capture.run(root, cfg)["archived"] == 0
    assert not cfg["database"].exists()
    (source / "episode-000099.sqlite3").write_bytes(b"corrupt")
    recording(source, 2, count=6)
    (source / "episode-000003.partial").write_bytes(b"recording")
    original = recording(source)
    before = store.sha256(original)
    published = {}

    def copy(remote, dest, key, raw, reserve):
        published[key] = store.sha256(raw / "raw" / original.name)
    monkeypatch.setattr(transfer, "publish", copy)
    first = capture.run(root, cfg)
    assert first["held"] == 2 and first["archived"] == first["inserted"] == first["queued"] == 1
    assert capture.run(root, cfg)["inserted"] == 0
    assert store.sha256(original) == before == next(iter(published.values()))
    wf = Workflow(cfg["database"], lambda: store.published(root))
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _: store.enqueue(wf), range(2))) == [(0, 1), (0, 1)]
    with closing(wf.connect()) as db:
        assert db.execute("SELECT count(*) FROM event").fetchone()[0] == 1
        assert tuple(db.execute("SELECT status,reviewer,plan FROM work").fetchone()) == ("queued", None, "capture")
        assert db.execute("SELECT count(*) FROM conclusion").fetchone()[0] == 0


def test_failure_before_publish_then_recover_with_initial_review(setup, monkeypatch):
    root, cfg, source = setup
    capture.run(root, cfg, baseline=True)
    recording(source)
    def fail(*args):
        raise OSError("network offline")
    monkeypatch.setattr(transfer, "publish", fail)
    assert capture.run(root, cfg)["held"] == 1
    assert store.published(root) == [] and not cfg["database"].exists()
    monkeypatch.setattr(transfer, "publish", lambda *args: None)
    with closing(sqlite3.connect(source / "reviews.sqlite3")) as db, db:
        db.execute("CREATE TABLE reviews(episode_index, saved_at, verdict, note, revision, updated_at)")
        db.execute("INSERT INTO reviews VALUES (1, 'wrong', 'pass','unrelated',3,'now')")
        db.execute("INSERT INTO reviews VALUES (1, '2026-01-01T00:00:00Z','fail','check',1,'now')")
    assert capture.run(root, cfg)["inserted"] == 1
    group, = catalog_groups({"groups": [], "error": "external scan failed", "catalogMode": "shared-source-v1"})
    wf = Workflow(cfg["database"], lambda: [group])
    args = dict(dataset=group["id"], session="", key="", local=True)
    task, = wf.handle("state", **args)["tasks"]
    detail = wf.handle("detail", identity=task["id"], **args)
    assert detail["initial"] == "fail" and detail["note"] == "check"
    assert task["verdict"] is None
    with pytest.raises(WorkflowError):
        wf.handle("detail", identity=task["id"], **{**args, "local": False})
    args = (group["id"], 0, "observation.images.hand", detail["fingerprint"])
    clip = store.media(*args)
    clip.write_bytes(b"tampered")
    with pytest.raises(ValueError):
        store.media(*args)
    assert not store.published(root)
    with pytest.raises(ValueError):
        store.media(group["id"], 0, "../../private", detail["fingerprint"])


@pytest.mark.skipif(not shutil.which("rsync"), reason="rsync needed for local transport")
def test_partial_resume_and_immutable_destination(tmp_path):
    key = digest("example")
    dest = tmp_path / "store"
    partial = dest / (".partial-" + key)
    partial.mkdir(parents=True)
    (partial / "sample").write_bytes(b"partial")
    raw = tmp_path / "raw"
    raw.mkdir()
    file = raw / "sample"
    file.write_bytes(b"completed")
    transfer.publish(None, dest, key, raw, 0)
    assert not partial.exists() and transfer.inventory(dest / key) == transfer.inventory(raw)
    transfer.publish(None, dest, key, raw, 0)
    file.write_bytes(b"different")
    with pytest.raises(subprocess.CalledProcessError):
        transfer.publish(None, dest, key, raw, 0)
    assert (dest / key / "sample").read_bytes() == b"completed"
    (raw / "link").symlink_to(file)
    with pytest.raises(subprocess.CalledProcessError):
        transfer.inventory(raw)


def test_remote_source_adapters(setup, monkeypatch):
    root, cfg, _ = setup
    for target in ("orin-ti5robot", "thor", "titan-agx"):
        path = root.parent / target
        path.mkdir()
        cfg["sources"][target] = path
    capture.run(root, cfg, baseline=True)
    recording(cfg["sources"]["orin-ti5robot"], arm=True)
    pkg = cfg["sources"]["titan-agx"] / "studio_20260101_010101_abcd1234"
    pkg.mkdir()
    for camera in ("head", "left_wrist", "right_wrist"):
        (pkg / f"{camera}.mp4").write_bytes(b"test")
    (pkg / "completed.json").write_text(json.dumps(dict(phase="completed", frames=4, task="sample",
        episode_id=pkg.name, package_summary={"result": "PASS"})))
    revision = "piper_20260101_010101"
    views = {c: dict(path=f"videos/observation.images.{c}/chunk-000/file-000.mp4", start=0, end=1)
             for c in ("wrist", "top")}
    snapshot = dict(schema="studio.dataset-qc-preview.v1", dataset=dict(id="thor-"+revision, title="example",
                    revision=revision), episodes=[dict(id=0, sourceId=4, frames=4, views=views)])
    (cfg["sources"]["thor"] / f"thor-{revision}.json").write_text(json.dumps(snapshot))
    cfg.update(thor=None, thor_root="/example")
    def pull(remote, source, raw, reserve):
        (raw / "meta").mkdir()
        (raw / "meta/info.json").write_text(json.dumps(dict(total_episodes=1, total_frames=4, fps=4)))
        (raw / "data").mkdir()
        (raw / "data/file.parquet").write_bytes(b"index")
    monkeypatch.setattr(transfer, "pull", pull)
    monkeypatch.setattr(transfer, "publish", lambda *args: None)
    assert capture.run(root, cfg)["inserted"] == 3
    assert {g["archiveTarget"] for g in store.published(root)} == {"titan-agx", "thor", "orin-ti5robot"}


@pytest.mark.skipif(not all(shutil.which(p) for p in (media.FFMPEG, str(Path(media.FFMPEG).with_name("ffprobe")), "rsync")),
                    reason="full media toolchain not installed")
def test_real_clip_encode_and_verified_queue(tmp_path, monkeypatch):
    root = tmp_path / "archive"
    source = tmp_path / "input"
    source.mkdir()
    cfg = dict(sources={"orin-ckw": source}, database=tmp_path / "mock.db",
               destination=None, archive=tmp_path / "destination", reserve=0)
    capture.run(root, cfg, baseline=True)
    jpg = subprocess.check_output([media.FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        "color=green:s=64x64", "-vframes", "1", "-threads", "1", "-f", "mjpeg", "-"])
    recording(source, data=jpg)
    assert capture.run(root, cfg)["inserted"] == 1
    group, = store.published(root)
    assert len(group["episodes"][0]["views"]) == 2
    assert capture.run(root, cfg)["inserted"] == 0


@pytest.mark.skipif(not shutil.which("rsync"), reason="rsync needed for local transport")
def test_direct_sources_skip_history_verify_and_retry(setup, monkeypatch):
    """Use real rsync and the normal inventory scripts over a local test transport."""
    from tools import archive_direct as direct
    root, cfg, _ = setup
    transport = root.parent / "test-transport"
    transport.write_text("""#!/usr/bin/env python3
import os,shlex,sys
args=sys.argv[1:]
assert args.pop(0)=='local'
if len(args)==1:
    args=shlex.split(args[0])
assert args[0] in ('rsync','python3')
os.execvp(args[0],args)
""")
    transport.chmod(0o700)
    monkeypatch.setattr(direct, "endpoint", lambda host, folder, key: (([str(transport)], host), folder))
    orin = root.parent / "orin"
    agx = root.parent / "agx"
    orin.mkdir()
    agx.mkdir()
    recording(orin, 0, arm=True)
    cfg["direct"] = {"orin-ti5robot": ("local", str(orin), ""), "titan-agx": ("local", str(agx), "")}
    capture.run(root, cfg, baseline=True)
    assert capture.run(root, cfg)["held"] == 2
    assert capture.run(root, cfg, direct_baseline="orin-ti5robot") == 1
    assert capture.run(root, cfg, direct_baseline="titan-agx") == 0
    with pytest.raises(ValueError):
        capture.run(root, cfg, direct_baseline="orin-ti5robot")
    episode = recording(orin, 1, arm=True)
    journal = Path(str(episode) + "-journal")
    journal.touch()
    pkg = agx / "studio_20260101_010101_abcd1234"
    pkg.mkdir()
    check = capture.run(root, cfg)
    assert check["inserted"] == 0 and check["direct"]["orin-ti5robot"] == "unavailable"
    journal.unlink()
    for camera in ("head", "left_wrist", "right_wrist"):
        (pkg / f"{camera}.mp4").write_bytes(b"test")
    (pkg / "completed.json").write_text(json.dumps(dict(phase="completed", frames=4, task="sample",
        episode_id=pkg.name, package_summary={"result": "PASS"})))
    check = capture.run(root, cfg)
    assert check["inserted"] == check["queued"] == check["archived"] == 2
    assert check["held"] == 0
    assert store.status()["direct"] == {"titan-agx": "ready", "orin-ti5robot": "ready"}
    assert capture.run(root, cfg)["inserted"] == 0
    episode.write_bytes(b"changed")
    assert capture.run(root, cfg)["direct"]["orin-ti5robot"] == "held"
    assert len(store.published(root)) == 2
    (orin / "episode-000009.sqlite3").symlink_to(episode)
    assert capture.run(root, cfg)["direct"]["orin-ti5robot"] == "unavailable"
    assert not list(root.glob("incoming-*"))


def test_direct_archive_config_is_explicit(tmp_path, monkeypatch):
    from tools import archive_direct as direct
    key = tmp_path / "identity"
    key.touch()
    name = "reader@example"
    for host, path in (("-o@example", "/data"), (name, "/"), (name, "/a/../b"), (name, "relative")):
        with pytest.raises(ValueError):
            direct.endpoint(host, path, str(key))
    monkeypatch.setenv("STUDIO_ARCHIVE_ORIN_HOST", name)
    monkeypatch.setenv("STUDIO_ARCHIVE_ORIN_ROOT", "/data")
    monkeypatch.setenv("STUDIO_ARCHIVE_ORIN_IDENTITY", str(key))
    (ssh, host), folder = direct.endpoint(*direct.configured()["orin-ti5robot"])
    assert host == name and folder == "/data"
    assert "BatchMode=yes" in ssh and "StrictHostKeyChecking=yes" in ssh and "IdentitiesOnly=yes" in ssh
