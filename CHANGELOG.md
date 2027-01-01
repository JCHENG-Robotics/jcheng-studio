# Changelog

All notable changes to this project are documented here. Format based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); this project follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## 1.0.1 (candidate, not released)

### Security

- Scanner requirements: `pyarrow` 23.0.1 → 26.0.1 for the critical Brotli
  decoder out-of-bounds write (GHSA-9v8h-qqgm-4m35). `pyarrow` 26 refuses to
  import with NumPy 1.x and does not declare it in its package metadata, so the
  scanner's `numpy` pin moves from 1.26.4 to 2.2.6. The backend pin is unchanged.
- Known and not fixed: Dependabot also reports Pillow `<=13.0.0` (`ImageMath`
  integer division). No fixed Pillow is published yet and Studio never uses
  `ImageMath`.

### Changed

- `lan_release.py activate --scanner-python PATH` selects the scanner unit's
  interpreter. Scanner hosts that also run ROS Jazzy need a dedicated virtual
  environment, because NumPy 2 must not replace the system NumPy 1.26; see
  `docs/LAN_WORKBENCH.md`. The default stays `/usr/bin/python3`.

## [1.0.0] — 2026-12-17

Tag `v1.0.0`; `jcheng-interfaces` v0.9.0 contract pin unchanged
(`sha256:e2688e93…`).

### Added

- CycloneDX 1.5 SBOM (`release/1.0.0/sbom.cdx.json`), release lock snapshot
  (`release/1.0.0/lock-snapshot.yaml`) and SHA-256 checksums
  (`release/1.0.0/SHA256SUMS`), generated and verified by
  `tools/studio/release_artifacts.py`.
- Automated accessibility audit
  (`frontend/e2e/accessibility.spec.ts`): axe-core WCAG A/AA scans on 15
  pages, keyboard skip-link and event-row checks, 1280px/390px overflow
  checks; audit record in `docs/audits/ACCESSIBILITY-AUDIT-20261217.md` and
  evidence in `evidence/20261217_accessibility_audit/`.
- MIT `LICENSE` (copyright `Kewei (Jericho) Cheng`, 2026) and
  `THIRD_PARTY_NOTICES.md` covering the Python/npm inventory and the
  manufacturer-thumbnail carve-out.
- Reviewer sign-off (`JerichoSwaine`) and License approval record in
  `ACCEPTANCE.md` and `LICENSE-REVIEW.md` (recorded repository-level
  declarations; not independently verifiable in git).
