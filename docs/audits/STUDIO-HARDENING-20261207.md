# Studio hardening audit — STUDIO-HARDENING-20261207

> Task document: `JCHENG_STUDIO_ZCODE_REMEDIATION.md` v1.0 (2026-12-07).
> This audit records only work actually performed in this task. It does not
> claim that every latent defect in the repository has been found.

## 1. Baseline

| Item | Value |
|---|---|
| Repository | `JCHENG-Robotics/jcheng-studio` |
| Remote | `git@github.com:JCHENG-Robotics/jcheng-studio.git` |
| Review start SHA (task document) | `0e78ff96a05b587a5fed7abc781eaf55f2740401` |
| `BASE_SHA` used for this work | `0e78ff96a05b587a5fed7abc781eaf55f2740401` (`origin/main`, fetched 2026-12-08) |
| Work branch | `fix/studio-hardening-20261207` |
| Worktree | `~/01_Projects/jcheng-robotics/.worktrees/studio-hardening-20261207` (host-local, not a repository path) |
| Open PRs at start | #49 `docs: sync progress through 2026-12-07` (docs only) |
| Required check | `studio-gate` (branch protection, `enforce_admins=true`) |
| Rulesets | `merge-queue` (SQUASH, ALLGREEN) |
| Product `VERSION` | `0.11.0` |
| Backend package version | `0.7.0` (`backend/pyproject.toml`, `app/__init__.py`) |
| Frontend package version | `1.0.0` (`frontend/package.json`) |
| Pinned interfaces | `0.9.0`, `sha256:e2688e93…` |

### 1.1 Baseline test runs (before any change)

Environment: Linux, Python 3.12.3, Node 24.22.3, npm 11.19.1, Playwright
1.65.1 with the cached Chromium build. Backend dependencies were installed in
an isolated venv outside the repository
(`~/.cache/studio-hardening-20261207/venv`). All test processes were started
with a sanitised environment (no gateway/capture/SSH/ROS variables).

| Command | Result | Notes |
|---|---|---|
| `python -m pytest -q tests` (root) | **15 passed**, exit 0 | Contract/no-hardware checks |
| `python -m pytest tests -o addopts='' -q` (`backend/`) | **279 passed**, exit 0, 37.67 s | Warnings: OpenTelemetry deprecation from FastAPI, `httpx` TestClient deprecation |
| `bash scripts/check_repo_gate.sh` | exit 0 | Document set, no LICENSE, secrets, weights, links |
| `npm test` (`frontend/`) | exit 0, **0 tests collected** | `vitest.config.ts` sets `passWithNoTests: true` |
| `npm run build` (`frontend/`) | exit 0 | 85 modules, 453.46 kB JS |
| `npx playwright test` (mock) | **7 passed, 3 failed**, exit 1 | Failures recorded below |

Baseline E2E failures (pre-existing, not introduced by this task):

1. `e2e/dashboard.spec.ts` › *navigates the eight console pages* — strict-mode
   violation: `getByRole("link", { name: "总览" })` also matches “功能总览”.
2. `e2e/motion-flow.spec.ts` › *lease → preview → confirm → execute completes*
   — the test expects the retired legacy `/api/motion/execute` to complete;
   the endpoint now returns `410 LEGACY_MOTION_DISABLED`.
3. `e2e/visual.spec.ts` › *URDF model…* — `configs/urdf/armpi_ultra.xacro` is
   not shipped (vendor-derived asset), so the page correctly renders “没有可
   渲染的模型”. The suite did not provide the test fixture URDF.

These failures are themselves evidence for ST-17/ST-18: the E2E suite was not
part of any required check and had drifted from the product semantics.

### 1.2 Environment isolation

- Dedicated worktree at `~/01_Projects/jcheng-robotics/.worktrees/studio-hardening-20261207`.
- Dedicated Python venv outside the repository.
- Dedicated temporary root for databases, trajectories and browser artifacts
  (`STUDIO_TEST_ROOT`, default under the system temp dir).
- Offline entry point refuses to start when a hardware switch or a real
  gateway/capture/teleop URL is present in the environment. No real robot,
  CAN, serial, DDS or SSH path was used in this task.
- No `production` lock, deployed contract, real calibration, dataset or user
  database was modified.

## 2. Scope of the review

Reviewed server entry points, REST/WS routes, device routing, capture/replay/
stop flows, authentication, sessions, persistence, error handling and
shutdown; all front-end routes, shared state, network requests, source labels,
status copy and dangerous-action entries; device catalog, profile projection,
configuration loading, environment aliases, launchers, package metadata, CI,
test scripts and current documentation.

