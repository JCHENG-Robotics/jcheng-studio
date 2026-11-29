# Device console router — mock/offline verification (2026-11-29)

> Status: **Partially verified (mock only)**. The router, per-device logical
> consoles, guarded switch, HTTP/WebSocket proxy, console-config validation and
> PiPER capture-writer guard are covered by the mock/offline suite. No hardware
> switch, device access or new motion authority is claimed.

## Scope

- `configs/consoles.yaml` + `backend/app/console_config.py`: one console entry
  per registered device; strict validation against
  `configs/devices/catalog.yaml`; a mock console cannot declare a system
  gateway; PiPER replay requires hardware mode plus the `/v1` gateway.
- `backend/app/router.py`: one SPA; in-process child backends built with
  `create_app(serve_frontend=False)`; `/api/consoles`; guarded
  `POST /api/active-device`; `/api`, WebSocket and MJPEG forwarding to the
  active console.
- `backend/app/application/piper_replay_ops.py`: `capture_connected` in the
  replay status; `ready=false` while capture is connected;
  `REPLAY_CAPTURE_CONNECTED` on execute.
- `frontend/`: picker switch actions, a switching state, the workspace switch
  button and the capture-connected replay warning.
- `tools/studio/start_studio.sh --router`; the capture stack starts the router
  with `agilex.piper-x` as the initial console.

## Commands

```bash
backend/.venv/bin/python -m pytest backend/tests -q
npm --prefix frontend run build
bash scripts/check_repo_gate.sh
```

The captured outputs are `backend-tests.txt`, `frontend-build.txt` and
`gate.txt` in this directory.

## Not verified

- A switch on real devices (no hardware was opened; the router owns no device).
- OS process isolation: the consoles are in-process logical backends, not
  separate processes; a process-per-console supervisor remains a deployment
  refinement.
- A real teach-episode replay and a physical stop (the first supervised PiPER
  replay is recorded in `jcheng-system/e2e/reports/20261129_piper_replay/`).
- The router's SPA switch was not exercised in a browser E2E suite; the
  frontend production build passes.
