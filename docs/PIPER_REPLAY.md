# PiPER X replay (P3c)

> Status: **Verified (L5, one supervised session, 2026-12-16)** for the v0.13
> schema-valid replay and in-flight stop acceptance; the historical 2026-11-29
> relay/mock records remain **Partially verified** as described below. The
> Studio relay, local trajectory store, preview token and mock-gateway tests
> are implemented.
>
> **2026-12-16 current behavior:** replay is **select → preflight → explicit
> execute**, not one click. The command validates against the published
> `jcheng-interfaces` v0.9.0 schema before any lease/dispatch. Since
> 2026-12-16 the builder emits real per-point finite-difference
> `velocities`/`accelerations` and omits the non-contract `holder` field (the
> DDS runtime node binds the holder from `lease_id`; the HTTP gateway's
> missing-holder binding is fixed in jcheng-system PR #168, merged as
> `9011a28`); any command that still fails the schema is refused with
> `REPLAY_CONTRACT_INVALID`. Capture absence (`NOT_CONFIGURED`) still blocks by
> default; only an explicit deployment sole-writer attestation may allow it.
> The 2026-12-16 supervised preflight first failed before motion with
> `NOT_LEASE_HOLDER` because the deployed HTTP gateway did not bind the missing
> holder
> ([failure evidence](../evidence/20261216_piper_replay_v013_acceptance/README.md));
> after PR #168 merged and the gateway was rebuilt on v0.9.0, the retry passed:
> an 8 s smoke replay completed `COMPLETED` / `bus_verified=true`, and an
> in-flight Studio system stop returned `STOP_LATCHED`, execute `ABORTED` /
> `SAFETY_STOP_LATCHED`, controlled measured-pose hold (sampled post-stop
> delta `0.0°`, software stop, not an e-stop) and reset to `DISARMED`
> ([acceptance evidence](../evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)).
> Scope: one follower arm, no gripper/payload, `UNKNOWN` recovery not
> triggered; LAN activation and stable release remain separate. The 2026-11-30
> one-click description below is **historical**.
>
> On 2026-11-30 the owner removed the historical operator-facing confirmation
> phrase and checklist: one **执行回放** click ran `validate` and then
> `execute`, and the replay panel merged into the joints surface (`/execute`
> redirects there).
> A physical e-stop is planned but not installed. A
> first supervised hardware replay through the Studio completed one 8 s smoke
> and aborted one in-flight replay on a system stop. On the same day the first
> **real teach-episode replay** completed through the same path: EP50 of the
> 51-episode 商品整理 dataset, a 20-point / 24.0 s segment at ≤3 deg/s, executed
> as `COMPLETED` (`bus verified final target`, ≤0.14 deg final error, leader tx
> unchanged). On 2026-11-30 the first supervised **registered-pose arrival**
> (视野垂直位) also completed: a two-point / 25.0 s plan, `COMPLETED`,
> bus-verified final target and ≤0.08 deg final error. On 2026-11-30 a
> supervised **physical stop measurement** ran an 8 s smoke and stopped it at
> +3.0 s: the system stop latched `STOP_LATCHED` (23 ms HTTP), the replay
> returned `ABORTED`, and the firmware went to `emergency_stop`/standby. The
> unbraked arm moved after the stop (max j2 −10.3°, j3 +6.6°, j4 +15.1° within
> the first 0.5 s; final j2 < 0, j3 > 0, outside the envelope). A stop is
> **not a hold and not a physical e-stop**; the physical e-stop is planned but
> not installed. The emergency stop was cleared afterwards with one vendor
> resume frame (no joint target); the arm is in standby and **must not receive
> a CAN move until it is physically repositioned inside the envelope**.
> On 2026-11-30 the Studio-requested short lease was verified against the real
> Orin gateway: one supervised 8 s smoke completed (`COMPLETED`, bus verified)
> with the Studio acquiring and releasing every lease itself, and a validate
> while `DISARMED` was rejected without leaving a lease behind. The arm had been
> repositioned inside the envelope before that session.
> Evidence: `jcheng-system/e2e/reports/20261129_piper_replay/` (smoke/stop),
> `jcheng-system/e2e/reports/20261129_piper_teach_replay/` plus
> `evidence/20261129_piper_teach_replay/` (real teach segment),
> `evidence/20261130_piper_pose_arrival/` (registered-pose arrival),
> `evidence/20261130_piper_stop_measurement/` (stop measurement) and
> `evidence/20261130_piper_auto_lease/` (Studio-requested lease, real gateway).

