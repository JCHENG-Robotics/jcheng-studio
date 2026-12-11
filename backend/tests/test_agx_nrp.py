import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.adapters.agx_nrp import AgxNrpClient


@pytest.mark.parametrize(("age", "upstream_stale", "fresh"), [
    (0, False, True), (-0.025, False, True), (-2, False, False),
    (30, False, False), (0, True, False),
])
def test_agx_mirror_hides_stale_safety(age, upstream_stale, fresh, monkeypatch):
    client = AgxNrpClient("http://127.0.0.1:18796")
    sampled = datetime.now(timezone.utc) - timedelta(seconds=age)
    mirror = {
        "connected": True,
        "stale": upstream_stale,
        "as_of": sampled.isoformat(),
        "max_age_ms": 2000,
        "safety": {
            "software_estop": "NORMAL",
            "physical_estop_known": False,
            "physical_estop_active": False,
        },
        "episode": {"state": "IDLE"},
    }
    monkeypatch.setattr(client.opener, "open", lambda *args, **kwargs: io.BytesIO(json.dumps(mirror).encode()))

    result = client.status()
    assert result["stale"] is not fresh
    assert result["physical_estop"] is None
    assert result["software_estop"] == ("NORMAL" if fresh else None)
    assert result["episode_state"] == ("IDLE" if fresh else None)


def test_mirror_and_operator_use_independent_loopback_origins():
    client = AgxNrpClient("http://127.0.0.1:18795", operator_url="http://127.0.0.1:18796")
    assert client.url == "http://127.0.0.1:18795/nrp/api/v1/mirror/ercs"
    assert client.workbench_url == "http://127.0.0.1:18796/nrp/"
    with pytest.raises(ValueError, match="loopback"):
        AgxNrpClient("http://127.0.0.1:18795", operator_url="http://192.0.2.1:8766")
