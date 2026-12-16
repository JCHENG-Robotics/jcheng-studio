# Supervised replay acceptance — v0.13

Status: **executed 2026-12-16; passed on retry after the gateway holder
fix.** This procedure does not authorize motion by itself: a real-robot
session needs separate, explicit, per-session operator authorization.

Result records (same day):

- First attempt failed at preflight (no motion):
  [`evidence/20261216_piper_replay_v013_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_acceptance/README.md)
  — HTTP 409 `INTENT_REJECTED` / `NOT_LEASE_HOLDER`, no execute, no
  operation, unchanged bus tx and 0.0° joint delta. It used a recorded v0.8.0
  contract override (messages schema byte-identical to v0.9.0) and exposed
  that the HTTP gateway did not bind the missing holder from `lease_id`
  (ST-23 decision §10, jcheng-system PR #168).
- Retry passed:
  [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)
  — after PR #168 merged as `9011a28` and the gateway was rebuilt on v0.9.0
  (`sha256:e2688e93…`, no override), an 8 s smoke replay completed
  `COMPLETED` / `bus_verified=true` and an in-flight Studio system stop
  returned `STOP_LATCHED`, execute `ABORTED` / `SAFETY_STOP_LATCHED`, sampled
  post-stop delta 0.0°, then reset to `DISARMED`. Scope: one follower arm, one
  supervised session, software stop (not an e-stop), no gripper/payload,
  `UNKNOWN` recovery not triggered.

## Preconditions

- The deployed `jcheng-system` gateway reports `jcheng-interfaces` v0.9.0 and
  the expected contract hash (`sha256:e2688e93…`), unless a reviewed
  `ARMPI_GATEWAY_V1_CONTRACT_HASH` override is recorded.
- Studio is bound to the PiPER console with `ARMPI_PIPER_REPLAY=1`; the capture
  service is stopped or reports `DISCONNECTED_VERIFIED` (or the deployment has
  an explicit sole-writer attestation); no unresolved operation exists.
- The operator confirms the cell is clear, the physical power cutoff is
  reachable and the system stop latch is armed. The warehouse/bench hardware is
  not assumed to hold position after a stop.
- A trajectory is generated from a measured pose (smoke or registered pose) or
  imported from an exported episode, and the local preflight displays the
  trajectory hash, contract/profile, duration and confirmation phrase.

## Procedure

1. Read-only preflight: press **预检**. Keep the preflight summary in the
   terminal log (`operation_id`, `points_sha256`, contract/profile hashes,
   `lease.auto=true`).
2. Execute once with the acknowledgement. Observe the gateway evidence record
   and the bus-verified terminal state; do not retry on an unknown outcome.
3. Trigger the explicit system stop during a bounded low-speed move if the
   session authorization covers it. Record the gateway-accepted latch and the
   measured post-stop motion (the stop is not a hold).
4. If an `OUTCOME_UNKNOWN` or timeout occurs: do not replay; inspect the arm and
   the gateway evidence, record an operator recovery (`NO_MOTION_OBSERVED`,
   `MOTION_VERIFIED` or `UNKNOWN_ACCEPTED`) and release the held lease only
   after the bounded motion cannot still be running.

## Evidence and exit criteria

- Store the operation record, gateway evidence id, bus-verified terminal state,
  measured pre/post positions and stop measurement under a dated
  `evidence/` directory (or the system repository's `e2e/reports/`).
- Acceptance passes only when the schema-valid command completes on the real
  gateway (bus verified), the stop/UNKNOWN path is exercised or explicitly
  waived by the operator, and the evidence is linked from `ACCEPTANCE.md`.
- If any item fails, keep replay refused for production use and record the
  failed bound; mock/CI results do not replace this acceptance.