The PiPER X workspace exposes the replay panel on the joints surface at
`/devices/agilex.piper-x/joints` (merged 2026-11-30; the old `/execute` route
redirects there and keeps `?trajectory=`). It exposes a bounded
`JOINT_TRAJECTORY` preflight and execution through the system layer's single
motion entry (`POST /v1/motion/validate` + `POST /v1/motion/execute`). The Studio refuses any command that fails the pinned v0.9.0 schema. Since
2026-12-16 the real builder satisfies it (real derivatives, no holder); the
DDS runtime node binds the holder from the lease and the HTTP gateway binding
fix is in jcheng-system PR #168 (merged as `9011a28`). The Studio is an intent forwarder: it holds no lease authority,
never opens CAN or DDS, and never executes motion locally. Since 2026-11-30 it requests a **short-lived
arm lease per validate/execute call** from the system gateway when the operator
supplies none, and releases it immediately afterwards, so the surface is
usable without copying a lease id. The system still issues and validates the
lease, the deadman, the limits and the stop latch.

## 1a. Console router and the writer guard

The PiPER surface is a child of the console router (`configs/consoles.yaml`).
The PiPER console carries both the capture relay and the replay client; the
picker can switch consoles without restarting the backend. The replay status exposes `capture_state` and `ready`; `CONNECTED` and
`UNKNOWN` block, and `execute` refuses with `REPLAY_CAPTURE_CONNECTED` or
`REPLAY_CAPTURE_UNKNOWN`. `NOT_CONFIGURED` is not proof of a sole writer and
blocks by default with `REPLAY_CAPTURE_UNCONFIGURED`; only
`JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer` plus a written attestation
may allow it. The capture service and the system gateway are separate external
writers of the same CAN channel, so the operator must stop/disconnect capture
before a replay.

The router owns no device, lease or motion path. A console switch is refused
while the current console has a local UI lease, active motion or a latched
stop; a motion-capable switch needs explicit confirmation.

## 1. System side

