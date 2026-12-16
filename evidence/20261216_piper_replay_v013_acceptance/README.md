# 2026-12-16 — v0.13 supervised replay acceptance (failed at preflight)

> Status: **Failed at preflight; no motion occurred.** The Studio 0.13.0
> candidate was exercised against the deployed Orin HTTP gateway with a
> separate, explicitly authorized operator session. The read-only preflight
> rejected the schema-shaped trajectory with `INTENT_REJECTED` /
> `NOT_LEASE_HOLDER`; no execute was sent and no operation or lease remained.
> This is a failed hardware bound, not a hardware verification. At the time
> of this failed attempt replay stayed refused for production and 0.13
> remained an untagged candidate; the same-day retry passed and 0.13.0 was
> released in #82.
>
> **Same-day resolution:** after [`jcheng-system` PR #168](https://github.com/JCHENG-Robotics/jcheng-system/pull/168)
> merged as `9011a28` and the gateway was rebuilt on v0.9.0, the supervised
> retry passed; see
> [`../20261216_piper_replay_v013_hardware_acceptance/README.md`](../20261216_piper_replay_v013_hardware_acceptance/README.md).
> This file remains the historical record of the failed preflight.

## 1. Authorization and safety preconditions

- Operator: JerichoCheng, at the cell. Confirmed in session: cell clear,
  surrounding area clear, physical power cutoff reachable.
- Capture service: `piper_web` / `piper_capture` not running. The acceptance
  Studio was started without a capture client and with the explicit
  deployment policy `attested_sole_writer` plus a written sole-writer
  attestation in its private environment file.
- Competing writer: the Orin user service `nrp.service` / `piper_bridge`
  (`allow_motion=true`, `can_follower1`) was stopped by the
  operator's sudo authorization before the gateway started. Verified
  afterwards: no `piper_bridge` process, port 8877 closed, no `rx_all`
  receiver on `can_follower1` other than the passive teach observer (its unit
  blocks `sendto`/`sendmsg`/`sendmmsg`).
- Gateway: `jcheng-piper-gateway-080.service` started manually on loopback
  port 8768 and stayed `DISARMED` until the explicit
  `POST /v1/safety/arm` with `operator_id=JerichoCheng`,
  checklist `v0.13-supervised-replay-acceptance-20261216`, and
  `confirm_phrase=I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT`; result
  `ARMED_IDLE`, `stop_latched=false`.

## 2. Environment

| Item | Value |
|---|---|
| Date | 2026-12-16 07:38–07:39 UTC (15:38–15:39 AWST) |
| Studio | `jcheng-studio` `main` `9341389`, release `studio-0.13.0-9341389`, `VERSION` 0.13.0, gateway-bound console router on loopback port 8010, active device `agilex.piper-x` |
| Studio contract pin | `jcheng-interfaces` v0.9.0, expected hash `sha256:e2688e9370382127d5886f3d50bfae37caed244a1eb8ce24cf27e94be44cd74f` |
| Gateway | AGX Orin, `jcheng-piper-gateway-080.service` source bundle v0.8.0, HTTP loopback port 8768 via existing SSH tunnel |
| Gateway contract | 0.8.0, `sha256:bbaf1edc9142c928443609fb8845ef21c79d2d131cac4761ab5f24be7eb817e3` |
| Gateway profile | `sha256:58d81c1ca03bd9e3996c830daa3fc2f06811cb66111cd2906129960539e688b0` |
| Contract override | `ARMPI_GATEWAY_V1_CONTRACT_HASH=sha256:bbaf1edc…` recorded for this session. Review: `schemas/messages.v1.schema.json` is byte-identical between `jcheng-interfaces` v0.8.0 and v0.9.0; v0.9.0 adds only the skill-consumer contract/manifest changes |
| Capture | no capture client; `NOT_CONFIGURED` with `attested_sole_writer` attestation; capture tunnel 8081 not serving |
| State | private acceptance state and trajectory directory outside git |

## 3. What ran

| Time (UTC) | Action | Result |
|---|---|---|
| 07:38:24 | Gateway `/v1/health`, `/v1/contract`, `/v1/state`, `/v1/safety` | `ok`, contract 0.8.0, fresh measured state, `DISARMED`, `stop_latched=false` |
| 07:38:53 | `POST /v1/safety/arm` | HTTP 200 `ARMED_IDLE`, `stop_latched=false` |
| 07:38:5x | Studio `GET /api/piper/replay/status` | `enabled=true`, `configured=true`, `reachable=true`, `authenticated=true`, `contract_compatible=true`, `telemetry_fresh=true`, `motion_admissible=true`, `ready=true`, no blocking reasons; capture `NOT_CONFIGURED` with `attested_sole_writer=true` |
| 07:39:07 | `POST /api/piper/replay/smoke` | trajectory `smoke-20261216T073907Z`, 5 waypoints, 8.0 s, points `sha256:8e055caf90d342dc5038f724b07ef1027e7840fe30a4e2f0c29c008adb7c725e` |
| 07:39:08 | `POST /api/piper/replay/validate` (read-only preflight) | HTTP 409 `INTENT_REJECTED` / `NOT_LEASE_HOLDER`; `validation.approved=false`, violation `control lease is not valid`; no preview token |
| 07:39:42 | `POST /v1/safety/disarm` | HTTP 200 `DISARMED`, `stop_latched=false`, `safety_generation=2`; reason recorded: preflight rejected `NOT_LEASE_HOLDER`, no motion occurred |

## 4. Failure and root cause

- The HTTP gateway parses the request with `MotionCommand.from_dict()` and
  calls `HardwareAuthority.validate_arm(command)`. The authority passes
  `holder=command.holder or None` to `LeaseManager.check()`, and the lease
  manager was constructed with `require_holder=True`; a missing holder is
  rejected with `NOT_LEASE_HOLDER` before limits or executor checks.
- `_bind_holder` — the helper that derives the lease holder from `lease_id` —
  exists only in `jcheng_vendor/piper_runtime_node.py` (the DDS runtime node),
  not on the HTTP `GatewayApp` path.
- Studio 0.13's `trajectory_command()` emits the published v0.9.0
  `MotionCommand` shape: real per-point finite-difference
  `velocities`/`accelerations` and no `holder` field. The pinned schema sets
  `additionalProperties: false` and has no `holder` property, so adding
  `holder` would make the command schema-invalid and the Studio's local schema
  gate would refuse it.
- Net effect: every schema-valid v0.13 Studio replay command fails at HTTP
  preflight before any motion against this gateway. This corrects the ST-23
  assumption that the gateway binds an absent `holder` from `lease_id`.

Follow-up: [`jcheng-system` PR #168](https://github.com/JCHENG-Robotics/jcheng-system/pull/168)
binds an absent HTTP `holder` from `lease_id` before validate/execute, keeps
explicit mismatched holders rejected with `NOT_LEASE_HOLDER`, and keeps
`require_holder=True`. It adds MockStack and PiPERStack regression tests. A
gateway rebuild/deploy and a new separately authorized supervised session are
required before this acceptance can pass.

## 5. Safety evidence (no motion)

- Operations after the failed validation:
  `{"items":[],"count":0,"unresolved_count":0}` — no operation was recorded and
  no execute request was sent.
- `can_follower1` `tx_packets`: `338752` before arm and `338752` after disarm
  (unchanged).
- Joint positions before arm vs after disarm: maximum component delta `0.0°`
  (identical vectors).
- Safety after failure/disarm: `DISARMED`, `stop_latched=false`,
  `safety_generation=2`; no stop latch or protective violation.
- At session end the gateway was stopped (`8768` closed), the Studio candidate
  was stopped (`8010` closed), and the Orin NRP bridge was left stopped. The
  physical power cutoff remained reachable throughout.

## 6. Files

- [health-pre-arm.json](health-pre-arm.json) — gateway health before arming
- [gateway-contract.json](gateway-contract.json) — gateway contract/profile
- [state-pre-arm.json](state-pre-arm.json) — measured joint state before arming
- [safety-pre-arm.json](safety-pre-arm.json) — `DISARMED` before arming
- [studio-replay-status-pre-arm.json](studio-replay-status-pre-arm.json) — Studio
  replay readiness before arming (private trajectory path redacted)
- [arm-response.json](arm-response.json) — explicit arm response
- [safety-armed.json](safety-armed.json) — `ARMED_IDLE`
- [studio-replay-status-armed.json](studio-replay-status-armed.json) — Studio
  replay readiness while armed
- [smoke-trajectory.json](smoke-trajectory.json) — stored measured-relative
  smoke plan (5 waypoints, 8.0 s)
- [smoke-response.json](smoke-response.json) — Studio import summary and
  `points_sha256`
- [validate-response.json](validate-response.json) — HTTP 409
  `INTENT_REJECTED` / `NOT_LEASE_HOLDER` preflight failure
- [operations-after-failed-validate.json](operations-after-failed-validate.json)
  — zero operations recorded
- [disarm-response.json](disarm-response.json) — explicit disarm
- [safety-disarmed.json](safety-disarmed.json) — final safety state
- [state-post-disarm.json](state-post-disarm.json) — final measured positions
- [can-follower1-tx-before.txt](can-follower1-tx-before.txt) and
  [can-follower1-tx-after.txt](can-follower1-tx-after.txt) — unchanged bus
  transmit counter

## 7. Limits

- No motion, stop-latch, or UNKNOWN-recovery path was exercised because the
  preflight was rejected before any lease remained or execute was dispatched.
- The session used a recorded v0.8.0 contract override; the normal v0.9.0
  handshake still requires a gateway built with the v0.9.0 contract pin (or the
  reviewed override) and the holder binding fix.
- Replay remains refused for production use until the gateway fix is merged,
  deployed and a new supervised acceptance session passes.
