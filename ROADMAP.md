# jcheng-studio roadmap

> Status: **v1.0.1 candidate** (main pins `jcheng-interfaces` v0.9.0) as of 2027-01-01: a dependency security
> update for the shared-review scanner on top of v1.0.0. The v0.11.0 release notes below are historical. The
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
> is planned but not installed. 2026-12-01 records the M4 supervised hardware
> acceptance: one authorized Studio `JOINT_STEP` with a Studio-requested lease,
> the system limits and stop latch active, a bus-verified `COMPLETED`, and the
> system's own motion evidence. The stop latch was armed but not triggered.
> 2026-12-02 aligns the PiPER X device presentation with the measured evidence,
> keeps a latched stop on a healthy gateway read-only instead of degrading the
> console, and makes device switching fail closed on an unknown state and
> serialized. On 2026-12-03 the legacy motion transport is retired (T12-B): the
> legacy HTTP routes always return 410 `LEGACY_MOTION_DISABLED`, the double
> switch is ignored and the hardware legacy dispatch is removed, while the
> internal Mock path stays simulation-only (T12-A). The PiPER overview now shows
> the two camera feeds with the full profile moved after diagnostics; an
> independent camera-preview relay was added and removed again the same day.
> The deployed gateway used in the 2026-12-01 M4 evidence was still
> v0.5.0; the Studio main branch targets v0.9.0, so migrate or set an explicit hash.

## Offline PiPER X diagnostics (2026-12-08)