Search inventory (sources, not verdicts): `TODO`, `FIXME`, bare `pass`,
broad `except`, default-success, missing-value-to-zero, unbounded retry,
retried writes, token-in-URL, duplicated contract constants, hardware
switches. All confirmed items are in the findings ledger.

Four artifacts are maintained:

| Artifact | Purpose |
|---|---|
| `docs/audits/STUDIO-HARDENING-20261207.md` | This audit: baseline, scope, evidence, decision |
| `docs/audits/studio-hardening-findings.json` | Machine-readable findings ledger |
| `docs/TERMINOLOGY.md` | Product identity, status, capability and safety wording |
| `docs/operations/STUDIO_RECOVERY.md` | UNKNOWN, stop, disconnect, migration/rollback |

## 3. Findings summary

See `studio-hardening-findings.json` for the full ledger (preconditions,
reproduction, root cause, fix, tests, commit, external dependency, residual
risk). This section is updated after the verification stage.

### 3.1 Confirmed source-visible defects (initial review)

| ID | Severity | Initial observation |
|---|---|---|
| ST-01 | P1 | Capture status errors are folded into `connected=False`; replay can fail open |
| ST-02 | P1 | Abandoned-lease reconciliation ignores `released=False` and records a fake release |
| ST-03 | P1 | UNKNOWN is not persisted; new execute / restart can bypass recovery |
| ST-04 | P1 | Replay client does not verify the deployed contract; preview lacks device/contract/profile binding |
| ST-05 | P1 | `ready` uses exclusion, so `DISARMED`/`MOTION_ACTIVE` can look executable |
| ST-06 | P1 | Router writes are not bound to a device context; stale tabs can write to a new active device |
| ST-07 | P1 | Stop copy promises a hold; the stop button depends on telemetry readiness |
| ST-08 | P1 | Only `studio-gate` is required; backend/frontend tests are not aggregated; E2E never runs in CI |
| ST-09 | P1 | `VITE_API_TOKEN` is embedded in the client bundle; long-lived token in URLs/WS |
| ST-10 | P2 | Polling can overlap and late responses can overwrite newer state |
| ST-11 | P2 | Missing numeric values are rendered as `0`; response validation is partial |
| ST-12 | P2 | One click validates and executes without a reviewable preflight |
| ST-13 | P2 | Version and contract descriptions contradict each other |
| ST-14 | P2 | `ARMPI_*`/`JCHENG_*` aliases have no conflict rule |
| ST-15 | P2 | Episode quality/exclusion/export linkage is incomplete |
| ST-16 | P2 | Replay module carries validation, transport, admission and state recovery |
| ST-17 | P1/P2 | E2E launcher hardcodes a machine-local venv, inherits the host environment and reuses servers |
| ST-18 | P2 | legacy 410 behaviour and UI entries were inconsistent (Joint Control still offered an execute button that always 410s) |
| ST-19 | P2 | Audit failure, atomic import, preview cleanup and concurrent writes need hardening |
| ST-20 | P2 | Backend transitive dependencies are not locked; frontend unit gate passes with zero tests |
| ST-21 | P2 | Background ticker exceptions can kill telemetry silently; no shutdown/resource test |
| ST-22 | P2 | No error boundary around a device surface; accessibility checks absent |

New findings from the full-repository review are recorded from `ST-23`
onwards in the ledger.

### 3.2 Final disposition (2026-12-08)

The authoritative machine-readable ledger is
`docs/audits/studio-hardening-findings.json` (31 findings).

| Status | Count | Items |
|---|---|---|
| `FIXED_VERIFIED` | 26 | ST-01 … ST-14, ST-17 … ST-21, ST-24 … ST-30 |
| `BLOCKED_EXTERNAL` | 2 | ST-15 (capture API stable id/quality/manifest), ST-23 (published trajectory point schema vs deployed gateway) |
| `OPEN` | 3 | ST-16 (P2 module-size debt; persistence extracted), ST-22 (P2 full accessibility audit), ST-31 (P2 dependency advisories need an approved major upgrade) |
| `NOT_APPLICABLE_WITH_EVIDENCE` | 0 | — |

No item was closed by deleting a test, lowering an assertion or changing only
copy. The legacy 410 invariants, the no-hardware scan, the repository gate and
the contract pin remain in force.

### 3.2.1 Commits in this task

