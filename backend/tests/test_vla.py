"""All VLA tests use local fixtures. Never connect to an inference host or gateway."""
import asyncio
import importlib.util
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

import httpx
import pytest

from app.lan import application, vla, vla_admission

MODEL = "0123456789abcdef01234567"
TASK = "整理桌面"
IDLE = {"ok": True, "mode": "disconnected", "connected": False}


def recorder(state=IDLE):
    return SimpleNamespace(status=lambda: state)


def test_lan_dispatch_restricts_hosts_device_headers_and_payloads(tmp_path, monkeypatch):
    for key, value in {
        "STUDIO_LAN_HOST": "192.168.5.250:8021", "STUDIO_LAN_LOOPBACK_PORT": "18806",
        "STUDIO_LAN_SUBNET": "192.168.5.0/24", "JCHENG_STUDIO_BACKEND_TOKEN": "test",
        "STUDIO_LAN_ACCOUNTS": str(tmp_path / "accounts.db"),
        "STUDIO_THOR_SSH_HOST": "thor-test", "STUDIO_VLA_ORIN_SSH_HOST": "orin-test",
        "STUDIO_VLA_ORIN_SSH_KEY": "test-key",
    }.items():
        monkeypatch.setenv(key, value)
    (tmp_path / "index.html").write_text("<head></head>")
    studio = SimpleNamespace(state=SimpleNamespace(
        capture_targets={"orin-ti5robot": recorder(), "thor": recorder()}))
    monkeypatch.setattr(application.Settings, "from_env", lambda: SimpleNamespace(frontend_dist=tmp_path))
    monkeypatch.setattr(application, "create_review", lambda registry: None)
    monkeypatch.setattr(application, "create_router_app", lambda settings: studio)
    calls = []

    async def fake(self, action, **values):
        calls.append((self.host, action, values))
        return {"ok": True}

    monkeypatch.setattr(vla.Station, "request", fake)

    async def check():
        app = application.create_app()
        assert studio.state.vla_devices == {"agilex.piper-x", "agilex.piper-x-thor"}
        base = "http://127.0.0.1:18806"
        path = "/_studio-lan/vla/"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base) as client:
            assert (await client.get(path + "unknown")).status_code == 503
            assert (await client.delete(path + "orin")).status_code == 405
            assert (await client.get(path + "thor", headers={"origin": "http://bad"})).status_code == 403
            data = {"action": "load", "model_id": MODEL}
            headers = {"origin": base, "x-studio-vla": "agilex.piper-x"}
            assert (await client.post(path + "orin", json=data)).status_code == 403
            assert (await client.post(path + "thor", json=data, headers=headers)).status_code == 403
            for invalid in ({"model_id": "../path"}, {"action": "run"}, {"task": "extra"},
                            {"action": "infer", "task": " "}, {"action": "infer", "task": "x" * 201},
                            {"action": "execute", "task": TASK}, {"host": "thor"}):
                r = await client.post(path + "orin", json={**data, **invalid}, headers=headers)
                assert r.status_code == 400
            assert not calls
            assert (await client.get(path + "thor")).headers["cache-control"] == "no-store"
            assert (await client.post(path + "orin", json=data, headers=headers)).is_success
            assert calls == [("thor", "list", {}), ("orin", "load", {"model_id": MODEL})]

    asyncio.run(check())


def test_model_lifetime_and_isolation_with_local_worker(monkeypatch):
    script = """
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    result = {"ok": True}
    if req["action"] == "list":
        result.update(models=[], busy="")
    elif req["action"] == "load":
        if req["id"].startswith("f"):
            result.update(ok=False, code="LOAD_FAILED")
        else:
            result.update(id=req["id"], elapsed_ms=50, gpu_warning=True)
    elif req["action"] == "infer":
        result.update(output=req["task"])
    print(json.dumps(result), flush=True)
"""
    monkeypatch.setattr(vla, "worker_command", lambda host: [sys.executable, "-I", "-c", script])

    async def check():
        station = vla.Station("orin", recorder())
        other = vla.Station("thor", recorder())
        assert not (await station.request("list"))["loaded"]
        assert station.worker is None
        with pytest.raises(vla.Refused, match="加载失败"):
            await station.request("load", "f" * 24)
        assert station.worker is None
        try:
            await station.request("load", MODEL)
            worker = station.worker
            assert (await station.request("list"))["loaded"]["gpu_warning"]
            assert (await other.request("list"))["loaded"] is None
            with pytest.raises(vla.Refused, match="已改变"):
                await other.request("infer", MODEL, TASK)
            with pytest.raises(vla.Refused, match="已有模型"):
                await station.request("load", MODEL)
            with pytest.raises(vla.Refused, match="GPU"):
                await station.request("preflight", MODEL, TASK)
            with pytest.raises(vla.Refused, match="已改变"):
                await station.request("unload", "f" * 24)
            prompt = TASK + " ' $()"
            assert (await station.request("infer", MODEL, prompt))["output"] == prompt
            station.recorder = recorder({})
            assert (await station.request("list"))["capture_unknown"]
            assert (await station.request("infer", MODEL, TASK, manual_idle=True))["output"] == TASK
            for action in ("preflight", "execute"):
                with pytest.raises(vla.Refused, match="空闲"):
                    await station.request(action, MODEL, TASK, manual_idle=True)
            station.recorder = recorder({**IDLE, "recording": True})
            with pytest.raises(vla.Refused, match="空闲"):
                await station.request("infer", MODEL, TASK, manual_idle=True)
            async with station.lock:
                with pytest.raises(vla.Refused, match="正在处理"):
                    await station.request("load", MODEL)
            station.recorder = recorder({**IDLE, "connected": True})
            await station.request("unload", MODEL)
            assert worker.returncode == 0 and not station.worker and not station.loaded
            station.recorder = recorder({})
            await station.request("load", MODEL, manual_idle=True)
            await station.request("unload", MODEL)
        finally:
            await station.close()
            await other.close()

    asyncio.run(check())


