# Device-first console — workspaces, catalog and binding

> Status: **Experimental** as of 2026-12-16. The catalog, the picker and the
> device workspaces are implemented and covered by the mock/offline suite. The
> PiPER X replay relay is mock-gateway verified; the PiPER gateway and executor
> live in `jcheng-system` and are deployed separately. Supervised PiPER X hardware sessions are recorded under `evidence/20261129_…`–`20261201_…` and remain **Partially verified**;
> the LAN/review/workstation additions are offline/mock verified only. Nothing here is a safety envelope or
> a hardware validation.

The console is no longer one hard-coded robot. It opens on a **device picker**:

```text
/                                  device picker (all registered devices)
/devices/<device-id>               device workspace
/devices/<device-id>/<surface>     one function of that device
```

The old paths (`/joints`, `/task`, `/diagnostics`, …) redirect to the ArmPi
Ultra workspace, so bookmarks and the existing operator runners keep working.

## 1. What decides a workspace

A workspace is the intersection of three different sources. Keeping them
separate is the point of the design.

| Source | Owns | Not responsible for |
|---|---|---|
| `jcheng-devices/registry/` | device identity, declared capabilities, vendor-public facts, profile provenance | command paths, limits enforcement, UI |
| `configs/devices/catalog.yaml` (this repository) | operator presentation: which devices appear, which surfaces each device shows, route names, static facts | being a fact source, a contract or a runtime authority |
| `jcheng-system` per-robot `robot-profile` | runtime servo/CAN mapping, limits, workspace, the deployed robot's authority | the console layout |

The catalog is a **projection**. It references the device and capability ids
from `jcheng-devices`, pins the reviewed profile files by SHA-256, and states
that the snapshot must be re-read when the device registry changes. A malformed
catalog fails backend startup; it never degrades to a guessed device list.

`jcheng-interfaces` remains the only source of cross-repository contracts. The
catalog is repository-local Studio configuration, not a new contract.

## 2. Catalog shape

`configs/devices/catalog.yaml`:

```yaml
schema_version: 1
catalog_version: "2026-11-28"
default_device: hiwonder.armpi-ultra
source: "read-only snapshot of jcheng-devices on 2026-11-28"

capabilities:                 # display dictionary; ids come from jcheng-devices
  - id: arm.position_control
    title: 关节位置控制
    description: ...

devices:
  - id: agilex.piper-x
    display_name: AgileX PiPER X
    vendor: AgileX
    model: PiPER X
    category: arm
    platform_status: experimental     # frozen | experimental | planned
    data_status: partial             # measured | partial | unknown
    summary: ...
    profile_ref: jcheng-devices/registry/devices/agilex.piper-x.yaml
    profile_sha256: "1020db28…"
    profile_version: "0.2.0"
    binding:
      kind: gateway_v1               # local_armpi | gateway_v1 | none
      note: ...
    capabilities: [arm.position_control, arm.joint_feedback]
    facts: [...]                     # label/value display facts
    contexts: [...]                  # caveats and cross-references
    joints: [...]                    # registration limits, never a safety envelope
    accessories: [...]
    sources: [...]
    functions:
      - id: overview
        title: 总览
        route: ""                    # relative to /devices/<id>
        capability: arm.joint_feedback
        access: read                 # read | intent | offline | static
        implementation: available    # available | planned
        description: ...
      - id: joints
        title: 关节与回放
        route: "joints"
        capability: arm.joint_feedback
        access: read
        implementation: available
        description: ...
```

Validation rules (enforced by `backend/app/domain/device_catalog.py`):

- the schema version is `1`; the default device is registered;
- ids, routes and capability references are valid and unique per device;
- a function route is a lowercase relative path and does not escape the
  workspace;
- `platform_status`, `data_status`, `binding.kind`, `access` and
  `implementation` use the fixed vocabularies above;
- joint limits are finite and `min_deg <= max_deg`;
- a profile SHA-256 is 64 lowercase hex characters when present.

## 3. Status resolution

The picker and the workspace show every registered surface. A missing runtime
changes a status, never the list.

| Status | Meaning |
|---|---|
| `available` | usable now |
| `read_only` | readable; execution disabled |
| `simulated` | mock data, explicitly labelled `SIMULATION` |
| `degraded` | configured but stale, unreachable or partial |
| `not_configured` | an optional integration is not set up |
| `not_connected` | this backend is bound to another device |
| `planned` | the surface exists as a placeholder; the runtime is not built |
| `blocked` | a safety or identity gate refuses the surface |
| `offline` | an offline data source has no samples |

