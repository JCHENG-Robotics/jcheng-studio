# 2026-11-29 — real teach-episode export and replay through the Studio

> Evidence class: one supervised real teach segment through the Studio console
> router; the system executor reported `COMPLETED`. **Partially verified**; not
> a task success; the gripper was not replayed.

## What changed

- `tools/piper/export_episode.py` reads either the teleop `action` or the
  follower's `observation.state`, unnormalizes `RANGE_M100_100` values with the
  `lerobot_robot_piper.piper_follower` calibration, selects a frame window,
  time-scales it, and can prepend a slow transition from the measured start
  pose. The existing envelope/speed/duration gates remain.
- Plan `merch_ep50_return`: EP50 frames 311..335, 19.5x, 20 points, 24.0 s,
  ≤3 deg/s; `points_sha256=sha256:33690b73…`; source dataset
  `piper_20261129_085556` (51 episodes, 商品整理).
- `docs/PIPER_REPLAY.md` status and exporter options; `CHANGELOG` [Unreleased].

## Flow

1. The capture service finalized and converted the 51-episode dataset; it was
   stopped so the system gateway could own `can_follower1`.
2. The 8124 router was restarted with `ARMPI_GATEWAY_V1_URL/TOKEN/CONTRACT_HASH`
   and `ARMPI_PIPER_REPLAY=1`; `/api/piper/replay/status` reported
   `ready=true` with `capture_connected=false`.
3. The operator supplied lease `lease-67661e5101f7` / holder `owner`; the
   Studio preview called `/v1/motion/validate` (approved) and the execute used
   the preview token and `RUN merch_ep50_return 20wp 24.0s`.
4. The system executor reported `COMPLETED`, `bus verified final target`; the
   final measured error vs the plan was ≤0.14 deg; leader tx unchanged.

## Result

| Check | Value |
|---|---|
| Preview | approved, no violations |
| Outcome | `COMPLETED` |
| Duration | 23.998 s |
| Final error | ≤0.14 deg |
| Leader tx | 190 → 190 |
| Follower tx | 535732 → 537212 |
| Safety | `ARMED_IDLE` → `DISARMED`, no latch |

## Limits

- One segment on one arm; no gripper; no task success and no object motion.
- The plan starts with an 8.4 s reverse transition to the recorded window
  start; it is not the forward task from the episode start.
- No workspace/table/collision model; the stop is software, the platform has no
  e-stop or brake.
- The Studio never held a lease; the operator supplied it. The gateway's
  evidence JSONL/`evidence_id` is empty; the HTTP responses are the evidence.

## Files

- `plan.json`, `preview.json`, `execute.json`, `studio_status.json`,
  `studio_trajectories.json`, `export_dry_run.txt`, `backend-tests.txt`,
  `gate.txt`, `frontend-build.txt`, `SHA256SUMS`.