The [Studio viewer](https://github.com/JCHENG-Robotics/jcheng-studio/pull/54) opens an operator-selected KIC diagnostic export and displays the supplied blockers, model status and calibration evidence. It can run with an unconfigured gateway. Keep the diagnostic import read-only. Physical calibration and live gateway operation are evaluated separately.

## PiPER X and DexHand bench evidence (2026-12-14)

[Studio #69](https://github.com/JCHENG-Robotics/jcheng-studio/pull/69) added a separate local PiPER X and DexHand021 S bench workstation. The PR records arm and hand motion on the tested bench on 2026-12-14. The service requires separate deployment. Integration with the ecosystem motion-authority policy remains under review. Production deployment and other firmware remain unverified.

## Studio LAN workbench (2026-12-13)

[Studio #65](https://github.com/JCHENG-Robotics/jcheng-studio/pull/65) and [#66](https://github.com/JCHENG-Robotics/jcheng-studio/pull/66) brought the [browser-based LAN workbench](https://github.com/JCHENG-Robotics/jcheng-studio/blob/f463704578485779e91a0fb7b041d8070e1ab3ac/docs/LAN_WORKBENCH.md) into main, with shared device, capture and review navigation and a Thor review bridge. The Studio gateway retains device authority. [#64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) retired desktop package entry points on the historical packaging branch. The LAN checks do not advance physical replay acceptance.

## Ubuntu desktop package branch (2026-12-12)

[Studio #63](https://github.com/JCHENG-Robotics/jcheng-studio/pull/63) merged to `codex/studio-unified-current` on 2026-12-12. The pinned December 12 commit contained an [Ubuntu 24.04 desktop launcher, loopback user service, and `jcheng` .deb builder](https://github.com/JCHENG-Robotics/jcheng-studio/tree/cb38bf2626f8f794fcf68151e183f8e410b9ab80/desktop). The package was unpublished. [Studio #64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) removed the packaging entry points on 2026-12-13.

## Progress through 2026-12-11

Four commits after the 2026-12-10 docs sync: the data capture and review
workbenches plus a selectable capture-target group (#59), the local PiPER X +
DexHand021 S workstation (#60), unified workbench styling with the
data-collection inventory and PiPER teaching pages retired (#57), and the AGX /
DexHand S-T workspace unification with AGX adapters, a DexHand mock plant and a
dataset-quality preview (#61). All are
offline/mock verified; no hardware, capture session or workstation service was
exercised. Offline gates re-ran 2026-12-11: repo gate OK, 15 root/contract
tests, the backend test suite, the frontend unit tests, production build OK (index
566.97 kB / 169.03 kB gzip; >500 kB chunk warning), consistency/build-secret/
gate-logic checks OK, and the mock browser E2E suite passed 16/16. Replay
execution stays refused under ST-23 (`REPLAY_CONTRACT_INVALID`).

## 2026-12-16 0.12.0 release candidate and 0.13.0 release

- **0.12.0 candidate (#78):** integrated LAN capture intake, shared review
  and device views with receipt-based intake, pinned shared-source scanner
  registration, review progress/delivery, read-only training-eligibility
  audit and reproducible/reversible LAN release activation (#74); PiPER
  capture evidence preserved in Studio review snapshots (#72).
- **Navigation and entry unification (#67, #75, #76):** legacy Studio entry
  points route through one signed-in workspace with stable task links and
  consistent navigation spacing/typography.
- **Bench workstation updates (#69, #70, #71):** the separate local PiPER X +
  DexHand021 S bench service is added, the December 14 arm+hand bench record
  is scoped to the tested bench, and a DexHand feedback re-arm watchdog
  re-sends the non-motion auto-feedback frames when `0x281` stops. No bench
  evidence bundle is checked in; production, other firmware and motion-
  authority alignment remain unverified.
- **Review remediation (#77)** fixed replay/auth/router/LAN/workstation/UI
  defects and aligned the replay command with the published v0.9.0 schema.
- **0.13.0 candidate and release (#79, #82):** scanner dependencies
  `Pillow==13.0.0` / `pyarrow==23.0.1`, accessibility/resilience updates,
  findings-ledger sync, supervised replay runbook and final `0.13.0` changelog
  promotion; `VERSION` stays `0.13.0`, `jcheng-interfaces` v0.9.0 unchanged.

All of the above are offline/mock verified only except the separately
authorized replay acceptance below. Re-run on 2026-12-16: repository gate OK
(17 root tests), backend 497 passed / 2 skipped, frontend 35 passed, build OK
(index 430.38 kB / 136.13 kB gzip), consistency/build-secret/gate-logic OK,
mock E2E 28/28, pose/task E2E 4/4, offline workstation tests 37 passed.

## 2026-12-16 review remediation

Offline review-driven fixes: replay command aligned to the published v0.9.0 schema
(real derivatives, no holder), replay/auth/router/LAN/workstation/UI defects fixed,
docs/pins/CI gates synced. Replay remains mock-verified only; hardware acceptance
is separate. Details in CHANGELOG and the ST-23 decision record.

## 2026-12-16 supervised replay acceptance (failed at preflight)

With separate operator authorization the v0.13 candidate was bound to the
deployed Orin HTTP gateway (recorded v0.8.0 contract override; the v0.8.0 and
v0.9.0 messages schemas are byte-identical) and armed to `ARMED_IDLE` after the
competing NRP bridge was stopped. The read-only smoke preflight returned HTTP
409 `INTENT_REJECTED` / `NOT_LEASE_HOLDER`: the HTTP gateway requires `holder`
while only the DDS runtime node binds it from `lease_id` and the published
v0.9 `MotionCommand` schema forbids `holder`. No execute was sent, no
operation was recorded, bus tx was unchanged and joint delta was 0.0°.
Evidence:
[`evidence/20261216_piper_replay_v013_acceptance/README.md`](evidence/20261216_piper_replay_v013_acceptance/README.md).

### Same-day retry — passed

After jcheng-system PR #168 merged as `9011a28` and the Orin gateway was
rebuilt from main on v0.9.0 (`sha256:e2688e93…`, standard handshake, no
override), the Studio `f7cbe05` candidate passed the supervised acceptance:
an 8 s smoke replay completed `COMPLETED` / `bus_verified=true`
(`op_4534fc89a62ffd82`) and the in-flight Studio system stop latched
`STOP_LATCHED` with execute `ABORTED` / `SAFETY_STOP_LATCHED`
(`op_35cc9e69921f1653`), `0.0°` sampled post-stop delta, then reset to
`DISARMED`. Evidence:
[`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md).
ST-23 is `FIXED_VERIFIED`; scope is one follower arm and a software stop (not
a physical e-stop; no gripper/payload; `UNKNOWN` recovery not triggered).
0.13.0 is released; LAN activation and deployment remain separate.

## Progress through 2026-12-10

No commit after the 2026-12-09 docs sync. Offline gates re-ran 2026-12-10: repo
gate OK, the root contract/no-hardware tests, the backend test suite, the frontend unit tests,
production build OK, consistency/build-secret/gate-logic checks OK. The mock
browser E2E suite is **blocked in this environment** (no Playwright Chromium;
13/16 specs failed at launch, 3 passed), so it is not counted as a pass this
round. Replay execution stays refused under ST-23 (`REPLAY_CONTRACT_INVALID`).
No hardware, device or real gateway was used; the supervised PiPER records keep
their earlier, partially verified status, and motion/drift remain out of scope
for this repository.

## Main branch (2026-12-07)

Main now pins `jcheng-interfaces` v0.9.0 (`sha256:e2688e93…`) in [capability.yaml](capability.yaml) ([#48](https://github.com/JCHENG-Robotics/jcheng-studio/pull/48), 2026-12-07). Existing release and hardware evidence keeps its original scope. The read-only `/data-collection` page and `GET /api/data-collection` expose the learning-side inventory ([#47](https://github.com/JCHENG-Robotics/jcheng-studio/pull/47)).

## 2026-12-17 1.0.0 release

- ST-15 closed on the Studio side (`FIXED_VERIFIED`): capture episode revision
  (`sha256`) + `If-Match` protection on `PATCH`/`DELETE` (428 missing, 409
  stale before upstream mutation), quality display (`未评估` when absent) and
  optional export-manifest display. The upstream capture service still exposes
  list indices only and has no stable id/quality/export manifest; that
  external dependency remains open.
- ST-16 closed (`FIXED_VERIFIED`): `piper_replay_ops.py` reduced from ~2005 to
  ~1050 lines via policy, preview, capture-guard, admission, planning, status,
  recovery and trajectory-store modules; behavior unchanged.
- ST-22 closed for the automated audit scope (`FIXED_VERIFIED`): axe-core
  WCAG A/AA audit on 15 pages, skip link, keyboard event-row check,
  version-mismatch notice landmark and 1280px/390px layout checks (19 passed);
  accessible-name and textarea focus fixes. No manual screen-reader pass,
  Firefox/Safari/mobile run or VPAT/ACR exists.
- PiPER review and DexHand feedback evidence (#73): review snapshots keep
  PiPER capture metadata/joint mappings/evidence digests (#72, offline 000003
  index and two simulated Thor snapshot shapes); the #71 feedback re-arm
  watchdog is verified offline; manual feedback restoration on the affected
  bench is recorded as a **declared** operator observation with no committed
  evidence bundle.
- Release integrity: `release/1.0.0/sbom.cdx.json` (CycloneDX 1.5, 196
  components), `release/1.0.0/lock-snapshot.yaml`, `SHA256SUMS`, generated and
  verified by `tools/studio/release_artifacts.py`. Annotated tag `v1.0.0`
  resolves to release commit `fef50a6`; the committed lock snapshot records
  `source.commit: null` because it cannot contain its own commit hash.
- Governance: MIT license approved (`Kewei (Jericho) Cheng`, 2026),
  `THIRD_PARTY_NOTICES.md` added, Reviewer `JerichoSwaine` sign-off recorded as
  a repository-level declaration.
- Offline verification: backend 498 passed / 2 skipped; frontend unit 35;
  accessibility 19; mock E2E 47/47 plus pose/task 4/4; repository gate 19; SBOM/lock check OK.

## Current state

| Item | State | Evidence |
|---|---|---|
| Admission manifest (`capability.yaml`) | Complete (2026-11-26) | `capability.yaml`; `tests/test_contract.py` |
| Contract adoption: interfaces v0.9.0 (`>=0.9,<0.10`, `sha256:e2688e93…`) | Complete (2026-12-08; the deployed gateway used in the 2026-12-01 M4 session was still v0.5.0) | `capability.yaml`; `backend/app/adapters/gateway_v1.py`; `tests/test_contract.py`; `docs/PIPER_REPLAY.md` |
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
| Authority hardening: legacy motion default-disabled; System-only intent and stop; local lease reduced to a UI lock | Superseded by T12-B retirement (2026-12-03) | `backend/tests/test_legacy_motion_disabled.py`; [`backend/app/legacy_error.py`](backend/app/legacy_error.py); [`docs/INTEGRATION.md`](docs/INTEGRATION.md#legacy-motion-retirement-t12-b) |
| Device-first console: device catalog, picker, per-device workspaces, PiPER X/AR5 admission scaffolds | Complete (admission/scaffold, 2026-11-28) | [`configs/devices/catalog.yaml`](configs/devices/catalog.yaml); `backend/tests/test_devices.py`; [`docs/DEVICE_WORKSPACES.md`](docs/DEVICE_WORKSPACES.md) |
| PiPER X capture relay and dedicated collection console | Relay partially verified (first real session, 2026-11-30); the `/#/capture-workbench` console is offline/mock verified. The `/teach` page is retired | [`backend/app/adapters/capture_web.py`](backend/app/adapters/capture_web.py); `backend/tests/test_capture_web.py`; [`docs/CAPTURE.md`](docs/CAPTURE.md); `evidence/20261130_piper_capture_session/` |
| One-command capture stack (`start_capture.sh`) | Partially verified (first real stack run, 2026-11-30; host-port fix) | [`tools/studio/start_capture.sh`](tools/studio/start_capture.sh); [`docs/CAPTURE.md`](docs/CAPTURE.md); `evidence/20261130_piper_capture_session/` |
| PiPER X replay relay (P3c) | Partially verified (first supervised replay, 2026-11-29) | [`backend/app/adapters/piper_replay.py`](backend/app/adapters/piper_replay.py); [`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md); `evidence/20261129_piper_replay/` |
| PiPER X registered poses and supervised arrival | Partially verified (one pose, 2026-11-30) | [`configs/devices/catalog.yaml`](configs/devices/catalog.yaml); [`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md); `evidence/20261130_piper_pose_arrival/` |
| Real teach-episode export and replay | Partially verified (one episode, 2026-11-29) | [`tools/piper/export_episode.py`](tools/piper/export_episode.py); `evidence/20261129_piper_teach_replay/` |
| PiPER X physical stop measurement | Partially verified (one run, 2026-11-30; not a hold or e-stop) | `evidence/20261130_piper_stop_measurement/` |
| Device console router and PiPER capture/replay writer guard | Complete, mock (2026-11-29) | [`configs/consoles.yaml`](configs/consoles.yaml); `backend/tests/test_console_router.py`; `evidence/20261129_console_router/` |
| PiPER X device verification alignment | Complete, offline (2026-12-02): catalog and UI state the measured zero, small-range tracking and close travel; joint extremes and full gripper travel/force stay unmeasured; `joint_limits.verified=false` and `platform_status=experimental` retained | `configs/devices/catalog.yaml`; `backend/tests/test_devices.py`; `docs/DEVICE_WORKSPACES.md` |
| Latched-stop presentation | Complete, offline (2026-12-02): a healthy, authenticated, contract-matching gateway with a latched stop is `read_only` with the stop reason, not `degraded`; intent functions are blocked with that reason | `backend/tests/test_devices.py`; `backend/tests/test_gateway_v1_intent.py` |
| Device-switch fail-closed and serialization | Complete, offline (2026-12-02): an unknown device state fails closed, concurrent switches are serialized, and identity/status/WebSocket gaps are closed | `backend/tests/test_console_router.py`; `backend/tests/test_devices.py` |
| T12-A simulation-only execution path | Complete, mock (2026-12-03): Mock execute/profile/stop/chassis run with `simulated: true` and never call the hardware adapter; legacy switch removed | `backend/tests/test_simulation_decoupling.py`; `backend/tests/test_task.py` |
| T12-B legacy motion retirement | Complete, mock (2026-12-03): legacy HTTP execute/stop/chassis return 410 `LEGACY_MOTION_DISABLED`; double switch ignored; hardware legacy dispatch/profile/chassis removed; 18 legacy tests replaced, 279 backend tests pass | `backend/tests/test_legacy_motion_disabled.py`; `docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md`; `docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.json` |
| PiPER overview camera feeds and consolidated profile | Complete, mock (2026-12-03): overview shows the two camera feeds; full profile moved after diagnostics | `frontend/src/pages/devices/PiperOverview.tsx`; `configs/devices/catalog.yaml` |
| Independent camera preview relay | Removed (2026-12-03): added then retired the same day; the Studio does not open or preview the PiPER cameras | `CHANGELOG.md`; `frontend/src/pages/devices/PiperOverview.tsx` |
| Data capture and review workbenches | Complete, mock/offline (2026-12-11): capture/review workspaces, selectable capture targets, bundled catalog, episode clips, local ckw review SQLite with revision checks; no hardware capture claimed | `frontend/src/features/dataset-qc/`; `backend/app/api/ckw_review.py`; `backend/app/adapters/capture_targets.py`; `docs/DATASET-QC-PREVIEW.md` |
| PiPER X + DexHand021 S local workstation | Complete, mock/offline (2026-12-11): `local_workstation` catalog binding and a fixed-allowlist loopback bridge with same-origin checks and a 4 KiB bound; no service or arm exercised | `backend/app/workstation.py`; `frontend/src/pages/devices/PiperDexHandWorkstation.tsx`; `backend/tests/test_devices.py` |
| Unified workbench styling; inventory and teaching pages retired | Complete (2026-12-11): build passes; old links redirect and a legacy `teach` function is filtered | `frontend/src/workbench-theme.css`; `frontend/src/components/AppShell.tsx`; `frontend/src/App.tsx` |
| AGX and DexHand S-T workspaces unified | Complete, mock/offline (2026-12-11): AGX NRP/operator/workbench adapters, DexHand mock plant, dataset-quality preview, selectable capture host; no AGX unit or DexHand exercised | `backend/app/adapters/agx_*.py`; `backend/app/dexhand_sim.py`; `backend/app/api/agx_workbench.py` |
| Playwright browser E2E (mock suite) | Verified (2026-12-11): 16/16 specs passed locally; no hardware or real gateway | `frontend/e2e/` |
| Hardware acceptance | Complete (one supervised session, 2026-12-01) | `evidence/20261201_piper_m4/` |
| 0.12.0 LAN capture intake, shared review, registration, audit and release validation | Complete, offline/mock (2026-12-16): no physical motion, new recording or ecosystem deployment claimed | `backend/app/lan/`; `backend/app/dataset_review/`; `backend/app/review_intake/`; `tools/studio/lan_release.py`; `tests/test_lan_release.py`; [`docs/LAN_WORKBENCH.md`](docs/LAN_WORKBENCH.md) |
| PiPER X + DexHand021 S bench workstation service | Bench-scoped (2026-12-14 record in PR #69/#70; #71 offline-verified feedback re-arm; #73 manual feedback restoration declared): 37 offline workstation tests pass; no evidence bundle in this repository; production/other firmware unverified | `tools/workstation/workstation_service.py`; `tools/workstation/test_workstation_offline.py` |
| Supervised replay acceptance (ST-23) | Verified (L5, one supervised session on one follower arm, 2026-12-16): 8 s smoke `COMPLETED`/`bus_verified=true`; in-flight Studio stop `STOP_LATCHED` + `ABORTED`, sampled post-stop delta 0.0°, reset to `DISARMED`; software stop, not a physical e-stop | [`evidence/20261216_piper_replay_v013_hardware_acceptance/`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md); [`evidence/20261216_piper_replay_v013_acceptance/`](evidence/20261216_piper_replay_v013_acceptance/README.md) |
| 1.0.0 accessibility, ST-15/ST-16/ST-22 Studio-side closure and release artifacts | Complete, offline/mock (2026-12-17): accessibility 19 passed; backend 498 passed / 2 skipped; mock E2E 47/47 plus pose/task 4/4; SBOM/lock snapshot/checksums verified; license approved and Reviewer sign-off recorded as declarations. ST-15 upstream capture identity/quality gap remains open; ST-22 is automated-only | [`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](docs/audits/ACCESSIBILITY-AUDIT-20261217.md); [`evidence/20261217_accessibility_audit/README.md`](evidence/20261217_accessibility_audit/README.md); [`release/1.0.0/SHA256SUMS`](release/1.0.0/SHA256SUMS); [`ACCEPTANCE.md`](ACCEPTANCE.md) |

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
| 0.11 (unreleased) | PiPER X one-click replay, registered poses, teach-episode export, stop measurement, Studio-requested lease, M2b timeout sizing and capture session | Partially verified (supervised runs, 2026-11-29/30) | One **执行回放** click requests a short-lived system lease, runs validate then execute (the system-issued phrase is passed internally) and releases the lease; the lease path ran on the real Orin gateway with one supervised 8 s smoke (`COMPLETED`, bus verified); the M2b intent path also requests an arm/gripper lease per intent and releases it, and its execute timeout is `max(timeout_s, duration_s + 10 s)` after the fixed 2 s timeout aborted the first real 3.0 s step mid-motion; the replay panel lives on `/devices/agilex.piper-x/joints`; registered poses plan a measured-to-pose trajectory and refuse to command on their own; an exported EP50 segment replayed to `COMPLETED` and a registered-pose arrival ran to `COMPLETED` with a bus-confirmed final target; a supervised stop latched `STOP_LATCHED`, aborted the replay and measured the unbraked post-stop motion outside the envelope; the first real capture session connected both cameras, recorded/edited/excluded episodes and converted with the expected kept set. The stop is not a hold; the system-side `measured_positions` defect remains, and the gateway-evidence defect is fixed in `jcheng-system` #69 | `backend/tests/test_piper_replay.py`, `test_devices.py`, `test_gateway_v1_intent.py`; `docs/PIPER_REPLAY.md`, `docs/CAPTURE.md`; `evidence/20261129_piper_teach_replay/`, `evidence/20261130_piper_pose_arrival/`, `evidence/20261130_piper_stop_measurement/`, `evidence/20261130_piper_auto_lease/`, `evidence/20261130_piper_capture_session/` |
| M4 | Supervised hardware acceptance | Complete (one supervised session, 2026-12-01) | Every motion session is separately authorized; the system layer applies the lease, limits and stop latch; L5 evidence is recorded alongside the system layer's own. One authorized `joint1` step (Studio auto-lease, `COMPLETED`, bus verified) plus one system `motion` evidence record; the stop latch stayed armed but was not triggered | `evidence/20261201_piper_m4/` |
| 1.0 | 1.0.0 release: Studio-side hardening closure, automated accessibility audit, SBOM/lock snapshot, license and reviewer sign-off | Complete, offline/mock (2026-12-17) | ST-15/ST-16/ST-22 `FIXED_VERIFIED` in the ledger with ST-15's upstream gap and ST-22's automated-only scope explicit; accessibility 19 passed; SBOM/lock snapshot/SHA256SUMS verified; MIT license + notices; Reviewer `JerichoSwaine` sign-off recorded; annotated tag `v1.0.0` resolves to release commit `fef50a6` | [`ACCEPTANCE.md`](ACCEPTANCE.md); [`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](docs/audits/ACCESSIBILITY-AUDIT-20261217.md); [`release/1.0.0/SHA256SUMS`](release/1.0.0/SHA256SUMS); [`LICENSE-REVIEW.md`](LICENSE-REVIEW.md) |

## Next

1. **M4 is complete (one supervised session, 2026-12-01).** One authorized
   `joint1` step ran through the Studio with a Studio-requested lease, the
   system limits and stop latch active, a bus-verified `COMPLETED`, and the
   system's own `motion` evidence record; the arm stayed inside the envelope
   and was disarmed. The run is in `evidence/20261201_piper_m4/`. It did not
   trigger the stop latch and did not repeat a step; both remain unproven.
   Next: migrate the deployed gateway from v0.5.0 to the current compatible pin, repeat the step and
   trigger the stop latch in a separately authorized session.
2. **PiPER X physical e-stop, stop repeat and real capture data.** The first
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
   physical e-stop, a repeat/loaded stop run, the ABORTED `measured_positions`
   defect (system-side), gripper support in the PiPER executor (system-side),
   and a real 30–50 episode capture run for training. The empty-gateway-evidence
   defect is fixed and deployed (`jcheng-system` #69; the 2026-12-01 M4 run
   wrote `ev-8a2ab07f38b6`). P3b offline decision replay
   remains a system-side tool. This repository gains no device access; only the
   HTTP client is used.
3. **Gateway disposition — decided 2026-11-26, hardened 2026-11-27, legacy motion
   retired 2026-12-03.** The frozen DDS `ros2_gateway` is not ported into this
   repository; `jcheng-system`'s `/v1` gateway is the target. T12-B removes the
   legacy HTTP motion adapter entirely: `/api/motion/execute`, `/stop` and
   `/api/chassis/pulse` always return `410 LEGACY_MOTION_DISABLED`, the
   `ARMPI_MODE=legacy` + `ARMPI_ENABLE_LEGACY_MOTION=1` double switch is ignored,
   and the B4 `legacy_motion.py` module is gone (replaced by `legacy_error.py`).
   The internal Mock execute/profile/stop/chassis path stays as simulation-only
   (`simulated: true`) under T12-A. Task/takeover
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

- `jcheng-interfaces` `>=0.9,<0.10`; contract hash
  `sha256:e2688e9370382127d5886f3d50bfae37caed244a1eb8ce24cf27e94be44cd74f`
  (v0.9.0).
- `jcheng-system` API `>=0.1,<0.2`; the gateway is the only robot-facing path
  and the system layer remains the only origin of motion.
- `jcheng-ops` owns the Studio watchdog and the restart policy on the laptop.
- The console was ported from the frozen `jcheng-manipulation` baseline
  (`a08b8b6`, 2026-11-26 working tree). The robot-side gateway, the runtime
  session database, the hardware evidence and the vendor-derived URDF were
  deliberately not copied; see [`docs/MIGRATION.md`](docs/MIGRATION.md).
- Real-robot work requires separate, explicit operator authorization per
  session and is never triggered by CI or unattended runs.
