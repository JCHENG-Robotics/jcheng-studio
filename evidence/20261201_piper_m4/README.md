# 2026-12-01 — M4 supervised hardware acceptance (PiPER X)

> Status: **Complete (one supervised session, L5)**. The Studio drove one
> authorized `JOINT_STEP` through the real Orin PiPER gateway: `joint1`
> +0.03 rad over 3.0 s, `COMPLETED` with `bus verified final target`, and the
> system gateway wrote its own `motion` evidence record (the `record_motion`
> fix, `jcheng-system` #69). The stop latch stayed armed and untriggered, the
> session was disarmed at the end, and the arm stayed inside the envelope.

## 1. Authorization

- The owner authorized one supervised M4 session on 2026-12-01: `joint1`
  +0.03 rad, 3.0 s, workspace clear/supported, power cutoff reachable.
- The operator armed through the session CLI with
  `I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT` (checklist `m4-supervised-20261201`);
  the Studio never arms.
- No other writer was active: the capture service and the transport/teleop
  tools were not running.

## 2. Environment

| Item | Value |
|---|---|
| Host | AGX Orin, `can_follower1` follower, 1 Mbps |
| Gateway | `piper_gateway_node` from source at `/home/ckw/jcheng-system`, `127.0.0.1:8768`, `enable_motion:=true`, contract v0.5.0 `sha256:d2185f40…`, restarted with the merged evidence fix (`26df588`), starts `DISARMED` |
| System | `main` `26df588` (PiPER `record_motion` evidence #69) |
| Studio | `main` `5920691` (v0.5.0 contract tuple #27), private backend on `127.0.0.1:8134`, `ARMPI_DEVICE=agilex.piper-x`, `ARMPI_MODE=hardware`, `ARMPI_HARDWARE_MOTION=0`, `ARMPI_SYSTEM_INTENT=1` |
| Token | read from the running gateway process environment; never printed or committed |
| Deploy | `piper_executor.py` / `piper_stack.py` copied to the Orin source tree, md5-matched the merged commit; gateway restarted (not the vendor container) |

The gateway restart truncated `/home/ckw/jcheng-piper-gateway.jsonl`; the M4
record is the first line in the new file.

## 3. What ran (UTC; local = UTC+08:00)

| Time | Action | Result |
|---|---|---|
| 02:2x | Deployed files verified (`md5` match), gateway restarted | `DISARMED`, no violations, contract v0.5.0 |
| 02:2x | Pre-arm read | j1 +0.017 rad; j2 +1.841, j3 −1.473, j4 +1.299, j5 +0.007, j6 +0.038 (inside the envelope; pose from the earlier transport MVE hover/pre-position) |
| 02:23:36.169 | `session_open` `sess-1936ebaa71f1` | — |
| 02:23:36.467 | `session_authorize` | gateway reachable, authenticated, contract match, profile `sha256:65bc9254…` |
| 02:2x | CLI arm | `ARMED_IDLE`, stop not latched |
| 02:23:48.451 | Studio intent: `joint1` target 0.047 rad (start +0.017), 3.0 s, 0.35 rad/s; auto lease `lease-52f8bce1e81b` (holder `jcheng-studio`) | validation approved |
| 02:23:51.545 | Studio intent executed | `COMPLETED`, `OK`, `bus verified final target`, measured `[0.0459, 1.8409, −1.4734, 1.2987, 0.0074, 0.0377]`, `evidence_id ev-8a2ab07f38b6` |
| 02:2x | CLI disarm | `DISARMED`, stop not latched, final pose inside the envelope |
| 02:24:08.478 | `session_close` | state `closed` |

Studio audit (laptop session DB, not committed): `session_opened`,
`authorized`, `intent_requested`, `intent_executed`, `closed`; intent
`intent-6b6dbc5df0c0`, idempotency key `idem-0502e8bc300d`. The command carried
`contract {major: 0, minor: 5, patch: 0}`, `kind: JOINT_STEP`, `profile: step`,
`source: studio:sess-1936ebaa71f1`, and no operator-supplied lease, so the
Studio requested and released its own short-lived lease.

System evidence: `/home/ckw/jcheng-piper-gateway.jsonl` now has one `motion`
record — `ev-8a2ab07f38b6`, `COMPLETED`, `bus_verified: true`,
`request.kind: JOINT_STEP`, with the request, validation report, result and
observation in one line.

## 4. Claims

| Claim | Class | Reference |
|---|---|---|
| M4 supervised acceptance: one authorized Studio intent reached the real gateway with a Studio-requested lease, the system applied limits and kept the stop latch armed, and the step completed bus-verified | L5 (real gateway) | session `sess-1936ebaa71f1`; lease `lease-52f8bce1e81b`; this run |
| The system layer writes its own motion evidence for a real PiPER step (the JSONL is no longer empty) | L5 + L2 | `ev-8a2ab07f38b6`; `jcheng-system` #69 tests |
| The M2b command now carries the adopted v0.5.0 tuple on hardware, not the stale 0.1.0 | L5 | `intent_requested` payload |
| The arm stayed inside the envelope; no stop was needed and none latched | L5 | final read j1 +0.046 rad, others unchanged |

## 5. Known gaps

- One supervised run, one joint, +0.03 rad / 3.0 s; this is not a
  repeatability claim for other joints or larger steps.
- The stop latch was armed but **not triggered**; the 2026-11-30 stop
  measurement remains the only stop-path evidence, and the software stop is
  not a hold or a physical e-stop.
- `GRIPPER` remains unsupported on the PiPER executor (motor 7 is never
  enabled); this run is joint-only.
- The safety supervisor's 0.08 rad start-state window still caps a single
  step.
- The physical e-stop is still not installed.
- The gateway evidence file is per-process and truncates at startup; it now
  records terminal motion results but not rejected commands.
