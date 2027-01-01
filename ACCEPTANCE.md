# Acceptance report — jcheng-studio

> Status: **pass** as of 2026-12-17 for the 1.0.0 evidence set (repository-level,
> offline/mock except the scoped 2026-12-16 L5 session).
> Product version is 1.0.1 (unreleased candidate, 2027-01-01): scanner dependency
> security pins only, no new acceptance claim or reviewer sign-off. ST-15, ST-16 and ST-22 are closed
> (`FIXED_VERIFIED`) within the scope recorded in the findings ledger: ST-15 on
> the Studio side while the upstream capture service still exposes list indices
> only and no quality/export manifest; ST-16 by a test-verified refactor; ST-22
> by the automated axe-core WCAG A/AA audit and layout checks (no manual
> screen-reader pass or VPAT). The release SBOM, lock snapshot and SHA-256
> checksums are verified. The supervised replay acceptance passed at L5 on
> 2026-12-16 (one follower arm, one supervised session); the 2026-12-16
> hardware claim remains scoped and the 0.12.0 LAN/review/navigation additions
> are offline/mock verified only.
> The historical 2026-12-11 pass covered the v0.11.0 evidence set (listed
> below); the 1.0.0 additions are recorded under `1.0.0 (2026-12-17)`.
> The 2026-12-11 pass covered: console port + M1a REST +
> M1b WebSocket + M2a sessions + M2b intent + M3 replay + M5 teleop panel +
> device-first console + PiPER capture surface + PiPER replay relay + device
> console router), with the additive 2026-11-30 PiPER X registered-pose,
> one-click replay, per-intent/per-replay short-lived lease, M2b timeout sizing,
> teach-episode replay and physical stop measurement records, the
> 2026-12-01 M2b real joint-step record, the 2026-12-01 M4 supervised
> hardware-acceptance record, and the 2026-12-03 T12-A simulation-only path,
> T12-B legacy-motion retirement, PiPER overview consolidation and
> camera-preview removal (all offline/mock).
> Operator: JerichoCheng. Reviewer: JerichoSwaine (non-author, 2026-12-17;
> sign-off recorded as a declaration, not independently verifiable in git).
> Scope: the ported backend and UI, the read-only `/v1` REST and WebSocket
> clients, the M2a session store, the M2b intent path (per-intent short-lived
> lease and duration-sized execute timeout), the M3 offline replay,
> the M5 teleop panel, the device catalog/workspaces for ArmPi Ultra, PiPER X
> and AR5, the PiPER capture/replay relay, the console router and its guarded
> switch, the offline/mock test surface and the static boundary. The supervised
> PiPER runs of 2026-11-29/30 are **Partially verified** and recorded in
> `jcheng-system/e2e/reports/20261129_piper_replay/`,
> `evidence/20261129_piper_teach_replay/`,
> `evidence/20261130_piper_pose_arrival/`,
> `evidence/20261130_piper_stop_measurement/`,
> `evidence/20261130_piper_auto_lease/`,
> `evidence/20261201_piper_m2b_step/` and `evidence/20261201_piper_m4/`; no
> device was opened by this repository and no DDS domain was joined.
> The report is additive: the v0.1.0 scaffold acceptance remains in
> `evidence/20261126_scaffold/`; the device-first record is in
> `evidence/20261128_device_workspaces/`; the replay relay is in
> `evidence/20261129_piper_replay/`; the console router is in
> `evidence/20261129_console_router/`; the teach-episode replay is in
> `evidence/20261129_piper_teach_replay/`; the registered-pose arrival is in
> `evidence/20261130_piper_pose_arrival/`.

## Offline PiPER X diagnostics (2026-12-08)

