# Release artifacts — jcheng-studio 1.0.0

> Status: **Verified (L0, 2026-12-17)** for the release artifact set.
> Stable tag: `v1.0.0` (immutable; built from the release commit, not a branch
> head). `jcheng-interfaces` v0.9.0 pin
> (`sha256:e2688e9370382127d5886f3d50bfae37caed244a1eb8ce24cf27e94be44cd74f`).
> This directory is committed with the release commit and is also attached to
> the GitHub release with the tag-resolved copy of the lock snapshot.

## 1. Files

| File | Purpose |
|---|---|
| [`sbom.cdx.json`](sbom.cdx.json) | CycloneDX 1.5 SBOM: 196 components (34 backend pins, 3 scanner pins including shared numpy, 159 npm lockfile packages, local `jcheng-core`) with licenses and source properties |
| [`lock-snapshot.yaml`](lock-snapshot.yaml) | Release inputs: version, contract pin and commit, dependency-lock file hashes and counts, device catalog/console config hashes, SBOM digest and verification references |
| [`SHA256SUMS`](SHA256SUMS) | SHA-256 checksums for `sbom.cdx.json` and `lock-snapshot.yaml` |
| [`acceptance-report.json`](acceptance-report.json) | Machine-readable acceptance report, validated against `jcheng-interfaces/schemas/acceptance-report.v1.schema.json` |

The committed `lock-snapshot.yaml` records `source.commit: null` because a
committed file cannot contain the hash of the commit that contains it. The
release process resolves the `v1.0.0` tag commit and writes the final
tag-bound snapshot (`python3 tools/studio/release_artifacts.py generate
--commit <tag-sha> --out-dir <release-assets-dir>`) for the GitHub release
attachment; the committed snapshot's hashes remain the verification input.

## 2. Reproduce and verify

```bash
python3 tools/studio/release_artifacts.py check
sha256sum -c release/1.0.0/SHA256SUMS
python3 scripts/check_studio_consistency.py
bash scripts/check_repo_gate.sh
```

Generation (from the repository root):

```bash
python3 tools/studio/release_artifacts.py generate --channel stable --timestamp <UTC-ISO-8601>
```

On 2026-12-17 the SBOM also validated against the official CycloneDX 1.5
schema (`bom-1.5.schema.json` plus its SPDX/JSF references). No network access
is needed for the committed check.

## 3. Rollback rehearsal

The LAN field-release package implements reproducible sealing, activation and
reversible restore with independent-edit detection. The repository gate runs
`tests/test_lan_release.py::test_reproducible_package_and_reversible_activation`
as part of its 19 root tests on 2026-12-17, covering:

- two independent seals of the same tree producing identical bytes;
- activation placing the sealed release and unit drop-ins;
- refusal to overwrite an independent edit outside the rollout;
- restore returning `shared.html` and removing new units/timers while leaving
  the review database unchanged;
- tamper detection in `verify`.

The rollback unit is the release snapshot (backend/frontend/configs/tools and
lock snapshot), not an individual module. The LAN deployment itself is a
separate operator action recorded outside this repository; the currently
deployed LAN 0.13.0 release remains available for rollback until the operator
activates 1.0.0.

## 4. Sign-off and related records

- Operator: `JerichoCheng`; Reviewer: `JerichoSwaine` (2026-12-17).
- License: MIT, `Copyright (c) 2026 Kewei (Jericho) Cheng`;
  [`THIRD_PARTY_NOTICES.md`](../../THIRD_PARTY_NOTICES.md).
- Acceptance: [`ACCEPTANCE.md`](../../ACCEPTANCE.md).
- Accessibility audit: [`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](../../docs/audits/ACCESSIBILITY-AUDIT-20261217.md).
- Hardware evidence: [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](../../evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)
  (2026-12-16, one supervised session on one follower arm; no new hardware run
  for 1.0.0).
