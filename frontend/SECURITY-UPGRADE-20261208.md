# Frontend dependency security upgrade — 2026-12-08

This is a **separate** change from `STUDIO-HARDENING-20261207` round 2. It
upgrades the frontend toolchain and two runtime libraries to resolve the
Dependabot alerts on the default-branch lockfile. It does not change the
Studio's motion, device or authentication semantics.

**Current status (2026-12-08): merged as `2e6c8bb` (PR #51).** The combined
merge-queue run `47971251294` and main run `47971529639` succeeded. A post-merge
re-read of the GitHub Dependabot API (`state=open`) returned **0 alerts**, and
`npm audit --package-lock-only` returned **0 vulnerabilities** on `main`. The
upgrade is merged but not deployed.

## Alerts verified

Source: GitHub Dependabot alert API, `JCHENG-Robotics/jcheng-studio`,
state=open, queried 2026-12-08. 20 alerts (3 critical, 3 high, 13 moderate,
1 low). Duplicate alert rows are grouped here by advisory and package.

| GHSA | Severity | Package | Scope | Old | First fixed | Resolved by |
|---|---|---|---|---|---|---|
| GHSA-x8j4-g9rr-8j87 | high | react-router | runtime (browser routing) | 6.30.6 | 7.18.3 | react-router-dom 7.18.7 |
| GHSA-7m2v-44vx-v55w | medium | react-router | runtime | 6.30.6 | 7.18.3 | react-router-dom 7.18.7 |
| GHSA-wrjc-x8rr-h8h6 | medium | react-router | runtime | 6.30.6 | 7.18.0 | react-router-dom 7.18.7 |
| GHSA-337j-9hxr-rhxg | medium | react-router | runtime | 6.30.6 | 7.18.0 | react-router-dom 7.18.7 |
| GHSA-2rq8-3rm6-2w8f | high | react-router | runtime (SSR manifest; app does not SSR) | 6.30.6 | 7.18.5 | react-router-dom 7.18.7 |
| GHSA-qhgm-jj2j-75wj | high | react-router | runtime (deserializer) | 6.30.6 | 7.18.5 | react-router-dom 7.18.7 |
| GHSA-mjj8-rxh9-q8f5 | high | react-router | runtime (meta refresh) | 6.30.6 | 7.18.4 | react-router-dom 7.18.7 |
| GHSA-mrhx-c7xc-m3w5 | high | zod | runtime (API response schemas) | 3.25.76 | 4.6.6 | zod 4.6.6 |
| GHSA-qxg6-89mg-rqv8 | medium | @vitest/mocker | development/test | 2.1.9 | 4.1.12 | vitest 4.1.12 |
| GHSA-82fw-gwwq-j7x9 | medium | vitest / @vitest/mocker | development/test | 2.1.9 | 4.1.11 | vitest 4.1.12 |
| GHSA-5xrq-8626-4rwp | critical | vitest | development/test (UI server) | 2.1.9 | 3.2.6 | vitest 4.1.12 |
| GHSA-5gmw-xhrv-c9v3 | critical | tinypool | development/test (transitive via vitest) | 1.1.1 | 2.1.1 | removed by vitest 4 |
| GHSA-85c8-ppgw-ccpr | critical | tinypool | development/test (transitive) | 1.1.1 | 2.1.2 | removed by vitest 4 |
| GHSA-9jrq-w75r-8gcw | low | vite | development/build | 5.4.21 | 6.4.4 | vite 6.4.6 |
| GHSA-rq7h-c2jc-7f22 | medium | vite | development/build | 5.4.21 | 6.4.4 | vite 6.4.6 |
| GHSA-r825-w8mm-5pxw | medium | vite (launch-editor) | development/build | 5.4.21 | 6.4.4 | vite 6.4.6 |
| GHSA-587h-7wmj-h5pm | high | vite (launch-editor) | development/build | 5.4.21 | 6.4.4 | vite 6.4.6 |
| GHSA-698v-4r3x-3vcv | medium | vite (launch-editor) | development/build | 5.4.21 | 6.4.4 | vite 6.4.6 |
| GHSA-v6wh-96g9-6wx3 | medium | vite (launch-editor) | development/build | 5.4.21 | 6.4.3 | vite 6.4.6 |
| GHSA-fx2h-pf6j-xcff | medium | vite | development/build | 5.4.21 | 6.4.3 | vite 6.4.6 |
| GHSA-4w7w-66w2-5vf9 | medium | vite | development/build | 5.4.21 | 6.4.2 | vite 6.4.6 |
| GHSA-67mh-4wv8-2f99 | medium | esbuild | development/build (transitive) | 0.21.5 | 0.25.0 | vite 6.4.6 (esbuild 0.25.12) |

`npm audit` after the upgrade reports **0 vulnerabilities**. The previous
`npm audit`/Dependabot counts differ slightly because Dependabot groups
advisory rows per package/path; the package-level set is covered above.

## Reachability notes

- **react-router / zod**: these are runtime browser dependencies and therefore
  the highest priority. The app uses internal `Link`/`useNavigate` targets and
  parses its own backend's JSON; a compromised or malformed response or a
  crafted hash path was the realistic exposure. The upgrade was validated by
  the unit suite, the production build and the full mock browser suite.
- **vite / esbuild**: build and development-server tools; not present in the
  shipped `dist` runtime. The advisories are still fixed because the operator
  laptop may run `npm run dev`.
- **vitest / @vitest/mocker / tinypool**: test-only. The Vitest UI server is
  not used by this repository, but the code-injection/path-traversal
  advisories are fixed anyway. Vitest 4 no longer depends on tinypool.

## Migration notes

- React Router 7 keeps the used API (`HashRouter`, `Routes`, `Route`, `Link`,
  `NavLink`, `Navigate`, `Outlet`, `useParams`, `useSearchParams`, `useMatch`).
  No source change was required; the full E2E suite passes.
- Zod 4 requires an explicit key schema in `z.record`; the error envelope now
  uses `z.record(z.string(), z.unknown())`. No other schema API changed.
- Vite 6 and Vitest 4 keep the existing config shape. Node 20 (CI) is
  supported; the local validation ran on Node 24.
- The production bundle grows from ~464 KB to ~552 KB (warning only; no
  code-splitting change in this security task).

## Validation

| Command | Result |
|---|---|
| `npm test` | 14 passed |
| `npm run build` | exit 0; Vite 6.4.6, esbuild 0.25.12 |
| `npx playwright test` (mock, 3 servers) | 15 passed |
| `npm audit` | 0 vulnerabilities |

This change is merged but **not released or deployed**. It remains independent
from the replay/state-machine hardening so its review and rollback are
separate.
