"""Operator-side recorders configured through local tunnels."""

import os

from .capture_web import CaptureWebClient, CaptureWebError

TARGETS = {
    "titan-agx": "钛虎 AGX",
    "thor": "Thor · ums-piper",
    "orin-ckw": "Orin · ckw",
    "orin-ti5robot": "Orin · ti5robot",
}


def configured_targets(default, timeout_s):
    clients = {}
    for target in TARGETS:
        prefix = "JCHENG_CAPTURE_" + target.upper().replace("-", "_")
        url = os.getenv(f"{prefix}_URL", "").strip()
        if url:
            clients[target] = CaptureWebClient(
                url, token=os.getenv(f"{prefix}_TOKEN"), timeout_s=timeout_s
            )
    if default is not None:
        clients.setdefault("orin-ckw", default)
    return clients


class CaptureGroup:
    """Conservative observation of capture ownership for the replay guard."""

    def __init__(self, clients):
        self.clients = tuple(dict.fromkeys(clients))

    def status(self):
        for client in self.clients:
            status = client.status()
            if status.get("connected") is True:
                return status
            if status.get("connected") is not False:
                raise CaptureWebError("A capture target did not report its connection state")
        return {"connected": False, "mode": "disconnected"}