@pytest.mark.parametrize("state", [
    {}, {**IDLE, "ok": False}, {**IDLE, "recording": True}, {**IDLE, "progress": {"active": True}},
    {**IDLE, "conversion": {"state": "running"}}, {**IDLE, "connected": True}, {**IDLE, "progress": "?"}
])
def test_capture_state_must_be_idle_before_starting_any_worker(monkeypatch, state):
    monkeypatch.setattr(vla, "worker_command", lambda host: pytest.fail("unexpected worker"))
    station = vla.Station("thor", recorder(state))
    for action in ("load", "infer", "preflight", "execute"):
        with pytest.raises(vla.Refused, match="空闲"):
            asyncio.run(station.request(action, MODEL, TASK))


def test_busy_job_or_changed_checkpoint_invalidates_live_check(monkeypatch):
    station = vla.Station("thor", recorder())
    station.loaded = {"id": MODEL, "gpu_warning": False}
    state = {"busy": "FlowDAgger", "models": [{"id": MODEL, "reason": ""}]}

    async def exchange(action):
        assert action == "list"
        return state

    monkeypatch.setattr(station, "exchange", exchange)
    for busy in ("FlowDAgger", ""):
        state["busy"] = busy
        if not busy:
            state["models"] = []
        station.admission.pending = object()
        with pytest.raises(vla.Refused, match="正忙或权重"):
            asyncio.run(station.request("execute", MODEL, TASK))
        assert station.admission.pending is None


def test_private_gateway_admission_requires_one_fresh_exact_confirmation(monkeypatch):
    prefix = "STUDIO_VLA_ORIN_GATEWAY_"
    monkeypatch.setenv(prefix + "TOKEN", "test")
    for invalid in ("", "http://localhost:80", "http://127.0.0.1:bad", "http://127.0.0.1:80/wrong"):
        monkeypatch.setenv(prefix + "URL", invalid)
        assert not vla.Admission("orin", "device").configured
    monkeypatch.setenv(prefix + "URL", "http://127.0.0.1:19991")
    gate = vla.Admission("orin", "device")
    replies = []
    clock = [30]
    monkeypatch.setattr(vla_admission, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    checks = dict(operator_authorized=True, workspace_clear=True, lease_ready=True, safety_ready=True,
                  feedback_fresh=True, cameras_ready=True, model_approved=True, stop_available=False)

    async def fake(endpoint, body):
        if endpoint == "preflight":
            return {**checks, "ticket": "private"}
        replies.append(body)
        return {"accepted": True}

    monkeypatch.setattr(gate, "_post", fake)

    async def check():
        with pytest.raises(vla.Refused, match="未通过"):
            await gate.request("preflight", MODEL, TASK, "")
        checks["stop_available"] = True
        for mismatch in ("expired", "task", "wrong-code"):
            info = await gate.request("preflight", MODEL, TASK, "")
            assert "ticket" not in info
            if mismatch == "expired":
                clock[0] += 15
            with pytest.raises(vla.Refused):
                await gate.request("execute", MODEL, "other" if mismatch == "task" else TASK,
                                   "wrong" if mismatch == "wrong-code" else info["confirmation"])
            assert not gate.pending
        assert not replies
        info = await gate.request("preflight", MODEL, TASK, "")
        reply = await gate.request("execute", MODEL, TASK, info["confirmation"])
        assert replies[0]["ticket"] == "private" and replies[0]["request_id"] == reply["request_id"]
        with pytest.raises(vla.Refused):
            await gate.request("execute", MODEL, TASK, info["confirmation"])
        assert len(replies) == 1

    asyncio.run(check())


def test_catalog_cannot_select_two_arm_or_missing_or_symlinked_artifacts(tmp_path):
    spec = importlib.util.spec_from_file_location("vla_worker", vla.WORKER)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    directory = tmp_path / "training" / "pretrained_model"
    (directory / "tokenizer").mkdir(parents=True)
    model = directory / "model.safetensors"
    for name in (model.name, "policy_preprocessor.json", "policy_postprocessor.json", "tokenizer/tokenizer.json"):
        (directory / name).touch()
    assert worker.catalog(tmp_path) == []
    for width in (14, 7):
        (directory / "config.json").write_text(json.dumps({
            "type": "pi05", "chunk_size": 50, "output_features": {"action": {"shape": [width]}},
        }))
        header = json.dumps({key + ".mean": {"shape": [width]}
                             for key in ("observation.state", "action", worker.BASE, worker.WRISTS[0])}).encode()
        stats = directory / "policy_preprocessor_normalizer_processor.safetensors"
        stats.write_bytes(struct.pack("<Q", len(header)) + header)
        row, = worker.catalog(tmp_path)
        assert bool(row["reason"]) == (width == 14)
        assert row["dimensions"] == width and not Path(row["name"]).is_absolute()
    model.write_bytes(b"changed")
    assert worker.catalog(tmp_path)[0]["id"] != row["id"]
    model.unlink()
    model.symlink_to(stats)
    assert worker.catalog(tmp_path) == []


def test_gateway_transport_rejects_wrong_host_and_uncertain_delivery(monkeypatch):
    monkeypatch.setenv("STUDIO_VLA_THOR_GATEWAY_URL", "http://127.0.0.1:19991")
    monkeypatch.setenv("STUDIO_VLA_THOR_GATEWAY_TOKEN", "test")
    gate = vla.Admission("thor", "agilex.piper-x-thor")
    seen = []

    def handler(request):
        seen.append(request.url.path)
        assert request.headers["authorization"] == "Bearer test"
        body = json.loads(request.content)
        if request.url.path.endswith("/execute"):
            raise httpx.ReadTimeout("test")
        return httpx.Response(200, json={**body, "host": "orin"})

    client_class = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_class(
        **kwargs, transport=httpx.MockTransport(handler)))
    body = {"device_id": gate.device_id, "host": gate.host, "model_id": MODEL, "request_id": "test"}
    with pytest.raises(vla.Refused, match="设备身份"):
        asyncio.run(gate._post("preflight", body))
    with pytest.raises(vla.Refused, match="禁止自动重试"):
        asyncio.run(gate._post("execute", body))
    assert seen == ["/v1/vla/preflight", "/v1/vla/execute"]


