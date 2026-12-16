"""Turn verified recording copies into read-only clips, without altering the originals."""
from contextlib import closing
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

from app.dataset_review.archive_store import PREFIX, sha256
from app.dataset_review.registration import digest, identifier, number

FFMPEG = os.environ.get("STUDIO_LAN_FFMPEG", "ffmpeg")


def render(directory, index, camera, frames, inputs):
    if not re.fullmatch("[a-z0-9_]{1,40}", camera):
        raise ValueError("invalid camera")
    name = "observation.images." + camera
    folder = directory / "videos" / name
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"{index}.mp4"
    subprocess.run([FFMPEG, "-nostdin", "-loglevel", "error", "-xerror", "-threads", "2", *inputs,
                    "-map", "0:v:0", "-fps_mode", "passthrough", "-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)], timeout=1800, check=True)
    verified = json.loads(subprocess.check_output([str(Path(FFMPEG).with_name("ffprobe")), "-v", "error",
        "-select_streams", "v:0", "-count_frames", "-show_entries", "stream=nb_read_frames,duration",
        "-of", "json", str(output)], timeout=900))["streams"][0]
    duration = float(verified["duration"])
    if int(verified["nb_read_frames"]) != frames or not math.isfinite(duration) or duration <= 0:
        raise ValueError("preview frame count mismatch")
    info = output.stat()
    return name, dict(path=str(output.relative_to(directory)), start=0, end=duration,
                      fileStat=[info.st_size, info.st_mtime_ns], sha256=sha256(output))


def sqlite_details(path):
    return closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro&immutable=1", uri=True))


def metadata(db):
    rows = db.execute("SELECT details FROM episode LIMIT 2").fetchall()
    if len(rows) != 1:
        raise ValueError("ambiguous recording")
    return json.loads(rows[0][0])


def sqlite_preview(path, directory, index, stamp, target):
    with sqlite_details(path) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        row = metadata(db)
        frames, duration = row["frames"], row["duration_s"]
        if (db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or row["index"] != index
                or row["saved_at"] != stamp or row.get("excluded") or row.get("deleted")
                or not number(frames) or not frames or not 0 < duration < 86400):
            raise ValueError("invalid recording")
        role = "hand" if target == "orin-ckw" else "wrist"
        cols = {r[1] for r in db.execute("PRAGMA table_info(observations)")}
        cameras = [role]
        if "top_jpeg" in cols and db.execute("SELECT count(top_jpeg) FROM observations").fetchone()[0]:
            cameras.append("top")
        elif row.get("top_camera"):
            raise ValueError("required top camera missing")
        views = {}
        for camera in cameras:
            with tempfile.NamedTemporaryFile(dir=directory) as raw:
                count, previous = 0, -1
                for i, stamp_ns, data in db.execute(
                        f"SELECT frame_index,camera_monotonic_ns,{camera}_jpeg FROM observations ORDER BY frame_index"):
                    if (i != count or stamp_ns <= previous or not data or not data.startswith(b"\xff\xd8")
                            or not data.endswith(b"\xff\xd9")):
                        raise ValueError("invalid frame or time order")
                    raw.write(data)
                    count, previous = count + 1, stamp_ns
                if count != frames:
                    raise ValueError("recording frame count mismatch")
                raw.flush()
                name, view = render(directory, 0, camera, frames,
                                    ["-f", "mjpeg", "-framerate", str(frames / duration), "-i", raw.name])
                views[name] = view
        return row["task"], [(index, frames, views)]


def thor_preview(raw, directory, manifest):
    info = json.loads((raw / "meta/info.json").read_text())
    rows = manifest["episodes"]
    if (not rows or info["total_episodes"] != len(rows)
            or info["total_frames"] != sum(r["frames"] for r in rows)
            or not any((raw / "data").rglob("*.parquet"))):
        raise ValueError("incomplete converted source")
    results = []
    for index, row in enumerate(rows):
        if row["id"] != index or not number(row["frames"]) or not row["frames"]:
            raise ValueError("inconsistent episode list")
        views = {}
        for camera in ("top", "wrist"):
            view = row["views"][camera]
            start, end = view["start"], view["end"]
            if (not re.fullmatch(rf"videos/observation\.images\.{camera}/chunk-\d+/file-\d+\.mp4", view["path"])
                    or not 0 <= start < end < 86400 or abs((end-start)*info["fps"] - row["frames"]) > .05):
                raise ValueError("unexpected camera or time span")
            name, clip = render(directory, index, camera, row["frames"],
                                ["-ss", str(start), "-i", str(raw / view["path"]), "-t", str(end - start)])
            views[name] = clip
        results.append((row["sourceId"], row["frames"], views))
    return manifest["dataset"]["title"], results


def agx_preview(raw, directory, manifest):
    if (manifest["phase"] != "completed" or manifest["package_summary"]["result"] != "PASS"
            or not number(manifest["frames"]) or not manifest["frames"]):
        raise ValueError("AGX package not finalized")
    views = {}
    for camera in ("head", "left_wrist", "right_wrist"):
        name, clip = render(directory, 0, camera, manifest["frames"], ["-i", str(raw / f"{camera}.mp4")])
        views[name] = clip
    return manifest["task"], [(0, manifest["frames"], views)]


def group_for(target, key, title, rows, checksum, initial="pending"):
    if not identifier(title) or not rows:
        raise ValueError("missing capture title or episodes")
    batch = PREFIX + key
    episodes = []
    for i, (source, frames, views) in enumerate(rows):
        episodes.append(dict(id=i, sourceEpisode=source, sourceBatch=batch, batchId=batch,
                             batchName=title, frames=frames, views=views, technical="pending",
                             fingerprint=digest(key, source, checksum), verdict=initial))
    return dict(id=batch, archiveTarget=target, name=f"{title} · {key[:10]}", scenario="", task=title,
                sharedSource=True, episodes=episodes, archiveSha256=checksum)
