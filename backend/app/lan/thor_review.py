"""Read-only, on-demand review proxies for the registered Thor tray batch."""

import asyncio
import json
import logging
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

from starlette.responses import FileResponse, JSONResponse

from app.dataset_review import review_source
from app.dataset_review.evidence import Evidence
from app.dataset_review.registration import catalog_groups, inspect_groups
from .capture_batches import batch_links

ROOT = Path(os.environ.get("STUDIO_LAN_STATE", Path.home() / ".config/jcheng/studio-lan"))
SOURCE = os.environ.get("STUDIO_THOR_SOURCE", "/home/ums-piper/piper_datasets/studio")
INTAKE_SOURCE = os.environ.get("STUDIO_5090_SOURCE", "/home/ums-5090/studio-intake")
MOVED_REVISION = "piper_20261212_153553"
INTAKE_CATALOG = Path(os.environ["STUDIO_INTAKE_CATALOG"]) if "STUDIO_INTAKE_CATALOG" in os.environ else None
REGISTRY = ROOT / "thor-review-registry"
REMOTE_REGISTRY = os.environ.get("STUDIO_THOR_REMOTE_REGISTRY", "/home/ums-piper/.local/share/jcheng-studio-capture/review")
LOG = logging.getLogger(__name__)
BATCH = r"(?:thor-tray-20261212|thor-piper_[0-9]{8}_[0-9]{6})"
SNAPSHOT = ROOT / "thor-tray.json"
CACHE = ROOT / "thor-tray-converted-media"
MEDIA_PATH = re.compile(rf"/episode-media/({BATCH})/([0-9]{{1,9}})-(top|wrist)\.mp4")
SNAPSHOT_PATH = re.compile(rf"/_studio-lan/thor-datasets/({BATCH})\.json")
SOURCE_VIDEO = re.compile(r"videos/observation\.images\.(top|wrist)/chunk-[0-9]+/file-[0-9]+\.mp4")
FFMPEG = os.environ.get("STUDIO_LAN_FFMPEG", "ffmpeg")


async def encode(path, revision, view):
    moved = revision == MOVED_REVISION and (ROOT / "thor-tray-5090").is_file()
    source_root = INTAKE_SOURCE if moved else SOURCE
    source = f"{source_root}/{revision}/{view['path']}"
    duration = view["end"] - view["start"]
    filename = revision + "_" + view["path"].replace("/", "_")
    chunk = CACHE / filename
    with tempfile.TemporaryDirectory(dir=CACHE) as work:
        result_mp4 = Path(work) / "preview.mp4"
        if not chunk.is_file():
            download = Path(work) / "chunk.mp4"
            with download.open("wb") as output:
                await run(
                    *ssh_command(shlex.join(["cat", source]), intake=moved), stdout=output,
                )
            download.replace(chunk)
        await run(
            str(FFMPEG), "-nostdin", "-v", "error", "-threads", "2",
            "-ss", str(view["start"]), "-i", str(chunk), "-t", str(duration),
            "-map", "0:v:0", "-vf", "fps=15,scale=640:-2",
            "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(result_mp4),
        )
        result_mp4.replace(path)


async def run(*args, stdout=None):
    process = await asyncio.create_subprocess_exec(*args, stdout=stdout)
    try:
        if await asyncio.wait_for(process.wait(), timeout=110):
            raise OSError(f"{args[0]} failed")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def ssh_command(command, *, intake=False):
    password, host = (
        ("intake-5090.sshpass", os.environ["STUDIO_5090_SSH_HOST"])
        if intake else ("thor-preview.sshpass", os.environ["STUDIO_THOR_SSH_HOST"])
    )
    return [
        "sshpass", "-f", str(ROOT / password), "ssh",
        "-o", "PubkeyAuthentication=no", "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=yes", host, command,
    ]


def checked_snapshot(path):
    data = json.loads(path.read_text())
    dataset = data["dataset"]
    revision = dataset["revision"]
    if not re.fullmatch(r"piper_[0-9]{8}_[0-9]{6}", revision):
        raise ValueError("invalid Thor dataset revision")
    if not re.fullmatch(BATCH, dataset["id"]):
        raise ValueError("invalid Thor dataset ID")
    if not data["episodes"] or not all(
        SOURCE_VIDEO.fullmatch(view["path"])
        for episode in data["episodes"] for view in episode["views"].values()
    ):
        raise ValueError("invalid Thor camera paths")
    return data


