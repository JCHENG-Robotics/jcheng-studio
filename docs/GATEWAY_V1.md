# Gateway clients — jcheng-studio

> Status: **Implemented and verified against mock gateways and the real
> `jcheng-system` read-only gateway (L2), 2026-11-26.**
> Version 0.7.0 / milestones M1a (REST), M1b (WebSocket) and M2b (intent);
> M3 replay is documented in [`SESSIONS.md`](SESSIONS.md).
> No robot was used.

## 1. Purpose

The console reaches the robot only through a `jcheng-system` gateway. The
read-only clients implement the published contract in `jcheng-interfaces` so
the operator can see whether a gateway is reachable, which contract it runs and
what state/safety it reports. The M2b intent client forwards one joint/gripper
command only after an authorized session and with a **system lease** — supplied
by the operator, or requested by the Studio for that one intent and released
afterwards. The Studio holds no lease authority. Intent forwarding is
hardware-only and opt-in (`ARMPI_MODE=hardware` + `ARMPI_SYSTEM_INTENT=1`).

## 2. Surface

| Item | Value |
|---|---|
| REST transport | HTTP/1.1 over `urllib`; no DDS/RMW, no device, no ROS |
| WS transport | `websockets` sync client; one `/v1/ws/state` subscription |
| Intent transport | HTTP POST; `/v1/motion/validate` + `/v1/motion/execute` only |
| Authentication | `Authorization: Bearer <token>`; only `GET /v1/health` is unauthenticated |
| REST endpoints | `GET /v1/health`, `/v1/contract`, `/v1/state`, `/v1/safety` |
| WS endpoint | `GET /v1/ws/state` upgrade; `hello`, then `state` + `safety` at ~10 Hz |
| Intent endpoints | `POST /v1/motion/validate`, `POST /v1/motion/execute` (Idempotency-Key) |
| Lease methods | the intent path requests a short-lived lease (`POST /v1/leases`) and releases it (`DELETE /v1/leases/{id}`) when the operator supplies none; no renew or revoke |
| Contract identity | pinned to `sha256:bbaf1edc…7eb817e3`; a mismatch is reported and fails closed |
| Backend routes | `GET /api/gateway/v1/status`, `GET /api/gateway/v1/stream`; `POST /api/session/intent/joint|gripper` |
| UI | Diagnostics → “Gateway v1 · 只读诊断” and the “操作会话 · M2” intent panel |

## 3. Configuration

| Variable | Meaning |
|---|---|
| `ARMPI_GATEWAY_V1_URL` | Base URL, for example `http://<gateway-host>:8766`; unset means not configured |
| `ARMPI_GATEWAY_V1_TOKEN` | Bearer token; never logged, never returned to the browser |
| `ARMPI_GATEWAY_V1_CONTRACT_HASH` | Optional override; default is the pinned v0.8.0 hash |
| `ARMPI_GATEWAY_V1_TIMEOUT_S` | Connect/read timeout, default 2.0 s; must be positive |
| `ARMPI_MODE` | `hardware` is required for intent; `mock` and `legacy` answer `409 SYSTEM_INTENT_REQUIRES_HARDWARE` |
| `ARMPI_SYSTEM_INTENT` | `1` enables the intent endpoints in hardware mode; unset answers `403 SYSTEM_INTENT_DISABLED`. The Studio requests a short-lived lease per intent when none is supplied |
| `ARMPI_MODE=mock` + `/v1` URL/token | Cleared at startup with a warning; a mock process cannot call a real system |

These are separate from the legacy `ARMPI_GATEWAY_URL` / `ARMPI_GATEWAY_TOKEN`
used by the ported frozen adapter. The `/v1` clients never fall back to the
legacy paths.

## 4. Fail-closed behavior

| Condition | Result |
|---|---|
| URL not configured | `configured: false`, `ready: false`, `NOT_CONFIGURED` |
| Connection refused / timeout | `reachable: false`, `ready: false`, `UNREACHABLE` / `STREAM_CLOSED` |
| Missing token | REST health may succeed; authenticated reads report `TOKEN_MISSING`; `ready: false` |
| `401` / `403` | `authenticated: false`, `ready: false`; no credential retry loop |
| Contract hash mismatch | `contract_match: false`, `ready: false`, `CONTRACT_MISMATCH` |
| State not fresh | `state_fresh: false`, `ready: false` |
| Stop latched or safety fault | `ready: false`; the value is displayed, not cleared |
| Invalid REST payload | `INVALID_PAYLOAD`; no state is fabricated |
| WS first envelope not `hello` | `STREAM_CONTRACT`; no state is accepted |
| WS envelope v/type/id/ts/payload invalid | `STREAM_CONTRACT`; the stream fails closed |

`ready` is a read-only readiness flag: the gateway is reachable and
authenticated, the contract matches, the state is fresh and the safety state is
not `STOP_LATCHED`/`FAULT`. It is not a motion-ready signal; the system layer
owns that decision.

## 5. WebSocket stream (M1b)

The `jcheng-system` gateways (both the mock `jcheng_gateway` and the read-only
`jcheng_telemetry` gateway) implement the server side at
`GET /v1/ws/state`; the system change is commit `c036fe4` on
`feat/ws-state-20261126`.

- After the upgrade the server sends one `hello` envelope, then `state` and
  `safety` envelopes at about 10 Hz, using
  `jcheng-interfaces/schemas/ws/jcheng-ws.v1.json`.
- The Studio validates `v == 1`, the type set, a non-empty `id`, `ts`, the
  payload object, the `hello`-first rule, the `RobotState` fields and the
  `SafetyState` fields before exposing anything to the UI.
