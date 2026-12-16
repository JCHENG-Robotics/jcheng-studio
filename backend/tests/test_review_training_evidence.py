import json

import pytest

from app.dataset_review.evidence import Evidence


@pytest.fixture
def case(tmp_path):
    file = tmp_path / "raw"
    file.write_bytes(b"raw")
    receipt = dict(scope="full-capture", result="pass", usableForTraining=True,
                   summary=dict(result="pass", usable_for_training=True), actionDifferenceFrames=0,
                   qualificationSha256="e" * 64, reportSha256="f" * 64)
    index = dict(dataset="test", source=str(tmp_path), catalogSource="/source", sourceSha256="a" * 64,
                 files={"raw": {"size": 3, "mtimeNs": file.stat().st_mtime_ns}}, fps=25, frames=25,
                 episodes={"0": dict(frames=25, fingerprint="b" * 64,
                                     views={"top": dict(file="clip.mp4", first=0, frames=25)})},
                 anomalies={}, receipt=receipt)
    info = dict(id="test", source="/source", episodes={
        0: dict(id=0, frames=25, fingerprint="b" * 64,
                views={"top": dict(path="/source/clip.mp4", start=0, end=1)})})

    def read():
        (tmp_path / "index.json").write_text(json.dumps(index))
        return Evidence(tmp_path, "ffmpeg", "ffprobe").summary(info)

    return read, index, info


def test_only_current_verified_receipt_can_qualify(case):
    read, index, info = case
    assert read()["qualified"] is True
    index["receipt"].update(status="current", qualified=True, sourceSha256="wrong", frames=75)
    info["episodes"][0]["fingerprint"] = "c" * 64
    result = read()
    assert result["qualified"] is False and result["status"] == "stale"
    assert result["sourceSha256"] == "a" * 64 and result["frames"] == 25


@pytest.mark.parametrize("overrides", [
    {"usableForTraining": "false"}, {"qualificationSha256": None}, {"reportSha256": ""},
    {"scope": "telemetry-diagnostic"}, {"actionDifferenceFrames": 3},
    {"summary": {"result": "fail", "usable_for_training": True}},
])
def test_inconsistent_or_incomplete_receipt_retains_diagnostics_only(case, overrides):
    read, index, _ = case
    index["receipt"].update(qualified=True, **overrides)
    result = read()
    assert result["status"] == "current" and result["qualified"] is False


def test_inconsistent_frame_count_is_stale(case):
    read, index, _ = case
    index["episodes"]["0"]["frames"] += 1
    assert read()["status"] == "stale"
    assert read()["qualified"] is False