Resolution order for a function:

1. `implementation: planned` → `planned` (with the phase, e.g. `P3a`);
2. `access: static` → `available` (a profile snapshot needs no runtime);
3. the device is not the active binding → `not_connected` (or `planned` when
   the device itself is `planned`);
4. the active device is the ArmPi adapter → reuse the existing capability
   registry status for that surface (`overview`, `joints`, `teleop`, …);
5. the active device is a `gateway_v1` device → read surfaces inherit the
   gateway status; an `intent` function with `requires_gateway: true` resolves
   from the replay gate: `not_configured` when `ARMPI_PIPER_REPLAY` is off or
   the gateway URL is unset, `degraded` when the gateway is unreachable or not
   ready, and `available` when the gate and gateway are ready. The `teach`
   intent function resolves from `JCHENG_CAPTURE_URL`.

PiPER X's `replay` (P3b offline decision) stays `planned`. The P3c replay
relay merged into the `joints` surface on 2026-11-30; the panel's own status
comes from `/api/piper/replay/status` and needs the replay gate plus a ready
system gateway. Its read surfaces become `read_only` (or `available` when the
replay gate is on) only when a PiPER X `/v1` gateway is configured.

## 4. Binding model

Two deployment shapes share the same Studio backend code:

1. **Single-device** (`app.main:create_app`): one adapter and one active device,
   selected by `ARMPI_DEVICE` and a restart. It remains the fallback for a
   focused deployment and for the legacy console.
2. **Console router** (`app.router:create_router_app`): one SPA and one active
   logical console per device, built from [`configs/consoles.yaml`](../configs/consoles.yaml).
   Each console is a separate `RobotService`/adapter/DB/safety gate; the router
   proxies `/api`, WebSockets and MJPEG to the active console and exposes
   `GET /api/consoles` plus `POST /api/active-device`.

```text
ARMPI_DEVICE=hiwonder.armpi-ultra   # single-device default; also the router initial if set
ARMPI_DEVICE=agilex.piper-x         # single-device PiPER X console
ARMPI_DEVICE=rokae.ar5              # planned; the workspace stays planned
ARMPI_CONSOLES_CONFIG=...           # optional console-router config path
```

- The picker **does not hot-switch a single-device backend**. Selecting a
  device only changes the view there; changing the binding requires
  `ARMPI_DEVICE` and a restart.
- With the router, the picker calls `POST /api/active-device`. The switch
  changes the logical console, not a process restart and not a device lease.
  Each child keeps its own binding, state and safety gate, so state is never
  mixed between devices.
- A switch is refused while the current console has an active local UI lease,
  an active system motion or a latched stop (`409 CONSOLE_BUSY`). A
  motion-capable or capture console needs explicit confirmation
  (`409 CONSOLE_CONFIRM_REQUIRED` without `confirm=true`).
- PiPER replay is additionally refused while the operator-side capture service
  reports connected (`409 REPLAY_CAPTURE_CONNECTED`), because both write the
  same CAN channel. The capture and replay clients are separate transports;
  the console never becomes a lease holder or a motion authority.
- A mock console may not be configured with a system gateway; the console
  loader fails closed at startup.
- An unknown `ARMPI_DEVICE` fails startup with the list of registered devices.
- A non-active device remains fully inspectable: its profile, joints, sources
  and capability map are readable, and every live surface says
  `not_connected` with the active device named.
- The Studio opens no device, joins no DDS domain and publishes no vendor
  topic, whichever workspace is open. It holds no lease authority; the PiPER
  replay surface requests a short-lived lease per call and releases it
  ([PIPER_REPLAY.md](PIPER_REPLAY.md)).
- When the active device is the ArmPi adapter, the topbar shows the live ArmPi
  state (source, connection, feedback age, faults, safety gate) and the stop
  button targets that adapter. When the active device is not ArmPi, the topbar
  hides those ArmPi chips and shows the active device, its binding, "本地适配器
  ArmPi（未绑定）" and "运动权威：无"; the stop button is labelled
  "停止本后端" and only targets the local adapter. ArmPi data is never
  presented as the other device's state.

The existing `Settings.from_env` rule clears `ARMPI_GATEWAY_V1_URL` in mock
mode so a mock process cannot call a real system. The router enforces the same
rule per console at load time; a mock console cannot declare a system gateway.

