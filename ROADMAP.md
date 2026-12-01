# jcheng-studio roadmap

> Status: **v0.10.0** (on `jcheng-interfaces` v0.5.0) as of 2026-11-30. The
> frozen console is ported; the read-only `/v1` REST/WS clients, the M2a session
> store, the M2b intent path, the M3 offline replay and the M5 teleop panel
> (status + opt-in system stop) are verified against local/mock endpoints. The
> 2026-11-27 authority-hardening pass default-disabled the legacy motion
> dispatch path and reduced the local lease to a UI concurrency lock; the Studio
> now has one intent path and one stop path. The 2026-11-28 device-first console
> adds a device picker, a device catalog and per-device workspaces. v0.10.0 adds
> the PiPER X capture (teach) surface, the replay relay, the device console
> router and a one-command capture-stack launcher. 2026-11-30 adds per-intent
> and per-replay short-lived system leases, an M2b execute timeout sized by the
> command duration, registered poses with a supervised arrival, one-click replay
> on the merged joints surface, the first real teach-episode export/replay, a
> physical stop measurement and the first real capture (teach) session with both
> cameras, episode editing, exclusion and a conversion; those supervised runs
> are partially verified, the quick stop is not a hold, and the physical e-stop
> is planned but not installed. Hardware acceptance is not implemented.

## Current state