| Commit | Subject | Scope |
|---|---|---|
| `18dc7e8` | docs(studio): record the hardening baseline and terminology | Baseline, terminology, recovery, ledger skeleton |
| `0bcd6a5` | ci(studio): aggregate offline verification into the required gate | CI, offline entry, launchers, E2E, build guard, dependency lock |
| `6b4517b` | fix(studio): fail closed and persist unknown replay outcomes | Backend replay admission, operation ledger, lease/audit handling |
| `3de1f50` | fix(studio): fence device context and bound remote authentication | Router context, device stop, session auth, ticker, env aliases |
| `9e6b8cc` | fix(studio): review replay preflight and fence asynchronous UI state | Frontend preflight, auth shell, polling, legacy surface retirement |
| `4540641` | docs(studio): align terminology, versions and operational limits | README, changelog, acceptance, configuration, audit decision |
| `f9cc2c3` | fix(studio): keep auth endpoints on the router boundary | Router auth routing + regression test |
| `9c12985` | fix(studio): serialize replay dispatch per console | Per-console execute lock + concurrency test |
| `4713800` | fix(studio): compare preview expiry on the wall clock | Preview TTL prune + regression test |

### 3.3 Verification actually run

All commands below were run in this worktree with an isolated venv and a
sanitised environment (no gateway/capture/teleop/SSH/ROS variables).

| Command | Result |
|---|---|
| `python -m pytest -q tests` (root) | 15 passed |
| `python -m pytest tests -o addopts='' -q` (backend) | **317 passed**, 2 warnings (upstream FastAPI/httpx deprecations), ~48 s |
| `npm test` (frontend) | **14 passed** (format, context, single-flight) |
| `npm run build` | exit 0, 88 modules, 464.5 kB |
| `bash scripts/check_build_secret_guard.sh` | exit 0; secret-like `VITE_*` values refused; dist clean |
| `python3 scripts/check_studio_consistency.py` | exit 0 |
| `bash scripts/check_gate_logic.sh` | exit 0; failure/cancelled/skipped/missing all fail |
| `npx playwright test` (default mock, 3 servers) | **15 passed** |
| `E2E_POSE=1 npx playwright test` | **4 passed** |
| `bash scripts/check_studio_offline.sh` | **8 steps, exit 0** |
| GitHub PR #50 workflow run `47953748608` | **success**: repo-hygiene, backend-tests, frontend-tests, frontend-build, mock-e2e, consistency, studio-gate all success |

The PR check `studio-gate` is green on the draft PR. `merge_group` was not
exercised: enqueuing a PR requires merge authority, which this task does not
have; the same six jobs are configured for `merge_group`.


The offline gate logs are retained under
`~/.cache/studio-hardening-20261207/offline-final2/logs/` on the audit host; they
are deliberately not committed (large logs/browser traces stay out of git).

## 4. Decision

**Offline code/test work is complete for the authorized scope; the product is
not released, not deployed and not hardware-verified by this task.**

- P1 Studio-side items: closed with code and regression tests (ST-01 … ST-09,
  ST-17, ST-18). ST-08's *remote* CI is verified when the draft PR runs; the
  aggregation logic itself is exercised locally.
- P2 items: ST-10 … ST-14, ST-19 … ST-21, ST-24, ST-25 closed; ST-15 and ST-23
  are external blockers; ST-16 and ST-22 stay `OPEN` as honest P2 debt.
- No real robot, CAN/serial device, DDS domain, SSH session or tunnel was used.
  No production lock, deployed contract, calibration, dataset or user database
  was modified. No merge, tag, release or deploy was performed.
- The ecosystem Agent Activity Registry CLI is not on `jcheng-ops` `main` in
  this workspace (only unmerged feature worktrees), so no activity record was
  written; this audit is the task record.

Remaining blockers and their release conditions:

1. **ST-15** — capture service must expose a stable episode id, a quality
   report and an export-manifest reference; then the Studio adapter/UI can
   link edits to quality and exports.
2. **ST-23** — contract owners and the deployed gateway must agree whether
   trajectory points include `velocities`/`accelerations`; any change needs a
   new contract tag and supervised hardware acceptance.
3. **Hardware acceptance** — replay preflight/execute, stop layers, recovery
   and the PiPER surfaces remain offline/mock verified only. A separate
   per-session operator authorization is required for any real motion.

## 5. Round 2 (2026-12-08)

### 5.1 Baseline re-verified

| Item | Result |
|---|---|
| `origin/main` at start | `6649030214312166ba9d6fbe5a12fd30def0eb55` (`fix(studio): harden replay admission… (#50)`) |
| PR #50 | merged; head `e8dedff`, merge commit `6649030` |
| Merge-queue run | `47961816034` — all 7 jobs success |
| main push run | `47962057662` — all 7 jobs success |
| Required check | `studio-gate`; 1 code-owner review; `enforce_admins=true` |
| Open PR at start | #49 only (docs sync) |
| Round-2 branch | `fix/studio-hardening-r2-20261208` off `origin/main` |
| Round-2 backend commit | `2a68d75` — capture/contract/operation-state hardening |
| Security upgrade branch | `chore/frontend-security-20261208`, commit `a057e45`, draft PR #51 |

