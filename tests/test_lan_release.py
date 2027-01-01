from pathlib import Path
import importlib.util
import tarfile

import pytest


path = Path(__file__).resolve().parents[1] / "tools/studio/lan_release.py"
spec = importlib.util.spec_from_file_location("lan_release", path)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def test_reproducible_package_and_reversible_activation(tmp_path, monkeypatch):
    root = tmp_path / "release"
    root.mkdir()
    asset = "frontend/dist/qc-preview/assets/qc-preview-example.js"
    files = (*release.REQUIRED, asset)
    monkeypatch.setattr(release, "FILES", files)
    for name in files:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("new")
    (root / ".env").write_text("outside package")
    for name in ("a.tgz", "b.tgz"):
        release.seal(root, "a"*40, tmp_path / name)
    assert (tmp_path / "a.tgz").read_bytes() == (tmp_path / "b.tgz").read_bytes()
    with tarfile.open(tmp_path / "a.tgz") as bundle:
        assert set(bundle.getnames()) == {*files, release.RECEIPT}
    assert release.verify(root) == "a"*40
    units, admin, backup = (tmp_path / name for name in ("units", "admin", "backup"))
    admin.mkdir()
    (admin / "shared.html").write_text("old")
    (tmp_path / "baseline.json").write_text("{}")
    db = tmp_path / "review.db"
    db.write_text("unchanged")
    release.activate(root, units, admin, backup, db, tmp_path, None)
    changes = release.targets(units, admin)
    assert all(p.exists() for p in changes)
    assert changes[-1].read_text() == "new"
    assert "STUDIO_LAN_ACCOUNTS" in changes[0].read_text()
    changes[-1].write_text("independent edit")
    with pytest.raises(ValueError, match="outside rollout"):
        release.restore(units, admin, backup)
    changes[-1].write_text("new")
    release.restore(units, admin, backup)
    assert changes[-1].read_text() == "old"
    assert all(not p.exists() for p in changes[:-1])
    assert db.read_text() == "unchanged"
    (admin / "catalog-intake-5090.json").write_text(
        '{"catalogMode":"shared-source-v1","sourceHost":"server","sourceRoot":"/data"}')
    backup = tmp_path / "backup-shared"
    with pytest.raises(ValueError, match="does not match"):
        release.activate(root, units, admin, backup, db, tmp_path, None, "wrong", "/data")
    release.activate(root, units, admin, backup, db, tmp_path, None, "server", "/data")
    assert all("STUDIO_REVIEW_HOST=server" in p.read_text() for p in changes[:-1])
    release.restore(units, admin, backup)
    assert all(not p.exists() for p in changes[:-1])
    source = tmp_path / "source"
    source.mkdir()
    (source / "catalog.json").write_bytes((admin / "catalog-intake-5090.json").read_bytes())
    (source / "source.json").write_text('{"host":"server","root":"/data","askpass":"' + str(db) + '"}')
    for name in ("ffmpeg", "ffprobe"):
        (source / name).touch()
    backup = tmp_path / "backup-scanner"
    with pytest.raises(ValueError, match="Studio endpoint"):
        release.activate(root, units, admin, backup, db, None, None, "server", "/data",
                         source_state=source, ffmpeg=source / "ffmpeg", studio_endpoint="127.0.0.1:81/evil")
    with pytest.raises(ValueError, match="scanner interpreter"):
        release.activate(root, units, admin, backup, db, None, None, "server", "/data",
                         source_state=source, ffmpeg=source / "ffmpeg", scanner_python=source / "missing")
    scanner_python = source / "python"
    scanner_python.touch()
    release.activate(root, units, admin, backup, db, None, None, "server", "/data",
                     source_state=source, ffmpeg=source / "ffmpeg", scanner_python=scanner_python,
                     studio_endpoint="127.0.0.2:8021", redirect_watchdog=True)
    entry, dropin = release.watchdog_targets(units, admin)
    assert "http://127.0.0.2:8021/" in entry.read_text()
    assert f"FRONTEND_DIST={entry.parent}" in dropin.read_text()
    assert all("STUDIO_PUBLIC_ENDPOINT=127.0.0.2:8021" in path.read_text() for path in changes[:2])
    assert "app.review_intake.server" in changes[1].read_text()
    assert "ExecCondition=/usr/bin/false" in changes[2].read_text()
    service, timer = release.scanner_targets(units)
    assert f"ExecStart={scanner_python} -m app.review_intake.scan" in service.read_text() and "minutely" in timer.read_text()
    assert "catalog-intake-5090" not in changes[0].read_text()
    release.restore(units, admin, backup)
    assert not entry.exists() and not dropin.exists()
    assert not service.exists() and not timer.exists()
    (root / asset).write_text("tampered")
    with pytest.raises(ValueError, match="integrity mismatch"):
        release.verify(root)
