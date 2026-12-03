# T12-B Legacy Motion Retirement

## Production changes

- `POST /api/motion/execute`, `/stop`, `/api/chassis/pulse` always return 410
  `LEGACY_MOTION_DISABLED`; no simulation binding.
- Legacy double-switch (`ARMPI_MODE=legacy` + `ARMPI_ENABLE_LEGACY_MOTION=1`)
  is ignored; settings always report `legacy_motion_enabled=False` and a
  retirement warning.
- `HardwareAdapter` legacy dispatch/profile/chassis implementations and path
  constants removed; dispatch raises, stop returns `STOP_UNKNOWN` without a
  transport request.
- Internal Mock execute/profile/stop/chassis remains via `Mode.MOCK` +
  adapter `is_simulation`; results are `simulated: true`.
- `legacy_motion.py` replaced by `legacy_error.py`; no `/motion/dispatch`
  reference left in production code.
- Read-only gateway, System-authorized intent, System Stop and device switching
  are unchanged.

## QA correction (T12B-QA-01..04)

- Restored Task HTTP business coverage with internal Mock setup:
  `test_task_api_plan_and_verify`,
  `test_task_api_selects_a_form_and_rejects_an_unknown_one`.
- Migrated chassis: `test_chassis_internal_mock_parameters_and_results` plus
  permanent 410 coverage in `test_legacy_motion_disabled.py`.
- Added simulation invariants:
  `test_mock_idempotency_preview_and_stop_invariants`,
  `test_all_mock_operations_avoid_hardware_transport`.
- Restored `@_locked` on `HardwareAdapter.stop` and `drain_events`.
- Updated `docs/INTEGRATION.md` to retirement semantics; historical records
  retained.

## Test migration tracking (290 -> 279)

| Original | New | Reason |
|---|---|---|
| 10 `test_hardware_motion.py` legacy dispatch/stop/chassis success or network tests | 2 retirement tests (`dispatch`, `profile`, `stop`, `chassis`) | Old transport success paths are retired; no transport request/no physical-stop claim |
| 5 `test_api.py` legacy execute/preview/idempotency/stop success tests | 410 contract in `test_legacy_motion_disabled.py`; invariants in `test_mock_idempotency_preview_and_stop_invariants` | Retired HTTP contract; internal lifecycle retained |
| 3 `test_task.py` HTTP execute/chassis setup tests | Restored Task HTTP tests with internal Mock setup; chassis migrated to `test_chassis_internal_mock_parameters_and_results` | No new Mock HTTP API; HTTP motion retired |
| 2 Hardware legacy gate tests | Rewritten to 410/no-adapter assertions | Same safety intent, retired contract |

No test was skipped or xfailed; no assertion was weakened to gain green.

## Verification

- Backend: **279 passed**
- Frontend build: OK
- Repository gate: OK
- Pyflakes: clean
- Ops scan: 29 findings vs 34 baseline (F401 reduction from removed legacy
  tests/imports); no new non-F401 finding
- Unwaived boundary check: B4 absent; remaining B8/B10 are pre-existing config
  provenance findings
- CI: filled by PR run
- External legacy operators: migration state unknown; permanent 410 is the
  accepted compatibility change.

## Limits

- No real robot, gateway, CAN/DDS or physical stop validation.
- B4 waiver retained; removal is T12-C scope.

## QA-02 final node IDs

- `tests/test_simulation_decoupling.py::test_mock_idempotency_preview_and_stop_invariants`:
  dispatch count 1 on replay; `PREVIEW_REUSED` with original token/command;
  Requested/Validated/Dispatched/Observed/Completed; joint state list;
  `StopObserved` + `simulated=True` + non-hardware evidence.
- `tests/test_simulation_decoupling.py::test_all_mock_operations_avoid_hardware_transport`:
  actual Mock execute/profile/stop/chassis, profile call count > 0, HardwareAdapter
  and GatewayClient patched to fail.
- `tests/test_hardware_motion.py::test_legacy_hardware_dispatch_is_retired` and
  `::test_legacy_hardware_stop_and_chassis_are_retired`: fake gateway post count
  unchanged; `StopState.STOP_UNKNOWN`; evidence exactly
  `no transport request was sent`.
