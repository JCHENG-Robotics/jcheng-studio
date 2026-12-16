"""One bounded Studio intake pass. Run independently of the web server and recorder."""
import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import json
import logging
import os
from pathlib import Path
import re
import shutil
from contextlib import closing
import sqlite3
import tempfile

from app.dataset_review import archive_store as store, review_source
from app.dataset_review.delivery import Journal
from app.dataset_review.registration import digest, inspect_groups
from app.dataset_review.workflow import Workflow
from . import archive_direct as direct
from . import archive_media as media
from . import archive_transfer as transfer

LOG = logging.getLogger(__name__)


@dataclass
class Capture:
    target: str
    key: str
    path: Path
    manifest: dict


def discover(target, folder):
    if not folder.is_dir():
        raise FileNotFoundError("source unavailable")
    if target == "thor":
        for path in sorted(folder.glob("thor-piper_*.json")):
            if path.is_symlink() or not re.fullmatch(r"thor-piper_\d{8}_\d{6}", path.stem):
                continue
            revision = path.stem.removeprefix("thor-")
            yield Capture(target, digest(target, "snapshot", path.stem), path, {"revision": revision})
    elif target == "titan-agx":
        for path in sorted(folder.glob("studio_*/completed.json")):
            native = path.parent.name
            if (not path.is_symlink() and not path.parent.is_symlink()
                    and re.fullmatch(r"studio_\d{8}_\d{6}_[a-f0-9]{8}", native)):
                yield Capture(target, digest(target, "batch", ("uuid", native)), path, {"native": native})
    elif target in ("orin-ckw", "orin-ti5robot"):
        for path in sorted(folder.glob("episode-*.sqlite3")):
            if path.is_symlink() or not re.fullmatch(r"episode-\d{6,}", path.stem):
                continue
            try:
                with media.sqlite_details(path) as db:
                    row = media.metadata(db)
                index, stamp = row["index"], row["saved_at"]
                if type(index) is not int or path.name != f"episode-{index:06d}.sqlite3" or not stamp:
                    raise ValueError("invalid saved identity")
                datetime.fromisoformat(stamp)
            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                yield Capture(target, "", path, {})
                continue
            if row.get("excluded") or row.get("deleted"):
                continue
            yield Capture(target, digest(target, "batch", ("saved", index, stamp)), path,
                          {"index": index, "stamp": stamp})


