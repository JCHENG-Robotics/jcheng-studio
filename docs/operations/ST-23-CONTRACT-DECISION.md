# ST-23 offline contract decision material (2026-12-08)

Status: **decision material (2026-12-08), updated 2026-12-16**. This document
does not modify the published contract, the Studio command builder, the
System gateway or any motion semantics. The initial 2026-12-16 hardware
preflight failed at `NOT_LEASE_HOLDER` before any motion (§10); after
jcheng-system PR #168 merged and the gateway was rebuilt on v0.9.0, the
supervised retry passed (§11).

> **2026-12-16 hardware preflight update:** the supervised replay preflight
> against the deployed Orin HTTP gateway failed with `NOT_LEASE_HOLDER`
> before any motion. See §10 and
> [`evidence/20261216_piper_replay_v013_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_acceptance/README.md).
>
> **2026-12-16 retry update:** after jcheng-system PR #168 (`9011a28`) and the
> v0.9.0 gateway rebuild, the supervised smoke + in-flight stop acceptance
> passed (§11). Evidence:
> [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_hardware_acceptance/README.md).

The System behavior below was read from source, not executed as a System test.
The one deliberate experiment is the Studio-side schema validation already in
`backend/tests/test_contract_schema.py`.

## 1. Sources read (read-only)

| Source | Version / commit | What was read |
|---|---|---|
| `JCHENG-Robotics/jcheng-interfaces` | tag `v0.9.0`, commit `0dc7f730924fd0a92d8033868240e20337dced95` | `schemas/messages.v1.schema.json`: `MotionCommand`, `JointTrajectoryPoint`, `JointTrajectory` |
| `JCHENG-Robotics/jcheng-system` | `origin/main` `3bcc22e` (`chore(system): migrate the contract pin to interfaces 0.9.0 (#162)`) | `models.py`, `safety.py`, `gateway.py`, `piper_runtime_node.py` |
| `JCHENG-Robotics/jcheng-studio` | `origin/main` `d7f886d` (r3 base) | `backend/app/adapters/piper_replay.py`, `backend/app/contract_schema.py`, `backend/app/contracts/messages.v1.schema.json` |

No source was modified to produce this document.

## 2. What each field means today

### 2.1 `required` in the schema means “key present”, not “array non-empty”

`JointTrajectoryPoint.required` in v0.9.0 is
`["positions", "velocities", "accelerations", "time_from_start"]`. Each array
is declared as `{"type": "array", "items": {"type": "number"}}` with **no
`minItems`**. Therefore:

- `{"positions": [...], "velocities": [], "accelerations": [], "time_from_start": 0}`
  is **schema-valid**;
- omitting the `velocities` or `accelerations` key is **schema-invalid**;
- an all-zero array `[0, 0, ...]` is **schema-valid** and is not the same as an
  empty array.

### 2.2 Missing vs empty vs all-zero in the System

- **System model** (`jcheng_system_core.models.JointTrajectoryPoint`):
  `velocities` and `accelerations` default to `[]`; `from_dict` reads a missing
  key as `[]`. Missing and empty therefore become the same empty list in the
  model.
- **System safety** (`SafetySupervisor._check_rates`, `safety.py`):
  - For each point, if `point.velocities` is non-empty, its maximum absolute
    value is checked against the profile limit; if it is empty, the code
    computes a finite-difference velocity from consecutive `positions`/`dt`
    (except the first point, which has no previous point).
  - If `point.accelerations` is non-empty, its maximum absolute value is
    checked; if it is empty, acceleration is derived **only when both the
    previous and current `velocities` are non-empty** (`previous.velocities and
    point.velocities`).
  - **When both derivative arrays are empty, `_check_rates` derives velocity
    from positions/time but does not derive acceleration at all.**
    `max_seen_a` remains `0`, so the acceleration limit is not evaluated.
  - **All-zero arrays are treated as supplied values**: `max_seen_v = 0` and
    `max_seen_a = 0`, so both rate checks pass without measuring the actual
    positions/time derivative. This is a bypass, not an equivalent “empty”
    case.
- **Executor** (`PiperTrajectoryExecutor`): uses `positions` and
  `time_from_start`; it does not command from the velocity/acceleration
  arrays.

**Correction to the earlier draft:** it is wrong to say “an empty array means
the System automatically completes both velocity and acceleration checks.”
Empty arrays give **velocity coverage by finite difference**, but **no
acceleration coverage** when velocities are also empty. All-zero arrays give
**neither** a real velocity nor acceleration check.

### 2.3 `holder`

- **Published schema v0.9.0**: not a property of `MotionCommand`
  (`additionalProperties: false`), so the Studio command is rejected.
- **System model**: `holder: str = ""` is an explicit optional extension
  (“the DDS MotionCommand has no holder field; legacy HTTP commands omit it”).
- **System authorization**: the DDS runtime node binds an absent holder from
  the lease (`_bind_holder`), and the lease authority checks the asserted
  holder against the lease holder when `require_holder` is on. The HTTP
  gateway did **not** bind an absent holder as of the deployed v0.8.0
  candidate and `origin/main` on 2026-12-16 (§10); it calls
  `HardwareAuthority.validate_arm()` with `holder=command.holder or None`, so
  a missing holder is rejected with `NOT_LEASE_HOLDER`. The field is an
  assertion / defence-in-depth, not the lease identity by itself.
- **Deployed gateway**: `GatewayApp` parses the HTTP body with
  `MotionCommand.from_dict`, which accepts the extra `holder` and missing
  arrays. This is why prior supervised runs accepted the Studio shape even
  though the published schema rejects it.

## 3. Compatibility matrix

| Element | v0.9.0 schema | Studio `trajectory_command` | System parser | System safety / executor | Gateway HTTP |
|---|---|---|---|---|---|
| Point `positions` | required, number[] | present | accepted | used for motion | accepted |
| Point `velocities` key | **required**; `[]` is valid | **absent** | optional, missing -> `[]` | empty: finite-difference velocity; non-empty: direct limit check; all-zero: bypass | accepted |
| Point `accelerations` key | **required**; `[]` is valid | **absent** | optional, missing -> `[]` | empty + empty velocities: **no acceleration check**; empty + non-empty velocities: derived from velocities; all-zero: bypass | accepted |
| `holder` | **forbidden** (`additionalProperties: false`) | **present** (`holder` arg) | optional extension | `require_holder` checks match; bound from lease if absent | accepted |
| `contract`/profile hashes | required | present/validated | checked | checked | checked |
| `trajectory` joint names/order | required | six PiPER joints | parsed | checked by executor/safety | accepted |

| Case | Schema | System model | Velocity coverage | Acceleration coverage |
|---|---|---|---|---|
| Key missing | invalid | `[]` | finite difference | none (unless accelerations present) |
| Key present, `[]` | **valid** | `[]` | finite difference | none (unless accelerations present) |
| Key present, `[0,...]` | **valid** | supplied list | **bypassed (0)** | **bypassed (0)** |

**Observed conclusion:** the published schema is stricter than the deployed
System parser on key presence and holder, but **not** on array emptiness. A
valid-but-empty command would still leave acceleration unchecked when
velocities are also empty. Prior supervised runs prove the deployed transport
accepted the Studio shape; they do not prove that the published contract or
the rate coverage is complete.

## 4. Candidate options

### Option A (candidate, pending verification; not yet “System unchanged”)

Align the published schema to the deployed transport: make the
`velocities`/`accelerations` keys optional (or document that `[]` means “not
supplied”) and add an optional `holder` string to `MotionCommand`.

This is **only a candidate**. “Relax the schema and System needs no change” is
**not established** until all of the following decision conditions are
answered:

1. **Velocity consistency**: when arrays are omitted/empty, the System derives
   velocity from positions/time. Verify that the derived maximum is compared
   with the same profile limit and that the first point (no previous point) is
   acceptable. Decide whether the first segment needs an explicit velocity.
2. **Acceleration coverage**: with both arrays empty, `_check_rates` performs
   **no acceleration check**. Decide whether velocity-only coverage is
   acceptable, or require at least velocities, or require the System to derive
   acceleration from positions/time (second difference). If acceleration must
   be covered and arrays stay empty, **System code must change**; Option A is
   then not “System unchanged”.
3. **Holder authorization**: decide whether `holder` is optional, required, or
   removed from the command. Test absent, empty, matching and mismatched
   holder with `require_holder` on; confirm that `_bind_holder` cannot turn a
   missing assertion into an unintended bypass.
4. **Compatibility and rollout**: new interfaces tag + manifest + Studio pin +
   System pin; deployed gateway contract hash update must be read-only verified
   before replay; hardware acceptance is separate.
5. **No fabricated data**: Studio still must not add zeros or drop fields to
   pass the schema.

If those conditions cannot be met, keep Option A unapproved and replay closed.

### Option B: Studio supplies real velocities/accelerations, schema adds holder

Compute per-point velocities/accelerations from the stored positions/time
(not zeros), matching the finite-difference semantics the System already uses,
and keep `holder`; the schema adds holder (and keeps arrays required).

- Studio: new computation/validation code, more edge cases at waypoints,
  discontinuity and imported-trajectory tests.
- System: safety must agree with the Studio’s values; add cross-checks,
  including the first point and acceleration boundaries.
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
  A or B is decided and verified.

## 5. Recommendation

Do **not** select Option A merely because it is the smallest schema change.
The decision sequence is:

1. Contract owners and System safety owners agree on the required rate
   coverage (velocity only, or velocity + acceleration).
2. If acceleration coverage is required and the command has empty derivative
   arrays, decide whether System derives acceleration from positions/time or
   whether the Studio must supply it. A schema-only change is **not** enough.
3. Resolve the holder authorization policy (optional vs required; absent vs
   empty vs mismatch).
4. Only then choose A or B, add cross-repo tests, update pins and perform
   separate hardware acceptance.

Until then, **replay remains disabled**. This document is not an approval of a
schema relaxation.

## 6. Minimal cross-repository test list

1. **interfaces**
   - Schema cases: missing key, `[]`, all-zero array, and a correct derivative
     array; confirm which are valid and why.
   - New schema validates a `MotionCommand` with positions/time only and an
     optional `holder` **only if** the decision requires that shape.
   - The same schema still rejects a malformed trajectory, wrong joint count,
     negative time and an unknown `profile`.
   - Manifest/hash regeneration and version bump are reviewed.
2. **jcheng-system**
   - `MotionCommand.from_dict` round-trips missing, empty and all-zero arrays;
     confirm they remain distinguishable at the point where safety decides
     coverage.
   - `_check_rates` tests: empty velocities -> finite-difference velocity;
     empty velocities + empty accelerations -> **no acceleration check**
     (assert the current behavior explicitly); non-empty velocities +
     empty accelerations -> derived acceleration; all-zero arrays -> bypass
     (assert and decide whether to reject).
   - Gateway accepts the exact Studio payload and rejects a holder/lease
     mismatch and an unknown contract hash.
   - Executor’s positions/time path is unchanged.
3. **jcheng-studio**
   - Real `trajectory_command` validates against the new pinned schema only
     after the decision.
   - Invalid command still makes no lease POST/DELETE and no motion call.
   - Contract pin/override mismatch is rejected.
4. **Hardware (separate authorization)**
   - One supervised replay with the new contract; bus-verified terminal state,
     stop latch armed, no automatic retry. This is not part of the offline
     task and cannot be claimed from mock tests.

## 7. Separate cross-repo task (ST-23-CROSSREPO)

This decision is **not** part of PR #53 and does not create a new Studio
behavior. Record it as a separate cross-repository task:

| Field | Value |
|---|---|
| Task id | `ST-23-CROSSREPO` |
| Repositories | `jcheng-interfaces` (contract), `jcheng-system` (safety/gateway), `jcheng-studio` (consumer) |
| Owner | Contract owner + System safety owner; Studio owner consumes |
| Scope | Decide missing/empty/zero derivative semantics, acceleration coverage, holder optionality; update contract/system only after the decision |
| Out of scope | Studio production command changes, zero filling, removing holder, real replay |
| Entry condition | This document reviewed; rate/acceleration/holder decision recorded |
| Exit criteria | New interfaces tag and manifest; System tests for `_check_rates` and holder; Studio pin update; separate hardware acceptance |
| Current state | **`FIXED_VERIFIED` 2026-12-16 (§9–§11): Studio-side alignment implemented; failed preflight finding (§10) fixed by jcheng-system #168 merged as `9011a28`; v0.9.0 gateway deployed; supervised smoke + stop replay passed (§11)** |

No cross-repository issue or PR was opened from this Studio task; this table is
the task record handed to normal review.

## 8. What this task did not do

- No published schema, gateway or System motion code was modified.
- No velocity/acceleration zeros were added to production.
- No `holder` field was removed from production to silence the schema.
- At the time of this decision replay execution remained **refused**
  (`REPLAY_CONTRACT_INVALID`); this document is input to the cross-repository
  decision, not an acceptance. Later resolution is recorded in §9–§11.


## 9. Studio implementation decision (2026-12-16)

The owner authorized the Studio-side contract alignment. Option A/B are not
required to unblock the Studio: the published v0.9.0 schema already requires
the derivative arrays and forbids `holder`; the DDS runtime node binds an
absent `holder` from `lease_id` (`_bind_holder`; `require_holder` still
compares the bound holder with the lease holder). The HTTP gateway was
assumed to do the same, but the 2026-12-16 hardware preflight found it does
not (§10).

Decision implemented in Studio:

- `trajectory_command()` computes **real** piecewise-linear derivatives from
  the stored positions/time: each segment velocity is `(p[i+1]-p[i])/dt`;
  the last point keeps the final segment velocity; `accelerations[i]` is
  `(v[i]-v[i-1])/dt` for `i >= 1` and `0` at the first point (the System never
  derives acceleration for index 0). No zero filling is used for motion
  segments.
- The command omits `holder`. The DDS runtime node's `_bind_holder` fills it
  from the lease id; the HTTP gateway binding fix is jcheng-system PR #168
  (merged as `9011a28`, §10–§11).
- The local schema gate remains in force: any command that still does not
  validate against the pinned v0.9.0 schema is refused before any lease or
  motion call.
- With non-empty `velocities`/`accelerations`, the System `_check_rates`
  consumes the supplied values directly, so both rate checks are exercised
  (previously empty/omitted arrays left acceleration unchecked).
- Tests: `tests/test_contract_schema.py` pins schema validity and the
  derivative values; `tests/test_piper_replay.py` runs the real builder through
  the full mock-gateway validate/execute chain.

Residual / separate: the deployed gateway must report the pinned v0.9.0
contract hash (or the reviewed override); the first hardware preflight attempt
on 2026-12-16 failed before motion (§10), then the retry passed after the
gateway fix (§11).

## 10. 2026-12-16 supervised hardware preflight finding (FAILED, no motion)

Attempted against the Orin PiPER gateway (`jcheng-piper-gateway-080`, v0.8.0
bundle, contract `sha256:bbaf1edc…`, reviewed override because the v0.8.0 and
v0.9.0 messages schema files are byte-identical) with separate operator
authorization. After stopping the competing NRP `piper_bridge`, arming to
`ARMED_IDLE`, and creating the measured smoke plan `smoke-20261216T073907Z`
(5 waypoints / 8.0 s, `sha256:8e055caf…`), the Studio read-only preflight
(`POST /api/piper/replay/validate`) returned HTTP 409 `INTENT_REJECTED` /
`NOT_LEASE_HOLDER` (`validation.approved=false`, violation `control lease
is not valid`).

Finding: `GatewayApp` parses HTTP commands with `MotionCommand.from_dict()`
and `HardwareAuthority.validate_arm()` checks `holder=command.holder or None`
against `LeaseManager(require_holder=True)`. The DDS-only `_bind_holder` is
not called on the HTTP paths, so a schema-valid v0.9 command (which forbids
`holder`) cannot pass. No execute was sent, no operation was recorded,
`can_follower1` tx_packets were unchanged (`338752`), joint positions moved
0.0°, and the gateway was disarmed afterwards (`DISARMED`,
`stop_latched=false`). Evidence:
[`evidence/20261216_piper_replay_v013_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_acceptance/README.md).

Disposition at the time: hardware acceptance was **failed at preflight**;
ST-23 status was `BLOCKED_EXTERNAL`; replay stayed refused for production; no
stable v0.13 release. [`jcheng-system` PR #168](https://github.com/JCHENG-Robotics/jcheng-system/pull/168)
added missing-holder binding from `lease_id` on the HTTP validate/execute
paths (keeping explicit mismatch rejection and `require_holder`) with
MockStack and PiPERStack tests. It merged as `9011a28`; the gateway rebuild
and retry outcome are in §11.

## 11. 2026-12-16 supervised replay acceptance retry (PASSED)

After `jcheng-system` PR #168 merged to main as `9011a28` and the Orin gateway
was switched (drop-in `40-gateway-9011a28.conf`) to a source bundle built from
that main, the deployed gateway reported `jcheng-interfaces` v0.9.0
(`sha256:e2688e93…`) and matched the Studio pin with no override. Studio main
`f7cbe05` (release `studio-0.13.0-f7cbe05`, 318 files verified) was bound to
it; the operator confirmed cell clear and physical cutoff reachable, and
authorized arming, one 8 s smoke replay and an in-flight system stop test.

- Smoke `smoke-20261216T080204Z` (5 waypoints / 8.0 s, `sha256:8e055caf…`)
  validated `approved=true` (`lease.auto=true`, holder `jcheng-studio`) and
  executed: HTTP 200 in 8.407 s, `outcome=COMPLETED`, `bus_verified=true`,
  message `bus verified final target`, operation `op_4534fc89a62ffd82`, lease
  released; gateway evidence `ev-838763fe074b`.
- Stop test `smoke-20261216T080245Z` (5 / 8.0 s, `sha256:d8b739cc…`): after
  `MOTION_ACTIVE` and 1.0 s of low-speed motion,
  `POST /api/devices/agilex.piper-x/stop` returned HTTP 200 in 0.546 s,
  `accepted=true`, message `measured pose hold sent`, safety `STOP_LATCHED`
  (generation 2); the active execute returned `ABORTED` /
  `SAFETY_STOP_LATCHED`, operation `op_35cc9e69921f1653` `ABORTED`, lease
  released, operations 2 / unresolved 0; sampled max post-stop joint delta was
  `0.0°` (controlled measured-pose hold, software stop, not an e-stop);
  gateway evidence `ev-a938915700d5`.
- `POST /v1/safety/reset` returned `DISARMED` (generation 3),
  `stop_latched=false`, fresh measured state, positions unchanged.
  `can_follower1` tx_packets: 338752 → 339245 (smoke) → 339372 (stop) → 339372
  (reset). Gateway and Studio were stopped; the NRP bridge was left stopped.
- Evidence:
  [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_hardware_acceptance/README.md).
  Scope limits: one follower arm, no gripper or payload, `UNKNOWN`
  outcome/recovery not triggered; LAN activation and stable release remain
  separate.
