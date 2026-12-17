# License review — jcheng-studio

> Status: **approved** as of 2026-12-17 for the 1.0.0 release.
> The repository now carries an MIT `LICENSE` (copyright
> `Kewei (Jericho) Cheng`, 2026), a [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
> and a CycloneDX SBOM at [`release/1.0.0/sbom.cdx.json`](release/1.0.0/sbom.cdx.json).
> Approval record: Owner/License sign-off `JerichoCheng`, 2026-12-17, per the
> organization rule in `.github/docs/license-review.md`.

## 1. Decision recorded on 2026-12-17

| Item | Decision |
|---|---|
| Copyright holder | `Kewei (Jericho) Cheng` |
| Copyright year | 2026 |
| Project license | MIT (same as the frozen `jcheng-manipulation` baseline) |
| Documentation | Covered by the same MIT license |
| Ported baseline code | Ported from `jcheng-manipulation` at `a08b8b6`; port and exclusions recorded in [`docs/MIGRATION.md`](docs/MIGRATION.md); no per-file copyright headers were added to the baseline files |
| Third-party dependencies | Kept under their own licenses; full inventory and license identifiers in `THIRD_PARTY_NOTICES.md` and the SBOM; no dependency was copied or relicensed into the project |
| Frontend notices | `THIRD_PARTY_NOTICES.md` summarizes the 159 locked npm packages; the SBOM lists every package. `axe-core` (MPL-2.0, dev) and `caniuse-lite` (CC-BY-4.0, build data) are unmodified and not bundled into runtime code |
| Manufacturer thumbnails | `armpi-ultra.jpg` (HiWonder) and `piper-x.jpg` (AgileX) are **excluded from MIT**, recorded as third-party device-identification photos with source URLs; replacing/removing them is required before any redistribution where source-page terms cannot be relied on. `dual-arm-mobile.webp` is project-generated and covered by MIT |
| Session records / datasets / weights | Outside the repository, not covered by the project license; each carries its own handling rule |
| Vendor code/assets | None copied; vendor URDF/xacro is read at runtime via `ARMPI_URDF_PATH` only |
| SBOM requirement | CycloneDX 1.5 JSON, generated from exact pins and `package-lock.json`; SHA-256 checksums in `release/1.0.0/SHA256SUMS` |

## 2. Third-party review evidence

- Python runtime/test pins: `backend/constraints.txt` (exact versions); scanner
  pins in `backend/app/review_intake/scanner-requirements.txt`
  (`numpy==1.26.4`, `pyarrow==23.0.1`, `Pillow==13.0.0`). License identifiers
  were verified against installed package metadata on 2026-12-17 and are
  encoded in `tools/studio/release_artifacts.py` so a new unreviewed dependency
  fails SBOM generation.
- Frontend pins: `frontend/package-lock.json` (lockfile v3). Every package has
  a license field; the distribution is 144 MIT, 6 Apache-2.0, 6 ISC, 1
  BSD-3-Clause, 1 MPL-2.0 (`axe-core`), 1 CC-BY-4.0 (`caniuse-lite`).
- Device images: [`frontend/src/devices/images/README.md`](frontend/src/devices/images/README.md).
- No vendor SDK, firmware, driver, mesh, model weight, session recording or
  dataset is copied into the repository.

## 3. Original open questions — closed

- [x] Confirm the copyright holder and year — `Kewei (Jericho) Cheng`, 2026.
- [x] Confirm the intended license for application repositories — MIT.
- [x] Record the port of the frozen baseline code in `docs/MIGRATION.md` —
      recorded; authorship/notice decision is the MIT attribution above.
- [x] Decide the notice requirement for the web and frontend stack —
      `THIRD_PARTY_NOTICES.md` plus the full SBOM.
- [x] Carve out manufacturer thumbnails — excluded from MIT in
      `THIRD_PARTY_NOTICES.md` §4.
- [ ] Record the ecosystem-wide decision in `.github/docs/license-review.md` —
      **outside this repository**; the organization `.github` review file is a
      separate repository and is not edited by this change. The Owner record
      here is the repository-level sign-off; syncing the org file remains an
      organization-level follow-up.

## 4. Related

- [`.github/docs/license-review.md`](https://github.com/JCHENG-Robotics/.github/blob/main/docs/license-review.md)
- [`LICENSE`](LICENSE)
- [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
- [`release/1.0.0/sbom.cdx.json`](release/1.0.0/sbom.cdx.json)
- [Acceptance report](ACCEPTANCE.md)
- [Migration record](docs/MIGRATION.md)
- [README](README.md)
