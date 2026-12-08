"""Canonical JCHENG_STUDIO_* environment names and legacy ARMPI_* aliases."""

from __future__ import annotations

import pytest

from app.config import Settings


def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "JCHENG_STUDIO_MODE",
        "ARMPI_MODE",
        "JCHENG_STUDIO_BIND_HOST",
        "BIND_HOST",
        "JCHENG_STUDIO_BACKEND_TOKEN",
        "ARMPI_BACKEND_TOKEN",
        "JCHENG_STUDIO_DEVICE",
        "ARMPI_DEVICE",
        "JCHENG_STUDIO_DB",
        "DB_PATH",
        "JCHENG_STUDIO_DEVICE_CATALOG",
        "ARMPI_DEVICE_CATALOG",
        "JCHENG_STUDIO_PORT",
        "PORT",
    ):
        monkeypatch.delenv(name, raising=False)


def test_legacy_names_still_work(monkeypatch, settings) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("ARMPI_MODE", "mock")
    monkeypatch.setenv("ARMPI_DEVICE", "agilex.piper-x")
    monkeypatch.setenv("DB_PATH", str(settings.db_path))
    resolved = Settings.from_env()
    assert resolved.mode.value == "mock"
    assert resolved.device_id == "agilex.piper-x"
    assert resolved.db_path == settings.db_path


def test_canonical_names_take_the_same_values(monkeypatch, settings) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("JCHENG_STUDIO_MODE", "mock")
    monkeypatch.setenv("JCHENG_STUDIO_DEVICE", "rokae.ar5")
    monkeypatch.setenv("JCHENG_STUDIO_DB", str(settings.db_path))
    resolved = Settings.from_env()
    assert resolved.device_id == "rokae.ar5"
    assert resolved.db_path == settings.db_path


def test_conflicting_alias_is_rejected_without_leaking_values(monkeypatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("JCHENG_STUDIO_DEVICE", "agilex.piper-x")
    monkeypatch.setenv("ARMPI_DEVICE", "rokae.ar5")
    with pytest.raises(ValueError) as conflict:
        Settings.from_env(mode="mock")
    message = str(conflict.value)
    assert "JCHENG_STUDIO_DEVICE" in message
    assert "ARMPI_DEVICE" in message
    assert "agilex.piper-x" not in message
    assert "rokae.ar5" not in message


def test_conflicting_token_is_rejected_without_leaking_it(monkeypatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("JCHENG_STUDIO_BACKEND_TOKEN", "first-secret")
    monkeypatch.setenv("ARMPI_BACKEND_TOKEN", "second-secret")
    with pytest.raises(ValueError) as conflict:
        Settings.from_env(mode="mock")
    message = str(conflict.value)
    assert "first-secret" not in message
    assert "second-secret" not in message


def test_identical_alias_values_are_allowed(monkeypatch, settings) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("JCHENG_STUDIO_DEVICE", "agilex.piper-x")
    monkeypatch.setenv("ARMPI_DEVICE", "agilex.piper-x")
    monkeypatch.setenv("JCHENG_STUDIO_DB", str(settings.db_path))
    assert Settings.from_env(mode="mock").device_id == "agilex.piper-x"
