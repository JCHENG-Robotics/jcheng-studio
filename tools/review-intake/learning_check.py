"""Run the Learning validator and publish reports for the matching catalog dataset."""
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from register import STATE, atomic_json

CHECKS = {
    "261209_labpick_clean": ("5090", "own-real-piper_x-2026-12-09-000001"),
    "jcr-mmr-002-20261109-cookie-22": ("local", "01_Projects/3P1_renew/phase1-jcr-mmr-002/native/jcr-mmr-002-20261109-cookie-22"),
    "own-real-piper_x-20261129-000004": ("local", "datasets/jcheng-native/own-real-piper_x-20261129-000004"),
}
REPORTS = STATE / "learning"


def save_report(dataset, report):
    expected = Path(CHECKS[dataset][1]).name
    if report.get("schema") != "jcheng.dataset-quality-report.v1" or report["dataset"]["id"] != expected:
        raise ValueError("Learning 报告与数据集不匹配")
    REPORTS.mkdir(exist_ok=True, parents=True)
    atomic_json(REPORTS / f"{dataset}.json", report)


def run(dataset):
    kind, path = CHECKS[dataset]
    if kind == "5090":
        from workflow import ssh_command
        command = ssh_command() + ["learning-check " + path]
    else:
        binary = Path.home() / "01_Projects/jcheng-robotics/jcheng-learning/.venv/bin/jcheng-dataset"
        command = [str(binary), "validate", str(Path.home()/path), "--json"]
    result = subprocess.run(command, capture_output=True, timeout=600)
    save_report(dataset, json.loads(result.stdout))


def state_path(dataset):
    return REPORTS / f"{dataset}.status.json"


if __name__ == "__main__":
    dataset = sys.argv[1]
    if dataset not in CHECKS:
        raise SystemExit("未登记的 Learning 数据集")
    REPORTS.mkdir(exist_ok=True, parents=True)
    atomic_json(state_path(dataset), {"state": "running", "at": datetime.now(timezone.utc).isoformat()})
    try:
        if len(sys.argv) == 3:
            deadline = time.monotonic() + 450
            path = Path(sys.argv[2])
            while True:
                try:
                    report = json.loads(path.read_text())
                except json.JSONDecodeError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(3)
                else:
                    save_report(dataset, report)
                    break
        else:
            run(dataset)
    except Exception:
        atomic_json(state_path(dataset), {"state": "error", "at": datetime.now(timezone.utc).isoformat()})
        raise
    atomic_json(state_path(dataset), {"state": "done", "at": datetime.now(timezone.utc).isoformat()})
