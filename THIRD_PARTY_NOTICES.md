# Third-party notices — jcheng-studio

> Status: **Approved** as of 2026-12-17 with the project MIT license.
> Machine-readable inventory: [`release/1.0.1/sbom.cdx.json`](release/1.0.1/sbom.cdx.json)
> (CycloneDX 1.5, 197 components) and its
> [`SHA256SUMS`](release/1.0.1/SHA256SUMS). The SBOM is authoritative for
> versions and license identifiers; this notice records the review decisions
> and carries the exclusions.

## 1. Project license and scope

Original source code, configuration and documentation in this repository are
licensed under the MIT License in [`LICENSE`](LICENSE), copyright
`Copyright (c) 2026 Kewei (Jericho) Cheng`. The ported console originates in
the MIT-licensed frozen `jcheng-manipulation` baseline at `a08b8b6`; the port
is recorded in [`docs/MIGRATION.md`](docs/MIGRATION.md).

The MIT license does **not** cover:

- third-party dependencies, which remain under their own licenses listed in
  the SBOM and summarized below;
- the two manufacturer device thumbnails described in §4;
- session records, raw datasets, training data, model weights or exported
  operator evidence, which live outside this repository and carry their own
  handling rules;
- vendor code, firmware, SDKs, meshes or model assets, none of which are
  copied into this repository (the vendor-derived URDF/xacro is read at
  runtime only when `ARMPI_URDF_PATH` is set).

No vendor SDK, firmware, driver, mesh or model weight is included.

## 2. Python dependencies

Versions are pinned exactly in `backend/constraints.txt` and
`backend/app/review_intake/scanner-requirements.txt`. Licenses below were
verified from installed package metadata on 2026-12-17 and are repeated in
the SBOM.

| Package | Version | License |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| click | 8.5.1 | BSD-3-Clause |
| fastapi | 0.163.0 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |
| idna | 3.21 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| jsonschema | 4.25.1 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| numpy | 1.26.4 | BSD-3-Clause |
| numpy (scanner host) | 2.2.6 | BSD-3-Clause |
| opentelemetry-api | 1.46.1 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| Pillow (scanner host) | 13.0.0 | MIT-CMU |
| pluggy | 1.7.0 | MIT |
| pydantic | 2.14.3 | MIT |
| pydantic_core | 2.50.4 | MIT |
| Pygments | 2.21.0 | BSD-2-Clause |
| pyarrow (scanner host) | 26.0.1 | Apache-2.0 |
| pytest | 9.2.0 | MIT |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| PyYAML | 6.0.3 | MIT |
| referencing | 0.37.0 | MIT |
| rpds-py | 2026.9.1 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.54.0 | BSD-3-Clause |
| uvloop | 0.23.0 | MIT |
| watchfiles | 1.3.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |

`jcheng-core` in `packages/jcheng_core` is project code licensed under the same
MIT license. The Python standard library is covered by the PSF license.

## 3. Frontend and build dependencies

`frontend/package-lock.json` pins 159 npm packages. The SBOM lists every
package and its license; the distribution is:

| License | Count | Notes |
|---|---|---|
| MIT | 144 | React, React DOM, React Router, Zod, Zustand, Vite, TypeScript, Vitest, Playwright tooling and transitive packages |
| Apache-2.0 | 6 | Playwright packages and transitive packages |
| ISC | 6 | transitive packages |
| BSD-3-Clause | 1 | transitive package |
| MPL-2.0 | 1 | `axe-core@4.14.1` (accessibility audit dev dependency, file-level copyleft; unmodified) |
| CC-BY-4.0 | 1 | `caniuse-lite` data (build-time browser data) |

`axe-core` and `caniuse-lite` are not modified; their license text and notices
remain available from their packages. Playwright browser binaries are
downloaded by the developer/CI tooling and are not stored in this repository.

## 4. Device thumbnails — excluded from the MIT license

The device picker shows three local images documented in
[`frontend/src/devices/images/README.md`](frontend/src/devices/images/README.md):

- `armpi-ultra.jpg` — manufacturer product photograph from the
  [Hiwonder ArmPi Ultra product page](https://www.hiwonder.com/products/armpi-ultra).
- `piper-x.jpg` — manufacturer product photograph from the
  [AgileX document center](https://global.agilex.ai/pages/agilex-robotics-document-center).
- `dual-arm-mobile.webp` — project-generated illustration created with the
  built-in ImageGen tool; covered by the project MIT license.

The two manufacturer photographs are **not** licensed under MIT and are
retained only as device-identification thumbnails. Their copyright and
trademarks remain with HiWonder and AgileX respectively; no endorsement or
license is implied. They must be removed or replaced before any redistribution
where the organization cannot rely on the source-page usage terms; the license
review records this carve-out.

## 5. Other runtime inputs

- **FFmpeg** is installed on the operator/scanner host and is not distributed
  in this repository; its license depends on the host build (LGPL/GPL).
- **System gateway / ROS 2 / vendor stack** are separate repositories or
  host installations; no ROS runtime, DDS library, vendor driver or model
  weight is vendored here. The Studio talks HTTP/WS only.
- **Calibration data and session evidence** under `configs/calibration/` and
  `evidence/` are project-authored records; session recordings and datasets
  themselves remain outside the repository.

## 6. Related

- [LICENSE](LICENSE)
- [LICENSE-REVIEW.md](LICENSE-REVIEW.md)
- [Release SBOM](release/1.0.1/sbom.cdx.json)
- [Migration record](docs/MIGRATION.md)
