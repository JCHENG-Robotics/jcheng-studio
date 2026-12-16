# 2026-12-16 — v0.13 supervised hardware acceptance (smoke + in-flight stop)

> Status: **Verified (L5, one supervised session, 2026-12-16)** for the
> ST-23 replay acceptance runbook: one schema-valid v0.9 `MotionCommand`
> completed on the real gateway with a bus-verified final target, and the
> in-flight Studio system stop path was exercised. This is a software stop;
> the platform has no certified physical e-stop, brake or self-collision
> model, and the physical power cutoff remained reachable at the cell.
> Scope is one follower arm, one 8 s smoke trajectory and one interrupted
> bounded smoke move; no gripper, payload, UNKNOWN-recovery or multi-run
> repeatability claim is added.

## 1. Authorization

- Operator: JerichoCheng, at the cell. For this retry session the operator
  explicitly confirmed: cell clear, physical power cutoff reachable, and
  authorized both (a) arming plus one 8 s low-speed smoke replay and
  (b) triggering the system stop during a bounded low-speed move.
- Competing writer: the Orin NRP `nrp.service` / `piper_bridge` was already
  stopped from the earlier attempt and verified absent before this session;
  `piper_web` / `piper_capture` were not running. The Studio had no capture
  client and used `JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer` with a
  written sole-writer attestation.
- The Studio never armed the system: arming used the gateway's explicit
  `POST /v1/safety/arm` with `operator_id=JerichoCheng` and
  `I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT`.

## 2. Environment