### 5.2 Round-2 findings

| ID | Status | Subject |
|---|---|---|
| ST-32 | `FIXED_VERIFIED` | `NOT_CONFIGURED` capture admitted replay; absence was not proof of a sole writer. Now default-block, explicit attestation only. |
| ST-33 | `FIXED_VERIFIED` | `recover` could rewrite `SUBMITTING`/`RUNNING` to `RESOLVED_*` and bypass release's running check; transitions were not atomic. Now active operations are not recoverable/releasable; SQL CAS + per-service locks. |
| ST-34 | `FIXED_VERIFIED` | The real `MotionCommand` was never validated against the published schema; it omits velocities/accelerations and carries `holder`. Now the exact v0.9.0 schema is vendored/checked and execution refuses `REPLAY_CONTRACT_INVALID`. |
| ST-35 | `FIXED_VERIFIED` | Preview TTL used wall-clock time; clock jumps could extend/expire it. Now monotonic TTL with a ±86400 s jump test. |
| ST-09 | reopened → `FIXED_VERIFIED` | Cookie writes/WS accepted missing/invalid Origin; header and cookie credentials were not distinguished. Now cookie writes/WS require same-origin or an explicit allowed proxy origin; header scripts keep working. |
| ST-31 | `OPEN` (separate PR #51) | 20 Dependabot alerts. Isolated upgrade branch passes `npm audit` 0, tests/build/E2E; not merged/deployed. |
| ST-23 | `BLOCKED_EXTERNAL` | Cross-repo contract decision + hardware acceptance. Studio side now refuses the incompatible command. |

Round-1 findings keep their original evidence. ST-09 carries a `history`
array with the round-1 fix, the reopened gap and the round-2 reclosure.

### 5.3 Round-2 verification

| Command | Result |
|---|---|
| `python -m pytest tests -o addopts='' -q` (backend) | **335 passed**, exit 0, ~55 s |
| `npm test` (frontend) | 14 passed |
| `npm run build` | exit 0 |
| `npx playwright test` (mock, 3 servers) | 15 passed |
| `bash scripts/check_studio_offline.sh` | **8/8 steps, exit 0** |
| Schema validation | vendored v0.9.0 file hash matches; a contract-shaped command passes; the actual Studio command is rejected with `holder`/`velocities`/`accelerations` errors and no gateway motion call |
| Capture admission | default `NOT_CONFIGURED` blocks; attested sole-writer allows; unrecognized state blocks |
| Operation concurrency | active recover/release refused; duplicate recovery refused; concurrent release releases once; late result does not overwrite a changed state |
| Auth origins | cookie missing/invalid/foreign Origin and cross-site metadata rejected; same-origin and explicit proxy origin accepted; header scripts unaffected; cookie WS origins enforced |
| Dependency upgrade (PR #51 branch) | 14 unit, build, 15 E2E, `npm audit` 0 vulnerabilities |

Remote CI for this round:

| PR | Head | Workflow run | Result |
|---|---|---|---|
| #52 round-2 hardening | `b51e774` | `47970149227` | success: repo-hygiene, backend-tests, frontend-tests, frontend-build, mock-e2e, consistency, studio-gate |
| #51 dependency upgrade | `a057e45` | `47969507224` | success: all 7 jobs |

Both PRs are **draft**; `mergeable_state=blocked` is expected from the draft
state and the required code-owner review. No merge, enqueue, release or deploy
was performed. `merge_group` for these heads was therefore not exercised; the
same six jobs feed `studio-gate` for `merge_group`.

The r2 code does **not** make replay executable against the deployed gateway:
the published schema and the actual command disagree, so execution is
deliberately refused until the contract owners decide (ST-23). This is a
fail-closed outcome, not a release of the replay feature.

### 5.4 Round-2 decision

- Studio-side P1 gaps found in this review are closed (ST-32, ST-33, ST-34,
  ST-09 reclosure).
- ST-23 remains the cross-repo/hardware blocker; ST-15 remains the capture API
  blocker; ST-16/ST-22 remain P2 `OPEN`.
- ST-31 is fixed and verified on a separate draft PR #51, but not merged or
  deployed, so the default-branch alerts remain until review.
- No real robot, CAN/serial/DDS, SSH or tunnel was used. No production lock,
  deployed contract, tag, release, merge or deployment was changed.

## 6. Round 3 targeted closure (2026-12-08)

### 6.1 Baseline re-verified

| Item | Result |
|---|---|
| `origin/main` at start | `d7f886d33ee85b43fc5f6ce361edf45385fcd859` |
| PR #52 | merged as `8d738c7` |
| PR #51 | merged as `2e6c8bb`; parent `8d738c7` |
| Combined merge-queue run `47971251294` | 7/7 success |
| Combined main run `47971529639` | 7/7 success |
| Current main-head runs | `47972291968` (push) and `47972060135` (merge_group), both success |
| Open PRs at start | none |
| Round-3 branch | `fix/studio-hardening-r3-20261208` off `d7f886d` |
| Round-3 code commit | `a5a12e7` — lease ordering + full Origin comparison |

### 6.2 Round-3 findings

| ID | Status | Subject |
|---|---|---|
| ST-36 | `FIXED_VERIFIED` | `validate` acquired a lease before local command-shape validation; an invalid command still wrote a lease. Now local-first; no lease/motion on refusal. |
| ST-37 | `FIXED_VERIFIED` | The replay autouse command double silently applied to every test. Now an explicit fixture; real-builder tests do not use it. |
| ST-09 | reopened → `FIXED_VERIFIED` | Origin comparison was only `netloc == Host`. Now full scheme/host/effective-port normalization, default ports, WS/WSS, syntax rejection, cross-site veto and header-token exemption. |
| ST-31 | `FIXED_VERIFIED` | PR #51 merged as `2e6c8bb`; post-merge Dependabot open=0 and npm audit=0. |
| ST-23 | `BLOCKED_EXTERNAL` | Read-only decision material added; replay remains refused. |

Round-1/2 evidence is preserved. ST-09 now has three history entries (fixed,
reopened, reclosed); it is not double-counted as a new finding.

### 6.3 Round-3 changes

- **A — lease ordering**: `piper_replay_validate()` builds a placeholder-lease
  command and runs the local schema check before any lease write; then it
  acquires the auto lease and re-validates the final command. `execute` keeps
  the same local-first order. Tests use the real production builder and assert
  no `POST/DELETE /v1/leases`, no `/v1/motion/validate` and no
  `/v1/motion/execute`; only the read-only `/v1/contract` lookup is allowed.
- **B — Origin**: new `backend/app/origin.py` normalizes `(scheme, hostname,
  effective port)`; default ports 80/443; `ws`/`wss` normalize to
  `http`/`https`; path/query/fragment/userinfo are invalid; `Sec-Fetch-Site:
  cross-site` vetoes even an allowlisted origin; header-token scripts remain
  exempt. Config allowlist is canonical and rejects paths/wildcards/WS schemes.
- **C — test evidence**: the schema-valid command double is an explicit
  `schema_valid_command` fixture. State-machine tests request it; the real
  builder is exercised by `test_real_command_is_refused_before_any_lease_or_motion`,
  `test_execute_also_refuses_the_real_command_before_lease_or_motion` and
  `tests/test_contract_schema.py`.
- **D — status**: #51/#52 merged, combined CI verified, dependency scan 0.
- **E — ST-23 material**: `docs/operations/ST-23-CONTRACT-DECISION.md` records
  the read-only schema/Studio/System comparison, compatibility matrix, four
  options, migration impact and minimal cross-repo test list.

### 6.4 Round-3 verification

| Command | Result |
|---|---|
| backend `pytest` | **366 passed**, exit 0, ~57 s |
| `npm test` | 14 passed |
| `npm run build` | exit 0 |
| mock E2E | 15 passed |
| `check_studio_offline.sh` | 8/8 steps, exit 0 |
| Origin/schema/lease-order targeted tests | pass; no lease or motion on refusal |

**Three evidence classes (kept separate):**

1. **Valid command double → state machine** — verified with the explicit
   fixture (operation states, lease reconciliation, UNKNOWN recovery,
   concurrency).
2. **Real command → published contract** — verified as **rejected**; no lease
   writes and no motion call.
3. **Real command → full adapter chain success** — **not established**. This
   remains blocked on ST-23 and must not be claimed.

### 6.5 Round-3 decision

- A, B, C, D have code/tests/docs evidence; E is decision material only.
- ST-31 is closed from post-merge evidence, not from the merge alone.
- Replay remains **refused**; the task did not aim to restore real replay.
- No real robot, CAN/DDS/serial/SSH/tunnel, production lock, contract, tag,
  merge or deploy was touched.
