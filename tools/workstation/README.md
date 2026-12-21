# Local PiPER X + DexHand021 S workstation (127.0.0.1:8792)

The upstream that `jcheng-studio`'s `/api/router/workstation` proxy expects for
the `agilex.piper-x-dexhand021s` page. Nothing in the Studio release implements
it, so the page showed `WORKSTATION_OFFLINE` ("本机工作站无响应") until this
service was installed (2026-12-14).

## Files

| Path | Role |
|---|---|
| `tools/workstation/workstation_service.py` | the service; stdlib only, one file; read-only unless a System authority gate is injected |
| `test_workstation_offline.py` | offline tests (fake authority/backend), no CAN device needed |
| `frontend-patch/PiperDexHandWorkstation.tsx` | patched Studio page (hand inputs in real mode, hand presets, linked move) |
| `frontend-patch/workstation-ui.patch` | diff against the release source |
| `~/.config/systemd/user/jcheng-piper-workstation.service` | user unit, enabled |

## Contract

| Endpoint | Behaviour |
|---|---|
| `GET /api/state` | `arm.joints` (deg, `0x2A5`–`0x2A7`), `arm.status` (`0x2A1`), `hand.motors`/`hand.touch` (`0x281`/`0x381`) |
| `GET /api/motion/status` | `ready`, `stop`, `mode_switch`, `safety`, `limits` (currently empty: no soft clamp), `read_only`, `actuation_enabled`, `hand_limits`, `hand_deg`, `poses` (only operator-saved ones) |
| `POST /api/motion/connect` | requires a System authority gate; `0x151` CAN mode → hold measured → `0x471 FF 02`; requires `mode:"CAN"` + `safety.state:"ARMED_IDLE"` |
| `POST /api/motion/prepare` | requires a System authority gate; validates, returns a `token` (20 s TTL) |
| `POST /api/motion/execute` | requires a System authority gate; 20 Hz arm ramp + 10 Hz hand ramp over the same duration |
| `POST /api/motion/stop` | latches the stop and invalidates tokens; reports `outcome: stop_requested`/`stop_failed` and `hardware_stopped: false` (no positive stop confirmation) |
| `POST /api/motion/pose_save` / `pose_delete` | shared pose store at `~/.local/state/jcheng/workstation-poses.json` (env `JCHENG_WORKSTATION_POSES`) |

## Safety envelope (closed, not UI-only)

* **Read-only by default.** The CLI constructs `Workstation(...)` with no
  System authority gate, so no TX socket is opened, the hand re-arm watchdog is
  not started, and `connect`/`prepare`/`execute` fail closed with
  `AUTHORITY_REQUIRED`. `GET /api/state` and `GET /api/motion/status` remain
  available for observation.
* Actuation requires a deployment-supplied `authority` gate that routes/validates
  each action through `jcheng-system` authority (lease, deadman, limits, stop
  latch). No such adapter is included in this repository.
* When authorized: ramp at **≤20 °/s**; following error **>12°** aborts the move;
  there is no per-move displacement clamp (removed 2026-12-14), so the move
  validation is only finite/length/duration plus the rate floor;
* hand: mode `0x04`, fingers 0..75°, rotation 0..108°, command unit 0.1°
  (`command = sensor_angle_raw / 10`); after the ramp a **2 s settle** checks
  `HAND_NOT_TRACKING` (>8° off) — a locked-out hand keeps ACKing but does not move;
* `stop` **never** disables the motors (the arm has no brakes); the 24 V mushroom
  cut is the hard stop. A stop request is latched separately from hold
  transmission; a hold failure is reported as `stop_failed`/`HOLD_FAILED` and
  never as "stopped"; `hardware_stopped` is never claimed true;
* a faulted arm (`arm_status != 0` or `err_code != 0`) is refused before enable;
* no frame is transmitted before an authorized `connect`; the process starts as
  a receive-only reader.

## Studio quirks worth remembering

* Control POSTs are refused with `WORKSTATION_ORIGIN` unless the `Origin`
  header matches the Studio page (normalised same-origin rules, including an
  explicitly allowlisted proxy origin). Since 2026-12-14 the page also works
  from the lab LAN addresses; the loopback-only rule was removed.
* The Studio proxy (`backend/app/workstation.py`) also fails closed for
  `connect`/`move` (`WORKSTATION_AUTHORITY_REQUIRED`) unless a deployment
  injects a System authority gate; read-only observation and the safety stop
  proxy stay available, and stop failures are mapped to
  `WORKSTATION_STOP_FAILED` instead of success.
* The running app is a release under `~/.local/opt/jcheng-studio/releases/…`;
  its `frontend/dist` is what gets served. A patched UI is rebuilt with
  `npx tsc -b && npx vite build` in a copy of that `frontend` (needs
  `npm install`; the repo checkout has older dependency versions and cannot be
  reused) and copied over `dist` after backing it up
  (`dist.bak-20261214`). Restart `jcheng-studio-lan.service` afterwards.
* `JCHENG_WORKSTATION_PORT=8792` is what points the Studio at this service;
  `JCHENG_CAPTURE_URL=8081` is an SSH tunnel to the Orin, not this bench.

## Testing

```bash
python3 -I test_workstation_offline.py          # offline
curl -s http://127.0.0.1:8792/api/motion/status # live read
```