| Item | Value |
|---|---|
| Date | 2026-12-16, 07:58–08:03 UTC (15:58–16:03 AWST) |
| Studio | `jcheng-studio` `main` `f7cbe05`, release `studio-0.13.0-f7cbe05`, `VERSION` 0.13.0, bundle SHA-256 `ae1cb3e8…` (318 files verified), gateway-bound console router on `127.0.0.1:8010`, device `agilex.piper-x` |
| Studio contract pin | `jcheng-interfaces` v0.9.0 `sha256:e2688e93…`; no contract override was set |
| Gateway | AGX Orin, `jcheng-piper-gateway-080.service` switched by drop-in `40-gateway-9011a28.conf` to source bundle `/home/ckw/ckw_labpick-gateway-9011a28` built from `jcheng-system` `main` `9011a28` (includes PR #168 holder binding), loopback `127.0.0.1:8768` via SSH tunnel |
| Gateway contract | 0.9.0, `sha256:e2688e9370382127d5886f3d50bfae37caed244a1eb8ce24cf27e94be44cd74f` — standard handshake matched Studio pin |
| Gateway profile | `sha256:58d81c1ca03bd9e3996c830daa3fc2f06811cb66111cd2906129960539e688b0` |
| CAN | `can_follower1`, 1 Mbps; gateway the only motion writer (passive teach observer only) |
| Capture | no capture client; `NOT_CONFIGURED` admitted by `attested_sole_writer` |
| Previous failed preflight | `evidence/20261216_piper_replay_v013_acceptance/README.md` (same day, `NOT_LEASE_HOLDER`, no motion) |

## 3. Preconditions and handshake

- Gateway health `status=ok`, contract 0.9.0, state fresh and measured
  (`truth=measured`, `verification=bus`), safety `DISARMED`,
  `stop_latched=false`, `safety_generation=1`.
- Studio replay status before arming: `enabled=true`, `configured=true`,
  `reachable=true`, `authenticated=true`, `contract_compatible=true`,
  `telemetry_fresh=true`, `motion_admissible=false`, `ready=false`, only
  blocking reason `SAFETY_DISARMED`; capture `NOT_CONFIGURED` with
  `attested_sole_writer=true`.
- `POST /v1/safety/arm` (contract/profile from the gateway, checklist
  `v0.13-retry-20261216`) returned HTTP 200 `ARMED_IDLE`, `stop_latched=false`.
- Studio replay status after arming: `motion_admissible=true`, `ready=true`,
  no blocking reasons.

## 4. Smoke replay execution

| Time (UTC) | Step | Result |
|---|---|---|
| 08:02:04 | Studio `POST /api/piper/replay/smoke` | `smoke-20261216T080204Z`, 5 waypoints, 8.0 s, `points_sha256=sha256:8e055caf90d342dc5038f724b07ef1027e7840fe30a4e2f0c29c008adb7c725e` |
| 08:02:04 | Studio `POST /api/piper/replay/validate` | HTTP 200; `approved=true`, `reason_code=OK`, `lease.auto=true` (`holder=jcheng-studio`), contract/profile matched preflight |
| 08:02:04–12 | Studio `POST /api/piper/replay/execute` | HTTP 200 in 8.407 s; `outcome=COMPLETED`, `bus_verified=true`, `reason_code=OK`, message `bus verified final target`; operation `op_4534fc89a62ffd82` `COMPLETED`; lease released; `audit_incomplete=false` |
| 08:02:12 | Post-run gateway state/safety | positions `[-0.010926, 0.137933, -0.035762, 0.059202, 0.0, -0.055589]` rad, fresh; safety `ARMED_IDLE`, `stop_latched=false`, generation 1; operations 1, unresolved 0 |

- Gateway evidence record `ev-838763fe074b`: `kind=motion`, `outcome=COMPLETED`,
  `bus_verified=true`, contract `sha256:e2688e93…`.
- Gateway evidence request carries the gateway-bound `holder` field (bound from
  `lease_id` by the PR #168 fix); the Studio command itself was schema-valid
  v0.9 with no `holder`.
- `can_follower1` `tx_packets`: `338752` (pre-arm) → `339245` after smoke
  (+493); the smoke returned the arm to the starting pose within the measured
  bus tolerance.
- Smoke trajectory: [smoke-trajectory-1.json](smoke-trajectory-1.json).

## 5. In-flight Studio system stop

The operator explicitly authorized the stop test. A second measured-relative
smoke plan was started and the Studio's named-device stop endpoint was called
after `MOTION_ACTIVE` was observed and one second of low-speed motion had
elapsed.

| Time (UTC) | Step | Result |
|---|---|---|
| 08:02:45 | Studio smoke plan | `smoke-20261216T080245Z`, 5 waypoints, 8.0 s, `points_sha256=sha256:d8b739cc4291b19a80835067640a266757e42d244d54547e0727d656e0e13ff0` |
| 08:02:46 | Studio validate | HTTP 200 `approved=true`, `reason_code=OK`, `lease.auto=true` (`holder=jcheng-studio`) |
| 08:02:46.4 | Studio execute started | `MOTION_ACTIVE` observed 0.35 s after dispatch; joint1 moved `1.054°` from the start sample before stop |
| 08:02:47.7 | Studio `POST /api/devices/agilex.piper-x/stop` with `operator_id=JerichoCheng` | HTTP 200 in 0.546 s; `accepted=true`, `layers.gateway_accepted=true`, gateway `latency_ms=527`, message `measured pose hold sent`, safety `STOP_LATCHED`, `stop_latched=true`, `stop_kind=CONTROLLED`, `safety_generation=2` |
| 08:02:48.0 | Interrupted execute response | HTTP 200; `outcome=ABORTED`, `reason_code=SAFETY_STOP_LATCHED`, message `software stop`; operation `op_35cc9e69921f1653` `ABORTED`; lease `auto=true` released; `audit_incomplete=false` |
| 08:02:48–50 | Sampled gateway state/safety at ~5 Hz | Safety transitions `ARMED_IDLE → MOTION_ACTIVE → STOP_LATCHED`; 15 samples; max post-stop joint delta from the nearest-to-stop sample to final = `0.0°` on all six joints |
| 08:02:48 | Post-stop gateway state/safety | positions `[0.007470, 0.137933, -0.035762, 0.059202, 0.0, -0.055589]` rad, fresh; safety `STOP_LATCHED`, `stop_latched=true`, generation 2, violation `SAFETY_STOP_LATCHED` with the operator reason; operations 2, unresolved 0 |

- Gateway evidence record `ev-a938915700d5`: `kind=motion`,
  `outcome=ABORTED`, `bus_verified=false` (expected for an aborted motion);
  contract `sha256:e2688e93…`.
- The stop path in system main holds at the measured pose via `JointCtrl`
  (`measured pose hold sent`) and latches safety; in this session the sampled
  post-stop pose was stable (no sag observed over the ~2 s sampled window).
  This is a software stop, not a physical e-stop; the historical quick-stop
  sag behavior belongs to the older `0x150 emergency_stop=0x01` path and was
  not invoked here.
- `can_follower1` `tx_packets`: `339245` after smoke → `339372` after stop
  (+127).
- Stop-test summary: [stop-test-summary.json](stop-test-summary.json);
  samples: [stop-test-samples.json](stop-test-samples.json).

## 6. Recovery and cleanup

- Reset: `POST /v1/safety/reset` with `operator_id=JerichoCheng` and reason
  `v0.13 supervised stop test verified hold at measured pose; arm inspected;
  cell clear; reset after test` returned HTTP 200 `DISARMED`,
  `stop_latched=false`, `safety_generation=3`; state fresh, positions unchanged
  (`[0.007470, 0.137933, -0.035762, 0.059202, 0.0, -0.055589]` rad).
- Operations remained 2 with `unresolved_count=0`; the Studio-requested lease
  was released after the ABORTED result.
- `can_follower1` `tx_packets`: `339372` unchanged across reset.
- The gateway was stopped (`8768` closed; unit reset to inactive) and the
  Studio candidate was stopped (`8010` closed). The Orin NRP `piper_bridge`
  remains stopped.

## 7. Limits

- One supervised session on one follower arm, low-speed 8 s smoke profiles with
  no payload and no gripper command.
- The stop test exercised the Studio named-device stop route and the gateway's
  controlled measured-pose hold; the `UNKNOWN` outcome/recovery path was not
  triggered because no `OUTCOME_UNKNOWN`/`TIMEOUT` occurred.
- No physical e-stop, brake, force/slip, self-collision, repeatability,
  multi-shift, other-firmware or DDS runtime claim is made.
- The acceptance covers the merged Studio `f7cbe05` candidate and merged
  `jcheng-system` `9011a28` gateway; the deployed LAN 0.13 activation and
  stable release remain separate steps.

## 8. Files

- Gateway preflight: [gateway-health.json](gateway-health.json),
  [gateway-contract.json](gateway-contract.json),
  [gateway-state.json](gateway-state.json),
  [gateway-safety.json](gateway-safety.json),
  [studio-replay-status.json](studio-replay-status.json),
  [can-follower1-tx-pre.txt](can-follower1-tx-pre.txt)
- Arm/preflight: [arm-response.json](arm-response.json),
  [safety-armed.json](safety-armed.json),
  [studio-replay-status-armed.json](studio-replay-status-armed.json)
- Smoke execution: [smoke-response.json](smoke-response.json),
  [validate-response.json](validate-response.json),
  [execute-response.json](execute-response.json),
  [state-after-smoke.json](state-after-smoke.json),
  [safety-after-smoke.json](safety-after-smoke.json),
  [operations-after-smoke.json](operations-after-smoke.json),
  [can-follower1-tx-after-smoke.txt](can-follower1-tx-after-smoke.txt),
  [smoke-trajectory-1.json](smoke-trajectory-1.json)
- In-flight stop: [stop-test-smoke-response.json](stop-test-smoke-response.json),
  [stop-test-validate-response.json](stop-test-validate-response.json),
  [stop-test-state-before.json](stop-test-state-before.json),
  [stop-test-safety-before.json](stop-test-safety-before.json),
  [stop-test-stop-response.json](stop-test-stop-response.json),
  [stop-test-execute-response.json](stop-test-execute-response.json),
  [stop-test-samples.json](stop-test-samples.json),
  [stop-test-state-after.json](stop-test-state-after.json),
  [stop-test-safety-after.json](stop-test-safety-after.json),
  [stop-test-operations.json](stop-test-operations.json),
  [stop-test-summary.json](stop-test-summary.json),
  [can-follower1-tx-after-stop.txt](can-follower1-tx-after-stop.txt),
  [smoke-trajectory-2.json](smoke-trajectory-2.json)
- Recovery/cleanup: [reset-response.json](reset-response.json),
  [safety-after-reset.json](safety-after-reset.json),
  [state-after-reset.json](state-after-reset.json),
  [operations-after-reset.json](operations-after-reset.json),
  [can-follower1-tx-after-reset.txt](can-follower1-tx-after-reset.txt),
  [cleanup-on-orin.txt](cleanup-on-orin.txt),
  [cleanup-local.txt](cleanup-local.txt)
- Gateway evidence (JSONL): [gateway-evidence-9011a28.txt](gateway-evidence-9011a28.txt)