def atomic_json(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        json.dump(obj, out, sort_keys=True, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def prepare(item, raw, preview, config):
    target, source = item.target, item.path
    if target == "thor":
        manifest = json.loads(source.read_text())
        revision = item.manifest["revision"]
        if (manifest["dataset"]["id"] != source.stem or manifest["dataset"]["revision"] != revision
                or manifest["schema"] != "studio.dataset-qc-preview.v1"):
            raise ValueError("wrong snapshot")
        transfer.pull(config["thor"], Path(config["thor_root"]) / revision, raw, config["reserve"])
        title, rows = media.thor_preview(raw, preview, manifest)
    elif target == "titan-agx":
        manifest = json.loads(source.read_text())
        if manifest["episode_id"] != item.manifest["native"]:
            raise ValueError("unexpected package")
        before = transfer.inventory(source.parent)
        if shutil.disk_usage(raw).free < config["reserve"] + sum(r[0] for r in before.values()):
            raise OSError("insufficient staging space")
        shutil.copytree(source.parent, raw, dirs_exist_ok=True, symlinks=True)
        if before != transfer.inventory(raw) or before != transfer.inventory(source.parent):
            raise ValueError("package changed")
        title, rows = media.agx_preview(raw, preview, manifest)
    else:
        index, stamp = item.manifest["index"], item.manifest["stamp"]
        dest = raw / source.name
        if shutil.disk_usage(raw).free < config["reserve"] + 3 * source.stat().st_size:
            raise OSError("insufficient staging space")
        if any(Path(str(source) + ext).exists() for ext in ("-wal", "-journal")):
            raise ValueError("source being edited")
        checksum = store.sha256(source)
        shutil.copyfile(source, dest)
        if store.sha256(dest) != checksum:
            raise ValueError("copy changed")
        title, rows = media.sqlite_preview(dest, preview, index, stamp, target)
        if source.is_symlink() or store.sha256(source) != checksum:
            raise ValueError("recording changed")
        manifest = item.manifest
    atomic_json(raw.parent / "source.json", manifest)
    files = transfer.inventory(raw.parent)
    group = media.group_for(target, item.key, title, rows, digest(files))
    if inspect_groups([group])[group["id"]]["issues"]:
        raise ValueError("registration blocked")
    atomic_json(raw.parent / "sha256.json", files)
    return group


def process(item, root, config, job=None):
    ready = root / "ready" / item.key
    if ready.exists():
        if job:
            job.update("archived", key=item.key)
        return
    if job:
        job.update("checking", key=item.key)
    with tempfile.TemporaryDirectory(dir=root, prefix="work-") as folder:
        work = Path(folder)
        preview, package = work / "preview", work / "package"
        preview.mkdir()
        raw = package / "raw"
        raw.mkdir(parents=True)
        group = prepare(item, raw, preview, config)
        if job:
            job.update("publishing", size=sum(p.stat().st_size for p in package.rglob("*") if p.is_file()))
        transfer.publish(config["destination"], config["archive"], item.key, package, config["reserve"])
        if item.target in ("orin-ckw", "orin-ti5robot") and (
                item.path.is_symlink() or store.sha256(item.path) != store.sha256(raw / item.path.name)):
            raise ValueError("source edited before publication")
        if job:
            job.update("registering")
        atomic_json(preview / "group.json", group)
        preview.rename(ready)
        if job:
            job.update("archived")


def import_initial(root, source):
    """Mirror existing ckw annotations only for exact archived save identities."""
    if not source:
        return
    path = source / "reviews.sqlite3"
    if not path.is_file() or path.is_symlink():
        return
    output = root / "initial.json"
    initial = json.loads(output.read_text()) if output.exists() else {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT episode_index,saved_at,verdict,note,revision,updated_at FROM reviews"):
            key = digest("orin-ckw", "batch", ("saved", row["episode_index"], row["saved_at"]))
            if (root / "ready" / key / "group.json").is_file() and row["verdict"] in ("pass", "fail", "pending"):
                if row["revision"] > initial.get(key, {}).get("revision", 0):
                    initial[key] = {k: row[k] for k in ("verdict", "note", "revision", "updated_at")}
    if initial:
        atomic_json(output, initial)


def run(root, config, *, baseline=False, direct_baseline=None):
    if review_source.shared_only():
        raise RuntimeError("Shared review source is read-only")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    (root / "ready").mkdir(mode=0o700, exist_ok=True)
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        baseline_path = root / "baseline.json"
        if baseline:
            if baseline_path.exists():
                raise ValueError("baseline already exists")
            prior = {name: [item.key for item in discover(name, folder)]
                     for name, folder in config["sources"].items()}
            if any("" in keys for keys in prior.values()):
                raise ValueError("unreadable recording in baseline")
            atomic_json(baseline_path, prior)
            return prior
        prior = json.loads(baseline_path.read_text())
        if direct_baseline:
            return direct.sync(root, direct_baseline, config["direct"][direct_baseline], config["reserve"],
                               None, atomic_json, baseline=True)

        journal = Journal(root)

        def consume(target, scratch, job):
            items = list(discover(target, scratch))
            if len(items) != 1 or not items[0].key:
                raise ValueError("incomplete recording")
            process(items[0], root, config, job)

        held, sources, links = 0, {}, {}
        for target, fields in config.get("direct", {}).items():
            try:
                count = direct.sync(root, target, fields, config["reserve"], consume, atomic_json, journal=journal)
                journal.finish_scan(target, "direct")
                held += count
                links[target] = "held" if count else "ready"
            except Exception as exc:
                LOG.warning("Unavailable direct source %s (%s)", target, type(exc).__name__)
                journal.start(target, "direct", "文件直连").fail(exc)
                links[target] = "unavailable"
                held += 1
        for target in store.TARGETS:
            if target not in config["sources"]:
                sources[target] = "unconfigured"
                continue
            if target not in prior:
                sources[target] = "baseline"
                continue
            sources[target] = "ready"
            try:
                for item in discover(target, config["sources"][target]):
                    label = item.path.parent.name if target == "titan-agx" else item.path.name
                    if not item.key:
                        journal.start(target, "local", label).fail(ValueError("invalid recording"))
                        held += 1
                        sources[target] = "held"
                        continue
                    if item.key in prior[target] or (root / "ready" / item.key).exists():
                        continue
                    job = journal.start(target, "local", label)
                    try:
                        process(item, root, config, job)
                    except Exception as exc:
                        job.fail(exc)
                        LOG.warning("Holding %s %s (%s)", target, item.key[:12], type(exc).__name__)
                        held += 1
                        sources[target] = "held"
                journal.finish_scan(target, "local")
            except Exception as exc:
                journal.start(target, "local", "来源扫描").fail(exc)
                LOG.warning("Unavailable source %s (%s)", target, type(exc).__name__)
                sources[target] = "unavailable"
                held += 1
        try:
            import_initial(root, config["sources"].get("orin-ckw"))
        except (OSError, ValueError, sqlite3.Error) as exc:
            LOG.warning("Initial review sync unavailable (%s)", type(exc).__name__)
            held += 1
        groups = store.published(root)
        count = sum(1 for d in (root / "ready").iterdir() if store.KEY.fullmatch(d.name))
        held += count - len(groups)
        workflow = Workflow(config["database"], lambda: groups)
        inserted, queued = store.enqueue(workflow)
        report = dict(at=datetime.now(timezone.utc).isoformat(), sources=sources, archived=len(groups),
                      queued=queued, inserted=inserted, held=held)
        report["location"] = str(config["archive"])
        if links:
            report["direct"] = links
        atomic_json(root / "status.json", report)
        return report


def main():
    if review_source.shared_only():
        raise SystemExit("Shared review source is read-only")
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--baseline", action="store_true")
    modes.add_argument("--baseline-direct", choices=direct.TARGETS)
    options = parser.parse_args()
    os.umask(0o077)
    root = Path(os.environ["STUDIO_ARCHIVE_STATE"])
    lan = Path(os.environ["STUDIO_LAN_STATE"])
    sources = {"orin-ckw": Path(os.environ["JCHENG_CKW_REVIEW_ROOT"]), "thor": lan / "thor-review-registry"}
    for target, variable in [("orin-ti5robot", "STUDIO_ORIN_INBOX"), ("titan-agx", "STUDIO_AGX_INBOX")]:
        if variable in os.environ:
            sources[target] = Path(os.environ[variable])
    config = dict(sources=sources, direct=direct.configured(), database=Path(os.environ["STUDIO_REVIEW_DATABASE"]),
                  archive=os.environ["STUDIO_ARCHIVE_REMOTE"], reserve=5 * 1024**3,
                  destination=transfer.secure_remote(os.environ["STUDIO_5090_SSH_HOST"], lan / "intake-5090.sshpass"),
                  thor_root=os.environ["STUDIO_THOR_SOURCE"],
                  thor=transfer.secure_remote(os.environ["STUDIO_THOR_SSH_HOST"], lan / "thor-preview.sshpass"))
    if not config["database"].is_file():
        raise FileNotFoundError("shared review database not installed")
    if options.baseline_direct and options.baseline_direct not in config["direct"]:
        parser.error("configure the direct source first")
    print(json.dumps(run(root, config, baseline=options.baseline, direct_baseline=options.baseline_direct)))


if __name__ == "__main__":
    main()
