"""Shared route dependencies (small, import-cycle free)."""

from __future__ import annotations

from fastapi import Request

from ..service import RobotService


def _service(request: Request) -> RobotService:
    return request.app.state.service
