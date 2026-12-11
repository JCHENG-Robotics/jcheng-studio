"""Read finalized LeRobot v3 metadata on the recorder. Output JSON only."""
import hashlib
import json
import math
import os
import re
import subprocess
import time
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

HOME = Path.home()
INTAKE = HOME / "studio-intake"
HISTORICAL = HOME / "261209_labpick"
RELOCATED = INTAKE / HISTORICAL.name
ROOTS = (HISTORICAL if HISTORICAL.is_dir() else RELOCATED, INTAKE)
KNOWN_EXPORTS = {"261209_labpick_clean", "261209_labpick_merged", "own-real-piper_x-2026-12-09-000001"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}")
FIELDS = ("episode_index", "frame_index", "timestamp", "observation.state", "action")
FORMATS = ("data", "meta", "videos")
QUIET_SECONDS = 90


def files_in(batch):
    paths = sorted(path for part in FORMATS for path in (batch / part).rglob("*") if path.is_file())
    if not paths or any(not path.resolve().is_relative_to(batch) for path in paths):
        raise ValueError("目录缺文件或包含越界链接")
    return paths


def signature(batch, paths):
    records = [(str(path.relative_to(batch)), path.stat().st_ino, path.stat().st_size, path.stat().st_mtime_ns)
               for path in paths]
    if time.time_ns() - max(row[3] for row in records) < QUIET_SECONDS * 10**9:
        raise ValueError("批次仍在静置确认")
    return hashlib.sha256(json.dumps(records).encode()).hexdigest()


def writer_paths():
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            for fd in (process / "fd").iterdir():
                try:
                    target = os.readlink(fd)
                    if not any(target.startswith(str(root) + "/") for root in ROOTS):
                        continue
                    flags = next(line.split()[1] for line in (process / "fdinfo" / fd.name).read_text().splitlines()
                                 if line.startswith("flags:"))
                    if int(flags, 8) & os.O_ACCMODE:
                        yield Path(target)
                except (OSError, StopIteration):
                    continue
        except OSError:
            continue