The [Studio viewer](https://github.com/JCHENG-Robotics/jcheng-studio/pull/54) reports a successful production build, the frontend unit tests, the backend test suite and 16 mock browser tests. The viewer displays recorded evidence and adds no hardware or calibration acceptance.

## Verification re-run (2026-12-11)

Three commits landed after the 2026-12-10 sync: data capture/review workbenches
(#59), the local PiPER X + DexHand021 S workstation (#60), and unified styling
with the data-collection inventory and PiPER teaching pages retired (#57). All
are offline/mock only; no hardware, capture session, real gateway or
workstation service was opened.

Locally re-run on 2026-12-11: repository gate OK; the root contract/no-hardware tests; 383
backend tests; the frontend unit tests; production build succeeded (index
566.97 kB / 169.03 kB gzip; the >500 kB chunk warning remains); consistency,
build-secret and gate-logic checks OK. The mock browser E2E suite ran in this
environment: **16/16 passed** (Chromium available this round, unlike the
2026-12-10 inconclusive run). Replay execution remains refused
(`REPLAY_CONTRACT_INVALID`, ST-23). No calibration or motion claim changes.

## Verification re-run (2026-12-17, 1.0.0)

The 1.0.0 release candidate adds ST-15/ST-16/ST-22 Studio-side closure, the
automated accessibility/layout audit, the CycloneDX SBOM/lock snapshot/checksums,
the approved MIT license and notices, and the Reviewer sign-off (recorded as a
declaration). Locally re-run on 2026-12-17 against this tree (offline/mock
only): repository gate OK (**19 root tests**); backend suite **498 passed,
2 skipped**; frontend unit tests **35 passed**; accessibility audit **19
passed**; full mock E2E **47/47 passed** plus pose/task **4/4 passed**; release
artifact check OK (196 components); production build succeeded (index 430.75 kB
/ 136.26 kB gzip). No new hardware session was run for 1.0.0; the 2026-12-16 L5
supervised replay acceptance below remains the latest hardware evidence and is
scoped to one follower arm.

## Verification re-run (2026-12-16)

Fifteen commits landed after the 2026-12-11 sync (#62): 0.12.0 release
candidate (#78), LAN capture intake/shared review/release validation (#74),
PiPER capture evidence in snapshots (#72), navigation/entry unification
(#67, #75, #76), the real PiPER X + DexHand021 S bench workstation and its
scope/re-arm updates (#69, #70, #71), review remediation (#77), 0.13.0
candidate updates (#79), the failed replay preflight and ST-23 correction
(#80), the passed supervised replay acceptance retry (#81), and the 0.13.0
release (#82).

Locally re-run on 2026-12-16 against this tree (offline/mock only):
repository gate OK (17 root tests); backend suite **497 passed, 2 skipped**;
frontend unit tests **35 passed**; production build succeeded (index
430.38 kB / 136.13 kB gzip); gate-logic, build-secret and consistency checks
OK; mock browser E2E **28/28 passed** plus the pose/task suite **4/4 passed**;
offline workstation tests **37 passed**. The only new hardware claim is the
separately authorized supervised replay acceptance recorded under `0.13.0`
below; no other hardware, capture session, real gateway or production
deployment is claimed.

## 0.12.0 (2026-12-16)

Offline/mock release-candidate increments; no physical motion, new recording
or ecosystem deployment is claimed.

- **#74 capture intake, shared review and release validation:** unified LAN
  accounts, capture-batch registry, receipt-based intake, pinned shared-source
  scanner registration, review progress/delivery tracking, training-
  eligibility audit and reproducible/reversible LAN release activation. The
  lab endpoint verification remains the 2026-12-13 record; it issued no
  physical motion, new recording, conversion or review writes.
- **#72 PiPER capture evidence in snapshots:** Studio review snapshots keep
  PiPER capture metadata, structured joint mappings and evidence digests.
  [Studio #72](https://github.com/JCHENG-Robotics/jcheng-studio/pull/72) checked
  the offline 000003 index and two simulated Thor snapshot shapes. Diagnostic
  snapshots retained their pending status for training.
- **#71 DexHand feedback re-arm:** the workstation service re-sends the two
  documented non-motion configuration frames when no `0x281` feedback arrives
  for 3 s (at most once every 5 s, never while moving). The bench behavior it
  addresses is scoped to the PR #69/#70 bench record. [Studio #71](https://github.com/JCHENG-Robotics/jcheng-studio/pull/71)
  records manual feedback restoration on the affected bench as a declared
  operator observation (no bench evidence bundle is committed here);
  automatic recovery was verified offline.
- **#67, #75, #76 navigation and entry unification:** legacy Studio entry
  points route through one signed-in workspace with stable task links and
  consistent navigation spacing/typography.
- **#77 review remediation:** replay/auth/router/LAN/workstation/UI defects
  fixed; replay command aligned with the published v0.9.0 `MotionCommand`
  schema (real finite-difference derivatives, no non-contract `holder`);
  backend route and frontend type/CSS modules split; site tables externalized
  and CI gates/docs synced.
- **#78:** 0.12.0 release candidate prepared.

## 2026-12-16 review remediation

Offline review-driven fixes: replay command aligned to the published v0.9.0 schema
(real derivatives, no holder), replay/auth/router/LAN/workstation/UI defects fixed,
docs/pins/CI gates synced. Replay remains mock-verified only; hardware acceptance
is separate. Details in CHANGELOG and the ST-23 decision record.

## PiPER X and DexHand bench evidence (2026-12-14)

[Studio #69](https://github.com/JCHENG-Robotics/jcheng-studio/pull/69) added a separate local PiPER X and DexHand021 S bench workstation. The PR records arm and hand motion on the tested bench on 2026-12-14. The service requires separate deployment. Integration with the ecosystem motion-authority policy remains under review. Production deployment and other firmware remain unverified.

The PR records 28 passing offline workstation tests, 17 passing frontend tests and successful frontend builds. The dated physical record covers the tested arm and hand, detection of the near-limit stall and repeated actions in the same session. The result remains scoped to that bench. An ecosystem release has not been authorized.

## Studio LAN workbench (2026-12-13)

[Studio #65](https://github.com/JCHENG-Robotics/jcheng-studio/pull/65) and [#66](https://github.com/JCHENG-Robotics/jcheng-studio/pull/66) brought the [browser-based LAN workbench](https://github.com/JCHENG-Robotics/jcheng-studio/blob/f463704578485779e91a0fb7b041d8070e1ab3ac/docs/LAN_WORKBENCH.md) into main, with shared device, capture and review navigation and a Thor review bridge. The Studio gateway retains device authority. [#64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) retired desktop package entry points on the historical packaging branch.

The [lab verification in #66](https://github.com/JCHENG-Robotics/jcheng-studio/pull/66) covers the device directory, four read-only capture-status endpoints, the 5090 catalog, the Thor batch and existing previews, and the shared review landing page. The run issued no physical motion, new recording, conversion, or review writes. Physical replay and ecosystem deployment remain unverified.

## Ubuntu desktop package branch (2026-12-12)

[Studio #63](https://github.com/JCHENG-Robotics/jcheng-studio/pull/63) merged to `codex/studio-unified-current` on 2026-12-12. The pinned December 12 commit contained an [Ubuntu 24.04 desktop launcher, loopback user service, and `jcheng` .deb builder](https://github.com/JCHENG-Robotics/jcheng-studio/tree/cb38bf2626f8f794fcf68151e183f8e410b9ab80/desktop). The package was unpublished. [Studio #64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) removed the packaging entry points on 2026-12-13.

The branch PR records a successful production frontend build, 14 frontend tests, 22 targeted backend tests, desktop-entry validation, and responses from the installed local service for the device catalog, review API, and three capture-status endpoints. The scope is desktop packaging and endpoint availability. Real capture, physical replay, and ecosystem deployment remain unverified.

## 2026-12-11 addendum — data workbenches and local workstation

- **AGX and DexHand S-T workspaces (#61)**: AGX NRP/operator/workbench
  adapters, a DexHand mock plant, a dataset-quality preview and a selectable
  capture host; offline/mock verified only, with no AGX unit, DexHand or real
  gateway exercised.
- **Data capture and review workbenches (#59)**: `/data-review`,
  `/data-review/ckw` and `/capture-workbench`; selectable capture targets;
  bundled ecosystem catalog; short clip playback; a separate SQLite review
  store with optimistic revision checks. Limit: the capture side is
  mock/offline verified; the commit's local AGX/RealSense capture work has no
  evidence bundle in this repository, so no real capture is accepted here.
- **PiPER X + DexHand021 S workstation (#60)**: `local_workstation` binding and
  a fixed-allowlist loopback bridge with same-origin command checks and a 4 KiB
  body bound. Limit: no workstation service, arm or DexHand was exercised; all
  hardware interaction through it stays unverified.
- **Styling and retirement (#57)**: build verified; old links redirect and the
  legacy `teach` function is filtered.

## Verification re-run (2026-12-10)

No commit after the 2026-12-09 docs sync. Locally re-run on 2026-12-10:
repository gate OK; the root contract/no-hardware tests; the backend test suite; 14 frontend unit
tests; production build succeeded (JS 562.72 kB / 166.36 kB gzip);
consistency, build-secret and gate-logic checks OK. The 16-spec mock browser
E2E suite is **Inconclusive** in this environment: Playwright's Chromium is
absent and the download failed, so 13 specs aborted at browser launch and 3
passed. It is therefore not counted as a pass here and the 2026-12-08 "16 mock
browser tests" line should be read as that PR's remote-CI result, not as a
2026-12-10 local result. Replay execution remains refused
(`REPLAY_CONTRACT_INVALID`, ST-23). No hardware, device or gateway was opened,
and no calibration or motion claim changes.

## Main branch (2026-12-07)

Main now pins `jcheng-interfaces` v0.9.0 (`sha256:e2688e93…`) in [capability.yaml](capability.yaml) ([#48](https://github.com/JCHENG-Robotics/jcheng-studio/pull/48), 2026-12-07). The repository CI passed on the updated main commit. The dated evidence below retains its original contract version and scope. The read-only `/data-collection` page and `GET /api/data-collection` expose the learning-side inventory ([#47](https://github.com/JCHENG-Robotics/jcheng-studio/pull/47)). The merged change records 15 backend tests passing and a successful frontend build.

## 0.10.0 addendum (2026-11-29)

- **Console router**: `configs/consoles.yaml` + `backend/app/console_config.py`
  + `backend/app/router.py`. One SPA, one active logical console per device;
  each console is a separate `RobotService`/adapter/DB/safety gate. The router
  proxies `/api`, WebSockets and MJPEG to the active console and exposes
  `/api/consoles` and `POST /api/active-device`.
- **Guarded switching**: refused while the current console has an active local
  UI lease, an active system motion or a latched stop; a motion-capable or
  capture console needs explicit confirmation. Switching changes the console,
  not a process or a device binding.
- **PiPER writer guard**: the replay status exposes `capture_connected`,
  `ready=false` while the capture service is connected, and `execute` refuses
  with `REPLAY_CAPTURE_CONNECTED`. Capture and the system gateway are not
  allowed to write the same CAN channel at once.
- **Tests**: `backend/tests/test_console_router.py` covers forwarded
  catalog/devices, switching, unknown consoles, confirmation, a busy UI lease,
  the WebSocket proxy and console-config rejection; the PiPER replay test
  covers the capture writer guard. The frontend build passes.
- **Limit**: the router is mock-verified. No hardware switch, no process-level
  isolation and no teach-episode replay are claimed.

## 0.10.0 addendum — PiPER capture (2026-11-29)

- **Capture surface**: `backend/app/adapters/capture_web.py` is a loopback-only
  client for the operator-side capture service (`piper_web.py`) with a shared
  token. The `/devices/agilex.piper-x/teach` page relays two MJPEG previews,
  starts/stops episodes, edits task/note fields, excludes an episode from
  export and triggers the training-dataset conversion. Studio opens no camera,
  CAN bus or DDS domain.
- **Writer guard**: the capture service and the system gateway never write
  `can_follower1` at once; replay refuses with `REPLAY_CAPTURE_CONNECTED`
  while capture is connected.
- **One-command stack**: `tools/studio/start_capture.sh` starts the operator
  service on the Orin in tmux, opens the loopback SSH tunnel with a 0600 token
  file and starts a capture-wired Studio. It refuses ports owned by another
  service and reuses only a capture-configured Studio. The first real stack run
  (2026-11-30) found and fixed the `ORIN_HOST` form: the default now excludes
  the port and `ORIN_SSH_PORT` (default 22) is passed as `ssh -p`.
- **First real capture session (2026-11-30)**: one operator-authorized session
  connected the follower and both cameras, recorded a 63.6 s episode (1854
  frames, 29.95 Hz) and a 2 s exclusion-test episode, edited the note, marked
  the test episode excluded, and converted to
  `training/piper_20261130_172350_train_20261130_173109`. The manifest kept
  episode 0 and dropped episode 1. It is a surface validation, not training
  data. Evidence: `evidence/20261130_piper_capture_session/`.
- **Limit**: one session and one real (surface-test) episode; the wrist-camera
  power-cycle failure mode was not exercised, and the raw dataset/conversion
  output stays outside this repository.

## PiPER X supervised replay v2 addendum — 2026-11-30 (unreleased)

- **One-click execute (owner decision)**: the replay panel merged into
  `/devices/agilex.piper-x/joints`; the old `/execute` route redirects there
  and keeps `?trajectory=`. One **执行回放** click calls the system `validate`
  and, only on approval, immediately submits `execute`. The backend still
  returns and checks the system-issued confirmation phrase; the UI passes it
  internally and the operator no longer types it. The preview token binds the
  trajectory hash (and the holder for an explicit lease), and the system layer
  still enforces the lease, deadman, limits, start pose and stop latch. The physical e-stop is
  planned, not installed: the stop button and the power cutoff must be in place
  before the click.
- **Registered poses**: the catalog carries typed `poses` (id, label,
  joints_deg, source, `verified`, note) for PiPER X — 起始位姿 and 视野垂直位.
  Each pose has an **到达** action; `POST /api/piper/replay/poses/{id}/plan`
  reads the live measured `/v1/state`, stores a two-point trajectory
  (≤3 deg/s, ≥2 s, firmware envelope checked) and opens the panel with it
  selected. Planning commands nothing; the page never moves the arm.
- **Teach-episode export**: `tools/piper/export_episode.py` reads the
  follower's `observation.state`, unnormalizes the capture stack's `m100_100`
  values with the plugin calibration, selects a frame window, time-scales it
  and prepends a slow transition from the measured start pose. The first EP50
  商品整理 segment (20 points / 24.0 s at ≤3 deg/s) replayed through the router:
  `COMPLETED`, bus verified, ≤0.14 deg final error, leader tx unchanged.
  Evidence: `evidence/20261129_piper_teach_replay/` and
  `jcheng-system/e2e/reports/20261129_piper_teach_replay/`.
- **Registered-pose arrival**: the first supervised arrival (视野垂直位) ran
  through the Studio on 2026-11-30: 2 points / 25.0 s, `COMPLETED`,
  bus-verified final target, ≤0.08 deg final error, the lease was released and
  the supervisor disarmed. Evidence: `evidence/20261130_piper_pose_arrival/`.
- **Physical stop measurement**: the 2026-11-30 supervised run stopped an 8 s
  smoke replay at +3.0 s. The Studio stop proxy latched `STOP_LATCHED`
  (23 ms HTTP), the in-flight replay returned `ABORTED` /
  `SAFETY_STOP_LATCHED`, and the firmware went to `emergency_stop`/standby.
  The unbraked arm moved after the stop (max j2 −10.3°, j3 +6.6°, j4 +15.1°
  within 0.5 s; final j2 < 0, j3 > 0, outside the envelope). One vendor resume
  frame (`0x150 emergency_stop=0x02`, no joint target) cleared the emergency
  stop with no other writer; the arm is in standby outside the envelope.
  Evidence: `evidence/20261130_piper_stop_measurement/`.
- **Limit**: one episode, one pose and one stop run on one arm; no object,
  grasp or task success; the physical e-stop is planned but not installed; the
  system-side ABORTED `measured_positions` and empty gateway-evidence
  (`record_motion`) defects remain open.

## Device-layer addendum — 2026-12-02

- **Verification alignment**: the PiPER X catalog, README and device pages
  state the measured zero, small-range tracking and close travel with their
  evidence dates, instead of "no local hardware / all limits unmeasured". Joint
  extremes and full gripper travel/force remain unmeasured; `joint_limits`
  stays `verified=false`, `platform_status` stays `experimental`, and
  AR5/Playwright/legacy stay Unverified. The 2026-11-26 migration table is
  marked as a port snapshot.
- **Latched stop is read-only**: a healthy, authenticated, contract-matching
  gateway with a latched stop is `read_only` with the stop reason rather than
  degrading the binding/capability/function surfaces; a probe is safety-blocked
  only when authenticated, contract-matched and fresh.
- **Fail-closed switching**: an unknown device state fails closed, concurrent
  switches are serialized, and the switch identity/status/WebSocket gaps are
  closed.
- **Limit**: all three are offline/mock; no hardware, CAN or DDS access.

## Legacy-motion retirement and overview addendum — 2026-12-03

- **T12-A simulation-only path**: Mock execute/profile/stop/chassis run with
  `simulated: true` and never reach `HardwareAdapter`/`GatewayClient`. A mock
  task and pose run without the legacy switch. Evidence:
  `backend/tests/test_simulation_decoupling.py`; `backend/tests/test_task.py`.
- **T12-B legacy retirement**: `POST /api/motion/execute`, `/stop` and
  `/api/chassis/pulse` always return 410 `LEGACY_MOTION_DISABLED`; the
  `ARMPI_MODE=legacy` + `ARMPI_ENABLE_LEGACY_MOTION=1` double switch is ignored;
  `HardwareAdapter` legacy dispatch/profile/chassis are removed and
  `legacy_motion.py` is replaced by `legacy_error.py`. Internal Mock remains
  simulation-only. 18 legacy tests are replaced by retirement/invariant
  coverage; backend 279 passed, frontend build and repository gate OK. No
  hardware, CAN or DDS validation; external operator migration state is
  unknown. Evidence: `docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md` /
  `.json`; `backend/tests/test_legacy_motion_disabled.py`.
- **PiPER overview and camera preview**: the overview page carries the two
  camera feeds and the full profile moves after diagnostics. An independent
  camera-preview relay was added and removed again the same day; the Studio does
  not open or preview the PiPER cameras. Frontend only, no device access.
- **Limit**: all 2026-12-03 changes are offline/mock; Playwright, AR5 and the
  legacy gateway integration remain Unverified.

## 1. Gates

| Gate | Command | Level | Result | Evidence |
|---|---|---|---|---|
| Repository gate | `bash scripts/check_repo_gate.sh` | L0 | pass | `evidence/20261127_capabilities/gate.txt` |
| Unit tests (manifest, document set, no-hardware scan) | `python3 -m pytest -q tests` | L1 | pass (13 tests) | `tests/` |
| Backend suite | `backend/.venv/bin/python -m pytest backend/tests` | L1 | pass (497 passed / 2 skipped, local run 2026-12-16; 383 tests on 2026-12-11) | `backend/tests/` |
| T12-A/T12-B retirement | `pytest backend/tests/test_simulation_decoupling.py backend/tests/test_legacy_motion_disabled.py` | L1–L2 | pass, mock — 410 `LEGACY_MOTION_DISABLED`, no hardware transport, Mock invariants | `docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.json` |
| Frontend production build | `npm run build` in `frontend/` | L0 | pass | `evidence/20261127_capabilities/frontend-build.txt` |
| Mock HTTP API | covered by the backend suite | L2 | pass (mock only) | `backend/tests/` |
| Mock `/v1` REST gateway | `backend/tests/test_gateway_v1.py` | L2 | pass (10 tests) | `evidence/20261126_gateway_v1/` |
| Mock `/v1/ws/state` stream | `backend/tests/test_gateway_v1_stream.py` | L2 | pass (8 tests) | `evidence/20261126_gateway_ws/` |
| Real `jcheng-system` read-only gateway WS | loopback integration probe | L2 | pass (hello → state → safety) | `evidence/20261126_gateway_ws/integration.txt` |
| M2a session lifecycle, authorization gate, seal/export | `backend/tests/test_sessions.py` | L2 | pass (7 tests) | `evidence/20261126_sessions/` |
| M2b joint intent validate + execute; one real PiPER joint step (3.0 s, 0.05 rad, COMPLETED + bus verified) | `backend/tests/test_gateway_v1_intent.py`; real Orin gateway | L2 + L5 (2026-12-01) | pass (12 tests; per-intent short-lived lease and duration-sized timeout; one supervised step) | `evidence/20261201_piper_m2b_step/`; `backend/tests/test_gateway_v1_intent.py` |
| Device verification presentation | `backend/tests/test_devices.py`; `frontend` build | L2 | pass (2026-12-02) — measured zero/tracking/close travel shown, limits and platform status stay unverified/experimental | `configs/devices/catalog.yaml`; `docs/DEVICE_WORKSPACES.md` |
| Latched-stop read-only presentation | `backend/tests/test_devices.py`; `test_gateway_v1_intent.py` | L2 | pass (2026-12-02) — healthy authenticated gateway with a latched stop stays `read_only`, intent blocked with the reason | `backend/tests/` |
| Device-switch fail-closed and serialization | `backend/tests/test_console_router.py`; `test_devices.py` | L2 | pass (2026-12-02) — unknown state fails closed, concurrent switches serialized | `backend/tests/` |
| M3 offline replay and hashed analysis export | `backend/tests/test_session_replay.py` | L2 | pass (4 tests) | `evidence/20261126_replay/` |
| M5 teleop panel status + system stop proxy | `backend/tests/test_teleop_panel.py` | L2 | pass (10 tests; mock gateway run) | `evidence/20261126_teleop_panel/` |
| Capability registry (19 fixed rows) | `backend/tests/test_capabilities.py` | L2 | pass (6 tests; hardware read-only + demo probes) | `evidence/20261127_capabilities/` |
| Offline demo mode (`--demo`) | `backend/tests/test_capabilities.py` | L1 | pass; demo requires mock and never executes motion | `evidence/20261127_capabilities/demo-capabilities.json` |
| Legacy authority hardening | `backend/tests/test_legacy_motion_disabled.py` | L1/L2 | pass (13 tests; mock/loopback only) | `backend/tests/test_legacy_motion_disabled.py` |
| Device catalog, picker and workspaces | `backend/tests/test_devices.py`; `npm run build` | L0/L1 | pass (8 tests; mock/offline only; no hardware) | `evidence/20261128_device_workspaces/` |
| Device console router: consoles, guarded switch, proxy, busy/confirm | `backend/tests/test_console_router.py` | L1/L2 | pass (mock only) | `evidence/20261129_console_router/` |
| PiPER capture-vs-replay writer guard | `backend/tests/test_piper_replay.py` | L1 | pass (mock) | `evidence/20261129_console_router/backend-tests.txt` |
| PiPER capture surface (status, episodes, edits, exclusion, conversion trigger, MJPEG relay) | `backend/tests/test_capture_web.py`; first real session | L1/L2/L5 | pass (mock + one real session, 2026-11-30) | `backend/tests/test_capture_web.py`; `docs/CAPTURE.md`; `evidence/20261130_piper_capture_session/` |
| PiPER X registered poses and pose planner | `backend/tests/test_devices.py`; `backend/tests/test_piper_replay.py` | L1 | pass (mock; measured-to-pose two-point plan with rate and envelope checks) | `evidence/20261130_piper_pose_arrival/` |
| One-command capture stack (`start_capture.sh`) | real stack run | L0/L5 | pass (first real run, 2026-11-30; `ORIN_HOST`/`ORIN_SSH_PORT` fixed) | `docs/CAPTURE.md`; `evidence/20261130_piper_capture_session/` |
| Data capture and review workbenches (#59) | `backend/tests/`; `frontend/src/features/dataset-qc/`; build | L1/L2 | pass (mock/offline, 2026-12-11): routes, capture targets, review store and build | `docs/DATASET-QC-PREVIEW.md`; `backend/app/api/ckw_review.py` |
| PiPER X + DexHand021 S local workstation (#60) | `backend/tests/test_devices.py`; build | L1 | pass (mock/offline, 2026-12-11): catalog binding, fixed allowlist, same-origin and body bounds | `backend/app/workstation.py`; `configs/devices/catalog.yaml` |
| Unified styling and page retirement (#57) | production build | L0 | pass (build, 2026-12-11): inventory and teaching pages removed, links redirect | `frontend/src/App.tsx`; `frontend/src/workbench-theme.css` |
| Playwright browser E2E (mock suite) | `npx playwright test` | L2/L3 | pass (28/28 mock + 4/4 pose/task, local run 2026-12-16; 16/16 on 2026-12-11; mock only) | `frontend/e2e/` |
| Frontend unit tests | `npm test` | L1 | pass (35 passed, local run 2026-12-16) | `frontend/src/` |
| 0.12.0 LAN capture intake, shared review and release validation (#74) | `backend/tests/`; `tests/test_lan_release.py`; frontend tests | L1/L2 | pass (mock/offline, 2026-12-16) | `backend/app/lan/`; `backend/app/dataset_review/`; `backend/app/review_intake/`; `tools/studio/lan_release.py`; [`docs/LAN_WORKBENCH.md`](docs/LAN_WORKBENCH.md) |
| Studio navigation and entry unification (#67, #75, #76) | frontend build/tests; `backend/tests/test_studio_entry.py` | L0/L1 | pass (mock/offline, 2026-12-16) | `frontend/src/workbenchNavigation.ts`; `frontend/e2e/workbench.spec.ts` |
| PiPER X + DexHand021 S bench workstation service (#69, #70, #71) | `python3 -m pytest tools/workstation/test_workstation_offline.py` (or unittest) | L1 | pass (37 offline tests, 2026-12-16); bench record is PR #69/#70 (tested bench, 2026-12-14), no evidence bundle in this repository | `tools/workstation/`; [`tools/workstation/README.md`](tools/workstation/README.md) |
| Legacy gateway integration | — | L2/L3 | not exercised | — |
| Hardware | first real capture session, 2026-11-30 | L5 | Partially verified; one 63.6 s episode + one excluded test episode + conversion | `evidence/20261130_piper_capture_session/` |
| Hardware | first supervised PiPER replay and stop test, 2026-11-29 | L5 | Partially verified; physical stop unverified; post-stop pose outside the envelope | `jcheng-system/e2e/reports/20261129_piper_replay/` |
| Hardware | real EP50 teach-episode replay, 2026-11-29 | L5 | Partially verified; one episode, `COMPLETED`, bus verified | `evidence/20261129_piper_teach_replay/` |
| Hardware | first registered-pose arrival (视野垂直位), 2026-11-30 | L5 | Partially verified; one pose, `COMPLETED`, bus verified, no stop test | `evidence/20261130_piper_pose_arrival/` |
| Hardware | physical stop measurement, 2026-11-30 | L5 | Partially verified; one run, `STOP_LATCHED` + `ABORTED`, firmware emergency_stop, measured post-stop motion outside the envelope; not a hold or e-stop | `evidence/20261130_piper_stop_measurement/` |
| Hardware | real-gateway auto-lease smoke, 2026-11-30 | L5 | Partially verified; validate/execute/release per call, 8 s `COMPLETED`, bus-verified target, ≤0.08 deg from the start; the deployed gateway was still contract v0.3.0 | `evidence/20261130_piper_auto_lease/` |
| Hardware | M2b joint step on the real PiPER gateway, 2026-12-01 | L5 | Verified (one supervised run); j1 +0.05 rad / 3.0 s, `COMPLETED`, bus verified, final pose inside the envelope | `evidence/20261201_piper_m2b_step/` |
| Hardware | M4 supervised hardware acceptance, 2026-12-01 | L5 | Verified (one supervised run); j1 +0.03 rad / 3.0 s via the Studio, auto lease `lease-52f8bce1e81b`, `COMPLETED`, bus verified, system evidence `ev-8a2ab07f38b6`, stop latch armed but not triggered | `evidence/20261201_piper_m4/` |
| Hardware | Supervised replay acceptance, 2026-12-16 | L5 | Verified (one supervised session on one follower arm): first preflight failed `NOT_LEASE_HOLDER` with no motion; retry after `jcheng-system` PR #168 passed with 8 s smoke `COMPLETED` / `bus_verified=true` and in-flight Studio stop `STOP_LATCHED` + `ABORTED`, sampled post-stop delta 0.0°, reset to `DISARMED`; software stop, not a physical e-stop; no gripper/payload; `UNKNOWN` recovery not triggered | `evidence/20261216_piper_replay_v013_acceptance/`; `evidence/20261216_piper_replay_v013_hardware_acceptance/` |
| CI | `.github/workflows/ci.yml` jobs `studio-gate`, `console-tests`, `frontend-build` | L0/L1 | Verified (`studio-ci`, 2026-12-02 run [46828699624](https://github.com/JCHENG-Robotics/jcheng-studio/actions/runs/46828699624)) | GitHub Actions |

## 2. Verified claims

| Claim | Level | Evidence |
|---|---|---|
| The manifest parses, matches `VERSION`, validates against the v1 schema and pins the interfaces v0.8.0 contract hash `sha256:bbaf1edc…` | L0 | `capability.yaml`; `tests/test_contract.py` |
| `hardware_access: none`, `safety.class: observer` with `arm`/`gripper` intent scopes and an empty ROS runtime surface are declared | L0 | `capability.yaml`; `tests/test_contract.py` |
| No device path, DDS/ROS interface, vendor topic, motion service or base-intent topic appears in scanned code, config or scripts | L0 | `tests/test_no_hardware.py` |
| No model weight, session database, operator env file or oversized file is tracked | L0 | `scripts/check_repo_gate.sh` |
| The required document set exists and relative links resolve | L0 | `scripts/check_repo_gate.sh` |
| The ported backend's mock, safety, pose and task paths pass | L1/L2 | 191 passed |
| The ported frontend type-checks and builds | L0 | `tsc -b && vite build` |
| The read-only `/v1` client implements health, contract, state and safety and has no mutation method | L1/L2 | `backend/app/adapters/gateway_v1.py`; `backend/tests/test_gateway_v1.py` |
| A mock gateway proves unauthenticated health, Bearer enforcement, contract-mismatch rejection, missing-token and unreachable handling | L2 | `backend/tests/test_gateway_v1.py` |
| Every recorded request in the read-only suite is a `GET` | L2 | `backend/tests/test_gateway_v1.py` |
| The read-only `/v1/ws/state` client validates `jcheng-ws.v1.json` envelopes, requires hello first, has bounded reconnect and no mutation method | L1/L2 | `backend/app/adapters/gateway_v1_stream.py`; `backend/tests/test_gateway_v1_stream.py` |
| The stream probe requires Bearer, rejects a contract mismatch and an invalid first envelope, and reports an unreachable gateway without fabricating state | L2 | `backend/tests/test_gateway_v1_stream.py` |
| The studio client reads hello → state → safety from the real `jcheng-system` read-only gateway | L2 | `evidence/20261126_gateway_ws/integration.txt` |
| A session can be opened, authorized, degraded, closed and exported with a matching record hash | L2 | `backend/tests/test_sessions.py` |
| Authorization is refused (and the session degraded) when the gateway status is not ready or the contract does not match | L2 | `backend/tests/test_sessions.py` |
| A tampered session record is rejected on export; the token and URL credentials are not stored | L2 | `backend/tests/test_sessions.py` |
| A backend restart closes a session left active | L2 | `backend/tests/test_sessions.py` |
| An authorized session is required before any intent; the intent carries a system lease — operator-supplied, or requested and released by the Studio for that one intent | L2 | `backend/tests/test_gateway_v1_intent.py` |
| The intent client validates the command and submits it to `/v1/motion/validate` and `/v1/motion/execute`; with no supplied lease it requests an `arm`/`gripper` lease and releases it (also after a rejection), and it has no renew or stop method | L2 | `backend/tests/test_gateway_v1_intent.py` |
| The M2b execute timeout is `max(timeout_s, duration_s + 10 s)`, so a 3 s `JOINT_STEP` is not cut off by a fixed 2 s timeout | L2 (mock) | `backend/tests/test_gateway_v1_intent.py`; `CHANGELOG.md` |
| A validation rejection records `intent_rejected`; an UNKNOWN execution records `intent_unknown` and degrades the session | L2 | `backend/tests/test_gateway_v1_intent.py` |
| The session/intent path has no device or DDS call; the Studio never becomes a lease holder | L0/L2 | `backend/app/sessions/`, `backend/app/adapters/gateway_v1_intent.py`; `tests/test_no_hardware.py` |
| M3 replay keeps `commanded` targets and gateway `measured` positions in separate fields; a delta is computed only for a COMPLETED joint step with a recorded joint order | L2 | `backend/tests/test_session_replay.py` |
| M3 replay exports are self-describing (studio version/commit, contract hash, calibration) and carry a verifiable analysis hash | L2 | `backend/tests/test_session_replay.py`; `evidence/20261126_replay/` |
| M3 replay is offline: no gateway, robot or device is contacted | L0/L2 | `backend/app/analysis/`; `tests/test_session_replay.py` |
| M5 status proxy reports a missing/unreachable/invalid/>1 s input as degraded, never ready | L2 | `backend/tests/test_teleop_panel.py`; `docs/TELEOP_PANEL.md` |
| M5 stop goes through the system `POST /v1/motion/stop` (Bearer server-side), latches `STOP_LATCHED`, and uses no Studio lease or local motion adapter | L2 | `evidence/20261126_teleop_panel/` |
| M5 status and stop URLs are loopback-only; the browser never holds the gateway token | L0/L2 | `backend/app/adapters/loopback.py`; `backend/tests/test_teleop_panel.py` |
| The ported configs resolve without the baseline workspace | L0 | `configs/takeover.yaml`; `configs/calibration/` |
| The vendor-derived URDF is not shipped; the visual tests use a project fixture | L0 | `backend/tests/fixtures/armpi_ultra_test.urdf`; `docs/MIGRATION.md` |
| `POST /api/motion/execute`, `/api/chassis/pulse` and `/api/motion/stop` answer `410 Gone` by default and never call the adapter | L2 | `backend/tests/test_legacy_motion_disabled.py` |
| The legacy dispatch/chassis/stop paths are hard-blocked in `MotionOperations` and `HardwareAdapter`; no default module names `/motion/dispatch`; legacy motion is enabled only by the `ARMPI_MODE=legacy` + `ARMPI_ENABLE_LEGACY_MOTION=1` double switch | L1/L2 | `backend/app/legacy_error.py`; `backend/tests/test_legacy_motion_disabled.py` |
| T12-B supersedes the legacy double switch: the three legacy HTTP motion entries permanently return 410; old environment variables cannot enable motion; historical 400/double-switch behavior is retained only as history | L1/L2 | `backend/tests/test_legacy_motion_disabled.py`; `docs/INTEGRATION.md#legacy-motion-retirement-t12-b` |
| Intent is refused outside hardware mode (`409`) and without `ARMPI_SYSTEM_INTENT=1` (`403`); the only stop path is the system `/v1/motion/stop` proxy | L2 | `backend/tests/test_legacy_motion_disabled.py`; `backend/tests/test_teleop_panel.py` |
| The local `/api/control/*` lock is a UI concurrency lock (`motion_authorization: false`); motion ops contain no `self.leases.check` and the safety report marks the check advisory | L1/L2 | `backend/tests/test_legacy_motion_disabled.py`; `backend/app/safety/lease.py` |
| A mock process cannot call a real system: `Settings.from_env` clears the `/v1` URL/token, disables the system stop and records a startup warning | L1 | `backend/tests/test_legacy_motion_disabled.py` |
| `GET /api/devices` returns the three registered devices; the catalog is a Studio projection and no device, DDS or vendor path is added | L0/L1 | `backend/tests/test_devices.py`; `tests/test_no_hardware.py`; `evidence/20261128_device_workspaces/devices-api.json` |
| A non-bound device stays visible; its static profile is `available`, live surfaces are `not_connected`, and the PiPER X replay `execute` surface is `not_connected` before any intent status is resolved | L1 | `backend/tests/test_devices.py` |
| An active PiPER X with no gateway reports `not_configured`; with an unreachable gateway it reports `degraded`; the replay `execute` surface is `not_configured` when `ARMPI_PIPER_REPLAY` is off and `available` when the replay gate and gateway are ready | L1 | `backend/tests/test_devices.py`; `backend/tests/test_piper_replay.py` |
| PiPER X replay relay: without a lease pair the Studio requests a short-lived `arm` lease from the system gateway, uses it for `validate`/`execute` and releases it in a `finally` block; an explicit operator-supplied pair is still accepted; `validate` returns a preview token bound to the trajectory hash | L2 (mock gateway); L5 (one real-gateway smoke, 2026-11-30) | `backend/tests/test_piper_replay.py`; `evidence/20261130_piper_auto_lease/` |
| An unknown `ARMPI_DEVICE`, an unknown capability reference or a duplicate function route fails closed at startup/load | L1 | `backend/tests/test_devices.py` |
| The SPA root is the device picker; `/devices/<id>/<surface>` is the canonical workspace; the old top-level paths redirect to the ArmPi workspace | L0/L1 | `frontend/src/App.tsx`; `npm run build`; `evidence/20261128_device_workspaces/` |
| The console router forwards the catalog/devices to the active logical console and switches it through `POST /api/active-device` | L1/L2 (mock) | `backend/tests/test_console_router.py` |
| A console switch is refused while the current console has an active local UI lease, active motion or a latched stop; a motion-capable switch requires explicit confirmation | L1 (mock) | `backend/tests/test_console_router.py` |
| The console config rejects unknown/duplicate devices, a mock console with a system gateway, and PiPER replay without a gateway | L1 | `backend/tests/test_console_router.py` |
| PiPER replay is refused while the capture service is connected (`capture_connected`, `ready=false`, `REPLAY_CAPTURE_CONNECTED`) | L1 (mock) | `backend/tests/test_piper_replay.py` |
| The capture surface is a loopback HTTP client with a shared token; it relays status, episodes, edits, MJPEG and conversion and opens no camera or CAN device | L1/L2 (mock) | `backend/tests/test_capture_web.py`; `docs/CAPTURE.md` |
| The first real capture session connected the follower and both cameras, recorded a 63.6 s episode and a 2 s exclusion-test episode, stored the note edit and the exclusion, and converted with the expected kept set (`kept [0]`, `excluded [1]`, 1 episode / 1854 frames / 30 fps) | L5 (hardware) | `evidence/20261130_piper_capture_session/` |
| `start_capture.sh` started the real service, tunnel and Studio with `ORIN_HOST=user@host` and the new `ORIN_SSH_PORT`; the legacy `user@host:port` form is split so ssh receives `-p` | L0/L5 (hardware) | `tools/studio/start_capture.sh`; `evidence/20261130_piper_capture_session/` |
| PiPER one-click replay requests a short-lived lease, calls `validate` then `execute` in one operator action, passes the system-issued phrase internally, keeps the preview token bound to the trajectory hash/holder and releases the lease afterwards | L2 (mock gateway) | `backend/tests/test_piper_replay.py`; `docs/PIPER_REPLAY.md` |
| PiPER registered poses are typed catalog entries; the planner reads the live measured state and stores a two-point plan at ≤3 deg/s with a firmware-envelope check, and plans nothing on its own | L1 (mock) | `backend/tests/test_devices.py`; `backend/tests/test_piper_replay.py` |
| The replay panel lives on `/devices/agilex.piper-x/joints`; `/execute` redirects there with `?trajectory=` preserved | L0/L1 | `frontend/src/`; `npm run build` |
| The first real teach-episode export/replay completed: EP50, 20 points / 24.0 s, `COMPLETED`, bus-verified final target, ≤0.14 deg final error, leader tx unchanged | L5 (hardware) | `evidence/20261129_piper_teach_replay/`; `jcheng-system/e2e/reports/20261129_piper_teach_replay/` |
| The first registered-pose arrival completed: 视野垂直位, 2 points / 25.0 s, `COMPLETED`, bus-verified final target, ≤0.08 deg final error | L5 (hardware) | `evidence/20261130_piper_pose_arrival/` |
| The system stop path latched `STOP_LATCHED` and aborted the in-flight replay in 3.24 s (23 ms HTTP stop latency); the firmware went to emergency_stop/standby and the unbraked arm moved after the stop (max j2 −10.3°, j3 +6.6°, j4 +15.1° within 0.5 s; final outside the envelope) | L5 (hardware) | `evidence/20261130_piper_stop_measurement/` |
| One vendor resume frame (`0x150 emergency_stop=0x02`, no joint target), sent with no other writer, cleared the firmware emergency stop (`arm_status` 1 → 0) and left the arm in standby | L5 (hardware) | `evidence/20261130_piper_stop_measurement/resume.json` |
| The first supervised PiPER replay through the Studio completed a smoke run and aborted a stop test with a 9 ms HTTP stop; the physical stop is unverified | L5 (hardware) | `jcheng-system/e2e/reports/20261129_piper_replay/` |
| The M4 supervised acceptance ran one authorized Studio intent on the real gateway: `joint1` +0.03 rad / 3.0 s, auto lease `lease-52f8bce1e81b`, limits and stop latch active, `COMPLETED`, bus verified, and the system gateway wrote its own `motion` record `ev-8a2ab07f38b6`; the arm stayed inside the envelope | L5 (hardware) | `evidence/20261201_piper_m4/` |

## 3. Not verified

| Item | Reason | Risk |
|---|---|---|
| M2b/M4 joint-step repeatability and gripper | Two supervised runs, both `joint1` (+0.05 and +0.03 rad); the PiPER executor rejects `GRIPPER` because motor 7 is never enabled | Other joints, larger steps and the gripper are unproven on hardware |
| M4 stop-latch behaviour in the acceptance session | The stop latch was armed but never triggered in the 2026-12-01 M4 run; the only stop-path evidence is the 2026-11-30 measurement | A triggered stop during a Studio session is unverified; the software stop is not a hold or e-stop |
| Gripper measured position in replay | `MotionResult` carries arm positions only | No gripper delta can be computed from this record |
| Playwright browser E2E against a real gateway or hardware | Only the mock suite ran (16/16 on 2026-12-11) | UI behaviour against a live gateway is not browser-tested |
| Teleop panel browser E2E and a real teleop process | Backend routes tested; panel is build-verified; the live run used the demo harness | UI/staleness rendering is not browser-tested |
| Legacy gateway integration | No gateway in this repository | The ported hardware path is unproven here |
| Legacy motion under the double switch | Mock adapter only in this pass; the frozen gateway is not in this repository | The deprecated transport is unproven here and is not a supported default |
| PiPER X live read-only feedback (P2) | The `jcheng-system` P2 backend and the PiPER gateway are deployed outside this repository; no hardware session was recorded here | The workspace shows `not_configured`/`degraded` without a gateway; no hardware evidence is claimed here |
| PiPER X replay hardware path (P3c) | The supervised smoke, stop test, teach-episode replay, registered-pose arrival, stop measurement, M2b step and M4 acceptance ran, but the stop is not a hold or a physical e-stop; the 2026-12-01 runs ended inside the envelope, so the 2026-11-30 out-of-envelope state is cleared | The physical e-stop is planned, not installed; the stop latch has not been triggered since the 2026-11-30 measurement |
| AR5 identity, SDK, URDF and controller | P4 identity gate not passed; no local assets | The AR5 workspace is `planned`; no code or plan uses it |
| Device-first browser E2E | Specs were updated to the new entry path but not run here | Redirects and device navigation are build/browser-checked, not CI-tested |
| Lease acquisition/ownership by the Studio | By design it acquires no motion lease; `/api/control/*` is a UI concurrency lock and the operator supplies the System lease | No end-to-end lease UI in this console yet |
| Console router hardware switching | The router is mock-verified; no real device was switched | A hardware switch may expose adapter-specific startup or transport failures |
| Console router process isolation | Child consoles are in-process logical backends, not OS processes | A crash in one child can affect the router process; a process-per-console supervisor remains a deployment refinement |
| Teach-episode replay repeatability and gripper | One EP50 segment on one arm; faster episodes are refused by the exporter and the gripper is not in the executor | No repeatability, no general dataset claim and no gripper replay |
| PiPER post-stop recovery | One resume frame cleared the firmware emergency stop with no other writer, but the arm stayed outside the envelope and was handed to the operator | Physical repositioning remains operator-side; no automated reset or hold is claimed |
| Capture repeatability and training data | One surface-test session (one 63.6 s episode and one excluded 2 s episode); the wrist-camera power-cycle failure mode was not exercised | No real task dataset; the 30–50 valid episode guidance still applies |
| One-command stack failure modes | The first real run covered the happy path; port-owner refusal and cross-token Studio reuse were not exercised on hardware | A port conflict or a stale token may still need operator recovery |

## 4. Limitations

- The repository contains runtime console code, but no robot-side gateway.
  The frozen `ros2_gateway` remains in `jcheng-manipulation` and is not part of
  this repository.
- The `/v1` REST and WebSocket clients are read-only. M2b forwards one
  joint/gripper intent and the PiPER replay surface forwards one
  `JOINT_TRAJECTORY` through `/v1/motion/validate` and `/v1/motion/execute`,
  but the operator supplies a system-issued lease and the Studio never
  acquires, renews, releases or holds one. The stream is a short probe plus a
  bounded-reconnect reader; it does not persist a live session.
- The legacy HTTP adapter (`/health`, `X-Armpi-Token`) is retained only to run
  the ported console against an already-deployed frozen gateway. It is not a
  compatibility shim for the `/v1` contract and is not admitted. Its motion
  dispatch/chassis/stop path is default-disabled, answers `410 Gone` at the
  HTTP surface, is hard-blocked in the service/adapter, and is reachable only
  through the deprecated `ARMPI_MODE=legacy` + `ARMPI_ENABLE_LEGACY_MOTION=1`
  switch. That mode is **operator-only, not system-authorized**: the frozen
  gateway has no lease validator, so a non-empty `lease_id` is accepted as an
  opaque operator reference (not a safety or authorization check), and an
  empty/whitespace lease is rejected with `400` before dispatch. It is not a
  safe or normal-operation path and is scheduled for removal under boundary
  waiver `B4 studio legacy_motion.py`. The classes were not deleted or moved in
  this pass.
- The local `/api/control/*` lease is a UI concurrency lock, not a motion
  authorization; motion requests only validate and forward the operator's
  System-issued `lease_id`.
- The production URDF is vendor-derived and is not shipped. The visual
  workbench needs `ARMPI_URDF_PATH`; tests use a project-authored fixture.
- The M2a session store is separate from the ported legacy SQLite event log;
  both live outside git. M3 replay reads the session record only: `measured`
  values are the gateway MotionResult array, not a fresh bus read, and the
  gripper has no measured position in that result.
- No motion authority and no e-stop. The platform has no e-stop, brake, encoder
  or self-collision model; a software stop is not an e-stop.
- The capture surface is an HTTP client for an operator-side service; the
  capture service owns the cameras and the follower CAN channel. One real
  session is recorded in `evidence/20261130_piper_capture_session/`; the
  service still owns the raw dataset and the training output, and
  `start_capture.sh` is operator-run.
- `/joint_states` is a command cache, not a measurement; any future session
  that needs pose truth must carry the system layer's bus read.
- The Studio cannot acquire a gateway token over SSH and must not be restarted
  just because the robot is unreachable.
- Synthetic or mock results are never reported as hardware validation.
- Reviewer sign-off is recorded for 1.0.0 (non-author JerichoSwaine,
  2026-12-17) as a repository-level declaration; it is not independently
  verifiable in git and is not an organization-wide acceptance.

## 5. Sign-off

| Role | Name | Date |
|---|---|---|
| Operator | JerichoCheng | 2026-12-17 |
| Reviewer | JerichoSwaine (recorded declaration) | 2026-12-17 |

License sign-off: `JerichoCheng` (Owner), 2026-12-17 (recorded declaration) —
MIT license, copyright `Kewei (Jericho) Cheng`, 2026; see
[`LICENSE-REVIEW.md`](LICENSE-REVIEW.md).

## 6. Machine-readable report

[`release/1.0.0/acceptance-report.json`](release/1.0.0/acceptance-report.json)
(validates against `jcheng-interfaces/schemas/acceptance-report.v1.schema.json`).

## Hardening addendum (2026-12-08)

Task `STUDIO-HARDENING-20261207` (offline only; no robot, CAN, DDS or SSH).

- **Offline gate**: `scripts/check_studio_offline.sh` runs the repository gate,
  backend tests, frontend unit tests, production build, build-secret guard,
  consistency checks and the mock browser E2E (single-device, router and
  token-auth servers). CI aggregates every necessary job into the required
  `studio-gate`; a failure, cancellation, skip or missing result fails it.
- **Replay safety**: capture uncertainty (`UNKNOWN`), contract/profile
  mismatch, non-`ARMED_IDLE` safety state and unresolved operations refuse a
  new replay before any gateway execute call. Unknown outcomes are persisted
  in `piper_operations`, survive a restart and require an operator recovery
  record plus an explicit lease release.
- **Device context**: router writes carry a device and restart-safe context;
  a stale tab receives `409 DEVICE_CONTEXT_CHANGED` and is never re-targeted.
  The explicit device stop uses the named console.
- **Authentication**: the remote token is exchanged for an HttpOnly
  SameSite=Strict session cookie; query tokens and `VITE_*` secrets are
  rejected. Loopback with no token remains the default.
- **Verification level**: offline/mock only. The replay, stop, lease and
  hardware boundaries remain **not hardware-verified** in this task; no
  physical safety claim is made or upgraded.

## Round-2 addendum (2026-12-08)

Offline only; no robot, CAN, DDS or SSH.

- Capture absence is no longer treated as a sole-writer proof. `NOT_CONFIGURED`
  blocks a replay unless a deployment explicitly records an
  `attested_sole_writer` policy and attestation.
- Active operations cannot be recovered/released; recover/release/execute use
  SQL compare-and-set and a per-service operation lock. Duplicate recovery,
  concurrent release and late results have regression tests.
- Cookie writes and WebSockets require a valid same-origin (or explicit proxy)
  Origin; header-authenticated scripts remain supported.
- The actual replay command is validated against the exact vendored
  `jcheng-interfaces` v0.9.0 schema. It currently fails (missing velocities/
  accelerations; extra `holder`), so replay execution is **refused** with
  `REPLAY_CONTRACT_INVALID` until ST-23 is resolved. This is fail-closed and
  is not a hardware or deployment claim.
- The 20 frontend Dependabot alerts have a separate verified upgrade in draft
  PR #51 (`npm audit` 0, unit/build/E2E pass), not merged or deployed.
- Verification: backend 335 passed, frontend 14, mock E2E 15, offline gate
  8/8. Hardware acceptance remains pending and separately authorized.

## Round-3 targeted closure (2026-12-08)

Offline only; no robot, CAN, DDS or SSH.

- `piper_replay_validate()` validates the local command shape before any lease
  write; an invalid command makes no lease POST/DELETE and no motion call.
  `execute` uses the same ordering.
- Origin comparison is a strict `(scheme, host, effective port)` check:
  default ports and WS/WSS normalization are handled; path/query/fragment/
  userinfo Origins and cross-site metadata are rejected; header-token scripts
  remain supported.
- Replay state-machine tests use an explicit contract-valid fixture; the real
  builder is covered by separate refusal tests. A real command passing the full
  adapter chain is **not** established and is not claimed.
- PR #51 (frontend security) merged as `2e6c8bb`; post-merge Dependabot re-read
  is 0 open alerts and `npm audit` is 0. PR #52 merged as `8d738c7`; combined
  merge_group/main CI succeeded.
- ST-23 decision material is in
  `docs/operations/ST-23-CONTRACT-DECISION.md`; replay execution remains
  refused pending the cross-repository decision and hardware acceptance.

## 1.0.0 (2026-12-17)

Offline/mock increment only; no new hardware run. ST-15 closed on the Studio
side: capture episode rows carry a canonical sha256 `revision`, `PATCH`/`DELETE`
require `If-Match` and refuse missing (428) or stale (409) revisions before any
upstream mutation, and quality/export-manifest fields are displayed honestly
(`未评估` when absent; upstream `piper_web.py` still lacks stable ids and
quality reports — an open external dependency, not closed upstream). ST-16
closed with test-verified refactor evidence: replay operations split into
policy, preview, capture-guard, admission, planning, status, recovery and
trajectory-store modules; `piper_replay_ops.py` reduced from ~2005 to ~1050
lines with behavior unchanged. ST-22 closed for the automated audit scope only:
`frontend/e2e/accessibility.spec.ts` runs axe-core WCAG A/AA over 15 pages plus
skip-link, keyboard event-row and 1280px/390px overflow checks plus
version-mismatch notice landmark (**19 passed**); brand/sidebar accessible
names and textarea focus styling fixed; audit record
[`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](docs/audits/ACCESSIBILITY-AUDIT-20261217.md).
No manual NVDA/VoiceOver pass, Firefox/Safari/mobile run or VPAT/ACR was
performed.

Release integrity and governance: [`release/1.0.0/sbom.cdx.json`](release/1.0.0/sbom.cdx.json)
(CycloneDX 1.5, 196 components), [`release/1.0.0/lock-snapshot.yaml`](release/1.0.0/lock-snapshot.yaml),
[`release/1.0.0/SHA256SUMS`](release/1.0.0/SHA256SUMS) and
[`release/1.0.0/acceptance-report.json`](release/1.0.0/acceptance-report.json)
are generated/verified by `tools/studio/release_artifacts.py`. MIT license
approved (`Kewei (Jericho) Cheng`, 2026) with
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md); Operator `JerichoCheng` and
Reviewer `JerichoSwaine` signed 2026-12-17 (recorded declarations). The
annotated `v1.0.0` tag resolves to release commit `fef50a6` (verified locally
and on the remote as tag object `6728dc9`); the committed lock snapshot keeps
`source.commit: null` because it cannot contain the hash of its own commit.

## 0.13.0 (2026-12-16)

Offline increments (plus the separately authorized hardware replay acceptance
below): scanner dependency pins bumped (`Pillow 13.0.0`, `pyarrow 23.0.1`),
targeted accessibility/resilience fixes (keyboard event rows, modal Escape/
focus handling, route-level error boundary retry), findings-ledger sync
(ST-23 `FIXED_VERIFIED` after the supervised hardware acceptance below,
ST-16 partial extraction note) and the supervised replay acceptance runbook
(`docs/operations/REPLAY-ACCEPTANCE-v0.13.md`). The acceptance reviewer
sign-off remains pending. The 0.13.0 release commit (#82) promotes the
changelog section; `VERSION` stays 0.13.0 and the `jcheng-interfaces` v0.9.0
pin is unchanged.

### Supervised replay acceptance attempt — 2026-12-16 (failed at preflight)

Result: **Unverified** — the bounded hardware preflight failed before any
motion. With separate operator authorization (cell clear, power cutoff
reachable), the competing Orin NRP `piper_bridge` stopped, the gateway armed
to `ARMED_IDLE`, and the Studio 0.13 candidate bound to the deployed v0.8.0
gateway under a recorded contract override (`sha256:bbaf1edc…`; the v0.8.0
and v0.9.0 `messages.v1.schema.json` files are byte-identical), the Studio
smoke preflight returned HTTP 409 `INTENT_REJECTED` / `NOT_LEASE_HOLDER`.
No operation was recorded, no execute was sent, `can_follower1` tx_packets
were unchanged and the joint positions moved 0.0°. Root cause: the HTTP
gateway requires `holder` (`require_holder=True`) while only the DDS runtime
node binds it from `lease_id`; the published v0.9 `MotionCommand` schema
forbids `holder`. Replay was refused at that point, and no motion occurred.
Evidence:
[`evidence/20261216_piper_replay_v013_acceptance/README.md`](evidence/20261216_piper_replay_v013_acceptance/README.md).
Follow-up (completed the same day): jcheng-system PR #168 merged as `9011a28`;
the gateway was rebuilt on v0.9.0 and the retry below passed.

### Supervised replay acceptance retry — 2026-12-16 (passed)

Result: **Verified (L5, one supervised session)**. After `jcheng-system` PR
#168 merged as `9011a28` and the Orin gateway was rebuilt from main on the
v0.9.0 contract (`sha256:e2688e93…`, standard handshake; no override), the
Studio 0.13 candidate from merged main `f7cbe05` was armed by the operator and
completed one 8 s 5-waypoint smoke trajectory: `COMPLETED`, `bus_verified=true`,
message `bus verified final target`, operation `op_4534fc89a62ffd82`, automatic
lease `holder=jcheng-studio` released. A second bounded smoke was stopped in
flight through `POST /api/devices/agilex.piper-x/stop`: HTTP 200 in 0.546 s,
`accepted=true`, safety `STOP_LATCHED` generation 2, execute `ABORTED` /
`SAFETY_STOP_LATCHED`, operation `op_35cc9e69921f1653` `ABORTED`, no unresolved
operations; sampled post-stop joint delta was `0.0°` (controlled measured-pose
hold; a software stop, not a physical e-stop). The latch was reset to
`DISARMED` generation 3 with positions unchanged, and the gateway and Studio
were stopped afterwards. Evidence:
[`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md).
Scope: one follower arm, low-speed smoke only, no gripper or payload; the
`UNKNOWN` outcome/recovery path was not triggered. 0.13.0 is released; LAN
activation and deployment remain separate.