- PiPER review and DexHand feedback evidence sync (#73): review snapshots keep
  PiPER capture metadata, structured joint mappings and evidence digests (offline
  000003 index and two simulated Thor snapshot shapes); the DexHand feedback
  re-arm watchdog's automatic recovery is verified offline, and manual feedback
  restoration on the affected bench is recorded as a declared operator
  observation (no bench evidence bundle in this repository).

### Changed

- Capture episode rows carry a canonical sha256 `revision`; `PATCH`/`DELETE`
  require `If-Match` and reject missing (428) or stale (409) revisions before
  forwarding, closing the list-renumbering race. Episode rows show upstream
  quality or `未评估` and an optional `export_manifest` reference.
- `piper_replay_ops.py` split into policy, preview, capture-guard, admission,
  planning, status, recovery and trajectory-store modules; replay behaviour
  unchanged.
- Brand and device-sidebar links expose their visible text/status as the
  accessible name; added a skip link to the main region and shared textarea
  focus styling.

### Fixed

- ST-15, ST-16 and ST-22 marked `FIXED_VERIFIED` in the hardening findings
  ledger: ST-15 is closed on the Studio side only (the upstream capture service
  still exposes list indices and no quality/export manifest, recorded as an
  open external dependency); ST-16 is a test-verified module split; ST-22 is
  closed for the automated axe-core audit only (no manual screen-reader pass or
  VPAT/ACR).

## [0.13.0] — 2026-12-16

- **2026-12-16.** Dependency security: scanner requirements bumped to
  `Pillow==13.0.0` and `pyarrow==23.0.1` (the open Dependabot alerts on the
  scanner interpreter are resolved; reinstall the scanner requirements on the
  scanner host).
- Accessibility and resilience: keyboard-operable event timeline rows, modal
  Escape/focus-trapping with focus restoration, and a route-level error
  boundary whose retry remounts the failed subtree.
- ST-23 Studio-side alignment recorded; added the supervised replay
  acceptance runbook (`docs/operations/REPLAY-ACCEPTANCE-v0.13.md`).
  **2026-12-16 hardware preflight failed (no motion):** with separate operator
  authorization and an armed, lone-writer gateway, the smoke preflight was
  rejected HTTP 409 `INTENT_REJECTED` / `NOT_LEASE_HOLDER` because the HTTP
  gateway requires `holder` while only the DDS runtime node binds it from
  `lease_id` and the published v0.9 `MotionCommand` schema forbids `holder`.
  Evidence:
  [`evidence/20261216_piper_replay_v013_acceptance/README.md`](evidence/20261216_piper_replay_v013_acceptance/README.md).
  This was resolved the same day (next bullet); the failure record remains in
  the evidence directory.
- **2026-12-16 supervised replay acceptance retry passed (L5, one session):**
  after jcheng-system PR #168 merged as `9011a28` and the Orin gateway was
  rebuilt on v0.9.0 (`sha256:e2688e93…`, standard handshake, no override),
  Studio main `f7cbe05` completed an 8 s smoke replay (`COMPLETED`,
  `bus_verified=true`, operation `op_4534fc89a62ffd82`) and exercised the
  in-flight Studio system stop (`STOP_LATCHED`, execute `ABORTED` /
  `SAFETY_STOP_LATCHED`, operation `op_35cc9e69921f1653`, sampled post-stop
  delta `0.0°`, reset to `DISARMED`). Evidence:
  [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md).
  ST-23 is `FIXED_VERIFIED`; scope is one follower arm and a controlled
  measured-pose software stop (no physical e-stop, no gripper/payload,
  `UNKNOWN` recovery not triggered). 0.13.0 is released; LAN activation and
  deployment remain separate.
- **0.13.0 release (#82).** Promoted the 0.13.0 changelog section and cleared
  candidate wording after the supervised replay acceptance passed. `VERSION`
  stays 0.13.0; `jcheng-interfaces` v0.9.0 pin unchanged.

## [0.12.0] — 2026-12-16

- **Release candidate (#78).** Prepared the 0.12.0 release candidate with the
  integrated LAN capture/review surface and review remediation below.
- Integrated LAN capture, shared review and device views in Studio. Operators can request intake without copying originals. Managers confirm external receipts against current recording and shared revisions.
- Added the pinned shared scanner, image and mask registration, review progress and version-bound frame and training views. Pinned deployments disable automatic raw archiving.
- Added a read-only audit for historical coverage, telemetry overlaps and training eligibility. Training eligibility is computed from the current index and full-capture receipt. Diagnostic metadata cannot override it.
- Added clean builds, deterministic packaging and reversible service activation. See the [LAN workbench guide](docs/LAN_WORKBENCH.md) for site prerequisites and operating procedures.
- **Capture intake, shared review and release validation (#74).** Unified LAN
  accounts, capture-batch registry, receipt-based intake, pinned shared-source
  scanner registration, review delivery/retry tracking, version-bound review
  handoff, training-eligibility checks and reproducible/reversible LAN release
  activation, with tests for all three handoff roles. Offline/mock verified;
  no physical motion, new recording or ecosystem deployment is claimed.
- **PiPER capture evidence in Studio snapshots (#72).** Review snapshot models
  preserve the PiPER capture metadata instead of dropping it.
- **DexHand feedback re-arm (#71).** The workstation service re-sends the two
  documented non-motion configuration frames when no `0x281` feedback arrives
  for 3 s (at most once every 5 s, never while moving), recovering the hand
  after a power cycle.
- **Navigation and entry unification (#67, #75, #76).** Legacy Studio entry
  points route through one signed-in workspace with stable task links, and
  navigation spacing/typography stays consistent across workspaces.

- **2026-12-16 review remediation.** Fixed replay operation/lease handling (validate failures
  abort instead of stranding `SUBMITTING`; `TIMEOUT`/`UNKNOWN` outcomes keep the Studio-requested
  lease; preview tokens are consumed only after the operation is recorded), aligned the replay
  command with the published v0.9.0 `MotionCommand` schema (real finite-difference
  velocities/accelerations, no non-contract `holder`; ST-23 Studio decision), made
  gateway-unreachable console switching safe, exempted teleop/stop routes from device-context
  fencing, hardened auth (non-ASCII tokens, logout, locked session/throttle stores, allowlisted
  origins override the cross-site hint, optional trusted proxy handling), required
  `STUDIO_LAN_ACCOUNTS`, fixed workstation short-frame/stop handling, removed the retired `teach`
  catalog entry, externalised site tables to `configs/review_intake_site.json`, unified the
  frontend HTTP helper/types/CSS modules, split backend route modules, and synced CI gates/docs.
  Offline/mock verified only; hardware acceptance remains separate.

- **2026-12-14.** [Studio #69](https://github.com/JCHENG-Robotics/jcheng-studio/pull/69) added a separate local PiPER X and DexHand021 S bench workstation. The PR records arm and hand motion on the tested bench on 2026-12-14. The service requires separate deployment. Integration with the ecosystem motion-authority policy remains under review. Production deployment and other firmware remain unverified.

- **2026-12-13.** [Studio #65](https://github.com/JCHENG-Robotics/jcheng-studio/pull/65) and [#66](https://github.com/JCHENG-Robotics/jcheng-studio/pull/66) brought the [browser-based LAN workbench](https://github.com/JCHENG-Robotics/jcheng-studio/blob/f463704578485779e91a0fb7b041d8070e1ab3ac/docs/LAN_WORKBENCH.md) into main, with shared device, capture and review navigation and a Thor review bridge. The Studio gateway retains device authority. [#64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) retired desktop package entry points on the historical packaging branch.

- **2026-12-12.** [Studio #63](https://github.com/JCHENG-Robotics/jcheng-studio/pull/63) merged to `codex/studio-unified-current` on 2026-12-12. The pinned December 12 commit contained an [Ubuntu 24.04 desktop launcher, loopback user service, and `jcheng` .deb builder](https://github.com/JCHENG-Robotics/jcheng-studio/tree/cb38bf2626f8f794fcf68151e183f8e410b9ab80/desktop). The package was unpublished. [Studio #64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) removed the packaging entry points on 2026-12-13.

- **2026-12-10.** Documentation and verification sync. No code change after the
  2026-12-09 docs sync. Re-ran offline gates: repo gate, the root contract/no-hardware tests,
  the backend test suite, the frontend unit tests, production build and the
  consistency/build-secret/gate-logic checks pass. Mock browser E2E is
  inconclusive here (no Playwright Chromium; 13/16 specs aborted at launch).
  Replay remains refused (`REPLAY_CONTRACT_INVALID`, ST-23).

- **2026-12-08.** The [Studio viewer](https://github.com/JCHENG-Robotics/jcheng-studio/pull/54) opens an operator-selected KIC diagnostic export and displays the supplied blockers, model status and calibration evidence. It can run with an unconfigured gateway.

### 2026-12-11

#### Added

- AGX and DexHand S-T workspace unification (`#61`): AGX NRP/operator/workbench
  adapters, a DexHand mock plant, a dataset-quality preview, a capture-host
  selector and consolidated catalog entries. Offline/mock only; no AGX unit,
  DexHand or real gateway was exercised.
- Data capture and review workbenches (`#59`): `/#/capture-workbench`,
  `/#/data-review` and `/#/data-review/ckw`; a bundled ecosystem task/dataset
  catalog; short episode clip playback; and a separate SQLite store for local
  ckw episode verdicts with an optimistic revision check.
  `GET /api/capture/targets` lists configured capture hosts and capture calls
  accept a `target`; a capture group treats an unreported connection state as
  an error for the replay writer guard.
- Local PiPER X + DexHand021 S workstation (`#60`):
  `agilex.piper-x-dexhand021s` with a `local_workstation` binding and a
  `/#/devices/agilex.piper-x-dexhand021s` surface. `backend/app/workstation.py`
  proxies a fixed endpoint allowlist to a loopback workstation service
  (`JCHENG_WORKSTATION_PORT`) for state/status, RGB/depth/IR/USB frames, depth
  probing and connect/arm/prepare/execute/stop; commands require the Studio's
  own origin and a body ≤4 KiB, and a non-loopback page is forced read-only.

#### Changed

- Unified workbench styling across the shell and device pages (`#57`); the
  production build passes (index 566.97 kB / 169.03 kB gzip; the >500 kB chunk
  warning remains).

#### Removed

- The `/#/data-collection` inventory page and the PiPER teaching page
  (`/devices/agilex.piper-x/teach`) (`#57`). Old links redirect, and the
  frontend filters a `teach` function still advertised by older backends.
  The capture relay and the dedicated collection console replace the teaching
  page.

#### Tests

- 2026-12-11 offline gates: repository gate OK; the root contract/no-hardware tests; 383
  backend tests; the frontend unit tests; production build OK; consistency,
  build-secret and gate-logic checks OK; mock browser E2E 16/16 passed. No
  hardware, capture session, real gateway or workstation service was opened.
  Replay remains refused (`REPLAY_CONTRACT_INVALID`, ST-23).

### Security

- Remote authentication no longer accepts a long-lived token in a URL or a
  `VITE_*` build variable. A configured `JCHENG_STUDIO_BACKEND_TOKEN`
  (legacy `ARMPI_BACKEND_TOKEN`) is exchanged once at `POST /api/auth/session`
  for an opaque HttpOnly, SameSite=Strict session cookie; API, WebSocket and
  MJPEG requests use that session or the `X-Armpi-Token` header. Cross-site
  unsafe requests are rejected from the `Origin` header. This is a breaking
  change for a client that relied on `?token=`; the offline entry fails a
  build with a secret-like `VITE_*` value.

### Added

- Persistent replay-operation ledger (`piper_operations`, additive schema
  migration v2). A replay is recorded before dispatch; a transport failure or
  a gateway `UNKNOWN` is persisted as `OUTCOME_UNKNOWN`, survives a Studio
  restart, blocks a new ordinary replay, and requires an operator recovery
  record plus an explicit lease release.
- Device-console context fencing: router writes carry `X-Studio-Device` and a
  restart-safe `X-Studio-Context`; stale or missing context returns
  `409 DEVICE_CONTEXT_CHANGED`/`DEVICE_CONTEXT_REQUIRED` and is never
  re-targeted. The explicit `POST /api/devices/{device_id}/stop` targets the
  named console without following the mutable active pointer.
- Replay preflight review: validate shows the device, trajectory hash,
  contract/profile, duration and confirmation phrase; execution requires an
  explicit acknowledgement after the preflight.
- `GET /api/build-info` and a UI footer/build-mismatch banner; `VERSION` is
  the single product-version authority mirrored by the package metadata.
- `docs/TERMINOLOGY.md`, `docs/operations/STUDIO_RECOVERY.md`,
  `docs/CONFIGURATION.md` and the task audit/ledger.

### Fixed

- Replay admission fails closed when the capture service times out, errors,
  returns invalid JSON or omits a boolean `connected`; `CONNECTED`, `UNKNOWN`
  and `NOT_CONFIGURED` are separate states.
- The replay client verifies the deployed contract hash and profile identity;
  a preview binds the device, trajectory hash, contract and profile.
- Only `ARMED_IDLE` (fresh, health ok, stop not latched, no unresolved
  operation) is admissible for a new replay; `DISARMED`, `MOTION_ACTIVE`,
  `FAULT` and unknown states are refused.
- Abandoned-lease reconciliation checks `released=true` before removing a
  record; `false`, timeout and malformed responses keep it.
- Trajectory import uses an exclusive atomic create, a size bound and preview
  TTL/bounded cleanup; two concurrent imports cannot overwrite each other.
- Missing/non-finite values render as `—`/unknown instead of `0`.
- The background ticker survives adapter exceptions with backoff and reports
  `degraded`; a device surface has an error boundary.
- Legacy motion/stop entries on the ArmPi joint, pose and task surfaces are
  visibly disabled with the T12-B reason instead of failing with an
  unexplained HTTP 410.

### Changed

- Interface pin moved to `jcheng-interfaces` v0.9.0 (`>=0.9,<0.10`, `sha256:e2688e93…`) for the CMR-090 offline migration.
- Legacy motion transport retired (T12-B, 2026-12-03): `POST /api/motion/execute`,
  `/stop` and `/api/chassis/pulse` always return 410
  `LEGACY_MOTION_DISABLED`; the `ARMPI_MODE=legacy` +
  `ARMPI_ENABLE_LEGACY_MOTION=1` double switch is ignored and settings always
  report `legacy_motion_enabled=False`; the `HardwareAdapter` legacy
  dispatch/profile/chassis implementations and path constants are removed, and
  `legacy_motion.py` is replaced by `legacy_error.py`. The internal Mock
  execute/profile/stop/chassis path remains simulation-only (`simulated: true`,
  T12-A) and never calls the hardware adapter. Read-only gateway,
  System-authorized intent, System stop and device switching are unchanged.
  Tests: 18 retired legacy tests replaced by retirement/invariant coverage;
  backend 279 passed, frontend build and repository gate OK. No hardware, CAN or
  DDS validation. `docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md` /
  `.json`.
- Simulation-only execution path (T12-A, 2026-12-03): the Mock execution path is
  decoupled from the legacy switch; a mock task and pose run without
  `ARMPI_MODE=legacy`, and the tests prove simulation does not call the hardware
  adapter. Tests: `backend/tests/test_simulation_decoupling.py`.
- PiPER overview camera feeds and consolidated profile (2026-12-03): the
  overview page carries the two camera feeds; the full device profile moves
  after diagnostics in the catalog/workspace order, and the profile/teach pages
  are updated to match.

### Removed

- Independent camera preview relay (2026-12-03): the relay added the same day
  (`backend/app/adapters/camera_preview.py`, its routes/config/tests and
  `docs/CAMERA_PREVIEW.md`) is removed again. The Studio does not open or
  preview the PiPER cameras directly; the perception producer owns the cameras.

### Round 2 (2026-12-08)

#### Security

- Cookie-authenticated unsafe requests and WebSockets require a valid
  same-origin `Origin` (or an explicit `JCHENG_STUDIO_ALLOWED_ORIGINS` entry
  for a trusted reverse proxy). Missing, malformed and foreign Origins are
  rejected. Header-authenticated scripts are exempt because a cross-site page
  cannot set `X-Armpi-Token`. Wildcards are rejected.
- The frontend dependency advisories were resolved by PR #51 (merged as
  `2e6c8bb`): react-router-dom 7.18.7, zod 4.6.6, vite 6.4.6, vitest 4.1.12,
  esbuild 0.25.12 via Vite 6, tinypool removed via Vitest 4. A post-merge
  re-read shows 0 open Dependabot alerts and 0 npm audit vulnerabilities. Not
  deployed.

#### Fixed

- `NOT_CONFIGURED` capture absence no longer admits a replay. It blocks with
  `REPLAY_CAPTURE_UNCONFIGURED` unless the deployment explicitly sets
  `JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer` and a written
  attestation; any unrecognized capture state is `UNKNOWN`. Status exposes the
  policy and attestation presence.
- Active `SUBMITTING`/`RUNNING` operations cannot be recovered or released;
  recovery accepts only `OUTCOME_UNKNOWN`. Recover, release and execute
  transitions use SQL compare-and-set plus a per-service operation lock, and
  the execute/preview/operation locks are initialized eagerly on every service
  path. Duplicate recovery, concurrent release and late results are covered.
- Preview TTL uses the monotonic clock, so a wall-clock jump cannot extend or
  prematurely expire a preview.

#### Changed

- The actual replay command is validated against the exact vendored
  `jcheng-interfaces` v0.9.0 `MotionCommand` schema before any lease or
  dispatch. The current command is not schema-valid (missing per-point
  velocities/accelerations and an extra `holder` field), so replay
  `validate`/`execute` refuse with `REPLAY_CONTRACT_INVALID`. No zero filling
  or motion-semantic change was made; execution stays unavailable until the
  cross-repository contract decision (ST-23) and hardware acceptance.

### Round 3 targeted closure (2026-12-08)

#### Fixed

- Replay `validate` now builds and validates the command shape **before** any
  lease write. An invalid command makes no `POST /v1/leases`, no
  `DELETE /v1/leases/{id}` and no motion `validate`/`execute` call; only the
  read-only contract lookup is allowed. `execute` keeps the same rule.
- Origin comparison uses the full `(scheme, host, effective port)` tuple:
  HTTP/HTTPS scheme mismatch is rejected, default ports 80/443 are equivalent,
  WS/WSS requests normalize to HTTP/HTTPS, and path/query/fragment/userinfo
  Origins are invalid. `Sec-Fetch-Site: cross-site` vetoes even an allowlisted
  Origin. Header-token scripts remain exempt from the cookie Origin rule.
- Replay state-machine tests use an explicit `schema_valid_command` fixture;
  the real builder is exercised by dedicated refusal tests and is not replaced
  by an autouse double.

#### Changed

- Added `docs/operations/ST-23-CONTRACT-DECISION.md`: read-only comparison of
  the v0.9.0 schema, Studio builder and System parser/safety/holder path, with
  options, migration impact and a minimal cross-repo test list. Replay remains
  refused; no contract, gateway or motion semantics were changed.

## [0.11.0] — 2026-12-03

### Fixed

- Fail closed on an unknown device state and serialize switching (2026-12-02):
  a device switch now fails closed when the active console's state cannot be
  read, concurrent switches are serialized so two devices cannot become active
  at once, and the identity/status/WebSocket gaps around a switch are closed.
  The replay-status validation was split to keep the complexity budget. No
  device, lease or motion authority is added.
- Latched stop stays read-only, not degraded (2026-12-02): a reachable,
  authenticated gateway with a matching contract and fresh measured state but
  a latched safety stop is now `read_only` with the stop state in the detail
  (`STOP_LATCHED`/`FAULT`) instead of degrading binding, capability and
  function surfaces; intent functions are blocked with the safety reason.
  `_safety_block` only treats an authenticated, contract-matched, fresh probe
  as safety-blocked. No hardware access.
- PiPER X verification presentation (2026-12-02): the catalog, README and
  device pages no longer say "no local hardware / all limits unmeasured". The
  measured zero, small-range tracking and close travel are shown with their
  evidence dates; joint extremes and full gripper travel/force stay
  unmeasured, `joint_limits.verified` stays `false`, `platform_status` stays
  `experimental`, and AR5/Playwright/legacy stay Unverified. The studio CI row
  is Verified (run 46828699624) and the 2026-11-26 migration table is marked as
  a port snapshot.
- Adapter default imports (2026-12-02): `Truth` and `Validity` are imported
  where adapter defaults use them, fixing a startup `NameError` on the default
  path. No behaviour change.

### Added

- Adopted `jcheng-interfaces` v0.8.0 (2026-12-02): the capability manifest,
  contract test, gateway adapter expectation and the intent contract tuple
  (`minor: 8`) move to `>=0.8,<0.9` and the v0.8.0 contract hash. v0.8.0 adds
  `ControlLease.generation`, `SafetyState.safety_generation`/`stop_kind` and
  `LEASE_GENERATION_STALE`. The Studio only transports the fields; no runtime
  change. A stop or reset invalidates older leases, so an intent after a reset
  needs a freshly requested lease.
- Adopted `jcheng-interfaces` v0.7.0 (2026-12-02): the capability manifest,
  contract test and backend gateway adapter expectation move to `>=0.7,<0.8`
  and the v0.7.0 contract hash. v0.7.0 adds the `SERVO` kind and the optional
  `ethernet_arm` backend control-mode/impedance fields; no runtime change for
  Studio.
- Adopted `jcheng-interfaces` v0.6.0 (2026-12-01): the capability manifest,
  contract test and backend gateway adapter expectation move to `>=0.6,<0.7`
  and the v0.6.0 contract hash. v0.6.0 adds the `ethernet_arm` kind to
  `robot-profile.v2`; no other IDL or behaviour change. The deployed PiPER
  gateway still reports v0.3.0 and needs migration or an explicit hash override.
- **M4 supervised hardware acceptance (2026-12-01).** One owner-authorized
  Studio `JOINT_STEP` (`joint1` +0.03 rad / 3.0 s) ran on the real Orin
  gateway with a Studio-requested short-lived lease (`lease-52f8bce1e81b`) and
  the system limits/stop latch active: `COMPLETED`, bus verified, and the
  system gateway wrote its own `motion` evidence record
  (`ev-8a2ab07f38b6`, the deployed `record_motion` fix). The arm stayed inside
  the envelope and was disarmed. The stop latch was armed but not triggered.
  Evidence: `evidence/20261201_piper_m4/`.
- Adopted `jcheng-interfaces` v0.5.0 (2026-11-30): the capability manifest,
  contract test and backend gateway adapter expectation move to
  `>=0.5,<0.6` and the v0.5.0 contract hash. The docs record that the deployed
  PiPER gateway must be migrated before the default handshake is used, or an
  explicit hash override is required. No runtime surface change.
- PiPER X registered poses (2026-11-30): the joints/limits surface lists the
  catalog's named `poses` — 起始位姿 from the 2026-11-29 R38 small-range
  calibration start pose, and 视野垂直位 from the first waypoint of the
  2026-11-30 wrist hand-eye trajectory — with per-joint degrees, the source and
  a `verified` flag that means the values come from a hardware measurement or
  a completed hardware execution. Each pose has an **到达** action:
  `POST /api/piper/replay/poses/{id}/plan` reads the live measured state and
  stores a two-point trajectory to the pose (≤3 deg/s, ≥2 s, firmware envelope
  checked), then the execute surface opens with that trajectory selected. The
  click commands nothing: preview, the operator's lease and the confirmation
  phrase still gate execution, and the page never moves the arm itself.
  The first supervised arrival ran on 2026-11-30: 视野垂直位, 2 points,
  25.0 s, `COMPLETED` with `bus verified final target` and ≤0.08 deg final
  error, then the lease was released and the supervisor disarmed. Evidence:
  `evidence/20261130_piper_pose_arrival/`.
- PiPER X physical stop measurement (2026-11-30): a supervised 8 s smoke
  replay was stopped in flight at +3.0 s through the Studio stop proxy. The
  system latched `STOP_LATCHED` (23 ms HTTP), the replay returned `ABORTED` /
  `SAFETY_STOP_LATCHED`, and the firmware went to emergency_stop/standby. The
  unbraked arm moved after the stop (max j2 −10.3°, j3 +6.6°, j4 +15.1° within
  0.5 s; final j2 < 0, j3 > 0, outside the envelope), confirming that a
  software stop is not a hold or an e-stop. One vendor resume frame
  (`0x150 emergency_stop=0x02`, no joint target) cleared the emergency stop
  with no other writer; the arm is in standby outside the envelope. The
  ABORTED result still reports zeros in `measured_positions` and the gateway
  evidence JSONL is still empty. Evidence:
  `evidence/20261130_piper_stop_measurement/`.
- First real PiPER capture session (2026-11-30): `start_capture.sh` started
  the operator service, tunnel and Studio; the surface connected the follower
  and both cameras, recorded a 63.6 s episode (1854 frames, 29.95 Hz) plus a
  2 s exclusion-test episode, stored a note edit and the exclusion, and
  converted to `training/piper_20261130_172350_train_20261130_173109`
  (`kept_episodes [0]`, `excluded_episodes [1]`, 1 episode / 1854 frames /
  30 fps). It is a surface validation, not training data. Evidence:
  `evidence/20261130_piper_capture_session/`.
- Real teach-episode replay (2026-11-29): `tools/piper/export_episode.py` can
  read the follower's `observation.state`, unnormalize the capture stack's
  `m100_100` values with the plugin calibration, select a frame window,
  time-scale it, and prepend a slow transition from the measured start pose.
  The first EP50 商品整理 segment (20 points, 24.0 s, 3 deg/s) was previewed and
  executed through the router: `COMPLETED`, bus verified, ≤0.14 deg final
  error, leader tx unchanged. Evidence: `evidence/20261129_piper_teach_replay/`
  and `jcheng-system/e2e/reports/20261129_piper_teach_replay/`.
- Device-first console (2026-11-28): `configs/devices/catalog.yaml` is a
  Studio-owned projection of the `jcheng-devices` registry; `GET /api/devices`
  and `GET /api/devices/{device_id}` resolve per-device binding and
  per-function availability; the SPA opens on a device picker and renders a
  workspace per device. Registered devices are `hiwonder.armpi-ultra`
  (Frozen), `agilex.piper-x` (Experimental admission scaffold; P3a/P3b/P3c
  surfaces planned) and `rokae.ar5` (Planned, P4 identity gate).
- `ARMPI_DEVICE` selects the one device the backend binds. An unknown value
  fails startup with the registered device ids; the picker changes the view,
  not the runtime binding.
- PiPER X workspace pages: overview, joints/limits, device profile,
  read-only `/v1` diagnostics, and phase-labelled teach/replay/execute
  placeholders. No PiPER X runtime exists in this repository; read surfaces
  report `not_configured` until `jcheng-system` implements P2/P3.
- `backend/tests/test_devices.py`: catalog loading, the three registered
  devices, status resolution, the unbound workspace, the active PiPER X
  `not_configured` path and malformed-catalog rejection.
- `docs/DEVICE_WORKSPACES.md`: catalog schema, status rules, binding model,
  routes, failure semantics and known gaps.
- Always-visible capability registry: `GET /api/capabilities` and the
  `/capabilities` page list 19 pages/integrations/data sources with a live
  status (`available`, `read_only`, `degraded`, `not_configured`, `blocked`,
  `offline`). The list shape never changes when a dependency is missing, so an
  operator can always see what the console can do and why a feature is not
  ready.
- Offline demo mode: `tools/studio/start_studio.sh --demo` / `ARMPI_DEMO=1`
  runs the mock adapter with an explicit DEMO banner and an `/api/health`
  `demo` flag. It requires mock mode and never executes motion.
- The capability page falls back to a static catalog when the backend is
  unreachable, so every surface stays visible even with no API.
- `ARMPI_ENABLE_LEGACY_MOTION` (default `false`) and `ARMPI_SYSTEM_INTENT`
  (default `false`), plus `ARMPI_MODE=legacy` validation. Legacy motion needs
  both `ARMPI_MODE=legacy` and `ARMPI_ENABLE_LEGACY_MOTION=1`; system intent
  needs hardware mode plus the opt-in. `Settings.startup_warnings` records
  non-fatal startup findings.
- `backend/app/legacy_motion.py` isolates the deprecated gateway paths and the
  410 response factory; `backend/app/system_intent.py` holds the shared
  hardware/opt-in intent gate.
- `backend/tests/test_legacy_motion_disabled.py`: 12 tests covering the 410
  defaults, the no-adapter guarantee, intent refusal, the system stop proxy,
  the double switch, the mock/v1 guard, and a static scan that no default
  module names `/motion/dispatch`.

### Changed

- **M2b joint step verified on the real PiPER gateway (2026-12-01).** One
  supervised `JOINT_STEP` (3.0 s, j1 +0.05 rad, below the 0.08 rad start
  window) ran through the Diagnostics intent path with a Studio-requested
  lease: `COMPLETED`, `bus verified final target`, the lease released, final
  joint error 0.10°. The run also exercised the system `JOINT_STEP` executor
  and its new start clamp: a start just outside the profile (j2 < 0, j3 > 0)
  had produced a 0.56° deviation on the first attempt. Evidence:
  `evidence/20261201_piper_m2b_step/`.
- **M2b joint/gripper intent requests its own short-lived system lease
  (2026-11-30).** The Diagnostics intent panel no longer requires the operator
  to paste a system lease ID. With no `lease_id`, the Studio requests an `arm`
  (joint step) or `gripper` lease from the system gateway (`POST /v1/leases`,
  holder `ARMPI_LEASE_HOLDER`, default `jcheng-studio`) and releases it in a
  `finally` block, including after a rejection or an unknown outcome. The
  deadman is sized to the bounded command (duration + 20 s, min 10 s, max
  60 s). An explicit lease id and optional `holder` still win. The authorized
  session gate, contract check, limits and stop latch are unchanged; the system
  layer remains the only lease issuer/validator. Tests:
  `backend/tests/test_gateway_v1_intent.py`.
- **PiPER replay requests its own short-lived system lease (2026-11-30).** The
  replay surface no longer asks the operator to type a lease id and holder.
  A `validate` or `execute` call without an explicit pair requests an `arm`
  lease from the system gateway (`POST /v1/leases`, holder
  `JCHENG_PIPER_LEASE_HOLDER`, default `jcheng-studio`) and releases it in a
  `finally` block (`DELETE /v1/leases/{id}`), including after a rejection or an
  unknown outcome. The preview lease uses a 10 s deadman / 30 s TTL; the
  execute lease sizes its deadman to the trajectory duration + 20 s (≤60 s) so
  the arbiter's post-motion check still sees a live lease. A conflicting lease
  at the same priority is reported as `LEASE_CONFLICT`, not preempted. An
  explicit operator-supplied pair still wins (headless tools). The system
  layer remains the only lease issuer/validator and still applies limits,
  deadman and the stop latch. Tests: `backend/tests/test_piper_replay.py`.
  Verified on the real Orin gateway on 2026-11-30 with one supervised 8 s
  smoke: `COMPLETED`, bus verified, every lease acquired and released by the
  Studio, and a `DISARMED` validate rejected without a leftover lease. A
  competing-lease conflict stays L2 (mock). Evidence:
  `evidence/20261130_piper_auto_lease/`.
- **PiPER replay executes in one click (2026-11-30, owner decision).** The
  execute surface no longer asks the operator to type the confirmation phrase
  or tick a checklist: **执行回放** calls the system `validate` and, only on
  approval, immediately submits `execute`. The preview token still binds the
  trajectory hash, lease and holder, and the Studio passes the system-issued
  phrase internally; the system layer still enforces lease, deadman, limits,
  start pose and the stop latch. The physical e-stop is planned but not
  installed, so the stop button and the power cutoff must be in place before
  the click. Evidence: [`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md).
- The PiPER replay surface merged into the joints surface (2026-11-30):
  `/devices/agilex.piper-x/joints` carries the registered limits and poses plus
  the trajectory store and the one-click execute panel. The old `/execute`
  route redirects there and keeps `?trajectory=`; the catalog no longer
  registers a separate `execute` function, and 到达 selects the planned
  trajectory in the panel instead of navigating to another page.
- The SPA root `/` is now the device picker, and the console pages live under
  `/devices/<device-id>/<surface>`. The old top-level paths (`/capabilities`,
  `/joints`, `/teleop`, `/task`, `/diagnostics`, `/trajectory`,
  `/experiments`, `/visual`, `/events`, `/settings`) redirect to the ArmPi
  workspace, so existing bookmarks and operator runners keep working.
- **Legacy motion is default-disabled.** `POST /api/motion/execute`,
  `POST /api/chassis/pulse` and `POST /api/motion/stop` answer `410 Gone`
  (`LEGACY_MOTION_DISABLED`) with a migration hint unless the deprecated
  double switch is set. The block is enforced again in `MotionOperations` and
  `HardwareAdapter`, so direct service/adapter calls are refused too. This is
  default-disable and isolation, not deletion.
- **The Studio has no independent motion lease authority.** The local
  `LeaseManager` is a UI concurrency lock only: `POST /api/control/acquire`
  reports `authority: "ui_concurrency_lock"` and
  `motion_authorization: false`, and motion never checks it. The safety report
  shows the same check as advisory (`blocking: false`). Motion requests only
  validate and forward the operator's System-issued `lease_id`; the system
  layer owns the check.
- **The deprecated legacy mode is operator-only, not system-authorized.** The
  frozen gateway has no lease validator, so a non-empty `lease_id` is accepted
  as an opaque operator reference and only recorded; it is not a safety or
  authorization guarantee and must not be described as safe or used for normal
  robot operation. An empty or whitespace-only `lease_id` on the legacy
  execute/chassis endpoints is now rejected locally with HTTP `400`
  (`BAD_REQUEST`) before any adapter call (previously the schema returned 422),
  and no `Dispatched` event is written. The path is scheduled for removal and
  tracked by the formal boundary waiver `B4 studio legacy_motion.py` (expiry +
  removal owner).
- `/api/session/intent/joint|gripper` are hardware-only and opt-in. Outside
  `ARMPI_MODE=hardware` they answer `409 SYSTEM_INTENT_REQUIRES_HARDWARE`; with
  `ARMPI_SYSTEM_INTENT` unset they answer `403 SYSTEM_INTENT_DISABLED`. The
  single stop remains `POST /api/teleop/stop` → system `/v1/motion/stop`.
- A mock process can no longer reach a real system gateway: `ARMPI_MODE=mock`
  with `ARMPI_GATEWAY_V1_URL`/`ARMPI_GATEWAY_V1_TOKEN` clears both, disables
  the system stop and logs a warning at startup.
- `/api/capabilities` tells the truth about the new default: in mock/hardware
  mode the joints/task/motion rows are `read_only` because legacy motion is
  disabled, instead of claiming a complete mock execution surface.
- `/api/health` reports `demo`; backend suite is now 222 tests. Mode-dependent
  sections stay rendered: mock fault injection and the `/v1` diagnostics card
  remain visible in hardware mode with a disabled state and a reason.

### Fixed

- **M2b intent contract tuple (2026-12-01).** The intent command now carries
  the adopted `v0.5.0` tuple (`0.5.0`) instead of the stale `0.1.0`. The
  gateway compares major + hash only, so the 2026-12-01 real step passed with
  the stale minor/patch. Test: `test_joint_intent_validates_and_executes`.
- **Lease held on an unknown execute outcome (2026-12-01).** When a replay or
  M2b execute call fails in **transport** (timeout/unreachable), the Studio no
  longer releases its auto lease. Releasing it while the system may still be
  executing trips the executor's per-frame lease gate and its no-feedback
  quick stop, which can leave the unbraked arm outside the envelope (the
  2026-11-30 timeout incident). The executor refreshes the deadman per frame,
  so the bounded, already-validated command finishes on the held lease; the
  lease then expires by TTL, and the next Studio call releases it before
  acquiring a new one. Rejections and terminal results still release
  immediately. Tests: `test_piper_replay.py`,
  `test_gateway_v1_intent.py`.
- **M2b execute timeout (2026-11-30, first real step):** the intent client used
  a fixed 2 s timeout for the synchronous `/v1/motion/execute` call. A 3.0 s
  `JOINT_STEP` on the real PiPER gateway hit that timeout mid-motion; the
  Studio then released the lease in its `finally` block, the executor's
  per-frame lease gate rejected the next frame and took the no-feedback
  `piper_quick_stop` path. The firmware went to emergency_stop/standby and the
  unbraked arm sagged outside the envelope (j2 < 0, j3 > 0). The execute
  timeout is now `max(timeout_s, duration_s + 10 s)`, mirroring the replay
  client. Tests: `backend/tests/test_gateway_v1_intent.py`. The arm needs a
  physical reposition and the vendor resume frame before any new move.
- `tools/studio/start_capture.sh`: the default `ORIN_HOST` included `:22`, which
  ssh treated as a hostname and rejected in the first real capture run. The
  default is now `user@host` with `ORIN_SSH_PORT` (default 22) passed as
  `ssh -p`; a legacy `user@host:port` value is split for compatibility.

### Tests

- The existing suites were updated to the new behavior, not weakened.
  `test_api.py` explicitly opts into the deprecated runner and asserts that the
  operator lease is recorded; the original `GATE_REJECTED` refusal is retained
  by `test_hardware_mode_gate_still_rejects_with_legacy_enabled` and by
  `test_hardware_motion.py`. `test_capabilities.py` changes `available` to
  `read_only` and adds a detail assertion. The task/pose/hardware tests only
  opt into the deprecated runner; their original assertions are unchanged.
  No safety, refusal or dispatch assertion was removed.
- New coverage: `test_legacy_empty_lease_is_rejected_and_never_dispatched`
  proves an empty/whitespace legacy lease is rejected with 400/403, the adapter
  is never called, and no `Dispatched` event exists. The default-disabled,
  intent-gate, system-stop, double-switch, mock/v1-guard and static
  `/motion/dispatch` assertions remain in
  `backend/tests/test_legacy_motion_disabled.py`.

### Deprecated

- The frozen pre-ecosystem motion transport (`/motion/dispatch`,
  `/chassis/pulse`, legacy `/motion/stop`) and the three legacy HTTP
  endpoints. They remain for the migration window only, are default-disabled,
  and must not be used by new features or by `capability.yaml`.

### Not included

- No legacy class, module or endpoint was deleted or moved in this pass; only
  the default path, the empty-lease rejection, the authority and the
  documentation changed.
- The formal `.github/boundary-waivers.yaml` entry (`B4 studio legacy_motion.py`,
  expiry + removal owner) is added by the QA follow-up. This pass keeps the code
  default-disabled and does not move it.
- No system, mobile or interface change; no hardware session; no robot
  connection.

## [0.10.0] — 2026-11-29

### Added

- Device console router: `configs/consoles.yaml`, `backend/app/console_config.py`
  and `backend/app/router.py`. One SPA serves one active logical console per
  device; each console is a separate Studio backend built with
  `create_app(serve_frontend=False)` and its own `RobotService`, state, DB and
  safety gate. The router proxies `/api`, WebSockets and MJPEG to the active
  console and exposes `GET /api/consoles` and `POST /api/active-device`.
- Guarded switching: a switch is refused while the current console reports an
  active local UI lease, an active system motion or a latched stop; a
  motion-capable or capture console requires explicit confirmation. A switch
  changes the logical console, not a process and not a device binding.
- PiPER capture/replay writer guard: the replay status exposes
  `capture_connected`, `ready` is false while the capture service is connected,
  and `execute` refuses with `REPLAY_CAPTURE_CONNECTED`. The capture service and
  the system gateway never write `can_follower1` from this console at once.
- Frontend device picker/workspace activation (`api.consoles`,
  `api.activateDevice`), a switching state, per-card switch actions and a
  capture-connected warning on the replay page.
- `tools/studio/start_studio.sh --router`; the capture stack starts the router
  with `agilex.piper-x` as the initial console. A single-device
  `app.main:create_app` console remains available for focused deployments.
- `backend/tests/test_console_router.py` (forwarded catalog/devices, switch,
  unknown console, confirmation, busy lease, WebSocket proxy, config rejection)
  and the capture-writer guard test.
- PiPER X capture (teach) surface: `backend/app/adapters/capture_web.py` is a
  loopback-only client for the operator capture service with a shared token.
  The `/devices/agilex.piper-x/teach` page shows two MJPEG previews, starts and
  stops episodes, edits task/note fields, excludes an episode from export and
  triggers the training-dataset conversion. Studio opens no camera, CAN bus or
  DDS domain; the capture service owns the cameras and the follower channel.
  `docs/CAPTURE.md` records the operator-side contract. Tests:
  `backend/tests/test_capture_web.py`. No real capture session is recorded;
  the service was exercised with `--dry-run` only.
- `tools/studio/start_capture.sh`: starts the capture service on the Orin in
  tmux, opens the loopback SSH tunnel with a 0600 token file and starts a
  capture-wired Studio (console router, `agilex.piper-x` initial console). It
  refuses ports owned by another service (8080 is the llama-server), reuses
  only a capture-configured Studio, and stops through `/api/quit` with an
  optional convert override. `--restart-studio` replaces this repository's own
  uvicorn process only. Operator-run; no automated test.

### Changed

- `create_app` accepts `serve_frontend`/`cors` for child consoles and wires the
  capture client into the replay guard.
- Version `0.10.0`. No schema, interface contract, DDS, device, executor or
  motion-authority change. The router is HTTP/ASGI only; every child remains an
  observer and the system layer remains the sole motion authority.

## [0.9.0] — 2026-11-29

### Added

- PiPER X replay surface at `/devices/agilex.piper-x/execute`: the operator
  selects a gateway-registered `JOINT_TRAJECTORY`, previews it through the
  system `validate` intent, and executes it with a system-issued lease id and
  holder. The Studio forwards intent only; it never acquires or holds a lease
  and never opens CAN or DDS. A preview token binds the approved trajectory
  hash, lease and holder, and the execute call requires the printed
  confirmation phrase.
- `backend/app/adapters/piper_replay.py` (loopback HTTP client with two motion
  intents and no lease method), `backend/app/application/piper_replay_ops.py`
  and `GET /api/piper/replay/status|trajectories`,
  `POST /api/piper/replay/validate|execute`.
- `ARMPI_PIPER_REPLAY=1` (hardware only, requires the `/v1` URL/token) and
  `JCHENG_PIPER_REPLAY_TIMEOUT_S`; enabling replay also enables the existing
  system stop proxy so a stop stays reachable.
- `backend/tests/test_piper_replay.py`: mock gateway status, trajectory
  listing, validate/execute, preview-token enforcement, confirmation mismatch,
  UNKNOWN result and the no-`/v1/leases` assertion.
- `docs/PIPER_REPLAY.md`, the available PiPER `execute` catalog function and
  status resolution for a motion-capable gateway.

### Verified

- First supervised PiPER replay through the Studio (2026-11-29): the 8 s
  smoke plan completed with a bus-confirmed pose (follower tx +493, leader
  unchanged) and a system stop aborted an in-flight replay with a 9 ms HTTP
  latency and the safety latch. Status **Partially verified**: the physical
  stop is unverified; the post-stop pose (j2 -2.04 deg, j3 +1.80 deg) left the
  firmware envelope, so the arm must be physically repositioned before another
  CAN move. Evidence:
  `jcheng-system/e2e/reports/20261129_piper_replay/`.
- The session also found that the merged executor reports all-zero
  `measured_positions` on ABORTED and leaves the gateway evidence JSONL empty;
  use `/v1/state` for the truth. A 1000 ms lease deadman was too short for the
  UI flow; the CLI default is now 30 s.

### Changed

- An active PiPER X workspace with the replay surface enabled reports its
  `execute` function as `available`; with replay disabled it reports
  `not_configured`; an unreachable gateway stays `degraded`. The `teach`
  surface now reports `available` when `JCHENG_CAPTURE_URL` is configured.

## [0.8.0] — 2026-11-26

### Added

- Teleop panel (ecosystem M5) at `/teleop`: polls the read-only
  `jcheng.teleop.status.v1` payload through `GET /api/teleop/status` and shows
  phase, input age, deadman, mode, profile/contract hashes, hashed lease ref
  and capture counters. A missing, unreachable, invalid or >1 s old sample is
  rendered **degraded**, never ready.
- The Studio's single system write: `POST /api/teleop/stop` proxies
  `POST /v1/motion/stop` on the system gateway (Bearer token held by the
  backend). It latches the system software stop, requires no Studio lease and
  never calls the local motion adapter. It is opt-in via `ARMPI_SYSTEM_STOP=1`
  and loopback-only; both URLs are validated as loopback.
- `backend/app/adapters/teleop_status.py`, `system_stop.py`, `loopback.py`,
  `application/teleop_ops.py`, `backend/tests/test_teleop_panel.py` (10 tests),
  `docs/TELEOP_PANEL.md`.
- `frontend/vitest.config.ts` keeps Playwright `e2e/*.spec.ts` out of
  `npm test`; previously `vitest run` tried to collect them and failed.

### Changed

- Version 0.8.0. Backend tests: 201 passed; frontend `tsc -b && vite build`
  and `npm test` pass (no unit suites).
- `docs/GATEWAY_V1.md` distinguishes the read-only `/v1` intent client (still
  no lease/stop) from the dedicated system-stop proxy added for the panel.

### Not included

- Browser Playwright E2E for the panel and a live gateway run in CI.
- Any Studio lease acquisition, motion execution or hardware session.

## [0.7.0] — 2026-11-26

### Added

- M3 offline session replay (`backend/app/analysis/session_replay.py`): a
  provenance-labelled analysis of one M2a session record and its M2b intent
  events.
- Commanded and gateway-reported measured values are separate fields; a joint
  delta is computed only for a COMPLETED step and only when the session
  recorded `joint_order` in calibration. Gripper measured position is marked
  unavailable instead of guessed.
- `GET /api/session/{id}/analysis` and `/analysis/export`; the export carries
  studio version/commit, contract hash and calibration, and an analysis hash.
- Diagnostics “会话回放 · M3” card: choose a session, analyze, inspect the
  `commanded`/`measured` table and export the hashed analysis.
- New sessions record `joint_order`/`gripper_joint` in calibration so a later
  replay is self-contained.
- `backend/tests/test_session_replay.py` (4 tests); `evidence/20261126_replay/`.

### Changed

- Version 0.7.0. Backend suite: 191 passed.
- M3 replay is offline: no gateway, robot or device is contacted.

### Not included

- A bus re-read by the Studio; `measured` remains the gateway MotionResult.
- A gripper measured delta; the result does not carry it.
- Hardware acceptance (M4).

## [0.6.0] — 2026-11-26

### Added

- M2b intent client (`backend/app/adapters/gateway_v1_intent.py`): one
  `JOINT_STEP` or `GRIPPER` command through `/v1/motion/validate` and
  `/v1/motion/execute`. It has no lease acquisition/release and no stop method.
- `POST /api/session/intent/joint` and `/api/session/intent/gripper`, gated by
  an authorized M2a session and an **operator-supplied system lease**.
- Diagnostics intent panel: lease ID, joint/gripper target, validate + execute,
  and validation/result display.
- Intent events in the session record: `intent_requested`, `intent_rejected`,
  `intent_executed`, `intent_unknown`; actions are populated from them.
- Eight intent tests: unauthorized refusal, joint/gripper payloads,
  validation rejection, missing lease, UNKNOWN degradation, missing gateway and
  no lease/stop methods.
- `evidence/20261126_intent/`.

### Changed

- Version 0.6.0. Backend suite: 187 passed.
- `capability.yaml` declares `scopes: ["arm", "gripper"]` as **intent scopes**;
  `class: observer` and `requires_lease: true` remain. The system layer owns
  the lease and the only motion entry.
- The Studio never calls `/v1/leases`; the operator obtains the lease from the
  system layer and pastes it into the console.

### Not included

- A lease-acquisition UI or a Studio-held lease.
- Hardware validation; the intent path is tested against a mock gateway only.

## [0.5.0] — 2026-11-26

### Added

- M2a operator-session store (`backend/app/sessions/store.py`): SQLite outside
  the repository, append-only events, one active session, a SHA-256 seal and a
  self-describing JSON export.
- Authorization gate over the read-only `/v1` status: configured, reachable,
  authenticated, contract-matching, fresh and not stop-latched; a failed check
  degrades the session and refuses authorization.
- Session API: `POST /api/session/open`, `/authorize`, `/degrade`, `/close`;
  `GET /current`, `/list`, `/{id}`, `/{id}/export`.
- Diagnostics session card: open, authorize, degrade, close/seal and export.
- Seven session tests: lifecycle, conflict, authorization refusal, seal/export,
  tamper detection, token/URL redaction and restart-close.
- `evidence/20261126_sessions/`.

### Changed

- Version 0.5.0. Backend suite: 179 passed.
- `docs/SESSIONS.md` is frozen at `schema_version: 1` with the M2a storage and
  API choices recorded.
- A backend restart closes a session left active (first session access).

### Not included

- M2b joint/gripper intent through the `/v1` lease/validate/execute path.
- Any lease or motion authority; the Studio still never holds one.

## [0.4.0] — 2026-11-26

### Added

- Read-only `/v1/ws/state` WebSocket client
  (`backend/app/adapters/gateway_v1_stream.py`) using the `websockets` sync API:
  one subscription receives `hello` then `state`/`safety` envelopes, validates
  `jcheng-ws.v1.json`, requires `hello` first and reconnects with bounded
  backoff. No POST, lease, motion or stop method.
- `GET /api/gateway/v1/stream` and a "流探测" action on the Diagnostics
  "Gateway v1" card.
- Eight mock-WebSocket tests and a loopback interop run against the real
  `jcheng-system` read-only gateway (`c036fe4`), which now serves
  `/v1/ws/state`.
- `evidence/20261126_gateway_ws/`.

### Changed

- Version 0.4.0. Backend suite: 172 passed.
- `websockets==17.4` is an explicit backend dependency.

### Not included

- Persistent session recording of the stream; the probe is deliberately short.
- Lease, motion intent or any write path; the console remains read-only.

## [0.3.0] — 2026-11-26

### Added

- Read-only `/v1` gateway client (`backend/app/adapters/gateway_v1.py`):
  `GET /v1/health`, `/v1/contract`, `/v1/state` and `/v1/safety` over HTTP,
  Bearer authentication, contract-hash pinning and fail-closed diagnostics.
  It has no POST, lease, motion, arm, disarm or stop method.
- `GET /api/gateway/v1/status` and a "Gateway v1 · 只读诊断" card on the
  Diagnostics page.
- Nine mock-gateway tests covering unauthenticated health, Bearer enforcement,
  contract mismatch, missing token, unreachable gateway, the absence of
  mutation methods, the status route and hash/manifest agreement.
- `docs/GATEWAY_V1.md` and `evidence/20261126_gateway_v1/`.

### Changed

- Version 0.3.0. `capability.yaml` now declares `safety.class: observer`
  (read-only HTTP) with an empty scope list and `hardware_access: none`.
- Backend suite: 164 passed. The ported legacy adapter and runners remain
  transitional and disabled by default.

### Not included

- The `/v1` WebSocket subscription (M1b).
- Any `/v1` lease or motion intent; the console remains read-only.

## [0.2.0] — 2026-11-26

### Added

- Ported the frozen ArmPi Debug Studio console from
  `jcheng-manipulation` (`a08b8b6`, 2026-11-26 working tree):
  FastAPI backend, React/TypeScript UI, joint/takeover/visual configs, the
  2026-11-18 hand-eye calibration, operator runners and the G1–G8.1 records.
- Ported `packages/jcheng_core` (`jcheng_stats`, `jcheng_vision`), the shared
  pure-Python statistics and point-cloud primitives required by the
  experiment and task paths.
- Backend test surface: 154 passed; the mock, safety, pose and task
  paths run without ROS, a gateway or a device.
- Frontend production build (`tsc -b && vite build`).
- Project-authored kinematic fixture for the visual-workbench tests; the
  vendor-derived URDF is not shipped and is read only from `ARMPI_URDF_PATH`.
- Loopback-only console launcher (`tools/studio/start_studio.sh`) that stores
  its database and log under `~/.local/state/armpi-studio/`, reads a token only
  from an environment variable or a `0600` file, and never uses SSH or ROS.
- Migration record (`docs/MIGRATION.md`) and legacy document index
  (`docs/legacy/README.md`) with links to the baseline repository.
- CI jobs `console-tests` and `frontend-build`, alongside `studio-gate`.

### Changed

- Version 0.2.0. The admission manifest keeps `hardware_access: none`, an
  empty ROS runtime surface and the v0.1.0 contract hash.
- Vendor device and topic labels in mock/adapters were replaced with neutral
  `mock://` and `gateway-*` names; the no-hardware static scan covers the whole
  tree.
- The capstone README, Chinese README, roadmap and acceptance report now
  describe the ported console and its offline verification, not the
  admission-only scaffold.

### Not included

- `armpi-debug-studio/ros2_gateway/` — a ROS 2/DDS L2 gateway; it stays in the
  frozen baseline and is not copied into this L4 repository.
- `data/studio.db` — runtime event data; session databases stay outside git.
- Hardware evidence bundles and the vendor-derived URDF/xacro.
- Gateway-coupled converters (`build_g5_dataset.py`,
  `export_gateway_motion_config.py`); they import the legacy gateway and stay
  with it.

## [0.1.0] — 2026-11-26

### Added

- Initial repository scaffold: bilingual documentation set, admission manifest,
  repository gate, no-hardware/no-DDS static scan and `studio-gate` CI.
- Operator-console boundary for the ArmPi Debug Studio's ecosystem home:
  gateway HTTP/WS only, no DDS domain, no device access, no motion execution.
- Session, authorization and evidence rules for future operator sessions
  (`docs/SESSIONS.md`), proposed until M2.
- Organization documentation set: `README.md`, `README.zh-CN.md`, `ROADMAP.md`,
  `ACCEPTANCE.md` and this changelog.
