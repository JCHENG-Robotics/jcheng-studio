# Studio recovery and operational boundaries

This document covers recovery from an unknown replay outcome, stop handling,
disconnects, database migration/rollback and deployment limits. It does not
authorize robot motion and does not replace the System layer's safety rules.

## 1. Unknown replay outcome

An outcome is **unknown** when the Studio cannot prove whether the System
accepted or completed a motion intent: a transport timeout, a dropped HTTP
response, a gateway `UNKNOWN`, or a process crash after the operation was
persisted as `SUBMITTING`/`RUNNING`.

Rules:

1. The operation is persisted before the execute request is sent. The record
   contains the operation id, device id, trajectory id and content hash,
   contract/profile hashes, intent id, idempotency key and lease metadata.
2. A transport failure does **not** mean “not executed”. It becomes
   `OUTCOME_UNKNOWN`/`RECOVERY_REQUIRED`.
3. No automatic replay, retry, lease renewal or “next click unlocks” path.
4. A new ordinary motion for the same device is refused while an operation is
   unresolved. Read-only diagnostics, status and the explicitly targeted
   system stop remain available.
5. After a Studio restart, any `SUBMITTING`/`RUNNING` record becomes
   `OUTCOME_UNKNOWN`. A restart never turns it into idle.
6. Recovery requires an operator record tied to the same device, operation and
   intent: verifier, time, evidence reference, reason and the allowed next
   action. The Studio cannot change the System safety state or declare a
   physical result from a checkbox.

## 2. Stop handling

- The stop is a request to the System of the **named** device. It does not
  follow a mutable “active device” pointer.
- A stop still requires authentication and an explicit target. It does not
  require an ordinary motion lease.
- Stop availability does not depend on the general telemetry/readiness probe.
  If telemetry is offline but the stop channel is configured, the attempt is
  allowed; failure is shown as “not confirmed”, never “stopped”.
- `STOP_REQUESTED`, the gateway's acknowledged latch state and physical
  validation are three separate layers.
- The Studio is not an emergency stop. The PiPER X has no brake; a software
  stop does not promise position hold and the arm may sag.

## 3. Capture/replay mutual exclusion

- The Studio models the capture service state as `CONNECTED`,
  `DISCONNECTED_VERIFIED`, `UNKNOWN` or `NOT_CONFIGURED`. Any other value is
  treated as `UNKNOWN`.
- `UNKNOWN` and `CONNECTED` refuse a new replay.
- `NOT_CONFIGURED` means only that the Studio has no configured capture
  client. It is **not** proof that no other process owns the hardware, and it
  refuses a new replay by default (`REPLAY_CAPTURE_UNCONFIGURED`).
- A deployment may allow the absence only with an explicit, written
  sole-writer attestation:
  `JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer` plus a non-empty
  `JCHENG_CAPTURE_ABSENCE_ATTESTATION`. The status exposes the policy and
  `capture_absence_attested=true`; the attestation text is not returned by
  the API. This is a deployment assertion, not runtime verification: if a
  capture service is installed or could start, keep the default `block`.
- The Studio's in-process coordination cannot replace arbitration by the
  System and the capture service on the same CAN bus. When the capture service
  bypasses the System write path and no single-writer guarantee exists, this is
  an external integration gap; the replay path stays closed.

## 4. Database migration and rollback

- The event/operation store is SQLite under `DB_PATH` (outside the repository).
- Schema changes are additive and use `CREATE TABLE IF NOT EXISTS` plus a
  `schema_migrations` table. Old databases are readable.
- A downgrade to a Studio build that does not know the new tables is safe for
  reading existing tables but will ignore operation records; it must not be
  presented as a full rollback of unresolved operations.
- Back up the DB file before changing versions. A binary rollback cannot undo
  an operation that already happened.
- Never migrate a real user database in tests; use a synthetic fixture.

## 5. Deployment boundary

- Default: bind `127.0.0.1`, no token, browser and backend on the operator
  laptop.
- Remote access requires an authenticated deployment. The backend accepts
  either a per-request `X-Armpi-Token` header (scripts) or an HttpOnly
  server-side session cookie obtained through `POST /api/auth/session`.
  Long-lived tokens are never accepted in URLs.
- When token auth is enabled, a non-loopback bind requires an explicit
  `ARMPI_BACKEND_TOKEN`; without it startup fails.
- Cross-site unsafe requests are rejected; the session cookie is
  `HttpOnly`, `SameSite=Strict` and `Secure` when the request is HTTPS.
- Cookie-authenticated writes and WebSockets require a valid same-origin
  `Origin`, compared as the full `(scheme, hostname, effective port)` tuple:
  `http`/`https`, default ports 80/443, and `ws`/`wss` normalized to
  `http`/`https`. The Origin must have no path, query, fragment or userinfo.
  Missing, malformed and scheme/port-mismatched Origins are rejected.
- `Sec-Fetch-Site: cross-site` is an unconditional veto, even for an
  allowlisted Origin. A header-authenticated script keeps working without an
  Origin because a cross-site page cannot set the header. A reverse proxy that
  presents a different origin must be listed explicitly in
  `JCHENG_STUDIO_ALLOWED_ORIGINS`; wildcards and origins with paths are
  rejected and `X-Forwarded-Host` is not trusted implicitly.
- MJPEG preview and WebSockets use the same session cookie; no long-lived
  query token is accepted.
- TLS is provided by the deployment (reverse proxy); the Studio never disables
  certificate verification to make a test pass.

## 6. Shutdown and resources

- The background ticker is isolated: an adapter exception is logged and the
  loop backs off instead of dying silently; health reports `degraded`.
- Closing the app cancels the ticker and closes the store.
- Browser polling is single-flight; device switches abort read-only requests
  and close old subscriptions. Aborting a fetch never cancels a robot action.