async def sync_catalog():
    registry = shlex.quote(REMOTE_REGISTRY)
    command = f"if test -d {registry}; then ls -1 -- {registry}; fi"
    with tempfile.TemporaryDirectory(dir=REGISTRY) as directory:
        scratch = Path(directory)
        listing = scratch / "index"
        with listing.open("wb") as output:
            await run(*ssh_command(command), stdout=output)
        for filename in listing.read_text().splitlines():
            if not re.fullmatch(r"piper_[0-9]{8}_[0-9]{6}\.json", filename):
                continue
            batch = "thor-" + filename
            target = REGISTRY / batch
            if target.exists() or filename == "piper_20261212_153553.json":
                continue
            candidate = scratch / filename
            with candidate.open("wb") as output:
                await run(*ssh_command(shlex.join(["cat", f"{REMOTE_REGISTRY}/{filename}"])), stdout=output)
            checked = checked_snapshot(candidate)
            if checked["dataset"]["id"] != batch.removesuffix(".json"):
                raise ValueError("Thor manifest ID does not match filename")
            candidate.replace(target)


async def monitor_catalog():
    while True:
        try:
            await sync_catalog()
        except (OSError, TimeoutError, ValueError, KeyError) as exc:
            LOG.warning("Thor catalog sync failed: %s", exc)
        await asyncio.sleep(15)


def read_inputs():
    catalog = None
    if INTAKE_CATALOG:
        try:
            catalog = json.loads(INTAKE_CATALOG.read_text())
        except (OSError, ValueError):
            LOG.warning("Shared intake catalog unavailable")
    snapshots = []
    invalid = []
    for path in [SNAPSHOT, *sorted(REGISTRY.glob("*.json"), reverse=True)]:
        batch = "thor-tray-20261212" if path == SNAPSHOT else path.stem
        if not re.fullmatch(BATCH, batch) or not path.is_file() or path.is_symlink():
            continue
        try:
            payload = checked_snapshot(path)
            if payload["dataset"]["id"] != batch or not payload["dataset"].get("title"):
                raise ValueError("snapshot identity mismatch")
            snapshots.append(payload)
        except (ValueError, TypeError, KeyError, OSError, AttributeError):
            invalid.append(batch)
    return catalog, snapshots, invalid


def collector_report(report):
    """Return capture summaries without the shared catalog or review destinations."""
    result = {**report, "batches": [{k: v for k, v in row.items() if k not in ("dataset", "registrationRevision")}
                                    for row in report["batches"]]}
    if report.get("registry"):
        registry = report["registry"]
        sources = []
        for source in registry["sources"]:
            rows = [{k: v for k, v in row.items() if k not in ("archiveDataset", "archiveRevision")}
                    for row in source["batches"]]
            sources.append({**source, "batches": rows})
        result["registry"] = {**registry, "groups": [], "sources": sources}
        result["registry"].pop("source", None)
    return result


def shared_clip(evidence, snapshot, episode, camera):
    # Only use an exact, single batch match and a current, version-bound evidence copy.
    catalog, snapshots, _ = read_inputs()
    if not catalog or not evidence:
        return None
    groups = catalog_groups(catalog)
    links = batch_links(snapshots, catalog)
    matched = [link["dataset"] for s, link in zip(snapshots, links)
               if s == snapshot and link["status"] == "matched"]
    if len(matched) != 1 or inspect_groups(groups)[matched[0]]["issues"]:
        return None
    group = next(g for g in groups if g["id"] == matched[0])
    rows = {e["id"]: e for e in group["episodes"]}
    actual, = [e for e in rows.values() if e["sourceEpisode"] == episode["sourceId"]]
    return evidence.clip(dict(group, episodes=rows), actual["id"], "observation.images." + camera)


