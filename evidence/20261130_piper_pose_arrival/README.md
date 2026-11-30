# 2026-11-30 — first registered-pose arrival through the Studio

> Evidence class: one supervised real move of the PiPER X follower, commanded
> from the console's registered-pose table and executed through the system
> gateway. **Partially verified**: one pose, one run, no object, no stop test.

## What changed

- The device catalog gained named `poses` (起始位姿, 视野垂直位) and the joints
  surface renders them with a **到达** action.
- `POST /api/piper/replay/poses/{pose_id}/plan` reads the live `/v1/state`,
  stores a two-point measured-to-pose trajectory (≤3 deg/s, ≥2 s, firmware
  envelope checked) and the execute surface opens with it selected.
- The click itself commands nothing: preview, the operator's system lease and
  the confirmation phrase still gate the write.

## Flow

1. Operator authorization for this session; the capture service was not
   running (`piper_web` absent), so the gateway was the only `can_follower1`
   writer.
2. `session.py arm --operator jericho --confirm
   I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT` → `ARMED_IDLE`.
3. `session.py lease --holder jericho --ttl-ms 180000 --deadman-ms 60000` →
   `lease-1006a9a4e496`. The first lease (30 s deadman) was released without a
   command because its deadman window would have failed the execute check.
4. The Studio preview (`POST /api/piper/replay/validate`) approved the plan
   with the new lease and the operator typed the phrase; the execute went
   through `POST /api/piper/replay/execute`.
5. After the result the lease was released and the supervisor disarmed.

## Result

| Check | Value |
|---|---|
| Pose | 视野垂直位 (`view_vertical`) |
| Plan | `pose-view_vertical-20261130T080659`, 2 points, 25.0 s |
| Preview | approved, reason `OK`, no violations |
| Outcome | `COMPLETED`, `bus verified final target` |
| Intent | `intent-9ccc96e9dac5` |
| Start (measured) | `[0.047, 0.139, -0.086, 0.384, 0.019, 1.309]` rad |
| Target | `[2.686, 0.000, -20.000, 10.000, 0.000, 0.000]` deg |
| Final (measured) | `[0.047, 0.000, -0.348, 0.176, 0.000, 0.000]` rad |
| Final error | ≤0.08 deg on every joint |
| Safety | `ARMED_IDLE` → `DISARMED`, `stop_latched=false`, violations only the operator disarm note |

The arm was left holding the target in CAN mode (`DISARMED`). It has no brake:
a physical power cut lets it sag.

## Limits

- One pose on one arm; 起始位姿 was not executed in this session.
- No load, no grasp, no object, no task success.
- The gateway evidence JSONL (`~/jcheng-piper-gateway.jsonl`) is still empty
  (known `record_motion` defect); `studio_event.json` is the audit record.
- The stop remains a software quick stop, not a physical e-stop; this run did
  not test a stop.

## Files

- `plan.json` — the executed two-point trajectory (degrees in `joints_deg`
  elsewhere; this file is radians, the store format).
- `studio_event.json` — the PiPER console audit event (`PIPER_REPLAY_EXECUTE`).
- `SHA256SUMS` — checksums of the two files above.
