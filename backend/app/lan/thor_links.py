"""Read the two configured Thor host interfaces, without opening a CAN socket."""

import asyncio
import json
import subprocess
import time
from datetime import datetime, timezone

from .thor_review import ssh_command

INTERFACES = ("can_leader1", "can_follower1")


def read_links():
    result = subprocess.run(
        ssh_command("ip -j -s link show type can"),
        check=True, capture_output=True, timeout=6,
    )
    rows = json.loads(result.stdout)
    if not isinstance(rows, list):
        raise ValueError("Missing interface list")
    links = {}
    for row in rows:
        name = row.get("ifname")
        if name not in INTERFACES:
            continue
        stats = row.get("stats64") or row.get("stats") or {}
        links[name] = {
            "state": row.get("operstate") if row.get("operstate") in ("UP", "DOWN") else "UNKNOWN",
            **{
                f"{direction}_{field}": stats.get(direction, {}).get(field)
                for direction in ("rx", "tx") for field in ("packets", "errors")
            },
        }
    return {"links": links, "observed_at": datetime.now(timezone.utc).isoformat()}


class ThorLinks:
    """Share one bounded read between viewers and throttle failed reads too."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.expires = 0.0
        self.snapshot = None

    async def get(self):
        async with self.lock:
            if time.monotonic() >= self.expires:
                try:
                    self.snapshot = await asyncio.to_thread(read_links)
                except (OSError, subprocess.SubprocessError, ValueError, KeyError, AttributeError, TypeError):
                    self.snapshot = None
                self.expires = time.monotonic() + 5
            return self.snapshot
