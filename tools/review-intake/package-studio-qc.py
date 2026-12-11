import csv
import hashlib
import json
import re
import sys
from pathlib import Path

build = Path(sys.argv[1]).resolve()
output = Path("outputs/studio-qc-workspace")
output.mkdir(exist_ok=True)
ledger = Path("outputs/tray-insertion-179/review-all.csv")
rows = list(csv.DictReader(ledger.open(encoding="utf-8-sig")))
assert len(rows) == 179
source_ids = sorted({row["原采集批次"] for row in rows})
batches = [
    {"id": f"batch-{i}", "name": f"采集批次 {i:02d}", "timeLabel": f"{key[-6:-4]}:{key[-4:-2]}:{key[-2:]}"}
    for i, key in enumerate(source_ids, 1)
]
batch_ids = {source: batch["id"] for source, batch in zip(source_ids, batches, strict=True)}
verdicts = {"录像初审通过": "pass", "待确认": "pending", "失败": "fail"}
episodes = [
    {
        "id": int(row["清洗版回合"]), "batchId": batch_ids[row["原采集批次"]],
        "sourceId": int(row["原采集回合"]), "frames": int(row["帧数"]),
        "technical": {"通过": "pass", "失败": "fail", "待确认": "pending"}[row["结构检查"]],
        "verdict": verdicts[row["录像判定"]], "note": row["复核说明"],
        "views": {
            key: {"path": row[f"{label}视频"], "start": float(row[f"{label}开始秒"]), "end": float(row[f"{label}结束秒"])}
            for key, label in (("top", "俯视"), ("wrist", "腕部"))
        },
    }
    for row in rows
]
assert sum(episode["verdict"] == "pending" for episode in episodes) == 1
classification = json.loads(Path(sys.argv[2]).read_text())
revision = "sha256:" + hashlib.sha256(ledger.read_bytes()).hexdigest()
assert classification["dataset_id"] == "261209_labpick_clean"
assert classification["dataset_revision"] == revision
assert classification["episode_count"] == len(episodes)
snapshot = {
    "schema": "studio.dataset-qc-preview.v1",
    "dataset": {
        "id": "261209_labpick_clean", "revision": revision,
        "title": "托盘插入示教", "platform": "PiPER X", "dateLabel": "采集 2026-12-09",
        "scenario": classification["scenario_title"], "scenarioId": classification["scenario_id"],
        "taskId": classification["task_id"], "taskTitle": classification["task_title"],
        "format": "LeRobot v3", "sample": False, "training": "pending",
    },
    "batches": batches,
    "episodes": episodes,
}
for episode in episodes:
    for camera, view in episode["views"].items():
        preview = f"episode-media/{episode['id']:03d}-{camera}.mp4"
        if (output / preview).is_file():
            view["preview"] = preview

def inline_build(entry, *, embedded_snapshot=None, review_href=None):
    raw = (build / entry).read_text()
    js_match = re.search(r'<script type="module"[^>]+src="(\./[^"]+)"[^>]*></script>', raw)
    css_match = re.search(r'<link rel="stylesheet"[^>]+href="(\./[^"]+)"[^>]*>', raw)
    assert js_match and css_match, raw
    js = (build / js_match.group(1)).read_text()
    css = (build / css_match.group(1)).read_text()
    assert "</script" not in js.lower() and "</style" not in css.lower()
    raw = raw.replace(js_match.group(0), "").replace(css_match.group(0), "<style>\n" + css + "\n</style>")
    extra = ""
    if embedded_snapshot is not None:
        encoded = json.dumps(embedded_snapshot, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        extra += f'<script type="application/json" id="qc-snapshot">{encoded}</script>\n'
    if review_href is not None:
        raw = raw.replace('data-review-href="./qc-preview.html"', f'data-review-href="{review_href}"')
    return raw.replace("</body>", extra + f'<script type="module">\n{js}\n</script>\n</body>')

dedup_summary = output / "catalog-dedup-summary.json"
if dedup_summary.is_file():
    snapshot["catalogDedup"] = json.loads(dedup_summary.read_text())

media_index = output / "review-media-index.json"
extra_snapshots = Path("work/extra-review-snapshots.json")
if media_index.is_file() and extra_snapshots.is_file():
    review_media = json.loads(media_index.read_text())
    if snapshot["dataset"]["id"] in review_media:
        review_media[snapshot["dataset"]["id"]]["playableEpisodes"] = sum(
            any(view.get("preview") for view in episode["views"].values()) for episode in episodes
        )
    snapshot["reviewMedia"] = review_media
    datasets = json.loads(extra_snapshots.read_text())
    (output / "catalog-review-snapshots.json").write_text(json.dumps(datasets, ensure_ascii=False, separators=(",", ":")) + "\n")
    for dataset_id, extra in datasets.items():
        page = review_media[dataset_id]["page"]
        assert re.fullmatch(r"[A-Za-z0-9_-]+\.review\.html", page)
        extra["reviewMedia"] = review_media
        if "catalogDedup" in snapshot:
            extra["catalogDedup"] = snapshot["catalogDedup"]
        (output / page).write_text(inline_build("qc-preview.html", embedded_snapshot=extra))

(output / "index.html").write_text(inline_build("qc-preview.html", embedded_snapshot=snapshot))
(output / "capture-preview.html").write_text(inline_build("capture-preview.html", review_href="./index.html"))
(output / "snapshot.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
print(f"{len(episodes)} review episodes, {sum(e['frames'] for e in episodes):,} frames; independent review and capture pages")
