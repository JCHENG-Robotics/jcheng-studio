# jcheng-studio

[LAN web workbench and deployment](docs/LAN_WORKBENCH.md)

**English** | [简体中文](README.zh-CN.md)

> Status: **Experimental** as of 2027-01-01. Version 1.0.1, an
> unreleased candidate after v1.0.0 (the single source is `VERSION`), on `jcheng-interfaces` v0.9.0
> (`sha256:e2688e93…`). A deployed PiPER gateway may still report an older
> contract; the Studio verifies the actual `/v1/contract` hash and refuses
> replay when it does not match unless `ARMPI_GATEWAY_V1_CONTRACT_HASH`
> explicitly names the deployed, reviewed hash. This product is **JCHENG Studio**;
> the frozen console ported from the `jcheng-manipulation` baseline
> remains the **ArmPi Debug Studio (historical baseline)**. The read-only
> `/v1` REST client
> (health, contract, state, safety) and `/v1/ws/state` subscription are
> verified against mock gateways and a real `jcheng-system` read-only gateway.
> The M2a operator-session store, M2b joint/gripper intent forwarding and M3
> offline session replay are implemented; the Studio requests a short-lived
> system lease for that one intent (or replay call) and releases it, and never
> holds or renews one. M5 adds the teleop panel: it polls the
> read-only teleop status API and offers one opt-in system stop proxy
> (`POST /v1/motion/stop`) with no lease and no motion execution. The
> 2026-11-28 device-first console adds a device picker, a device catalog
> (`/api/devices`) and per-device workspaces for ArmPi Ultra, PiPER X and AR5.
> v0.10.0 adds the PiPER capture (teach) surface, the PiPER replay relay, the
> device console router and a one-command capture-stack launcher. The first
> supervised PiPER replay is partially verified; the physical stop was measured
> on 2026-11-30 and is not a hold or an e-stop. The M2b execute timeout covers
> the command duration: after the fixed 2 s timeout aborted a real 3.0 s step
> mid-motion, one supervised 3.0 s step completed on the real gateway on
> 2026-12-01. The 2026-12-01 M4 supervised hardware acceptance then drove one
> authorized Studio `JOINT_STEP` (joint1 +0.03 rad / 3.0 s) to a bus-verified
> `COMPLETED` with the system stop latch armed but untriggered. On 2026-12-02
> the device layer was aligned with the measured PiPER X evidence (zero,
> small-range tracking and close travel are shown as measured; joint extremes
> and full gripper travel/force stay unmeasured), a latched stop on a healthy
> authenticated gateway is presented as read-only with the stop reason instead
> of degrading the whole console, and device switching fails closed on an
> unknown device state and serializes concurrent switches. On 2026-12-03 the
> legacy motion transport was retired (T12-B): `/api/motion/execute`, `/stop`
> and `/api/chassis/pulse` always return 410 `LEGACY_MOTION_DISABLED`, the
> legacy double-switch is ignored and the hardware legacy dispatch is removed,
> while internal Mock execute/profile/stop/chassis remains as `simulated: true`
> (T12-A). The same day the PiPER overview was consolidated to the two camera
> feeds with the full profile moved after diagnostics, and an independent
> camera-preview relay was added and then removed again the same day, so the
> Studio does not open or preview the PiPER cameras directly. The robot-side
> gateway remains outside this repository.
> 2026-12-08 hardening: replay admission is fail-closed on capture/contract/
> safety uncertainty, unknown outcomes are persisted and require explicit
> recovery, writes carry a device context, and the offline gate aggregates the
> repository, backend, frontend, build, mock-E2E and consistency checks. See
> [`docs/audits/STUDIO-HARDENING-20261207.md`](docs/audits/STUDIO-HARDENING-20261207.md).
>
> 2026-12-08 round 2: capture absence (`NOT_CONFIGURED`) now blocks a replay by
> default and needs an explicit deployment sole-writer attestation; active
> `SUBMITTING`/`RUNNING` operations cannot be recovered or released (SQL CAS +
> operation lock); cookie writes and WebSockets require a valid same-origin (or
> explicitly allowlisted proxy) Origin while header-authenticated scripts keep
> working; preview TTL uses monotonic time. The actual replay command is
> validated against the exact `jcheng-interfaces` v0.9.0 schema and is
> **refused at that time** (`REPLAY_CONTRACT_INVALID`) because it omitted
> per-point velocities/accelerations and carried a non-contract `holder` field
> (resolved on 2026-12-16 by supplying real finite differences and omitting
> holder; see the ST-23 decision record). The 20 frontend
> Dependabot alerts were resolved by PR #51 (merged as `2e6c8bb`); a post-merge
> re-read shows 0 open Dependabot alerts and 0 npm audit vulnerabilities.
>
> 2026-12-11: the Studio gains dedicated **data capture** and **data review**
> workbenches plus a local **PiPER X + DexHand021 S** workstation (all
> offline/mock verified; no hardware, gateway or capture session was run for
> them in this repository). The unified workbench styling replaced the old
> data-collection inventory page and retired the PiPER teaching page. See
> "Progress through 2026-12-11" below.
>
> 2026-12-08 targeted closure: replay `validate` now performs the local
> command-shape check **before** any lease write; an invalid command makes no
> `POST/DELETE /v1/leases` and no motion call. Origin comparison is a full
> `(scheme, host, effective port)` check with default-port and WS/WSS
> normalization; path/query/fragment/userinfo and cross-site metadata are
> rejected, while header-token scripts remain supported. Replay tests use the real schema-valid builder (the fixture only asserts validation). ST-23 decision material is in
> [`docs/operations/ST-23-CONTRACT-DECISION.md`](docs/operations/ST-23-CONTRACT-DECISION.md).
> 2026-12-16 review remediation: the replay command builder now emits the
> published `jcheng-interfaces` v0.9.0 MotionCommand shape — real
> finite-difference `velocities`/`accelerations` per point (no zeros) and no
> non-contract `holder` field (the DDS runtime node binds the lease holder
> from `lease_id`; the HTTP gateway's missing-holder binding is fixed in
> jcheng-system PR #168). `REPLAY_CONTRACT_INVALID` therefore no longer fires for the
> Studio's own trajectory; a command that still fails the pinned schema is
> refused as before. The offline/mock verification was later followed by the
> 2026-12-16 supervised hardware acceptance recorded below. Also fixed: replay
> validate/TIMEOUT lease handling, preview token consumption, provider
> console switching when the gateway is unreachable, teleop stop context
> fencing, non-ASCII token handling, LAN account requirement, workstation
> short-frame/stop handling, lazy-loaded device surfaces and stale docs.
>
> 2026-12-16 hardware preflight and retry: the first preflight failed at
> `NOT_LEASE_HOLDER` before any motion because the deployed HTTP gateway
> required `holder` while only the DDS runtime node binds it from `lease_id`
> and the v0.9 schema forbids `holder`
> ([failure evidence](evidence/20261216_piper_replay_v013_acceptance/README.md)).
> After jcheng-system PR #168 merged as `9011a28` and the gateway was rebuilt
> on v0.9.0, the supervised retry passed: an 8 s smoke replay completed
> `COMPLETED` / `bus_verified=true`, and the in-flight Studio system stop
> latched `STOP_LATCHED` with execute `ABORTED` / `SAFETY_STOP_LATCHED`,
> sampled post-stop delta `0.0°` and reset to `DISARMED`
> ([acceptance evidence](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)).
> Scope is one supervised session on one follower arm; the stop is a software
> stop, not a physical e-stop. The 0.12.0 release candidate (#78) and the
> 0.13.0 release (#82) are prepared from this tree; LAN activation and
> deployment remain separate.
>
> 2026-12-17 1.0.0 release: ST-15 Studio-side capture episode revision/If-Match
> guard and quality/export display (upstream capture service identity/quality
> gap remains open); ST-16 verified replay module split; ST-22 automated
> accessibility and large-page layout audit (axe-core on 15 pages, keyboard
> skip/event-row checks, 1280px/390px overflow, version-mismatch notice landmark; 19 tests passed; no manual screen-reader/VPAT pass); CycloneDX
> SBOM, lock snapshot and SHA-256 checksums in [`release/1.0.0/`](release/1.0.0/SHA256SUMS);
> MIT license approved (`Kewei (Jericho) Cheng`, 2026) with
> [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md); Reviewer sign-off
> `JerichoSwaine` recorded in [`ACCEPTANCE.md`](ACCEPTANCE.md) as a declaration.
> Annotated tag `v1.0.0` resolves to release commit `fef50a6`; the committed
> lock snapshot records `source.commit: null`.
>
> English canonical; the Chinese README is a translation.

`jcheng-studio` is the L4 operator console of the JCHENG ecosystem — the
ecosystem home of the ArmPi Debug Studio. It is the human-facing surface for
connection and diagnostics, joint and gripper debugging, trajectory inspection
and experiment records. It reaches the robot only through a
`jcheng-system` gateway over HTTP/WS: it joins no DDS domain, opens no device
and never executes motion locally. Every action it proposes is validated and
executed — or rejected — by the system layer.

## Offline PiPER X diagnostics (2026-12-08)

The [Studio viewer](https://github.com/JCHENG-Robotics/jcheng-studio/pull/54) opens an operator-selected KIC diagnostic export and displays the supplied blockers, model status and calibration evidence. It can run with an unconfigured gateway.

## Progress through 2026-12-17 — 1.0.0 release

- **ST-15 closed on the Studio side (`FIXED_VERIFIED`; upstream gap remains).**
  Capture episode lists now carry a canonical sha256 `revision`;
  `PATCH`/`DELETE` require `If-Match` and refuse a missing (428) or stale (409)
  revision before reaching the operator-side service, closing the
  list-renumbering race. Missing upstream quality is shown as `未评估`;
  optional `quality` and `export_manifest` fields are shown when the capture
  service supplies them. The upstream capture service still exposes list
  indices only and publishes no stable episode id, quality report or export
  manifest; that external dependency is recorded in the findings ledger and is
  not closed by this release.
- **ST-16 closed (`FIXED_VERIFIED`, refactor verified by tests).**
  `piper_replay_ops.py` was reduced from ~2005 to ~1050 lines by extracting
  policy, preview tokens, capture guard, admission, planning, status, recovery
  and trajectory storage modules while keeping behavior and all replay tests
  unchanged.
- **ST-22 closed for the automated audit scope (`FIXED_VERIFIED`).** Added
  `frontend/e2e/accessibility.spec.ts` (axe-core WCAG A/AA on 15 pages, skip
  link, keyboard event-row selection, 1280px/390px overflow), fixed
  brand/sidebar accessible names and textarea focus styling; audit record in
  [`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](docs/audits/ACCESSIBILITY-AUDIT-20261217.md)
  and [`evidence/20261217_accessibility_audit/README.md`](evidence/20261217_accessibility_audit/README.md).
  This is an automated Chromium scan only; no manual NVDA/VoiceOver pass,
  Firefox/Safari run, physical mobile check or VPAT/ACR exists.
- **PiPER review and DexHand feedback evidence (#73).** Review snapshots keep
  PiPER capture metadata, structured joint mappings and evidence digests
  (#72; checked against the offline 000003 index and two simulated Thor
  snapshot shapes). The DexHand feedback re-arm watchdog (#71) re-sends the two
  documented non-motion configuration frames after 3 s without `0x281`
  feedback (at most once every 5 s, never while moving); automatic recovery was
  verified offline. #73 records manual feedback restoration on the affected
  bench as a **declared** operator observation: no bench evidence bundle is
  committed to this repository.
- **1.0 release integrity.** Generated `release/1.0.0/sbom.cdx.json`
  (CycloneDX 1.5), `release/1.0.0/lock-snapshot.yaml` and `SHA256SUMS`, with
  `tools/studio/release_artifacts.py` generating and verifying them. Annotated
  tag `v1.0.0` resolves to release commit `fef50a6` (remote tag object
  `6728dc9`); the committed lock snapshot has `source.commit: null` because it
  cannot contain the hash of its own commit.
- **License and Reviewer sign-off (recorded as declarations).** MIT license
  approved (`Kewei (Jericho) Cheng`, 2026), `THIRD_PARTY_NOTICES.md` records
  the dependency inventory and the manufacturer-thumbnail carve-out;
  ACCEPTANCE.md records Reviewer `JerichoSwaine` and Operator `JerichoCheng` on
  2026-12-17. These are repository-level sign-off declarations, not
  independently verifiable statements in git.
- Offline verification (re-run 2026-12-17): backend 498 passed / 2 skipped;
  frontend unit 35 passed; accessibility 19 passed; full mock E2E 47/47 plus
  pose/task 4/4; repository gate OK (19 root tests); SBOM/lock check OK.

## Progress through 2026-12-16

Fifteen commits landed after the 2026-12-11 docs sync (#62):

- **0.12.0 release candidate (#78) and 0.13.0 release (#82).** `VERSION`
  stays `0.13.0` with the `jcheng-interfaces` v0.9.0 pin unchanged. The
  changelog sections are promoted; the hardware acceptance is recorded in
  `ACCEPTANCE.md` and `evidence/`.
- **Supervised replay acceptance passed (#81), after a failed preflight
  (#80).** The first 2026-12-16 attempt failed at HTTP 409
  `INTENT_REJECTED` / `NOT_LEASE_HOLDER` before any motion (no execute, no
  operation, unchanged bus tx, 0.0° joint delta); after `jcheng-system` PR
  #168 merged as `9011a28` and the gateway was rebuilt on v0.9.0, the retry
  completed an 8 s smoke replay (`COMPLETED`, `bus_verified=true`) and an
  in-flight Studio system stop (`STOP_LATCHED`, execute `ABORTED` /
  `SAFETY_STOP_LATCHED`, sampled post-stop delta 0.0°, reset to `DISARMED`).
  ST-23 is `FIXED_VERIFIED`. Scope is one supervised session on one follower
  arm, low-speed smoke only, no gripper/payload; the stop is a controlled
  measured-pose software stop, not a physical e-stop, and `UNKNOWN` recovery
  was not triggered. See
  [`evidence/20261216_piper_replay_v013_acceptance/README.md`](evidence/20261216_piper_replay_v013_acceptance/README.md)
  (failed preflight) and
  [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)
  (passed retry).
- **Review remediation and 0.13.0 candidate updates (#77, #79).** Replay/auth/
  router/LAN/workstation/UI defects fixed; the replay command now validates
  against the published v0.9.0 schema with real finite-difference
  velocities/accelerations and no non-contract `holder`; backend routes and
  frontend types/CSS split into modules; scanner requirements bumped to
  `Pillow==13.0.0` and `pyarrow==23.0.1`; keyboard-operable event rows, modal
  Escape/focus restoration and a route-level error boundary with subtree
  remount; findings ledger and runbook
  [`docs/operations/REPLAY-ACCEPTANCE-v0.13.md`](docs/operations/REPLAY-ACCEPTANCE-v0.13.md)
  added. Offline/mock verified only except the separate replay acceptance.
- **LAN capture intake, shared review and release validation (#74).** Unified
  LAN accounts, capture-batch registry, receipt-based intake, shared-source
  scanner registration, review progress/delivery, training-eligibility audit
  and reproducible/reversible LAN release activation. Offline/mock verified;
  lab endpoint verification is the 2026-12-13 record, and no physical motion,
  new recording or ecosystem deployment is claimed.
- **PiPER capture evidence and navigation unification (#72, #67, #75, #76).**
  Studio review snapshots preserve PiPER capture metadata; legacy Studio
  entry points route through one signed-in workspace with stable task links
  and shared navigation spacing/typography across workspaces. Offline/mock
  verified only.
- **Real PiPER X + DexHand021 S bench workstation (#69, #70, #71).** The
  separate local bench service
  ([`tools/workstation/workstation_service.py`](tools/workstation/workstation_service.py))
  now implements the arm+hand state, connect/prepare/execute/stop and linked
  CAN ramps behind the Studio proxy. PR #69 records arm and hand motion on the
  tested bench on 2026-12-14, scoped by #70 to that bench; PR #71 adds a 2 s
  watchdog that re-sends the non-motion DexHand auto-feedback frames when the
  `0x281` feedback stream stops. No bench evidence bundle is checked into
  this repository and the service requires separate deployment; production
  deployment, integration with ecosystem motion-authority policy and other
  firmware remain unverified.
- **LAN workbench and desktop retirement (#68).** Documentation clarifies the
  LAN workbench as the browser entry point and the retirement of the desktop
  package branch; no new hardware claim.

Verified again on 2026-12-16 against this tree: repository gate OK (17 root
tests), backend suite 497 passed / 2 skipped, frontend unit tests 35 passed,
production build OK (index 430.38 kB / 136.13 kB gzip), consistency and
build-secret/gate-logic checks OK, mock browser E2E 28/28 passed plus the
pose/task suite 4/4 passed, and offline workstation tests 37 passed. These
are offline/mock results; the only new hardware claim is the scoped
supervised replay acceptance above.

## PiPER X and DexHand bench evidence (2026-12-14)

[Studio #69](https://github.com/JCHENG-Robotics/jcheng-studio/pull/69) added a separate local PiPER X and DexHand021 S bench workstation. The PR records arm and hand motion on the tested bench on 2026-12-14. The service requires separate deployment. Integration with the ecosystem motion-authority policy remains under review. Production deployment and other firmware remain unverified. PR #70 scopes this record to the tested bench; PR #71 adds the DexHand feedback re-arm watchdog. No bench evidence bundle is checked into this repository.

## Studio LAN workbench (2026-12-13)

[Studio #65](https://github.com/JCHENG-Robotics/jcheng-studio/pull/65) and [#66](https://github.com/JCHENG-Robotics/jcheng-studio/pull/66) brought the [browser-based LAN workbench](https://github.com/JCHENG-Robotics/jcheng-studio/blob/f463704578485779e91a0fb7b041d8070e1ab3ac/docs/LAN_WORKBENCH.md) into main, with shared device, capture and review navigation and a Thor review bridge. The Studio gateway retains device authority. [#64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) retired desktop package entry points on the historical packaging branch.

## Ubuntu desktop package branch (2026-12-12)

[Studio #63](https://github.com/JCHENG-Robotics/jcheng-studio/pull/63) merged to `codex/studio-unified-current` on 2026-12-12. The pinned December 12 commit contained an [Ubuntu 24.04 desktop launcher, loopback user service, and `jcheng` .deb builder](https://github.com/JCHENG-Robotics/jcheng-studio/tree/cb38bf2626f8f794fcf68151e183f8e410b9ab80/desktop). The package was unpublished. [Studio #64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) removed the packaging entry points on 2026-12-13.

## Progress through 2026-12-11

Four commits landed after the 2026-12-10 docs sync:

- **Data capture and review workbenches** ([#59](https://github.com/JCHENG-Robotics/jcheng-studio/pull/59)).
  New `/#/capture-workbench` and `/#/data-review` workspaces, plus
  `/#/data-review/ckw` for local episode review. Capture targets are selected
  per host; the backend exposes `GET /api/capture/targets` and accepts a
  `target` on capture calls, and a capture group treats an unreported
  connection state as an error for the replay writer guard. The data-review
  workbench browses a bundled ecosystem catalog, plays short episode clips and
  records verdicts; a separate SQLite review store persists local ckw episode
  reviews with an optimistic revision check. `/#/data-analysis` and
  `/#/data-collection` redirect to review. The dedicated collection console
  reuses the PiPER capture relay; older builds fall back to read-only status.
  This is offline/mock verified. The commit message describes local AGX and
  RealSense capture work, but no hardware evidence bundle was added here, so
  no real capture is claimed.
- **PiPER X + DexHand021 S workstation** ([#60](https://github.com/JCHENG-Robotics/jcheng-studio/pull/60)).
  A new catalog device (`agilex.piper-x-dexhand021s`, `local_workstation`
  binding) with a workstation surface that proxies a fixed allowlist to a
  loopback workstation service: state/status reads, RGB/depth/IR/USB frames,
  depth probing, and connect/arm/prepare/execute/stop. The proxy is not a
  generic forwarder; it rejects foreign Origins and payloads over 4 KiB, and a
  non-loopback page is forced read-only with `remote_read_only=true`. It is
  mock/offline verified; no workstation service or arm was exercised here.
- **Unified styling and retirement** ([#57](https://github.com/JCHENG-Robotics/jcheng-studio/pull/57)).
  The workbench theme is applied across the shell and device pages. The old
  `/#/data-collection` inventory page is removed and the PiPER teaching page
  (`/#/devices/agilex.piper-x/teach`) is retired; old links redirect, and the
  frontend filters a `teach` function still advertised by older backends.
- **AGX and DexHand S-T workspaces unified** ([#61](https://github.com/JCHENG-Robotics/jcheng-studio/pull/61)).
  Adds the AGX NRP/operator/workbench adapters, a DexHand mock plant and a
  dataset-quality preview, unifies the S-T workspaces over the capture and
  review consoles, and lets the capture workbench choose its capture host.
  Catalog entries were consolidated accordingly. This is offline/mock
  verified; no AGX unit, DexHand or real gateway was exercised.

Offline gates re-ran on 2026-12-11 against this tree: repository gate OK
(document set, manifest, no secrets, links resolve), the root contract/no-hardware tests,
the backend test suite, the frontend unit tests, production build OK (index
566.97 kB / 169.03 kB gzip; the >500 kB chunk warning remains), consistency,
build-secret and gate-logic checks OK. The mock browser E2E suite now runs in
this environment: **16/16 passed**. Replay execution remains refused under
ST-23 (`REPLAY_CONTRACT_INVALID`); no hardware, device, real gateway or capture
session was opened.

## Progress through 2026-12-10

No commit landed after the 2026-12-09 documentation sync (`ac14599`). The
offline gates were re-run on 2026-12-10: repository gate OK (document set,
manifest, no secrets, links resolve), the root contract/no-hardware tests, the backend test suite,
the frontend unit tests and a successful production build (562.72 kB JS,
166.36 kB gzip). The consistency, build-secret and gate-logic checks pass. The
mock browser E2E suite could not run in this environment: Playwright's Chromium
binary is not installed and its download failed, so 13 of 16 specs failed at
browser launch and 3 passed. That is an environment gap, not a product result,
and the earlier "16 mock browser tests" record is not re-confirmed. Replay
execution remains refused (`REPLAY_CONTRACT_INVALID`, ST-23) and no hardware,
device or real gateway was opened.

## Device-first console (2026-11-28)

The console opens on `/` with a device picker. Each registered device has its
own workspace, and the workspace shows exactly the functions that the device
capability profiles enable. The catalog is
[`configs/devices/catalog.yaml`](configs/devices/catalog.yaml), served
read-only by `GET /api/devices`; it is a Studio presentation projection, not a
device fact source, a contract or a runtime authority.

| Device | State | Binding | Workspace |
|---|---|---|---|
| `hiwonder.armpi-ultra` | Frozen (2026-11-28) | local ArmPi adapter | the existing 11 surfaces, read-only/gated as before |
| `agilex.piper-x` | Experimental, partially verified (Orin unit; registered limits are vendor data) | system `/v1` (P2 read-only + P3 replay gateway; deployed separately) | overview, joints/limits, profile, diagnostics, replay (P3b), execute (P3c replay surface); the `teach` page is retired and redirects |
| `agilex.piper-x-dexhand021s` | Experimental, bench-scoped (local workstation service; PR #69 records bench arm+hand motion on 2026-12-14, scoped by #70; no evidence bundle in this repository; profile pins are vendor data) | `local_workstation` (loopback bridge to the operator's local PiPER X + DexHand service; arm motion only through its dedicated safety gateway) | workstation (connect/arm/prepare/execute/stop, pose presets, RGB/depth/IR/USB frames and feedback) |
| `rokae.ar5` | Planned, P4 identity gate | none | overview and profile only |

The console router (`configs/consoles.yaml`) builds one logical backend per
device and serves one SPA; the picker switches the active console through
`POST /api/active-device`. Each console keeps its own `ARMPI_DEVICE`-equivalent
binding, adapter, state, DB and safety gate, so a switch never mixes device
state or leases. The switch is refused while the current console reports an
active local UI lease, an active system motion or a latched stop, and a
motion-capable or capture console needs explicit confirmation. A single-device
`ARMPI_DEVICE` backend remains available; the picker then only changes the view.
Old top-level paths redirect to the ArmPi workspace.

See [`docs/DEVICE_WORKSPACES.md`](docs/DEVICE_WORKSPACES.md) for the catalog
schema, status rules, binding model and known gaps. The PiPER X runtime lives
in `jcheng-system` (P2 read-only feedback and the P3 replay gateway), not in
this repository. Without a configured gateway the live surfaces report
`not_configured`; the `execute` replay surface is `available` only with
`ARMPI_PIPER_REPLAY=1` and a ready gateway. Its hardware path is **Partially
verified**: the 2026-11-29/30 supervised sessions (replay, teach-episode,
pose arrival, stop), the 2026-12-01 M2b/M4 sessions and the 2026-12-02
servo-minimum session recorded evidence in `jcheng-system/e2e/reports/` and
`evidence/`. The physical stop is not a hold or an e-stop, and the 2026-11-30
post-stop pose left the firmware envelope (j2/j3).

## Scope and boundary

| Item | This repository |
|---|---|
| Layer | L4 operator application (operator console), per the repository taxonomy |
| Runs on | Operator laptop: browser UI and a local backend; never on the robot |
| Inputs | Gateway HTTP/WS responses (`/v1/state`, `/v1/safety`, `/v1/contract`, events) and operator input |
| Outputs | Read-only `/v1` diagnostics now; operator session records and exported evidence outside this repository; motion **intent** forwarded to the system gateway from M2 |
| Motion authority | The Studio UI holds none. The ecosystem system layer owns the control lease, deadman, joint/base limits, stop latch and `ExecuteMotion`. The separate bench workstation is scoped above. |
| Hardware access | `none` |
| Owned devices | none |
| Forbidden | joining DDS domains 0/41/42, device access, vendor topics, `rclpy`, vendor SDK calls, direct `ExecuteMotion` or `/cmd_vel`, SSH to the robot, tokens in git, fabricated or interpolated robot state |

The system layer is the only origin of motion and the perception layer is the
only source of advisory targets. The Studio displays what the gateways report,
labels commanded values separately from measured ones, and never treats
`/joint_states` — a command cache in the vendor stack — as a measurement.
The console is not an e-stop: the platform has no e-stop, brake, encoder or
self-collision model.

## What is ported

The ported console is the frozen baseline's G1–G8.1 surface, adapted to this
repository's boundary. The complete source and exclusion record is in
[MIGRATION.md](docs/MIGRATION.md).

| Asset | Location | State |
|---|---|---|
| FastAPI backend, mock adapter and legacy HTTP adapter | `backend/` | Ported; offline tests pass |
| Read-only `/v1` REST client and diagnostics | `backend/app/adapters/gateway_v1.py`; Diagnostics page | M1a complete; mock-gateway verified |
| Read-only `/v1/ws/state` subscription | `backend/app/adapters/gateway_v1_stream.py`; Diagnostics page | M1b complete; mock + real `jcheng-system` gateway verified |
| M2a operator-session store and authorization gate | `backend/app/sessions/`; Diagnostics page | Complete; SQLite outside git, seal/export tested |
| M2b joint/gripper intent forwarding | `backend/app/adapters/gateway_v1_intent.py`; Diagnostics page | Complete; short-lived system lease requested per intent and released; mock validate/execute and one real PiPER joint step (L5, 2026-12-01) verified; execute timeout sized by command duration |
| M3 offline session replay and commanded/measured analysis | `backend/app/analysis/session_replay.py`; Diagnostics page | Complete; provenance-labelled replay and hashed export |
| PiPER X replay relay (`validate` + `execute`, one click) | `backend/app/adapters/piper_replay.py`; `backend/app/application/piper_replay_ops.py`; replay panel on the `/joints` page | Mock-gateway verified; first hardware session and real-gateway auto-lease smoke partially verified (system evidence) |
| PiPER X registered poses and supervised arrival | `configs/devices/catalog.yaml`; `POST /api/piper/replay/poses/{id}/plan` | Partially verified (视野垂直位, 2026-11-30); the click plans only, execution still needs the lease |
| Real teach-episode export and replay | `tools/piper/export_episode.py` | Partially verified (one EP50 segment, 2026-11-29) |
| PiPER X capture relay and collection console | `backend/app/adapters/capture_web.py`; `/#/capture-workbench`; `docs/CAPTURE.md` | Relay mock/offline verified; first real session 2026-11-30 (1 episode + exclusion + conversion). The old `/teach` page is retired |
| Data review and capture workbenches | `frontend/src/features/dataset-qc/`; `/#/data-review`, `/#/data-review/ckw`, `/#/capture-workbench`; `docs/DATASET-QC-PREVIEW.md` | Offline/mock verified; the catalog and review store are local, and no hardware capture is claimed |
| Local PiPER X + DexHand workstation bridge | `backend/app/workstation.py`; `/#/devices/agilex.piper-x-dexhand021s`; `docs/DEVICE_WORKSPACES.md` | Mock/offline verified; requires `JCHENG_WORKSTATION_PORT` and a separately installed loopback service |
| One-command capture stack | `tools/studio/start_capture.sh` | Operator-run; first real stack run 2026-11-30; starts the Orin service in tmux, a loopback tunnel and a capture-wired Studio |
| React/TypeScript console with eleven pages, the device picker and per-device workspaces | `frontend/` | Ported; production build passes |
| Capability registry (always-visible status for every surface) | `backend/app/application/capability_ops.py`; `/capabilities` page | Complete; hardware read-only and demo probes recorded |
| Offline demo mode | `tools/studio/start_studio.sh --demo`; `ARMPI_DEMO=1` | Complete; mock data labelled `SIMULATION`, no motion |
| Joint mapping, pose/task contract and visual model | `configs/` | Ported |
| Hand-eye calibration used by the task contract | `configs/calibration/` | Ported (2026-11-18 TSAI result) |
| Operator runners | `tools/` and `tools/studio/` | Ported; operator-run only |
| G1–G8.1 and E7 design records | `docs/legacy/` | Migrated records; links point at the baseline |
| Product requirements | `docs/PRD.md` | Migrated PRD v1.0 |

[`docs/CAPABILITIES.md`](docs/CAPABILITIES.md) records the always-visible
guarantees, the demo mode and the watchdog persistence.

Not ported: the robot-side `ros2_gateway/` (ROS 2/DDS, L2), the runtime
`data/studio.db`, the hardware evidence bundles and the vendor-derived URDF.
The legacy HTTP adapter targets the frozen gateway (`/health`,
`X-Armpi-Token`); it is not the ecosystem `/v1` contract. The `/v1` clients and
the M2a session store are read-only for robot motion; M2b forwards joint/gripper
intent with a **system-issued lease** — operator-supplied, or requested and
released by the Studio for that one intent. The Studio holds no lease authority
and never renews one.

## Repository layout

```text
jcheng-studio/
├── backend/
│   ├── app/                     # FastAPI app, adapters, safety core, domain, persistence
│   └── tests/                   # backend suite passes; REST/WS, session, intent, capture and replay paths
├── packages/jcheng_core/        # shared pure-Python stats and point-cloud primitives
├── configs/                     # joint mapping, takeover contract, visual model, calibration,
│                                # device catalog (Studio presentation projection)
├── configs/devices/catalog.yaml # registered devices, functions and provenance pins
├── frontend/
│   ├── src/                     # React console pages and typed API client
│   └── e2e/                     # Playwright specs; mock suite only in CI
├── tools/
│   ├── studio/                  # launcher, operator runners and release artifact generator
│   └── ...                      # TF snapshot helper and S-curve reference
├── release/1.0.0/               # CycloneDX SBOM, lock snapshot, checksums and acceptance report
├── release/1.0.1/               # same set for the unreleased 1.0.1 candidate
├── docs/
│   ├── ARCHITECTURE.md          # console, backend, session and gateway planes
│   ├── DEVICE_WORKSPACES.md     # device catalog, picker, binding and status rules
│   ├── INTEGRATION.md           # gateway contract, admission and failure semantics
│   ├── SESSIONS.md              # operator sessions, authorization and records
│   ├── MIGRATION.md             # source, exclusions and boundary adaptations
│   ├── GATEWAY_V1.md            # read-only /v1 client (M1a)
│   ├── CAPTURE.md               # PiPER capture (teach) surface and operator service
│   ├── PIPER_REPLAY.md          # PiPER replay relay and writer guard
│   ├── PRD.md                   # product requirements
│   └── legacy/                  # G1–G8.1 and E7 records
├── capability.yaml              # admission manifest (observer, hardware_access: none)
├── tests/                       # manifest, document-set and no-hardware checks
├── scripts/check_repo_gate.sh   # repository gate (local and CI)
├── evidence/20261126_scaffold/  # M0 evidence record
├── evidence/20261126_console_port/  # v0.2.0 port evidence
├── evidence/20261126_gateway_v1/    # M1a read-only REST client evidence
├── evidence/20261126_gateway_ws/    # M1b read-only WS client evidence
├── evidence/20261126_sessions/      # M2a session store evidence
├── evidence/20261126_intent/        # M2b intent evidence
├── evidence/20261126_replay/        # M3 replay/analysis evidence
├── evidence/20261127_capabilities/  # capability registry and demo evidence
├── evidence/20261128_device_workspaces/ # device-first console evidence
├── evidence/20261129_console_router/    # router and capture-guard evidence
├── evidence/20261129_piper_replay/      # first supervised replay record
├── VERSION
├── README.md / README.zh-CN.md
├── ROADMAP.md / CHANGELOG.md / ACCEPTANCE.md
└── LICENSE-REVIEW.md
```

## Requirements

- Python 3.11–3.12 with `pip`; the backend pins FastAPI, uvicorn, pydantic,
  PyYAML, numpy and websockets. `pytest` and `httpx` are the test extras. The local
  `packages/jcheng_core` package supplies the shared statistics and point-cloud
  primitives and is installed separately (editable, no PyPI dependency).
- Node.js 20 and npm for the frontend; `npm ci` installs the locked toolchain.
- No ROS installation at any stage: the Studio is an HTTP/WS client and never
  joins a DDS graph.
- A `jcheng-system` gateway reachable on the operator network for any runtime
  work; the gate itself needs no robot and no network listener. The read-only
  `/v1` diagnostics use `ARMPI_GATEWAY_V1_URL` and `ARMPI_GATEWAY_V1_TOKEN`
  (see [GATEWAY_V1.md](docs/GATEWAY_V1.md)); the legacy adapter uses the
  separate `ARMPI_GATEWAY_URL` / `ARMPI_GATEWAY_TOKEN`.
- Remote access is **not** a URL token. The default bind is loopback; a
  non-loopback bind requires `JCHENG_STUDIO_BACKEND_TOKEN` (legacy
  `ARMPI_BACKEND_TOKEN`) and exchanges it once for an HttpOnly,
  SameSite=Strict session cookie at the login shell. Query-string tokens are
  rejected. Put TLS/reverse-proxy protection in front of a remote bind and
  never disable certificate verification.
- Canonical and legacy environment names, defaults and the conflict rule are
  listed in [CONFIGURATION.md](docs/CONFIGURATION.md).
- Operator-side storage for session records and exports, outside this
  repository (`~/.local/state/armpi-studio/`). The M2a store defaults to
  `sessions.db`; override `ARMPI_SESSION_DB` / `ARMPI_SESSION_EXPORTS` if
  needed. Gateway credentials live in `~/.config/armpi-studio/studio.env`
  (0600) and never enter git.
- The production URDF is vendor-derived and is not shipped. Set
  `ARMPI_URDF_PATH` to a read-only copy if the visual workbench needs it; the
  tests use a project-authored kinematic fixture.

## Quick start

```bash
# Static gate, admission manifest and document set.
python3 -m pytest -q tests
bash scripts/check_repo_gate.sh

# Backend (mock mode; no robot, no gateway).
python3 -m venv backend/.venv
cd backend
.venv/bin/pip install -e '.[dev]' -c constraints.txt
.venv/bin/pip install -e ../packages/jcheng_core --no-deps
.venv/bin/python -m pytest tests
cd ..

# Frontend build.
cd frontend && npm ci && npm run build; cd ..

# Full offline gate: repo, backend, frontend, build, mock E2E, consistency.
bash scripts/check_studio_offline.sh

# Start the console (mock by default).
tools/studio/start_studio.sh

# Offline demo: every page with mock data, labelled DEMO, no motion.
tools/studio/start_studio.sh --demo
```

The gate checks the document set, the admission manifest, relative links,
secrets, session databases, operator env files, model weights, recorded data
and the test modules. It touches no robot, opens no device and joins no DDS
domain.

## Validation status

| Claim | Status | Evidence |
|---|---|---|
| Repository gate, manifest and document set pass | Verified (L0, 2026-11-26) | [`evidence/20261126_replay/`](evidence/20261126_replay/README.md) |
| Backend suite | Verified (L1, 2026-12-17: 498 passed, 2 skipped; 2026-12-16: 497 passed, 2 skipped; 2026-12-11: 383 passed) | `backend/tests/`; local run with the backend venv |
| Capability registry keeps all 19 rows visible in hardware read-only and demo | Verified (L2, hardware read-only + demo, 2026-11-27) | [`backend/tests/test_capabilities.py`](backend/tests/test_capabilities.py); [evidence](evidence/20261127_capabilities/README.md) |
| Offline demo mode requires mock, is labelled DEMO and never executes motion | Verified (L1, 2026-11-27) | [`backend/tests/test_capabilities.py`](backend/tests/test_capabilities.py); [demo payload](evidence/20261127_capabilities/demo-capabilities.json) |
| Read-only `/v1` REST client (health, contract, state, safety) | Verified (L2, mock gateway, 2026-11-26) | [`backend/tests/test_gateway_v1.py`](backend/tests/test_gateway_v1.py); [evidence](evidence/20261126_gateway_v1/README.md) |
| Read-only `/v1/ws/state` subscription | Verified (L2, mock gateway, 2026-11-26) | [`backend/tests/test_gateway_v1_stream.py`](backend/tests/test_gateway_v1_stream.py); [evidence](evidence/20261126_gateway_ws/README.md) |
| WS interop with the real `jcheng-system` read-only gateway | Verified (L2, loopback, 2026-11-26) | [`evidence/20261126_gateway_ws/integration.txt`](evidence/20261126_gateway_ws/integration.txt) |
| M2a session lifecycle, authorization refusal, seal/export hash and redaction | Verified (L2, mock gateway, 2026-11-26) | [`backend/tests/test_sessions.py`](backend/tests/test_sessions.py); [evidence](evidence/20261126_sessions/README.md) |
| Contract adoption: `jcheng-interfaces` v0.9.0 (`>=0.9,<0.10`, hash `sha256:e2688e93…`) | Verified (L0, 2026-12-08; the deployed gateway may report an older hash and is rejected unless explicitly configured) | `capability.yaml`; `backend/app/adapters/gateway_v1.py`; [`tests/test_contract.py`](tests/test_contract.py) |
| M2b joint intent validate + execute with a system lease (operator-supplied, or requested and released by the Studio per intent); one real PiPER joint step completed | Verified (L2 mock, 2026-11-26; auto-lease 2026-11-30; L5 real gateway, 2026-12-01) | [`backend/tests/test_gateway_v1_intent.py`](backend/tests/test_gateway_v1_intent.py) (12 tests); [evidence](evidence/20261201_piper_m2b_step/README.md) |
| M2b execute timeout sized by the command duration (`max(timeout_s, duration_s + 10 s)`) | Verified (L2, mock, 2026-11-30; a supervised 3.0 s step then completed, L5 real gateway, 2026-12-01) | [`backend/tests/test_gateway_v1_intent.py`](backend/tests/test_gateway_v1_intent.py); [evidence](evidence/20261201_piper_m2b_step/README.md) |
| M3 offline replay keeps commanded and measured separate, computes a joint delta only when the joint order is recorded, and exports a hashed analysis | Verified (L2, offline, 2026-11-26) | [`backend/tests/test_session_replay.py`](backend/tests/test_session_replay.py); [evidence](evidence/20261126_replay/README.md) |
| PiPER X replay relay: validate/execute with a short-lived system lease requested per call (an explicit operator-supplied pair still wins) and released afterwards, a Studio preview token and a system-issued confirmation phrase (passed internally since 2026-11-30) | Verified (L2 mock, 2026-11-29; L5 real gateway smoke, 2026-11-30) | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py); [evidence](evidence/20261130_piper_auto_lease/README.md) |
| Device console router: forwarded catalog/devices, guarded switch, busy lease refusal, WebSocket proxy and per-console config validation | Verified (L1/L2, mock, 2026-11-29) | [`backend/tests/test_console_router.py`](backend/tests/test_console_router.py) |
| PiPER capture-vs-replay writer guard: `capture_connected`, `ready=false` and `REPLAY_CAPTURE_CONNECTED` | Verified (L1, mock, 2026-11-29) | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py) |
| PiPER capture surface: loopback client, token relay, camera MJPEG relay, episode edits, exclusion and conversion trigger | Verified (L1/L2, mock/dry-run, 2026-11-29) | [`backend/tests/test_capture_web.py`](backend/tests/test_capture_web.py); [`docs/CAPTURE.md`](docs/CAPTURE.md) |
| First real capture session: connect + both cameras, 63.6 s episode, note edit, 2 s excluded test episode, conversion kept `[0]` / dropped `[1]` | Partially verified (L5, hardware, 2026-11-30; surface validation, not training data) | [`evidence/20261130_piper_capture_session/`](evidence/20261130_piper_capture_session/README.md) |
| One-command capture stack: first real service/tunnel/Studio run; `ORIN_HOST`/`ORIN_SSH_PORT` host-port fix | Partially verified (L0/L5, hardware, 2026-11-30; happy path only) | [`tools/studio/start_capture.sh`](tools/studio/start_capture.sh); [`evidence/20261130_piper_capture_session/`](evidence/20261130_piper_capture_session/README.md) |
| PiPER one-click replay: request a short lease, `validate` then `execute` in one action, system phrase passed internally, preview token bound to the trajectory hash and holder | Verified (L2 mock, 2026-11-30; L5 real gateway, 2026-11-30) | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py); [`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md); [evidence](evidence/20261130_piper_auto_lease/README.md) |
| PiPER registered poses and planner: typed catalog entries; a two-point measured-to-pose plan at ≤3 deg/s with a firmware-envelope check, no command | Verified (L1, mock, 2026-11-30) | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py); [`backend/tests/test_devices.py`](backend/tests/test_devices.py) |
| Real teach-episode export/replay: EP50, 20 points / 24.0 s, `COMPLETED`, bus-verified target, ≤0.14 deg error, leader tx unchanged | Partially verified (L5, hardware, 2026-11-29) | [`evidence/20261129_piper_teach_replay/`](evidence/20261129_piper_teach_replay/README.md) |
| Registered-pose arrival: 视野垂直位, 2 points / 25.0 s, `COMPLETED`, bus-verified target, ≤0.08 deg error | Partially verified (L5, hardware, 2026-11-30) | [`evidence/20261130_piper_pose_arrival/`](evidence/20261130_piper_pose_arrival/README.md) |
| Physical stop measurement: `STOP_LATCHED` + `ABORTED` (23 ms HTTP stop), firmware emergency_stop/standby, unbraked post-stop motion j2 −10.3° / j3 +6.6° / j4 +15.1°, final outside the envelope; one resume frame clears the e-stop | Partially verified (L5, hardware, 2026-11-30; not a hold or e-stop) | [`evidence/20261130_piper_stop_measurement/`](evidence/20261130_piper_stop_measurement/README.md) |
| Frontend production build passes | Verified (L0, 2026-12-16: index 430.38 kB / 136.13 kB gzip; 2026-12-11: 566.97 kB / 169.03 kB) | `npm run build` |
| No device path, DDS/ROS interface, vendor topic or motion call appears in scanned code, config or scripts | Verified (L0, 2026-11-26) | `tests/test_no_hardware.py`; [gate record](evidence/20261126_replay/gate.txt) |
| Mock HTTP API paths (preview, execute, peripherals, task plan) | Verified (L2, mock only, 2026-11-26) | `backend/tests/` |
| T12-A simulation-only execution path | Verified (L1, mock, 2026-12-03) | [`backend/tests/test_simulation_decoupling.py`](backend/tests/test_simulation_decoupling.py); [`backend/tests/test_task.py`](backend/tests/test_task.py) |
| T12-B legacy motion retirement | Verified (L1/L2, mock, 2026-12-03): `/api/motion/execute`, `/stop` and `/api/chassis/pulse` return 410 `LEGACY_MOTION_DISABLED`; hardware legacy dispatch removed; Mock simulation retained | [`backend/tests/test_legacy_motion_disabled.py`](backend/tests/test_legacy_motion_disabled.py); [`docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md`](docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md); [`docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.json`](docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.json) |
| PiPER overview camera feeds and consolidated profile | Verified (L1/L2, mock, 2026-12-03): the overview carries the two camera feeds; the full profile moved after diagnostics | `frontend/src/pages/devices/PiperOverview.tsx`, `PiperProfile.tsx`; `configs/devices/catalog.yaml` |
| Independent camera preview relay | Removed (2026-12-03): the relay added the same day was retired; the Studio does not open or preview the PiPER cameras directly | `CHANGELOG.md`; `frontend/src/pages/devices/PiperOverview.tsx` |
| Unified workbench styling; data-collection inventory removed; PiPER teaching page retired | Verified (L0/L1, 2026-12-11): production build passes; old links redirect and older backends' `teach` function is filtered | `frontend/src/workbench-theme.css`, `AppShell.tsx`, `devices/DeviceCatalog.tsx`; `frontend/src/App.tsx`; `backend/tests/test_devices.py` |
| Data capture and review workbenches; capture targets; local ckw episode reviews | Verified (L1/L2, mock/offline, 2026-12-11): the backend test suite include the new capture/route coverage; the review store is a separate SQLite DB | `backend/app/api/ckw_review.py`, `adapters/capture_targets.py`; `frontend/src/features/dataset-qc/`; `docs/DATASET-QC-PREVIEW.md` |
| PiPER X + DexHand021 S local workstation bridge | Verified (L1, mock/offline, 2026-12-11): fixed endpoint allowlist, same-origin command check, 4 KiB body bound, non-loopback read-only | `backend/app/workstation.py`; `frontend/src/pages/devices/PiperDexHandWorkstation.tsx`; `configs/devices/catalog.yaml`; `backend/tests/test_devices.py` |
| PiPER X + DexHand021 S bench workstation service (#69, #71, #73) | Bench-scoped hardware record in PR #69/#70 (2026-12-14 tested bench arm+hand motion); #71 automatic feedback re-arm verified offline; #73 manual feedback restoration recorded as a declared bench observation; offline tests 37 passed (2026-12-16); no evidence bundle in this repository, production/other firmware unverified | `tools/workstation/workstation_service.py`; `tools/workstation/test_workstation_offline.py` |
| 0.12.0 LAN capture intake, shared review, registration, audit and release validation (#74) | Verified (L1/L2, mock/offline, 2026-12-16); no physical motion, new recording or ecosystem deployment claimed | `backend/app/lan/`; `backend/app/dataset_review/`; `backend/app/review_intake/`; `tools/studio/lan_release.py`; `tests/test_lan_release.py`; [`docs/LAN_WORKBENCH.md`](docs/LAN_WORKBENCH.md) |
| Studio navigation and entry unification (#67, #75, #76) | Verified (L0/L1, mock/offline, 2026-12-16); no hardware | `frontend/src/workbenchNavigation.ts`; `frontend/e2e/workbench.spec.ts`; `backend/tests/test_studio_entry.py` |
| Supervised replay acceptance (ST-23) | Verified (L5, one supervised session on one follower arm, 2026-12-16): 8 s smoke `COMPLETED` / `bus_verified=true`; in-flight Studio stop `STOP_LATCHED` + `ABORTED`, sampled post-stop delta 0.0°, reset to `DISARMED`; software stop, not an e-stop | [`evidence/20261216_piper_replay_v013_hardware_acceptance/`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md); [`evidence/20261216_piper_replay_v013_acceptance/`](evidence/20261216_piper_replay_v013_acceptance/README.md) |
| Playwright browser E2E (mock suite) | Verified (L2, mock, 2026-12-17): 47/47 mock specs plus 4/4 pose/task specs passed locally, including 19/19 accessibility/layout tests; no hardware or real gateway | `frontend/e2e/`; local `npx playwright test` |
| Legacy gateway integration (read-only or motion) | Unverified | The legacy adapter is not exercised here |
| Hardware acceptance (M4) | Verified (L5, one supervised session, 2026-12-01); the stop latch was armed but not triggered | [`evidence/20261201_piper_m4/`](evidence/20261201_piper_m4/README.md) |
| Hardware motion | Partially verified (supervised replay + stop test 2026-11-29; real EP50 teach replay 2026-11-29; registered-pose arrival 2026-11-30; physical stop measurement 2026-11-30; M2b joint step 2026-12-01; M4 acceptance 2026-12-01; 2026-12-16 supervised replay acceptance: one follower arm, smoke + in-flight software stop) | `jcheng-system/e2e/reports/20261129_piper_replay/`; [`evidence/20261129_piper_teach_replay/`](evidence/20261129_piper_teach_replay/README.md); [`evidence/20261130_piper_pose_arrival/`](evidence/20261130_piper_pose_arrival/README.md); [`evidence/20261130_piper_stop_measurement/`](evidence/20261130_piper_stop_measurement/README.md); [`evidence/20261201_piper_m4/`](evidence/20261201_piper_m4/README.md); the stop is not a hold or physical e-stop; the 2026-11-30 post-stop pose left the firmware envelope (j2/j3) |

Full report: [ACCEPTANCE.md](ACCEPTANCE.md).

## Related repositories

- [`jcheng-interfaces`](https://github.com/JCHENG-Robotics/jcheng-interfaces) — gateway OpenAPI, WS envelope, message schemas and contract hash.
- [`jcheng-system`](https://github.com/JCHENG-Robotics/jcheng-system) — privileged runtime; gateway owner and the only origin of motion.
- [`jcheng-perception`](https://github.com/JCHENG-Robotics/jcheng-perception) — advisory perception targets, surfaced through the gateway.
- [`jcheng-ops`](https://github.com/JCHENG-Robotics/jcheng-ops) — Studio watchdog and unattended health, owned outside this repository.
- [`jcheng-manipulation`](https://github.com/JerichoCheng/jcheng-manipulation) — frozen `v1.0.0` baseline that supplied the ported console and still hosts the robot-side gateway and hardware evidence.
- [`.github`](https://github.com/JCHENG-Robotics/.github) — ecosystem roadmap, changelog, acceptance and the repository taxonomy.

## License

MIT License — Copyright (c) 2026 Kewei (Jericho) Cheng. See
[`LICENSE`](LICENSE) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
Third-party dependencies remain under their own licenses listed in the release
[SBOM](release/1.0.0/sbom.cdx.json); the two manufacturer device thumbnails
(HiWonder ArmPi Ultra and AgileX PiPER X) are excluded from the MIT license as
recorded in the notices. Session records, datasets, model weights and exported
operator evidence live outside this repository and are not covered by this
license. The review record is [LICENSE-REVIEW.md](LICENSE-REVIEW.md).
