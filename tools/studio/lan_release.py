"""Seal, verify and reversibly activate a prebuilt Studio field release."""
import argparse
import gzip
import hashlib
import io
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import tarfile
import subprocess
import shutil
import tempfile


FILES = ("backend/app", "backend/tools", "configs", "packages/jcheng_core",
         "frontend/dist", "frontend/src", "frontend/package.json", "frontend/package-lock.json",
         "backend/pyproject.toml", "backend/constraints.txt", "backend/tests/fixtures",
         "frontend/e2e/consoles.mock.yaml", "tools/studio", "docs/LAN_WORKBENCH.md", "VERSION",
         "LICENSE", "THIRD_PARTY_NOTICES.md", "release/1.0.1")
REQUIRED = ("backend/app/lan/accounts.py", "backend/tools/archive_capture.py",
            "frontend/dist/index.html", "frontend/dist/qc-preview/shared.html", "backend/app/review_intake/server.py",
            "backend/app/review_intake/scan.py", "backend/app/review_intake/images.py",
            "backend/app/review_intake/reader.py", "backend/app/lan/intake.py")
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


def build(source, output):
    """Build only the checked-in HEAD, even in a checkout with local deployment files."""
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        raw = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=source)
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            archive.extractall(root, filter="data")
        frontend = root / "frontend"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("VITE_", "STUDIO_"))}
        env.update(TZ="UTC", LC_ALL="C.UTF-8")
        for command in (["npm", "ci", "--no-audit", "--no-fund"], ["npm", "run", "build"],
                        ["node_modules/.bin/vite", "build", "--config", "vite.qc-preview.config.ts"]):
            subprocess.run(command, cwd=frontend, check=True, env=env)
        dist = frontend / "dist/qc-preview"
        shutil.copyfile(dist / "qc-preview.html", dist / "shared.html")
        if not (frontend / "dist/assets").is_dir() or not (dist / "assets").is_dir():
            raise ValueError("missing compiled entry assets")
        seal(root, commit, output)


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


def scanner_targets(units):
    return [units / f"jcheng-studio-review-scan.{ext}" for ext in ("service", "timer")]


def watchdog_targets(units, admin):
    return [admin / "legacy-entry/index.html",
            units / "armpi-studio-watchdog.service.d/99-z-studio-entry.conf"]


def watchdog_entry(public):
    # This backend still serves local device APIs. Only replace its SPA root.
    return ("""<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">
<title>JCHENG Studio</title>
<script>
const studio = new URL("http://%s/");
const path = location.pathname;
if (location.hash.startsWith("#/")) {
  studio.hash = location.hash;
} else {
  if (!path.startsWith("//") && !path.startsWith("/api/") && !path.startsWith("/_studio-lan/")) {
    studio.pathname = path;
  }
  const query = new URLSearchParams(location.search);
  for (const key of ["view","tab","dataset","revision","gallery","task","batch","episode","saved","verdict","target"]) {
    if (query.has(key)) studio.searchParams.set(key, query.get(key));
  }
}
location.replace(studio.href);
</script>""" % public).encode()


