"""Restricted SSH reader for LeRobot metadata and telemetry."""
import hashlib
import json
import sys
import tarfile
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if __name__ == "__main__" else None

def paths(dataset):
    files = [dataset/"meta/info.json", *dataset.glob("meta/tasks.parquet"),
             *dataset.glob("meta/episodes/*/*.parquet"), *dataset.glob("meta/episodes.jsonl"),
             *dataset.glob("meta/tasks.jsonl"), *dataset.glob("data/*/*.parquet")]
    if any(not path.resolve().is_relative_to(ROOT) for path in files):
        raise ValueError("Dataset contains a link outside the shared directory")
    return sorted(files)

def inventory():
    result = []
    for info in sorted(ROOT.glob("*/meta/info.json")) + sorted(ROOT.glob("*/*/meta/info.json")):
        dataset = info.parent.parent
        if dataset.is_symlink() or not info.resolve().is_relative_to(ROOT):
            continue
        try:
            meta = json.loads(info.read_text())
            stats = [(str(path.relative_to(dataset)), path.stat().st_mtime_ns, path.stat().st_size)
                     for path in paths(dataset)]
            revision = hashlib.sha256(json.dumps(stats).encode()).hexdigest()
            videos = {}
            for movie in sorted(dataset.glob("videos/*/*/*.mp4")):
                if not movie.resolve().is_relative_to(dataset):
                    raise ValueError("Video outside dataset")
                stat = movie.stat()
                videos[str(movie.relative_to(dataset))] = [stat.st_size, stat.st_mtime_ns]
            result.append({"name":str(dataset.relative_to(ROOT)), "total":meta["total_episodes"],
                           "revision":revision,"videos":videos, "mtime":max(row[1] for row in stats)/1e9})
        except (OSError,ValueError,KeyError) as exc:
            raise ValueError("invalid dataset metadata") from exc
    return result


def main():
    mode = sys.argv[2]
    rows = inventory()
    if mode == "inventory":
        print(json.dumps(rows, ensure_ascii=False))
        return
    requested = json.load(sys.stdin)
    if mode != "telemetry" or not isinstance(requested, list) or not set(requested) <= {r["name"] for r in rows}:
        raise ValueError("Unknown dataset")
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
        for name in dict.fromkeys(requested):
            for path in paths(ROOT/name):
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Expected regular dataset file")
                archive.add(path, str(path.relative_to(ROOT)), recursive=False)


if __name__ == "__main__":
    main()
