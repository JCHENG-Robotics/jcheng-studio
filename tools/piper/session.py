#!/usr/bin/env python3
"""Operator-side session helpers for the jcheng-system PiPER gateway.

This CLI talks to the system gateway directly; it is not the Studio and it is
not a motion entry. It arms/disarms the safety supervisor and acquires or
releases the operator's control lease. The Studio only arms/disarms through
this CLI; the replay surface requests its own short-lived lease for a call and
releases it, so a manual lease is needed only for headless or longer sessions.

The deployed PiPER gateway listens on 127.0.0.1:8768 (SSH tunnel) and uses
``JCHENG_PIPER_GATEWAY_TOKEN``. The contract is read from ``GET /v1/contract``.

    python3 tools/piper/session.py state
    python3 tools/piper/session.py arm --operator jericho \
        --confirm I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT
    python3 tools/piper/session.py lease --holder jericho --ttl-ms 120000
    python3 tools/piper/session.py stop --operator jericho --reason "operator stop"
    python3 tools/piper/session.py disarm --operator jericho --reason "session end"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

DEFAULT_URL = "http://127.0.0.1:8768"
ARM_CONFIRM = "I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT"
DEFAULT_CHECKLIST = "piper-cell-static-checklist-v1"


class GatewayError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GatewayClient:
    def __init__(self, url: str, token: str, timeout_s: float = 5.0) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.timeout_s = timeout_s
        self._opener = build_opener(ProxyHandler({}))

    def request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            f"{self.url}{path}", data=data, headers=headers, method=method
        )
        try:
            with self._opener.open(request, timeout=self.timeout_s) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except OSError:
                pass
            raise GatewayError(
                f"{method} {path} -> {exc.code}: {detail or exc.reason}",
                status=exc.code,
            ) from exc
        except URLError as exc:
            raise GatewayError(f"{method} {path} unreachable: {exc.reason}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise GatewayError(f"{method} {path} failed: {exc}") from exc
        if not isinstance(payload, dict):
            raise GatewayError(f"{method} {path}: expected a JSON object")
        return payload

    def get(self, path: str) -> dict[str, Any]:
        return self.request("GET", path)

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", path, body)


def _load_token(args: argparse.Namespace) -> str:
    token = (
        args.token
        or os.environ.get("JCHENG_PIPER_GATEWAY_TOKEN", "")
        or os.environ.get("JCHENG_GATEWAY_TOKEN", "")
    ).strip()
    if not token and args.token_file:
        token = Path(args.token_file).expanduser().read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit(
            "ERROR: pass --token/--token-file or set JCHENG_PIPER_GATEWAY_TOKEN"
        )
    return token


def _contract(client: GatewayClient) -> dict[str, Any]:
    payload = client.get("/v1/contract")
    contract = payload.get("contract")
    if not isinstance(contract, dict) or "contract_hash" not in contract:
        raise SystemExit("ERROR: /v1/contract did not return a contract object")
    return contract


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PiPER gateway operator session helpers")
    parser.add_argument("--url", default=os.environ.get("JCHENG_PIPER_GATEWAY_URL", DEFAULT_URL))
    parser.add_argument("--token", default="")
    parser.add_argument("--token-file", default="")
    parser.add_argument("--timeout-s", type=float, default=5.0)
    sub = parser.add_subparsers(dest="command", required=True)

    state = sub.add_parser("state", help="read /v1/state and /v1/safety")
    state.add_argument("--json", action="store_true")

    arm = sub.add_parser("arm", help="arm the safety supervisor")
    arm.add_argument("--operator", required=True)
    arm.add_argument("--confirm", required=True, help=f"must be {ARM_CONFIRM!r}")
    arm.add_argument("--checklist", default=DEFAULT_CHECKLIST)

    lease = sub.add_parser("lease", help="acquire an operator control lease")
    lease.add_argument("--holder", required=True)
    lease.add_argument("--ttl-ms", type=int, default=120_000)
    lease.add_argument(
        "--deadman-ms",
        type=int,
        default=30000,
        help="deadman window; the UI preview/execute flow needs more than 1 s",
    )
    lease.add_argument("--priority", type=int, default=100)

    release = sub.add_parser("release", help="release a lease")
    release.add_argument("--lease-id", required=True)
    release.add_argument("--holder", default="")

    stop = sub.add_parser("stop", help="latched system software stop")
    stop.add_argument("--operator", required=True)
    stop.add_argument("--reason", default="operator stop from session CLI")

    disarm = sub.add_parser("disarm", help="disarm the safety supervisor")
    disarm.add_argument("--operator", required=True)
    disarm.add_argument("--reason", default="session end")

    args = parser.parse_args(argv)
    client = GatewayClient(args.url, _load_token(args), timeout_s=args.timeout_s)

    try:
        if args.command == "state":
            payload = {
                "state": client.get("/v1/state"),
                "safety": client.get("/v1/safety"),
                "health": client.get("/v1/health"),
            }
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                state_payload = payload["state"]
                safety = payload["safety"]
                print(f"fresh       : {state_payload.get('fresh')}")
                print(f"joints      : {state_payload.get('joint_names')}")
                print(
                    "positions   : "
                    + ", ".join(
                        f"{value:+.3f}" for value in state_payload.get("positions", [])
                    )
                )
                print(f"safety      : {safety.get('state')}")
                print(f"stop_latched: {safety.get('stop_latched')}")
                print(f"violations  : {safety.get('violations')}")
            return 0

        if args.command == "arm":
            contract = _contract(client)
            if args.confirm != ARM_CONFIRM:
                print(f"ERROR: --confirm must be {ARM_CONFIRM!r}", file=sys.stderr)
                return 2
            payload = client.post(
                "/v1/safety/arm",
                {
                    "operator_id": args.operator,
                    "checklist_hash": args.checklist,
                    "confirm_phrase": args.confirm,
                    "contract": contract,
                },
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0

        if args.command == "lease":
            contract = _contract(client)
            body: dict[str, Any] = {
                "holder": args.holder,
                "scope": "arm",
                "mode": "exclusive",
                "priority": args.priority,
                "ttl_ms": args.ttl_ms,
                "deadman_ms": args.deadman_ms,
                "contract": contract,
            }
            payload = client.post("/v1/leases", body)
            print(f"lease_id    : {payload.get('lease_id')}")
            print(f"holder      : {payload.get('holder')}")
            print(f"scope       : {payload.get('scope')}")
            print(f"expires_at  : {payload.get('expires_at')}")
            print(f"deadman_ms  : {payload.get('deadman_ms')}")
            print()
            print(
                "The Studio requests its own short-lived lease per replay call; "
                "use this one only for headless tools (pass lease_id and holder)."
            )
            return 0

        if args.command == "release":
            query = f"?holder={args.holder}" if args.holder else ""
            payload = client.request(
                "DELETE", f"/v1/leases/{args.lease_id}{query}", {}
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0

        if args.command == "stop":
            payload = client.post(
                "/v1/motion/stop",
                {"operator_id": args.operator, "reason": args.reason},
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0

        if args.command == "disarm":
            payload = client.post(
                "/v1/safety/disarm",
                {"operator_id": args.operator, "reason": args.reason},
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
            return 0
    except GatewayError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
