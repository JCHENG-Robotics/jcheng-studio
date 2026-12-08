"""Background ticker resilience and health degradation."""

from __future__ import annotations

import asyncio
import time

import pytest

from app.main import _ticker


def test_ticker_survives_repeated_exceptions(monkeypatch) -> None:
    calls = {"tick": 0, "errors": 0}

    class FakeService:
        def tick(self) -> None:
            calls["tick"] += 1
            raise RuntimeError("injected adapter failure")

        def record_tick_failure(self, exc: BaseException) -> None:
            calls["errors"] += 1

    async def scenario() -> None:
        task = asyncio.create_task(_ticker(FakeService()))
        deadline = time.monotonic() + 2.0
        while calls["tick"] < 2 and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert calls["tick"] >= 2
    assert calls["errors"] == calls["tick"]


def test_tick_failure_degrades_health_until_recovery(service, monkeypatch) -> None:
    real_snapshot = service.adapter.snapshot
    fail = {"on": True}

    def flaky_snapshot():
        if fail["on"]:
            raise RuntimeError("injected snapshot failure")
        return real_snapshot()

    monkeypatch.setattr(service.adapter, "snapshot", flaky_snapshot)
    with pytest.raises(RuntimeError):
        service.tick()
    service.record_tick_failure(RuntimeError("injected snapshot failure"))

    fail["on"] = False
    assert service.health()["status"] == "degraded"
    state = service.get_state()
    assert any(item["code"] == "TICK_FAILED" for item in state["faults"])

    service.tick()
    assert service.health()["status"] == "ok"
    assert not any(
        item["code"] == "TICK_FAILED" for item in service.get_state()["faults"]
    )
