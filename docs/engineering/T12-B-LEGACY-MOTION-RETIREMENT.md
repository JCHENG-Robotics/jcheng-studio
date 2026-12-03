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

## Test migration tracking (290 -> 274)

| Original | New | Reason |
|---|---|---|
| 10 `test_hardware_motion.py` legacy dispatch/stop/chassis success or network tests | 2 retirement tests (`dispatch`, `profile`, `stop`, `chassis`) | Old transport success paths are retired; no transport request/no physical-stop claim |
| 5 `test_api.py` legacy execute/preview/idempotency/stop success tests | Legacy 410 coverage in `test_legacy_motion_disabled.py` | Retired HTTP contract; internal simulation covered elsewhere |
| 3 `test_task.py` HTTP execute/chassis setup tests | Internal simulation coverage in `test_simulation_decoupling.py`; task plan/verify still covered by internal task tests | No new Mock HTTP API; HTTP motion retired |
| 2 Hardware legacy gate tests | Rewritten to 410/no-adapter assertions | Same safety intent, retired contract |

No test was skipped or xfailed; no assertion was weakened to gain green.

## Verification

- Backend: **274 passed**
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
