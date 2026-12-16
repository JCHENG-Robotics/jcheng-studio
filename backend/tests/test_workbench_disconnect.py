"""Leaving device view must end the event stream even if there are no new events."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.api.routes import ws_events


def test_idle_events_exit_when_browser_leaves():
    events = Mock(return_value={"items": []})
    state = SimpleNamespace(settings=SimpleNamespace(api_token=None), service=SimpleNamespace(events=events))
    ws = SimpleNamespace(app=SimpleNamespace(state=state), query_params={}, accept=AsyncMock(), close=AsyncMock(),
                         receive=AsyncMock(return_value={"type": "websocket.disconnect"}))

    async def check():
        await asyncio.wait_for(ws_events(ws), timeout=1)

    asyncio.run(check())
    ws.receive.assert_awaited_once()
    events.assert_called_once()
    ws.close.assert_not_awaited()