| Item | State | Evidence |
|---|---|---|
| Admission manifest (`capability.yaml`) | Complete (2026-11-26) | `capability.yaml`; `tests/test_contract.py` |
| Contract adoption: interfaces v0.5.0 (`>=0.5,<0.6`, `sha256:d2185f40…`) | Complete (2026-11-30); deployed gateway still v0.3.0 | `capability.yaml`; `backend/app/adapters/gateway_v1.py`; `tests/test_contract.py`; `docs/PIPER_REPLAY.md` |
| Repository scaffold, gate and CI | Complete (2026-11-26) | `scripts/check_repo_gate.sh`; CI `studio-gate` |
| Console port (backend, UI, configs, tools) | Complete (2026-11-26) | `backend/tests/`; `frontend/`; [`docs/MIGRATION.md`](docs/MIGRATION.md) |
| Mock HTTP API and offline validation | Complete (2026-11-26) | 220 passed; `evidence/20261126_replay/` |
| Read-only `/v1` REST client (health, contract, state, safety) | Complete (2026-11-26) | [`backend/app/adapters/gateway_v1.py`](backend/app/adapters/gateway_v1.py); [`docs/GATEWAY_V1.md`](docs/GATEWAY_V1.md) |
| Read-only `/v1/ws/state` subscription (M1b) | Complete (2026-11-26) | [`backend/app/adapters/gateway_v1_stream.py`](backend/app/adapters/gateway_v1_stream.py); `evidence/20261126_gateway_ws/` |
| Diagnostics page wired to `/api/gateway/v1/status` and `/api/gateway/v1/stream` | Complete (2026-11-26) | `frontend/src/pages/Diagnostics.tsx` |
| M2a operator session store and authorization gate | Complete (2026-11-26) | [`backend/app/sessions/store.py`](backend/app/sessions/store.py); [`docs/SESSIONS.md`](docs/SESSIONS.md); `evidence/20261126_sessions/` |
| M2b console `/v1` joint/gripper intent | Complete (2026-11-26); per-intent lease and duration-sized timeout (2026-11-30) | [`backend/app/adapters/gateway_v1_intent.py`](backend/app/adapters/gateway_v1_intent.py); `backend/tests/test_gateway_v1_intent.py` (12); `evidence/20261126_intent/` |
| PiPER X replay per-call short-lived lease | Verified (mock + one real-gateway smoke, 2026-11-30) | `backend/tests/test_piper_replay.py` (13); `evidence/20261130_piper_auto_lease/` |
| M3 offline session replay and commanded/measured analysis | Complete (2026-11-26) | [`backend/app/analysis/session_replay.py`](backend/app/analysis/session_replay.py); `evidence/20261126_replay/` |
| M5 teleop panel: read-only status + opt-in system stop | Complete (mock/loopback, 2026-11-26) | [`docs/TELEOP_PANEL.md`](docs/TELEOP_PANEL.md); `backend/tests/test_teleop_panel.py`; `frontend/src/pages/Teleop.tsx` |
| Authority hardening: legacy motion default-disabled; System-only intent and stop; local lease reduced to a UI lock | Complete (2026-11-27) | `backend/tests/test_legacy_motion_disabled.py`; [`backend/app/legacy_motion.py`](backend/app/legacy_motion.py); [`docs/INTEGRATION.md`](docs/INTEGRATION.md#legacy-motion-deprecation) |
| Device-first console: device catalog, picker, per-device workspaces, PiPER X/AR5 admission scaffolds | Complete (admission/scaffold, 2026-11-28) | [`configs/devices/catalog.yaml`](configs/devices/catalog.yaml); `backend/tests/test_devices.py`; [`docs/DEVICE_WORKSPACES.md`](docs/DEVICE_WORKSPACES.md) |
| PiPER X capture (teach) surface | Partially verified (first real session, 2026-11-30) | [`backend/app/adapters/capture_web.py`](backend/app/adapters/capture_web.py); `backend/tests/test_capture_web.py`; [`docs/CAPTURE.md`](docs/CAPTURE.md); `evidence/20261130_piper_capture_session/` |
| One-command capture stack (`start_capture.sh`) | Partially verified (first real stack run, 2026-11-30; host-port fix) | [`tools/studio/start_capture.sh`](tools/studio/start_capture.sh); [`docs/CAPTURE.md`](docs/CAPTURE.md); `evidence/20261130_piper_capture_session/` |
| PiPER X replay relay (P3c) | Partially verified (first supervised replay, 2026-11-29) | [`backend/app/adapters/piper_replay.py`](backend/app/adapters/piper_replay.py); [`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md); `evidence/20261129_piper_replay/` |
| PiPER X registered poses and supervised arrival | Partially verified (one pose, 2026-11-30) | [`configs/devices/catalog.yaml`](configs/devices/catalog.yaml); [`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md); `evidence/20261130_piper_pose_arrival/` |
| Real teach-episode export and replay | Partially verified (one episode, 2026-11-29) | [`tools/piper/export_episode.py`](tools/piper/export_episode.py); `evidence/20261129_piper_teach_replay/` |
| PiPER X physical stop measurement | Partially verified (one run, 2026-11-30; not a hold or e-stop) | `evidence/20261130_piper_stop_measurement/` |
| Device console router and PiPER capture/replay writer guard | Complete, mock (2026-11-29) | [`configs/consoles.yaml`](configs/consoles.yaml); `backend/tests/test_console_router.py`; `evidence/20261129_console_router/` |
| Playwright browser E2E in CI | Planned | Ported specs; not run here |
| Hardware acceptance | Not started | — |

## Milestones

| Milestone | Scope | State | Exit criterion | Evidence |
|---|---|---|---|---|
| M0 | Repository scaffold and admission manifest | Complete (2026-11-26) | The document set, gate and CI `studio-gate` pass; the manifest claims no ROS runtime surface | `evidence/20261126_scaffold/` |
| M0.5 | Port the frozen console | Complete (2026-11-26) | Backend and frontend are present; mock tests, the production build and the no-hardware scan pass; no hardware session | `evidence/20261126_console_port/` |
| M1a | Read-only `/v1` REST client and diagnostics | Complete (2026-11-26) | The client implements health, contract, state and safety; a mock gateway proves Bearer enforcement, contract-mismatch rejection, stale/unreachable handling and the absence of mutation methods; no motion | `evidence/20261126_gateway_v1/` |
| M1b | `/v1` WebSocket subscription | Complete (2026-11-26) | One subscription validates `jcheng-ws.v1.json` envelopes, requires hello first, reconnects with bounded backoff and sends no intent; mock and real read-only gateways verified; no hardware | `evidence/20261126_gateway_ws/` |
| M2a | Operator session store and authorization gate | Complete (2026-11-26) | A session record is opened, degraded, closed and exported with a verified hash; authorization refusal, tamper detection, redaction and restart-close are proven against a mock `/v1` status; no hardware | `evidence/20261126_sessions/` |
| M2b | Console `/v1` joint/gripper intent | Complete (2026-11-26); one real joint step (2026-12-01) | One operator intent is validated and submitted through `/v1/motion/validate` and `/v1/motion/execute` with a **system lease** — operator-supplied, or requested and released by the Studio per intent since 2026-11-30; refusal and UNKNOWN outcomes are recorded and fail closed; one supervised 3.0 s joint step completed with bus verification on the real PiPER gateway; the gripper stays unsupported there | `evidence/20261201_piper_m2b_step/`; `backend/tests/test_gateway_v1_intent.py` |
| M3 | Trajectory inspection and experiment records | Complete (2026-11-26) | Recorded sessions replay offline; commanded and measured values stay separate; a joint delta is computed only when the session recorded the joint order; exports carry versions, contract hash and calibration identifiers and a verified analysis hash | `evidence/20261126_replay/` |
| M5 | Teleop panel (ecosystem M5) | Complete (mock/loopback, 2026-11-26) | A live teleop status is shown with explicit stale/degraded state; the opt-in stop calls the system `/v1/motion/stop` (no Studio lease, no motion); both URLs are loopback-only; no hardware | `docs/TELEOP_PANEL.md`; `backend/tests/test_teleop_panel.py` |
| 0.9 | PiPER X replay surface (P3c) | Partially verified (first supervised replay, 2026-11-29) | One `JOINT_TRAJECTORY` is previewed and executed through the system PiPER gateway with a short-lived system lease requested per call (an explicit operator-supplied lease still wins); an 8 s smoke completed with a bus-confirmed pose and a stop test aborted in flight; the physical stop is unverified and the post-stop pose left the firmware envelope (j2/j3) | `backend/tests/test_piper_replay.py`; `docs/PIPER_REPLAY.md`; `jcheng-system/e2e/reports/20261129_piper_replay/` |
| 0.10 | Device console router and PiPER capture surface | Complete, mock + first real capture session (2026-11-30) | `configs/consoles.yaml`, one logical backend per device, a single SPA, `/api/consoles` and a guarded `/api/active-device`; capture teach surface and writer guard; no device, lease or motion authority. `start_capture.sh` ran the real stack (host-port fix) | `backend/tests/test_console_router.py`, `test_capture_web.py`; `docs/DEVICE_WORKSPACES.md`, `docs/CAPTURE.md`; `evidence/20261130_piper_capture_session/` |
| 0.11 (unreleased) | PiPER X one-click replay, registered poses, teach-episode export, stop measurement, Studio-requested lease, M2b timeout sizing and capture session | Partially verified (supervised runs, 2026-11-29/30) | One **执行回放** click requests a short-lived system lease, runs validate then execute (the system-issued phrase is passed internally) and releases the lease; the lease path ran on the real Orin gateway with one supervised 8 s smoke (`COMPLETED`, bus verified); the M2b intent path also requests an arm/gripper lease per intent and releases it, and its execute timeout is `max(timeout_s, duration_s + 10 s)` after the fixed 2 s timeout aborted the first real 3.0 s step mid-motion; the replay panel lives on `/devices/agilex.piper-x/joints`; registered poses plan a measured-to-pose trajectory and refuse to command on their own; an exported EP50 segment replayed to `COMPLETED` and a registered-pose arrival ran to `COMPLETED` with a bus-confirmed final target; a supervised stop latched `STOP_LATCHED`, aborted the replay and measured the unbraked post-stop motion outside the envelope; the first real capture session connected both cameras, recorded/edited/excluded episodes and converted with the expected kept set. The stop is not a hold and the system-side `measured_positions`/gateway-evidence defects remain | `backend/tests/test_piper_replay.py`, `test_devices.py`, `test_gateway_v1_intent.py`; `docs/PIPER_REPLAY.md`, `docs/CAPTURE.md`; `evidence/20261129_piper_teach_replay/`, `evidence/20261130_piper_pose_arrival/`, `evidence/20261130_piper_stop_measurement/`, `evidence/20261130_piper_auto_lease/`, `evidence/20261130_piper_capture_session/` |
| M4 | Supervised hardware acceptance | Planned | Every motion session is separately authorized; the system layer applies the lease, limits and stop latch; L5 evidence is recorded alongside the system layer's own | — |

## Next

1. **M4 — supervised hardware acceptance.** Run a separately authorized
   session against the real system gateway: the Studio requests a short-lived
   lease (or uses one the operator supplies), the system layer applies
   limits/deadman/stop latch, and the Studio records L5 evidence alongside the
   system layer's own. Never from CI or unattended.
2. **Arm recovery after the aborted first step is complete (2026-12-01).**
   The system clamp fix plus a supervised corrective step brought the arm back
   inside the envelope (j2 0.00°, j3 0.00°), and the clean M2b step ended inside
   it. Before another move: a fresh per-session authorization, the system-side
   `record_motion` evidence fix deployed on the Orin gateway (its JSONL was
   still empty on the 2026-12-01 run), and the physical e-stop is still planned,
   not installed. The Studio commands no recovery move.
3. **PiPER X physical e-stop and real capture data.** The first
   supervised session is recorded in
   `jcheng-system/e2e/reports/20261129_piper_replay/`; the real teach-episode
   export/replay, the first registered-pose arrival, the physical stop
   measurement and the first real capture session are recorded in
   `evidence/20261129_piper_teach_replay/`,
   `evidence/20261130_piper_pose_arrival/`,
   `evidence/20261130_piper_stop_measurement/` and
   `evidence/20261130_piper_capture_session/`. The stop is now measured:
   `STOP_LATCHED` + `ABORTED`, the firmware goes to emergency_stop/standby, the
   unbraked arm moves outside the envelope, and one vendor resume frame clears
   the emergency stop with no other writer. The capture surface is real-machine
   verified with one surface-test episode, not training data. Next: a planned
   physical e-stop, a repeat/loaded stop run, the ABORTED
   `measured_positions`/empty-gateway-evidence defects (system-side), and a
   real 30–50 episode capture run for training. P3b offline decision replay
   remains a system-side tool. This repository gains no device access; only the
   HTTP client is used.
4. **Gateway disposition — decided 2026-11-26, hardened 2026-11-27.** The
   frozen DDS `ros2_gateway` is not ported into this repository;
   `jcheng-system`'s `/v1` gateway is the target. The legacy HTTP adapter and
   the legacy G7/G8 runners remain a transitional operator path only, are
   default-disabled and are not admitted by `capability.yaml`. The legacy
   motion endpoints now answer `410 Gone` unless
   `ARMPI_MODE=legacy` + `ARMPI_ENABLE_LEGACY_MOTION=1`, and their dispatch is
   hard-blocked in the service and adapter. That double-switch mode is
   operator-only and not system-authorized (the frozen gateway cannot validate
   a System lease); an empty lease is rejected with `400`, and it is not a
   safe or normal-operation path. The residual `legacy_motion.py` boundary is
   scheduled for removal and tracked by the formal boundary waiver
   `B4 studio legacy_motion.py` (expiry + removal owner). Task/takeover
   endpoints still needed by the console must be added to `jcheng-interfaces`
   and `jcheng-system` first.

## Out of scope

- Joining any DDS domain, using `rclpy` or the `ros2` CLI, or publishing vendor
  topics.
- Opening cameras, serial, CAN, GPIO or any robot device.
- Calling `ExecuteMotion`, publishing `/cmd_vel` or `/move_action`, or writing a
  servo or motor.
- Holding the system's control lease or replacing its safety policy.
- SSH to the robot, fetching tokens over SSH, or proxying arbitrary URLs.
- Storing session databases, exports, recordings, tokens or weights in git.
- Acting as an e-stop or a safety-rated device. The platform has no e-stop,
  brake, encoder or self-collision model; a software stop is not an e-stop.

## Dependencies

- `jcheng-interfaces` `>=0.5,<0.6`; contract hash
  `sha256:d2185f4036e1c246c51d916c98c601811b7b9f458abeb770a9f7dab36e972027`
  (v0.5.0).
- `jcheng-system` API `>=0.1,<0.2`; the gateway is the only robot-facing path
  and the system layer remains the only origin of motion.
- `jcheng-ops` owns the Studio watchdog and the restart policy on the laptop.
- The console was ported from the frozen `jcheng-manipulation` baseline
  (`a08b8b6`, 2026-11-26 working tree). The robot-side gateway, the runtime
  session database, the hardware evidence and the vendor-derived URDF were
  deliberately not copied; see [`docs/MIGRATION.md`](docs/MIGRATION.md).
- Real-robot work requires separate, explicit operator authorization per
  session and is never triggered by CI or unattended runs.
