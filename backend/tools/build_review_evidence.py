"""Index a pinned LeRobot v3 capture and attach the real Learning report."""

import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import subprocess

import numpy as np
import pyarrow.parquet as pq
import yaml
from jcheng_learning.io.hashing import root_hash


FIELDS = ("frame_index", "timestamp", "observation.state", "action")
FORMATS = ("<i8", "<f4", "<f4", "<f4")
THRESHOLDS = {"clockMissing": 0, "captureGapMs": 67, "cameraAgeMs": 67, "cameraSkewMs": 33.4,
              "commandGap": 10, "targetStep": 15, "requestDifference": 0.01, "minCommandGapFrames": 5}


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def media_index(path, probe, fps):
    proc = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_packets",
                           "-show_streams", "-show_entries", "packet=pts:stream=time_base,nb_frames",
                           "-of", "json", str(path)], check=True, capture_output=True, timeout=90)
    data = json.loads(proc.stdout)
    stream, = data["streams"]
    tick = Fraction(stream["time_base"])
    pts = sorted(int(packet["pts"]) for packet in data["packets"])
    if len(pts) != int(stream["nb_frames"]) or any(p * tick != Fraction(i, fps) for i, p in enumerate(pts)):
        raise ValueError(f"视频帧 PTS 与固定帧率不符: {path}")
    return len(pts)


def runs(label, values, threshold, minimum=1, channel=None):
    out = []
    start = None
    for index, value in enumerate([*values, 0]):
        if value > threshold:
            if start is None:
                start = index
        elif start is not None:
            if index - start >= minimum:
                out.append({"kind": label, "start": start, "end": index - 1,
                            "peak": round(max(values[start:index]), 3), "channel": channel})
            start = None
    return out


