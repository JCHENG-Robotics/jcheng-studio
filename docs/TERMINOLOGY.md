# JCHENG Studio terminology

This file is normative for user-facing Studio wording. Code, API fields, UI
labels and current documentation must use these meanings. Historical evidence
and archived records keep their original wording; only a dated correction may
be added.

## 1. Product identity

| Concept | Use | Do not use |
|---|---|---|
| Product | **JCHENG Studio** | Calling the whole ecosystem “ArmPi Debug Studio” |
| Repository | `jcheng-studio` | Implying a second maintained Studio product |
| Historical baseline | **ArmPi Debug Studio (historical baseline)** | Deleting the old name from history |
| Role | L4 operator console of the ecosystem | Robot executor, control authority, hardware driver |
| System layer | Runtime authority for leases, limits, deadman, stop latch and `ExecuteMotion` (per its actual interface) | A Studio-owned hardware motion authority |
| Studio intent | An admitted request forwarded to a bound System | Studio directly driving hardware |
| Device workspace | A device-scoped view and context inside the same Studio | A separate Studio product per device |
| Read-only | No motion request and no change to the device's runtime state | Assuming every page named “diagnostics” is side-effect free |
| Capture proxy | Relays operations to an external capture service and may cause device side effects | Describing connect/start/parking as a harmless query |

## 2. State and evidence

| Term | Meaning |
|---|---|
| Implemented | The current code contains the capability; it does **not** mean verified or deployed |
| Offline tests passed | The named mock/fixture suites were actually run and passed, with version and date |
| Partially hardware-verified | Only the listed device, scenario, conditions and metrics have real evidence |
| Deployed | A running build in a named environment, proven from that environment; never inferred from `main` or a tag |
| Reachable | The named channel answers; authentication and execution are not implied |
| Executable (admissible) | This action passed its own admission checks; System still decides acceptance/execution |
| Unknown | Missing data, invalid response or indeterminate result; never false, zero, disconnected or idle |
| Stale | A historical value exists but cannot be used as current |
| Disconnected (verified) | A recent valid response explicitly reported disconnection; not a final writer lock |
| Preflight passed | The current request passed the named rules; the action is not submitted or complete |
| Command submitted | Does not mean the physical action completed |
| Completed | The actual System terminal state and evidence grade, with bus-verified distinguished from other confirmations |
| System software stop | A stop/latch request to the named device's System; not a hardware emergency stop |
| Excluded | Excluded from a named training export; physical deletion must be stated separately |
| Simulation / replay | An explicit data source; never presented as a live measurement |

## 3. Stop wording (normative)

> “系统软件停止：向指定设备的 System 请求停止/锁存。请求已发送或 HTTP
> 成功不等于物理停止已确认。Studio 不是硬件急停，不承诺位置保持；具体物理
> 行为以该设备已验证能力和现场操作规程为准。”

Forbidden without device-specific evidence: “进入保持/阻尼”, “立即安全停住”,
“已制动”, “软件急停”, or a generic “断电就安全” promise.

The UI keeps three layers separate:

1. `STOP_REQUESTED` — the Studio sent a request.
2. Gateway-reported stop/latch state — the System acknowledged it.
3. Physical validation — a separate, device-specific measurement.

## 4. Device and capture states

| Code | Meaning | New replay admission |
|---|---|---|
| `CONNECTED` | The capture/teach service is known to own or possibly write the device | Refused |
| `DISCONNECTED_VERIFIED` | A recent valid response explicitly reports disconnected | Allowed to continue other checks; not a writer lock |
| `UNKNOWN` | Timeout, exception, missing/wrong-typed field, or stale observation | Refused |
| `NOT_CONFIGURED` | Studio has no capture service configured | Refused by default (`REPLAY_CAPTURE_UNCONFIGURED`); only an explicit deployment sole-writer attestation may allow it. Never means “nobody owns the hardware” |

## 5. Version model

| Layer | Source of truth |
|---|---|
| Studio product version | `VERSION` (single authority; package metadata mirrors it) |
| Source identity | `ARMPI_STUDIO_COMMIT`/`STUDIO_COMMIT`, exposed as build info; `unknown` when absent |
| Backend API version | `api_version` in `Settings` |
| Expected client contract | `capability.yaml` + `EXPECTED_CONTRACT_HASH` |
| Gateway actual contract | `/v1/contract`, verified against the expected hash |
| Verification evidence | The build SHA, device, date and scope recorded with the evidence |

`build-info` must never include secrets, tokens or absolute machine paths.
