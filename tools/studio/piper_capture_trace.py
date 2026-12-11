"""Record per-frame provenance alongside the existing Orin LeRobot dataset."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
import uuid


def numeric_channels(values):
    if not isinstance(values, dict):
        return None
    channels = {}
    for key, value in values.items():
        if not isinstance(value, (str, bytes)) and getattr(value, "ndim", 0) == 0:
            try:
                channels[key] = float(value)
            except (ValueError, TypeError, OverflowError):
                continue
    return channels


def record_phase(loop, rows, **kwargs):
    robot, dataset = kwargs["robot"], kwargs["dataset"]
    if dataset is None:
        return loop(**kwargs)
    teleop = kwargs.get("teleop")
    observation = robot.get_observation
    send = robot.send_action
    add_frame = dataset.add_frame
    cameras = getattr(robot, "cameras", {})
    sdk = getattr(getattr(robot, "bus", None), "piper", None)
    tick = {}

    def observe(*args, **options):
        tick.clear()
        tick["observation_read_begin_ns"] = time.perf_counter_ns()
        values = observation(*args, **options)
        tick["observation_read_end_ns"] = time.perf_counter_ns()
        tick["follower_feedback"] = numeric_channels(values)
        times = {}
        for name, camera in cameras.items():
            if name in values and hasattr(camera, "frame_lock"):
                with camera.frame_lock:
                    timestamp = getattr(camera, "latest_timestamp", None)
                    times[name] = timestamp if values[name] is camera.latest_frame else None
        tick["camera_host_frame_ready_s"] = times
        return values

    def send_action(action, *args, **options):
        tick["follower_input"] = numeric_channels(action)
        tick["send_begin_ns"] = time.perf_counter_ns()
        result = send(action, *args, **options)
        tick["send_end_ns"] = time.perf_counter_ns()
        tick["follower_returned_target"] = numeric_channels(result)
        return result

    def trace_sdk(name, call):
        def wrapped(*args, **kwargs):
            begin = time.perf_counter_ns()
            result = call(*args, **kwargs)
            tick.setdefault("sdk_calls", []).append({
                "method": name, "begin_ns": begin, "return_ns": time.perf_counter_ns(),
                "args": list(args), "kwargs": kwargs,
            })
            return result
        return wrapped

    def write_frame(frame, *args, **options):
        result = add_frame(frame, *args, **options)
        rows.append({"frame_index": len(rows), "frame_added_ns": time.perf_counter_ns(), **tick})
        return result

    with ExitStack() as stack:
        stack.enter_context(patch.object(robot, "get_observation", observe))
        stack.enter_context(patch.object(robot, "send_action", send_action))
        stack.enter_context(patch.object(dataset, "add_frame", write_frame))
        if callable(getattr(teleop, "get_action", None)):
            get_action = teleop.get_action

            def read_leader(*args, **options):
                values = get_action(*args, **options)
                tick["leader_read_end_ns"] = time.perf_counter_ns()
                tick["leader_input"] = numeric_channels(values)
                return values

            stack.enter_context(patch.object(teleop, "get_action", read_leader))
        for name in ("JointCtrl", "GripperCtrl"):
            method = getattr(sdk, name, None)
            if callable(method):
                try:
                    stack.enter_context(patch.object(sdk, name, trace_sdk(name, method)))
                except (AttributeError, TypeError):
                    pass
        return loop(**kwargs)


def install(module):
    original_loop = module.record_loop
    finish = module.Collector._finish_episode
    original_status = module.Collector.status
    rows = []

    def loop(**kwargs):
        if kwargs["dataset"] is not None:
            rows.clear()
        return record_phase(original_loop, rows, **kwargs)

    def finish_episode(collector):
        count = len(collector.episodes)
        finish(collector)
        if len(collector.episodes) != count + 1:
            rows.clear()
            return
        episode = collector.episodes[-1]
        directory = Path(collector.dataset_dir) / "meta" / "capture_trace"
        temporary = directory / f".{uuid.uuid4().hex}.tmp"
        try:
            if len(rows) != episode.frames:
                raise ValueError(f"trace rows {len(rows)} differ from saved frames {episode.frames}")
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / f"episode-{episode.index:06d}.jsonl"
            with temporary.open("x", encoding="utf-8") as handle:
                header = {
                    "schema": "studio.capture_trace.v1", "episode_index": episode.index,
                    "task": episode.task, "fps": collector.args.fps,
                    "session": Path(collector.dataset_dir).name,
                    "written_at_utc": datetime.now(timezone.utc).isoformat(),
                    "clock": "orin_host_perf_counter",
                }
                handle.write(json.dumps(header, allow_nan=False) + "\n")
                for row in rows:
                    handle.write(json.dumps(row, allow_nan=False) + "\n")
            temporary.replace(target)
        except (OSError, ValueError, TypeError) as error:
            collector.error = f"回合 {episode.index} 已保存，逐帧记录写入失败: {error}"
        finally:
            rows.clear()
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def status(collector):
        return {**original_status(collector), "capture_trace_schema": "studio.capture_trace.v1"}

    module.Collector.status = status
    module.record_loop = loop
    module.Collector._finish_episode = finish_episode


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("recorder", type=Path)
    options, arguments = parser.parse_known_args()
    sys.path.insert(0, str(options.recorder.parent))
    spec = importlib.util.spec_from_file_location("studio_piper_web", options.recorder)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    install(module)
    return module.main(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