The executor and gateway are `jcheng-system` main (PRs #48/#49/#51/#52/#53):

| Piece | Role |
|---|---|
| `jcheng_vendor.piper_executor.PiperTrajectoryExecutor` | `JOINT_TRAJECTORY` only, `profile` `moveit` or `fast`; enables joints 1-6, enters CAN/MOVE J at 10 %, interpolates at 20 Hz, reads feedback every tick, requires a 0.5 deg deviation, holds at the end; stop sends `0x150` and holds |
| `jcheng_vendor.piper_control.PiperControlBus` | SocketCAN write path with a hard CAN-ID allowlist (`0x150/0x151/0x155/0x156/0x157/0x471`); the gripper `0x159` is absent |
| `jcheng_vendor.piper_bridge.PiperCanBridge` | follower-only (`can_follower1`); the leader cannot reach a write path |
| `jcheng_vendor.piper_gateway_node` | `jcheng_piper_gateway`, loopback `127.0.0.1:8768`, token + `enable_motion:=true`, starts `DISARMED` |
| `deploy/piper-cell/piper-gateway.{service,run.sh}` | manual-start unit and run script; never enabled at boot |

The runtime profile is `configs/robots/piper_x/profile.yaml` (v2). Its limits
are the URDF values; the executor's per-tick deviation tolerance is 0.5 deg.
The gateway also exposes `/v1/leases`, `/v1/safety/arm|disarm|reset` and
`/v1/motion/stop`, so the operator can arm, take a lease and stop without the
Studio.

## 2. Studio side

| Piece | Role |
|---|---|
| `backend/app/adapters/piper_replay.py` | loopback HTTP client: contract/state/safety/health reads, the two motion intents, and the short-lived system lease (`POST /v1/leases`, `DELETE /v1/leases/{id}`) requested on the operator's behalf |
| `backend/app/application/piper_replay_ops.py` | local trajectory store, preview token (internal; binds the trajectory hash and holder to the execute call), auto-lease windows, audit events |
| `/devices/agilex.piper-x/joints` (replay panel) | operator surface: live state/safety, trajectory list, smoke generator, JSON import, one-click execute, stop |
| `POST /api/piper/replay/poses/{pose_id}/plan` | measured-to-registered-pose planner: reads the live `/v1/state`, writes a two-point joint-space trajectory (≤3 deg/s, ≥2 s) into the local store and returns its summary. It commands nothing; the operator presses execute and the Studio requests the lease. |

The joints surface (`/devices/agilex.piper-x/joints`) lists the catalog's
registered poses and offers an **到达** action per pose. It calls the planner
and opens the replay panel with `?trajectory=<id>` selected; it stays
disabled unless the backend is bound to the arm and `/v1` is ready with replay
enabled. A registered pose is a registration, not a safety envelope.

Trajectories are Studio-local JSON files under
`JCHENG_PIPER_TRAJECTORY_DIR` (default
`~/.local/state/jcheng-studio/piper-trajectories`), outside git. The operator
imports an exported teach episode or generates a measured-relative smoke plan;
the Studio validates the shape, joint order, increasing time and the **firmware
command envelope** before storing it.

## 3. Configuration

| Variable | Meaning | Default |
|---|---|---|
| `ARMPI_PIPER_REPLAY` | enable the replay surface; hardware mode only | unset |
| `ARMPI_GATEWAY_V1_URL` | PiPER gateway base URL; loopback (SSH tunnel) | unset |
| `ARMPI_GATEWAY_V1_TOKEN` | gateway bearer token (`JCHENG_PIPER_GATEWAY_TOKEN` on the Orin) | unset |
| `ARMPI_GATEWAY_V1_CONTRACT_HASH` | optional expected contract hash | Studio pin |
| `JCHENG_PIPER_REPLAY_TIMEOUT_S` | backend HTTP timeout | `90.0` |
| `JCHENG_PIPER_TRAJECTORY_DIR` | Studio-local trajectory store | `~/.local/state/jcheng-studio/piper-trajectories` |
| `JCHENG_PIPER_LEASE_HOLDER` | holder recorded on Studio-requested leases | `jcheng-studio` |
| `ARMPI_SYSTEM_STOP` | implied by `ARMPI_PIPER_REPLAY=1` | unset |

At the time of this evidence the deployed gateway was contract v0.3.0
(`sha256:8bc92d…`), matching the then-current Studio pin. The Studio pin is
now v0.9.0 (`sha256:e2688e93…`); migrate the gateway to v0.9.0 before using
the default handshake against it, or set `ARMPI_GATEWAY_V1_CONTRACT_HASH`
explicitly.

## 4. Operator flow

1. On the Orin, stop or disconnect the operator-side capture service: only one
   process may write `can_follower1`. Check the follower/leader tx counters.
2. Start the deployment gateway (manual start; never at boot):

   ```bash
   JCHENG_PIPER_GATEWAY_TOKEN=<token> \
       /usr/local/lib/jcheng-system/piper-gateway-run.sh
   # or the documented source-run form: python3 -m jcheng_vendor.piper_gateway_node
   ```

   It binds `127.0.0.1:8768` and starts `DISARMED`.
3. Start the SSH tunnel `-L 8768:127.0.0.1:8768` and the Studio with
   `ARMPI_DEVICE=agilex.piper-x`, `ARMPI_MODE=hardware`,
   `ARMPI_HARDWARE_MOTION=0`, `ARMPI_PIPER_REPLAY=1` and the gateway URL/token.
4. Arm with `tools/piper/session.py` (default URL 8768):

   ```bash
   python3 tools/piper/session.py arm --operator <name> \
       --confirm I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT
   ```

   No manual lease is needed for the Studio surface: on each validate and
   execute call the Studio requests a short-lived `arm` lease (holder
   `JCHENG_PIPER_LEASE_HOLDER`, default `jcheng-studio`) and releases it
   immediately. The validate lease is 10 s deadman / 30 s TTL; the execute
   lease sizes its deadman to the trajectory duration + 20 s (max 60 s) so the
   arbiter's post-motion check still sees a live lease. A live lease from
   `session.py lease` at priority 100 makes the Studio request fail with
   `LEASE_CONFLICT` instead of preempting it; release it first.
5. Generate a smoke trajectory from the live pose or import an exported
   episode, clear the cell, and press **预检**. Review the preflight summary
   (device, trajectory hash, contract/profile, duration, confirmation phrase),
   then acknowledge and press **执行回放**. The Studio calls the system
   `validate` first and only on approval submits `execute`; a rejected
   validation moves nothing. A command that fails the pinned schema is still refused with
   `REPLAY_CONTRACT_INVALID`; that is a fail-closed boundary, not a transient
   error. The physical power cutoff
   and the stop must already be in place before any click.
6. **系统停止** calls the existing `POST /v1/motion/stop` proxy (latches the
   system stop; no lease). On `UNKNOWN`, do not retry: inspect the arm, the
   gateway evidence and the bus, then reset/disarm explicitly.

## 5. Trajectory export

Run the exporter on the Orin with the lerobot python (it has pyarrow):

```bash
/opt/miniforge3/envs/lerobot/bin/python tools/piper/export_episode.py \
  --dataset ~/Areas/robotics-lab/piper_datasets/<dataset> \
  --episode 0 --arm left --out-dir ~/jcheng/piper_trajectories
```

It reads the `action` column, selects the six joints of one arm, converts
degrees to radians, checks every point against the firmware command envelope,
downsamples to at most 20 points, refuses a motion faster than 3 deg/s and
writes a JSON with provenance. Copy the JSON to the laptop and import it in
the replay page. The first point is the recorded start; the system requires the
measured pose within 0.09 rad of it and never pulls the arm to the start.

## 6. Safety boundary

- The Studio requests a short-lived `arm` lease (`POST /v1/leases`) for its own
  validate/execute calls and releases it (`DELETE /v1/leases/{id}`) in a
  `finally` block on success, on a rejection and on a terminal result. If the
  execute call fails in **transport** (timeout/unreachable) the lease is
  **held**, not released: releasing it while the system may still be executing
  makes the executor's per-frame gate abort the motion and take the
  no-feedback quick stop, which can leave the unbraked arm outside the
  envelope. The executor refreshes the deadman per frame, so the bounded
  trajectory can finish; the lease expires by TTL. An operator must record the
  recovery and use the explicit release endpoint
  (`POST /api/piper/replay/operations/{id}/release-lease`); there is no
  automatic release before the next execute. It never arms, resets or revokes a
  lease; `/v1/safety/arm` and `/v1/safety/reset` remain operator CLI actions. The preview token binds the
  trajectory hash and holder to the execute call; it is a UI guard, not an
  authority. The one-click flow calls validate and execute back to back and
  passes the system-issued confirmation phrase internally; the operator never
  types it. The system re-validates every command and owns the lease, limits,
  per-frame confirmation and stop latch.
- The system's runtime profile uses the URDF limits. The firmware command
  envelope is narrower on j5 (±70 deg vs ±89 deg) and the firmware clamps
  out-of-envelope targets (R38). The Studio store and exporter reject points
  outside the firmware envelope; the operator must not bypass that guard.
- The first authorized session is recorded in
  `jcheng-system/e2e/reports/20261129_piper_replay/`: smoke COMPLETED (bus
  verified), stop accepted (9 ms HTTP) and the replay ABORTED. The 2026-11-30
  stop measurement (`evidence/20261130_piper_stop_measurement/`) measured the
  post-stop motion: the quick stop leaves the firmware in
  emergency-stop/standby and the unbraked arm moves (j2 −10.3°, j3 +6.6°,
  j4 +15.1° within 0.5 s; final j2 < 0, j3 > 0). The next CAN move must wait
  for a physical reposition and an emergency-stop clear; one vendor resume
  frame (`0x150 emergency_stop=0x02`, no joint target) cleared it with no
  other writer. The executor's ABORTED result still reports zeros in
  `measured_positions` (use `/v1/state`).

## 7. Known gaps

- No gripper replay: the AGX gripper profile and force semantics are
  unverified; the executor never enables motor 7.
- No time scaling: a teach episode faster than 3 deg/s is refused by the
  exporter. Record a slower episode or extend the exporter explicitly.
- The Studio store is a local UI/operator convenience, not the system
  authority: the system re-validates every command and owns the lease, limits,
  per-frame confirmation and stop latch.
- The evidence schema records the terminal result and a stop event, not a
  per-tick log; the gateway evidence JSONL was empty in the first session
  because the executor never calls `record_motion`. The Studio audit events
  and the system report carry the outcome.
- The post-stop pose can leave the firmware envelope (no brake): the stop is
  measured, not a hold and not a physical e-stop. Support the arm and verify
  the pose before any reset or new replay; after a stop, a single vendor
  resume frame clears the firmware emergency stop when no other writer is
  running.