- `GatewayV1Stream.stream()` reconnects with linear, bounded backoff
  (`max_attempts`, default 3); an auth failure or a contract violation is not
  retried.
- The Diagnostics “流探测” action opens one short subscription and reports the
  envelope sequence, state truth, safety state and latency. It sends no
  intent and stores no session.
- Client ping is answered by the server; the Studio stream client uses the
  `websockets` library, which handles protocol ping/pong.

## 6. Intent client (M2b)

`backend/app/adapters/gateway_v1_intent.py` is a separate POST-only client for
exactly two endpoints:

1. `POST /v1/motion/validate` with a `MotionCommand`;
2. `POST /v1/motion/execute` with the same command and an
   `Idempotency-Key` header.

It is reachable only through `POST /api/session/intent/joint` or
`/api/session/intent/gripper`, which require an M2a session in the
`authorized` state. The lease is issued by the system layer: the operator may
supply one, or the Studio requests a short-lived lease for that one intent
(`POST /v1/leases`, holder `ARMPI_LEASE_HOLDER`, default `jcheng-studio`) and
releases it afterwards. The client has no renew and no stop method. A supplied
`lease_id` (and optional `holder`) still wins. The command carries
`source=studio:<session>`, the
pinned contract, bus verification and a measured-state requirement. A
validation refusal is recorded as `intent_rejected`; an UNKNOWN result is
recorded as `intent_unknown` and degrades the session. No retry is attempted.

If the execute call fails in transport (timeout/unreachable), the Studio keeps
the auto lease instead of releasing it: releasing it while the system may still
be executing trips the executor's per-frame lease gate and its no-feedback
quick stop, which can leave the unbraked arm outside the envelope. The
executor refreshes the deadman on every frame, so the bounded command can
finish; the lease then expires by TTL, and the next Studio intent call releases
it before acquiring a new one. Rejections and terminal results release the
lease immediately.

The PiPER X replay surface uses a separate client,
`backend/app/adapters/piper_replay.py`, against the same two endpoints with a
`JOINT_TRAJECTORY` command (`profile=fast`). It reads the deployed contract and
serves trajectories from a Studio-local JSON store. It has no arm/reset/stop
method; each validate/execute call without an explicit pair requests a
short-lived `arm` lease (`POST /v1/leases`) and releases it
(`DELETE /v1/leases/{id}`), and the Studio-side preview token binds the
trajectory hash and holder to the execute call. An explicit operator-supplied
`lease_id` and `holder` still win; arm/disarm remain operator CLI
actions (`jcheng-system/tools/piper/session.py`). See
[PIPER_REPLAY.md](PIPER_REPLAY.md).

The M5 teleop panel adds one **separate** write outside this client:
`POST /api/teleop/stop` proxies `POST /v1/motion/stop` with the backend-held
Bearer token. It is opt-in (`ARMPI_SYSTEM_STOP=1`), loopback-only, acquires no
lease and executes no motion; it latches the system software stop. See
[TELEOP_PANEL.md](TELEOP_PANEL.md).

## 7. Not in this slice

- No lease renewal or revoke. The intent path only acquires and releases its
  own short-lived lease when the operator supplies none.
- No base pulse or local trajectory execution. The only trajectory path is
  the PiPER X replay relay above, forwarded to the system gateway; only one
  joint step or one gripper command goes through the M2b client. The only stop
  is the separate M5 system stop proxy above, not an intent-side stop endpoint.
- No `lease`/`motion`/`event` envelope handling beyond validating the generic
  envelope shape; only `hello`/`state`/`safety` are surfaced.
- No persistent stream recording; the probe is deliberately short.
- No hardware validation.

## 8. Evidence

- `backend/tests/test_gateway_v1.py`: 10 REST tests against a loopback mock
  gateway.
- `backend/tests/test_gateway_v1_stream.py`: 8 WebSocket tests covering
  hello/state/safety, Bearer enforcement, contract mismatch, hello-first,
  bounded reconnect, unreachable gateway and the stream route.
- `backend/tests/test_gateway_v1_intent.py`: 11 intent tests covering
  unauthorized refusal, joint/gripper commands, validation rejection,
  UNKNOWN degradation, missing gateway, auto-lease acquire/release for joint
  (arm scope) and gripper (gripper scope), release after a rejection, a
  holder-without-lease refusal, and the absence of renew/stop methods. The
  explicit-lease tests assert the mock saw no `/v1/leases` call; the auto-lease
  tests assert the acquire/release pair.
- [`../evidence/20261126_gateway_v1/`](../evidence/20261126_gateway_v1/README.md),
  [`../evidence/20261126_gateway_ws/`](../evidence/20261126_gateway_ws/README.md)
  and [`../evidence/20261126_intent/`](../evidence/20261126_intent/README.md).
- [`../evidence/20261201_piper_m2b_step/`](../evidence/20261201_piper_m2b_step/README.md):
  one supervised `JOINT_STEP` on the real PiPER gateway (3.0 s, 0.05 rad,
  `COMPLETED` with bus verification, Studio-requested lease released).
- Real interop: the Studio client read `hello → state → safety` from the
  `jcheng-system` read-only gateway on loopback; see
  [`../evidence/20261126_gateway_ws/integration.txt`](../evidence/20261126_gateway_ws/integration.txt).

## 9. Related

- [`INTEGRATION.md`](INTEGRATION.md) — gateway contract and failure semantics.
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — planes and invariants.
- [`ROADMAP.md`](../ROADMAP.md) — M1a/M1b complete, M2 next.
- [`SESSIONS.md`](SESSIONS.md) — operator sessions (M2).
