"""Seal, verify and reversibly activate a prebuilt Studio field release."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tarfile
import tempfile


FILES = ("backend/app", "backend/tools", "configs", "packages/jcheng_core", "review",
         "frontend/dist", "frontend/src", "frontend/package.json", "frontend/package-lock.json",
         "backend/pyproject.toml", "backend/constraints.txt", "backend/tests/fixtures",
         "frontend/e2e/consoles.mock.yaml", "tools/studio", "docs/LAN_WORKBENCH.md", "VERSION")
REQUIRED = ("backend/app/lan/accounts.py", "backend/tools/archive_capture.py",
            "frontend/dist/index.html", "frontend/dist/qc-preview/shared.html", "review/workflow.py")
RECEIPT = "studio-release.json"
UNITS = ("jcheng-studio-lan", "jcheng-review-workbench", "jcheng-studio-archive")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root):
    files = {}
    for prefix in FILES:
        source = root / prefix
        for path in sorted(source.rglob("*")) if source.is_dir() else [source]:
            name = path.relative_to(root)
            if "__pycache__" in name.parts or path.suffix == ".pyc":
                continue
            if path.is_symlink() or path.absolute() != path.resolve():
                raise ValueError(f"unexpected link {name}")
            if path.is_dir():
                continue
            if (not path.is_file() or path.suffix in {".pem", ".key", ".db", ".sqlite3", ".sshpass"}
                    or path.name.startswith(".env") or ".git" in name.parts):
                raise ValueError(f"unexpected release file {name}")
            files[str(name)] = digest(path.read_bytes())
    if not all(k in files for k in REQUIRED):
        raise ValueError("incomplete field release")
    return files


def seal(root, commit, output):
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("full commit required")
    files = inventory(root)
    receipt = json.dumps({"schema": 1, "source": commit, "files": files}, sort_keys=True, indent=2).encode()
    (root / RECEIPT).write_bytes(receipt)
    with output.open("xb") as out, gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w") as package:
            for key in sorted([*files, RECEIPT]):
                content = (root / key).read_bytes()
                if key != RECEIPT and digest(content) != files[key]:
                    raise ValueError("release changed while packing")
                info = tarfile.TarInfo(key)
                info.size = len(content)
                info.mode = 0o600
                package.addfile(info, io.BytesIO(content))
    print(digest(output.read_bytes()), output.name)


def verify(root):
    receipt = json.loads((root / RECEIPT).read_text())
    if receipt.get("schema") != 1 or inventory(root) != receipt.get("files"):
        raise ValueError("release integrity mismatch")
    return receipt["source"]


def replace(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def targets(units, admin):
    return [units / (unit + ".service.d") / "99-z-studio-release.conf" for unit in UNITS] + [admin / "shared.html"]


def restore(units, admin, backup):
    entries = json.loads((backup / "restore.json").read_text())
    changes = []
    for i, path in enumerate(targets(units, admin)):
        row = entries[i]
        current = digest(path.read_bytes()) if path.exists() else None
        if row["path"] != str(path) or path.is_symlink() or current not in (row["before"], row["after"]):
            raise ValueError(f"changed outside rollout: {path}")
        data = (backup / str(i)).read_bytes() if row["before"] else None
        if data is not None and digest(data) != row["before"]:
            raise ValueError("invalid backup")
        changes.append((path, data))
    for path, data in changes:
        if data is not None:
            replace(path, data)
        elif path.exists():
            path.unlink()


def activate(root, units, admin, backup, database, state, recorder_key,
             review_host=None, review_root=None, frame_evidence=None):
    """Only call while the affected user services are stopped."""
    verify(root)
    for path in (root, database, state, recorder_key, frame_evidence):
        if path and (not path.is_absolute() or not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path))):
            raise ValueError("absolute service paths without substitutions required")
    if not database.is_file() or not (state / "baseline.json").is_file():
        raise ValueError("missing review database or capture baseline")
    if recorder_key and (not recorder_key.is_file() or recorder_key.stat().st_mode & 0o077
                         or not (state / "direct-orin-ti5robot.json").is_file()):
        raise ValueError("missing private Orin key or direct baseline")
    common = f"[Service]\nEnvironment=STUDIO_ARCHIVE_STATE={state}\n"
    if review_host or review_root or frame_evidence:
        if not (review_host and re.fullmatch(r"[a-zA-Z0-9.-]+", review_host)
                and review_root and re.fullmatch(r"/[\w./-]+", review_root)
                and ".." not in Path(review_root).parts and not recorder_key):
            raise ValueError("pin a shared host and absolute root without archive credentials")
        catalog = json.loads((admin / "catalog-intake-5090.json").read_text())
        if (catalog.get("catalogMode") != "shared-source-v1" or catalog.get("error")
                or catalog.get("sourceHost") != review_host or catalog.get("sourceRoot") != review_root):
            raise ValueError("deployed source does not match scanner")
        common += f"Environment=STUDIO_REVIEW_HOST={review_host}\nEnvironment=STUDIO_REVIEW_ROOT={review_root}\n"
        if frame_evidence:
            proof = json.loads((frame_evidence / "index.json").read_text())
            if not any(g["id"] == proof["dataset"] and g["source"] == proof["catalogSource"]
                       for g in catalog["groups"]):
                raise ValueError("diagnostic evidence is for a different dataset")
            common += f"Environment=STUDIO_FRAME_EVIDENCE={frame_evidence}\n"
    backend = f"WorkingDirectory={root}/backend\n"
    values = [
        (common + backend + f"Environment=STUDIO_LAN_ACCOUNTS={database}\n").encode(),
        (common + f"ExecStart=\nExecStart=/usr/bin/python3 {root}/review/workflow.py\n"
         "UnsetEnvironment=STUDIO_QC_LAN_ACCESS_ALIAS_FILE\n").encode(),
        (common + backend + (f"Environment=STUDIO_ARCHIVE_ORIN_RECORDER_KEY={recorder_key}\n" if recorder_key else "")).encode(),
        (root / "frontend/dist/qc-preview/shared.html").read_bytes(),
    ]
    backup.mkdir(mode=0o700)
    entries = []
    paths = targets(units, admin)
    for i, (path, data) in enumerate(zip(paths, values)):
        if path.is_symlink():
            raise ValueError(f"unexpected link {path}")
        before = path.read_bytes() if path.exists() else None
        if before is not None:
            (backup / str(i)).write_bytes(before)
        entries.append(dict(path=str(path), before=digest(before) if before is not None else None, after=digest(data)))
    replace(backup / "restore.json", json.dumps(entries, indent=2).encode())
    # Hashed assets are immutable. Leave earlier assets available for rollback and open tabs.
    for asset in (root / "frontend/dist/qc-preview/assets").iterdir():
        dest = admin / "assets" / asset.name
        if dest.is_symlink() or (dest.exists() and dest.read_bytes() != asset.read_bytes()):
            raise ValueError("asset conflict")
        if not dest.exists():
            replace(dest, asset.read_bytes())
    try:
        for path, data in zip(paths, values):
            replace(path, data)
    except Exception:
        restore(units, admin, backup)
        raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("seal")
    pack.add_argument("--commit", required=True)
    pack.add_argument("--output", type=Path, required=True)
    check = commands.add_parser("verify")
    use = commands.add_parser("activate")
    undo = commands.add_parser("restore")
    for command in (pack, check, use):
        command.add_argument("--root", type=Path, required=True)
    for command in (use, undo):
        command.add_argument("--units", type=Path, required=True)
        command.add_argument("--admin", type=Path, required=True)
        command.add_argument("--backup", type=Path, required=True)
    use.add_argument("--database", type=Path, required=True)
    use.add_argument("--state", type=Path, required=True)
    use.add_argument("--recorder-key", type=Path)
    use.add_argument("--review-host")
    use.add_argument("--review-root")
    use.add_argument("--frame-evidence", type=Path)
    args = vars(parser.parse_args())
    command = args.pop("command")
    result = {"seal": seal, "verify": verify, "activate": activate, "restore": restore}[command](**args)
    if result:
        print("Verified release", result)


if __name__ == "__main__":
    main()