def restore(units, admin, backup):
    payload = json.loads((backup / "restore.json").read_text())
    # Version 2 records the exact target paths; older backups stored a bare
    # list and are still restored by their recorded order.
    if isinstance(payload, dict):
        entries = payload.get("entries")
        if payload.get("schema") != 2 or not isinstance(entries, list):
            raise ValueError("invalid backup manifest")
    else:
        entries = payload
        known = [
            str(path) for path in targets(units, admin)
            + scanner_targets(units)
            + watchdog_targets(units, admin)
        ]
        if not isinstance(entries, list) or any(
            row.get("path") not in known for row in entries if isinstance(row, dict)
        ):
            raise ValueError("invalid backup manifest")
    changes = []
    for i, row in enumerate(entries):
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError("invalid backup entry")
        path_str = row["path"]
        path = Path(path_str)
        if not (path == Path(str(path)) and not path.is_symlink()):
            raise ValueError("invalid backup path")
        # Never restore outside the units/admin tree the caller handed in.
        allowed = (
            targets(units, admin) + scanner_targets(units) + watchdog_targets(units, admin)
        )
        if path not in allowed:
            raise ValueError(f"backup path is not a release target: {path}")
        current = digest(path.read_bytes()) if path.exists() else None
        if current not in (row["before"], row["after"]):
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
             review_host=None, review_root=None, frame_evidence=None, source_state=None, ffmpeg=None,
             studio_endpoint=None, redirect_watchdog=False, scanner_python=Path("/usr/bin/python3")):
    """Only call while the affected user services are stopped."""
    verify(root)
    for path in (root, database, state, recorder_key, frame_evidence, source_state, ffmpeg, scanner_python):
        if path and (not path.is_absolute() or not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path))):
            raise ValueError("absolute service paths without substitutions required")
    if not database.is_file() or (not source_state and (not state or not (state / "baseline.json").is_file())):
        raise ValueError("missing review database or capture baseline")
    if recorder_key and (not recorder_key.is_file() or recorder_key.stat().st_mode & 0o077
                         or not (state / "direct-orin-ti5robot.json").is_file()):
        raise ValueError("missing private Orin key or direct baseline")
    common = f"[Service]\nEnvironment=STUDIO_ARCHIVE_STATE={state}\n"
    if source_state:
        if not ffmpeg or not ffmpeg.is_file() or not ffmpeg.with_name("ffprobe").is_file():
            raise ValueError("missing video tools")
        if not scanner_python.is_file():
            raise ValueError("missing scanner interpreter")
        config = json.loads((source_state / "source.json").read_text())
        if (not review_host or not review_root or (config["host"], config["root"]) != (review_host, review_root)
                or not Path(config["askpass"]).is_file()):
            raise ValueError("inconsistent scanner configuration")
        common = ("[Service]\n"
                  f"Environment=STUDIO_REVIEW_STATE={source_state}\n"
                  f"Environment=STUDIO_INTAKE_CATALOG={source_state}/catalog.json\n"
                  f"Environment=STUDIO_LAN_FFMPEG={ffmpeg}\n"
                  "UnsetEnvironment=STUDIO_5090_SSH_HOST STUDIO_5090_SOURCE STUDIO_ARCHIVE_STATE STUDIO_ARCHIVE_REMOTE\n")
    if review_host or review_root or frame_evidence:
        if not (review_host and re.fullmatch(r"[a-zA-Z0-9.-]+", review_host)
                and review_root and re.fullmatch(r"/[\w./-]+", review_root)
                and ".." not in Path(review_root).parts and not recorder_key):
            raise ValueError("pin a shared host and absolute root without archive credentials")
        catalog_file = source_state / "catalog.json" if source_state else admin / "catalog-intake-5090.json"
        catalog = json.loads(catalog_file.read_text())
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
    if studio_endpoint:
        host, _, port = studio_endpoint.partition(":")
        if (not source_state or not re.fullmatch("[1-9][0-9]{0,4}", port) or int(port) > 65535
                or str(IPv4Address(host)) != host):
            raise ValueError("Studio endpoint needs a pinned deployment and IPv4:port")
        common += f"Environment=STUDIO_PUBLIC_ENDPOINT={studio_endpoint}\n"
    if redirect_watchdog and not studio_endpoint:
        raise ValueError("watchdog redirect needs a Studio endpoint")
    backend = f"WorkingDirectory={root}/backend\n"
    review_command = "/usr/bin/python3 -m app.review_intake.server"
    if not source_state:
        review_command = (f"/usr/bin/python3 -m tools.serve_shared_review --database {database} "
                          f"--assets {root}/frontend/dist/qc-preview "
                          f'--catalog "{admin}/catalog-intake-5090.json"')
        if frame_evidence:
            review_command += f" --frame-evidence {frame_evidence}"
    values = [
        (common + backend + f"Environment=STUDIO_LAN_ACCOUNTS={database}\n").encode(),
        (common + backend + f"Environment=STUDIO_LAN_ACCOUNTS={database}\n"
         f"ExecStart=\nExecStart={review_command}\n"
         "UnsetEnvironment=STUDIO_QC_LAN_ACCESS_ALIAS_FILE\n").encode(),
        (common + backend + (f"Environment=STUDIO_ARCHIVE_ORIN_RECORDER_KEY={recorder_key}\n" if recorder_key else "")).encode(),
        (root / "frontend/dist/qc-preview/shared.html").read_bytes(),
    ]
    backup.mkdir(mode=0o700)
    entries = []
    paths = targets(units, admin)
    if source_state:
        values[2] += b"EnvironmentFile=\nExecCondition=/usr/bin/false\n"
        paths.extend(scanner_targets(units))
        values.extend([
            ("[Unit]\nDescription=Read Studio shared review catalog\n" + common + backend +
             f"Type=oneshot\nExecStart={scanner_python} -m app.review_intake.scan\n"
             "TimeoutStartSec=300\nUMask=0077\n").encode(),
            b"[Unit]\nDescription=Refresh Studio shared review catalog\n[Timer]\nOnCalendar=minutely\n"
            b"Persistent=true\nAccuracySec=5s\n[Install]\nWantedBy=timers.target\n",
        ])
    if redirect_watchdog:
        paths.extend(watchdog_targets(units, admin))
        if not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(admin)) or (admin / "legacy-entry").is_symlink():
            raise ValueError("invalid watchdog entry directory")
        values.extend([watchdog_entry(studio_endpoint),
                       f"[Service]\nEnvironment=FRONTEND_DIST={admin}/legacy-entry\n".encode()])
    for i, (path, data) in enumerate(zip(paths, values, strict=True)):
        if path.is_symlink():
            raise ValueError(f"unexpected link {path}")
        before = path.read_bytes() if path.exists() else None
        if before is not None:
            (backup / str(i)).write_bytes(before)
        entries.append(dict(path=str(path), before=digest(before) if before is not None else None, after=digest(data)))
    replace(
        backup / "restore.json",
        json.dumps({"schema": 2, "entries": entries}, indent=2).encode(),
    )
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
    clean = commands.add_parser("build")
    clean.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    clean.add_argument("--output", type=Path, required=True)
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
    use.add_argument("--state", type=Path)
    use.add_argument("--source-state", type=Path)
    use.add_argument("--ffmpeg", type=Path)
    use.add_argument("--scanner-python", type=Path, default=Path("/usr/bin/python3"),
                     help="interpreter with scanner-requirements.txt installed (a dedicated venv)")
    use.add_argument("--recorder-key", type=Path)
    use.add_argument("--studio-endpoint", metavar="IP:PORT")
    use.add_argument("--redirect-watchdog", action="store_true")
    use.add_argument("--review-host")
    use.add_argument("--review-root")
    use.add_argument("--frame-evidence", type=Path)
    args = vars(parser.parse_args())
    command = args.pop("command")
    result = {"build": build, "seal": seal, "verify": verify, "activate": activate, "restore": restore}[command](**args)
    if result:
        print("Verified release", result)


if __name__ == "__main__":
    main()