def create_review(registry=None):
    evidence = None
    if review_source.shared_only() and os.getenv("STUDIO_FRAME_EVIDENCE"):
        evidence = Evidence(os.environ["STUDIO_FRAME_EVIDENCE"], FFMPEG, Path(FFMPEG).with_name("ffprobe"))
    REGISTRY.mkdir(mode=0o700, exist_ok=True)
    known = {}
    def get_snapshot(batch):
        path = SNAPSHOT if batch == "thor-tray-20261212" else REGISTRY / f"{batch}.json"
        if batch not in known and path.is_file():
            payload = checked_snapshot(path)
            known[batch] = (path, payload, {ep["id"]: ep for ep in payload["episodes"]})
        return known.get(batch)

    CACHE.mkdir(mode=0o700, exist_ok=True)
    encoder = asyncio.Lock()

    async def route(scope, receive, send):
        path = scope["path"]
        if path == "/_studio-lan/capture-batches":
            payload = registry.report if registry else None
            if payload is None:
                catalog, snapshots, invalid = await asyncio.to_thread(read_inputs)
                payload = {"batches": batch_links(snapshots, catalog), "invalid": invalid}
                if registry:
                    payload["registering"] = True
            if scope.get("studio_role") == "collector":
                payload = collector_report(payload)
            await JSONResponse(payload, headers={"Cache-Control": "no-store"})(scope, receive, send)
            return True
        if path == "/catalog-intake-5090.json" and review_source.shared_only():
            catalog = await asyncio.to_thread(review_source.read)
            response = JSONResponse(catalog if catalog and review_source.fresh(catalog) else None,
                                    status_code=200 if catalog and review_source.fresh(catalog) else 503,
                                    headers={"Cache-Control": "no-store"})
            await response(scope, receive, send)
            return True
        if path == "/catalog-intake-5090.json" and INTAKE_CATALOG and INTAKE_CATALOG.is_file():
            await FileResponse(INTAKE_CATALOG, media_type="application/json",
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
            return True
        if path == "/_studio-lan/thor-datasets":
            batches = {"thor-tray-20261212", *(p.stem for p in REGISTRY.glob("*.json") if re.fullmatch(BATCH, p.stem))}
            items = []
            for batch in sorted(batches, reverse=True):
                selected = get_snapshot(batch)
                if selected is None:
                    continue
                _, payload, episodes = selected
                items.append({**payload["dataset"], "episodeCount": len(episodes)})
            await JSONResponse(items, headers={"Cache-Control": "no-store"})(scope, receive, send)
            return True
        snapshot_match = SNAPSHOT_PATH.fullmatch(path)
        if snapshot_match or path == "/_studio-lan/thor-tray.json":
            batch = snapshot_match[1] if snapshot_match else "thor-tray-20261212"
            selected = get_snapshot(batch)
            if selected is None:
                try:
                    await sync_catalog()
                except (OSError, TimeoutError, ValueError, KeyError) as exc:
                    LOG.warning("Thor snapshot sync failed: %s", exc)
                selected = get_snapshot(batch)
            response = FileResponse(selected[0], media_type="application/json") if selected else JSONResponse(
                {"detail": "批次尚未入库"}, status_code=404
            )
            await response(scope, receive, send)
            return True
        match = MEDIA_PATH.fullmatch(path)
        if not match:
            return False
        batch, index, camera = match[1], int(match[2]), match[3]
        selected = get_snapshot(batch)
        episode = selected[2].get(index) if selected else None
        view = episode["views"].get(camera) if episode else None
        if not view:
            await JSONResponse({"detail": "未找到回合视角"}, status_code=404)(scope, receive, send)
            return True
        revision = selected[1]["dataset"]["revision"]
        if review_source.shared_only() and revision == MOVED_REVISION:
            try:
                video = await asyncio.to_thread(shared_clip, evidence, selected[1], episode, camera)
            except (KeyError, ValueError, TypeError, OSError, AttributeError, subprocess.SubprocessError):
                video = None
            response = FileResponse(video, media_type="video/mp4", headers={
                "Cache-Control": "private, no-store"}) if video else JSONResponse(
                {"detail": "共享源与帧证据未能核对，已暂停历史回放"}, status_code=503)
            await response(scope, receive, send)
            return True
        video = CACHE / f"{batch}-{index}-{camera}.mp4"
        if not video.is_file():
            async with encoder:
                if not video.is_file():
                    try:
                        await encode(video, revision, view)
                    except (OSError, TimeoutError):
                        await JSONResponse({"detail": "Thor 回放暂不可用，请重试"}, status_code=503)(
                            scope, receive, send
                        )
                        return True
        await FileResponse(video, media_type="video/mp4")(scope, receive, send)
        return True

    return route