def video_duration(path):
    probe = subprocess.run(
        ["/usr/bin/ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=duration:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=15,
    )
    details = json.loads(probe.stdout)
    stream, = details["streams"]
    duration = float(stream.get("duration") or details["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("录像时长无效")
    return duration


def scan(batch):
    paths = files_in(batch)
    revision = signature(batch, paths)
    info = json.loads((batch / "meta/info.json").read_text())
    if info.get("codebase_version") != "v3.0" or not info.get("total_episodes"):
        raise ValueError("等待完整的 LeRobot v3 批次")
    count, total, fps = info["total_episodes"], info["total_frames"], info["fps"]
    cameras = sorted(key for key, spec in info["features"].items() if spec["dtype"] == "video")
    if not cameras or fps <= 0 or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", key) for key in cameras):
        raise ValueError("缺少有效视频视角或帧率")
    durations, sources, runs = {}, {}, {}
    for path in sorted(batch.glob("data/*/*.parquet")):
        if path not in paths:
            raise ValueError("回合数据不可读")
        table = pq.read_table(path, columns=list(FIELDS))
        groups = table.group_by("episode_index").aggregate([("frame_index", "count")])
        for episode_id in groups["episode_index"].to_pylist():
            rows = table.filter(np.asarray(table["episode_index"]) == episode_id).sort_by("frame_index")
            if episode_id in runs or list(rows["frame_index"].to_pylist()) != list(range(len(rows))):
                raise ValueError("回合帧索引不连续或重复")
            digest = hashlib.sha256()
            for field, dtype in zip(FIELDS[1:], ("<i8", "<f4", "<f4", "<f4"), strict=True):
                array = np.asarray(rows[field].to_pylist(), dtype=dtype)
                if not np.isfinite(array).all():
                    raise ValueError("状态、动作或时间戳异常")
                digest.update(array.tobytes())
            times = np.asarray(rows["timestamp"].to_pylist())
            steps = np.diff(times)
            issues = []
            if (steps <= 0).any():
                issues.append("时间戳存在倒退或重复")
            if (steps > 2.5 / fps).any():
                issues.append("采样间隔异常，可能缺帧")
            runs[episode_id] = (len(rows), digest.hexdigest(), str(path.relative_to(batch)), issues)
    for path in sorted(batch.glob("meta/episodes/*/*.parquet")):
        for row in pq.read_table(path).to_pylist():
            episode_id = row["episode_index"]
            frames, digest, data_path, issues = runs[episode_id]
            expected_data = f"data/chunk-{row['data/chunk_index']:03d}/file-{row['data/file_index']:03d}.parquet"
            if episode_id in sources or frames != row["length"] or expected_data != data_path:
                raise ValueError("回合元数据与数据文件不一致")
            views = {}
            for camera in cameras:
                key = f"videos/{camera}/"
                chunk, file, start, end = (row[key + k] for k in ("chunk_index","file_index","from_timestamp","to_timestamp"))
                media = batch / f"{key}chunk-{chunk:03d}/file-{file:03d}.mp4"
                if media not in paths or not (0 <= start < end):
                    raise ValueError("录像文件或时间段缺失")
                if media not in durations:
                    durations[media] = video_duration(media)
                tolerance = max(0.15, 3 / fps)
                if end > durations[media] + tolerance or abs(end - start - frames / fps) > tolerance:
                    raise ValueError("录像时间段和回合帧数不匹配")
                views[camera] = {"path": str(media), "start": start, "end": end}
            sources[episode_id] = {"id": episode_id, "frames": frames, "fingerprint": digest,
                                   "tasks": row["tasks"], "views": views, "issues": issues}
    if set(sources) != set(range(count)) or set(sources) != set(runs) or sum(e["frames"] for e in sources.values()) != total:
        raise ValueError("回合或帧总数与数据不一致")
    if signature(batch, files_in(batch)) != revision:
        raise ValueError("读取期间原批次发生变化")
    return {"source": str(batch), "name": batch.name, "revision": revision,
            "episodes": [sources[i] for i in sorted(sources)]}


def main():
    batches, waiting = [], []
    writers = list(writer_paths())
    for root in ROOTS:
        if not root.is_dir() or root.is_symlink():
            waiting.append({"source": str(root), "reason": "扫描目录不可用"})
            continue
        for batch in sorted(root.iterdir()):
            if batch == RELOCATED or (root == INTAKE and batch.name in KNOWN_EXPORTS):
                continue
            if not NAME.fullmatch(batch.name) or not batch.is_dir() or batch.is_symlink():
                continue
            if any(path.is_relative_to(batch) for path in writers):
                waiting.append({"source": str(batch), "reason": "采集程序仍在写入"})
                continue
            try:
                batches.append(scan(batch))
            except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
                waiting.append({"source": str(batch), "reason": str(exc)})
    print(json.dumps({"batches": batches, "waiting": waiting}, ensure_ascii=False, allow_nan=False))


def dispatch():
    command = os.getenv("SSH_ORIGINAL_COMMAND", "")
    if not command:
        return main()
    prefix, separator, encoded = command.partition(" ")
    if prefix == "learning-check" and encoded == "own-real-piper_x-2026-12-09-000001":
        dataset = INTAKE / encoded
        if not dataset.is_dir() or dataset.is_symlink():
            raise ValueError("Learning 原生数据集不可用")
        learning = HOME / "labpick_merge/jcheng_learning_src"
        result = subprocess.run([str(learning / ".venv/bin/python"), "-m", "jcheng_learning.cli",
                                 "validate", str(dataset), "--json"],
                                env={**os.environ, "PYTHONPATH": str(learning / "src")}, timeout=570)
        # The validator writes an inspectable report even on quality failures.
        if result.returncode not in (0, 1, 2):
            raise SystemExit(result.returncode)
        return
    if prefix != "preview" or not separator or len(encoded) > 4096:
        raise ValueError("不支持的读取请求")
    view = json.loads(bytes.fromhex(encoded))
    path = Path(view["path"]).resolve(strict=True)
    if not any(path.is_relative_to(root) for root in ROOTS) or path.suffix != ".mp4":
        raise ValueError("录像路径超出扫描目录")
    start, end = float(view["start"]), float(view["end"])
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= video_duration(path) + 0.15):
        raise ValueError("录像区间无效")
    start = max(start, end - 8)
    subprocess.run(["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-i", str(path),
                    "-t", str(end - start), "-map", "0:v:0", "-an", "-vf", "scale=480:-2,fps=12",
                    "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-movflags", "empty_moov+frag_keyframe", "-f", "mp4", "pipe:1"],
                   stdout=sys.stdout.buffer, check=True, timeout=20)


if __name__ == "__main__":
    dispatch()
