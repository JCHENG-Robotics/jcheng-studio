# Evidence — device-first console (2026-11-28)

> Scope: Studio device catalog, `GET /api/devices`, the device picker, the
> per-device workspaces (ArmPi Ultra, PiPER X, AR5) and the legacy-route
> redirects. Mock/offline only.
> No hardware session, no PiPER X unit, no AR5 controller and no device was
> opened. No DDS domain was joined.

## Environment

- Host: operator workstation, Linux, Python 3.12 (`backend/.venv`).
- Frontend: Node/Vite build (`frontend/`).
- Backend mode: `mock` with an explicit `SIMULATION` source label.
- Catalog snapshot: `jcheng-devices` working tree, 2026-11-28 (uncommitted
  device-registration work at snapshot time; hashes pin what was reviewed).

## Commands and results

| Command | Result | Log |
|---|---|---|
| `backend/.venv/bin/python -m pytest -q` | 243 passed, 1 warning (23 s) | [`backend-tests.txt`](backend-tests.txt) |
| `cd frontend && npm run build` | TypeScript + Vite production build passed | [`frontend-build.txt`](frontend-build.txt) |
| `bash scripts/check_repo_gate.sh` | Repository gate OK (13 tests) | [`gate.txt`](gate.txt) |
| `GET /api/devices` (mock, in-process) | 200, three devices, statuses as recorded | [`devices-api.json`](devices-api.json) |

The device-specific tests are in `backend/tests/test_devices.py`:

- catalog loads; the three pivot devices are registered; PiPER X has six
  joints and its seven functions;
- the API keeps every surface visible; static profile is `available`, live
  PiPER X surfaces are `not_connected` when the backend is bound to ArmPi,
  teach/replay/execute are `planned` with P3a/P3b/P3c;
- an unknown `ARMPI_DEVICE` fails startup;
- an active PiPER X without a gateway reports `not_configured`, and with an
  unreachable gateway reports `degraded`;
- an unknown capability or duplicate route is rejected by the catalog loader.

## Status snapshot (mock backend, bound to ArmPi)

```text
hiwonder.armpi-ultra  simulated     11 functions (7 available, 2 read_only,
                                    1 degraded, 1 not_configured)
agilex.piper-x       not_connected  1 available (profile), 3 not_connected,
                                    3 planned (P3a/P3b/P3c)
rokae.ar5            planned        2 planned
```

## Second binding check (`ARMPI_DEVICE=agilex.piper-x`)

The demo backend was restarted on `127.0.0.1:8021` with
`ARMPI_DEVICE=agilex.piper-x` (mock mode, no gateway). `GET /api/devices`
reported:

```text
agilex.piper-x       active          binding not_configured
  overview/joints/diagnostics  not_configured
  profile                      available
  teach/replay/execute         planned (P3a/P3b/P3c)
hiwonder.armpi-ultra inactive        all 11 functions not_connected
rokae.ar5             inactive        planned
```

The topbar then hides the ArmPi live-state chips and shows the PiPER X
binding, "本地适配器 ArmPi（未绑定）", "运动权威：无", "设备访问 none" and
"停止本后端"; the status bar drops the ArmPi mapping/limit identifiers. ArmPi
mock state is not presented as PiPER X state. The picker card for PiPER X shows
"本后端已绑定" and "未配置", while the ArmPi card shows "未接入".

## UI check

The built SPA was served by the demo backend on `127.0.0.1:8020` and opened in
the in-app browser. The picker, the PiPER X overview/profile/joints/teach/
diagnostics pages, the ArmPi overview and the `/joints` redirect were
inspected. Mock data only; no screenshot or recording is committed.

## Not covered

- PiPER X P2 read-only feedback and P3a/P3b/P3c execution: not implemented in
  `jcheng-system`; the workspace shows `not_configured`/`planned`.
- AR5 identity gate, SDK, URDF, controller and hardware: not verified.
- Playwright E2E: specs were updated to the new entry path but not run in this
  session.
- Hardware: no real-robot motion, no device access, no calibration.

The status vocabulary and evidence rules follow the repository README; this
record is L0/L1 evidence for the console admission scaffold, not hardware
validation.
