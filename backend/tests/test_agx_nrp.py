import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.adapters.agx_nrp import AgxNrpClient


@pytest.mark.parametrize(("age", "upstream_stale"), [(0, False), (30, False), (0, True)])
def test_agx_mirror_hides_stale_safety(age, upstream_stale, monkeypatch):
    client = AgxNrpClient("http://127.0.0.1:18796")
    sampled = datetime.now(timezone.utc) - timedelta(seconds=age)
    mirror = {
        "connected": True,
        "stale": upstream_stale,
        "as_of": sampled.isoformat(),
        "max_age_ms": 2000,
        "safety": {
            "software_estop": False,
            "physical_estop_known": False,
            "physical_estop_active": False,
        },
        "episode": {"state": "IDLE"},
    }
    monkeypatch.setattr(client.opener, "open", lambda *args, **kwargs: io.BytesIO(json.dumps(mirror).encode()))

    fresh = not age and not upstream_stale
    result = client.status()
    assert result["stale"] is not fresh
    assert result["physical_estop"] is None
    assert result["software_estop"] is (False if fresh else None)
    assert result["episode_state"] == ("IDLE" if fresh else None)
