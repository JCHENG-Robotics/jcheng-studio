# Device-first console — workspaces, catalog and binding

> Status: **Experimental** as of 2026-11-29. The catalog, the picker and the
> device workspaces are implemented and covered by the mock/offline suite. The
> PiPER X replay relay is mock-gateway verified; the PiPER gateway and executor
> live in `jcheng-system` and are deployed separately. No PiPER X hardware
> session is recorded in this repository. Nothing here is a safety envelope or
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
      - id: execute
        title: 轨迹回放（受监督执行）
        route: "execute"
        capability: arm.position_control
        access: intent
        implementation: available
        requires_gateway: true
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

PiPER X's `replay` (P3b offline decision) stays `planned`; its `execute`
surface is the P3c replay relay and is available only with the gate and a
ready system gateway. Its read surfaces become `read_only` (or `available`
when the replay gate is on) only when a PiPER X `/v1` gateway is configured.

## 4. Binding model

The backend has one adapter and one active device:

```text
ARMPI_DEVICE=hiwonder.armpi-ultra   # default; existing ArmPi adapter
ARMPI_DEVICE=agilex.piper-x         # PiPER X workspace; needs a PiPER X /v1 gateway
ARMPI_DEVICE=rokae.ar5              # planned; the workspace stays planned
```

- The picker **does not hot-switch** the runtime. Selecting a device changes
  the view; changing the binding requires the environment variable and a
  backend restart.
- An unknown `ARMPI_DEVICE` fails startup with the list of registered devices.
- A non-active device remains fully inspectable: its profile, joints, sources
  and capability map are readable, and every live surface says
  `not_connected` with the active device named.
- The Studio never acquires a lease, opens a device, joins a DDS domain or
  publishes a vendor topic, whichever workspace is open.
- When the active device is the ArmPi adapter, the topbar shows the live ArmPi
  state (source, connection, feedback age, faults, safety gate) and the stop
  button targets that adapter. When the active device is not ArmPi, the topbar
  hides those ArmPi chips and shows the active device, its binding, "本地适配器
  ArmPi（未绑定）" and "运动权威：无"; the stop button is labelled
  "停止本后端" and only targets the local adapter. ArmPi data is never
  presented as the other device's state.

The existing `Settings.from_env` rule clears `ARMPI_GATEWAY_V1_URL` in mock
mode so a mock process cannot call a real system. To point the console at a
read-only PiPER X gateway for a diagnostic probe, use hardware mode with
`ARMPI_HARDWARE_MOTION=0`; the local adapter is still the ArmPi one, so this
does not create a PiPER X motion path.

PiPER X's binding kind is `gateway_v1`; the P2 read-only backend and the P3
replay gateway live in `jcheng-system` and are deployed separately. Until a
gateway is configured:

- `GET /api/devices` reports `not_configured` for live PiPER X surfaces;
- the device diagnostics page can probe `ARMPI_GATEWAY_V1_URL` and shows
  `NOT_CONFIGURED` rather than fabricating state;
- `teach` depends on `JCHENG_CAPTURE_URL`; `execute` is `not_configured`
  unless `ARMPI_PIPER_REPLAY=1`; `replay` stays an offline P3b placeholder.

## 5. Registered devices

| Device | Platform | Binding | Workspace |
|---|---|---|---|
| `hiwonder.armpi-ultra` | Frozen (2026-11-28) | `local_armpi` | 11 existing surfaces, read-only / gated as before |
| `agilex.piper-x` | Experimental, unverified | `gateway_v1` (system PiPER gateway, separate deployment) | overview, joints/limits, profile, diagnostics, teach (P3a), replay (P3b), execute (P3c replay relay) |
| `rokae.ar5` | Planned, P4 identity gate | `none` | overview and profile only; all `planned` |

The ArmPi entry keeps the existing console and its `Frozen` status. It is not
deleted and its evidence is not migrated. PiPER X is the production execution
arm target; the leader arm is a read-only teach input and never enters the
control loop. AR5 stays `planned` until the six P4 identity-gate facts have a
source or are explicitly recorded as unknown.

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
| ArmPi frozen | Existing read-only/blocked statuses are unchanged; no new ArmPi feature is added |

## 9. Known gaps

- The PiPER X runtime lives in `jcheng-system`: the P2 read-only backend and
  the P3 replay gateway are separate deployments. The Studio relay is
  mock-gateway verified; no hardware session is recorded in this repository.
- The replay page reads live state from the PiPER `/v1` gateway. The backend's
  local live-state pipeline is still the ArmPi adapter; the PiPER status is a
  gateway read, not the local adapter.
- The replay surface requires an operator CLI for arm/lease (the Studio never
  calls `/v1/leases` or the arm/disarm endpoints); the page shows the exact
  commands.
- The catalog facts and SHA-256 pins were read from the `jcheng-devices`
  **working tree** on 2026-11-28. That repository had uncommitted device
  registration work at snapshot time. Recompute the pins after it lands.
- The picker lists devices; it does not manage multiple live gateways. One
  backend still binds one device.
- The ArmPi workspace keeps its existing pages. Their internal links use the
  legacy paths and rely on the redirects; moving them to device-relative links
  is a follow-up.
- No hardware session, no PiPER X unit measurement and no AR5 identity
  verification was performed. The catalog is not evidence of either.

## 10. Verification

- `backend/tests/test_devices.py` covers catalog loading, the three registered
  devices, static-versus-live status resolution, the non-bound workspace, the
  active PiPER X `not_configured` path, unknown-device startup failure and two
  malformed-catalog rejections.
- `bash scripts/check_repo_gate.sh` and `backend/.venv/bin/python -m pytest`
  must pass.
- The UI was exercised in the offline demo against
  `http://127.0.0.1:8020` (picker, PiPER X overview/profile/joints/teach/
  diagnostics, ArmPi overview and the `/joints` redirect) with mock data only.
  This is a UI check, not hardware validation.
