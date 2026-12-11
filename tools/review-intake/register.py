"""Publish 5090 intake metadata in the workbench without transferring video."""
import csv
import fcntl
import json
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HOST = os.environ.get("JCHENG_REVIEW_RECORDER", "ums-5090@192.168.5.37")
STATE = Path(os.environ.get("JCHENG_REVIEW_STATE", str(Path.home() / ".local/state/jcheng/studio-intake-5090")))
ROOT = Path(os.environ.get("JCHENG_REVIEW_WORKSPACE", str(Path.cwd())))
OUTPUT = ROOT / "outputs/studio-qc-workspace"
HISTORY = "/home/ums-5090/261209_labpick/"
RELOCATED_HISTORY = "/home/ums-5090/studio-intake/261209_labpick/"
HISTORICAL_ROOTS = (HISTORY, RELOCATED_HISTORY)
EXCLUDED = {("piper_20261209_203322", 39), ("piper_20261209_214656", 96)}
TASKS = {
    "放置托盘": ("实验室", "放置托盘"),
    "LAB_TRAY_INSERTION": ("实验室", "放置托盘"),
    "货架取饮料瓶": ("零售", "货架取饮料瓶"),
    "桌面商品双臂交接": ("零售", "桌面商品双臂交接"),
    "桌面饼干盒双臂交接": ("零售", "桌面商品双臂交接"),
    "商品整理": ("零售", "商品整理"),
    "Ore sorting workcell": ("矿区", "Ore sorting workcell"),
    "Reagent vial transfer workcell": ("实验室", "Reagent vial transfer workcell"),
    "Merchandise shelf organizing workcell": ("零售", "Merchandise shelf organizing workcell"),
}
UNKNOWN = ("", "归属待确认")


def route(batch, episode):
    tags = episode["tasks"]
    if batch["source"].startswith(HISTORICAL_ROOTS) and tags in (["放试剂盒"], ["整理桌面"]):
        return TASKS["放置托盘"]
    matches = {TASKS.get(tag, UNKNOWN) for tag in tags}
    return next(iter(matches)) if len(matches) == 1 else UNKNOWN


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            json.dump(value, temporary, ensure_ascii=False, allow_nan=False)
            temporary.write("\n")
            temporary.flush()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def advance(store, scan, baseline, original_ids):
    fingerprints = store["fingerprints"]
    for key, reference in baseline.items():
        fingerprints.setdefault(key, reference)
    present = {batch["source"] for batch in scan["batches"]}
    for batch in scan["batches"]:
        source = batch["source"]
        if source.startswith(RELOCATED_HISTORY):
            old_source = HISTORY + batch["name"]
            previous = store["batches"].get(old_source)
            if previous and old_source not in present:
                old_keys = [(e["id"], e["fingerprint"]) for e in previous["episodes"]]
                new_keys = [(e["id"], e["fingerprint"]) for e in batch["episodes"]]
                if old_keys == new_keys:
                    entries = [{**old, "views": new["views"]}
                               for old, new in zip(previous["episodes"], batch["episodes"], strict=True)]
                    store["batches"][source] = {**batch, "episodes": entries}
                    del store["batches"][old_source]
        if not batch["source"].startswith(HISTORICAL_ROOTS):
            continue
        for episode in batch["episodes"]:
            pair = batch["name"], episode["id"]
            previous = original_ids.get(pair)
            if previous:
                fingerprints.setdefault(episode["fingerprint"], previous)
            if pair in EXCLUDED:
                fingerprints.setdefault(episode["fingerprint"], "历史清洗排除")
    waiting = list(scan["waiting"])
    seen = {}
    for batch in sorted(scan["batches"], key=lambda b: (not b["source"].startswith(HISTORICAL_ROOTS), b["source"])):
        source = batch["source"]
        revision = batch["revision"]
        seen[source] = revision
        if source in store["batches"]:
            if store["batches"][source]["revision"] != revision:
                waiting.append({"source": source, "reason": "已登记来源发生变动，等待人工核对"})
            continue
        if store["seen"].get(source) != revision:
            waiting.append({"source": source, "reason": "等待下一次扫描确认批次稳定"})
            continue
        entries = []
        for episode in batch["episodes"]:
            key = episode["fingerprint"]
            scene, task = route(batch, episode)
            pair = batch["name"], episode["id"]
            existing = fingerprints.get(key)
            if existing == "历史清洗排除" or (source.startswith(HISTORICAL_ROOTS) and pair in EXCLUDED):
                outcome, reference = "held", "历史清洗排除"
            elif existing:
                outcome, reference = "duplicate", existing
            else:
                outcome, reference = "new", f"{source}#{episode['id']}"
                fingerprints[key] = reference
            entries.append({**episode, "scenario": scene, "task": task, "outcome": outcome,
                            "reference": reference})
        store["batches"][source] = {**batch, "episodes": entries}
    store["seen"] = seen
    return waiting


