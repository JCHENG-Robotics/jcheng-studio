# Studio configuration names

JCHENG Studio accepts a canonical `JCHENG_STUDIO_*` name and a legacy
`ARMPI_*` alias for the settings below. When both are set to **different**
values the backend refuses to start and names the two variables; it never
prints their values. Identical values are accepted.

| Canonical name | Legacy alias | Default | Notes |
|---|---|---|---|
| `JCHENG_STUDIO_MODE` | `ARMPI_MODE` | `mock` | `mock`, `hardware` (legacy mode is retired) |
| `JCHENG_STUDIO_BIND_HOST` | `BIND_HOST` | `127.0.0.1` | Non-loopback requires a token |
| `JCHENG_STUDIO_PORT` | `PORT` | `8000` | |
| `JCHENG_STUDIO_BACKEND_TOKEN` | `ARMPI_BACKEND_TOKEN` | unset | Exchanged for a session cookie; never a URL token |
| `JCHENG_STUDIO_DEVICE` | `ARMPI_DEVICE` | `hiwonder.armpi-ultra` | Single-device backend binding; a persisted device id never changes |
| `JCHENG_STUDIO_CONSOLE_DEVICE` | `ARMPI_CONSOLE_DEVICE` | console default | Initial router console |
| `JCHENG_STUDIO_CONSOLES` | `ARMPI_CONSOLES_CONFIG` | `configs/consoles.yaml` | Router-only |
| `JCHENG_STUDIO_DB` | `DB_PATH` | `~/.local/state/armpi-studio/studio.db` | Outside the repository |
| `JCHENG_STUDIO_DEVICE_CATALOG` | `ARMPI_DEVICE_CATALOG` | `configs/devices/catalog.yaml` | Read-only presentation projection |
| `JCHENG_STUDIO_ALLOWED_ORIGINS` | `ARMPI_ALLOWED_ORIGINS` | empty | Explicit `http(s)://host[:port]` origins trusted for cookie writes/WS behind a proxy; no wildcard |
| `JCHENG_CAPTURE_ABSENCE_POLICY` | `ARMPI_CAPTURE_ABSENCE_POLICY` | `block` | `block` or `attested_sole_writer`; absence is not proof of a sole hardware writer |
| `JCHENG_CAPTURE_ABSENCE_ATTESTATION` | `ARMPI_CAPTURE_ABSENCE_ATTESTATION` | unset | Required non-empty text for `attested_sole_writer`; not returned by the API |

`JCHENG_STUDIO_ALLOWED_ORIGINS` entries are parsed as strict origins:
`scheme://host[:port]`, with `http`/`https`, no path, query, fragment,
userinfo or wildcard. Normalization compares scheme, hostname and effective
port (80 for http/ws, 443 for https/wss); an explicit default port is
equivalent to omitting it. WebSocket requests normalize `ws`/`wss` to
`http`/`https`. A cookie-authenticated request with `Sec-Fetch-Site:
cross-site` is rejected even when its Origin is allowlisted; the allowlist
does not override browser cross-site metadata. Header-token scripts are not
subject to the cookie Origin rule.

These names are already canonical and have no `ARMPI_*` alias:

- `ARMPI_GATEWAY_V1_URL`, `ARMPI_GATEWAY_V1_TOKEN`,
  `ARMPI_GATEWAY_V1_CONTRACT_HASH`, `ARMPI_GATEWAY_V1_TIMEOUT_S`
- `JCHENG_CAPTURE_URL`, `JCHENG_CAPTURE_TOKEN`, `JCHENG_CAPTURE_TIMEOUT_S`
- `JCHENG_TELEOP_STATUS_URL`, `JCHENG_TELEOP_STATUS_TIMEOUT_S`
- `JCHENG_PIPER_REPLAY`, `JCHENG_PIPER_REPLAY_TIMEOUT_S`,
  `JCHENG_PIPER_TRAJECTORY_DIR`, `JCHENG_PIPER_LEASE_HOLDER`
- `ARMPI_SYSTEM_STOP`, `ARMPI_SYSTEM_INTENT`, `ARMPI_LEASE_HOLDER`

Do not rename a device id, database path, export field, contract id or profile
hash for branding. Existing records keep their identifiers.

## Conflict rule

```
JCHENG_STUDIO_DEVICE=agilex.piper-x
ARMPI_DEVICE=rokae.ar5          # different -> startup ValueError
```

The message contains both variable names and a remediation hint; it never
contains the values (a path or token could be sensitive).

## Deprecation plan

The `ARMPI_*` aliases stay supported through the current 0.x line. New
documentation and deployment templates use the `JCHENG_STUDIO_*` names. A
removal requires a major release, a migration note and a test that a legacy
deployment fails with an actionable error rather than silently selecting a
different device or database.