PiPER X's binding kind is `gateway_v1`; the P2 read-only backend and the P3
replay gateway live in `jcheng-system` and are deployed separately. The Studio
relay and first supervised replay are recorded in `evidence/20261129_piper_replay/`
and `jcheng-system/e2e/reports/20261129_piper_replay/` (Partially verified).

- `GET /api/devices` reports `not_configured` for live PiPER X surfaces without
  a configured gateway;
- the device diagnostics page can probe `ARMPI_GATEWAY_V1_URL` and shows
  `NOT_CONFIGURED` rather than fabricating state;
- the **KIC 离线运动学诊断** panel opens the JSON produced by
  [the KIC diagnostic CLI](https://github.com/JCHENG-Robotics/jcheng-simulation/blob/33b18b54912f982fffe8271870f420458f47b6fe/docs/KIC-STUDIO-INTEGRATION-STATUS.md).
  On the PiPER X diagnostics page, select **打开 KIC 诊断 JSON**. The browser
  reads the selected file locally, including when the gateway is unconfigured.
  The panel displays the report's blockers, engine test scope and physical
  calibration status. Files that fail validation clear the previous display.
- `teach` depends on `JCHENG_CAPTURE_URL`; the replay panel (merged into
  `joints`) reports `not_configured` unless the replay gate and gateway are
  configured; `replay` stays an offline P3b placeholder.

## 5. Registered devices

| Device | Platform | Binding | Workspace |
|---|---|---|---|
| `hiwonder.armpi-ultra` | Frozen (2026-11-28) | `local_armpi` | 11 existing surfaces, read-only / gated as before |
| `agilex.piper-x` | Experimental, partially verified (Orin unit; registered limits are vendor data) | `gateway_v1` (system PiPER gateway, separate deployment) | overview, joints/limits + registered poses + replay panel (P3c), profile, diagnostics, capture workbench (P3a; the /teach page is retired and redirects), replay (P3b) |
| `rokae.ar5` | Planned, P4 identity gate | `none` | overview and profile only; all `planned` |

The ArmPi entry keeps the existing console and its `Frozen` status. It is not
deleted and its evidence is not migrated. PiPER X is the production execution
arm target; the leader arm is a read-only teach input and never enters the
control loop. AR5 stays `planned` until the six P4 identity-gate facts have a
source or are explicitly recorded as unknown.

The PiPER X joints/limits page also lists the catalog's named poses
(`poses` in `configs/devices/catalog.yaml`): 起始位姿 from the 2026-11-29 R38
small-range calibration start pose, and 视野垂直位 from the first waypoint of
the 2026-11-30 wrist hand-eye trajectory. Each pose carries its source and a
`verified` flag that means the values come from a hardware measurement or a
completed hardware execution. A pose is a registration for comparison and
manual placement, never a safety envelope: replay still requires the measured
pose to match the trajectory start, and execution stays with the system layer.
The **到达** action plans a two-point measured-to-pose trajectory (≤3 deg/s,
≥2 s, firmware envelope checked) and selects it in the replay panel on the
same page; it moves
nothing by itself; the operator's lease still gates the move, and since
2026-11-30 execution is one click (system validate first).

## 6. API

| Route | Method | Behaviour |
|---|---|---|
| `/api/devices` | GET | full catalog plus per-device binding and per-function status; no write |
| `/api/devices/{device_id}` | GET | the same catalog plus the resolved device; `404 DEVICE_NOT_FOUND` for an unknown id |

Both are read-only, authenticated like the rest of `/api`, and do not touch the
adapter, the gateway or any device. The response shape is stable; a missing
dependency changes only a status and its detail.

## 7. Adding a device or a function

1. Register the device and its capability profiles in `jcheng-devices` first.
   The Studio catalog does not invent facts.
2. Add one catalog device entry, with `profile_ref` and a reviewed
   `profile_sha256`, the binding kind, capabilities, facts, contexts, joints,
   accessories and sources.
3. Add one function entry per operator surface. Use `implementation: planned`
   when the page or runtime does not exist; keep the entry visible.
4. Add the page mapping in `frontend/src/pages/devices/DeviceSurface.tsx` and
   the workspace page. Unknown surfaces render an explicit "not implemented"
   state, never a silent redirect.
5. Add the device id to `backend/tests/test_devices.py` coverage and run the
   backend suite, the frontend build and the repo gate.
6. If the binding needs runtime code, that code belongs in `jcheng-system`
   (or the owning capability repository), not in the Studio. The Studio only
   gains an HTTP/WS read or intent client.

## 8. Failure semantics

| Condition | Required behaviour |
|---|---|
| Catalog missing or malformed | Backend fails startup; no guessed device list |
| `ARMPI_DEVICE` unknown | Backend fails startup and lists the registered ids |
| Viewed device is not bound | Workspace shows a profile view; live surfaces `not_connected` |
| Gateway URL unset | Binding `not_configured`; diagnostics probe returns `NOT_CONFIGURED` |
| Gateway configured but unreachable | Binding `degraded` with the first error |
| PiPER X replay selected without the gate or gateway | The page shows `not_configured`/`degraded` and the env/CLI guidance; no control pretends to work |
| Console switch while a UI lease, motion or stop latch is active | `409 CONSOLE_BUSY`; the active console does not change |
| Console switch of a hardware/capture console without confirmation | `409 CONSOLE_CONFIRM_REQUIRED`; no console change |
| Mock console configured with a system gateway | Startup fails closed; no console is guessed |
| Capture service connected while replay is attempted | `409 REPLAY_CAPTURE_CONNECTED`; replay status `ready=false` |
| ArmPi frozen | Existing read-only/blocked statuses are unchanged; no new ArmPi feature is added |

## 9. Known gaps

- The PiPER X runtime lives in `jcheng-system`: the P2 read-only backend and
  the P3 replay gateway are separate deployments. The Studio relay is
  mock-gateway verified; the supervised sessions (2026-11-29/30 replay, teach,
  pose and stop; 2026-12-01 M2b/M4; 2026-12-02 servo) are **Partially
  verified** in `jcheng-system/e2e/reports/` and `evidence/`. The physical stop
  is not a hold or an e-stop, and the post-stop arm rested outside the firmware
  envelope. Registered limits remain vendor intersections; joint extremes are
  not measured.
- The replay page reads live state from the PiPER `/v1` gateway. The backend's
  local live-state pipeline is still the ArmPi adapter; the PiPER status is a
  gateway read, not the local adapter.
- The replay surface requires the operator CLI to arm (the Studio never calls
  the arm/disarm endpoints); the lease itself is requested and released by the
  Studio per call, and the page shows the arm command.
- The console router is mock-verified. Child consoles are in-process logical
  backends, not OS processes; a process-per-console supervisor remains a
  deployment refinement. No hardware switch is claimed.
- The real 11-28 teach episode is not replayable as-is: the stored action is
  normalized teleop at 50–150 deg/s and the gripper is not in the executor.
  Follower-frame plans remain the verified path.
- The catalog facts and SHA-256 pins were read from the `jcheng-devices`
  **working tree** on 2026-11-28. That repository had uncommitted device
  registration work at snapshot time. Recompute the pins after it lands.
- The ArmPi workspace keeps its existing pages. Their internal links use the
  legacy paths and rely on the redirects; moving them to device-relative links
  is a follow-up.
- No AR5 identity verification was performed. The catalog is not evidence of it.

## 10. Verification

- `backend/tests/test_devices.py` covers catalog loading, the three registered
  devices, static-versus-live status resolution, the non-bound workspace, the
  active PiPER X `not_configured` path, unknown-device startup failure and two
  malformed-catalog rejections.
- `backend/tests/test_console_router.py` covers forwarded catalog/devices,
  switching, unknown consoles, confirmation, a busy UI lease, the WebSocket
  proxy and console-config rejection.
- `backend/tests/test_piper_replay.py` covers the replay relay, the capture
  writer guard and the mock gateway path.
- `bash scripts/check_repo_gate.sh` and `backend/.venv/bin/python -m pytest`
  must pass.
- The UI was exercised in the offline demo against
  `http://127.0.0.1:8020` (picker, PiPER X overview/profile/joints/teach/
  diagnostics, ArmPi overview and the `/joints` redirect) with mock data only.
  This is a UI check, not hardware validation.

### PiPER X live feedback on Orin

Run the receive-only `tools/piper_observer.py` from `jcheng-system` on the
Orin with the System Python environment loaded. For the single-arm unit, use
`--unit ti5robot --interface can_follower1 --port <observer-port>`. Forward its
loopback port to the Studio host and set
`JCHENG_PIPER_OBSERVER_URL=http://127.0.0.1:<forwarded-port>`.
PiPER X Overview displays six measured joint angles, controller mode and fault
codes, and separately timestamped gripper feedback. Gripper values are displayed
in vendor feedback units. Joint and controller samples expire after 500 ms.
The observer has no motion endpoint. Pose and replay operations continue to
use the separately configured System gateway.
