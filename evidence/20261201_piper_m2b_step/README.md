# 2026-12-01 — PiPER M2b joint step on the real gateway

> Status: **Verified (L5, one supervised run)**. The M2b intent surface sent one
> `JOINT_STEP` through the real Orin PiPER gateway with a Studio-requested
> short-lived lease: 3.0 s, j1 +0.05 rad (start-to-target difference 0.05 rad,
> below the 0.08 rad window), `COMPLETED` with `bus verified final target`.
> The system executor, safety supervisor, lease and stop latch were unchanged
> by the Studio side; the run also validated the new `JOINT_STEP` executor and
> its start clamp.

## 1. Authorization

- The owner authorized one supervised M2b run on 2026-12-01, with the arm
  physically clear/supported and the power cutoff reachable.
- The operator armed through the CLI with
  `I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT`; the Studio never arms.
- Teaching mode was exited on the owner's explicit instruction with one bare
  `0x151` MotionCtrl_2 frame (`ctrl_mode=CAN`, `move_mode=joint`, speed 10 %,
  no joint targets). The Studio/system gateway did not send it; it was an
  operator-side mode write.

## 2. Environment

| Item | Value |
|---|---|
| Host | AGX Orin, `can_follower1` follower, 1 Mbps |
| Gateway | `jcheng_vendor.piper_gateway_node`, source run, `127.0.0.1:8768`, `enable_motion:=true`, contract v0.5.0 `sha256:d2185f40…`, manually started; starts `DISARMED` |
| System | `main` `3d6f128` (includes `JOINT_STEP` support `67c405d`); the start-clamp fix `ab8e2f3` is deployed to the Orin snapshot and was pending merge at the time of the run |
| Studio | `main` `3919b62` (includes the duration-sized execute timeout `55a4999`), private backend on `127.0.0.1:8134`, `ARMPI_DEVICE=agilex.piper-x`, `ARMPI_MODE=hardware`, `ARMPI_HARDWARE_MOTION=0`, `ARMPI_SYSTEM_INTENT=1`, private state/session dirs |
| Token | read from the running gateway process environment; never printed or committed |
| Other writers | none; the capture service was not running |

## 3. What ran (UTC)

| Time | Action | Result |
|---|---|---|
| 11:3x | Gateway start refused | `PiPER ctrl_mode=0x02 is not standby/CAN`; a receive-only bus read confirmed `ctrl_mode=0x02`, `teach_status=0x02`, `arm_status=0x00` |
| 11:3x | Operator `0x151` CAN-mode frame (owner-approved) | read-back `ctrl_mode=0x01`, `arm_status=0x00`, pose unchanged |
| 11:4x | Corrective step: `joint3 → 0` rad, 3.0 s, arm at j3 +0.56° | `UNKNOWN`, `joint deviation 0.56 deg exceeds 0.5 deg`; the firmware clamped the out-of-envelope start while the executor interpolated from it; safety latched, firmware stayed normal (`ctrl_mode=0x01`, `arm_status=0x00`); arm settled to j2 0.00° / j3 +0.14° |
| 11:4x | System clamp fix (`ab8e2f3`) deployed; gateway restarted | `DISARMED`, no violations; arm at j2 0.00° / j3 0.00° (inside the envelope) |
| 11:5x | Gateway restarted, session `sess-25aed89e4005` authorized, arm → `ARMED_IDLE` | — |
| 11:5x | `POST /api/session/intent/joint`: `joint1`, target `0.0378 rad`, `duration_s=3.0`, `max_velocity_rad_s=0.35`, no lease in the request | validation approved; auto lease `lease-51da9d4f8285` (holder `jcheng-studio`) acquired and released |
| 11:5x | System result | `COMPLETED`, `OK`, `bus verified final target`, `bus_verified=true` |
| 11:5x | Final pose | j1 0.0360 rad (2.06°, target 0.0378 rad → 0.10° error); j2/j3 0; j4 2.97°, j5 −3.36°, j6 1.46° unchanged |
| 11:5x | `session.py disarm` | `DISARMED`, stop not latched; final pose inside the envelope |

Studio audit (private SQLite store, not committed): `intent_requested` with the
auto lease, then `intent_executed` carrying the COMPLETED result.

## 4. Claims

| Claim | Class | Reference |
|---|---|---|
| The M2b joint step runs on the real PiPER gateway with a Studio-requested lease: 3.0 s, 0.05 rad start-to-target, `COMPLETED` and bus-verified | L5 (real gateway) | this run, session `sess-25aed89e4005`, lease `lease-51da9d4f8285` |
| The executor's `JOINT_STEP` path resolves the measured start and target, holds untargeted joints and reuses the per-frame bus confirmation | L5 (real gateway) + L2 | this run; `jcheng-system` `tests/test_piper_executor.py` |
| A step start left just outside the profile is clamped before interpolation; without the clamp the firmware clamp tripped the 0.5° tolerance | L2 (mock) + observed on hardware | `test_step_clamps_an_out_of_envelope_start`; the failed corrective step above |
| The execute timeout covers the motion; a 3.0 s step completes without the 2 s cut-off seen on 2026-11-30 | L2 + L5 | `test_submit_intent_timeout_covers_the_command_duration`; this run |

## 5. Known gaps

- `GRIPPER` is still unsupported on the PiPER executor (motor 7 is never
  enabled); only joint steps were verified.
- The safety supervisor's start-state window (0.08 rad) caps one step even
  though the profile allows `max_step_rad: 0.35`.
- The gateway evidence JSONL is still 0 lines; the executor does not call
  `record_motion`. The terminal result came from the execute response and the
  Studio audit.
- One run only, on one joint; this is not a repeatability claim for other
  joints or larger steps.
- The M2b intent command still carries a stale minor/patch (`0.1.0`) with the
  v0.5.0 hash; the system contract check compares major + hash only, so the run
  passed, but the version tuple should be taken from the deployed contract.
- The physical e-stop is still not installed; the software stop is not an
  e-stop.