def publish(store, waiting, error=None):
    groups = []
    batches = []
    for batch in store["batches"].values():
        by_task = defaultdict(list)
        counts = dict(new=0, duplicate=0, held=0)
        for episode in batch["episodes"]:
            counts[episode["outcome"]] += 1
            if episode["outcome"] == "new":
                by_task[episode["scenario"], episode["task"]].append(
                    {k: episode[k] for k in ("id", "frames", "views", "tasks", "fingerprint", "issues") if k in episode}
                )
        batches.append({"source": batch["source"], **counts})
        for (scene, task), episodes in by_task.items():
            group_id = batch["source"].removeprefix("/home/ums-5090/").replace("/", ":")
            groups.append({"id": f"5090:{group_id}:{task}", "name": batch["name"],
                           "source": batch["source"], "scenario": scene, "task": task,
                           "episodes": episodes})
    atomic_json(OUTPUT / "catalog-intake-5090.json", {
        "scannedAt": datetime.now(timezone.utc).isoformat(), "error": error,
        "batches": batches, "waiting": waiting, "groups": groups,
    })


def main(target=None):
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = STATE / "registry.json"
        store = json.loads(ledger.read_text()) if ledger.exists() else {"batches": {}, "fingerprints": {}, "seen": {}}
        try:
            response = subprocess.run([
                "ssh", "-T", "-i", str(STATE / "scan_key"), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8", HOST,
            ], capture_output=True, text=True, check=True, timeout=80)
            scan = json.loads(response.stdout)
        except (subprocess.SubprocessError, ValueError) as exc:
            print(str(exc))
            publish(store, [], "本次 5090 扫描失败，显示最近成功登记")
            raise
        baseline = {}
        for entry in json.loads((OUTPUT / "catalog-episode-lineage.json").read_text()):
            key = entry["identity"]
            if key and key.startswith("parquet:"):
                baseline[key.removeprefix("parquet:")] = f"{entry['canonicalDatasetId']}#{entry['canonicalEpisodeId']}"
        with (ROOT / "outputs/tray-insertion-179/review-all.csv").open(encoding="utf-8-sig") as f:
            original_ids = {(r["原采集批次"], int(r["原采集回合"])):
                            f"261209_labpick_clean#{r['清洗版回合']}"
                            for r in csv.DictReader(f)}
        if target:
            other_seen = {k:v for k,v in store["seen"].items() if k != target}
            prior = json.loads((OUTPUT/"catalog-intake-5090.json").read_text())
            other_waiting = [row for row in prior["waiting"] if row["source"] != target]
            scan = {name: [row for row in scan[name] if row["source"] == target]
                    for name in ("waiting","batches")}
            if not scan["waiting"] and not scan["batches"]:
                scan["waiting"].append({"source": target, "reason": "当前扫描未找到批次"})
            waiting = other_waiting + advance(store, scan, baseline, original_ids)
            store["seen"].update(other_seen)
        else:
            waiting = advance(store, scan, baseline, original_ids)
        atomic_json(ledger, store)
        publish(store, waiting)
        print(f"5090: {len(store['batches'])} batches indexed, {len(waiting)} waiting")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
