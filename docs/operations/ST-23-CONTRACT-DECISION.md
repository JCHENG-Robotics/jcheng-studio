# ST-23 offline contract decision material (2026-12-08)

Status: **decision material only**. This document does not modify the
published contract, the Studio command builder, the System gateway or any
motion semantics. Replay execution remains refused by the Studio.

## 1. Sources read (read-only)

| Source | Version / commit | What was read |
|---|---|---|
| `JCHENG-Robotics/jcheng-interfaces` | tag `v0.9.0`, commit `0dc7f730924fd0a92d8033868240e20337dced95` | `schemas/messages.v1.schema.json`: `MotionCommand`, `JointTrajectoryPoint`, `JointTrajectory` |
| `JCHENG-Robotics/jcheng-system` | `origin/main` `3bcc22e` (`chore(system): migrate the contract pin to interfaces 0.9.0 (#162)`) | `models.py`, `safety.py`, `gateway.py`, `piper_runtime_node.py` |
| `JCHENG-Robotics/jcheng-studio` | `origin/main` `d7f886d` (r3 base) | `backend/app/adapters/piper_replay.py`, `backend/app/contract_schema.py`, `backend/app/contracts/messages.v1.schema.json` |

No source was modified to produce this document.

## 2. What each field means today

### `velocities` / `accelerations` (per trajectory point)

- **Published schema v0.9.0**: `JointTrajectoryPoint.required` is
  `["positions", "velocities", "accelerations", "time_from_start"]`; each is
  an array of numbers (`additionalProperties: false`).
- **System model** (`jcheng_system_core.models.JointTrajectoryPoint`): all
  three arrays default to empty; `from_dict` accepts missing keys.
- **System safety** (`SafetySupervisor._check_rates`): if `velocities` is
  present, it checks the maximum absolute value against the profile limit; if
  absent, it computes a finite-difference velocity from consecutive
  positions/time. Acceleration is checked only when `accelerations` is
  present; otherwise it is derived from consecutive `velocities` when those
  exist. **An empty array therefore means “derive from positions/time”, not
  “zero velocity”.**
- **Executor** (`PiperTrajectoryExecutor`): uses `positions` and
  `time_from_start`; it does not command from the velocity/acceleration
  arrays.
- **Consequence**: filling zeros would make `_check_rates` see
  `max_seen_v = 0` and `max_seen_a = 0`, bypassing the profile rate checks.
  This is why the Studio must not “补零” to satisfy the schema.

### `holder`

- **Published schema v0.9.0**: not a property of `MotionCommand`
  (`additionalProperties: false`), so the Studio command is rejected.
- **System model**: `holder: str = ""` is an explicit optional extension
  (“the DDS MotionCommand has no holder field; legacy HTTP commands omit it”).
- **System authorization**: the gateway binds an absent holder from the lease
  (`_bind_holder`), and the lease authority checks the asserted holder against
  the lease holder. The field is an assertion/defence-in-depth, not the lease
  identity by itself.
- **Deployed gateway**: `GatewayApp` parses the HTTP body with
  `MotionCommand.from_dict`, which accepts the extra `holder` and missing
  arrays. This is why prior supervised runs accepted the Studio shape even
  though the published schema rejects it.

## 3. Compatibility matrix

| Element | v0.9.0 schema | Studio `trajectory_command` | System parser | System safety / executor | Gateway HTTP |
|---|---|---|---|---|---|
| Point `positions` | required, number[] | present | accepted | used for motion | accepted |
| Point `velocities` | **required**, number[] | **absent** | optional, defaults `[]` | checks if present, else finite differences | accepted |
| Point `accelerations` | **required**, number[] | **absent** | optional, defaults `[]` | checks if present, else derived velocities | accepted |
| `holder` | **forbidden** (`additionalProperties: false`) | **present** (`holder` arg) | optional extension | `require_holder` checks match; bound from lease if absent | accepted |
| `contract`/profile hashes | required | present/validated | checked | checked | checked |
| `trajectory` joint names/order | required | six PiPER joints | parsed | checked by executor/safety | accepted |

