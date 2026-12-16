"""Read version-bound frame evidence and serve frame-preserving episode clips."""

from pathlib import Path
from threading import Lock
import json
import os
import re
import subprocess
import tempfile


class Evidence:
    def __init__(self, root, ffmpeg, ffprobe):
        self.root = Path(root)
        self.ffmpeg = str(ffmpeg)
        self.ffprobe = str(ffprobe)
        self.encoder = Lock()

    def index(self, dataset):
        path = self.root / "index.json"
        if not path.is_file():
            return None
        value = json.loads(path.read_text())
        return value if value["dataset"] == dataset else None

    def current(self, info, index):
        if not index or info.get("source") != index["catalogSource"] or len(info["episodes"]) != len(index["episodes"]):
            return False
        if not index["files"] or not index["episodes"] or index["frames"] != sum(
                row["frames"] for row in info["episodes"].values()):
            return False
        source = Path(index["source"])
        for name, proof in index["files"].items():
            try:
                stat = (source / name).stat()
            except OSError:
                return False
            if stat.st_size != proof["size"] or stat.st_mtime_ns != proof["mtimeNs"]:
                return False
        for episode in info["episodes"].values():
            record = index["episodes"].get(str(episode["id"]))
            if (not record or record["fingerprint"] != episode["fingerprint"]
                    or record["frames"] != episode["frames"]):
                return False
            if set(record["views"]) != set(episode["views"]):
                return False
            for camera, stream in record["views"].items():
                view = episode["views"][camera]
                if (stream["frames"] != episode["frames"]
                        or view["path"] != str(Path(index["catalogSource"]) / stream["file"])
                        or abs(view["start"]*index["fps"] - stream["first"]) > 1e-6
                        or abs(view["end"]*index["fps"] - stream["first"] - stream["frames"]) > 1e-6):
                    return False
        return True

    def summary(self, info):
        index = self.index(info.get("id"))
        if not index:
            return {"status": "missing", "qualified": False}
        receipt = index["receipt"]
        current = self.current(info, index)
        # A diagnostic receipt may carry extra fields. Derive eligibility and
        # source identity here, even when a saved receipt contains old values.
        summary = receipt.get("summary") or {}
        qualified = (current and receipt.get("scope") == "full-capture"
                     and receipt.get("result") == summary.get("result") == "pass"
                     and receipt.get("usableForTraining") is True
                     and summary.get("usable_for_training") is True
                     and receipt.get("actionDifferenceFrames") == 0
                     and all(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
                             for value in (receipt.get("qualificationSha256"), receipt.get("reportSha256"),
                                           index.get("sourceSha256"))))
        return {**receipt, "status": "current" if current else "stale", "qualified": qualified,
                "sourceSha256": index["sourceSha256"], "frames": index["frames"],
                "episodeCount": len(index["episodes"]), "anomalies": index["anomalies"]}

    def admission(self, info, summary):
        root = self.root.parent / "thor-admission-evidence"
        path = root / "dossier.json"
        if summary.get("status") != "current" or not path.is_file():
            return None
        dossier = json.loads(path.read_text())
        if dossier["dataset"] != info.get("id") or dossier["sourceSha256"] != summary["sourceSha256"]:
            return None
        return dossier

    def admission_source(self, key):
        files = {"capture": "thor-capture-journal.txt", "driver": "thor-driver-and-recorder.txt",
                 "software-learning": "software-map-learning-report.json"}
        if key not in files:
            return None
        path = self.root.parent / "thor-admission-evidence" / files[key]
        if not path.is_file() or path.stat().st_size > 256 * 1024:
            return None
        return files[key], path.read_bytes()

    def episode(self, info, number, signals=False):
        index = self.index(info["id"])
        if not self.current(info, index):
            return None
        row = index["episodes"].get(str(number))
        if not row:
            return None
        if signals:
            result = json.loads((self.root / f"{number}.json").read_text())
            if result["fingerprint"] != row["fingerprint"]:
                return None
        else:
            result = {}
        views = {key: {name: value for name,value in spec.items() if name != "file"}
                 for key,spec in row["views"].items()}
        return {**result, "fps": index["fps"], "frames": row["frames"], "views": views,
                "flags": row["flags"], "fingerprint": row["fingerprint"]}

    def clip(self, info, number, camera):
        index = self.index(info["id"])
        if not self.current(info, index):
            return None
        entry = index["episodes"].get(str(number), {}).get("views", {}).get(camera)
        if not entry or not re.fullmatch(r"[A-Za-z0-9_.-]+", camera):
            return None
        fps, first, frames = index["fps"], entry["first"], entry["frames"]
        if not index["files"] or not index["episodes"] or index["frames"] != sum(
                row["frames"] for row in info["episodes"].values()):
            return False
        source = Path(index["source"]) / entry["file"]
        cache = self.root / "clips" / index["sourceSha256"]
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        output = cache / f"{number}-{camera}.mp4"
        if output.is_file():
            return output
        with self.encoder:
            if output.is_file():
                return output
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                movie = Path(tmp) / "clip.mp4"
                filters = f"settb=expr=1/{fps},trim=start_pts={first}:end_pts={first+frames},setpts=PTS-STARTPTS"
                subprocess.run([self.ffmpeg, "-nostdin", "-v", "error", "-threads", "2", "-copyts",
                                "-ss", str(max(0,first-3)/fps), "-i", str(source), "-map", "0:v:0", "-an",
                                "-vf", filters, "-fps_mode", "passthrough", "-c:v", "libx264", "-threads", "2",
                                "-preset", "fast", "-crf", "18", "-g", str(fps), "-pix_fmt", "yuv420p",
                                "-movflags", "+faststart", str(movie)], check=True, timeout=70, capture_output=True)
                result = subprocess.run([self.ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                         "stream=nb_frames,avg_frame_rate,start_time", "-of", "json", str(movie)],
                                        check=True, capture_output=True, timeout=15)
                stream, = json.loads(result.stdout)["streams"]
                if (int(stream["nb_frames"]) != frames or stream["avg_frame_rate"] != f"{fps}/1"
                        or float(stream["start_time"]) != 0):
                    raise ValueError("帧级录像生成校验失败")
                os.chmod(movie, 0o600)
                movie.replace(output)
        return output
