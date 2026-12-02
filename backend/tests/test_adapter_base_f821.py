"""F821 regression for the base adapter's aux-camera default."""

from __future__ import annotations

from app.adapters.base import RobotAdapter
from app.domain.enums import Truth, Validity


def test_base_aux_camera_status_returns_explicit_unknown() -> None:
    status = RobotAdapter.aux_camera_status(object())  # type: ignore[arg-type]
    assert status.available is False
    assert status.truth is Truth.UNKNOWN
    assert status.validity is Validity.UNAVAILABLE
    assert status.topic == "uvc:disabled"
