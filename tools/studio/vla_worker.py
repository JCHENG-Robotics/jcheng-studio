"""Single Studio-owned PI05 inference worker. No robot or camera is opened.

The LAN bridge runs this file using a fixed interpreter on a registered host.
Only opaque catalog IDs and task text pass over stdin. Exit releases the CUDA
context, including after a closed SSH channel or idle timeout.
"""
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import struct
import sys
import time
import warnings

HOSTS = {
    "orin": ("AGX Orin", Path("/home/ti5robot/PycharmProject/outputs")),
    "thor": ("Jetson Thor", Path("/home/ums-piper/outputs")),
}
BASE = "observation.images.base_0_rgb"
WRISTS = ("observation.images.right_wrist_0_rgb", "observation.images.left_wrist_0_rgb",
          "observation.images.wrist_0_rgb")
IDLE_SECONDS = 900
ORIN_RUNTIME = Path("/opt/jcheng/venv")
ORIN_PROJECT_ENV = Path("/home/ti5robot/miniforge3/envs/lr")


def select_orin_python():
    # A running LAN server may still invoke the old project interpreter. Its
    # .pth files import torch before the worker starts. Replace that process
    # before reading stdin, so the two CUDA runtimes never share a worker.
    if Path(sys.prefix) == ORIN_PROJECT_ENV:
        python = ORIN_RUNTIME / "bin/python"
        os.execv(python, [str(python), *sys.orig_argv[1:]])
    if Path(sys.prefix) != ORIN_RUNTIME or sys.version_info[:2] != (3, 12):
        raise RuntimeError("unexpected Orin runtime")


def prepare_orin_dependencies():
    # Keep CUDA, torch and torchvision together. LeRobot needs the project's
    # NumPy (<2.3). Avoid processing the project's hardware plugin .pth files.
    site = str(ORIN_PROJECT_ENV / "lib/python3.12/site-packages")
    sys.path.insert(0, site)
    try:
        import numpy
    finally:
        sys.path.pop(0)
    if not Path(numpy.__file__).is_relative_to(site):
        raise RuntimeError("expected the project NumPy")
    sys.path.extend([str(HOSTS["orin"][1].parent / "lerobot/src"), site])
    import torch
    import torchvision
    if not all(Path(module.__file__).is_relative_to(ORIN_RUNTIME) for module in (torch, torchvision)):
        raise RuntimeError("mixed Orin CUDA packages")


def tensor_header(path):
    with path.open("rb") as handle:
        size, = struct.unpack("<Q", handle.read(8))
        if not 0 < size < 16_000_000:
            raise ValueError("invalid tensor header")
        return json.loads(handle.read(size))


def inspect_model(root, path):
    directory = path.parent
    key = directory.relative_to(root).as_posix()
    if len(key) > 220 or path.resolve() != path or directory.resolve() != directory:
        return None
    files = [path, directory / "config.json", directory / "policy_preprocessor.json",
             directory / "policy_postprocessor.json", directory / "tokenizer/tokenizer.json"]
    stats = list(directory.glob("policy_preprocessor*normalizer_processor.safetensors"))
    files.extend(stats)
    if any(p.resolve() != p or not p.is_file() for p in files) or len(stats) != 1:
        return None
    config = json.loads((directory / "config.json").read_text())
    if not isinstance(config, dict) or config.get("type") != "pi05":
        return None
    header = tensor_header(stats[0])
    state = header["observation.state.mean"]["shape"][0]
    action = header["action.mean"]["shape"][0]
    width = config["output_features"]["action"]["shape"][0]
    if not isinstance(width, int) or not isinstance(config.get("chunk_size"), int):
        return None
    views = [name for name in (BASE, *WRISTS) if name + ".mean" in header]
    reason = ""
    if state != action or action != width:
        reason = "归一化统计与动作维度不匹配"
    elif width != 7:
        reason = f"{width} 维权重与现场单台从臂不匹配"
    elif BASE not in views or len(views) != 2:
        reason = "缺少匹配的俯视和腕部图像统计"
    elif config.get("chunk_size") != 50:
        reason = "当前仅支持 50 步动作块"
    digest = hashlib.sha256(key.encode())
    for file in files:
        info = file.stat()
        digest.update(f"{info.st_size}:{info.st_mtime_ns}".encode())
    return {
        "id": digest.hexdigest()[:24], "name": key, "bytes": path.stat().st_size,
        "dimensions": width, "steps": config.get("chunk_size"), "views": views,
        "reason": reason, "dtype": str(config.get("dtype") or "unknown"),
    }


def catalog(root):
    entries = []
    for file in sorted(root.rglob("model.safetensors")):
        try:
            row = inspect_model(root, file)
        except (OSError, ValueError, KeyError, IndexError, TypeError, struct.error):
            continue
        if row:
            entries.append(row)
    return entries


