# 2026-11-30 — PiPER X Studio-requested lease on the real gateway

> Status: **Verified (L5, one supervised run)**. The Studio replay surface
> requested its own short-lived system lease for `validate` and `execute`
> (no operator-typed lease id), ran one 8 s smoke replay on the follower arm,
> and released every lease it acquired. The system layer stayed the lease
> issuer/validator and applied the arm gate, limits, deadman and stop latch.
> The physical e-stop is still not installed; a software stop is not an e-stop.

## 1. Authorization

- Scope: the owner explicitly authorized arming and **one** 8 s smoke replay
  through the Studio on the real Orin gateway, with the workspace clear,
  the arm supported and the power cutoff reachable.
- Arm: operator CLI `tools/piper/session.py arm --operator jericho
  --confirm I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT`; the Studio never arms.
- The Studio called only `/v1/leases` (POST/DELETE) for its own calls; it did
  not call `/v1/safety/arm|reset` or `/v1/motion/stop`.

## 2. Environment

| Item | Value |
|---|---|
| Host | AGX Orin, `can_follower1` (follower) / `can_leader1`, 1 Mbps |
| Gateway | `jcheng_vendor.piper_gateway_node`, source run, `127.0.0.1:8768`, `enable_motion:=true`, contract v0.3.0 `sha256:8bc92d18a503…`, started manually; log at `~/piper-gateway-20261130.log` |
| Studio | PR #20, squash-merged to `main` as `80ecff2`; the tested tree is `edbb586` and `git diff edbb586 origin/main` is empty. Private backend on `127.0.0.1:8131`, `ARMPI_DEVICE=agilex.piper-x`, `ARMPI_MODE=hardware`, `ARMPI_HARDWARE_MOTION=0`, `ARMPI_PIPER_REPLAY=1`, private state/trajectory dirs |
| Tunnel | the existing `ssh -L 127.0.0.1:8768:127.0.0.1:8768` tunnel was already up; the run's own tunnel could not bind and exited (no change to the existing tunnel) |
| Capture service | not running; the gateway was the only `can_follower1` writer |
| Pre-session pose | j1 −6.60, j2 +0.00, j3 +0.00, j4 +26.69, j5 −0.66, j6 +1.69 deg; inside the firmware envelope; `DISARMED`, stop not latched |

## 3. What ran (UTC)

| Time | Action | Result |
|---|---|---|
| 10:35:16 | Direct client check: acquire → read state → release, twice | both released `True`; second acquire had no `LEASE_CONFLICT` |
| 10:35:28 | Studio smoke plan from the measured pose | `smoke-20261130T103528Z`, 5 points / 8.0 s, points `sha256:ac8f7cbf0bd8…`; j1 +2°, j5 +2°, j6 +2°, return at 8 s |
| 10:35:28 | `POST /api/piper/replay/validate` (no lease in body) while `DISARMED` | auto lease `lease-cc71deb65f98` acquired and released; system rejected `SYSTEM_DISARMED`; a second call reached the armed check (no leftover lease) |
| 10:36:21 | `session.py arm` | `ARMED_IDLE`, stop not latched |
| 10:36:26 | `POST /api/piper/replay/validate` (no lease) | approved; auto lease `lease-fe87a68023db` acquired for the preview, then released; preview token returned |
| 10:36:26–34 | `POST /api/piper/replay/execute` (no lease) | auto lease `lease-555226be842c` (deadman sized to the 8 s trajectory) acquired, validate approved, motion executed, lease released |
| 10:36:34 | System result | `COMPLETED`, `OK`, `bus verified final target`, `bus_verified=true` |
| 10:36:35 | Lease release | `PIPER_REPLAY_LEASE_RELEASE` / `released` in the Studio audit |
| 10:36:4x | Post-run client check | fresh acquire/release succeeded; safety `ARMED_IDLE`, stop not latched |
| 10:37:0x | `session.py disarm` | `DISARMED`; gateway stopped (port closed, no process) |

Final measured pose: j1 −6.52, j2 +0.00, j3 +0.00, j4 +26.69, j5 −0.62,
j6 +1.72 deg (≤0.08° from the start point, inside the envelope).

Studio audit events (private SQLite store, not committed): two
`PIPER_REPLAY_LEASE_RELEASE`/`released` for the rejected validate, one for the
approved preview, one for the executed motion, and `PIPER_REPLAY_EXECUTE` /
`completed` carrying the same result payload as above.

## 4. Claims

| Claim | Class | Reference |
|---|---|---|
| The Studio requests an `arm` lease itself (`POST /v1/leases`) for validate and execute when no lease pair is supplied, and releases it (`DELETE /v1/leases/{id}`) including after a rejection | L5 (real gateway) | this run, 10:35:28 and 10:36:26–35 |
| The execute lease's deadman outlives the blocking 8 s motion; the arbiter's post-motion check sees a live lease | L5 (real gateway) | `COMPLETED` / `bus verified final target` |
| A live operator lease is not preempted: the Studio uses priority 100 and surfaces `LEASE_CONFLICT` | L2 (mock gateway) | `backend/tests/test_piper_replay.py` |
| The system layer remains the only lease issuer/validator and still applies the arm gate | L5 (real gateway) | first validate rejected `SYSTEM_DISARMED` |

## 5. Known gaps

- The gateway evidence JSONL was 0 lines again; the executor still does not
  call `record_motion`. The terminal result came from the execute response and
  the Studio audit.
- The lease-conflict path was not exercised on the real gateway (no competing
  lease was held during this session); it stays L2.
- The physical e-stop is planned but not installed. The stop is a software
  latch and is not a hold or an e-stop.
- One run only; this is not a repeatability claim.