**Observed conclusion:** the published schema is stricter than the deployed
System parser in two places (arrays required; holder forbidden). The Studio
builder matches the deployed transport, not the published schema. Prior
supervised runs prove the deployed transport accepted the shape, not that the
published contract is satisfied.

## 4. Candidate options

### Option A (recommended): align the published schema to the deployed transport

Make `velocities` and `accelerations` optional (or allow an empty array) and
add an optional `holder` string to `MotionCommand` in a new
`jcheng-interfaces` tag (for example v0.10.0), documenting that:
- an empty array means “not supplied; System derives/checks from
  positions/time”,
- `holder` is an optional lease-holder assertion.

- Studio: no command-shape change; update the pin/hash and regenerate the
  vendored schema; the existing gate then accepts the current command.
- System: no parser/executor change; add contract-version/fixture tests.
- Motion semantics: **unchanged** (no new fields are fabricated; the System
  continues to derive rate checks from positions/time when arrays are empty).
- Migration: new interfaces tag + manifest + Studio pin + System pin; a
  deployed gateway upgrade must be read-only verified before any replay. The
  contract hash changes, so the Studio’s expected hash and any deployment
  override must be updated deliberately.
- Risk: low motion risk; moderate release/coordination work.

### Option B: Studio supplies real velocities/accelerations, schema adds holder

Compute per-point velocities/accelerations from the stored positions/time
(not zeros), matching the finite-difference semantics the System already uses,
and keep `holder`; the schema adds holder (and keeps arrays required).

- Studio: new computation/validation code, more edge cases at waypoints,
  discontinuity and imported-trajectory tests.
- System: safety must agree with the Studio’s values; add cross-checks.
- Motion semantics: the executor still uses positions/time, but safety now
  consumes the supplied arrays; a mismatch can reject or, worse, under-check
  if the values are wrong. Needs careful equivalence tests.
- Risk: medium; more code and test surface.

### Option C: a versioned command/envelope variant

Introduce a new `kind`/contract variant for a positions/time-only trajectory.
- Largest change; affects gateway parsing, System model/safety, Studio,
  schemas and deployment. Not justified for the current single-consumer case.

### Option D: keep the Studio gate and replay disabled

No contract or System change; the Studio continues to refuse the command.
- Lowest risk, but replay stays unavailable. This is the current state until
  A or B is chosen.

## 5. Recommendation

Choose **Option A** first: it is the smallest cross-repository change that
removes the drift without inventing velocity data or changing what the
executor does. If the contract owners require explicit per-point
velocities/accelerations, choose **Option B** only with a safety-equivalence
test matrix; do not add zeros.

## 6. Minimal cross-repository test list

1. **interfaces**
   - New schema validates a `MotionCommand` with positions/time only and an
     optional `holder`.
   - The same schema still rejects a malformed trajectory, wrong joint count,
     negative time and an unknown `profile`.
   - Manifest/hash regeneration and version bump are reviewed.
2. **jcheng-system**
   - `MotionCommand.from_dict` round-trips empty arrays and present/absent
     holder.
   - `_check_rates` finite-difference behavior for empty velocities; explicit
     values still enforce limits.
   - Gateway accepts the exact Studio payload and rejects a holder/lease
     mismatch and an unknown contract hash.
   - Executor’s positions/time path is unchanged.
3. **jcheng-studio**
   - Real `trajectory_command` validates against the new pinned schema.
   - Invalid command still makes no lease POST/DELETE and no motion call.
   - Contract pin/override mismatch is rejected.
4. **Hardware (separate authorization)**
   - One supervised replay with the new contract; bus-verified terminal state,
     stop latch armed, no automatic retry. This is not part of the offline
     task and cannot be claimed from mock tests.

## 7. What this task did not do

- No published schema, gateway or System motion code was modified.
- No velocity/acceleration zeros were added to production.
- No `holder` field was removed from production to silence the schema.
- Replay execution remains **refused** (`REPLAY_CONTRACT_INVALID`); this
  document is input to the cross-repository decision, not an acceptance.
