"""Optional, read-only SSH sources for finalized Orin and Titan recordings."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

from . import archive_transfer as transfer
from . import archive_recorder as recorder

TARGETS = {"orin-ti5robot": "ORIN", "titan-agx": "AGX"}
PATTERNS = {"orin-ti5robot": r"episode-[0-9]{6,}\.sqlite3",
            "titan-agx": r"studio_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}"}

# The source runs only a read-only listing and byte checks. The marker must be
# finalized before an AGX directory is eligible for the first inventory.
LIST = r'''
import json,re,sys
from pathlib import Path
root=Path(sys.argv[1])
pattern=sys.argv[2]
if root.resolve()!=root.absolute() or not root.is_dir():
    raise ValueError("invalid source")
rows={}
for path in sorted(root.iterdir()):
    if not re.fullmatch(pattern,path.name):
        continue
    marker=path if path.suffix==".sqlite3" else path/"completed.json"
    if path.is_symlink() or marker.is_symlink():
        raise ValueError("unexpected link")
    if marker==path and any(Path(str(path)+x).exists() for x in ("-wal","-journal")):
        raise ValueError("recording being edited")
    if not marker.is_file():
        continue
    stat=marker.stat()
    rows[path.name]=[stat.st_size,stat.st_mtime_ns]
print(json.dumps(rows))
'''

FILE = r'''
from pathlib import Path
import hashlib,json,sys
path=Path(sys.argv[1])
if not path.is_file() or path.resolve()!=path.absolute() or any(
        Path(str(path)+x).exists() for x in ("-wal","-journal")):
    raise ValueError("not a finalized recording")
h=hashlib.sha256()
with path.open("rb") as stream:
    for block in iter(lambda: stream.read(1024*1024),b""):
        h.update(block)
print(json.dumps([path.stat().st_size,h.hexdigest()]))
'''


def configured():
    result = {}
    for target, prefix in TARGETS.items():
        fields = tuple(os.getenv(f"STUDIO_ARCHIVE_{prefix}_{field}", "") for field in ("HOST", "ROOT", "IDENTITY"))
        if any(fields):
            result[target] = fields
    key = os.getenv("STUDIO_ARCHIVE_ORIN_RECORDER_KEY")
    if key:
        if "orin-ti5robot" in result:
            raise ValueError("select one Orin source")
        result["orin-ti5robot"] = ("recorder", os.getenv("STUDIO_ARCHIVE_ORIN_RECORDER_PORT", "18089"), key)
    return result


def endpoint(host, directory, identity):
    if (not re.fullmatch(r"[a-z0-9_][a-z0-9_-]*@[a-zA-Z0-9.-]+", host)
            or not directory or not identity or not Path(identity).is_absolute() or not Path(identity).is_file()):
        raise ValueError("incomplete direct archive configuration")
    directory = transfer.remote_path(directory)
    if Path(directory) == Path("/"):
        raise ValueError("use a dedicated recording directory")
    return (["ssh", "-T", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
             "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=6",
             "-o", "ClearAllForwardings=yes", "-i", identity], host), directory


def copy_episode(remote, path, scratch, reserve):
    ssh, host = remote
    before = json.loads(transfer.execute(remote, FILE, [path]))
    if shutil.disk_usage(scratch).free < reserve + before[0]:
        raise OSError("insufficient staging space")
    subprocess.run(["rsync", "-t", "--protect-args", "-e", shlex.join(ssh),
                    f"{host}:{path}", str(scratch) + "/"], timeout=3600, check=True)
    if (transfer.inventory(scratch) != {path.name: before}
            or json.loads(transfer.execute(remote, FILE, [path])) != before):
        raise ValueError("recording changed during transfer")


def sync(root, target, fields, reserve, consume, save, *, baseline=False, journal=None):
    """Called under the archive lock. A receipt advances only after verification."""
    path = root / ("direct-" + target + ".json")
    if baseline == path.exists():
        raise ValueError("direct source baseline already exists" if baseline else "direct baseline required")
    via_recorder = target == "orin-ti5robot" and fields[0] == "recorder"
    if via_recorder:
        _, port, key_file = fields
        identity = ["recorder", port]
    else:
        remote, folder = endpoint(*fields)
        identity = [remote[1], folder]
    if not baseline:
        receipt = json.loads(path.read_text())
        if receipt["source"] != identity:
            raise ValueError("direct source changed")
    pattern = PATTERNS[target]
    current = (recorder.listing(port, key_file) if via_recorder else
               json.loads(transfer.execute(remote, LIST, [folder, pattern])))
    if not isinstance(current, dict) or any(not re.fullmatch(pattern, name) for name in current):
        raise ValueError("invalid recording list")
    if baseline:
        save(path, {"source": identity, "files": current})
        return len(current)
    held = 0
    for name, version in current.items():
        if name in receipt["files"]:
            if receipt["files"][name] != version:
                if journal:
                    journal.start(target, "direct", name).fail(ValueError("recording changed"))
                held += 1
            continue
        job = journal.start(target, "direct", name) if journal else None
        try:
            with tempfile.TemporaryDirectory(dir=root, prefix="incoming-") as tmp:
                scratch = Path(tmp)
                if via_recorder:
                    recorder.copy(port, key_file, name, version, scratch, reserve)
                elif target == "titan-agx":
                    (scratch / name).mkdir()
                    transfer.pull(remote, Path(folder) / name, scratch / name, reserve)
                else:
                    copy_episode(remote, Path(folder) / name, scratch, reserve)
                if job:
                    consume(target, scratch, job)
                else:
                    consume(target, scratch)
                receipt["files"][name] = version
                save(path, receipt)
        except Exception as exc:
            if job:
                job.fail(exc)
            held += 1
    return held
