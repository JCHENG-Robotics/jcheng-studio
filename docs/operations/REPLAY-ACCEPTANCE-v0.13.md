# Supervised replay acceptance — v0.13

Status: **runbook only; not executed.** This procedure closes the remaining
ST-23 hardware acceptance. It does not authorize motion by itself: a real-robot
session needs separate, explicit, per-session operator authorization.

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