def busy_job():
    # Only report job categories. Never return another process's arguments.
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = path.read_bytes().split(b"\0")
        except OSError:
            continue
        for part in args[:6]:
            if len(part) > 200:
                continue
            if b"flowdagger.cli_hook" in part:
                return "FlowDAgger"
            if any(name in part for name in (b"lerobot_rollout", b"lerobot-rollout", b"run_piper_rollout",
                                              b"run_flashrt_rollout", b"lerobot_policy_server", b"lerobot_train")):
                return "LeRobot"
    return ""


def load_model(directory):
    import torch
    from lerobot.policies.pi05.modeling_pi05 import PI05Policy
    from lerobot.processor.pipeline import DataProcessorPipeline
    from lerobot.configs.policies import PreTrainedConfig

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    # Native checkpoints only. The OpenPI conversion loader can silently return
    # a model with uninitialized weights on a missing or corrupt checkpoint.
    config = PreTrainedConfig.from_pretrained(str(directory), local_files_only=True)
    config.device = "cuda"
    config.compile_model = False
    PI05Policy.use_native_pretrained_loader = True
    # Initialize on the GPU, avoiding multi-minute random CPU initialization
    # of the large model on Jetson before the checkpoint replaces the weights.
    with torch.device("cuda"):
        policy = PI05Policy.from_pretrained(str(directory), config=config, strict=True, local_files_only=True)
    policy.eval()
    pre = DataProcessorPipeline.from_pretrained(
        str(directory), config_filename="policy_preprocessor.json", local_files_only=True,
    )
    torch.cuda.synchronize()
    return policy, pre


def infer(loaded, entry, task):
    import torch
    policy, pre = loaded
    # Deliberately synthetic, deterministic observations. The preview never
    # publishes a target, and no inverse conversion to joint commands is made.
    torch.manual_seed(7)
    grid = torch.linspace(0, 1, 224).expand(224, 224)
    frame = torch.stack((grid, grid.T, 1 - grid)).unsqueeze(0)
    batch = {entry["views"][0]: frame, entry["views"][1]: frame.flip(-1),
             "observation.state": torch.zeros(1, 7), "task": [task]}
    started = time.monotonic()
    with torch.inference_mode():
        prepared = pre(batch)
        output = policy.predict_action_chunk(prepared).float().cpu()
    if tuple(output.shape) != (1, entry["steps"], 7) or not torch.isfinite(output).all():
        raise ValueError("invalid PI05 output")
    return {
        "shape": list(output.shape), "elapsed_ms": round((time.monotonic() - started) * 1000),
        "min": round(output.min().item(), 5), "max": round(output.max().item(), 5),
        "first": [round(v, 5) for v in output[0, 0].tolist()],
    }


def main():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS="2")
    host = sys.argv[1]
    hardware, root = HOSTS[host]
    if hardware not in Path("/proc/device-tree/model").read_text() or not root.is_dir():
        raise RuntimeError("unexpected host")
    if host == "orin":
        select_orin_python()
    channel = os.fdopen(os.dup(1), "w")
    os.dup2(2, 1)
    loaded = entry = lock = None
    while True:
        signal.alarm(IDLE_SECONDS)
        line = sys.stdin.buffer.readline(4096)
        if not line:
            return
        signal.alarm(240)
        request = json.loads(line)
        action = request["action"]
        job = busy_job()
        result = {"ok": True}
        try:
            if action == "list":
                result.update(models=catalog(root), busy=job)
            elif action == "unload":
                return
            elif job:
                result = {"ok": False, "code": "BUSY", "busy": job}
            elif action == "load" and loaded is None:
                entry = next((m for m in catalog(root) if m["id"] == request["id"]), None)
                if not entry or entry["reason"]:
                    result = {"ok": False, "code": "INCOMPATIBLE"}
                else:
                    lock = socket.socket(socket.AF_UNIX)
                    lock.bind("\0jcheng-studio-pi05-" + host)
                    started = time.monotonic()
                    with warnings.catch_warnings(record=True) as notices:
                        warnings.simplefilter("always", UserWarning)
                        if host == "orin":
                            prepare_orin_dependencies()
                        loaded = load_model(root / entry["name"])
                    result["gpu_warning"] = any(
                        "compute capability" in str(n.message) or "support this GPU" in str(n.message)
                        for n in notices
                    )
                    result.update(id=entry["id"], elapsed_ms=round((time.monotonic() - started) * 1000))
            elif action == "infer" and loaded and request["id"] == entry["id"]:
                result.update(output=infer(loaded, entry, request["task"]))
            else:
                result = {"ok": False, "code": "STALE"}
        except Exception as exc:
            print(f"{type(exc).__name__}: {str(exc)[:400]}", file=sys.stderr)
            result = {"ok": False, "code": "LOAD_FAILED" if action == "load" else "INFER_FAILED"}
        channel.write(json.dumps(result, allow_nan=False) + "\n")
        channel.flush()
        if not result["ok"] and action == "load":
            return


if __name__ == "__main__":
    main()
