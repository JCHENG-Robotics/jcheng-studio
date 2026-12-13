"""Run both Studio entry points against one backend process."""

from contextlib import ExitStack
import errno
import socket
import sys

import uvicorn
from .application import listeners


def listen(stack, address):
    sock = stack.enter_context(socket.socket())
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if sys.platform.startswith("linux") and address[0] != "127.0.0.1":
        # Keep the configured LAN listener ready when its interface reconnects.
        sock.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_FREEBIND", 15), 1)
    sock.bind(address)
    return sock


if __name__ == "__main__":
    loopback, *endpoints = listeners()
    with ExitStack() as stack:
        sockets = [listen(stack, loopback)]
        for endpoint in endpoints:
            try:
                sockets.append(listen(stack, endpoint))
            except OSError as exc:
                if exc.errno != errno.EADDRNOTAVAIL:
                    raise
        config = uvicorn.Config(
            "app.lan.application:create_app", factory=True, proxy_headers=False, timeout_graceful_shutdown=3,
        )
        uvicorn.Server(config).run(sockets=sockets)