def write(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    tmp.replace(path)


def shared_fingerprint(raw, views):
    # Same canonical encoding as the shared-source-v1 scanner, including video stats.
    return hashlib.sha256(json.dumps([raw, views], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify_shared_files(local, remote):
    if set(local) != set(remote) or any(
        meta["sha256"] != remote[name]["sha256"] or meta["size"] != remote[name]["size"]
        for name, meta in local.items()
    ):
        raise ValueError("共享目录与本地核验副本的文件或内容不一致")


def build(args):
    source = args.source.resolve()
    catalog = json.loads(args.catalog.read_text())
    group, = [item for item in catalog["groups"] if item["id"] == args.dataset]
    known = {row["id"]: row for row in group["episodes"]}
    info = json.loads((source / "meta/info.json").read_text())
    fps = int(info["fps"])
    cameras = [name for name, feature in info["features"].items() if feature["dtype"] == "video"]
    labels = info["features"]["observation.state"]["names"]
    table = pq.read_table(source / "data", columns=["episode_index", *FIELDS])
    meta = {r["episode_index"]: r for r in pq.read_table(source / "meta/episodes").to_pylist()}
    if len(meta) != info["total_episodes"] or set(meta) != set(known) or table.num_rows != info["total_frames"]:
        raise ValueError("回合或总帧数与源目录登记不符")
    # Bind the provenance to the import the report verifies: it must be the
    # native root's own provenance.json, whose hash is part of that root.
    manifest = yaml.safe_load(args.native_manifest.read_text())
    provenance_path = args.native_manifest.parent / "provenance.json"
    if args.native_provenance.resolve() != provenance_path.resolve():
        raise ValueError("学习溯源文件必须是本次核验原生导入的 provenance.json")
    provenance = json.loads(provenance_path.read_text())
    if (provenance.get("schema") != "jcheng.provenance.v1"
            or provenance.get("dataset_id") != manifest["dataset_id"]):
        raise ValueError("学习溯源文件不属于本次核验的原生导入")
    expected_files = provenance["upstream"]["files"]
    actual_files = {path.relative_to(source).as_posix(): path for path in source.rglob("*") if path.is_file()}
    if set(actual_files) != {file["path"] for file in expected_files}:
        raise ValueError("Learning 导入与源文件清单不一致")
    hashes = {}
    for file in expected_files:
        name = file["path"]
        path = actual_files[name]
        sha = digest(path)
        if "sha256:" + sha != file["sha256"]:
            raise ValueError(f"Learning 导入后源文件发生变化: {name}")
        stat = path.stat()
        hashes[name] = {"sha256": sha, "size": stat.st_size, "mtimeNs": stat.st_mtime_ns}
    shared = catalog.get("catalogMode") == "shared-source-v1"
    session = group["name"]
    if shared:
        if (catalog.get("error") or not args.shared_inventory or not args.capture_session
                or not Path(group["source"]).is_relative_to(catalog["sourceRoot"])):
            raise ValueError("共享目录需要当前源文件校验清单和原始采集会话")
        proof = json.loads(args.shared_inventory.read_text())
        if (proof["host"], proof["source"]) != (catalog["sourceHost"], group["source"]):
            raise ValueError("共享目录与校验清单的来源不一致")
        verify_shared_files(hashes, proof["files"])
        session = args.capture_session
    learning = json.loads(args.report.read_text())
    if (learning["schema"] != "jcheng.dataset-quality-report.v1"
            or learning["dataset"]["id"] != manifest["dataset_id"]
            or learning["dataset"]["root_sha256"] != "sha256:" + root_hash(args.native_manifest.parent)
            or sum(row["frames"] for row in learning["episodes"]) != table.num_rows):
        raise ValueError("Learning 报告和本次核验的原生回合不一致")
    # This run intentionally does not qualify training: the Native import is for
    # telemetry diagnosis, and source licensing/calibration need separate evidence.
    receipt = {"scope": "telemetry-diagnostic", "result": learning["summary"]["result"],
               "usableForTraining": False, "reportSha256": digest(args.report),
               "learningRoot": learning["dataset"]["root_sha256"], "summary": learning["summary"],
               "checks": [{"id": check["id"], "status": check["status"], "message": check["message"]}
                          for check in learning["checks"] if check["status"] in {"fail", "warn", "inconclusive"}],
               "limitations": ["Learning 原生版本未导入图像；两路源视频通过独立逐帧 PTS 校验。",
                               "归一化关节值按 Learning 默认 PiPER 标定用于数值诊断，实机标定和训练许可尚未核验。"]}
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    episode_indexes = np.asarray(table["episode_index"])
    media = {}
    indexes = {}
    totals = Counter()
    differing_frames = 0
    for episode_id, v in sorted(known.items()):
        rows = table.filter(episode_indexes == episode_id).sort_by("frame_index")
        count = len(rows)
        arrays = [np.asarray(rows[field].to_pylist(), dtype=fmt) for field, fmt in zip(FIELDS, FORMATS, strict=True)]
        fingerprint = hashlib.sha256(b"".join(item.tobytes() for item in arrays)).hexdigest()
        if shared:
            fingerprint = shared_fingerprint(fingerprint, v["views"])
        if count != meta[episode_id]["length"] or count != v["frames"] or fingerprint != v["fingerprint"]:
            raise ValueError(f"回合 {episode_id} 与 Studio 登记不一致")
        if not np.array_equal(arrays[0], np.arange(count)) or not np.allclose(arrays[1], np.arange(count)/fps, rtol=0, atol=5e-6):
            raise ValueError(f"回合 {episode_id} 的帧时间轴异常")
        trace = [json.loads(line) for line in (source / f"meta/capture_trace/episode-{episode_id:06d}.jsonl").read_text().splitlines()]
        head, *trace = trace
        if (head["schema"] != "studio.capture_trace.v1" or head["episode_index"] != episode_id
                or head["fps"] != fps or head["session"] != session
                or [row["frame_index"] for row in trace] != list(range(count))):
            raise ValueError(f"回合 {episode_id} 缺少匹配的原始采集时序")
        follower = np.asarray([[row["follower_feedback"][name] for name in labels] for row in trace], dtype="<f4")
        returned = np.asarray([[row["follower_returned_target"][name] for name in labels] for row in trace], dtype="<f4")
        requested = np.asarray([[row["follower_input"][name] for name in labels] for row in trace], dtype="<f4")
        if not np.array_equal(follower, arrays[2]) or not np.array_equal(requested, arrays[3]):
            raise ValueError(f"回合 {episode_id} 的关节反馈或请求目标无法与转换后的动作列对齐")
        differs = np.abs(requested-returned).max(axis=1) > THRESHOLDS["requestDifference"]
        differing_frames += int(differs.sum())
        added = [row["frame_added_ns"] for row in trace]
        origin = added[0]
        capture = [(value-origin)/1e6 for value in added]
        ready = {}
        for camera in cameras:
            stamps = [row["camera_host_frame_ready_s"].get(camera.rsplit(".", 1)[1]) for row in trace]
            ready[camera] = [(stamp-origin/1e9)*1000 if stamp is not None and math.isfinite(stamp) else None for stamp in stamps]
        views = {}
        for camera in cameras:
            entry = v["views"][camera]
            rel = str(Path(entry["path"]).relative_to(group["source"]))
            if shared and (rel not in hashes or entry["fileStat"] != [
                    proof["files"][rel]["size"], proof["files"][rel]["mtimeNs"]]):
                raise ValueError("共享录像文件已更新，请重新核验")
            if rel not in media:
                media[rel] = media_index(source / rel, args.ffprobe, fps)
            start = round(entry["start"]*fps)
            end = round(entry["end"]*fps)
            if end-start != count or end > media[rel] or not all(math.isclose(x*fps,n,abs_tol=1e-6)
                    for x,n in ((entry["start"],start),(entry["end"],end))):
                raise ValueError(f"回合 {episode_id} 视频窗口不对应完整帧切片")
            views[camera] = {"file": rel, "first": start, "frames": count}
        gaps = [0., *np.diff(capture).tolist()]
        skew = [max(values)-min(values) if None not in values else 0 for values in zip(*ready.values(), strict=True)]
        flags = runs("captureGapMs", gaps, THRESHOLDS["captureGapMs"]) + runs("cameraSkewMs", skew, THRESHOLDS["cameraSkewMs"])
        for camera, checkpoints in ready.items():
            flags.extend(runs("clockMissing", [int(stamp is None) for stamp in checkpoints],
                              THRESHOLDS["clockMissing"], channel=camera))
            ages = [max(0, frame-stamp) if stamp is not None else 0 for frame,stamp in zip(capture,checkpoints,strict=True)]
            flags.extend(runs("cameraAgeMs", ages, THRESHOLDS["cameraAgeMs"], channel=camera))
        for i, name in enumerate(labels):
            # commandGap and targetStep describe the driver's returned target,
            # not the requested action column (arrays[3] is the request).
            gap = np.abs(follower[:, i]-returned[:, i]).tolist()
            step = [0., *np.abs(np.diff(returned[:, i])).tolist()]
            flags.extend(runs("requestDifference", np.abs(requested[:,i]-returned[:,i]).tolist(),
                              THRESHOLDS["requestDifference"], channel=name))
            flags.extend(runs("commandGap", gap, THRESHOLDS["commandGap"], THRESHOLDS["minCommandGapFrames"], name))
            flags.extend(runs("targetStep", step, THRESHOLDS["targetStep"], channel=name))
        flags.sort(key=lambda row: (row["start"], row["kind"], row["channel"] or ""))
        totals.update(row["kind"] for row in flags)
        indexes[str(episode_id)] = {"fingerprint": fingerprint, "frames": count, "views": views, "flags": len(flags), "actionDifferenceFrames": int(differs.sum())}
        write(args.output / f"{episode_id}.json", {
            "episode": episode_id, "fingerprint": fingerprint, "fps": fps, "names": labels,
            "captureMs": [round(x,3) for x in capture], "cameraReadyMs": {key:[round(x,3) if x is not None else None for x in val] for key,val in ready.items()},
            "state": follower.tolist(), "requested": requested.tolist(), "target": returned.tolist(), "anomalies": flags, "thresholds": THRESHOLDS,
        })
    receipt["actionDifferenceFrames"] = differing_frames
    receipt["limitations"].append(f"{differing_frames} 帧的请求与驱动返回目标有差异；动作列保存请求，驱动返回也不代表实测。")
    source_hash = hashlib.sha256("".join(f"{key}:{item['sha256']}\n" for key,item in sorted(hashes.items())).encode()).hexdigest()
    if args.qualification:
        qualification = json.loads(args.qualification.read_text())
        required_refs = ("capture_authorization_ref", "calibration_ref", "training_license_ref")
        if (qualification.get("source_sha256") != source_hash
                or not all(isinstance(qualification.get(name), str) and qualification[name].strip() for name in required_refs)
                or learning["summary"]["result"] != "pass" or learning["summary"]["usable_for_training"] is not True
                or differing_frames or any(row["images"] != row["frames"] * len(cameras) for row in learning["episodes"])):
            raise ValueError("正式训练核验要求源数据版本一致、完整图像、动作语义一致、Learning 通过及授权/标定/许可依据")
        receipt.update(scope="full-capture", usableForTraining=True, limitations=[],
                       qualificationSha256=digest(args.qualification))
    write(args.output / "index.json", {"dataset": args.dataset, "source": str(source),
        "catalogSource": group["source"], "sourceSha256": source_hash, "fps": fps, "episodes": indexes,
        "files": hashes, "receipt": receipt, "frames": table.num_rows, "anomalies": totals})
    print(json.dumps({"episodes": len(indexes), "frames": table.num_rows, "anomalies": totals,
                      "episodesWithAnomalies": sum(row["flags"] > 0 for row in indexes.values()), "learning": receipt}, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "catalog", "report", "native-provenance", "native-manifest", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--qualification", type=Path)
    parser.add_argument("--capture-session")
    parser.add_argument("--shared-inventory", type=Path)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--ffprobe", default="ffprobe")
    build(parser.parse_args())