def test_unconfigured_gateway_cannot_execute_even_with_loaded_model(monkeypatch):
    monkeypatch.delenv("STUDIO_VLA_ORIN_GATEWAY_URL", raising=False)
    station = vla.Station("orin", recorder())
    station.loaded = {"id": MODEL, "gpu_warning": False}

    async def exchange(action):
        assert action == "list"
        return {"busy": "", "models": [{"id": MODEL, "reason": ""}]}

    monkeypatch.setattr(station, "exchange", exchange)
    for action in ("preflight", "execute"):
        with pytest.raises(vla.Refused, match="未配置"):
            asyncio.run(station.request(action, MODEL, TASK, "a" * 32))


def test_host_commands_keep_orin_cuda_separate_from_thor(monkeypatch):
    import shlex
    monkeypatch.setenv("STUDIO_VLA_ORIN_SSH_HOST", "test-orin")
    monkeypatch.setenv("STUDIO_VLA_ORIN_SSH_KEY", "test-key")
    monkeypatch.setenv("STUDIO_THOR_SSH_HOST", "test-thor")
    for host, python in (("orin", "/opt/jcheng/venv/bin/python"),
                         ("thor", "/home/ums-piper/miniforge3/envs/lr/bin/python")):
        args = vla.worker_command(host)
        assert args[-2] == "test-" + host
        assert shlex.split(args[-1]) == [python, "-I", "-B", "-u", "-c", vla.WORKER.read_text(), host]


def test_legacy_orin_launcher_changes_interpreter_before_request(monkeypatch):
    spec = importlib.util.spec_from_file_location("vla_worker", vla.WORKER)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    argv = ["old", "-I", "-B", "-u", "-c", "test source", "orin"]
    observed = []

    def replace_process(python, args):
        observed.append((str(python), args))
        raise SystemExit

    fake = SimpleNamespace(prefix=str(worker.ORIN_PROJECT_ENV), orig_argv=argv, version_info=(3, 12))
    monkeypatch.setattr(worker, "sys", fake)
    monkeypatch.setattr(worker, "os", SimpleNamespace(execv=replace_process))
    with pytest.raises(SystemExit):
        worker.select_orin_python()
    runtime = "/opt/jcheng/venv/bin/python"
    assert observed == [(runtime, [runtime, *argv[1:]])]
    fake.prefix = str(worker.ORIN_RUNTIME)
    worker.select_orin_python()
    assert len(observed) == 1
    fake.prefix = "/wrong"
    with pytest.raises(RuntimeError, match="unexpected Orin"):
        worker.select_orin_python()
