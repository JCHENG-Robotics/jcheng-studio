"""The data-collection inventory must load and stay internally consistent."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.data_collection import INVENTORY_SCHEMA, load_inventory  # noqa: E402


def test_inventory_loads_and_matches_its_summary() -> None:
    payload = load_inventory()
    assert payload["schema"] == INVENTORY_SCHEMA

    datasets = payload["datasets"]
    assert payload["summary"]["datasets"] == len(datasets)
    assert payload["summary"]["episodes"] == sum(d["episodes"] for d in datasets)
    assert payload["summary"]["frames"] == sum(d["frames"] for d in datasets)
    assert payload["summary"]["devices"] == len(payload["devices"])


def test_every_dataset_points_at_a_known_platform_and_scene() -> None:
    payload = load_inventory()
    platform_ids = {device["platform_id"] for device in payload["devices"]}
    scene_ids = {scene["scene_id"] for scene in payload["scenes"]}
    for dataset in payload["datasets"]:
        assert dataset["platform_id"] in platform_ids
        assert dataset["scene_id"] in scene_ids
        assert dataset["episodes"] >= 0
        assert dataset["frames"] >= 0
